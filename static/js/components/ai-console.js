/* 本地 AI 识图引擎（全局侧栏入口）
   - 引擎状态与模型设置属于“这台电脑”的能力，放在全局侧栏，不再占用检查记录页面头部
   - 绿/黄/红灯：RapidOCR 是否就绪、Ollama 视觉模型是否可用
   - 齿轮打开设置弹窗：Ollama 地址、视觉模型、超时、临期天数、两段可微调 Prompt
   - 单张照片识别在各检查项 / NC 卡片的照片区；整份记录的批量识别在“检查项目”标题栏 */
(function () {
  const SA = window.SiteAudit;

  SA.components.AiEngine = {
    name: 'AiEngine',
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
      rapidClass() {
        if (this.loadingStatus && !this.status) return 'pending';
        return this.status && this.status.rapidocr_ready ? 'ok' : 'bad';
      },
      ollamaClass() {
        if (this.loadingStatus && !this.status) return 'pending';
        if (!this.status || !this.status.ollama_online) return 'bad';
        return this.status.model_installed ? 'ok' : 'warn';
      },
      rapidShort() {
        if (this.loadingStatus && !this.status) return 'OCR 检测中';
        if (this.statusError && !this.status) return 'OCR 未知';
        return this.status && this.status.rapidocr_ready ? 'OCR 就绪' : 'OCR 未就绪';
      },
      ollamaShort() {
        if (this.loadingStatus && !this.status) return '视觉检测中';
        if (this.statusError && !this.status) return '视觉未知';
        const st = this.status;
        if (!st || !st.ollama_online) return '视觉未连接';
        if (st.current_model && st.model_installed) return '视觉已连接';
        if (st.current_model) return '模型未下载';
        return '未选视觉模型';
      },
      rapidTitle() {
        if (this.status && this.status.rapidocr_ready) return 'RapidOCR 本地文字识别引擎已就绪（ONNX Runtime，本机推理）';
        if (this.status && this.status.rapidocr_error) return 'RapidOCR 未就绪：' + this.status.rapidocr_error;
        return 'RapidOCR 本地文字识别引擎（证件效期核验、纸质记录快速转录）';
      },
      ollamaTitle() {
        const st = this.status;
        if (!st) return 'Ollama 视觉模型状态';
        if (st.ollama_error) return 'Ollama 未连接：' + st.ollama_error;
        if (!st.ollama_online) return 'Ollama 未连接（地址：' + (st.ollama_url || '本机') + '）。启动本机 Ollama 后可进行“AI 看图写隐患”与深度转录。';
        if (st.current_model && st.model_installed) return 'Ollama 已连接，当前视觉模型：' + st.current_model;
        if (st.current_model) return 'Ollama 已连接，但模型 ' + st.current_model + ' 未下载；请在 AI 设置中选择已下载的多模态模型，或执行 ollama pull qwen3-vl:8b';
        return 'Ollama 已连接，但未选择视觉模型；请在 AI 设置中选择';
      },
      modelOptions() { return (this.status && this.status.models) || []; },
      visionOptions() { return this.modelOptions.filter((m) => m.vision); },
      otherOptions() { return this.modelOptions.filter((m) => !m.vision); },
      configuredMissing() {
        return !!(this.settings && this.settings.vision_model && this.status && !this.status.model_installed);
      },
    },
    mounted() {
      this.refresh();
    },
    methods: {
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
        this.refresh(true);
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
    },
    template: `
      <div class="ai-engine">
        <div class="ai-engine-head">
          <span class="ai-engine-orb"><sa-icon name="sparkles" :size="15"/></span>
          <div class="ai-engine-name">
            <strong>本地 AI 识图</strong>
            <small><sa-icon name="lock" :size="10"/>离线推理 · 照片不出机</small>
          </div>
          <button type="button" class="ai-engine-gear" title="本地 AI 设置" aria-label="打开本地 AI 设置" @click="openSettings"><sa-icon name="settings" :size="15"/></button>
        </div>
        <div class="ai-engine-status">
          <span class="ai-pill" :class="rapidClass" :title="rapidTitle"><span class="ai-dot"></span>{{ rapidShort }}</span>
          <span class="ai-pill" :class="ollamaClass" :title="ollamaTitle"><span class="ai-dot"></span>{{ ollamaShort }}</span>
        </div>

        <teleport to="body">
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
                <div v-if="status && !status.ollama_online" class="ai-settings-warn">
                  <sa-icon name="alert-triangle" :size="14"/>
                  <span>Ollama 当前未连接：仍可使用 RapidOCR 完成证件效期核验与纸质记录快速转录；“AI 看图写隐患”与深度识别需先启动本机 Ollama。</span>
                </div>
                <div v-else-if="status && status.ollama_online && !status.model_installed" class="ai-settings-warn">
                  <sa-icon name="alert-triangle" :size="14"/>
                  <span v-if="status.current_model">当前配置的模型 {{ status.current_model }} 未在本机 Ollama 中找到，请在下方选择已下载的多模态模型。</span>
                  <span v-else>本机 Ollama 未检测到多模态视觉模型，请先执行 <code>ollama pull qwen3-vl:8b</code>（或 qwen2.5vl:7b）后保存并重新检测。</span>
                </div>
                <div class="form-grid-2">
                  <div class="form-row">
                    <label for="aiOllamaUrl">Ollama 服务地址</label>
                    <input id="aiOllamaUrl" class="input mono" v-model.trim="form.ollama_url" placeholder="http://localhost:11500" spellcheck="false" data-autofocus>
                    <p class="hint">仅允许 localhost / 127.0.0.1 / [::1]，缺省端口 11500（请与本机 Ollama 实际监听端口一致）。</p>
                  </div>
                  <div class="form-row">
                    <label for="aiVisionModel">视觉模型名称</label>
                    <input id="aiVisionModel" class="input mono" v-model.trim="form.vision_model" list="ai-settings-models" placeholder="留空 = 自动推荐多模态模型" spellcheck="false">
                    <datalist id="ai-settings-models">
                      <option v-for="m in modelOptions" :key="m.name" :value="m.name">{{ m.vision ? '多模态' : '其他模型' }} · {{ m.parameter_size || '' }}</option>
                    </datalist>
                    <p class="hint">已下载 {{ modelOptions.length }} 个模型<span v-if="status && status.recommended_model">，推荐 {{ status.recommended_model }}</span>。</p>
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
                  <textarea id="aiPromptVision" class="textarea ai-prompt-area" rows="7" v-model="form.prompt_vision" spellcheck="false"></textarea>
                </div>
                <div class="form-row">
                  <div class="ai-prompt-head">
                    <label for="aiPromptTranscribe">纸质记录深度识别 Prompt（视觉大模型整理键值对）</label>
                    <button type="button" class="text-btn" :disabled="!defaults" @click="resetPrompt('prompt_transcribe')"><sa-icon name="rotate-ccw" :size="13"/>恢复默认</button>
                  </div>
                  <textarea id="aiPromptTranscribe" class="textarea ai-prompt-area" rows="5" v-model="form.prompt_transcribe" spellcheck="false"></textarea>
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
        </teleport>
      </div>
    `,
  };
})();
