/* 工作台：任务总览、新建检查任务、上期归档提取、归档导入 */
(function () {
  const SA = window.SiteAudit;

  SA.components.Dashboard = {
    name: 'Dashboard',
    props: {
      startTemplateId: { type: String, default: '' },
      startKey: { type: Number, default: 0 },
    },
    emits: ['open-record', 'open-templates', 'new-modal-consumed'],
    data() {
      return {
        records: [],
        templates: [],
        recordFilter: 'all',           // 'all' 全部 | 'draft' 草稿 | 'done' 已完成/已归档 | 'open_nc' 含待闭环 NC
        loading: true,
        loadError: '',
        importing: false,
        importingMobile: false,
        showNewModal: false,
        creating: false,
        newForm: { template_id: '', title_prefix: '', document_title: '', check_date: '' },
        titleTouched: false,
        prevParsing: false,
        prevPreview: null,
        prevError: '',
      };
    },
    computed: {
      stats() {
        const total = this.records.length;
        const draft = this.records.filter((r) => r.status === 'draft').length;
        const done = this.records.filter((r) => r.status === 'completed' || r.status === 'closed').length;
        const openNc = this.records.reduce((sum, r) => sum + (r.open_nc_count || 0), 0);
        return { total, draft, done, openNc };
      },
      filteredRecords() {
        if (this.recordFilter === 'draft') return this.records.filter((r) => r.status === 'draft');
        if (this.recordFilter === 'done') return this.records.filter((r) => r.status === 'completed' || r.status === 'closed');
        if (this.recordFilter === 'open_nc') return this.records.filter((r) => (r.open_nc_count || 0) > 0);
        return this.records;
      },
      recordFilterHint() {
        const n = this.filteredRecords.length;
        if (this.recordFilter === 'draft') return `进行中的草稿 · ${n} 条`;
        if (this.recordFilter === 'done') return `已完成 / 已归档 · ${n} 条`;
        if (this.recordFilter === 'open_nc') return `含待闭环不符合项 · ${n} 条`;
        return '本地归档 · 按最近更新排序';
      },
      filterEmptyTitle() {
        return {
          draft: '没有进行中的草稿',
          done: '还没有已完成或已归档的任务',
          open_nc: '没有待闭环的不符合项',
        }[this.recordFilter] || '没有符合条件的检查任务';
      },
      filterEmptyDesc() {
        return {
          draft: '所有检查任务都已完成或归档；点击上方“全部检查任务”可查看全部记录。',
          done: '完成现场检查并将任务标记为已完成或已归档后，会出现在这里。',
          open_nc: '当前任务的不符合项均已关闭，或尚未生成待整改的 NC 卡片。',
        }[this.recordFilter] || '换一个条件试试，或点击“查看全部任务”。';
      },
      selectedTemplate() {
        return this.templates.find((t) => t.template_id === this.newForm.template_id) || null;
      },
      suggestedTitle() {
        const tpl = this.selectedTemplate;
        const prefix = this.newForm.title_prefix || '';
        if (!tpl) return SA.composeTitle(prefix, '', '');
        const tname = tpl.template_name || SA.normalizeTemplateName(tpl.name || '', tpl.source_filename || '');
        const ttpl = (tpl.title_template !== undefined && tpl.title_template !== null) ? tpl.title_template : SA.defaultTitleTemplate(tname);
        return SA.composeTitle(prefix, tname, ttpl);
      },
    },
    watch: {
      startKey() {
        if (this.startKey) {
          this.openNew(this.startTemplateId);
          this.$emit('new-modal-consumed');
        }
      },
      'newForm.template_id'() {
        this.titleTouched = false;
        this.refreshSuggestedTitle(true);
      },
      'newForm.title_prefix'() {
        this.refreshSuggestedTitle(false);
      },
    },
    async mounted() {
      await this.load();
      if (this.startTemplateId) {
        this.openNew(this.startTemplateId);
        // 通知根组件清除一次性触发参数，避免下次回到工作台时重复弹出新建窗口
        this.$emit('new-modal-consumed');
      }
    },
    methods: {
      setRecordFilter(filter) {
        const allowed = ['all', 'draft', 'done', 'open_nc'];
        this.recordFilter = allowed.indexOf(filter) >= 0 ? filter : 'all';
      },
      async load() {
        this.loading = true;
        this.loadError = '';
        try {
          const [recRes, tplRes] = await Promise.all([SA.API.getRecords(), SA.API.getTemplates()]);
          this.records = recRes.records || [];
          this.templates = tplRes || [];
        } catch (e) {
          this.loadError = e.message || '加载失败';
        } finally {
          this.loading = false;
        }
      },
      pct(r) {
        const max = Number(r.max_total_score) || 0;
        if (!max) return 0;
        return Math.max(0, Math.min(100, Math.round((Number(r.total_score) || 0) / max * 100)));
      },
      openNew(templateId) {
        if (!this.templates.length) {
          this.$root.toast('还没有检查表模板，请先上传一份检查表。', 'warn');
          this.$emit('open-templates');
          return;
        }
        const wanted = typeof templateId === 'string' ? templateId : '';
        const exists = wanted && this.templates.some((t) => t.template_id === wanted);
        this.titleTouched = false;
        this.newForm = {
          template_id: exists ? wanted : this.templates[0].template_id,
          title_prefix: '',
          document_title: '',
          check_date: SA.todayISO(),
        };
        this.refreshSuggestedTitle(true);
        this.prevPreview = null;
        this.prevError = '';
        this.prevParsing = false;
        this.showNewModal = true;
      },
      refreshSuggestedTitle(force) {
        if (force || !this.titleTouched) this.newForm.document_title = this.suggestedTitle || '';
      },
      onDocumentTitleInput() {
        this.titleTouched = true;
      },
      regenerateDocumentTitle() {
        this.titleTouched = false;
        this.refreshSuggestedTitle(true);
      },
      closeNew() {
        if (this.creating) return;
        this.showNewModal = false;
      },
      async onPrevFile(e) {
        const file = e.target.files && e.target.files[0];
        if (!file) return;
        this.prevParsing = true;
        this.prevError = '';
        this.prevPreview = null;
        try {
          const preview = await SA.API.parseArchive(file);
          this.prevPreview = preview;
          if (!preview.unclosed_count) {
            this.$root.toast('已读取上期归档，其中没有未关闭的不符合项。', 'info');
          } else {
            this.$root.toast(`已提取 ${preview.unclosed_count} 项上期未关闭 NC。`, 'success');
          }
        } catch (err) {
          this.prevError = err.message || '归档解析失败';
        } finally {
          this.prevParsing = false;
          e.target.value = '';
        }
      },
      clearPrev() {
        this.prevPreview = null;
        this.prevError = '';
      },
      async createRecord() {
        if (this.creating) return;
        if (!this.newForm.template_id) {
          this.$root.toast('请选择检查表模板。', 'warn');
          return;
        }
        this.creating = true;
        try {
          const finalTitle = String(this.newForm.document_title || '').trim() || this.suggestedTitle;
          if (!finalTitle) {
            this.$root.toast('请填写受检对象名称或最终报告标题。', 'warn');
            this.creating = false;
            return;
          }
          const rec = await SA.API.createRecord({
            template_id: this.newForm.template_id,
            title_prefix: this.newForm.title_prefix || '',
            document_title: finalTitle,
            check_date: this.newForm.check_date || SA.todayISO(),
            prev_record_id: this.prevPreview ? this.prevPreview.record_id : '',
            prev_unclosed_ncs: this.prevPreview ? this.prevPreview.unclosed_ncs : [],
          });
          this.showNewModal = false;
          this.$root.toast(`已创建检查任务 ${rec.meta.record_id}`, 'success');
          this.$emit('open-record', rec.meta.record_id);
        } catch (err) {
          this.$root.toast('创建失败：' + (err.message || '未知错误'), 'error');
        } finally {
          this.creating = false;
        }
      },
      async onImportFile(e) {
        const file = e.target.files && e.target.files[0];
        e.target.value = '';
        if (!file || this.importing) return;
        this.importing = true;
        try {
          let rec;
          try {
            rec = await SA.API.importRecord(file, false);
          } catch (err) {
            if (err.status === 409) {
              const ok = window.confirm(`${err.message}\n\n是否用导入文件覆盖本机现有记录？`);
              if (!ok) return;
              rec = await SA.API.importRecord(file, true);
            } else {
              throw err;
            }
          }
          this.$root.toast(`归档 ${rec.meta.record_id} 已导入本机`, 'success');
          this.$emit('open-record', rec.meta.record_id);
        } catch (err) {
          this.$root.toast('导入失败：' + (err.message || '未知错误'), 'error');
        } finally {
          this.importing = false;
        }
      },
      async onMobileZipFile(e) {
        const file = e.target.files && e.target.files[0];
        e.target.value = '';
        if (!file || this.importingMobile) return;
        const name = file.name || '';
        const isOfflineReturn = /\.json$/i.test(name);
        if (!/\.(zip|json)$/i.test(name)) {
          this.$root.toast('请选择手机端导出的 *_mobile.zip 数据包，或离线检查任务导出的 *_offline_return.json 回传文件。', 'warn', 4600);
          return;
        }
        this.importingMobile = true;
        try {
          const res = await SA.API.uploadMobileZip(file);
          this.$root.toast(
            `${isOfflineReturn ? '离线检查回传' : '手机离线数据包'}已导入：${res.record_id}（${res.action === 'updated' ? '更新已有记录' : '新建记录'}）。`,
            'success',
            4200
          );
          this.$emit('open-record', res.record_id);
        } catch (err) {
          this.$root.toast('导入手机数据包失败：' + (err.message || '未知错误'), 'error', 6000);
        } finally {
          this.importingMobile = false;
        }
      },
      async deleteRecord(r) {
        const ok = window.confirm(`确定删除检查记录 ${r.record_id} 吗？\n记录 JSON 与已上传照片将一并从本机移除，且无法恢复。`);
        if (!ok) return;
        try {
          await SA.API.deleteRecord(r.record_id);
          this.$root.toast(`已删除 ${r.record_id}`, 'info');
          await this.load();
        } catch (err) {
          this.$root.toast('删除失败：' + (err.message || '未知错误'), 'error');
        }
      },
    },
    template: `
      <section class="page dashboard">
        <header class="page-head">
          <div>
            <div class="eyebrow">WORKBENCH · 本地主控台</div>
            <h1>检查工作台</h1>
            <p class="page-desc">从检查表模板发起现场审核，逐项判定并实时生成 CARA 风格不符合项卡片，最后还原原表导出 Word / PDF。</p>
          </div>
          <div class="page-actions">
            <button class="btn secondary" :disabled="importingMobile" title="导入手机端 *_mobile.zip 数据包，或离线检查任务导出的 *_offline_return.json 回传文件" @click="$refs.mobileInput.click()">
              <sa-icon :name="importingMobile ? 'refresh' : 'smartphone'" :class="{ spin: importingMobile }"/>{{ importingMobile ? '导入中…' : '导入手机数据包' }}
            </button>
            <button class="btn secondary" :disabled="importing" @click="$refs.importInput.click()">
              <sa-icon :name="importing ? 'refresh' : 'upload'" :class="{ spin: importing }"/>{{ importing ? '导入中…' : '导入归档' }}
            </button>
            <button class="btn primary" @click="openNew()"><sa-icon name="plus"/>新建检查任务</button>
            <input ref="mobileInput" type="file" accept=".zip,.json,application/zip,application/json" hidden @change="onMobileZipFile">
            <input ref="importInput" type="file" accept=".json,.xml" hidden @change="onImportFile">
          </div>
        </header>

        <div class="stat-grid" role="group" aria-label="任务概览统计（点击卡片筛选下方检查记录）">
          <button type="button" class="stat-card stat-total" :class="{ 'is-active': recordFilter === 'all' }" :aria-pressed="recordFilter === 'all' ? 'true' : 'false'" title="点击查看全部检查任务" @click="setRecordFilter('all')">
            <span class="stat-icon"><sa-icon name="clipboard" :size="21"/></span>
            <span class="stat-body"><span class="stat-num">{{ stats.total }}</span><span class="stat-label">全部检查任务</span></span>
            <span class="stat-deco" aria-hidden="true"></span>
          </button>
          <button type="button" class="stat-card stat-draft" :class="{ 'is-active': recordFilter === 'draft' }" :aria-pressed="recordFilter === 'draft' ? 'true' : 'false'" title="点击只看进行中的草稿" @click="setRecordFilter('draft')">
            <span class="stat-icon"><sa-icon name="edit" :size="21"/></span>
            <span class="stat-body"><span class="stat-num">{{ stats.draft }}</span><span class="stat-label">进行中的草稿</span></span>
          </button>
          <button type="button" class="stat-card stat-done" :class="{ 'is-active': recordFilter === 'done' }" :aria-pressed="recordFilter === 'done' ? 'true' : 'false'" title="点击只看已完成 / 已归档任务" @click="setRecordFilter('done')">
            <span class="stat-icon"><sa-icon name="file-check" :size="21"/></span>
            <span class="stat-body"><span class="stat-num">{{ stats.done }}</span><span class="stat-label">已完成 / 已归档</span></span>
          </button>
          <button type="button" class="stat-card stat-nc" :class="{ 'is-active': recordFilter === 'open_nc' }" :aria-pressed="recordFilter === 'open_nc' ? 'true' : 'false'" title="点击只看含待闭环不符合项的任务" @click="setRecordFilter('open_nc')">
            <span class="stat-icon"><sa-icon name="alert-triangle" :size="21"/></span>
            <span class="stat-body"><span class="stat-num">{{ stats.openNc }}</span><span class="stat-label">待闭环不符合项</span></span>
          </button>
        </div>

        <div class="dash-grid">
          <section class="panel records-panel">
            <div class="panel-head">
              <div><h2>检查记录</h2><p>{{ recordFilterHint }}</p></div>
              <div class="panel-tools">
                <button v-if="recordFilter !== 'all'" type="button" class="text-btn" title="清除筛选，显示全部检查记录" @click="setRecordFilter('all')"><sa-icon name="x" :size="13"/>显示全部</button>
                <button type="button" class="text-btn" @click="load" :disabled="loading"><sa-icon name="refresh" :size="15" :class="{ spin: loading }"/>刷新</button>
              </div>
            </div>

            <div v-if="loadError" class="inline-alert error">
              <sa-icon name="alert-circle"/><span>{{ loadError }}</span>
              <button class="text-btn" @click="load">重试</button>
            </div>

            <div v-if="loading && !records.length" class="skeleton-list">
              <div class="skeleton-row" v-for="n in 3" :key="n"></div>
            </div>

            <div v-else-if="!records.length && !loadError" class="empty-state">
              <div class="empty-illus"><sa-icon name="clipboard" :size="34"/></div>
              <h3>还没有检查任务</h3>
              <p>准备一份检查表模板，然后创建第一次现场检查。所有数据只保存在这台电脑上。</p>
              <div class="empty-actions">
                <button class="btn ghost" @click="$emit('open-templates')"><sa-icon name="template"/>管理检查表模板</button>
                <button class="btn primary" @click="openNew()"><sa-icon name="plus"/>新建检查任务</button>
              </div>
            </div>

            <div v-else-if="!filteredRecords.length" class="empty-state filter-empty">
              <div class="empty-illus"><sa-icon :name="recordFilter === 'open_nc' ? 'shield' : (recordFilter === 'done' ? 'file-check' : 'edit')" :size="32"/></div>
              <h3>{{ filterEmptyTitle }}</h3>
              <p>{{ filterEmptyDesc }}</p>
              <div class="empty-actions">
                <button type="button" class="btn secondary" @click="setRecordFilter('all')"><sa-icon name="clipboard" :size="15"/>查看全部任务</button>
              </div>
            </div>

            <div v-else class="record-list">
              <article class="record-row" v-for="r in filteredRecords" :key="r.record_id" role="button" tabindex="0"
                       :aria-label="'打开检查记录 ' + r.record_id + '：' + r.title"
                       @click="$emit('open-record', r.record_id)"
                       @keydown.enter.self.prevent="$emit('open-record', r.record_id)"
                       @keydown.space.self.prevent="$emit('open-record', r.record_id)">
                <div class="record-main">
                  <div class="record-top">
                    <span class="mono record-id">{{ r.record_id }}</span>
                    <span class="pill" :class="'status-' + r.status">{{ statusLabel(r.status) }}</span>
                    <span v-if="r.prev_unclosed_count" class="pill neutral"><sa-icon name="link" :size="12"/>上期遗留 {{ r.prev_unclosed_count }} 项</span>
                  </div>
                  <h3>{{ r.title }}</h3>
                  <div class="record-meta">
                    <span><sa-icon name="calendar" :size="14"/>{{ r.check_date || '未填日期' }}</span>
                    <span><sa-icon name="template" :size="14"/>{{ r.item_count }} 个检查项</span>
                    <span><sa-icon name="clock" :size="14"/>{{ formatDateTime(r.updated_at) }} 更新</span>
                  </div>
                </div>
                <div class="record-score">
                  <div class="score-num">{{ r.total_score }}<small>/ {{ r.max_total_score }}</small></div>
                  <div class="score-label">检查得分</div>
                  <div class="progress" role="progressbar" :aria-valuenow="pct(r)" aria-valuemin="0" aria-valuemax="100" :aria-label="r.record_id + ' 得分率 ' + pct(r) + '%'"><span :style="{ width: pct(r) + '%' }"></span></div>
                </div>
                <div class="record-nc" :class="{ clear: !r.nc_count }">
                  <div class="nc-count">{{ r.nc_count }}</div>
                  <div class="score-label">{{ r.nc_count ? (r.open_nc_count ? r.open_nc_count + ' 项待闭环' : '全部已关闭') : '无不符合项' }}</div>
                </div>
                <div class="record-actions">
                  <button class="icon-btn" title="打开记录" :aria-label="'打开记录 ' + r.record_id" @click.stop="$emit('open-record', r.record_id)"><sa-icon name="chevron-right"/></button>
                  <button class="icon-btn danger-hover" title="删除记录" :aria-label="'删除记录 ' + r.record_id" @click.stop="deleteRecord(r)"><sa-icon name="trash" :size="16"/></button>
                </div>
              </article>
            </div>
          </section>

          <aside class="dash-aside">
            <section class="panel flow-panel">
              <div class="panel-head"><div><h2>闭环流程</h2><p>从模板解析到评审归档的完整本地闭环</p></div></div>
              <ol class="flow-steps">
                <li class="done">
                  <span class="flow-num">01</span>
                  <div><strong>模板解析</strong><p>上传 PDF / Word / Excel，智能拆解子问题并可人工微调。</p></div>
                  <span class="flow-tag">已上线</span>
                </li>
                <li class="done">
                  <span class="flow-num">02</span>
                  <div><strong>现场检查与 NC 卡片</strong><p>逐项判定、打分、拍照，自动生成 NC 并还原原表导出。</p></div>
                  <span class="flow-tag">已上线</span>
                </li>
                <li class="done">
                  <span class="flow-num">03</span>
                  <div><strong>离线整改与回执</strong><p>手机 PWA 现场采集回传；或生成免安装整改分发包，交责任部门离线填报。</p></div>
                  <span class="flow-tag">已上线</span>
                </li>
                <li class="done">
                  <span class="flow-num">04</span>
                  <div><strong>AI 辅助与评审归档</strong><p>本地 OCR / 视觉模型辅助描述，整改前后对比评审，闭环后归档并进入下期复查。</p></div>
                  <span class="flow-tag">已上线</span>
                </li>
              </ol>
            </section>

            <section class="panel library-panel">
              <div class="panel-head">
                <div><h2>检查表模板</h2><p>{{ templates.length }} 份可复用模板</p></div>
                <button class="text-btn" @click="$emit('open-templates')">全部<sa-icon name="chevron-right" :size="14"/></button>
              </div>
              <div v-if="!templates.length" class="mini-empty">
                <p>暂无模板，上传 PDF / Word / Excel 检查表即可开始。</p>
                <button class="text-btn accent" @click="$emit('open-templates')">去上传 <sa-icon name="chevron-right" :size="14"/></button>
              </div>
              <div class="mini-template" v-for="t in templates.slice(0, 4)" :key="t.template_id">
                <div class="tpl-badge" :class="'src-' + t.source_type">{{ sourceLabel(t.source_type) }}</div>
                <div class="mini-tpl-main">
                  <div class="mini-tpl-name" :title="t.name">{{ t.name }}</div>
                  <div class="mini-tpl-meta">{{ t.item_count }} 项 · {{ t.sub_count }} 个子问题 · 满分 {{ t.max_total_score }}</div>
                </div>
                <button class="mini-use" title="用它新建检查任务" :aria-label="'用模板“' + t.name + '”新建检查任务'" @click="openNew(t.template_id)"><sa-icon name="plus" :size="16"/></button>
              </div>
            </section>
          </aside>
        </div>

        <!-- 新建检查任务弹窗 -->
        <div v-if="showNewModal" class="modal-backdrop" @mousedown.self="closeNew">
          <div class="modal new-record-modal" role="dialog" aria-modal="true" aria-label="新建检查任务" v-dialog="closeNew">
            <div class="modal-head">
              <div><div class="eyebrow">NEW INSPECTION</div><h2>新建检查任务</h2></div>
              <button type="button" class="icon-btn" @click="closeNew" title="关闭" aria-label="关闭新建检查任务弹窗"><sa-icon name="x"/></button>
            </div>
            <div class="modal-body">
              <div class="form-row">
                <label for="newTemplate">检查表模板 <em aria-hidden="true">*</em></label>
                <div v-if="!templates.length" class="inline-empty">
                  还没有可用模板。
                  <button type="button" class="text-btn accent" @click="$emit('open-templates'); closeNew()">去上传检查表 →</button>
                </div>
                <select v-else id="newTemplate" v-model="newForm.template_id" class="input" data-autofocus required>
                  <option v-for="t in templates" :key="t.template_id" :value="t.template_id">{{ t.name }}（{{ t.item_count }} 项 / 满分 {{ t.max_total_score }}）</option>
                </select>
                <p class="hint" v-if="selectedTemplate">含 {{ selectedTemplate.sub_count }} 个核查子问题，默认满分合计 {{ selectedTemplate.max_total_score }} 分；创建后仍可修改标题、日期与签字。</p>
              </div>
              <div class="form-grid-2">
                <div class="form-row">
                  <label for="newTitlePrefix">受检对象名称（工序 / 部门 / 供方名称等）</label>
                  <input id="newTitlePrefix" v-model="newForm.title_prefix" class="input" placeholder="如：精密加工一工序 / 勤宇" maxlength="60">
                  <p class="hint">选择模板并输入受检对象后，下方会自动拼接建议标题，仍可直接修改。</p>
                </div>
                <div class="form-row">
                  <label for="newCheckDate">检查日期</label>
                  <input id="newCheckDate" type="date" v-model="newForm.check_date" class="input">
                </div>
              </div>
              <div class="form-row final-title-row-wrap">
                <label for="newDocTitle">最终报告标题（可编辑预览）</label>
                <div class="final-title-row">
                  <input id="newDocTitle" v-model="newForm.document_title" class="input" maxlength="120" placeholder="将按模板规则自动生成，例如：勤宇 - 供方调查表" @input="onDocumentTitleInput">
                  <button type="button" class="btn small ghost" title="按当前模板与受检对象重新生成建议标题" @click="regenerateDocumentTitle"><sa-icon name="refresh" :size="14"/>重新生成</button>
                </div>
                <p class="hint">保存为 <code>meta.document_title</code>，列表卡片、手机端与 Word/PDF 导出统一使用该标题；模板规则：<code>{{ selectedTemplate ? (selectedTemplate.template_name || selectedTemplate.name) : '—' }}</code><span v-if="selectedTemplate && selectedTemplate.title_template">（{{ selectedTemplate.title_template }}）</span>。</p>
              </div>
              <div class="prev-import-box">
                <div class="prev-import-head">
                  <div>
                    <div class="field-label">上期归档（可选）</div>
                    <p class="hint">导入上期 JSON / XML 归档，自动筛选未“接受关闭”的 NC，作为本次现场逐条复查的遗留项。</p>
                  </div>
                  <label class="btn small ghost file-btn" role="button" tabindex="0" aria-label="选择上期归档文件（JSON 或 XML）" @keydown.enter.self.prevent="$event.currentTarget.click()" @keydown.space.self.prevent="$event.currentTarget.click()">
                    <input type="file" accept=".json,.xml" hidden tabindex="-1" @change="onPrevFile">
                    <sa-icon :name="prevParsing ? 'refresh' : 'upload'" :size="15" :class="{ spin: prevParsing }"/>{{ prevParsing ? '解析中…' : '选择归档' }}
                  </label>
                </div>
                <div v-if="prevError" class="inline-alert error"><sa-icon name="alert-circle"/><span>{{ prevError }}</span></div>
                <div v-if="prevPreview" class="prev-preview">
                  <div class="prev-preview-top">
                    <span class="pill neutral mono">{{ prevPreview.record_id }}</span>
                    <span>{{ prevPreview.title }}</span>
                    <span class="muted">{{ prevPreview.check_date }}</span>
                    <button class="text-btn danger" @click="clearPrev">移除</button>
                  </div>
                  <div class="prev-preview-body">
                    <strong>{{ prevPreview.unclosed_count }} 项</strong> 上期未关闭 NC 将带入本次复查<span v-if="prevPreview.unclosed_count">：{{ prevPreview.unclosed_ncs.map((n) => n.nc_id).join('、') }}</span>
                  </div>
                </div>
              </div>
            </div>
            <div class="modal-foot">
              <button class="btn ghost" @click="closeNew">取消</button>
              <button class="btn primary" :disabled="creating || !templates.length || !newForm.template_id" @click="createRecord">
                <sa-icon :name="creating ? 'refresh' : 'plus'" :class="{ spin: creating }"/>{{ creating ? '正在创建…' : '创建并开始检查' }}
              </button>
            </div>
          </div>
        </div>
      </section>
    `,
  };
})();
