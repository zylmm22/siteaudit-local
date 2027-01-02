/* 第 4 阶段：PC 端 NC 整改评审对比台（仿 IATF CARA 评审体验）
   - 左侧 NC 列表（待整改 / 待评审 / 驳回重改 / 已接受关闭）
   - 右侧并排对比：左“整改前 · 现场证据” / 右“整改后 · 责任部门回执”
   - 点击任意照片打开同步放大对比弹窗（两侧同时放大 / 还原）
   - 审核员输入评审意见，点击【接受并关闭】或【驳回重改】；结论变更后由父组件自动保存
   - 全部 NC 接受关闭后，可将主任务标记为 closed（已闭环 / 已归档） */
(function () {
  const SA = window.SiteAudit;

  SA.components.RectifyReview = {
    name: 'RectifyReview',
    props: {
      record: { type: Object, required: true },
      recordId: { type: String, required: true },
      busy: { type: Boolean, default: false },
    },
    emits: ['dirty', 'decided', 'generate', 'import-files', 'close-record'],
    data() {
      return {
        selectedId: '',
        compare: { open: false, before: null, after: null, zoomed: false },
      };
    },
    computed: {
      ncs() { return (this.record && this.record.nc_records) || []; },
      counts() {
        const c = { total: this.ncs.length, accepted: 0, rejected: 0, pending: 0 };
        this.ncs.forEach((nc) => {
          const d = (nc.review && nc.review.decision) || 'pending';
          if (d === 'accepted') c.accepted += 1;
          else if (d === 'rejected') c.rejected += 1;
          else c.pending += 1;
        });
        return c;
      },
      allClosed() { return this.ncs.length > 0 && this.ncs.every((nc) => nc.review && nc.review.decision === 'accepted'); },
      openNcCount() { return this.ncs.filter((nc) => !(nc.review && nc.review.decision === 'accepted')).length; },
      isTaskClosed() { return !!(this.record && this.record.meta && this.record.meta.status === 'closed'); },
      progressPct() {
        if (!this.ncs.length) return 0;
        return Math.round(this.counts.accepted / this.ncs.length * 100);
      },
      selected() {
        return this.ncs.find((nc) => nc.nc_id === this.selectedId) || this.ncs[0] || null;
      },
      selectedReview() {
        const nc = this.selected;
        return (nc && nc.review) || { decision: 'pending', comment: '', close_date: '' };
      },
      beforePhotos() { return (this.selected && this.selected.photos_before) || []; },
      afterPhotos() {
        const rect = this.selected && this.selected.rectification;
        return (rect && Array.isArray(rect.photos_after) && rect.photos_after) || [];
      },
      todayText() { return SA.todayISO(); },
    },
    watch: {
      recordId() { this.selectedId = ''; this.closeCompare(); },
      ncs: {
        immediate: true,
        handler(list) {
          if (!Array.isArray(list) || !list.length) { this.selectedId = ''; return; }
          // 旧记录/外部导入的 NC 可能缺少 review 字段：渲染前统一补齐，避免 v-model 读取 undefined.comment 崩溃。
          list.forEach((nc) => {
            if (nc && (!nc.review || typeof nc.review !== 'object')) {
              nc.review = { decision: 'pending', comment: '', close_date: '' };
            }
          });
          if (!list.some((nc) => nc.nc_id === this.selectedId)) this.selectedId = this.pickDefault(list);
        },
      },
    },
    // 对比弹窗的 Esc 关闭、焦点陷阱与焦点归还由全局 v-dialog 指令统一处理（见 utils.js）
    methods: {
      pickDefault(list) {
        const rejected = list.find((nc) => nc.review && nc.review.decision === 'rejected');
        if (rejected) return rejected.nc_id;
        const pending = list.find((nc) => !(nc.review && nc.review.decision === 'accepted'));
        return (pending || list[0]).nc_id;
      },
      select(ncId) {
        this.selectedId = ncId;
        this.closeCompare();
      },
      rectHasContent(nc) {
        const r = (nc && nc.rectification) || {};
        return !!((r.measures && r.measures.trim()) || r.finish_date || (r.photos_after && r.photos_after.length) || (r.resp_sign && r.resp_sign.trim()));
      },
      statusLabel(nc) {
        const d = (nc.review && nc.review.decision) || 'pending';
        if (d === 'accepted') return '已接受关闭';
        if (d === 'rejected') return '驳回重改';
        return this.rectHasContent(nc) ? '待评审' : '待整改';
      },
      statusClass(nc) {
        const d = (nc.review && nc.review.decision) || 'pending';
        return d === 'accepted' ? 'closed' : (d === 'rejected' ? 'rejected' : 'pending');
      },
      decisionLabel(decision) {
        return { pending: '待评审', accepted: '接受关闭', rejected: '驳回重改' }[decision || 'pending'] || '待评审';
      },
      linkLabel(nc) {
        if (!nc) return '';
        if (nc.linked_item_no === null || nc.linked_item_no === undefined) return '未关联检查项';
        let label = '关联第 ' + nc.linked_item_no + ' 项';
        if (nc.linked_sub_id) label += ' · 子项 ' + nc.linked_sub_id;
        return label;
      },
      isOverdue(nc) {
        if (!nc || !nc.due_date) return false;
        if (nc.review && nc.review.decision === 'accepted') return false;
        return nc.due_date < SA.todayISO();
      },
      overdueText(nc) {
        if (!this.isOverdue(nc)) return '';
        const a = Date.parse(nc.due_date + 'T00:00:00');
        const b = Date.parse(SA.todayISO() + 'T00:00:00');
        const days = Math.round((b - a) / 86400000);
        return days > 0 ? '（已超期 ' + days + ' 天）' : '（已超期）';
      },
      isImageSig(sig) { return typeof sig === 'string' && /^data:image\/(?:png|jpe?g|webp);base64,[A-Za-z0-9+/]+={0,2}$/.test(sig); },
      openCompareByBefore(index) {
        const before = this.beforePhotos[index] || null;
        const after = this.afterPhotos[index] || this.afterPhotos[0] || null;
        this.compare = { open: true, before, after, zoomed: false };
      },
      openCompareByAfter(index) {
        const after = this.afterPhotos[index] || null;
        const before = this.beforePhotos[index] || this.beforePhotos[0] || null;
        this.compare = { open: true, before, after, zoomed: false };
      },
      closeCompare() { this.compare = { open: false, before: null, after: null, zoomed: false }; },
      toggleZoom() { if (this.compare.open) this.compare.zoomed = !this.compare.zoomed; },
      snapshotDecision(nc) {
        if (!nc.review || typeof nc.review !== 'object') nc.review = { decision: 'pending', comment: '', close_date: '' };
        return {
          decision: nc.review.decision || 'pending',
          closeDate: nc.review.close_date || '',
          status: (this.record && this.record.meta && this.record.meta.status) || 'draft',
        };
      },
      accept(nc) {
        if (this.busy || !nc) return;
        const previous = this.snapshotDecision(nc);
        nc.review.decision = 'accepted';
        nc.review.close_date = SA.todayISO();
        this.$emit('dirty');
        this.$emit('decided', { ncId: nc.nc_id, decision: 'accepted', closeDate: nc.review.close_date, previous });
      },
      reject(nc) {
        if (this.busy || !nc) return;
        const previous = this.snapshotDecision(nc);
        const comment = String(nc.review.comment || '').trim();
        if (!comment) {
          if (this.$root && this.$root.toast) this.$root.toast('驳回重改前请先填写评审意见（驳回原因），便于责任部门针对性整改。', 'warn', 4200);
          return;
        }
        nc.review.decision = 'rejected';
        nc.review.close_date = '';
        this.$emit('dirty');
        this.$emit('decided', { ncId: nc.nc_id, decision: 'rejected', previous });
      },
      resetDecision(nc) {
        if (this.busy || !nc) return;
        const previous = this.snapshotDecision(nc);
        nc.review.decision = 'pending';
        nc.review.close_date = '';
        this.$emit('dirty');
        this.$emit('decided', { ncId: nc.nc_id, decision: 'pending', previous });
      },
      onCommentInput() { this.$emit('dirty'); },
      requestGenerate() { if (!this.busy) this.$emit('generate'); },
      requestClose() { if (!this.busy) this.$emit('close-record'); },
      onFiles(e) {
        const files = Array.from(e.target.files || []);
        e.target.value = '';
        if (files.length) this.$emit('import-files', files);
      },
    },
    template: `
      <section class="review-board">
        <div class="review-summary">
          <div class="review-summary-left">
            <div class="eyebrow">RECTIFICATION REVIEW · 整改闭环</div>
            <h2>NC 整改评审对比台</h2>
            <p>逐项对照整改前现场证据与责任部门回执：接受关闭自动记录当天为关闭日期；驳回重改保留驳回意见，再次生成分发包时仅打包待评审 / 被驳回的 NC。</p>
          </div>
          <div class="review-summary-stats">
            <div class="rs-stat"><strong>{{ counts.total }}</strong><span>NC 总数</span></div>
            <div class="rs-stat ok"><strong>{{ counts.accepted }}</strong><span>已接受关闭</span></div>
            <div class="rs-stat warn"><strong>{{ counts.pending }}</strong><span>待整改 / 待评审</span></div>
            <div class="rs-stat danger"><strong>{{ counts.rejected }}</strong><span>驳回重改</span></div>
          </div>
          <div class="review-summary-actions">
            <button type="button" class="btn primary" :disabled="busy || !openNcCount" @click="requestGenerate" :title="openNcCount ? '仅把待评审 / 被驳回的 NC 打包成免安装单文件 HTML，发给责任部门断网双击填报' : '当前没有待整改 / 待评审的 NC，无需生成分发包'"><sa-icon name="package" :size="16"/>生成整改分发包</button>
            <label class="btn secondary file-btn" :class="{ disabled: busy }" title="支持一次多选多份 .json / .xml 回执，按 nc_id 智能合并，不覆盖其他部门与主表数据" role="button" tabindex="0" :aria-disabled="busy ? 'true' : 'false'" aria-label="导入整改回执（可一次多选多份 JSON 或 XML）" @keydown.enter.self.prevent="$event.currentTarget.click()" @keydown.space.self.prevent="$event.currentTarget.click()">
              <input type="file" accept=".json,.xml,application/json,application/xml,text/xml" multiple tabindex="-1" :disabled="busy" @change="onFiles">
              <sa-icon name="upload" :size="16"/><span>{{ busy ? '处理中…' : '导入整改回执' }}</span>
            </label>
          </div>
        </div>

        <div v-if="ncs.length" class="review-progress-card">
          <div class="rpc-text"><strong>闭环进度</strong><span>已接受关闭 {{ counts.accepted }} / {{ ncs.length }} 项</span></div>
          <div class="rpc-bar" role="progressbar" aria-label="整改闭环进度" :aria-valuenow="progressPct" aria-valuemin="0" aria-valuemax="100"><span :style="{ width: progressPct + '%' }"></span></div>
          <div class="rpc-pct">{{ progressPct }}%</div>
        </div>

        <div v-if="allClosed" class="review-closed-banner" :class="{ done: isTaskClosed }">
          <div class="rcb-icon"><sa-icon :name="isTaskClosed ? 'shield' : 'check'" :size="22"/></div>
          <div class="rcb-text">
            <strong>{{ isTaskClosed ? '主任务已闭环归档' : '全部 NC 已接受关闭，整改闭环完成' }}</strong>
            <span v-if="isTaskClosed">主任务状态为 closed（已归档），可直接导出最终 Word / PDF 归档（含整改前后对比图）。</span>
            <span v-else>所有不符合项均已通过评审关闭，可将主任务标记为 closed（已闭环 / 已归档），随后导出最终 Word / PDF 归档。</span>
          </div>
          <button v-if="!isTaskClosed" type="button" class="btn primary small review-close-task-btn" :disabled="busy" @click="requestClose"><sa-icon name="shield" :size="15"/>将主任务标记为已闭环</button>
        </div>

        <div v-if="!ncs.length" class="review-empty">
          <div class="review-empty-icon"><sa-icon name="shield" :size="32"/></div>
          <h3>当前任务没有不符合项（NC）</h3>
          <p>无需整改评审。可在“检查记录”视图继续检查，或直接导出 Word / PDF 归档。</p>
        </div>

        <div v-else class="review-layout">
          <aside class="review-rail" aria-label="不符合项列表">
            <div class="review-rail-title"><span>不符合项列表</span><span class="count-badge">{{ ncs.length }}</span></div>
            <button type="button" v-for="nc in ncs" :key="nc.nc_id" class="review-rail-item" :class="[{ active: nc.nc_id === selectedId }, 'st-' + statusClass(nc)]" :aria-current="nc.nc_id === selectedId ? 'true' : null" @click="select(nc.nc_id)">
              <div class="rri-top">
                <span class="mono rri-id">{{ nc.nc_id }}</span>
                <span class="sev-pill" :class="'sev-' + severityClass(nc.severity)">{{ nc.severity || '一般' }}</span>
              </div>
              <div class="rri-desc">{{ nc.description || '（未填写问题描述）' }}</div>
              <div class="rri-bottom">
                <span class="rri-owner">{{ nc.resp_dept || '未指定部门' }} · {{ nc.resp_person || '未指定责任人' }}</span>
                <span class="rri-status" :class="statusClass(nc)">{{ statusLabel(nc) }}</span>
              </div>
            </button>
          </aside>

          <div class="review-detail" v-if="selected">
            <div class="review-detail-head">
              <div class="rdh-main">
                <div class="rdh-title">
                  <span class="mono rdh-id">{{ selected.nc_id }}</span>
                  <span class="sev-pill" :class="'sev-' + severityClass(selected.severity)">{{ selected.severity || '一般' }}</span>
                  <span class="rri-status" :class="statusClass(selected)">{{ statusLabel(selected) }}</span>
                </div>
                <div class="rdh-meta">
                  <span><sa-icon name="link" :size="13"/>{{ linkLabel(selected) }}</span>
                  <span><sa-icon name="building" :size="13"/>{{ selected.resp_dept || '未指定责任部门' }} / {{ selected.resp_person || '未指定责任人' }}</span>
                  <span :class="{ overdue: isOverdue(selected) }"><sa-icon name="calendar" :size="13"/>整改期限：{{ selected.due_date || '未设定' }}{{ overdueText(selected) }}</span>
                </div>
              </div>
            </div>

            <div v-if="selected.review && selected.review.decision === 'rejected'" class="review-reject-note">
              <sa-icon name="alert-triangle" :size="18"/>
              <div><strong>上轮评审驳回意见</strong><span>{{ selected.review.comment || '（审核员未填写具体驳回意见）' }}</span></div>
            </div>

            <div class="review-compare-grid">
              <section class="review-pane before-pane">
                <div class="pane-head">
                  <span class="pane-tag before">整改前 · 检查现场证据</span>
                  <span class="pane-count">{{ beforePhotos.length }} 张照片</span>
                </div>
                <div class="pane-block">
                  <div class="pane-label">问题描述（不符合事实）</div>
                  <p class="pane-desc" :class="{ empty: !selected.description }">{{ selected.description || '（未填写问题描述）' }}</p>
                </div>
                <div class="pane-block">
                  <div class="pane-label">整改前现场照片 <small>点击照片可同步放大对比</small></div>
                  <div v-if="beforePhotos.length" class="review-photo-grid">
                    <button type="button" class="review-photo" v-for="(p, i) in beforePhotos" :key="p.id" @click="openCompareByBefore(i)" :title="'点击与整改后照片同步放大对比：' + p.filename">
                      <img :src="photoUrl(p)" :alt="p.filename">
                      <span class="review-photo-cap">{{ p.filename }}</span>
                      <span class="review-zoom-hint"><sa-icon name="zoom-in" :size="12"/>对比放大</span>
                    </button>
                  </div>
                  <div v-else class="review-no-photo"><sa-icon name="image" :size="18"/><span>检查时未上传整改前现场照片</span></div>
                </div>
              </section>

              <section class="review-pane after-pane">
                <div class="pane-head">
                  <span class="pane-tag after">整改后 · 责任部门回执</span>
                  <span class="pane-count">{{ afterPhotos.length }} 张照片</span>
                </div>
                <template v-if="rectHasContent(selected)">
                  <div class="pane-block">
                    <div class="pane-label">整改措施说明</div>
                    <p class="pane-desc measures">{{ (selected.rectification && selected.rectification.measures) || '（未填写整改措施）' }}</p>
                  </div>
                  <div class="pane-kv-row">
                    <div class="pane-block">
                      <div class="pane-label">整改完成日期</div>
                      <p class="pane-finish"><sa-icon name="calendar" :size="14"/>{{ (selected.rectification && selected.rectification.finish_date) || '未填写' }}</p>
                    </div>
                    <div class="pane-block">
                      <div class="pane-label">责任人电子签名</div>
                      <div class="review-sign-box" v-if="isImageSig(selected.rectification && selected.rectification.resp_sign)">
                        <img :src="selected.rectification.resp_sign" alt="责任人电子签名">
                      </div>
                      <p class="pane-sign-text" v-else>{{ (selected.rectification && selected.rectification.resp_sign) || '未签署' }}</p>
                    </div>
                  </div>
                  <div class="pane-block">
                    <div class="pane-label">整改后对比照片 <small>点击照片可同步放大对比</small></div>
                    <div v-if="afterPhotos.length" class="review-photo-grid">
                      <button type="button" class="review-photo" v-for="(p, j) in afterPhotos" :key="p.id" @click="openCompareByAfter(j)" :title="'点击与整改前照片同步放大对比：' + p.filename">
                        <img :src="photoUrl(p)" :alt="p.filename">
                        <span class="review-photo-cap">{{ p.filename }}</span>
                        <span class="review-zoom-hint"><sa-icon name="zoom-in" :size="12"/>对比放大</span>
                      </button>
                    </div>
                    <div v-else class="review-no-photo"><sa-icon name="image" :size="18"/><span>责任部门尚未提交整改后对比照片</span></div>
                  </div>
                </template>
                <div v-else class="review-pending-rect">
                  <sa-icon name="clock" :size="24"/>
                  <strong>责任部门尚未提交整改回执</strong>
                  <span>点击“生成整改分发包”导出免安装 HTML 发给责任部门离线填报；收到回执文件后在此点击“导入整改回执”（可一次多选多份）。</span>
                </div>
              </section>
            </div>

            <section class="review-decision-box" :class="'dec-' + ((selected.review && selected.review.decision) || 'pending')">
              <div class="rdb-head">
                <div>
                  <div class="eyebrow">REVIEWER DECISION</div>
                  <h3>审核员评审结论</h3>
                </div>
                <div class="rdb-current">
                  <span>当前结论</span>
                  <strong>{{ decisionLabel(selected.review && selected.review.decision) }}</strong>
                  <span v-if="selected.review && selected.review.decision === 'accepted' && selected.review.close_date">关闭日期：{{ selected.review.close_date }}</span>
                </div>
              </div>
              <label class="field-label" for="reviewComment">评审意见 <small v-if="selected.review && selected.review.decision === 'rejected'">（可修改后再次驳回；驳回重改必须填写原因）</small></label>
              <textarea id="reviewComment" class="textarea review-comment" rows="3" v-model="selectedReview.comment" :disabled="busy" @input="onCommentInput" placeholder="接受关闭的理由（如：现场验证整改有效，同意关闭），或驳回重改的具体意见…"></textarea>
              <div class="rdb-actions">
                <button type="button" class="btn review-accept-btn" :disabled="busy || (selected.review && selected.review.decision === 'accepted')" @click="accept(selected)">
                  <sa-icon name="check" :size="16"/>{{ selected.review && selected.review.decision === 'accepted' ? '已接受并关闭' : '接受并关闭' }}
                </button>
                <button type="button" class="btn review-reject-btn" :disabled="busy" @click="reject(selected)">
                  <sa-icon name="x" :size="16"/>{{ selected.review && selected.review.decision === 'rejected' ? '再次驳回重改' : '驳回重改' }}
                </button>
                <button v-if="selected.review && selected.review.decision !== 'pending'" type="button" class="text-btn" :disabled="busy" @click="resetDecision(selected)">
                  <sa-icon name="rotate-ccw" :size="14"/>撤回结论，重置为待评审
                </button>
                <span class="rdb-hint"><sa-icon name="info" :size="13"/>点击结论后自动保存；接受关闭时自动记录当天（{{ todayText }}）为关闭日期。</span>
              </div>
            </section>
          </div>
        </div>

        <!-- 整改前后同步放大对比弹窗 -->
        <div v-if="compare.open" class="review-compare-modal" role="dialog" aria-modal="true" aria-label="整改前后照片对比" v-dialog="closeCompare" @click.self="closeCompare">
          <div class="rcm-box">
            <div class="rcm-head">
              <div>
                <div class="eyebrow">BEFORE / AFTER COMPARISON</div>
                <h3>{{ selected ? selected.nc_id : '' }} · 整改前后同步对比</h3>
              </div>
              <div class="rcm-tools">
                <button type="button" class="btn small ghost" data-autofocus :aria-pressed="compare.zoomed ? 'true' : 'false'" @click="toggleZoom"><sa-icon name="zoom-in" :size="15"/>{{ compare.zoomed ? '还原大小' : '同步放大' }}</button>
                <button type="button" class="icon-btn" title="关闭对比" aria-label="关闭照片对比弹窗" @click="closeCompare"><sa-icon name="x"/></button>
              </div>
            </div>
            <div class="rcm-body" :class="{ zoomed: compare.zoomed }">
              <figure class="rcm-pane before">
                <figcaption><span class="pane-tag before">整改前</span><span class="rcm-name">{{ compare.before ? compare.before.filename : '无整改前照片' }}</span></figcaption>
                <div class="rcm-img-wrap" role="button" tabindex="0" :aria-label="(compare.zoomed ? '还原' : '同步放大') + '整改前后对比照片'" :aria-pressed="compare.zoomed ? 'true' : 'false'" @click="toggleZoom" @keydown.enter.prevent="toggleZoom" @keydown.space.prevent="toggleZoom" :title="compare.zoomed ? '点击还原大小' : '点击同步放大'">
                  <img v-if="compare.before" :src="photoUrl(compare.before)" alt="整改前照片">
                  <div v-else class="rcm-empty"><sa-icon name="image" :size="26"/><span>无整改前照片</span></div>
                </div>
              </figure>
              <div class="rcm-vs" aria-hidden="true">VS</div>
              <figure class="rcm-pane after">
                <figcaption><span class="pane-tag after">整改后</span><span class="rcm-name">{{ compare.after ? compare.after.filename : '尚未提交整改后照片' }}</span></figcaption>
                <div class="rcm-img-wrap" role="button" tabindex="0" :aria-label="(compare.zoomed ? '还原' : '同步放大') + '整改前后对比照片'" :aria-pressed="compare.zoomed ? 'true' : 'false'" @click="toggleZoom" @keydown.enter.prevent="toggleZoom" @keydown.space.prevent="toggleZoom" :title="compare.zoomed ? '点击还原大小' : '点击同步放大'">
                  <img v-if="compare.after" :src="photoUrl(compare.after)" alt="整改后照片">
                  <div v-else class="rcm-empty"><sa-icon name="image" :size="26"/><span>尚未提交整改后照片</span></div>
                </div>
              </figure>
            </div>
            <div class="rcm-foot"><sa-icon name="info" :size="14"/>点击任意一侧照片或“同步放大”按钮，可同时放大 / 还原两侧照片进行细节对比；按 Esc 或点击遮罩关闭。</div>
          </div>
        </div>
      </section>
    `,
  };
})();
