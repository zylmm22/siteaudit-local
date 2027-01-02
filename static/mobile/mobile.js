/* SiteAudit Local · 手机端应用入口：注册图标、生命周期并挂载 Vue 实例 */
(function () {
  const M = window.SiteAuditMobile;
  const { createApp } = Vue;

  const ICONS = {
    wifi: ['M5 12.55a11 11 0 0 1 14.08 0', 'M8.53 16.11a6 6 0 0 1 6.95 0', 'M12 20h.01', 'M1.42 9a16 16 0 0 1 21.16 0'],
    wifiOff: ['M1 1l22 22', 'M16.72 11.06A10.94 10.94 0 0 1 19 12.55', 'M5 12.55a10.94 10.94 0 0 1 5.17-2.39', 'M8.53 16.11a6 6 0 0 1 6.95 0', 'M12 20h.01'],
    upload: ['M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4', 'M17 8l-5-5-5 5', 'M12 3v12'],
    download: ['M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4', 'M7 10l5 5 5-5', 'M12 15V3'],
    check: ['M20 6L9 17l-5-5'],
    x: ['M18 6L6 18', 'M6 6l12 12'],
    alert: ['M10.29 3.86L1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z', 'M12 9v4', 'M12 17h.01'],
    info: ['M12 22a10 10 0 1 0 0-20 10 10 0 0 0 0 20z', 'M12 16v-4', 'M12 8h.01'],
    calendar: ['M5 4h14a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2z', 'M16 2v4', 'M8 2v4', 'M3 10h18'],
    user: ['M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2', 'M12 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8z'],
    refresh: ['M23 4v6h-6', 'M1 20v-6h6', 'M3.51 9a9 9 0 0 1 14.85-3.36L23 10', 'M1 14l4.64 4.36A9 9 0 0 0 20.49 15'],
    camera: ['M23 19a2 2 0 0 1-2 2H3a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h4l2-3h6l2 3h4a2 2 0 0 1 2 2z', 'M12 17a4 4 0 1 0 0-8 4 4 0 0 0 0 8z'],
    pen: ['M3 21l3.5-1L20 6.5 17.5 4 4 17.5z', 'M14.5 7l2.5 2.5', 'M3 21h6'],
    share: ['M4 12v8a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-8', 'M16 6l-4-4-4 4', 'M12 2v13'],
  };

  const MIcon = {
    name: 'MIcon',
    props: { name: { type: String, required: true }, size: { type: [Number, String], default: 20 } },
    computed: { paths() { return ICONS[this.name] || ICONS.info; } },
    template: `<svg class="m-icon" :width="size" :height="size" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path v-for="(d, i) in paths" :key="i" :d="d"></path></svg>`,
  };

  Object.assign(M.options.computed, {
    signGroups() {
      return this.record ? M.signatureGroups(this.record) : [];
    },
    signSlots() {
      return this.record ? M.allSignatureSlots(this.record) : [];
    },
    signedCount() {
      return this.signSlots.filter((slot) => !!slot.image).length;
    },
  });

  M.options.mounted = async function () {
    this._onOnline = () => this.onOnline();
    this._onOffline = () => this.onOffline();
    this._onVis = () => this.onVisibility();
    this._onPageHide = () => this.onPageHide();
    this._onResize = () => {
      if (!this.sigOpen) return;
      clearTimeout(this._sigResizeTimer);
      this._sigResizeTimer = setTimeout(() => {
        if (!this.sigOpen || !this.$refs.sigCanvas) return;
        if (this.sigHasStroke) {
          const src = this.$refs.sigCanvas;
          const snap = document.createElement('canvas');
          snap.width = src.width;
          snap.height = src.height;
          snap.getContext('2d').drawImage(src, 0, 0);
          this.initSigCanvas(snap);
        } else {
          this.initSigCanvas();
        }
      }, 180);
    };
    window.addEventListener('online', this._onOnline);
    window.addEventListener('offline', this._onOffline);
    window.addEventListener('resize', this._onResize);
    window.addEventListener('orientationchange', this._onResize);
    document.addEventListener('visibilitychange', this._onVis);
    window.addEventListener('pagehide', this._onPageHide);
    this.shareSupported = !!(navigator.canShare && navigator.share);
    await this.boot();
  };

  M.options.beforeUnmount = function () {
    window.removeEventListener('online', this._onOnline);
    window.removeEventListener('offline', this._onOffline);
    window.removeEventListener('resize', this._onResize);
    window.removeEventListener('orientationchange', this._onResize);
    document.removeEventListener('visibilitychange', this._onVis);
    window.removeEventListener('pagehide', this._onPageHide);
    if (this._saveTimer) clearTimeout(this._saveTimer);
    if (this._sigResizeTimer) clearTimeout(this._sigResizeTimer);
    if (this.record && this.taskMeta && this.taskMeta.dirty) this.persistNow();
    this.clearPhotoUrls();
  };

  const app = createApp(M.options);
  app.component('m-icon', MIcon);
  if (M.dialogDirective) app.directive('dialog', M.dialogDirective);
  app.mount('#mobile-app');
})();
