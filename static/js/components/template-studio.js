/* 检查表模板工作室：上传解析 + 可编辑预览 + 模板库管理 */
(function () {
  const SA = window.SiteAudit;

  SA.components.TemplateStudio = {
    name: 'TemplateStudio',
    emits: ['new-record'],
    data() {
      return {
        templates: [],
        loading: true,
        loadError: '',
        parsing: false,
        dragging: false,
        editorOpen: false,
        editing: null,
        editorError: '',
        saving: false,
      };
    },
    computed: {
      editorStats() {
        if (!this.editing) return { items: 0, subs: 0, max: 0 };
        const items = this.editing.items || [];
        return {
          items: items.length,
          subs: items.reduce((sum, it) => sum + (it.sub_items || []).filter((s) => String(s.text || '').trim()).length, 0),
          max: items.reduce((sum, it) => sum + (Number(it.max_score) || 0), 0),
        };
      },
    },
    async mounted() {
      await this.load();
    },
    methods: {
      async load() {
        this.loading = true;
        this.loadError = '';
        try {
          this.templates = (await SA.API.getTemplates()) || [];
        } catch (e) {
          this.loadError = e.message || '加载模板失败';
        } finally {
          this.loading = false;
        }
      },
      chooseFile() {
        if (this.parsing) return;
        this.$refs.fileInput.click();
      },
      onFileChange(e) {
        const file = e.target.files && e.target.files[0];
        e.target.value = '';
        if (file) this.parseFile(file);
      },
      onDragOver(e) { this.dragging = true; },
      onDragLeave(e) {
        if (!e.currentTarget.contains(e.relatedTarget)) this.dragging = false;
      },
      onDrop(e) {
        this.dragging = false;
        const file = e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0];
        if (file) this.parseFile(file);
      },
      async parseFile(file) {
        if (this.parsing) return;
        this.parsing = true;
        try {
          const res = await SA.API.parseTemplate(file);
          const items = (res.items || []).map((it) => ({
            item_no: it.item_no,
            max_score: it.max_score,
            sub_items: (it.sub_items || []).map((s) => ({ text: s.text || '' })),
          }));
          const parsedName = res.name || file.name.replace(/\.[^.]+$/, '');
          const tplName = res.template_name || SA.normalizeTemplateName(parsedName, res.source_filename || file.name);
          this.editing = {
            template_id: null,
            name: parsedName,
            template_name: tplName,
            title_template: (res.title_template !== undefined && res.title_template !== null) ? res.title_template : SA.defaultTitleTemplate(tplName),
            source_filename: res.source_filename || file.name,
            source_type: res.source_type || 'manual',
            default_max_score: res.default_max_score || 5,
            warnings: res.warnings || [],
            items,
          };
          this.editorError = '';
          this.editorOpen = true;
          this.$root.toast(`解析完成：${items.length} 个检查项，${items.reduce((n, it) => n + it.sub_items.length, 0)} 个子问题，请核对后保存。`, 'success');
        } catch (err) {
          this.$root.toast('解析失败：' + (err.message || '未知错误'), 'error', 6000);
        } finally {
          this.parsing = false;
        }
      },
      editTemplate(t) {
        const draft = SA.deepClone(t);
        draft.items = (draft.items || []).map((it) => ({
          item_no: it.item_no,
          max_score: it.max_score,
          sub_items: (it.sub_items || []).map((s) => ({ text: s.text || '' })),
        }));
        draft.warnings = draft.warnings || [];
        if (!draft.template_name) draft.template_name = SA.normalizeTemplateName(draft.name || '', draft.source_filename || '');
        if (draft.title_template === undefined || draft.title_template === null) draft.title_template = SA.defaultTitleTemplate(draft.template_name);
        this.editing = draft;
        this.editorError = '';
        this.editorOpen = true;
      },
      closeEditor() {
        if (this.saving) return;
        this.editorOpen = false;
        this.editing = null;
        this.editorError = '';
      },
      addItem() {
        if (!this.editing) return;
        const used = new Set(this.editing.items.map((it) => Number(it.item_no)));
        let next = 1;
        while (used.has(next)) next += 1;
        this.editing.items.push({ item_no: next, max_score: this.editing.default_max_score || 5, sub_items: [{ text: '' }] });
        this.$nextTick(() => {
          const list = this.$refs.editList;
          if (list) list.scrollTop = list.scrollHeight;
        });
      },
      removeItem(idx) {
        const items = this.editing.items;
        if (items.length <= 1) {
          this.$root.toast('检查表至少保留一个检查项。', 'warn');
          return;
        }
        const it = items[idx];
        if (!window.confirm(`确定删除检查项 ${it.item_no} 及其 ${it.sub_items.length} 个子问题吗？`)) return;
        items.splice(idx, 1);
      },
      addSub(item) {
        item.sub_items.push({ text: '' });
        this.$nextTick(() => {
          const list = this.$refs.editList;
          if (list) {
            const rows = list.querySelectorAll('.tpl-edit-item');
            const last = rows[rows.length - 1];
            if (last) {
              const areas = last.querySelectorAll('textarea');
              if (areas.length) areas[areas.length - 1].focus();
            }
          }
        });
      },
      removeSub(item, si) {
        if (item.sub_items.length <= 1) {
          this.$root.toast('每个检查项至少保留一个子问题；如整项不需要，请删除该检查项。', 'warn');
          return;
        }
        item.sub_items.splice(si, 1);
      },
      validSubCount(item) {
        return (item.sub_items || []).filter((s) => String(s.text || '').trim()).length;
      },
      async saveEditor() {
        if (this.saving || !this.editing) return;
        const d = this.editing;
        const errors = [];
        if (!String(d.name || '').trim()) errors.push('请填写模板名称。');
        if (!d.items || !d.items.length) errors.push('检查表至少需要一个检查项。');
        const seen = new Set();
        (d.items || []).forEach((it, idx) => {
          const no = Number(it.item_no);
          const label = `第 ${idx + 1} 个检查项`;
          if (!Number.isInteger(no) || no <= 0) errors.push(`${label}的序号必须是正整数。`);
          else if (seen.has(no)) errors.push(`检查项序号重复：${no}。`);
          else seen.add(no);
          const max = Number(it.max_score);
          if (!Number.isInteger(max) || max < 1 || max > 100) errors.push(`${label}的分值必须是 1-100 的整数。`);
          if (!(it.sub_items || []).some((s) => String(s.text || '').trim())) errors.push(`${label}至少需要一个非空的子问题。`);
        });
        if (errors.length) {
          this.editorError = errors[0];
          this.$root.toast(errors[0], 'error');
          return;
        }
        this.editorError = '';
        this.saving = true;
        try {
          const payload = {
            name: String(d.name).trim(),
            template_name: String(d.template_name || '').trim(),
            title_template: String(d.title_template || '').trim(),
            source_filename: d.source_filename || '',
            source_type: d.source_type || 'manual',
            default_max_score: Number(d.default_max_score) || 5,
            warnings: d.warnings || [],
            items: d.items.map((it) => ({
              item_no: Number(it.item_no),
              max_score: Number(it.max_score),
              sub_items: (it.sub_items || [])
                .map((s) => ({ text: String(s.text || '').trim() }))
                .filter((s) => s.text),
            })),
          };
          const saved = await SA.API.saveTemplate(payload, d.template_id || null);
          this.editorOpen = false;
          this.editing = null;
          await this.load();
          this.$root.toast(`模板“${saved.name}”已保存：${saved.item_count} 项 / ${saved.sub_count} 个子问题 / 满分 ${saved.max_total_score} 分。`, 'success');
        } catch (err) {
          this.editorError = err.message || '保存失败';
          this.$root.toast('保存失败：' + this.editorError, 'error');
        } finally {
          this.saving = false;
        }
      },
      async deleteTemplate(t) {
        const ok = window.confirm(`确定删除检查表模板“${t.name}”吗？\n已创建的检查记录不受影响，但之后无法再用该模板新建任务。`);
        if (!ok) return;
        try {
          await SA.API.deleteTemplate(t.template_id);
          this.$root.toast('模板已删除。', 'info');
          await this.load();
        } catch (err) {
          this.$root.toast('删除失败：' + (err.message || '未知错误'), 'error');
        }
      },
    },
    template: `
      <section class="page templates-page">
        <header class="page-head">
          <div>
            <div class="eyebrow">TEMPLATE STUDIO · 检查表模板</div>
            <h1>检查表模板</h1>
            <p class="page-desc">上传 Word / Excel / PDF 检查表，自动识别表格列并把同一大项下的多问拆成可勾选的核查子问题。</p>
          </div>
          <div class="page-actions">
            <button class="btn primary" :disabled="parsing" @click="chooseFile">
              <sa-icon :name="parsing ? 'refresh' : 'upload'" :class="{ spin: parsing }"/>{{ parsing ? '正在解析…' : '上传检查表' }}
            </button>
            <input ref="fileInput" type="file" accept=".pdf,.docx,.xlsx,.xlsm" hidden @change="onFileChange">
          </div>
        </header>

        <div class="upload-zone" :class="{ dragging: dragging, parsing: parsing }" role="button" tabindex="0"
             :aria-disabled="parsing ? 'true' : 'false'" aria-label="上传检查表：选择文件，或将 PDF / Word / Excel 文件拖拽到此处"
             @click="chooseFile" @keydown.enter.self.prevent="chooseFile" @keydown.space.self.prevent="chooseFile"
             @dragover.prevent="onDragOver" @dragleave="onDragLeave" @drop.prevent="onDrop">
          <div class="upload-icon"><sa-icon :name="parsing ? 'refresh' : 'upload'" :size="26" :class="{ spin: parsing }"/></div>
          <div class="upload-copy">
            <strong>{{ parsing ? '正在解析表格结构并拆解子问题…' : '上传检查表，自动拆解为结构化模板' }}</strong>
            <p>支持 Word（.docx）、Excel（.xlsx / .xlsm）、可选中文字的 PDF。识别“序号 / 分值 / 检查项目 / 检查记录 / 责任部门 / 责任人”，PDF 自动还原列宽折行。</p>
          </div>
          <span class="btn ghost upload-btn"><sa-icon name="folder"/>选择文件或拖拽到此处</span>
        </div>

        <div v-if="loadError" class="inline-alert error"><sa-icon name="alert-circle"/><span>{{ loadError }}</span><button class="text-btn" @click="load">重试</button></div>

        <div v-if="loading" class="skeleton-grid">
          <div class="skeleton-card" v-for="n in 3" :key="n"></div>
        </div>

        <div v-else-if="!templates.length" class="empty-state templates-empty">
          <div class="empty-illus"><sa-icon name="template" :size="34"/></div>
          <h3>模板库还是空的</h3>
          <p>上传第一份检查表后，会自动进入“可编辑预览”：你可以微调序号、分值和拆分后的子问题文本，再保存为可复用模板。</p>
          <div class="parse-hints">
            <span><sa-icon name="check" :size="14"/>序号可保留原表跳号，也可手动调整</span>
            <span><sa-icon name="check" :size="14"/>分值默认 5 分，可按表头或人工修改</span>
            <span><sa-icon name="check" :size="14"/>扫描图片版 PDF 需等第 3 阶段 OCR</span>
          </div>
        </div>

        <div v-else class="template-grid">
          <article class="tpl-card" v-for="t in templates" :key="t.template_id">
            <div class="tpl-card-top">
              <span class="source-badge" :class="'src-' + t.source_type">{{ sourceLabel(t.source_type) }}</span>
              <span class="tpl-date">更新于 {{ formatDateTime(t.updated_at) }}</span>
            </div>
            <h3>{{ t.name }}</h3>
            <p class="tpl-file" v-if="t.source_filename"><sa-icon name="template" :size="14"/>{{ t.source_filename }}</p>
            <p class="tpl-file muted" v-else>手动创建的检查表模板</p>
            <div class="tpl-stats">
              <div><strong>{{ t.item_count }}</strong><span>检查项</span></div>
              <div><strong>{{ t.sub_count }}</strong><span>子问题</span></div>
              <div><strong>{{ t.max_total_score }}</strong><span>默认满分</span></div>
            </div>
            <div v-if="t.warnings && t.warnings.length" class="tpl-warning"><sa-icon name="info" :size="14"/>{{ t.warnings[0] }}</div>
            <div class="tpl-card-actions">
              <button class="btn primary small" @click="$emit('new-record', t.template_id)"><sa-icon name="plus" :size="15"/>新建任务</button>
              <button class="btn ghost small" @click="editTemplate(t)"><sa-icon name="edit" :size="15"/>编辑模板</button>
              <button type="button" class="icon-btn danger-hover" title="删除模板" :aria-label="'删除模板“' + t.name + '”'" @click="deleteTemplate(t)"><sa-icon name="trash" :size="16"/></button>
            </div>
          </article>
        </div>

        <!-- 可编辑预览弹窗 -->
        <div v-if="editorOpen && editing" class="modal-backdrop editor-backdrop">
          <div class="modal tpl-editor-modal" role="dialog" aria-modal="true" aria-label="模板可编辑预览" v-dialog="closeEditor">
            <div class="modal-head tpl-editor-head">
              <div class="tpl-editor-title">
                <div class="eyebrow">PARSED PREVIEW · 可编辑预览</div>
                <h2>{{ editing.template_id ? '编辑检查表模板' : '确认解析结果' }}</h2>
              </div>
              <div class="editor-stat-chips">
                <span><strong>{{ editorStats.items }}</strong> 检查项</span>
                <span><strong>{{ editorStats.subs }}</strong> 子问题</span>
                <span><strong>{{ editorStats.max }}</strong> 满分</span>
              </div>
              <button type="button" class="icon-btn" @click="closeEditor" title="关闭" aria-label="关闭模板编辑弹窗"><sa-icon name="x"/></button>
            </div>
            <div class="tpl-editor-bar">
              <div class="form-row inline-name">
                <label for="tplLibName">模板库名称</label>
                <input id="tplLibName" class="input" v-model="editing.name" maxlength="80" placeholder="如：供方调查表（通用）" data-autofocus>
              </div>
              <div class="form-row inline-name">
                <label for="tplDocName">模板文档名称（template_name）</label>
                <input id="tplDocName" class="input" v-model="editing.template_name" maxlength="60" placeholder="如：过程监督检查记录 / 供方调查表">
              </div>
              <div class="form-row inline-name">
                <label for="tplTitleFmt">标题格式（可选）</label>
                <input id="tplTitleFmt" class="input mono" v-model="editing.title_template" maxlength="120" placeholder="留空自动：{name} - {template}">
              </div>
              <div class="source-info" v-if="editing.source_filename">
                <span class="source-badge" :class="'src-' + editing.source_type">{{ sourceLabel(editing.source_type) }}</span>
                <span class="muted">{{ editing.source_filename }}</span>
              </div>
            </div>
            <div class="editor-alerts" v-if="editing.warnings && editing.warnings.length">
              <div class="inline-alert warn" v-for="(w, i) in editing.warnings" :key="i"><sa-icon name="alert-triangle"/><span>{{ w }}</span></div>
            </div>
            <div class="inline-alert error" v-if="editorError"><sa-icon name="alert-circle"/><span>{{ editorError }}</span></div>
            <div class="tpl-editor-body" ref="editList">
              <div class="edit-help"><sa-icon name="info" :size="15"/>修改序号不会自动重排其他项；保存时子问题编号（如 1-1、1-2）会按序号与顺序自动重排。点击“添加检查项”会优先补齐缺失的最小序号。</div>
              <div class="tpl-edit-item" v-for="(item, idx) in editing.items" :key="idx">
                <div class="tpl-edit-index">
                  <label :for="'tplItemNo' + idx">序号</label>
                  <input :id="'tplItemNo' + idx" type="number" class="input num" v-model.number="item.item_no" min="1" step="1">
                </div>
                <div class="tpl-edit-main">
                  <div class="tpl-edit-row">
                    <label class="inline-field">满分 <input type="number" class="input num" v-model.number="item.max_score" min="1" max="100" step="1" :aria-label="'第 ' + (idx + 1) + ' 个检查项满分'"> 分</label>
                    <span class="muted small">{{ validSubCount(item) }} 个有效子问题</span>
                    <button type="button" class="icon-btn danger-hover" title="删除检查项" :aria-label="'删除检查项 ' + (item.item_no || idx + 1)" @click="removeItem(idx)"><sa-icon name="trash" :size="16"/></button>
                  </div>
                  <div class="sub-edit-row" v-for="(sub, si) in item.sub_items" :key="si">
                    <span class="sub-no mono" aria-hidden="true">{{ item.item_no || '?' }}-{{ si + 1 }}</span>
                    <textarea class="input sub-textarea" rows="2" v-model="sub.text" placeholder="输入拆分后的子问题文本…" :aria-label="'检查项 ' + (item.item_no || idx + 1) + ' 的第 ' + (si + 1) + ' 个子问题'"></textarea>
                    <button type="button" class="icon-btn subtle" title="删除该子问题" :aria-label="'删除检查项 ' + (item.item_no || idx + 1) + ' 的第 ' + (si + 1) + ' 个子问题'" @click="removeSub(item, si)"><sa-icon name="x" :size="15"/></button>
                  </div>
                  <button class="text-btn add-sub" @click="addSub(item)"><sa-icon name="plus" :size="15"/>添加子问题</button>
                </div>
              </div>
              <button class="btn dashed add-item-btn" @click="addItem"><sa-icon name="plus"/>添加检查项</button>
            </div>
            <div class="modal-foot tpl-editor-foot">
              <span class="foot-note"><sa-icon name="info" :size="14"/>保存后可在“新建检查任务”中复用；原始文件不会被修改。</span>
              <div class="foot-right">
                <button class="btn ghost" @click="closeEditor" :disabled="saving">取消</button>
                <button class="btn primary" @click="saveEditor" :disabled="saving">
                  <sa-icon :name="saving ? 'refresh' : 'save'" :class="{ spin: saving }"/>{{ saving ? '正在保存…' : '保存为检查表模板' }}
                </button>
              </div>
            </div>
          </div>
        </div>
      </section>
    `,
  };
})();
