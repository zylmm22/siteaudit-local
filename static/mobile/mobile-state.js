/* SiteAudit Local · 手机端应用状态、任务拉取与 IndexedDB 自动保存 */
(function () {
  const M = window.SiteAuditMobile;
    const DB = window.SiteAuditDB;

  M.options = {
    data() {
      return {
        booted: false,
        dbError: '',
        record: null,
        taskMeta: null,
        tasks: [],
        online: navigator.onLine,
        swReady: false,
        swMessage: '',
        swTipExpanded: false,
        swTipDismissed: (() => { try { return sessionStorage.getItem('siteaudit_mobile_sw_tip_dismissed') === '1'; } catch (e) { return false; } })(),
        autoSaveLabel: '',
        lastSavedAt: null,
        photoUrls: {},
        previewPhoto: null,
        collapsed: {},
        prevOpen: true,
        connectOpen: false,
        connectInput: '',
        connectError: '',
        connectBusy: false,
        connectScanBusy: false,
        sigOpen: false,
        sigRole: '',
        sigId: '',
        sigIndex: 0,
        sigRoleLabel: '',
        sigInitial: '',
        sigHasStroke: false,
        sigDrawing: false,
        sigLast: null,
        sigCtx: null,
        finishOpen: false,
        finishBusy: false,
        finishMsg: '',
        uploadOk: false,
        lastZipBlob: null,
        lastZipName: '',
        shareSupported: false,
        photoBusy: false,
        toasts: [],
        toastSeq: 0,
      };
    },
    computed: {
      roles() { return M.ROLES; },
      items() { return this.record ? this.record.checklist_items || [] : []; },
      ncs() { return this.record ? this.record.nc_records || [] : []; },
      prevNcs() { return this.record ? this.record.prev_unclosed_ncs || [] : []; },
      taskTitle() { return this.record ? M.documentTitle(this.record.meta) : ''; },
      bottomSaveLabel() {
        if (!this.record) return '';
        if (this.autoSaveLabel === '保存中…') return '保存中…';
        if (this.taskMeta && this.taskMeta.dirty) return '已存本地 · 待回传';
        if (this.taskMeta && this.taskMeta.synced_at) return '已回传 PC';
        return '已存本地';
      },
      totalSubs() { return this.items.reduce((sum, it) => sum + ((it.sub_items && it.sub_items.length) || 0), 0); },
      doneItems() {
        return this.items.filter((it) => (it.sub_items || []).length > 0 && (it.sub_items || []).every((s) => s.status !== 'pending')).length;
      },
      progressText() { return this.items.length ? `${this.doneItems} / ${this.items.length} 项` : '0 / 0 项'; },
      totalScore() { return this.items.reduce((sum, it) => sum + (Number(it.score) || 0), 0); },
      maxTotalScore() { return this.items.reduce((sum, it) => sum + (Number(it.max_score) || 0), 0); },
      progressPct() {
        if (!this.maxTotalScore) return 0;
        return Math.max(0, Math.min(100, Math.round((this.totalScore / this.maxTotalScore) * 100)));
      },
      offlineReady() { return !!(this.swReady && this.record && this.taskMeta && this.taskMeta.cached_at && !this.dbError); },
      offlineLabel() { return this.offlineReady ? '已离线就绪' : '未缓存'; },
      dirtyLabel() {
        if (!this.record) return '';
        return this.taskMeta && this.taskMeta.dirty ? '有未回传修改' : (this.taskMeta && this.taskMeta.synced_at ? '已回传 PC' : '本机已保存');
      },
      prevDoneCount() {
        return this.prevNcs.filter((p) => p.onsite_review && p.onsite_review.result !== 'pending').length;
      },
      quickDates() {
        return [
          { label: '3 天后', days: 3 },
          { label: '7 天后', days: 7 },
          { label: '15 天后', days: 15 },
        ];
      },
    },
    methods: {
      // ------------------------------------------------------------ 基础
      fmtTime(iso) { return M.formatTime(iso); },
      todayISO(offset) { return M.todayISO(offset); },
      dismissSwTip() {
        this.swTipDismissed = true;
        try { sessionStorage.setItem('siteaudit_mobile_sw_tip_dismissed', '1'); } catch (e) { /* ignore */ }
      },
      toast(message, type, duration) {
        const id = ++this.toastSeq;
        this.toasts.push({ id, type: type || 'info', message: String(message || '') });
        setTimeout(() => this.dismissToast(id), duration || (type === 'error' ? 5200 : 3200));
      },
      dismissToast(id) { this.toasts = this.toasts.filter((t) => t.id !== id); },
      isDataImage(v) { return M.isDataImage(v); },

      // ------------------------------------------------------------ 启动与 Service Worker
      async registerSW() {
        if (!('serviceWorker' in navigator)) {
          this.swMessage = '当前浏览器不支持 Service Worker，断网后可能无法重新打开页面。';
          return;
        }
        if (!window.isSecureContext) {
          this.swMessage = '当前不是 HTTPS 安全环境，无法启用离线页面缓存；请使用 PC 弹窗中的 HTTPS 二维码地址。';
          return;
        }
        try {
          await navigator.serviceWorker.register('/mobile/sw.js', { scope: '/mobile/' });
          await navigator.serviceWorker.ready;
          this.swReady = true;
          this.swMessage = '';
        } catch (e) {
          console.warn('Service Worker 注册失败', e);
          this.swReady = false;
          this.swMessage = '离线页面缓存未就绪：请确认已信任本地 HTTPS 证书后刷新。数据仍会保存在本机 IndexedDB。';
        }
      },

      async boot() {
        try {
          await DB.openDB();
          await this.refreshTaskList();
          this.registerSW();
          const params = new URLSearchParams(window.location.search);
          const tokenParam = (params.get('token') || '').trim();
          if (tokenParam) {
            M.setAuthToken(tokenParam, window.location.origin);
            try {
              const cleanUrl = new URL(window.location.href);
              cleanUrl.searchParams.delete('token');
              window.history.replaceState(null, '', cleanUrl.pathname + cleanUrl.search + cleanUrl.hash);
            } catch (e) { /* 忽略地址栏清理失败 */ }
          }
          const taskId = (params.get('task') || '').trim();
          if (taskId) {
            await this.pullTask(taskId, window.location.origin, { auto: true });
          } else if (this.tasks.length) {
            await this.openCached(this.tasks[0].record_id);
          }
        } catch (e) {
          this.dbError = e.message || '初始化本机数据库失败';
        } finally {
          this.booted = true;
        }
      },

      async refreshTaskList() {
        try { this.tasks = await DB.listTasks(); } catch (e) { this.tasks = []; }
      },

      // ------------------------------------------------------------ 拉取 PC 任务
      openConnect() {
        this.connectError = '';
        this.connectOpen = true;
        this.refreshTaskList();
      },
      closeConnect() { if (!this.connectBusy) this.connectOpen = false; },

      parseTaskInput(raw) {
        const text = String(raw || '').trim();
        if (!text) throw new Error('请输入任务链接或记录编号');
        if (/^https?:\/\//i.test(text)) {
          let u;
          try { u = new URL(text); } catch (e) { throw new Error('链接格式不正确', { cause: e }); }
          let task = u.searchParams.get('task') || '';
          const linkToken = (u.searchParams.get('token') || '').trim();
          if (linkToken) M.setAuthToken(linkToken, u.origin);
          if (!task) {
            const m = /\/api\/mobile\/task\/([^/?#]+)/.exec(u.pathname);
            if (m) task = decodeURIComponent(m[1]);
          }
          if (!task) {
            const m = /[?&]task=([^&#]+)/.exec(text);
            if (m) task = decodeURIComponent(m[1]);
          }
          if (!task) throw new Error('链接中缺少 task 参数，请粘贴 PC 弹窗中的完整“手机入口链接”。');
          return { taskId: task, origin: u.origin };
        }
        const origin = (this.taskMeta && this.taskMeta.source_origin) || window.location.origin;
        return { taskId: text, origin };
      },

      async fetchFromPC() {
        if (this.connectBusy) return;
        this.connectError = '';
        let parsed;
        try { parsed = this.parseTaskInput(this.connectInput); } catch (e) { this.connectError = e.message; return; }
        await this.pullTask(parsed.taskId, parsed.origin, { auto: false });
      },

      async scanQrImage(e) {
        const file = e.target.files && e.target.files[0];
        e.target.value = '';
        if (!file) return;
        this.connectScanBusy = true;
        this.connectError = '';
        try {
          const text = await M.decodeQrImage(file);
          this.connectInput = text;
          const parsed = this.parseTaskInput(text);
          await this.pullTask(parsed.taskId, parsed.origin, { auto: false });
        } catch (err) {
          this.connectError = err.message || '二维码识别失败';
        } finally {
          this.connectScanBusy = false;
        }
      },

      async pullTask(taskId, origin, opts) {
        opts = opts || {};
        this.connectBusy = true;
        this.connectError = '';
        try {
          const existing = await DB.getTaskRow(taskId).catch(() => null);
          if (existing && existing.dirty) {
            if (opts.auto) {
              await this.openCached(taskId);
              this.toast('本机有未回传修改，已打开本地缓存；如需重新拉取请点顶部“连网获取”。', 'warn', 5000);
              return;
            }
            if (!window.confirm('本机已有未回传的修改，重新获取将覆盖本地数据，是否继续？')) return;
          }
          const base = String(origin || window.location.origin).replace(/\/$/, '');
          let resp;
          try {
            resp = await fetch(base + '/api/mobile/task/' + encodeURIComponent(taskId), { cache: 'no-store', headers: M.authHeaders(null, base) });
          } catch (e) {
            throw new Error('无法连接 PC', { cause: e });
          }
          if (!resp.ok) {
            let msg = resp.status === 401 ? '缺少或失效的访问令牌：请扫描 PC 端最新的手机二维码进入。' : '获取任务失败（HTTP ' + resp.status + '）';
            try { const d = await resp.json(); if (d && d.detail) msg = d.detail; } catch (e) { /* ignore */ }
            throw new Error(msg);
          }
          const raw = await resp.json();
          const data = await this.fetchServerRecordData(raw, base);
          await this.adoptServerRecord(data.record, data.photos, base);
          this.connectOpen = false;
          this.connectInput = '';
          this.connectError = '';
          this.toast('已获取任务 ' + data.record.meta.record_id + ' 并缓存到本机', 'success');
        } catch (e) {
          const existing = await DB.getTaskRow(taskId).catch(() => null);
          if (opts.auto && existing) {
            await this.openCached(taskId);
            const photoAbort = e && e.message && e.message.indexOf('现场照片未能下载') >= 0;
            this.toast(photoAbort ? e.message : '无法连接 PC，已打开本机缓存任务。', 'warn', photoAbort ? 6200 : 4200);
          } else {
            this.connectError = '无法获取任务：' + (e.message || '网络错误') + '。请确认手机与 PC 在同一 Wi-Fi / 热点、PC 服务已启动，且 HTTPS 证书已信任。';
            this.connectOpen = true;
          }
        } finally {
          this.connectBusy = false;
        }
      },

      /** 把 PC 任务 JSON 转为手机端本地结构，并下载已有照片为 Blob */
      async fetchServerRecordData(raw, origin) {
        const record = M.clone(raw);
        if (!record.meta || !record.meta.record_id) throw new Error('PC 返回的数据缺少记录编号');
        // PC 下发已带规范签字人记录（meta.signers）与 meta.signature_manifest；旧服务器/旧任务则就地迁移。
        M.ensureSigners(record.meta);
        record.nc_records = record.nc_records || [];
        record.prev_unclosed_ncs = record.prev_unclosed_ncs || [];
        const photos = [];
        const usedNames = new Set();
        const failedPhotos = [];

        const pullPhoto = async (photo, ncId, kind) => {
          if (!photo) return null;
          let blob = null;
          const mime = photo.mime || 'image/jpeg';
          if (photo.data) {
            try {
              blob = String(photo.data).indexOf('data:') === 0 ? M.dataUrlToBlob(photo.data) : M.base64ToBlob(photo.data, mime);
            } catch (e) { blob = null; }
          }
          if (!blob && photo.path) {
            let rel = String(photo.path).replace(/\\/g, '/').replace(/^\/+/, '');
            if (rel.indexOf('images/') === 0) rel = rel.slice(7);
            const url = origin.replace(/\/$/, '') + '/media/' + rel.split('/').map(encodeURIComponent).join('/');
            try {
              const resp = await fetch(url, { cache: 'no-store', headers: M.authHeaders(null, origin) });
              if (resp.ok) blob = await resp.blob();
            } catch (e) { blob = null; }
          }
          if (!blob) {
            failedPhotos.push(photo.filename || photo.id || '未命名照片');
            return null;
          }
          const pathBase = photo.path ? String(photo.path).replace(/\\/g, '/').split('/').pop() : '';
          let filename = M.safeFilename(pathBase || photo.filename || ((photo.id || M.uid('ph_')) + '.jpg'), 'photo.jpg');
          if (!/\.(jpe?g|png|webp|bmp|gif)$/i.test(filename)) filename += '.jpg';
          if (usedNames.has(filename)) filename = (photo.id || M.uid('ph_')) + '_' + filename;
          usedNames.add(filename);
          const meta = { id: photo.id || M.uid('ph_'), filename, mime: blob.type || mime, path: 'images/' + filename, caption: photo.caption || '' };
          photos.push({ ncId, kind, photo: meta, blob });
          return meta;
        };

        for (const nc of record.nc_records) {
          const before = [];
          for (const p of nc.photos_before || []) {
            const meta = await pullPhoto(p, nc.nc_id, 'before');
            if (meta) before.push(meta);
          }
          nc.photos_before = before;
          if (!nc.rectification) nc.rectification = { measures: '', finish_date: '', photos_after: [], resp_sign: '' };
          const after = [];
          for (const p of nc.rectification.photos_after || []) {
            const meta = await pullPhoto(p, nc.nc_id, 'after');
            if (meta) after.push(meta);
          }
          nc.rectification.photos_after = after;
          if (!nc.review) nc.review = { decision: 'pending', comment: '', close_date: '' };
        }
        for (const p of record.prev_unclosed_ncs) {
          if (!p.onsite_review) p.onsite_review = { result: 'pending', note: '', checked_at: '', photos: [] };
          const kept = [];
          for (const ph of p.onsite_review.photos || []) {
            const meta = await pullPhoto(ph, p.nc_id, 'prev');
            if (meta) kept.push(meta);
          }
          p.onsite_review.photos = kept;
        }
        if (failedPhotos.length) {
          // 不能带着“缺照片”的任务继续离线：否则回传合并时会把 PC 上这些照片引用静默删掉。
          throw new Error('有 ' + failedPhotos.length + ' 张现场照片未能下载（' + failedPhotos.slice(0, 3).join('、') + (failedPhotos.length > 3 ? ' 等' : '') + '），已取消缓存以免回传时丢失 PC 照片，请检查网络后重试');
        }
        return { record, photos };
      },

      async adoptServerRecord(record, photos, origin) {
        const rid = record.meta.record_id;
        if (await DB.getTaskRow(rid).catch(() => null)) await DB.deleteTask(rid);
        for (const entry of photos) {
          await DB.putPhoto(rid, entry.ncId, entry.kind, entry.photo, entry.blob);
        }
        const task = await DB.saveRecord(record, { dirty: false, synced_at: '', source_origin: origin });
        this.clearPhotoUrls();
        this.record = record;
        this.taskMeta = { dirty: false, synced_at: '', cached_at: task.cached_at, updated_at: task.updated_at, source_origin: origin };
        this.finishOpen = false;
        this.finishMsg = '';
        this.uploadOk = false;
        this.autoSaveLabel = '已缓存到本机';
        this.initCollapsed();
        await this.hydratePhotoUrls();
        await this.refreshTaskList();
      },

      async openCached(recordId) {
        try {
          const loaded = await DB.loadRecord(recordId);
          if (!loaded) { this.toast('本机没有该任务的缓存。', 'warn'); return false; }
          this.clearPhotoUrls();
          M.ensureSigners((loaded.record && loaded.record.meta) || {});
          this.record = loaded.record;
          this.taskMeta = {
            dirty: !!loaded.task.dirty,
            synced_at: loaded.task.synced_at || '',
            cached_at: loaded.task.cached_at,
            updated_at: loaded.task.updated_at,
            source_origin: loaded.task.source_origin || window.location.origin,
          };
          this.connectOpen = false;
          this.finishOpen = false;
          this.finishMsg = '';
          this.uploadOk = false;
          this.autoSaveLabel = '已载入本机缓存';
          this.initCollapsed();
          await this.hydratePhotoUrls();
          return true;
        } catch (e) {
          this.toast('读取本机缓存失败：' + (e.message || '未知错误'), 'error');
          return false;
        }
      },

      // ------------------------------------------------------------ 照片 URL 与保存
      setPhotoUrl(photoId, blob) {
        if (!photoId || !blob) return;
        if (this.photoUrls[photoId]) {
          try { URL.revokeObjectURL(this.photoUrls[photoId]); } catch (e) { /* ignore */ }
        }
        this.photoUrls = Object.assign({}, this.photoUrls, { [photoId]: URL.createObjectURL(blob) });
      },
      photoUrl(photo) { return (photo && this.photoUrls[photo.id]) || ''; },
      clearPhotoUrls() {
        Object.keys(this.photoUrls).forEach((id) => {
          try { URL.revokeObjectURL(this.photoUrls[id]); } catch (e) { /* ignore */ }
        });
        this.photoUrls = {};
      },
      async hydratePhotoUrls() {
        if (!this.record) return;
        const rows = await DB.getPhotoRows(this.record.meta.record_id);
        const map = {};
        rows.forEach((row) => {
          if (row.blob) map[row.photo_id] = URL.createObjectURL(row.blob);
        });
        this.photoUrls = map;
      },
      preview(photo) {
        const url = this.photoUrl(photo);
        if (url) this.previewPhoto = { url, filename: photo.filename || '现场照片' };
      },

      async persistNow(flags) {
        if (!this.record) return;
        if (this._saveTimer) { clearTimeout(this._saveTimer); this._saveTimer = null; }
        const merged = Object.assign(
          { dirty: this.taskMeta.dirty, synced_at: this.taskMeta.synced_at, source_origin: this.taskMeta.source_origin },
          flags || {}
        );
        try {
          this.record.meta.total_score = this.totalScore;
          this.record.meta.max_total_score = this.maxTotalScore;
          this.record.meta.updated_at = new Date().toISOString();
          const task = await DB.saveRecord(this.record, merged);
          this.taskMeta = {
            dirty: !!task.dirty,
            synced_at: task.synced_at || '',
            source_origin: task.source_origin || this.taskMeta.source_origin,
            cached_at: task.cached_at,
            updated_at: task.updated_at,
          };
          this.lastSavedAt = new Date();
          this.autoSaveLabel = '已自动保存';
        } catch (e) {
          this.toast('自动保存失败：' + (e.message || '未知错误'), 'error');
        }
      },

      touchAndSave(immediate) {
        if (!this.record) return Promise.resolve();
        this.taskMeta.dirty = true;
        this.autoSaveLabel = '保存中…';
        if (immediate !== false) return this.persistNow();
        if (this._saveTimer) clearTimeout(this._saveTimer);
        this._saveTimer = setTimeout(() => { this.persistNow(); }, 150);
        return Promise.resolve();
      },

      onOnline() { this.online = true; this.toast('网络已恢复，可回传或重新获取任务。', 'info', 2400); },
      onOffline() { this.online = false; this.toast('已进入离线状态，检查数据仍保存在本机。', 'info', 2400); },
      onVisibility() { if (document.visibilityState === 'hidden' && this.record && this.taskMeta && this.taskMeta.dirty) this.persistNow(); },
      onPageHide() { if (this.record && this.taskMeta && this.taskMeta.dirty) this.persistNow(); },
    },
  };
})();
