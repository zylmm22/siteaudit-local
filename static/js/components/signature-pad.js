/* 手写签名板：Canvas 指针绘制 -> 透明背景 PNG data URL */
(function () {
  const SA = window.SiteAudit;

  SA.components.SignaturePad = {
    name: 'SignaturePad',
    props: {
      open: { type: Boolean, default: false },
      roleLabel: { type: String, default: '' },
      initial: { type: String, default: '' },
    },
    emits: ['close', 'apply'],
    data() {
      return { hasStroke: false, drawing: false, ctx: null, last: null, cleared: false, canvasToken: 0 };
    },
    watch: {
      open(val) {
        if (val) this.$nextTick(() => this.initCanvas());
        else this.canvasToken += 1; // 关闭后使尚未完成的底稿 onload 失效，避免画到下一次打开的签字人画布
      },
    },
    methods: {
      initCanvas() {
        const canvas = this.$refs.canvas;
        if (!canvas) return;
        const rect = canvas.getBoundingClientRect();
        const dpr = window.devicePixelRatio || 1;
        canvas.width = Math.max(1, Math.round(rect.width * dpr));
        canvas.height = Math.max(1, Math.round(rect.height * dpr));
        const ctx = canvas.getContext('2d');
        ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
        ctx.lineWidth = 2.8;
        ctx.lineCap = 'round';
        ctx.lineJoin = 'round';
        ctx.strokeStyle = '#1b1b1b';
        this.ctx = ctx;
        this.hasStroke = false;
        this.drawing = false;
        this.cleared = false;
        const token = (this.canvasToken = (this.canvasToken || 0) + 1);
        // 已有签名图作为底稿，可继续修改；仅当仍处于同一次打开且未被清除时绘制
        if (this.initial && this.initial.indexOf('data:') === 0) {
          const img = new Image();
          img.onload = () => {
            if (!this.ctx || token !== this.canvasToken || this.cleared) return;
            const w = rect.width;
            const h = rect.height;
            const scale = Math.min(w / img.width, h / img.height);
            const dw = img.width * scale;
            const dh = img.height * scale;
            this.ctx.drawImage(img, (w - dw) / 2, (h - dh) / 2, dw, dh);
          };
          img.src = this.initial;
        }
      },
      pos(e) {
        const rect = this.$refs.canvas.getBoundingClientRect();
        return { x: e.clientX - rect.left, y: e.clientY - rect.top };
      },
      start(e) {
        if (!this.ctx) return;
        e.preventDefault();
        this.drawing = true;
        this.hasStroke = true;
        const p = this.pos(e);
        this.ctx.beginPath();
        this.ctx.moveTo(p.x, p.y);
        this.ctx.lineTo(p.x + 0.01, p.y + 0.01);
        this.ctx.stroke();
        this.last = p;
        if (this.$refs.canvas.setPointerCapture) {
          try { this.$refs.canvas.setPointerCapture(e.pointerId); } catch (err) { /* ignore */ }
        }
      },
      move(e) {
        if (!this.drawing || !this.ctx) return;
        e.preventDefault();
        const p = this.pos(e);
        const mid = { x: (this.last.x + p.x) / 2, y: (this.last.y + p.y) / 2 };
        this.ctx.beginPath();
        this.ctx.moveTo(this.last.x, this.last.y);
        this.ctx.quadraticCurveTo(this.last.x, this.last.y, mid.x, mid.y);
        this.ctx.stroke();
        this.last = p;
      },
      end() { this.drawing = false; },
      requestClose() { this.$emit('close'); },
      clear() {
        const canvas = this.$refs.canvas;
        if (!canvas || !this.ctx) return;
        this.ctx.save();
        this.ctx.setTransform(1, 0, 0, 1, 0, 0);
        this.ctx.clearRect(0, 0, canvas.width, canvas.height);
        this.ctx.restore();
        this.hasStroke = false;
        this.cleared = true; // 明确清除旧底稿：未重新落笔时“应用签名”不得把旧签名原样写回
      },
      apply() {
        if (!this.hasStroke) {
          if (this.initial && !this.cleared) this.$emit('apply', this.initial);
          return;
        }
        const canvas = this.$refs.canvas;
        const out = document.createElement('canvas');
        // 按画布实际宽高比导出（仅限制最大宽度），避免把宽屏/窄屏画布压扁变形。
        const scale = Math.min(1, 1200 / Math.max(1, canvas.width));
        out.width = Math.max(1, Math.round(canvas.width * scale));
        out.height = Math.max(1, Math.round(canvas.height * scale));
        const octx = out.getContext('2d');
        octx.drawImage(canvas, 0, 0, out.width, out.height);
        this.$emit('apply', out.toDataURL('image/png'));
      },
    },
    template: `
      <div v-if="open" class="modal-backdrop sig-backdrop" @mousedown.self="$emit('close')">
        <div class="modal sig-modal" role="dialog" aria-modal="true" :aria-label="roleLabel + ' 手写签名'" v-dialog="requestClose">
          <div class="modal-head">
            <div><div class="eyebrow">HANDWRITTEN SIGNATURE</div><h2>{{ roleLabel }} · 手写签名</h2></div>
            <button type="button" class="icon-btn" data-autofocus @click="$emit('close')" title="关闭" aria-label="关闭手写签名弹窗"><sa-icon name="x"/></button>
          </div>
          <div class="modal-body">
            <p class="hint sig-hint" id="sigPadHint">请使用鼠标、触摸屏或手写笔在下方框内签名。导出 Word / PDF 时会优先使用此手写签名图片。</p>
            <div class="sig-canvas-wrap">
              <canvas ref="canvas" class="sig-canvas" role="img" :aria-label="roleLabel + ' 手写签名区域（鼠标、触摸屏或手写笔绘制）'" aria-describedby="sigPadHint"
                      @pointerdown="start" @pointermove="move" @pointerup="end" @pointercancel="end" @pointerleave="end"></canvas>
              <div class="sig-baseline" aria-hidden="true"><span>签名区域</span></div>
            </div>
          </div>
          <div class="modal-foot">
            <button type="button" class="btn ghost" @click="clear"><sa-icon name="rotate-ccw"/>清除重写</button>
            <div class="foot-right">
              <button type="button" class="btn ghost" @click="$emit('close')">取消</button>
              <button type="button" class="btn primary" :disabled="!hasStroke && (!initial || cleared)" @click="apply"><sa-icon name="check"/>应用签名</button>
            </div>
          </div>
        </div>
      </div>
    `,
  };
})();
