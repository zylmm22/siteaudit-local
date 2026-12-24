/* SiteAudit Local 根实例：侧边栏导航、视图切换、全局 Toast */
(function () {
  const SA = window.SiteAudit;
  const { createApp } = Vue;

  const app = createApp({
    data() {
      return {
        view: 'dashboard',
        editingRecordId: '',
        pendingTemplateId: '',
        newModalKey: 0,
        sidebarOpen: false,
        toasts: [],
        toastSeq: 0,
        systemInfo: null,
      };
    },
    computed: {
      navActive() {
        return this.view === 'templates' ? 'templates' : 'dashboard';
      },
    },
    methods: {
      toast(message, type, duration) {
        const id = ++this.toastSeq;
        this.toasts.push({ id, type: type || 'info', message: String(message || '') });
        const ms = duration || (type === 'error' ? 5600 : 3600);
        window.setTimeout(() => this.dismissToast(id), ms);
      },
      dismissToast(id) {
        this.toasts = this.toasts.filter((t) => t.id !== id);
      },
      navigate(target) {
        if (this.view === 'editor' && target !== 'editor') {
          const ed = this.$refs.editor;
          if (ed && ed.dirty && !window.confirm('当前检查记录有未保存的更改，确定离开吗？')) return;
        }
        this.view = target;
        this.sidebarOpen = false;
        window.scrollTo({ top: 0, behavior: 'instant' in window ? 'instant' : 'auto' });
      },
      openRecord(id) {
        this.editingRecordId = id;
        this.view = 'editor';
        this.sidebarOpen = false;
        window.scrollTo(0, 0);
      },
      exitEditor() {
        this.editingRecordId = '';
        this.view = 'dashboard';
        window.scrollTo(0, 0);
      },
      onDeleted() {
        this.toast('检查记录已删除。', 'info');
        this.exitEditor();
      },
      startNewFromTemplate(templateId) {
        this.pendingTemplateId = templateId || '';
        this.newModalKey += 1;
        this.view = 'dashboard';
        this.sidebarOpen = false;
        window.scrollTo(0, 0);
      },
      clearPendingTemplate() {
        this.pendingTemplateId = '';
        this.newModalKey = 0;
      },
      async loadSystemInfo() {
        try {
          this.systemInfo = await SA.API.getSystemInfo();
        } catch (e) { /* 顶栏状态仅作提示，失败不打扰用户 */ }
      },
    },
    mounted() {
      this.loadSystemInfo();
      this._beforeUnload = (e) => {
        const ed = this.$refs.editor;
        if (ed && ed.dirty) {
          e.preventDefault();
          e.returnValue = '';
        }
      };
      window.addEventListener('beforeunload', this._beforeUnload);
    },
    beforeUnmount() {
      window.removeEventListener('beforeunload', this._beforeUnload);
    },
  });

  app.config.globalProperties.photoUrl = SA.photoUrl;
  app.config.globalProperties.statusLabel = SA.statusLabel;
  app.config.globalProperties.sourceLabel = SA.sourceLabel;
  app.config.globalProperties.severityClass = SA.severityClass;
  app.config.globalProperties.formatDateTime = SA.formatDateTime;

  Object.keys(SA.components).forEach((name) => app.component(name, SA.components[name]));
  if (SA.dialogDirective) app.directive('dialog', SA.dialogDirective);
  app.mount('#app');
})();
