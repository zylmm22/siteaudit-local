/* 仿 IATF CARA 风格的不符合项（NC）卡片 —— 【检查记录】视图专用
   第 4 阶段修复 4：检查记录标签页仅保留现场检查/取证相关内容：
   NC 编号与状态、关联子项、严重程度、不符合事实描述、整改前现场照片（含 AI 识图）、责任信息、整改期限与 AI 参考区。
   整改措施、整改后照片对比、责任方签字与接受/驳回评审统一在【整改评审】标签页（rectify-review.js）中进行。 */
(function () {
  const SA = window.SiteAudit;

  SA.components.NcCard = {
    name: 'NcCard',
    props: {
      nc: { type: Object, required: true },
      record: { type: Object, required: true },
      uploadingKind: { type: String, default: '' },
      aiBusy: { type: String, default: '' },
      aiDeep: { type: Boolean, default: false },
    },
    emits: ['dirty', 'remove', 'upload', 'remove-photo', 'preview', 'sync-resp', 'ai-run', 'toggle-deep'],
    computed: {
      linked() {
        const item = (this.record.checklist_items || []).find((it) => it.item_no === this.nc.linked_item_no);
        if (!item) return { item: null, sub: null };
        const sub = (item.sub_items || []).find((s) => s.sub_id === this.nc.linked_sub_id) || null;
        return { item, sub };
      },
      orphan() {
        return !!(this.linked.item && this.linked.sub && this.linked.sub.status !== 'fail');
      },
      isAccepted() {
        return !!(this.nc.review && this.nc.review.decision === 'accepted');
      },
      isRejected() {
        return !!(this.nc.review && this.nc.review.decision === 'rejected');
      },
      statusLabel() {
        if (this.isAccepted) return '已接受关闭';
        if (this.isRejected) return '驳回重改';
        return '待整改';
      },
      statusClass() {
        if (this.isAccepted) return 'closed';
        if (this.isRejected) return 'rejected';
        return 'open';
      },
      linkLabel() {
        if (this.nc.linked_item_no === null || this.nc.linked_item_no === undefined) return '未关联检查项';
        let label = `第 ${this.nc.linked_item_no} 项`;
        if (this.nc.linked_sub_id) label += ` · 子项 ${this.nc.linked_sub_id}`;
        return label;
      },
      severities() { return ['一般', '严重', '观察项']; },
      aiModes() { return SA.AI_MODES || []; },
    },
    methods: {
      setSeverity(sev) {
        this.nc.severity = sev;
        this.$emit('dirty');
      },
      onFiles(e, kind) {
        const files = Array.from(e.target.files || []);
        e.target.value = '';
        if (files.length) this.$emit('upload', this.nc.nc_id, kind, files);
      },
      emitRemovePhoto(kind, photo) {
        this.$emit('remove-photo', this.nc.nc_id, kind, photo);
      },
      aiModeShort(key) { return SA.aiModeShort(key); },
      isBusy(photo, mode) {
        return this.aiBusy === SA.aiPhotoKey('nc', this.nc.nc_id, photo.id, mode);
      },
      onAiClick(photo, mode) {
        this.$emit('ai-run', this.nc.nc_id, photo, mode, mode === 'record_transcribe' && this.aiDeep);
      },
      toggleDeep() {
        this.$emit('toggle-deep');
      },
      /** 一键采纳 AI 参考到“不符合事实描述”（仅用户主动点击时写入，可再人工微调） */
      adoptAi(payload) {
        const field = payload && payload.field;
        const kind = payload && payload.kind;
        const note = String(field === 'vision' ? (this.nc.ai_vision_note || '') : (this.nc.ai_ocr_note || '')).trim();
        if (!note) return;
        const current = String(this.nc.description || '').trim();
        if (kind === 'replace') {
          if (current && current !== note && !window.confirm('将用 AI 参考内容覆盖当前人工描述，是否继续？')) return;
          this.nc.description = note;
        } else {
          const merged = SA.aiAdoptText(current, note, 'append');
          if (merged === current) {
            if (this.$root && this.$root.toast) this.$root.toast('描述中已包含该内容，未重复追加。', 'info', 2400);
            return;
          }
          this.nc.description = merged;
        }
        this.$emit('dirty');
        if (this.$root && this.$root.toast) this.$root.toast('已填入不符合事实描述，可继续人工微调后保存。', 'success', 2600);
      },
    },
    template: `
      <article class="nc-card" :class="{ 'is-closed': isAccepted, 'is-rejected': isRejected, 'is-orphan': orphan }" :data-nc="nc.nc_id">
        <div class="nc-accent"></div>
        <div class="nc-top">
          <div class="nc-id-row">
            <span class="sev-dot" :class="'sev-' + severityClass(nc.severity)"></span>
            <span class="nc-id mono">{{ nc.nc_id }}</span>
          </div>
          <button type="button" class="icon-btn subtle" title="移除这张 NC 卡片" :aria-label="'移除 NC 卡片 ' + nc.nc_id" @click="$emit('remove')"><sa-icon name="trash" :size="16"/></button>
        </div>
        <div class="nc-subline">
          <span class="nc-link"><sa-icon name="link" :size="13"/>{{ linkLabel }}</span>
          <span class="nc-status" :class="statusClass">{{ statusLabel }}</span>
        </div>

        <div v-if="orphan" class="nc-orphan-note">
          <sa-icon name="alert-triangle" :size="15"/>
          <span>关联子项已不再是不符合，已填写的卡片仍保留，可手动移除。</span>
        </div>

        <div class="nc-severity-row">
          <span class="mini-label">严重程度</span>
          <div class="sev-seg" role="group" :aria-label="nc.nc_id + ' 严重程度'">
            <button type="button" v-for="s in severities" :key="s" :class="{ active: nc.severity === s }" :aria-pressed="nc.severity === s ? 'true' : 'false'" @click="setSeverity(s)">{{ s }}</button>
          </div>
        </div>

        <div class="nc-field">
          <label class="field-label" :for="'ncDesc-' + nc.nc_id">不符合事实描述</label>
          <textarea :id="'ncDesc-' + nc.nc_id" class="textarea" rows="3" v-model="nc.description" @input="$emit('dirty')"
                    placeholder="描述现场观察到的事实、涉及批次 / 设备 / 文件版本，以及违反的要求…"></textarea>
        </div>

        <div class="nc-field">
          <div class="field-head nc-photo-head">
            <label class="field-label">现场照片（整改前）<span class="photo-count" v-if="nc.photos_before && nc.photos_before.length">{{ nc.photos_before.length }} 张</span></label>
            <button v-if="nc.photos_before && nc.photos_before.length" type="button" class="ai-deep-toggle" :class="{ active: aiDeep }" :aria-pressed="aiDeep ? 'true' : 'false'" title="开启后，“纸质记录转文字”改用本机视觉大模型深度识别（适用于手写潦草或复杂表格）" @click="toggleDeep">
              <sa-icon name="sparkles" :size="12"/>纸质记录深度识别（手写/复杂表格）
            </button>
          </div>
          <div class="ai-photo-list" v-if="nc.photos_before && nc.photos_before.length">
            <div class="ai-photo-item" v-for="p in nc.photos_before" :key="p.id">
              <div class="ai-photo-main">
                <div class="photo-thumb" role="button" tabindex="0" :aria-label="'预览照片 ' + p.filename" @click="$emit('preview', p)" @keydown.enter.self.prevent="$emit('preview', p)" @keydown.space.self.prevent="$emit('preview', p)">
                  <img :src="photoUrl(p)" :alt="p.filename">
                  <button type="button" class="photo-del" title="移除照片" :aria-label="'移除照片 ' + p.filename" @click.stop="emitRemovePhoto('before', p)"><sa-icon name="x" :size="12"/></button>
                </div>
                <div class="ai-photo-meta">
                  <span class="ai-photo-name" :title="p.filename">{{ p.filename }}</span>
                  <span class="ai-photo-state" :class="{ done: p.ai_modes && p.ai_modes.length }">{{ p.ai_modes && p.ai_modes.length ? ('已识别 · ' + p.ai_modes.map(aiModeShort).join(' / ')) : '待分析' }}</span>
                </div>
              </div>
              <div class="ai-photo-btns">
                <button type="button" v-for="m in aiModes" :key="m.key" class="ai-photo-btn" :class="['m-' + m.key, { active: isBusy(p, m.key), on: m.key === 'record_transcribe' && aiDeep }]" :disabled="!!aiBusy" :title="m.title" @click="onAiClick(p, m.key)">
                  <sa-icon :name="isBusy(p, m.key) ? 'refresh' : m.icon" :size="12" :class="{ spin: isBusy(p, m.key) }"/><span>{{ isBusy(p, m.key) ? m.busy : m.label }}</span>
                </button>
              </div>
            </div>
          </div>
          <label class="photo-add" :class="{ uploading: uploadingKind === 'before' }" role="button" tabindex="0" :aria-disabled="uploadingKind === 'before' ? 'true' : 'false'" :aria-label="'为 ' + nc.nc_id + ' 添加整改前现场照片'" @keydown.enter.self.prevent="$event.currentTarget.click()" @keydown.space.self.prevent="$event.currentTarget.click()">
            <input type="file" accept="image/*" multiple tabindex="-1" :disabled="uploadingKind === 'before'" @change="onFiles($event, 'before')">
            <sa-icon :name="uploadingKind === 'before' ? 'refresh' : 'camera'" :size="16" :class="{ spin: uploadingKind === 'before' }"/>
            <span>{{ uploadingKind === 'before' ? '正在上传…' : '添加现场照片' }}</span>
          </label>
        </div>

        <div class="nc-grid-3">
          <div class="nc-field">
            <label class="field-label" :for="'ncDept-' + nc.nc_id">责任部门</label>
            <input :id="'ncDept-' + nc.nc_id" class="input" v-model="nc.resp_dept" placeholder="如：品质部" @input="$emit('dirty'); $emit('sync-resp')">
          </div>
          <div class="nc-field">
            <label class="field-label" :for="'ncPerson-' + nc.nc_id">责任人</label>
            <input :id="'ncPerson-' + nc.nc_id" class="input" v-model="nc.resp_person" placeholder="姓名" @input="$emit('dirty'); $emit('sync-resp')">
          </div>
          <div class="nc-field">
            <label class="field-label" :for="'ncDue-' + nc.nc_id">整改期限</label>
            <input :id="'ncDue-' + nc.nc_id" class="input" type="date" v-model="nc.due_date" @input="$emit('dirty')">
          </div>
        </div>

        <ai-note-box v-if="nc.ai_ocr_note || nc.ai_vision_note" :ocr-note="nc.ai_ocr_note || ''" :vision-note="nc.ai_vision_note || ''" :busy="!!aiBusy" @adopt="adoptAi"></ai-note-box>
      </article>
    `,
  };
})();
