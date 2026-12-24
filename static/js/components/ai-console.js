/* 第 3 阶段：顶部 AI 状态与设置栏
   - 绿/红指示灯：RapidOCR 就绪、Ollama 已连接（当前模型）
   - 视觉模型下拉框（来自 /api/ai/status 的本机 /api/tags 模型列表）
   - “一键批量 AI 识别全部待分析照片”按钮 + 进度条 / 中断 / 重试失败
   - 系统设置弹窗：Ollama 地址、模型名称、超时、临期天数、两段可微调 Prompt */
(function () {
  const SA = window.SiteAudit;

  function emptyBatch() {
    return { running: false, total: 0, done: 0, ok: 0, failed: [], current: null, aborted: false, finished: false };
  }

  SA.components.AiConsole = {
    name: 'AiConsole',
    props: {
      record: { type: Object, default: null },
      batch: { type: Object, default: emptyBatch },
      aiBusy: { type: String, default: '' },
    },
    emits: ['batch-start', 'batch-cancel', 'batch-retry', 'batch-dismiss'],
    data() {
      return {
        status: null,
        loadingStatus: true,
        statusError: '',
        settings: null,
        defaults: null,
        showSettings: false,
        savingSettings: false,
        applyingModel: false,
        form: {
          ollama_url: '',
          vision_model: '',
          prompt_vision: '',
          prompt_transcribe: '',
          near_expiry_days: 30,
          request_timeout: 120,
        },
      };
    },
    computed: {
      pendingCount() { return SA.aiPendingPhotos(this.record).length; },
      rapidClass() {
        if (this.loadingStatus && !this.status) return 'pending';
        return this.status && this.status.rapidocr_ready ? 'ok' : 'bad';
      },
      ollamaClass() {
        if (this.loadingStatus && !this.status) return 'pending';
        if (!this.status || !this.status.ollama_online) return 'bad';
        return this.status.model_installed ? 'ok' : 'warn';
      },
      rapidText() {
        if (this.loadingStatus && !this.status) return 'RapidOCR 检测中…';
        if (this.statusError && !this.status) return 'RapidOCR 状态未知';
        return this.status && this.status.rapidocr_ready ? 'RapidOCR 就绪' : 'RapidOCR 未就绪';
      },
      ollamaText() {
        if (this.loadingStatus && !this.status) return 'Ollama 检测中…';
        if (this.statusError && !this.status) return 'Ollama 状态未知';
        const st = this.status;
        if (!st || !st.ollama_online) return 'Ollama 未连接';
        if (st.current_model && st.model_installed) return `Ollama 已连接（当前模型：${st.current_model}）`;
        if (st.current_model) return `Ollama 已连接（模型 ${st.current_model} 未下载）`;
        return 'Ollama 已连接（未选择视觉模型）';
      },
      modelOptions() { return (this.status && this.status.models) || []; },
      visionOptions() { return this.modelOptions.filter((m) => m.vision); },
      otherOptions() { return this.modelOptions.filter((m) => !m.vision); },
      configuredMissing() {
        return !!(this.settings && this.settings.vision_model && this.status && !this.status.model_installed);
      },
      batchRunning() { return !!(this.batch && this.batch.running); },
      batchShow() { return !!(this.batch && (this.batch.running || this.batch.finished)); },
      batchPct() {
        const b = this.batch || {};
        if (!b.total) return 0;
        return Math.max(0, Math.min(100, Math.round((Number(b.done) || 0) / b.total * 100)));
      },
      batchCurrentText() {
        const b = this.batch || {};
        if (!b.running) return '';
        if (b.aborted) return '正在中断：等待当前照片识别完成…';
        if (!b.current) return '正在准备批量识别…';
        const c = b.current;
        return `正在分析第 ${c.index}/${c.total} 张 · ${c.label} · ${SA.aiModeLabel(c.mode)}`;
      },
      batchSummaryText() {
        const b = this.batch || {};
        if (!b.finished) return '';
        const failed = (b.failed && b.failed.length) || 0;
        if (b.aborted) return `已中断：完成 ${b.done}/${b.total} 张（成功 ${b.ok} 张，失败 ${failed} 张），其余照片仍为待分析`;
        if (failed) return `批量识别完成：成功 ${b.ok} 张，失败 ${failed} 张，可点击“重试失败”`;
        return `批量识别完成：共 ${b.ok} 张照片全部成功`;
      },
    },
    mounted() {
      this.refresh();
    },
    methods: {
      modeLabel(key) { return SA.aiModeLabel(key); },
      async refresh(silent) {
        if (!silent) this.loadingStatus = true;
        try {
          const st = await SA.API.getAiStatus();
          this.status = st;
          this.statusError = '';
          if (st && st.settings) this.settings = st.settings;
        } catch (e) {
          this.statusError = e.message || 'AI 状态检测失败';
        } finally {
          this.loadingStatus = false;
        }
      },
      async openSettings() {
        this.showSettings = true;
        if (this.settings) this.form = Object.assign({}, this.settings);
        try {
          const res = await SA.API.getAiSettings();
          this.settings = res.settings;
          this.defaults = res.defaults;
          this.form = Object.assign({}, res.settings);
        } catch (e) {
          if (!this.settings && this.status && this.status.settings) {
            this.settings = this.status.settings;
            this.form = Object.assign({}, this.settings);
          }
          this.$root.toast('读取 AI 设置失败：' + (e.message || '未知错误'), 'error', 5000);
        }
      },
      closeSettings() {
        if (this.savingSettings) return;
        this.showSettings = false;
      },
      resetPrompt(which) {
        if (this.defaults && this.defaults[which]) this.form[which] = this.defaults[which];
      },
      async saveSettings() {
        if (this.savingSettings) return;
        this.savingSettings = true;
        try {
          const res = await SA.API.saveAiSettings({
            ollama_url: this.form.ollama_url,
            vision_model: this.form.vision_model,
            prompt_vision: this.form.prompt_vision,
            prompt_transcribe: this.form.prompt_transcribe,
            near_expiry_days: Number(this.form.near_expiry_days),
            request_timeout: Number(this.form.request_timeout),
          });
          this.settings = res.settings;
          if (res.defaults) this.defaults = res.defaults;
          this.showSettings = false;
          await this.refresh(true);
          this.$root.toast('AI 设置已保存并生效。', 'success', 2800);
        } catch (e) {
          this.$root.toast('保存 AI 设置失败：' + (e.message || '未知错误'), 'error', 6000);
        } finally {
          this.savingSettings = false;
        }
      },
      async applyModel() {
        if (!this.settings || this.applyingModel) return;
        this.applyingModel = true;
        try {
          const res = await SA.API.saveAiSettings({ vision_model: this.settings.vision_model || '' });
          this.settings = res.settings;
          if (res.defaults) this.defaults = res.defaults;
          await this.refresh(true);
          const cur = this.status && this.status.current_model;
          this.$root.toast(cur ? `已切换视觉模型：${cur}` : '已切换为自动推荐模型。', 'success', 2600);
        } catch (e) {
          this.$root.toast('切换模型失败：' + (e.message || '未知错误'), 'error', 5200);
          await this.refresh(true);
        } finally {
          this.applyingModel = false;
        }
      },
      startBatch() { this.$emit('batch-start'); },
      cancelBatch() { this.$emit('batch-cancel'); },
      retryFailed() { this.$emit('batch-retry'); },
    },
    template: `
      <section class="ai-console" aria-label="本地离线 AI 审核辅助">
        <div class="ai-console-main">
          <div class="ai-console-brand">
            <span class="ai-console-orb"><sa-icon name="sparkles" :size="17"/></span>
            <div class="ai-console-brand-text">
              <strong>本地 AI 审核辅助</strong>
              <small><sa-icon name="lock" :size="11"/>纯本机离线推理 · 照片不出机</small>
            </div>
          </div>
          <div class="ai-status-row">
            <span class="ai-pill" :class="rapidClass" :title="status && status.rapidocr_error ? status.rapidocr_error : 'RapidOCR 本地文字识别引擎（ONNX Runtime）'"><span class="ai-dot"></span>{{ rapidText }}</span>
            <span class="ai-pill" :class="ollamaClass" :title="status && status.ollama_error ? status.ollama_error : ('Ollama 地址：' + (status ? status.ollama_url : ''))"><span class="ai-dot"></span>{{ ollamaText }}</span>
            <label class="ai-model-quick" v-if="status && status.ollama_online && settings">
              <span>视觉模型</span>
              <select class="ai-model-select" v-model="settings.vision_model" :disabled="applyingModel" @change="applyModel" title="从本机 Ollama 已下载模型中选择多模态视觉模型">
                <option value="">自动推荐{{ status.recommended_model ? '（' + status.recommended_model + '）' : '' }}</option>
                <optgroup label="多模态视觉模型" v-if="visionOptions.length">
                  <option v-for="m in visionOptions" :key="m.name" :value="m.name">{{ m.name }}</option>
                </optgroup>
                <optgroup label="其他模型（可能不支持图片）" v-if="otherOptions.length">
                  <option v-for="m in otherOptions" :key="m.name" :value="m.name">{{ m.name }}</option>
                </optgroup>
                <option v-if="configuredMissing" :value="settings.vision_model">{{ settings.vision_model }}（未下载）</option>
              </select>
            </label>
          </div>
          <div class="ai-console-actions">
            <button type="button" class="ai-icon-btn" title="重新检测 RapidOCR 与 Ollama 状态" aria-label="重新检测本地 AI 引擎状态" :disabled="loadingStatus" @click="refresh()"><sa-icon name="refresh" :size="15" :class="{ spin: loadingStatus }"/></button>
            <button type="button" class="btn small ghost ai-settings-btn" @click="openSettings"><sa-icon name="settings" :size="15"/>AI 设置</button>
            <button type="button" class="btn small ai-batch-btn" :disabled="batchRunning || !pendingCount || !!aiBusy" :title="pendingCount ? '逐张串行识别，带实时进度，可随时中断' : '所有现场照片均已完成 AI 识别（可对单张照片再次运行其他模式）'" @click="startBatch">
              <sa-icon :name="batchRunning ? 'refresh' : 'sparkles'" :size="15" :class="{ spin: batchRunning }"/>一键批量 AI 识别全部待分析照片<span class="ai-count" v-if="pendingCount">（{{ pendingCount }}）</span>
            </button>
          </div>
        </div>

        <div v-if="statusError" class="ai-console-msg error"><sa-icon name="alert-triangle" :size="14"/><span>{{ statusError }}</span></div>
        <div v-else-if="status && status.ollama_online && !status.model_installed" class="ai-console-msg warn">
          <sa-icon name="alert-triangle" :size="14"/>
          <span v-if="status.current_model">当前配置的模型 {{ status.current_model }} 未在本机 Ollama 中找到，请在上方下拉框选择已下载的多模态模型。</span>
          <span v-else>本机 Ollama 未检测到多模态视觉模型，请先执行 <code>ollama pull qwen3-vl:8b</code>（或 qwen2.5vl:7b）后点击刷新。</span>
        </div>
        <div v-else-if="status && !status.rapidocr_ready" class="ai-console-msg warn">
          <sa-icon name="alert-triangle" :size="14"/><span>RapidOCR 未就绪：{{ status.rapidocr_error || '请确认 rapidocr-onnxruntime 已安装并重启服务' }}。仍可人工填写，或使用已连接的 Ollama 视觉模型。</span>
        </div>
        <div v-else-if="status && !status.ollama_online && pendingCount" class="ai-console-msg info">
          <sa-icon name="info" :size="14"/><span>Ollama 未连接时仍可用 RapidOCR 完成证件效期核验与纸质记录快速转录；“AI 看图写隐患”与深度转录需先启动本机 Ollama。</span>
        </div>

        <div class="ai-batch" v-if="batchShow">
          <div class="ai-batch-top">
            <div class="ai-batch-text">
              <sa-icon :name="batch.running ? 'cpu' : (batch.failed.length ? 'alert-triangle' : 'check')" :size="14" :class="{ spin: batch.running }"/>
              <span>{{ batchCurrentText || batchSummaryText }}</span>
            </div>
            <div class="ai-batch-tools">
              <span class="ai-batch-pct">{{ batchPct }}%</span>
              <button v-if="batch.running" type="button" class="btn tiny ai-stop-btn" :disabled="batch.aborted" @click="cancelBatch"><sa-icon name="stop" :size="13"/>{{ batch.aborted ? '正在中断…' : '中断' }}</button>
              <button v-if="!batch.running && batch.failed.length" type="button" class="btn tiny ai-retry-btn" @click="retryFailed"><sa-icon name="rotate-ccw" :size="13"/>重试失败（{{ batch.failed.length }}）</button>
              <button v-if="!batch.running" type="button" class="ai-icon-btn" title="收起批量结果" aria-label="收起批量识别结果" @click="$emit('batch-dismiss')"><sa-icon name="x" :size="14"/></button>
            </div>
          </div>
          <div class="ai-batch-bar" role="progressbar" aria-label="批量识别进度" :aria-valuenow="batchPct" aria-valuemin="0" aria-valuemax="100"><span :style="{ width: batchPct + '%' }"></span></div>
          <div v-if="batch.failed && batch.failed.length" class="ai-batch-fails">
            <div class="ai-batch-fail" v-for="(f, i) in batch.failed" :key="i">
              <strong>{{ f.label }} · {{ f.filename }} · {{ f.modeLabel || modeLabel(f.mode) }}</strong>
              <span>{{ f.error }}</span>
            </div>
          </div>
        </div>

        <div v-if="showSettings" class="modal-backdrop ai-settings-backdrop" @mousedown.self="closeSettings">
          <div class="modal ai-settings-modal" role="dialog" aria-modal="true" aria-label="本地 AI 设置" v-dialog="closeSettings">
            <div class="modal-head">
              <div><div class="eyebrow">LOCAL AI SETTINGS</div><h2>本地 AI 设置</h2></div>
              <button type="button" class="icon-btn" title="关闭" aria-label="关闭本地 AI 设置弹窗" @click="closeSettings"><sa-icon name="x"/></button>
            </div>
            <div class="modal-body" v-if="settings">
              <div class="ai-settings-note">
                <sa-icon name="shield" :size="16"/>
                <span>所有识别均在本机完成：RapidOCR 使用本地 ONNX 模型；视觉分析只访问下方填写且仅限本机回环地址的 Ollama 服务，照片不会上传到任何云端或外部主机。</span>
              </div>
              <div class="form-grid-2">
                <div class="form-row">
                  <label for="aiOllamaUrl">Ollama 服务地址</label>
                  <input id="aiOllamaUrl" class="input mono" v-model.trim="form.ollama_url" placeholder="http://localhost:11500" spellcheck="false" data-autofocus>
                  <p class="hint">仅允许 localhost / 127.0.0.1 / [::1]，缺省端口 11500（请与本机 Ollama 实际监听端口一致，可用 <code>ollama list</code> 或环境变量 <code>OLLAMA_HOST</code> 确认）。</p>
                </div>
                <div class="form-row">
                  <label for="aiVisionModel">视觉模型名称</label>
                  <input id="aiVisionModel" class="input mono" v-model.trim="form.vision_model" list="ai-settings-models" placeholder="留空 = 自动推荐多模态模型" spellcheck="false">
                  <datalist id="ai-settings-models">
                    <option v-for="m in modelOptions" :key="m.name" :value="m.name">{{ m.vision ? '多模态' : '其他模型' }} · {{ m.parameter_size || '' }}</option>
                  </datalist>
                  <p class="hint">当前检测到 {{ modelOptions.length }} 个已下载模型<span v-if="status && status.recommended_model">，推荐 {{ status.recommended_model }}</span>。</p>
                </div>
              </div>
              <div class="form-grid-2">
                <div class="form-row">
                  <label for="aiNearDays">临期提醒天数</label>
                  <input id="aiNearDays" class="input" type="number" min="1" max="365" v-model.number="form.near_expiry_days">
                  <p class="hint">有效期早于检查日期 → 过期预警；剩余天数 ≤ 该值 → 临期提醒。默认 30 天。</p>
                </div>
                <div class="form-row">
                  <label for="aiTimeout">单张识别超时（秒）</label>
                  <input id="aiTimeout" class="input" type="number" min="10" max="600" v-model.number="form.request_timeout">
                  <p class="hint">Ollama 首次加载模型可能需 10~60 秒，可设 10~600。</p>
                </div>
              </div>
              <div class="form-row">
                <div class="ai-prompt-head">
                  <label for="aiPromptVision">视觉隐患分析 Prompt（AI 看图写隐患）</label>
                  <button type="button" class="text-btn" :disabled="!defaults" @click="resetPrompt('prompt_vision')"><sa-icon name="rotate-ccw" :size="13"/>恢复默认</button>
                </div>
                <textarea id="aiPromptVision" class="textarea ai-prompt-area" rows="8" v-model="form.prompt_vision" spellcheck="false"></textarea>
                <p class="hint">模型扮演制造业质量过程监督审核员，严格对照传入的检查标准原文，输出 1~2 句精简规范的书面结论。</p>
              </div>
              <div class="form-row">
                <div class="ai-prompt-head">
                  <label for="aiPromptTranscribe">纸质记录深度识别 Prompt（视觉大模型整理键值对）</label>
                  <button type="button" class="text-btn" :disabled="!defaults" @click="resetPrompt('prompt_transcribe')"><sa-icon name="rotate-ccw" :size="13"/>恢复默认</button>
                </div>
                <textarea id="aiPromptTranscribe" class="textarea ai-prompt-area" rows="6" v-model="form.prompt_transcribe" spellcheck="false"></textarea>
                <p class="hint">开启照片区的“纸质记录深度识别”开关后，“纸质记录转文字”会改用视觉大模型按此 Prompt 整理手写潦草或复杂表格。</p>
              </div>
            </div>
            <div class="modal-body" v-else><div class="ai-settings-loading"><span class="spinner"></span>正在读取设置…</div></div>
            <div class="modal-foot">
              <span class="foot-note"><sa-icon name="lock" :size="14"/>仅本机回环访问 · 不调用云端 API</span>
              <div class="foot-right">
                <button type="button" class="btn ghost" :disabled="savingSettings" @click="closeSettings">取消</button>
                <button type="button" class="btn primary" :disabled="savingSettings || !settings" @click="saveSettings"><sa-icon :name="savingSettings ? 'refresh' : 'save'" :size="15" :class="{ spin: savingSettings }"/>{{ savingSettings ? '保存中…' : '保存并重新检测' }}</button>
              </div>
            </div>
          </div>
        </div>
      </section>
    `,
  };
})();
