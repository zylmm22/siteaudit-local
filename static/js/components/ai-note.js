/* 第 3 阶段：AI 只读参考区（浅蓝标识 + 一键采纳）
   供 NC 卡片与检查项共用：展示 ai_ocr_note / ai_vision_note，绝不直接写入人工描述，
   由审核员点击“覆盖填入描述 / 追加到描述末尾”后再人工微调。 */
(function () {
  const SA = window.SiteAudit;

  SA.components.AiNoteBox = {
    name: 'AiNoteBox',
    props: {
      ocrNote: { type: String, default: '' },
      visionNote: { type: String, default: '' },
      busy: { type: Boolean, default: false },
    },
    emits: ['adopt'],
    computed: {
      ocrLevel() { return SA.aiNoteLevel(this.ocrNote); },
      ocrLines() { return SA.aiNoteLines(this.ocrNote); },
    },
    methods: {
      emitAdopt(field, kind) {
        this.$emit('adopt', { field, kind });
      },
    },
    template: `
      <div v-if="ocrNote || visionNote" class="ai-ref" :class="ocrLevel ? ('ref-' + ocrLevel) : 'ref-plain'">
        <div class="ai-ref-head">
          <span class="ai-ref-badge"><sa-icon name="sparkles" :size="13"/>AI 参考 · 只读</span>
          <span class="ai-ref-hint">仅供参考，不会自动改写人工描述</span>
        </div>
        <div v-if="ocrNote" class="ai-ref-block">
          <div class="ai-ref-label"><sa-icon name="file-check" :size="12"/>OCR / 纸质记录参考</div>
          <div class="ai-ref-text">
            <span v-for="(ln, i) in ocrLines" :key="i" class="ai-line" :class="ln.level ? ('lvl-' + ln.level) : ''">{{ ln.text || ' ' }}</span>
          </div>
          <div class="ai-ref-actions">
            <button type="button" class="ai-adopt primary" :disabled="busy" @click="emitAdopt('ocr', 'replace')"><sa-icon name="edit" :size="12"/>覆盖填入描述</button>
            <button type="button" class="ai-adopt" :disabled="busy" @click="emitAdopt('ocr', 'append')">追加到描述末尾</button>
          </div>
        </div>
        <div v-if="visionNote" class="ai-ref-block">
          <div class="ai-ref-label"><sa-icon name="eye" :size="12"/>AI 视觉审核参考</div>
          <div class="ai-ref-text">
            <span class="ai-line">{{ visionNote }}</span>
          </div>
          <div class="ai-ref-actions">
            <button type="button" class="ai-adopt primary" :disabled="busy" @click="emitAdopt('vision', 'replace')"><sa-icon name="edit" :size="12"/>覆盖填入描述</button>
            <button type="button" class="ai-adopt" :disabled="busy" @click="emitAdopt('vision', 'append')">追加到描述末尾</button>
          </div>
        </div>
      </div>
    `,
  };
})();
