/* 记录编辑器 · 手机联动与离线任务混入（二维码 / Wi-Fi / 网络自动探测 / 离线任务导出）
 * 由 record-editor.js 保持组件主体精简；本文件只向 RecordEditor.methods 追加方法。
 */
(function () {
  const SA = window.SiteAudit;
  Object.assign(SA.components.RecordEditor.methods, {
      async openMobileLink() {
        if (this.mobileLinkBusy) return;
        if (this.dirty) {
          const ok = await this.save(true);
          if (!ok) return;
        }
        this.stopMobileWatch();
        this.mobileLinkBusy = true;
        this.mobileLink = null;
        this.mobileModal = true;
        this.mobileTab = 'lan';
        this.offlineBusy = false;
        this.wifiPassword = '';
        this.wifiQrText = '';
        this.wifiQrError = '';
        this.loadWifiInfo();
        this.mobileMode = 'auto';
        this.mobileRefreshing = false;
        this.mobileLastAt = '';
        this.mobileNotice = '';
        this.mobileOverrideNotified = false;
        this.mobilePollError = '';
        this.mobileManualOpen = false;
        this.mobileManualError = '';
        this.mobileManualBusy = false;
        this.mobileChoiceKey = '';
        try {
          // 每次打开弹窗都重新探测当前网络环境（不缓存、不读取写死的 IP）
          const data = await SA.API.getMobileLink(this.recordId);
          if (!this.mobileModal) return;
          this.mobileLink = data;
          this.mobileChoiceKey = data.selected_key || '';
          this.mobileLastAt = data.detected_at || new Date().toISOString();
          if (data.ignored_override) {
            this.mobileNotice = `已忽略过期的固定地址 ${data.ignored_override}（当前网络未检测到），已按当前网络自动生成链接。`;
            this.mobileOverrideNotified = true;
          }
          this.mobileLinkBusy = false;
          await this.$nextTick();
          if (this.mobileModal) this.renderMobileQr(this.activeMobileUrl || data.url);
          this.startMobileWatch();
        } catch (e) {
          this.mobileModal = false;
          this.$root.toast('获取手机入口失败：' + (e.message || '未知错误'), 'error', 5000);
        } finally {
          this.mobileLinkBusy = false;
        }
      },
      mobileChoiceText(choice) {
        if (!choice) return '';
        return `${choice.ip} · ${String(choice.scheme || '').toUpperCase()} :${choice.port}`;
      },
      /** 将后端最新探测结果应用到弹窗，保留用户仍可用的选择；返回需要重绘二维码的新 URL（未变化返回空串） */
      applyMobileData(data, opts) {
        const o = opts || {};
        const prevLink = this.mobileLink;
        const prevKey = this.mobileChoiceKey;
        const prevUrl = prevLink ? this.activeMobileUrl : '';
        this.mobileLink = data;
        this.mobileLastAt = data.detected_at || new Date().toISOString();
        this.mobilePollError = '';
        if (o.initial) {
          this.mobileChoiceKey = data.selected_key || '';
          this.mobileMode = data.is_manual ? 'manual' : 'auto';
          return '';
        }
        const choices = data.choices || [];
        const stillThere = !!(prevKey && choices.some((c) => c.key === prevKey));
        const targetKey = stillThere ? prevKey : (data.selected_key || (choices[0] && choices[0].key) || '');
        this.mobileChoiceKey = targetKey;
        const nextUrl = this.activeMobileUrl;
        let notice = '';
        if (prevKey && !stillThere) {
          const oldChoice = prevLink ? (prevLink.choices || []).find((c) => c.key === prevKey) : null;
          const newChoice = choices.find((c) => c.key === targetKey);
          notice = `网络环境已变化：原地址 ${oldChoice ? this.mobileChoiceText(oldChoice) : prevKey} 已不可用，已自动切换到 ${this.mobileChoiceText(newChoice)}。`;
        } else if (data.ignored_override && !this.mobileOverrideNotified) {
          notice = `已忽略过期的固定地址 ${data.ignored_override}（当前网络未检测到），已按当前网络自动生成链接。`;
          this.mobileOverrideNotified = true;
        } else if (prevLink && prevLink.recommended_key && data.recommended_key && prevLink.recommended_key !== data.recommended_key) {
          notice = '检测到当前网络环境变化，可用地址列表已更新。';
        }
        if (notice) this.mobileNotice = notice;
        return nextUrl !== prevUrl ? nextUrl : '';
      },
      /** 自动模式下的网络检测：定时轮询 / 点击重新检测 / 窗口回到前台 */
      async refreshMobileLink(opts) {
        const o = opts || {};
        if (!this.mobileModal || this.mobileMode !== 'auto') return;
        if (this._mobileRefreshInFlight) return;
        this._mobileRefreshInFlight = true;
        if (!o.silent) {
          this.mobileRefreshing = true;
          this.mobileNotice = '';
        }
        try {
          const data = await SA.API.getMobileLink(this.recordId, { _t: Date.now() });
          if (!this.mobileModal || this.mobileMode !== 'auto') return;
          const changedUrl = this.applyMobileData(data, {});
          if (changedUrl) {
            await this.$nextTick();
            if (this.mobileModal) this.renderMobileQr(changedUrl);
          }
        } catch (e) {
          if (this.mobileModal && this.mobileMode === 'auto') {
            this.mobilePollError = '网络状态检测失败：' + (e.message || '未知错误') + '，将自动重试…';
          }
        } finally {
          this._mobileRefreshInFlight = false;
          this.mobileRefreshing = false;
        }
      },
      /** 顶部“重新检测”：自动模式下立即重新探测；手动模式下切回自动检测 */
      redetectMobile() {
        if (this.mobileRefreshing || this.mobileManualBusy) return;
        if (this.mobileMode === 'manual') this.restoreAutoMobile();
        else this.refreshMobileLink();
      },
      startMobileWatch() {
        this.stopMobileWatch();
        this._mobileTimer = setInterval(() => {
          if (this.mobileModal && this.mobileMode === 'auto' && !document.hidden) this.refreshMobileLink({ silent: true });
        }, 3000);
        this._mobileOnFocus = () => {
          if (!document.hidden) this.refreshMobileLink({ silent: true });
        };
        this._mobileOnOnline = () => this.refreshMobileLink({ silent: true });
        window.addEventListener('focus', this._mobileOnFocus);
        document.addEventListener('visibilitychange', this._mobileOnFocus);
        window.addEventListener('online', this._mobileOnOnline);
      },
      stopMobileWatch() {
        if (this._mobileTimer) {
          clearInterval(this._mobileTimer);
          this._mobileTimer = null;
        }
        if (this._mobileOnFocus) {
          window.removeEventListener('focus', this._mobileOnFocus);
          document.removeEventListener('visibilitychange', this._mobileOnFocus);
          this._mobileOnFocus = null;
        }
        if (this._mobileOnOnline) {
          window.removeEventListener('online', this._mobileOnOnline);
          this._mobileOnOnline = null;
        }
      },
      applyMobileChoice(event) {
        if (event && event.target) this.mobileChoiceKey = event.target.value;
        this.mobileManualError = '';
        this.mobileNotice = '';
        this.mobilePollError = '';
        this.$nextTick(() => {
          if (this.mobileModal && this.activeMobileUrl) this.renderMobileQr(this.activeMobileUrl);
        });
      },
      toggleMobileManual() {
        this.mobileManualOpen = !this.mobileManualOpen;
        this.mobileManualError = '';
        if (this.mobileManualOpen) {
          const m = this.mobileLink;
          if (!m) return;
          const c = this.activeMobileChoice;
          if (!this.mobileManualHost) this.mobileManualHost = (c && c.ip) || '';
          const scheme = (c && c.scheme) || (m.https_enabled ? 'https' : 'http');
          this.mobileManualScheme = scheme;
          this.mobileManualPort = String((c && c.port) || (scheme === 'https' ? m.https_port : m.http_port) || '');
        }
      },
      onManualSchemeChange() {
        const m = this.mobileLink;
        if (!m) return;
        this.mobileManualPort = String((this.mobileManualScheme === 'https' ? m.https_port : m.http_port) || '');
        this.mobileManualError = '';
      },
      /** 手动创建：按填写的 IP/主机名 + 协议 + 端口实时生成链接与二维码（不写死、不持久化） */
      async applyManualMobile() {
        if (this.mobileManualBusy) return;
        this.mobileManualError = '';
        let host = String(this.mobileManualHost || '').trim();
        if (!host) {
          this.mobileManualError = '请输入电脑的 IP 地址或主机名，例如 192.168.1.100。';
          return;
        }
        let scheme = this.mobileManualScheme === 'http' ? 'http' : 'https';
        let port = String(this.mobileManualPort === null || this.mobileManualPort === undefined ? '' : this.mobileManualPort).trim();
        if (/^https?:\/\//i.test(host)) {
          try {
            const u = new URL(host);
            scheme = u.protocol === 'http:' ? 'http' : 'https';
            host = u.hostname || '';
            if (u.port) port = u.port;
          } catch (e) {
            this.mobileManualError = '地址格式不正确，请检查后重试。';
            return;
          }
        }
        if (!host) {
          this.mobileManualError = '请输入电脑的 IP 地址或主机名，例如 192.168.1.100。';
          return;
        }
        if (port && !/^\d+$/.test(port)) {
          this.mobileManualError = '端口需为 1~65535 的整数。';
          return;
        }
        if (port && (Number(port) < 1 || Number(port) > 65535)) {
          this.mobileManualError = '端口需为 1~65535 的整数。';
          return;
        }
        if (scheme === 'https' && this.mobileLink && !this.mobileLink.https_enabled) {
          this.mobileManualError = '当前服务未启用 HTTPS，请将协议切换为 HTTP。';
          return;
        }
        this.mobileManualBusy = true;
        try {
          const params = { host, scheme };
          if (port) params.port = port;
          const data = await SA.API.getMobileLink(this.recordId, params);
          if (!this.mobileModal) return;
          this.mobileLink = data;
          this.mobileChoiceKey = data.selected_key || '';
          this.mobileMode = 'manual';
          this.mobileLastAt = data.detected_at || new Date().toISOString();
          this.mobileNotice = '';
          this.mobilePollError = '';
          const url = this.activeMobileUrl;
          await this.$nextTick();
          if (this.mobileModal) this.renderMobileQr(url);
        } catch (e) {
          this.mobileManualError = e.message || '生成二维码失败，请检查地址后重试。';
        } finally {
          this.mobileManualBusy = false;
        }
      },
      async restoreAutoMobile() {
        if (this.mobileRefreshing || this.mobileManualBusy) return;
        this.mobileMode = 'auto';
        this.mobileManualError = '';
        this.mobileManualOpen = false;
        this.mobileRefreshing = true;
        this.mobilePollError = '';
        try {
          const data = await SA.API.getMobileLink(this.recordId);
          if (!this.mobileModal) return;
          this.mobileLink = data;
          this.mobileChoiceKey = data.selected_key || '';
          this.mobileLastAt = data.detected_at || new Date().toISOString();
          this.mobileNotice = '已恢复自动检测，当前使用实时探测到的最优地址。';
          await this.$nextTick();
          if (this.mobileModal) this.renderMobileQr(this.activeMobileUrl || data.url);
        } catch (e) {
          this.mobileMode = 'manual';
          this.mobilePollError = '恢复自动检测失败：' + (e.message || '未知错误');
        } finally {
          this.mobileRefreshing = false;
        }
      },
      async loadWifiInfo() {
        if (this.wifiInfoBusy || typeof SA.API.getWifiInfo !== 'function') return;
        this.wifiInfoBusy = true;
        try {
          const info = await SA.API.getWifiInfo();
          this.wifiInfo = info || null;
          if (info && info.ssid && !this.wifiSsid) this.wifiSsid = info.ssid;
        } catch (e) {
          this.wifiInfo = null;
        } finally {
          this.wifiInfoBusy = false;
        }
      },
      buildWifiQr() {
        const ssid = String(this.wifiSsid || '').trim();
        const security = this.wifiSecurity === 'WEP' || this.wifiSecurity === 'nopass' ? this.wifiSecurity : 'WPA';
        if (!ssid) {
          this.wifiQrError = '请输入 Wi-Fi 名称（SSID），或先在电脑上连接该 Wi-Fi。';
          this.wifiQrText = '';
          return;
        }
        if (security !== 'nopass' && !this.wifiPassword) {
          this.wifiQrError = '请输入 Wi-Fi 密码；开放热点请把加密方式改为“无密码”。';
          this.wifiQrText = '';
          return;
        }
        const escWifi = (v) => String(v == null ? '' : v).replace(/([\\;,":])/g, '\\$1');
        const payload = security === 'nopass'
          ? `WIFI:T:nopass;S:${escWifi(ssid)};;`
          : `WIFI:T:${security};S:${escWifi(ssid)};P:${escWifi(this.wifiPassword)};H:false;;`;
        this.wifiQrError = '';
        this.wifiQrText = payload;
        this.$nextTick(() => this.renderWifiQr(payload));
      },
      renderWifiQr(text) {
        const box = this.$refs.wifiQrBox;
        if (!box) return;
        box.innerHTML = '';
        if (typeof window.QRCode !== 'function') {
          box.textContent = '二维码库未加载';
          return;
        }
        try {
          new window.QRCode(box, {
            text: text,
            width: 156,
            height: 156,
            colorDark: '#1b1b1b',
            colorLight: '#ffffff',
            correctLevel: window.QRCode.CorrectLevel ? window.QRCode.CorrectLevel.M : 1,
          });
        } catch (e) {
          box.textContent = 'Wi-Fi 二维码生成失败';
        }
      },
      renderMobileQr(text) {
        const box = this.$refs.qrBox;
        if (!box) return;
        box.innerHTML = '';
        if (typeof window.QRCode !== 'function') {
          box.textContent = '二维码库未加载';
          return;
        }
        try {
          new window.QRCode(box, {
            text: text,
            width: 196,
            height: 196,
            colorDark: '#1b1b1b',
            colorLight: '#ffffff',
            correctLevel: window.QRCode.CorrectLevel ? window.QRCode.CorrectLevel.M : 1,
          });
        } catch (e) {
          box.textContent = '二维码生成失败，请复制链接';
        }
      },
      switchMobileTab(tab) {
        if (tab === this.mobileTab) return;
        this.mobileTab = tab === 'offline' ? 'offline' : 'lan';
        if (this.mobileTab === 'offline') {
          this.stopMobileWatch();
        } else if (this.mobileModal && this.mobileLink) {
          this.startMobileWatch();
          this.$nextTick(() => { if (this.mobileModal && this.mobileTab === 'lan') this.renderMobileQr(this.activeMobileUrl || this.mobileLink.url); });
        }
      },
      async downloadOfflineTask() {
        if (this.offlineBusy) return;
        if (typeof SA.API.downloadOfflineTask !== 'function') {
          this.$root.toast('页面脚本版本过旧（api.js 仍是旧缓存）：请按 Ctrl+F5 强制刷新页面；如仍失败，请关闭并重新运行 start.bat 后重试。', 'error', 7000);
          return;
        }
        if (this.dirty) {
          const ok = await this.save(true);
          if (!ok) return;
        }
        this.offlineBusy = true;
        try {
          const res = await SA.API.downloadOfflineTask(this.recordId);
          SA.triggerDownload(res.blob, res.filename);
          this.$root.toast(`离线检查任务已生成：${res.filename}。可直接通过微信发送给不在电脑身边的检查员，对方完成后把回传文件发回，在工作台“导入手机数据包”合并。`, 'success', 5600);
        } catch (e) {
          const raw = (e && e.message) ? e.message : '未知错误';
          const hint = /404|not found/i.test(raw)
            ? '当前运行的服务尚未加载离线任务接口，请关闭并重新运行 start.bat，再按 Ctrl+F5 强制刷新后重试。'
            : raw;
          this.$root.toast('生成离线任务失败：' + hint, 'error', 6500);
        } finally {
          this.offlineBusy = false;
        }
      },
      closeMobileModal() {
        this.stopMobileWatch();
        this.mobileModal = false;
        this.mobileTab = 'lan';
        this.offlineBusy = false;
        this.wifiPassword = '';
        this.wifiQrText = '';
        this.wifiQrError = '';
        this.mobileLink = null;
        this.mobileChoiceKey = '';
        this.mobileMode = 'auto';
        this.mobileRefreshing = false;
        this.mobileNotice = '';
        this.mobileOverrideNotified = false;
        this.mobilePollError = '';
        this.mobileManualOpen = false;
        this.mobileManualError = '';
        this.mobileManualBusy = false;
      },
      copyMobileLink(text) {
        if (!text) return;
        if (navigator.clipboard && window.isSecureContext) {
          navigator.clipboard.writeText(text).then(
            () => this.$root.toast('手机入口链接已复制。', 'success', 2200),
            () => this.fallbackCopy(text)
          );
        } else {
          this.fallbackCopy(text);
        }
      },
      fallbackCopy(text) {
        const ta = document.createElement('textarea');
        ta.value = text;
        ta.style.position = 'fixed';
        ta.style.opacity = '0';
        document.body.appendChild(ta);
        ta.select();
        try {
          document.execCommand('copy');
          this.$root.toast('手机入口链接已复制。', 'success', 2200);
        } catch (e) {
          this.$root.toast('复制失败，请手动选择链接复制。', 'warn');
        }
        document.body.removeChild(ta);
      },
  });
})();
