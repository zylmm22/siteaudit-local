/* 检查记录编辑器：检查项判定、评分、NC 卡片联动、照片、手写签名与导出 */
(function () {
  const SA = window.SiteAudit;

  SA.components.RecordEditor = {
    name: 'RecordEditor',
    props: { recordId: { type: String, required: true } },
    emits: ['back', 'deleted'],
    data() {
      return {
        record: null,
        loading: true,
        loadError: '',
        saving: false,
        dirty: false,
        editSeq: 0,
        lastSavedAt: '',
        exporting: '',
        showExportMenu: false,
        titleManual: false,
        prevOpen: true,
        collapsed: {},
        allCollapsed: false,
        sigPad: { open: false, role: '', id: '', name: '', label: '', initial: '' },
        uploading: { ncId: '', kind: '', itemNo: null },
        lightbox: null,
        mobileModal: false,
        mobileTab: 'lan',              // 'lan' 同一局域网扫码 | 'offline' 离线任务文件（微信分享）
        offlineBusy: false,
        wifiInfo: null,
        wifiInfoBusy: false,
        wifiSsid: '',
        wifiPassword: '',
        wifiSecurity: 'WPA',
        wifiQrText: '',
        wifiQrError: '',
        mobileLink: null,
        mobileLinkBusy: false,
        mobileChoiceKey: '',
        // 修复 1（增强）：自动检测当前网络 + 每 3 秒刷新 + 手动创建链接二维码
        mobileMode: 'auto',            // 'auto' 自动检测当前网络 | 'manual' 手动指定地址生效中
        mobileRefreshing: false,
        mobileLastAt: '',
        mobileNotice: '',
        mobileOverrideNotified: false,
        mobilePollError: '',
        mobileManualOpen: false,
        mobileManualHost: '',
        mobileManualScheme: 'https',
        mobileManualPort: '',
        mobileManualError: '',
        mobileManualBusy: false,
        // 第 3 阶段：本地离线 AI 识图状态
        aiBusy: '',
        // 深度识别开关按检查项 / NC 卡片独立：key = 'item:<item_no>' 或 'nc:<nc_id>'
        aiDeep: {},
        aiBatch: { running: false, total: 0, done: 0, ok: 0, failed: [], current: null, aborted: false, finished: false },
        aiAbort: false,
        aiExpiryPicker: null,
        // 第 4 阶段：整改闭环视图 / 分发包生成 / 多回执导入
        reviewMode: false,
        generatingRectify: false,
        importingReceipts: false,
        receiptReport: null,
        sigRoles: [
          { key: 'leader', label: '检查组组长' },
          { key: 'deputy', label: '检查组副组长' },
          { key: 'members', label: '检查组成员' },
          { key: 'auditee', label: '被检查人' },
        ],
      };
    },
    computed: {
      meta() { return this.record ? this.record.meta : null; },
      items() { return this.record ? this.record.checklist_items || [] : []; },
      ncs() { return this.record ? this.record.nc_records || [] : []; },
      prevNcs() { return this.record ? this.record.prev_unclosed_ncs || [] : []; },
      title() { return this.meta ? SA.documentTitle(this.meta) : ''; },
      autoTitle() {
        if (!this.meta) return '';
        return SA.composeTitle(this.meta.title_prefix || '', this.meta.template_name || '', this.meta.title_template || '');
      },
      aiPendingCount() { return this.record ? SA.aiPendingPhotos(this.record).length : 0; },
      batchRunning() { return !!(this.aiBatch && this.aiBatch.running); },
      batchShow() { return !!(this.aiBatch && (this.aiBatch.running || this.aiBatch.finished)); },
      batchPct() {
        const b = this.aiBatch || {};
        if (!b.total) return 0;
        return Math.max(0, Math.min(100, Math.round((Number(b.done) || 0) / b.total * 100)));
      },
      batchCurrentText() {
        const b = this.aiBatch || {};
        if (!b.running) return '';
        if (b.aborted) return '正在中断：等待当前照片识别完成…';
        if (!b.current) return '正在准备批量识别…';
        const c = b.current;
        return `正在分析第 ${c.index}/${c.total} 张 · ${c.label} · ${SA.aiModeLabel(c.mode)}`;
      },
      batchSummaryText() {
        const b = this.aiBatch || {};
        if (!b.finished) return '';
        const failed = (b.failed && b.failed.length) || 0;
        if (b.aborted) return `已中断：完成 ${b.done}/${b.total} 张（成功 ${b.ok} 张，失败 ${failed} 张），其余照片仍为待分析`;
        if (failed) return `批量识别完成：成功 ${b.ok} 张，失败 ${failed} 张，可点击“重试失败”`;
        return `批量识别完成：共 ${b.ok} 张照片全部成功`;
      },
      totalSubs() {
        return this.items.reduce((sum, it) => sum + ((it.sub_items && it.sub_items.length) || 0), 0);
      },
      subCounts() {
        const c = { pending: 0, pass: 0, fail: 0, na: 0 };
        this.items.forEach((it) => (it.sub_items || []).forEach((s) => {
          if (Object.prototype.hasOwnProperty.call(c, s.status)) c[s.status] += 1;
        }));
        return c;
      },
      totalScore() {
        return this.items.reduce((sum, it) => sum + (Number(it.score) || 0), 0);
      },
      maxTotalScore() {
        return this.items.reduce((sum, it) => sum + (Number(it.max_score) || 0), 0);
      },
      progressPct() {
        if (!this.maxTotalScore) return 0;
        return Math.max(0, Math.min(100, Math.round(this.totalScore / this.maxTotalScore * 100)));
      },
      openNcCount() {
        return this.ncs.filter((nc) => !(nc.review && nc.review.decision === 'accepted')).length;
      },
      aiModes() { return SA.AI_MODES || []; },
      reviewAllClosed() { return this.ncs.length > 0 && this.openNcCount === 0; },
      mobileChoices() { return (this.mobileLink && this.mobileLink.choices) || []; },
      offlineSubCount() {
        return (this.items || []).reduce((sum, it) => sum + ((it.sub_items || []).length), 0);
      },
      offlinePhotoCount() {
        if (!this.record) return 0;
        let n = 0;
        (this.ncs || []).forEach((nc) => { n += ((nc.photos_before || []).length); });
        (this.prevNcs || []).forEach((p) => { n += (((p.onsite_review || {}).photos || []).length); });
        return n;
      },
      offlineSignatureImageCount() {
        if (!this.record || !this.record.meta) return 0;
        return this.sigRoles.reduce((count, role) => (
          count + SA.signedSigners(this.record.meta, role).length
        ), 0);
      },
      signedRoleCount() {
        if (!this.record || !this.record.meta) return 0;
        return this.sigRoles.filter((role) => SA.signedSigners(this.record.meta, role).length > 0).length;
      },
      activeMobileChoice() {
        const list = this.mobileChoices;
        if (!list.length) return null;
        return list.find((c) => c.key === this.mobileChoiceKey) || list.find((c) => c.key === this.mobileLink.selected_key) || list[0];
      },
      activeMobileUrl() {
        const raw = this.activeMobileChoice ? this.activeMobileChoice.url : (this.mobileLink ? this.mobileLink.url : '');
        if (!raw) return '';
        const token = this.mobileLink && this.mobileLink.token;
        if (!token || /[?&]token=/.test(raw)) return raw;
        return raw + (raw.indexOf('?') >= 0 ? '&' : '?') + 'token=' + encodeURIComponent(token);
      },
      activeMobileCaUrl() {
        if (!this.mobileLink) return '';
        const c = this.activeMobileChoice;
        if (c && (c.ca_http_url || c.ca_url)) return c.ca_http_url || c.ca_url;
        return this.mobileLink.ca_http_url || this.mobileLink.ca_url || '';
      },
      mobileLastLabel() {
        if (!this.mobileLastAt) return '';
        const d = new Date(this.mobileLastAt);
        if (isNaN(d.getTime())) return '';
        return '更新于 ' + d.toLocaleTimeString('zh-CN', { hour12: false });
      },
      activeMobileWarning() {
        if (!this.mobileLink) return '';
        const m = this.mobileLink;
        const c = this.activeMobileChoice;
        const out = [];
        if (c && c.is_virtual) out.push('当前选择的是虚拟网卡 / 回环 IP，手机可能无法访问；建议改选活跃的 WLAN、移动热点或局域网以太网 IP。');
        else if (c && c.is_manual) out.push('当前为手动填写的地址，请确认手机与电脑网络互通且该地址可访问。');
        else if (!m.lan_ok && !c) out.push('未检测到局域网 IP，请先连接 Wi-Fi 或开启笔记本移动热点后重试。');
        if (c && c.is_manual && /^(127\.|localhost$)/.test(c.ip)) out.push('该地址为本机回环地址，手机无法访问，请改填电脑的局域网 IP。');
        if (!m.https_enabled) out.push('当前服务未启用 HTTPS 端口，仅可使用 HTTP（浏览器可能无法注册离线缓存，首次断网后请勿关闭页面）。');
        if (m.cert_warning) out.push(m.cert_warning);
        return out.join(' ');
      },
    },
    watch: {
      recordId(val) { if (val) this.load(); },
    },
    async mounted() {
      this._docClick = (e) => {
        const menu = this.$refs.exportMenu;
        if (this.showExportMenu && menu && !menu.contains(e.target)) this.showExportMenu = false;
      };
      document.addEventListener('click', this._docClick);
      await this.load();
    },
    beforeUnmount() {
      this.stopMobileWatch();
      if (this._docClick) document.removeEventListener('click', this._docClick);
      // 离开页面时让批量循环在完成当前照片后停止（不中断已发出的单张请求）
      this._isUnmounted = true;
      this.aiAbort = true;
    },
    methods: {
      async load() {
        this.loading = true;
        this.loadError = '';
        this._isUnmounted = false;
        try {
          const rec = await SA.API.getRecord(this.recordId);
          this.record = rec;
          this.dirty = false;
          this.editSeq = 0;
          this.lastSavedAt = '';
          this.showExportMenu = false;
          this.prevOpen = (rec.prev_unclosed_ncs || []).length > 0;
          this.collapsed = {};
          this.allCollapsed = false;
          this.sigPad = { open: false, role: '', id: '', name: '', label: '', initial: '' };
          SA.ensureSigners(rec.meta);
          // 报告标题只有一个事实来源：默认随“受检对象 + 模板规则”自动生成；
          // 旧记录若保存过与规则不同的自定义标题，则保留为手动标题并提供“恢复自动”。
          const auto = SA.composeTitle(rec.meta.title_prefix || '', rec.meta.template_name || '', rec.meta.title_template || '');
          rec.meta.document_title = String(rec.meta.document_title || '').trim();
          this.titleManual = !!rec.meta.document_title && rec.meta.document_title !== auto;
          if (!rec.meta.document_title) rec.meta.document_title = auto;
          this.uploading = { ncId: '', kind: '', itemNo: null };
          this.lightbox = null;
          this.stopMobileWatch();
          this.mobileModal = false;
          this.mobileTab = 'lan';
          this.offlineBusy = false;
          this.mobileLink = null;
          this.mobileLinkBusy = false;
          this.mobileChoiceKey = '';
          this.mobileMode = 'auto';
          this.mobileRefreshing = false;
          this.mobileLastAt = '';
          this.mobileNotice = '';
          this.mobileOverrideNotified = false;
          this.mobilePollError = '';
          this.mobileManualOpen = false;
          this.mobileManualHost = '';
          this.mobileManualPort = '';
          this.mobileManualError = '';
          this.mobileManualBusy = false;
          this.aiBusy = '';
          this.aiDeep = {};
          this.aiAbort = false;
          this.aiExpiryPicker = null;
          this.aiBatch = { running: false, total: 0, done: 0, ok: 0, failed: [], current: null, aborted: false, finished: false };
          this.reviewMode = false;
          this.generatingRectify = false;
          this.importingReceipts = false;
          this.receiptReport = null;
        } catch (e) {
          this.loadError = e.message || '加载失败';
        } finally {
          this.loading = false;
        }
      },
      markDirty() { this.editSeq += 1; this.dirty = true; },
      // 报告标题直接在页头编辑；未手动改过标题时随受检对象名称自动更新。
      onTitleEdit(event) {
        const val = event.target.value;
        this.record.meta.document_title = val;
        this.titleManual = !!val.trim() && val.trim() !== this.autoTitle;
        this.markDirty();
      },
      onTitleBlur(event) {
        if (!String(this.record.meta.document_title || '').trim()) {
          this.record.meta.document_title = this.autoTitle;
          this.titleManual = false;
          event.target.value = this.autoTitle;
        }
      },
      onPrefixInput(event) {
        const val = event.target.value;
        this.record.meta.title_prefix = val;
        if (!this.titleManual) this.record.meta.document_title = this.autoTitle;
        this.markDirty();
      },
      resetTitle() {
        this.record.meta.document_title = this.autoTitle;
        this.titleManual = false;
        this.markDirty();
        this.$root.toast('报告标题已恢复为按规则自动生成。', 'info', 2400);
      },
      async save(silent) {
        if (this.saving || !this.record) return false;
        this.saving = true;
        const seqAtStart = this.editSeq;
        try {
          const payload = SA.deepClone(this.record);
          const res = await SA.API.updateRecord(this.recordId, payload);
          if (this.editSeq === seqAtStart) {
            this.record = res;
            this.dirty = false;
          } else {
            // 保存往返期间用户又有新输入：保留内存中的新内容，仅同步版本号供下次保存使用
            if (res && res.meta && this.record.meta) this.record.meta.revision = res.meta.revision;
            this.dirty = true;
          }
          this.lastSavedAt = new Date().toISOString();
          if (!silent) this.$root.toast(this.dirty ? '已保存此前更改，当前还有新输入待保存。' : '已保存到本机。', 'success', 2600);
          return true;
        } catch (e) {
          if (e && e.status === 409) {
            const reloadNow = window.confirm(
              (e.message || '记录已被其它端更新，保存冲突。') +
              '\n\n点击“确定”放弃本页未保存修改并重新加载服务器最新记录；点击“取消”保留本页内容以便先备份。'
            );
            if (reloadNow) await this.load();
          } else {
            this.$root.toast('保存失败：' + (e.message || '未知错误'), 'error', 6000);
          }
          return false;
        } finally {
          this.saving = false;
        }
      },
      goBack() {
        if (this.dirty && !window.confirm('当前检查记录有未保存的更改，确定返回工作台吗？')) return;
        this.$emit('back');
      },
      // ------------------------------------------------------------ 检查项
      itemGroupChanged(idx) {
        const cur = (this.items || [])[idx];
        if (!cur || (!cur.section && !cur.category)) return false;
        const prev = idx > 0 ? this.items[idx - 1] : null;
        const sig = (it) => (it ? (it.section || '') + '|' + (it.category || '') : '');
        return sig(cur) !== sig(prev);
      },
      itemStatus(item) {
        const st = (item.sub_items || []).map((s) => s.status);
        if (st.includes('fail')) return 'fail';
        if (st.length && st.every((s) => s === 'pass' || s === 'na')) return 'pass';
        if (st.every((s) => s === 'pending')) return 'pending';
        return 'progress';
      },
      itemStatusLabel(item) {
        return { pending: '未检', progress: '检查中', pass: '符合', fail: '不符合' }[this.itemStatus(item)];
      },
      itemHasFail(item) { return (item.sub_items || []).some((s) => s.status === 'fail'); },
      scoreOptions(item) {
        const max = Math.max(0, Number(item.max_score) || 0);
        return Array.from({ length: max + 1 }, (_, i) => i);
      },
      setScore(item, n) {
        item.score = n;
        this.markDirty();
      },
      clampScore(item) {
        const max = Number(item.max_score) || 0;
        let n = Math.round(Number(item.score) || 0);
        item.score = Math.max(0, Math.min(max, n));
        this.markDirty();
      },
      onItemRespInput(item) {
        this.markDirty();
        this.syncRespFromItem(item);
      },
      syncRespFromItem(item) {
        if (!this.record) return;
        this.ncs.forEach((nc) => {
          if (nc.linked_item_no === item.item_no) {
            if (!nc.resp_dept && item.resp_dept) nc.resp_dept = item.resp_dept;
            if (!nc.resp_person && item.resp_person) nc.resp_person = item.resp_person;
          }
        });
      },
      syncRespFromNc(nc) {
        const item = this.items.find((it) => it.item_no === nc.linked_item_no);
        if (!item) return;
        if (!item.resp_dept && nc.resp_dept) item.resp_dept = nc.resp_dept;
        if (!item.resp_person && nc.resp_person) item.resp_person = nc.resp_person;
      },
      isCollapsed(item) { return !!this.collapsed[item.item_no]; },
      toggleCollapse(item) {
        this.collapsed[item.item_no] = !this.isCollapsed(item);
        this.allCollapsed = this.items.length > 0 && this.items.every((it) => !!this.collapsed[it.item_no]);
      },
      toggleAll() {
        const target = !this.allCollapsed;
        const map = {};
        if (target) this.items.forEach((it) => { map[it.item_no] = true; });
        this.collapsed = map;
        this.allCollapsed = target;
      },
      // ------------------------------------------------------------ NC 联动
      findNc(itemNo, subId) {
        return this.ncs.find((nc) => nc.linked_item_no === itemNo && nc.linked_sub_id === subId) || null;
      },
      linkedNcIds(item) {
        return this.ncs.filter((nc) => nc.linked_item_no === item.item_no).map((nc) => nc.nc_id);
      },
      autoScore(item) {
        const st = (item.sub_items || []).map((s) => s.status);
        const hasFail = st.includes('fail');
        const allAssessed = st.length > 0 && st.every((s) => s === 'pass' || s === 'na' || s === 'fail');
        if (hasFail) {
          if (Number(item.score) === Number(item.max_score)) item.score = 0;
        } else if (allAssessed && st.some((s) => s === 'pass' || s === 'na')) {
          if (Number(item.score) === 0) item.score = Number(item.max_score) || 0;
        }
      },
      ensureNc(item, sub) {
        let nc = this.findNc(item.item_no, sub.sub_id);
        if (nc) return nc;
        const ids = this.ncs.map((n) => n.nc_id);
        const ncId = SA.nextNcId(this.record.meta.record_id, ids);
        nc = {
          nc_id: ncId,
          linked_item_no: item.item_no,
          linked_sub_id: sub.sub_id,
          severity: '一般',
          description: '',
          photos_before: [],
          ai_ocr_note: '',
          ai_vision_note: '',
          resp_dept: item.resp_dept || '',
          resp_person: item.resp_person || '',
          due_date: '',
          rectification: { measures: '', finish_date: '', photos_after: [], resp_sign: '' },
          review: { decision: 'pending', comment: '', close_date: '' },
        };
        this.record.nc_records.push(nc);
        this.$nextTick(() => {
          const el = document.querySelector(`[data-nc="${ncId}"]`);
          if (el && el.scrollIntoView) el.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
        });
        return nc;
      },
      setSubStatus(item, sub, target) {
        const old = sub.status;
        const next = old === target ? 'pending' : target;
        sub.status = next;
        if (next === 'fail') {
          this.ensureNc(item, sub);
        } else if (old === 'fail') {
          const nc = this.findNc(item.item_no, sub.sub_id);
          if (nc && SA.isUntouchedNc(nc)) {
            const idx = this.record.nc_records.indexOf(nc);
            if (idx >= 0) this.record.nc_records.splice(idx, 1);
          }
        }
        this.autoScore(item);
        this.markDirty();
      },
      resetSub(item, sub) {
        if (sub.status === 'pending') return;
        const old = sub.status;
        sub.status = 'pending';
        if (old === 'fail') {
          const nc = this.findNc(item.item_no, sub.sub_id);
          if (nc && SA.isUntouchedNc(nc)) {
            const idx = this.record.nc_records.indexOf(nc);
            if (idx >= 0) this.record.nc_records.splice(idx, 1);
          }
        }
        this.markDirty();
      },
      removeNc(nc) {
        const item = this.items.find((it) => it.item_no === nc.linked_item_no);
        const sub = item ? (item.sub_items || []).find((s) => s.sub_id === nc.linked_sub_id) : null;
        if (sub && sub.status === 'fail') {
          if (!window.confirm(`移除 ${nc.nc_id} 会把关联子问题 ${sub.sub_id} 重置为“未检”，是否继续？`)) return;
          sub.status = 'pending';
          if (item) this.autoScore(item);
        } else {
          if (!window.confirm(`确定移除 NC 卡片 ${nc.nc_id} 吗？`)) return;
        }
        const idx = this.record.nc_records.findIndex((n) => n.nc_id === nc.nc_id);
        if (idx >= 0) this.record.nc_records.splice(idx, 1);
        this.markDirty();
      },
      // ------------------------------------------------------------ 照片
      async uploadPhotos(ncId, kind, files) {
        if (!files || !files.length || this.uploading.kind) return;
        const valid = Array.from(files).filter((f) => !f.type || f.type.indexOf('image/') === 0);
        if (!valid.length) {
          this.$root.toast('请选择图片文件（JPG / PNG / WEBP 等）。', 'warn');
          return;
        }
        if (this.dirty) {
          const ok = await this.save(true);
          if (!ok) return;
        }
        this.uploading = { ncId, kind };
        let added = 0;
        try {
          for (const file of valid) {
            const res = await SA.API.uploadPhoto(this.recordId, file, kind);
            const target = this.record.nc_records.find((n) => n.nc_id === ncId);
            if (!target) throw new Error('目标 NC 卡片已不存在，请刷新页面。');
            if (kind === 'before') {
              if (!Array.isArray(target.photos_before)) target.photos_before = [];
              target.photos_before.push(res.photo);
            } else {
              if (!target.rectification) target.rectification = { measures: '', finish_date: '', photos_after: [], resp_sign: '' };
              if (!Array.isArray(target.rectification.photos_after)) target.rectification.photos_after = [];
              target.rectification.photos_after.push(res.photo);
            }
            added += 1;
            this.markDirty();
          }
          if (added) {
            const ok = await this.save(true);
            if (ok) this.$root.toast(`已添加 ${added} 张${kind === 'before' ? '整改前' : '整改后'}照片并保存。`, 'success');
          }
        } catch (e) {
          this.markDirty();
          this.$root.toast('照片上传失败：' + (e.message || '未知错误'), 'error', 6000);
        } finally {
          this.uploading = { ncId: '', kind: '', itemNo: null };
        }
      },
      removePhoto(ncId, kind, photo) {
        const nc = this.ncs.find((n) => n.nc_id === ncId);
        if (!nc) return;
        const arr = kind === 'before' ? nc.photos_before : (nc.rectification && nc.rectification.photos_after);
        if (!arr) return;
        const idx = arr.findIndex((p) => p.id === photo.id);
        if (idx >= 0) arr.splice(idx, 1);
        this.markDirty();
      },
      previewPhoto(photo) {
        this.lightbox = { url: SA.photoUrl(photo), filename: photo.filename || '现场照片' };
      },
      // ------------------------------------------------------------ 检查项照片与本地 AI 识图（第 3 阶段）
      onItemFiles(e, itemNo) {
        const files = Array.from(e.target.files || []);
        e.target.value = '';
        if (files.length) this.uploadItemPhotos(itemNo, files);
      },
      async uploadItemPhotos(itemNo, files) {
        if (!files || !files.length || this.uploading.kind) return;
        const valid = Array.from(files).filter((f) => !f.type || f.type.indexOf('image/') === 0);
        if (!valid.length) {
          this.$root.toast('请选择图片文件（JPG / PNG / WEBP 等）。', 'warn');
          return;
        }
        if (this.dirty) {
          const ok = await this.save(true);
          if (!ok) return;
        }
        this.uploading = { ncId: '', kind: 'item', itemNo };
        let added = 0;
        try {
          for (const file of valid) {
            const res = await SA.API.uploadPhoto(this.recordId, file, 'item');
            const target = this.items.find((it) => it.item_no === itemNo);
            if (!target) throw new Error('目标检查项已不存在，请刷新页面。');
            if (!Array.isArray(target.photos)) target.photos = [];
            target.photos.push(res.photo);
            added += 1;
            this.markDirty();
          }
          if (added) {
            const ok = await this.save(true);
            if (ok) this.$root.toast(`已为检查项 ${itemNo} 添加 ${added} 张现场照片并保存。`, 'success');
          }
        } catch (e) {
          this.markDirty();
          this.$root.toast('照片上传失败：' + (e.message || '未知错误'), 'error', 6000);
        } finally {
          this.uploading = { ncId: '', kind: '', itemNo: null };
        }
      },
      removeItemPhoto(item, photo) {
        if (!Array.isArray(item.photos)) return;
        const idx = item.photos.findIndex((p) => p.id === photo.id);
        if (idx >= 0) item.photos.splice(idx, 1);
        this.markDirty();
      },
      aiModeShort(key) { return SA.aiModeShort(key); },
      itemExpiryLevel(item) { return SA.aiNoteLevel(item && item.ai_ocr_note); },
      itemPhotoBusy(item, photo, mode) {
        return this.aiBusy === SA.aiPhotoKey('item', item.item_no, photo.id, mode);
      },
      canConvertExpiry(item) {
        return this.itemExpiryLevel(item) === 'expired' && this.itemStatus(item) !== 'fail';
      },
      requestConvertExpiry(item) {
        const subs = item.sub_items || [];
        if (!subs.length) return;
        if (subs.length === 1) {
          this.convertExpiryToNc(item, subs[0]);
          return;
        }
        this.aiExpiryPicker = this.aiExpiryPicker === item.item_no ? null : item.item_no;
      },
      async convertExpiryToNc(item, sub) {
        if (!sub || this.aiBatch.running) return;
        if (this.dirty) {
          const ok = await this.save(true);
          if (!ok) return;
        }
        // save() 会整体替换 this.record，这里按序号重新定位对象
        const targetItem = this.items.find((it) => it.item_no === item.item_no);
        const targetSub = targetItem ? (targetItem.sub_items || []).find((s) => s.sub_id === sub.sub_id) : null;
        if (!targetItem || !targetSub) return;
        targetSub.status = 'fail';
        this.autoScore(targetItem);
        const nc = this.ensureNc(targetItem, targetSub);
        const ncId = nc.nc_id;
        nc.ai_ocr_note = targetItem.ai_ocr_note || nc.ai_ocr_note || '';
        if (targetItem.ai_vision_note && !nc.ai_vision_note) nc.ai_vision_note = targetItem.ai_vision_note;
        if (!Array.isArray(nc.photos_before)) nc.photos_before = [];
        const existingIds = new Set(nc.photos_before.map((p) => p.id));
        (targetItem.photos || []).forEach((p) => {
          if (!existingIds.has(p.id)) nc.photos_before.push(SA.deepClone(p));
        });
        this.aiExpiryPicker = null;
        this.markDirty();
        const saved = await this.save(true);
        if (!saved) return;
        this.$root.toast(`已将子问题 ${sub.sub_id} 判为不符合并生成 ${ncId}，OCR 核验记录与现场照片已带入，可继续补充描述。`, 'success', 5200);
        await this.$nextTick();
        const el = document.querySelector(`[data-nc="${ncId}"]`);
        if (el && el.scrollIntoView) el.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
      },
      adoptItemAi(item, payload) {
        const field = payload && payload.field;
        const kind = payload && payload.kind;
        const note = String(field === 'vision' ? (item.ai_vision_note || '') : (item.ai_ocr_note || '')).trim();
        if (!note) return;
        // “检查记录”是单行输入框：采纳时把多行备注压成一行，避免换行在输入框里被吞掉
        const flatNote = note.replace(/\s*\r?\n+\s*/g, ' ');
        const current = String(item.record_summary || '').trim();
        if (kind === 'replace') {
          if (current && current !== flatNote && !window.confirm('将用 AI 参考内容覆盖当前“检查记录”中的人工文字，是否继续？')) return;
          item.record_summary = flatNote;
        } else {
          const merged = SA.aiAdoptText(current, flatNote, 'append');
          if (merged === current) {
            this.$root.toast('检查记录中已包含该内容，未重复追加。', 'info', 2400);
            return;
          }
          item.record_summary = merged;
        }
        this.markDirty();
        this.$root.toast('已填入检查记录，可继续人工微调后保存。', 'success', 2600);
      },
      toastAiResult(res) {
        if (!res) return;
        if (res.mode === 'ocr_verify') {
          const status = res.analysis && res.analysis.expiry_status;
          if (status === 'expired') {
            this.$root.toast('AI 核验预警：识别到已过期日期，请核对原件，在参考区一键采纳或转为不符合。', 'warn', 5600);
          } else if (status === 'near_expiry') {
            this.$root.toast('临期提醒：识别到即将到期的日期，请核对参考区。', 'warn', 5200);
          } else if (status === 'valid') {
            this.$root.toast('效期核验通过：识别日期未早于检查日期，仍在有效期内。', 'success', 3600);
          } else {
            this.$root.toast('未识别到明确的有效期日期，请查看 OCR 原文并人工核对。', 'info', 4200);
          }
        } else if (res.mode === 'vision_defect') {
          this.$root.toast('AI 隐患描述已生成，已放入只读参考区，请核对后一键采纳。', 'success', 3600);
        } else {
          const how = res.deep ? '视觉大模型深度转录' : 'OCR 快速转录';
          this.$root.toast(`纸质记录已完成${how}，请核对后一键采纳。`, 'success', 3600);
        }
      },
      applyAiResponse(res) {
        if (!res || !res.record) return;
        // 无论当前是否有未保存标记，都只把 AI 结果合并进当前内存记录，绝不整体替换，
        // 避免覆盖识别期间人工编辑或其它端写入的内容。
        if (!this.dirty) this.lastSavedAt = new Date().toISOString();
        const server = res.record;
        const target = res.target || {};
        if (target.type === 'nc') {
          const lnc = this.ncs.find((n) => n.nc_id === target.nc_id);
          const snc = (server.nc_records || []).find((n) => n.nc_id === target.nc_id);
          if (lnc && snc) {
            lnc.ai_ocr_note = snc.ai_ocr_note || '';
            lnc.ai_vision_note = snc.ai_vision_note || '';
            const lphoto = [...(lnc.photos_before || []), ...((lnc.rectification && lnc.rectification.photos_after) || [])].find((p) => p.id === res.photo_id);
            const sphoto = [...(snc.photos_before || []), ...((snc.rectification && snc.rectification.photos_after) || [])].find((p) => p.id === res.photo_id);
            if (lphoto && sphoto) {
              if (Array.isArray(sphoto.ai_modes)) lphoto.ai_modes = sphoto.ai_modes.slice();
              if (sphoto.ai_updated_at) lphoto.ai_updated_at = sphoto.ai_updated_at;
            }
          }
        } else if (target.type === 'item') {
          const litem = this.items.find((it) => it.item_no === target.item_no);
          const sitem = (server.checklist_items || []).find((it) => it.item_no === target.item_no);
          if (litem && sitem) {
            litem.ai_ocr_note = sitem.ai_ocr_note || '';
            litem.ai_vision_note = sitem.ai_vision_note || '';
            const lphoto = (litem.photos || []).find((p) => p.id === res.photo_id);
            const sphoto = (sitem.photos || []).find((p) => p.id === res.photo_id);
            if (lphoto && sphoto) {
              if (Array.isArray(sphoto.ai_modes)) lphoto.ai_modes = sphoto.ai_modes.slice();
              if (sphoto.ai_updated_at) lphoto.ai_updated_at = sphoto.ai_updated_at;
            }
          }
        }
      },
      async analyzePhoto(opts) {
        if (this.aiBusy || this.aiBatch.running) return { ok: false, error: '当前已有 AI 识别任务在进行中，请稍候。' };
        if (this.dirty) {
          const ok = await this.save(true);
          if (!ok) return { ok: false, error: '保存检查记录失败，未执行 AI 识别。' };
        }
        const key = SA.aiPhotoKey(opts.targetType, opts.targetType === 'nc' ? opts.ncId : opts.itemNo, opts.photoId, opts.mode);
        this.aiBusy = key;
        try {
          const res = await SA.API.analyzePhoto({
            record_id: this.recordId,
            target_type: opts.targetType,
            nc_id: opts.targetType === 'nc' ? (opts.ncId || '') : '',
            item_no: opts.targetType === 'item' ? opts.itemNo : null,
            photo_id: opts.photoId,
            mode: opts.mode || 'auto',
            deep: !!opts.deep,
          });
          this.applyAiResponse(res);
          this.toastAiResult(res);
          return { ok: true, res };
        } catch (e) {
          this.$root.toast('AI 识别失败：' + (e.message || '未知错误'), 'error', 6500);
          return { ok: false, error: e.message || 'AI 识别失败' };
        } finally {
          this.aiBusy = '';
        }
      },
      isAiDeep(key) { return !!(this.aiDeep && this.aiDeep[key]); },
      toggleAiDeep(key) {
        this.aiDeep = Object.assign({}, this.aiDeep, { [key]: !this.aiDeep[key] });
      },
      runItemAi(item, photo, mode) {
        return this.analyzePhoto({
          targetType: 'item', itemNo: item.item_no, photoId: photo.id, mode,
          deep: mode === 'record_transcribe' && this.isAiDeep('item:' + item.item_no),
        });
      },
      runNcAi(ncId, photo, mode, deep) {
        return this.analyzePhoto({ targetType: 'nc', ncId, photoId: photo.id, mode, deep: mode === 'record_transcribe' && !!deep });
      },
      /** 一键批量：严格逐张串行请求（后端全局锁二次保护显存），支持中断与失败重试 */
      async startAiBatch(retryOnly) {
        if (this.aiBatch.running || this.aiBusy) return;
        if (this.dirty) {
          const ok = await this.save(true);
          if (!ok) return;
        }
        let list = SA.aiPendingPhotos(this.record);
        if (retryOnly) {
          const failedKeys = new Set((this.aiBatch.failed || []).map((f) => f.key));
          list = list.filter((d) => failedKeys.has(d.key));
          if (!list.length) {
            this.$root.toast('没有可重试的失败照片（可能已手动识别完成）。', 'info', 3000);
            return;
          }
        }
        if (!list.length) {
          this.$root.toast('没有待分析的现场照片。', 'info', 2800);
          return;
        }
        this.aiAbort = false;
        this.aiBatch = { running: true, total: list.length, done: 0, ok: 0, failed: [], current: null, aborted: false, finished: false };
        let index = 0;
        for (const entry of list) {
          if (this.aiAbort || this._isUnmounted) { this.aiBatch.aborted = true; break; }
          index += 1;
          this.aiBatch.current = { index, total: list.length, label: entry.label, filename: entry.filename, mode: entry.mode };
          const key = SA.aiPhotoKey(entry.targetType, entry.ownerKey, entry.photoId, entry.mode);
          this.aiBusy = key;
          try {
            const res = await SA.API.analyzePhoto({
              record_id: this.recordId,
              target_type: entry.targetType,
              nc_id: entry.ncId || '',
              item_no: entry.itemNo !== null && entry.itemNo !== undefined ? entry.itemNo : null,
              photo_id: entry.photoId,
              mode: entry.mode,
              deep: false,
            });
            this.applyAiResponse(res);
            this.aiBatch.ok += 1;
          } catch (e) {
            this.aiBatch.failed.push({ key: entry.key, label: entry.label, filename: entry.filename, mode: entry.mode, modeLabel: SA.aiModeLabel(entry.mode), error: e.message || '识别失败' });
          }
          this.aiBatch.done = index;
          this.aiBusy = '';
          await this.$nextTick();
        }
        this.aiBusy = '';
        this.aiBatch.running = false;
        this.aiBatch.finished = true;
        this.aiBatch.current = null;
        const b = this.aiBatch;
        if (this._isUnmounted) return;
        if (b.aborted) {
          this.$root.toast(`已中断批量识别：成功 ${b.ok} 张，失败 ${b.failed.length} 张，剩余 ${b.total - b.done} 张仍为待分析。`, 'warn', 5200);
        } else if (b.failed.length) {
          this.$root.toast(`批量识别完成：成功 ${b.ok} 张，失败 ${b.failed.length} 张，可点击“重试失败”。`, 'warn', 6000);
        } else {
          this.$root.toast(`批量识别完成：共 ${b.ok} 张照片全部成功。`, 'success', 4200);
        }
      },
      cancelAiBatch() {
        if (this.aiBatch.running) {
          this.aiAbort = true;
          this.aiBatch.aborted = true;
        }
      },
      dismissAiBatch() {
        if (this.aiBatch.running) return;
        this.aiBatch = { running: false, total: 0, done: 0, ok: 0, failed: [], current: null, aborted: false, finished: false };
      },
      // ------------------------------------------------------------ 签字
      signerSlots(s) {
        return SA.signedSigners(this.record.meta, s);
      },
      addSignature(s) {
        this.openSignature(s, SA.nextSignature(this.record.meta, s));
      },
      openSignature(s, slot) {
        this.sigPad = {
          open: true,
          role: s.key,
          id: slot.id,
          name: slot.name || '',
          label: slot.name ? `${s.label} · ${slot.name}` : s.label,
          initial: slot.image || '',
        };
      },
      applySignature(dataUrl) {
        SA.applySignerImage(this.record.meta, this.sigPad.role, this.sigPad.id, dataUrl);
        this.sigPad.open = false;
        this.markDirty();
        this.$root.toast('手写签名已更新，保存后写入本机。', 'success', 2200);
      },
      removeSignature(slot) {
        SA.clearSignerImage(this.record.meta, slot.role, slot.id);
        this.markDirty();
      },
      onSignatureNamesInput(s) {
        SA.reconcileSignerNames(this.record.meta, s.key, this.record.meta.signatures[s.key] || '');
        this.markDirty();
      },
      renameSigner(s, slot, event) {
        SA.renameSigner(this.record.meta, s.key, slot.id, event.target.value);
        const entry = (SA.ensureSigners(this.record.meta)[s.key] || []).find((item) => item.id === slot.id);
        event.target.value = entry ? entry.name : '';
        this.markDirty();
      },
      // ------------------------------------------------------------ 上期遗留复查
      onOnsiteChange(p) {
        if (!p.onsite_review) p.onsite_review = { result: 'pending', note: '', checked_at: '', photos: [] };
        if (p.onsite_review.result === 'pending') p.onsite_review.checked_at = '';
        else if (!p.onsite_review.checked_at) p.onsite_review.checked_at = SA.todayISO();
        this.markDirty();
      },
      /** 第 4 阶段：现场复查确认落实后，一键标记上期遗留 NC 关闭并记录复核备注 */
      async confirmPrevClosed(p) {
        if (this.saving) return;
        if (!p.onsite_review) p.onsite_review = { result: 'pending', note: '', checked_at: '', photos: [] };
        p.onsite_review.result = 'closed';
        p.onsite_review.checked_at = SA.todayISO();
        if (!String(p.onsite_review.note || '').trim()) p.onsite_review.note = '现场复查确认已落实整改。';
        this.markDirty();
        const ok = await this.save(true);
        if (ok) this.$root.toast(`上期遗留 ${p.nc_id} 已确认落实并关闭，复核备注已保存。`, 'success', 3800);
      },
      // ------------------------------------------------------------ 第 4 阶段：整改分发包 / 回执 / 评审闭环
      switchMode(mode) {
        if (mode === 'review' && this.aiBatch.running) {
          this.$root.toast('批量 AI 识别进行中，请等待完成或先点击“中断”，再切换到整改评审视图。', 'warn', 4200);
          return;
        }
        this.reviewMode = mode === 'review';
        // 两个视图内容高度差异很大：切换时立即回到页面顶部，避免在旧滚动位置上先渲染新视图再缓动回顶
        window.scrollTo(0, 0);
      },
      /** 标签页左右方向键切换（WAI-ARIA Tabs 模式），并把焦点移到新激活的标签 */
      focusModeTab(mode) {
        const changed = (mode === 'review') !== !!this.reviewMode;
        this.switchMode(mode);
        if (!changed && (mode === 'review') !== !!this.reviewMode) return;
        this.$nextTick(() => {
          const tabs = this.$el ? this.$el.querySelectorAll('.editor-mode-tab') : [];
          const target = mode === 'review' ? tabs[1] : tabs[0];
          if (target) target.focus();
        });
      },
      closeExportMenu() {
        this.showExportMenu = false;
        const trigger = this.$refs.exportMenu && this.$refs.exportMenu.querySelector('.btn');
        if (trigger) trigger.focus();
      },
      closeLightbox() { this.lightbox = null; },
      async generateRectifyHtml() {
        if (this.generatingRectify || this.importingReceipts) return;
        if (!this.openNcCount) {
          this.$root.toast('当前没有待整改的 NC（尚未生成不符合项，或全部 NC 均已接受关闭），无需生成整改分发包。', 'info', 4400);
          return;
        }
        if (this.dirty) {
          const ok = await this.save(true);
          if (!ok) return;
        }
        const count = this.openNcCount;
        this.generatingRectify = true;
        try {
          const res = await SA.API.downloadRectifyHtml(this.recordId);
          SA.triggerDownload(res.blob, res.filename);
          this.$root.toast(`整改分发包已生成：${res.filename}（含 ${count} 项待整改 / 被驳回 NC）。把该单个 HTML 文件发给责任部门，断网双击即可填报。`, 'success', 5400);
        } catch (e) {
          this.$root.toast('生成整改分发包失败：' + (e.message || '未知错误'), 'error', 6500);
        } finally {
          this.generatingRectify = false;
        }
      },
      async importReceipts(files) {
        const list = Array.from(files || []);
        if (!list.length || this.importingReceipts || this.generatingRectify) return;
        const valid = list.filter((f) => /\.(json|xml)$/i.test(f.name || ''));
        const bad = list.filter((f) => !/\.(json|xml)$/i.test(f.name || ''));
        if (bad.length) {
          this.$root.toast(`仅支持 .json 或 .xml 整改回执，已忽略：${bad.map((f) => f.name).join('、')}`, 'warn', 4800);
        }
        if (!valid.length) return;
        if (this.dirty) {
          const ok = await this.save(true);
          if (!ok) return;
        }
        this.importingReceipts = true;
        const seqBeforeReceipts = this.editSeq;
        try {
          const res = await SA.API.uploadRectifyReceipts(this.recordId, valid);
          if (this.editSeq === seqBeforeReceipts) {
            this.record = res.record;
            this.dirty = false;
          } else if (res.record && res.record.meta && this.record.meta) {
            this.record.meta.revision = res.record.meta.revision;
          }
          this.lastSavedAt = new Date().toISOString();
          const filesReport = res.files || [];
          this.receiptReport = { applied_count: res.applied_count || 0, applied_nc_ids: res.applied_nc_ids || [], files: filesReport };
          const okFiles = filesReport.filter((f) => f.ok).length;
          const errFiles = filesReport.filter((f) => !f.ok);
          if (errFiles.length) {
            this.$root.toast(`已合并 ${res.applied_count || 0} 张 NC 的整改数据（${okFiles} 份成功，${errFiles.length} 份失败，详见页面导入报告）。`, 'warn', 6000);
          } else if (!res.applied_count) {
            this.$root.toast('回执已解析，但没有可合并的整改数据（空白卡片或未知 NC 已跳过），未改动现有记录。', 'info', 4800);
          } else {
            this.$root.toast(`已导入 ${okFiles} 份整改回执，更新 ${res.applied_count} 张 NC 的整改数据（其余部门与主表数据保持不变）。`, 'success', 4600);
          }
          if (res.applied_count) this.reviewMode = true;
        } catch (e) {
          this.$root.toast('导入整改回执失败：' + (e.message || '未知错误'), 'error', 7000);
        } finally {
          this.importingReceipts = false;
        }
      },
      async onReviewDecided(payload) {
        const ok = await this.save(true);
        if (!ok) return;
        if (payload.decision === 'accepted') {
          this.$root.toast(`已接受并关闭 ${payload.ncId}，关闭日期 ${payload.closeDate || SA.todayISO()} 已记录并保存。`, 'success', 3400);
        } else if (payload.decision === 'rejected') {
          this.$root.toast(`已驳回 ${payload.ncId}，驳回意见已保存；再次生成整改分发包时只打包待评审 / 被驳回的 NC。`, 'warn', 4800);
        } else {
          this.$root.toast(`已将 ${payload.ncId} 重置为待评审并保存。`, 'info', 3000);
        }
      },
      async closeRecord() {
        if (this.saving) return;
        if (!this.reviewAllClosed) {
          this.$root.toast('仍有未接受关闭的 NC，暂不能将主任务标记为已闭环。', 'warn', 3600);
          return;
        }
        if (this.dirty) {
          const ok = await this.save(true);
          if (!ok) return;
        }
        this.record.meta.status = 'closed';
        this.markDirty();
        const ok = await this.save(true);
        if (ok) this.$root.toast('主任务已标记为已闭环（已归档），可导出最终 Word / PDF 归档。', 'success', 4200);
      },
      // ------------------------------------------------------------ 导出 / 删除
      async exportRecord(fmt) {
        if (this.exporting) return;
        if (this.dirty) {
          const ok = await this.save(true);
          if (!ok) return;
        }
        this.exporting = fmt;
        this.showExportMenu = false;
        try {
          const res = await SA.API.downloadExport(this.recordId, fmt);
          SA.triggerDownload(res.blob, res.filename);
          let msg = '导出完成。';
          if (fmt === 'pdf') msg = res.engine === 'word-com' ? 'PDF 已导出（本机 Word 引擎）。' : 'PDF 已导出（内置排版引擎，未调用 Word）。';
          else if (fmt === 'docx') msg = 'Word 检查记录已导出（含整改闭环追踪表与前后对比图）。';
          else if (fmt === 'xml') msg = 'XML 归档包已导出（含照片数据）。';
          else if (fmt === 'json') msg = 'JSON 归档包已导出（含照片数据）。';
          this.$root.toast(msg, 'success', 3600);
        } catch (e) {
          this.$root.toast('导出失败：' + (e.message || '未知错误'), 'error', 6500);
        } finally {
          this.exporting = '';
        }
      },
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
      async deleteRecord() {
        const ok = window.confirm(`确定删除检查记录 ${this.recordId} 吗？\n记录 JSON 与已上传照片将一并从本机移除，且无法恢复。`);
        if (!ok) return;
        try {
          await SA.API.deleteRecord(this.recordId);
          this.dirty = false;
          this.$emit('deleted');
        } catch (e) {
          this.$root.toast('删除失败：' + (e.message || '未知错误'), 'error');
        }
      },
    },
    template: `
      <section v-if="record" class="page editor-page">
        <header class="editor-head">
          <div class="editor-head-left">
            <button type="button" class="icon-btn back-btn" title="返回工作台" aria-label="返回工作台" @click="goBack"><sa-icon name="arrow-left"/></button>
            <div class="editor-title">
              <div class="editor-id-line">
                <span class="mono record-id">{{ record.meta.record_id }}</span>
                <span class="status-select-wrap" :class="'status-' + record.meta.status">
                  <select class="status-select" v-model="record.meta.status" aria-label="记录状态" title="记录状态" @change="markDirty">
                    <option value="draft">草稿（现场检查中）</option>
                    <option value="completed">已完成（待整改评审）</option>
                    <option value="closed">已归档</option>
                  </select>
                  <sa-icon name="chevron-down" :size="12"/>
                </span>
                <span class="save-state" :class="{ dirty: dirty, saving: saving }" role="status" aria-live="polite">
                  <span class="dot" aria-hidden="true"></span>{{ saving ? '正在保存…' : (dirty ? '有未保存更改' : (lastSavedAt ? '已保存' : '已载入')) }}
                </span>
              </div>
              <div class="editor-title-row">
                <h1><input class="editor-title-input" :value="record.meta.document_title" maxlength="120" placeholder="报告标题" aria-label="报告标题，可直接修改" title="报告标题：直接修改；留空或恢复自动后按受检对象名称与模板规则生成" spellcheck="false" @input="onTitleEdit" @blur="onTitleBlur"></h1>
              </div>
              <div class="editor-facts">
                <label class="fact-field" title="受检对象名称：标题默认跟随它自动更新">
                  <span>受检对象</span>
                  <input class="fact-input fact-prefix" :value="record.meta.title_prefix" maxlength="60" placeholder="工序 / 部门 / 供方名称" aria-label="受检对象名称" @input="onPrefixInput">
                </label>
                <span class="fact-sep" aria-hidden="true"></span>
                <label class="fact-field">
                  <span>检查日期</span>
                  <input type="date" class="fact-input fact-date" v-model="record.meta.check_date" aria-label="检查日期" @input="markDirty">
                </label>
                <template v-if="titleManual">
                  <span class="fact-sep" aria-hidden="true"></span>
                  <button type="button" class="text-btn title-reset" title="放弃自定义标题，按受检对象名称与模板规则重新生成" @click="resetTitle"><sa-icon name="rotate-ccw" :size="13"/>标题恢复自动</button>
                </template>
              </div>
            </div>
          </div>
          <div class="editor-actions">
            <!-- 两种视图都保留同一操作槽位：评审模式仅隐藏，避免按钮消失造成页头换行高度与工具栏位置跳动 -->
            <button type="button" class="btn secondary editor-scan-btn" :class="{ 'is-slot-hidden': reviewMode }" :disabled="mobileLinkBusy || reviewMode" :aria-hidden="reviewMode ? 'true' : null" :tabindex="reviewMode ? -1 : null" title="生成局域网二维码，用手机离线 PWA 现场检查" @click="openMobileLink">
              <sa-icon :name="mobileLinkBusy ? 'refresh' : 'smartphone'" :class="{ spin: mobileLinkBusy }"/><span>扫码用手机现场检查</span>
            </button>
            <button class="btn" :class="dirty ? 'primary' : 'ghost'" :disabled="saving || !dirty" title="保存到本机 data/records" @click="save(false)">
              <sa-icon :name="saving ? 'refresh' : 'save'" :class="{ spin: saving }"/>{{ saving ? '保存中…' : '保存' }}
            </button>
            <button class="btn secondary" :disabled="!!exporting" @click="exportRecord('docx')">
              <sa-icon :name="exporting === 'docx' ? 'refresh' : 'template'" :class="{ spin: exporting === 'docx' }"/>{{ exporting === 'docx' ? '生成中…' : '导出 Word' }}
            </button>
            <button class="btn secondary" :disabled="!!exporting" @click="exportRecord('pdf')">
              <sa-icon :name="exporting === 'pdf' ? 'refresh' : 'download'" :class="{ spin: exporting === 'pdf' }"/>{{ exporting === 'pdf' ? '生成中…' : '导出 PDF' }}
            </button>
            <div class="menu-wrap" ref="exportMenu" @keydown.esc.stop.prevent="closeExportMenu">
              <button type="button" class="btn ghost" aria-haspopup="menu" aria-controls="exportMenuPop" :aria-expanded="showExportMenu ? 'true' : 'false'" @click.stop="showExportMenu = !showExportMenu"><sa-icon name="more"/><span>更多导出</span><sa-icon name="chevron-down" :size="14"/></button>
              <div class="menu-pop" id="exportMenuPop" role="menu" aria-label="更多导出格式" v-if="showExportMenu" @click="showExportMenu = false">
                <button type="button" role="menuitem" @click="exportRecord('json')"><sa-icon name="file-check"/><span><strong>导出 JSON 归档包</strong><small>含照片 Base64，可重新导入</small></span></button>
                <button type="button" role="menuitem" @click="exportRecord('xml')"><sa-icon name="layers"/><span><strong>导出 XML 归档包</strong><small>类型无损映射，便于跨系统流转</small></span></button>
              </div>
            </div>
            <button type="button" class="icon-btn danger-hover" title="删除此记录" aria-label="删除此检查记录" @click="deleteRecord"><sa-icon name="trash"/></button>
          </div>
        </header>

        <!-- 视图切换 + 检查进度概览：同一行轻量呈现 -->
        <div class="editor-toolbar">
          <div class="editor-mode-tabs" role="tablist" aria-label="记录视图切换">
            <button type="button" class="editor-mode-tab" :class="{ active: !reviewMode }" role="tab" id="tab-check" aria-controls="panel-check" :aria-selected="!reviewMode" :tabindex="!reviewMode ? 0 : -1" @keydown.right.prevent="focusModeTab('review')" @keydown.left.prevent="focusModeTab('review')" @click="switchMode('check')"><sa-icon name="clipboard" :size="15"/>检查记录</button>
            <button type="button" class="editor-mode-tab" :class="{ active: reviewMode }" role="tab" id="tab-review" aria-controls="panel-review" :aria-selected="reviewMode" :tabindex="reviewMode ? 0 : -1" @keydown.left.prevent="focusModeTab('check')" @keydown.right.prevent="focusModeTab('check')" @click="switchMode('review')"><sa-icon name="columns" :size="15"/>整改评审<span class="tab-count" :class="{ open: openNcCount > 0, closed: reviewAllClosed }" v-if="ncs.length">{{ reviewAllClosed ? '已闭环' : (openNcCount + ' 待闭环') }}</span></button>
          </div>
          <div class="check-overview" role="group" aria-label="检查得分与进度概览">
            <div class="ov-score">
              <strong>{{ totalScore }}<small>/ {{ maxTotalScore }}</small></strong>
              <div class="ov-score-side">
                <span>得分 <small>{{ progressPct }}%</small></span>
                <div class="progress" role="progressbar" aria-label="检查得分进度" :aria-valuenow="progressPct" aria-valuemin="0" aria-valuemax="100"><span :style="{ width: progressPct + '%' }"></span></div>
              </div>
            </div>
            <div class="ov-counts">
              <span class="ov-count ok"><strong>{{ subCounts.pass }}</strong>符合</span>
              <span class="ov-count bad"><strong>{{ subCounts.fail }}</strong>不符合</span>
              <span class="ov-count warn"><strong>{{ subCounts.pending }}</strong>未检</span>
              <span class="ov-count muted"><strong>{{ subCounts.na }}</strong>不适用</span>
            </div>
            <div class="ov-nc" :class="{ empty: !ncs.length }" :title="ncs.length ? ('不符合项 ' + ncs.length + ' 张，其中 ' + openNcCount + ' 项待闭环') : '暂无不符合项'">
              <strong>{{ ncs.length }}</strong><span>NC<template v-if="ncs.length"> · {{ openNcCount }} 待闭环</template></span>
            </div>
          </div>
        </div>

        <div v-if="receiptReport" class="receipt-report" :class="{ 'has-error': receiptReport.files.some(f => !f.ok) }" role="status" aria-live="polite">
          <span class="receipt-report-icon" aria-hidden="true"><sa-icon :name="receiptReport.files.some(f => !f.ok) ? 'alert-triangle' : 'check'" :size="16"/></span>
          <div class="receipt-report-body">
            <strong>整改回执导入报告：成功合并 {{ receiptReport.applied_count }} 张 NC 的整改数据（{{ receiptReport.files.filter(f => f.ok).length }} / {{ receiptReport.files.length }} 份回执有效）</strong>
            <ul>
              <li v-for="(f, i) in receiptReport.files" :key="i" :class="{ 'is-error': !f.ok }">
                <span class="rr-file">{{ f.filename }}</span>
                <template v-if="f.ok"><span><span aria-hidden="true">✓ </span>合并 {{ f.applied_nc_ids.length }} 项<span v-if="f.applied_nc_ids.length">（{{ f.applied_nc_ids.join('、') }}）</span><span v-if="f.skipped_empty.length">；跳过空白 {{ f.skipped_empty.length }} 项</span><span v-if="f.skipped_unknown.length">；忽略未知 NC {{ f.skipped_unknown.length }} 项</span></span></template>
                <span v-else class="rr-err"><span aria-hidden="true">✗ </span>{{ f.error }}</span>
              </li>
            </ul>
          </div>
          <button type="button" class="receipt-report-close" title="关闭导入报告" aria-label="关闭整改回执导入报告" @click="receiptReport = null"><sa-icon name="x" :size="15"/></button>
        </div>

        <div v-if="!reviewMode" id="panel-check" role="tabpanel" aria-labelledby="tab-check">
        <!-- 签字确认：核心步骤，始终可见 -->
        <section class="sig-panel panel" aria-labelledby="sigPanelTitle">
          <div class="sig-panel-head">
            <h2 id="sigPanelTitle">签字确认</h2>
            <span class="sig-pill" :class="{ done: signedRoleCount === sigRoles.length }">已签 {{ signedRoleCount }}/{{ sigRoles.length }}</span>
            <span class="sig-panel-tip" title="多人姓名用顿号、逗号或分号分隔；已签的人可直接修改签名位下的姓名，未签的姓名保留为待签位，导出时每人一格。回执责任人签名保存在对应 NC 的整改记录中。" aria-label="签字说明：多人姓名用顿号、逗号或分号分隔；已签的人可直接修改签名位下的姓名，未签的姓名保留为待签位，导出时每人一格。"><sa-icon name="info" :size="14"/></span>
          </div>
          <div class="sign-grid">
            <div class="sign-item" v-for="s in sigRoles" :key="s.key">
              <div class="sign-head">
                <label :for="'sigInput-' + s.key">{{ s.label }}</label>
                <input :id="'sigInput-' + s.key" class="input" v-model="record.meta.signatures[s.key]" placeholder="姓名，多人用顿号 / 逗号分隔" @input="onSignatureNamesInput(s)">
              </div>
              <div class="signature-strip" :class="{ empty: !signerSlots(s).length }">
                <div class="signature-entry" v-for="slot in signerSlots(s)" :key="slot.id">
                  <button type="button" class="signature-preview" :aria-label="'重签' + (slot.name || s.label) + '的签名'" @click="openSignature(s, slot)">
                    <img :src="slot.image" :alt="(slot.name || s.label) + '的手写签名'">
                  </button>
                  <input class="signature-name" :value="slot.name" :aria-label="(slot.name || s.label) + '的姓名'" placeholder="姓名（可选）" @change="renameSigner(s, slot, $event)" @keydown.enter.prevent="$event.target.blur()">
                  <button type="button" class="signature-remove" title="移除该签名" :aria-label="'移除' + (slot.name || s.label) + '的手写签名'" @click="removeSignature(slot)"><sa-icon name="x" :size="11"/></button>
                </div>
                <button type="button" class="signature-add" :class="{ 'is-empty': !signerSlots(s).length }" :aria-label="'添加' + s.label + '签名'" :title="'为' + s.label + '手写签字；多人可继续添加，每个人独立签名'" @click="addSignature(s)"><sa-icon name="pen" :size="14"/>{{ signerSlots(s).length ? '继续签字' : '点击签字' }}</button>
              </div>
            </div>
          </div>
        </section>

        <!-- 上期遗留 NC 复查 -->
        <section class="prev-panel panel" v-if="prevNcs.length">
          <button type="button" class="prev-head" :aria-expanded="prevOpen ? 'true' : 'false'" aria-controls="prevList" @click="prevOpen = !prevOpen">
            <div class="prev-title">
              <span class="prev-icon"><sa-icon name="refresh" :size="19"/></span>
              <div>
                <h2>上期遗留未关闭项 <span class="count-badge">{{ prevNcs.length }}</span></h2>
                <p>来源：{{ record.meta.prev_record_id || '上期归档' }} · 对应第 17 项“前期质量问题整改落实情况”逐条复查</p>
              </div>
            </div>
            <sa-icon name="chevron-down" :class="{ rot: prevOpen }"/>
          </button>
          <div class="prev-list" id="prevList" v-show="prevOpen">
            <article class="prev-item" v-for="p in prevNcs" :key="p.nc_id">
              <div class="prev-item-main">
                <div class="prev-item-top">
                  <span class="mono prev-nc-id">{{ p.nc_id }}</span>
                  <span class="sev-pill" :class="'sev-' + severityClass(p.severity)">{{ p.severity }}</span>
                  <span class="prev-dept"><sa-icon name="building" :size="13"/>{{ p.resp_dept || '—' }} / {{ p.resp_person || '—' }}</span>
                  <span class="prev-due" v-if="p.due_date"><sa-icon name="calendar" :size="13"/>原期限 {{ p.due_date }}</span>
                </div>
                <p class="prev-desc">{{ p.description || '（未填写描述）' }}</p>
                <div class="prev-detail" v-if="p.rectification && p.rectification.measures">
                  <strong>上期整改措施：</strong>{{ p.rectification.measures }}<span v-if="p.rectification.finish_date">（完成于 {{ p.rectification.finish_date }}）</span>
                </div>
                <div class="prev-origin" v-if="p.review && p.review.comment">上期评审意见：{{ p.review.comment }}</div>
              </div>
              <div class="prev-review">
                <label :for="'prevResult-' + p.nc_id">本次现场复查</label>
                <select :id="'prevResult-' + p.nc_id" class="input" v-model="p.onsite_review.result" @change="onOnsiteChange(p)">
                  <option value="pending">待复查</option>
                  <option value="closed">已整改关闭</option>
                  <option value="open">仍未关闭</option>
                </select>
                <input class="input" v-model="p.onsite_review.note" :aria-label="'复核备注：' + p.nc_id + ' 现场复查确认情况（选填）'" placeholder="复核备注：现场复查确认情况（选填）" @input="markDirty">
                <button type="button" class="btn tiny prev-close-btn" :class="{ done: p.onsite_review.result === 'closed' }" :disabled="saving" @click="confirmPrevClosed(p)">
                  <sa-icon name="check" :size="13"/>{{ p.onsite_review.result === 'closed' ? '已确认关闭（可更新复核备注）' : '确认落实并关闭' }}
                </button>
                <div class="prev-checked" v-if="p.onsite_review.result === 'closed' && p.onsite_review.checked_at"><sa-icon name="clock" :size="12"/>复核日期：{{ p.onsite_review.checked_at }}</div>
              </div>
            </article>
          </div>
        </section>

        <div class="workspace-grid">
          <!-- 检查项清单 -->
          <section class="checklist-col">
            <div class="col-head">
              <div><div class="eyebrow">ON-SITE CHECKLIST</div><h2>检查项目</h2></div>
              <div class="col-tools">
                <button v-if="aiPendingCount > 0 && !batchShow" type="button" class="btn small secondary ai-batch-trigger" :disabled="!!aiBusy" title="对全部待分析的现场照片逐张运行本地 AI 识别，可随时中断" @click="startAiBatch(false)">
                  <sa-icon name="sparkles" :size="14"/><span>AI 识别照片</span><span class="ai-count">（{{ aiPendingCount }}）</span>
                </button>
                <span class="muted small">{{ items.length }} 项 · {{ totalSubs }} 个核查点</span>
                <button class="text-btn" @click="toggleAll">
                  <sa-icon name="chevron-down" :size="15" :class="{ rot: allCollapsed }"/>{{ allCollapsed ? '全部展开' : '全部收起' }}
                </button>
              </div>
            </div>

            <!-- 批量识别进度：只在有照片被分析时出现在检查项目上方 -->
            <div v-if="batchShow" class="ai-batch ai-batch-inline">
              <div class="ai-batch-top">
                <div class="ai-batch-text">
                  <sa-icon :name="aiBatch.running ? 'cpu' : (aiBatch.failed.length ? 'alert-triangle' : 'check')" :size="14" :class="{ spin: aiBatch.running }"/>
                  <span>{{ batchCurrentText || batchSummaryText }}</span>
                </div>
                <div class="ai-batch-tools">
                  <span class="ai-batch-pct">{{ batchPct }}%</span>
                  <button v-if="aiBatch.running" type="button" class="btn tiny ai-stop-btn" :disabled="aiBatch.aborted" @click="cancelAiBatch"><sa-icon name="stop" :size="13"/>{{ aiBatch.aborted ? '正在中断…' : '中断' }}</button>
                  <button v-if="!aiBatch.running && aiBatch.failed.length" type="button" class="btn tiny ai-retry-btn" @click="startAiBatch(true)"><sa-icon name="rotate-ccw" :size="13"/>重试失败（{{ aiBatch.failed.length }}）</button>
                  <button v-if="!aiBatch.running" type="button" class="ai-icon-btn" title="收起批量识别结果" aria-label="收起批量识别结果" @click="dismissAiBatch"><sa-icon name="x" :size="14"/></button>
                </div>
              </div>
              <div class="ai-batch-bar" role="progressbar" aria-label="批量识别进度" :aria-valuenow="batchPct" aria-valuemin="0" aria-valuemax="100"><span :style="{ width: batchPct + '%' }"></span></div>
              <div v-if="aiBatch.failed && aiBatch.failed.length" class="ai-batch-fails">
                <div class="ai-batch-fail" v-for="(f, i) in aiBatch.failed" :key="i">
                  <strong>{{ f.label }} · {{ f.filename }} · {{ f.modeLabel || aiModeShort(f.mode) }}</strong>
                  <span>{{ f.error }}</span>
                </div>
              </div>
            </div>

            <div class="item-list">
              <template v-for="(item, idx) in items" :key="item.item_no">
              <div class="group-heading item-group-head" v-if="itemGroupChanged(idx)">
                <span class="group-section-tag" v-if="item.section">{{ item.section }}</span>
                <span class="group-cat-text" v-if="item.category">{{ item.category }}</span>
              </div>
              <article class="check-item"
                       :class="['item-' + itemStatus(item), { collapsed: isCollapsed(item) }]">
                <div class="item-head" @click="toggleCollapse(item)">
                  <div class="item-no">{{ String(item.item_no).padStart(2, '0') }}</div>
                  <div class="item-title">
                    <div class="item-title-row">
                      <h3>检查项 {{ item.item_no }}</h3>
                      <span class="item-status" :class="'is-' + itemStatus(item)">{{ itemStatusLabel(item) }}</span>
                      <span class="item-source-label" v-if="item.source_label" title="源检查表中的原始题号">原题号 {{ item.source_label }}</span>
                    </div>
                    <p>{{ item.sub_items.length }} 个核查子问题</p>
                  </div>
                  <div class="item-score-box" @click.stop>
                    <span class="score-label-small">得分</span>
                    <template v-if="item.max_score <= 10">
                      <div class="score-chips" role="group" :aria-label="'检查项 ' + item.item_no + ' 得分，满分 ' + item.max_score">
                        <button type="button" v-for="n in scoreOptions(item)" :key="n" :class="{ active: Number(item.score) === n }" :aria-pressed="Number(item.score) === n ? 'true' : 'false'" :aria-label="n + ' 分'" @click="setScore(item, n)">{{ n }}</button>
                      </div>
                      <span class="score-max">/ {{ item.max_score }}</span>
                    </template>
                    <template v-else>
                      <input type="number" class="input score-input" v-model.number="item.score" min="0" :max="item.max_score" :aria-label="'检查项 ' + item.item_no + ' 得分，满分 ' + item.max_score" @change="clampScore(item)">
                      <span class="score-max">/ {{ item.max_score }}</span>
                    </template>
                  </div>
                  <button type="button" class="icon-btn collapse-btn" @click.stop="toggleCollapse(item)" :aria-expanded="!isCollapsed(item)" :aria-label="'检查项 ' + item.item_no + (isCollapsed(item) ? '：展开' : '：收起')" title="展开 / 收起">
                    <sa-icon name="chevron-down" :class="{ rot: !isCollapsed(item) }"/>
                  </button>
                </div>

                <div class="item-body" v-show="!isCollapsed(item)">
                  <div class="sub-list">
                    <div class="sub-row" v-for="sub in item.sub_items" :key="sub.sub_id" :class="'sub-' + sub.status">
                      <span class="sub-id mono">{{ sub.sub_id }}</span>
                      <p class="sub-text">{{ sub.text }}</p>
                      <div class="status-seg" role="group" :aria-label="'子问题 ' + sub.sub_id + ' 判定'">
                        <button type="button" :class="{ active: sub.status === 'pass' }" :aria-pressed="sub.status === 'pass' ? 'true' : 'false'" @click="setSubStatus(item, sub, 'pass')"><sa-icon name="check" :size="14"/>符合</button>
                        <button type="button" :class="{ active: sub.status === 'fail' }" :aria-pressed="sub.status === 'fail' ? 'true' : 'false'" @click="setSubStatus(item, sub, 'fail')"><sa-icon name="x" :size="14"/>不符合</button>
                        <button type="button" :class="{ active: sub.status === 'na' }" :aria-pressed="sub.status === 'na' ? 'true' : 'false'" @click="setSubStatus(item, sub, 'na')">不适用</button>
                      </div>
                      <button v-if="sub.status !== 'pending'" type="button" class="sub-reset" title="重置为未检" :aria-label="'将子问题 ' + sub.sub_id + ' 重置为未检'" @click="resetSub(item, sub)"><sa-icon name="rotate-ccw" :size="14"/></button>
                    </div>
                  </div>
                  <div class="item-extra">
                    <label class="extra-record"><span>检查记录</span><input class="input" v-model="item.record_summary" placeholder="记录符合情况或补充说明（选填）" @input="markDirty"></label>
                    <label><span>责任部门</span><input class="input" v-model="item.resp_dept" placeholder="选填" @input="onItemRespInput(item)"></label>
                    <label><span>责任人</span><input class="input" v-model="item.resp_person" placeholder="选填" @input="onItemRespInput(item)"></label>
                  </div>

                  <!-- 第 3 阶段：任意检查项（含未判不符合）均可拍照并运行本地 AI 识图 -->
                  <div class="item-photo-sec">
                    <div class="item-photo-head">
                      <span class="item-photo-title"><sa-icon name="camera" :size="14"/>现场照片与 AI 识图<span class="photo-count" v-if="item.photos && item.photos.length">{{ item.photos.length }} 张</span></span>
                      <div class="item-photo-tools">
                        <button type="button" class="ai-deep-toggle" :class="{ active: isAiDeep('item:' + item.item_no) }" :aria-pressed="isAiDeep('item:' + item.item_no) ? 'true' : 'false'" title="开启后，当前检查项的“纸质记录转文字”改用本机视觉大模型深度识别（适用于手写潦草或复杂表格），不影响其他检查项" @click="toggleAiDeep('item:' + item.item_no)"><sa-icon name="sparkles" :size="12"/>纸质记录深度识别（手写/复杂表格）</button>
                        <label class="photo-add small item-photo-add" :class="{ uploading: uploading.kind === 'item' && uploading.itemNo === item.item_no }" role="button" tabindex="0" :aria-disabled="uploading.kind === 'item' && uploading.itemNo === item.item_no ? 'true' : 'false'" :aria-label="'为检查项 ' + item.item_no + ' 添加现场照片'" @keydown.enter.self.prevent="$event.currentTarget.click()" @keydown.space.self.prevent="$event.currentTarget.click()">
                          <input type="file" accept="image/*" multiple tabindex="-1" :disabled="uploading.kind === 'item' && uploading.itemNo === item.item_no" @change="onItemFiles($event, item.item_no)">
                          <sa-icon :name="uploading.kind === 'item' && uploading.itemNo === item.item_no ? 'refresh' : 'camera'" :size="15" :class="{ spin: uploading.kind === 'item' && uploading.itemNo === item.item_no }"/>
                          <span>{{ uploading.kind === 'item' && uploading.itemNo === item.item_no ? '正在上传…' : '添加现场照片' }}</span>
                        </label>
                      </div>
                    </div>
                    <div class="ai-photo-list" v-if="item.photos && item.photos.length">
                      <div class="ai-photo-item" v-for="p in item.photos" :key="p.id">
                        <div class="ai-photo-main">
                          <div class="photo-thumb" role="button" tabindex="0" :aria-label="'预览照片 ' + p.filename" @click="previewPhoto(p)" @keydown.enter.self.prevent="previewPhoto(p)" @keydown.space.self.prevent="previewPhoto(p)">
                            <img :src="photoUrl(p)" :alt="p.filename">
                            <button type="button" class="photo-del" title="移除照片" :aria-label="'移除照片 ' + p.filename" @click.stop="removeItemPhoto(item, p)"><sa-icon name="x" :size="12"/></button>
                          </div>
                          <div class="ai-photo-meta">
                            <span class="ai-photo-name" :title="p.filename">{{ p.filename }}</span>
                            <span class="ai-photo-state" :class="{ done: p.ai_modes && p.ai_modes.length }">{{ p.ai_modes && p.ai_modes.length ? ('已识别 · ' + p.ai_modes.map(aiModeShort).join(' / ')) : '待分析' }}</span>
                          </div>
                        </div>
                        <div class="ai-photo-btns">
                          <button type="button" v-for="m in aiModes" :key="m.key" class="ai-photo-btn" :class="['m-' + m.key, { active: itemPhotoBusy(item, p, m.key), on: m.key === 'record_transcribe' && isAiDeep('item:' + item.item_no) }]" :disabled="!!aiBusy || aiBatch.running || !!uploading.kind" :title="m.title" @click="runItemAi(item, p, m.key)">
                            <sa-icon :name="itemPhotoBusy(item, p, m.key) ? 'refresh' : m.icon" :size="12" :class="{ spin: itemPhotoBusy(item, p, m.key) }"/><span>{{ itemPhotoBusy(item, p, m.key) ? m.busy : m.label }}</span>
                          </button>
                        </div>
                      </div>
                    </div>
                    <p v-else class="item-photo-empty">尚未添加现场照片。未判为不符合的检查项（如核查设备合格证、计量标签）也可拍照并运行 AI 识图。</p>
                  </div>

                  <!-- 场景 A 过期预警：检查项尚未判不符合时，一键转为不符合并生成 NC -->
                  <div v-if="canConvertExpiry(item)" class="ai-expiry-alert">
                    <div class="ai-expiry-main">
                      <sa-icon name="alert-triangle" :size="19"/>
                      <div>
                        <strong>疑似证件 / 计量标签已超期</strong>
                        <span>AI 识别到早于检查日期 {{ record.meta.check_date }} 的有效期，请核对原件后决定是否判为不符合。</span>
                      </div>
                    </div>
                    <button type="button" class="btn small ai-convert-btn" @click="requestConvertExpiry(item)"><sa-icon name="zap" :size="14"/>疑似超期，一键转为不符合并生成 NC</button>
                    <div v-if="aiExpiryPicker === item.item_no" class="ai-expiry-pick">
                      <span>请选择要判为“不符合”的子问题：</span>
                      <button type="button" class="ai-expiry-sub" v-for="s in item.sub_items" :key="s.sub_id" @click="convertExpiryToNc(item, s)"><span class="mono">{{ s.sub_id }}</span>{{ s.text }}</button>
                    </div>
                  </div>

                  <ai-note-box v-if="item.ai_ocr_note || item.ai_vision_note" :ocr-note="item.ai_ocr_note || ''" :vision-note="item.ai_vision_note || ''" :busy="!!aiBusy || aiBatch.running" @adopt="adoptItemAi(item, $event)"></ai-note-box>

                  <div v-if="itemHasFail(item)" class="item-fail-note">
                    <sa-icon name="alert-triangle" :size="15"/>
                    <span>存在不符合子项，已关联 {{ linkedNcIds(item).join('、') || 'NC 卡片' }}。请在右侧卡片补充事实描述、现场照片与责任信息。</span>
                  </div>
                </div>
              </article>
              </template>
            </div>
          </section>

          <!-- NC 卡片侧栏 -->
          <aside class="nc-rail">
            <div class="nc-rail-head">
              <div><div class="eyebrow">NONCONFORMITY · CARA VIEW</div><h2>不符合项卡片 <span class="count-badge danger">{{ ncs.length }}</span></h2></div>
              <span class="rail-sub" v-if="ncs.length">{{ openNcCount }} 项待闭环</span>
            </div>
            <div v-if="!ncs.length" class="nc-empty">
              <div class="nc-empty-icon"><sa-icon name="shield" :size="30"/></div>
              <h3>暂无不符合项</h3>
              <p>在左侧将任一子问题标记为“不符合”，这里会实时生成一张仿 IATF CARA 风格的 NC 卡片并自动编号。</p>
            </div>
            <div v-else class="nc-list">
              <nc-card v-for="nc in record.nc_records" :key="nc.nc_id" :nc="nc" :record="record"
                       :uploading-kind="uploading.ncId === nc.nc_id ? uploading.kind : ''"
                       :ai-busy="aiBusy" :ai-deep="isAiDeep('nc:' + nc.nc_id)" @toggle-deep="toggleAiDeep('nc:' + nc.nc_id)"
                       @dirty="markDirty" @remove="removeNc(nc)" @upload="uploadPhotos"
                       @remove-photo="removePhoto" @preview="previewPhoto" @sync-resp="syncRespFromNc(nc)" @ai-run="runNcAi"></nc-card>
            </div>
            <div class="rail-tip">
              <sa-icon name="info" :size="15"/>
              <p>更改先保存在当前页面，点击顶部“保存”后写入本机 data/records。将子项改回符合时，空白卡片会自动撤销；已填写的卡片会保留为孤立项供确认。</p>
            </div>
          </aside>
        </div>
        </div>

        <!-- 第 4 阶段：NC 整改评审对比台（并排对比整改前后证据、同步放大、接受关闭 / 驳回重改、任务闭环） -->
        <rectify-review v-if="reviewMode" id="panel-review" role="tabpanel" aria-labelledby="tab-review" :record="record" :record-id="recordId" :busy="saving || generatingRectify || importingReceipts"
                        @dirty="markDirty" @decided="onReviewDecided" @generate="generateRectifyHtml" @import-files="importReceipts" @close-record="closeRecord"></rectify-review>

        <signature-pad :open="sigPad.open" :role-label="sigPad.label" :initial="sigPad.initial"
                       @close="sigPad.open = false" @apply="applySignature"></signature-pad>

        <div v-if="lightbox" class="lightbox" role="dialog" aria-modal="true" aria-label="现场照片大图预览" v-dialog="closeLightbox" @click="closeLightbox">
          <button type="button" class="lightbox-close" aria-label="关闭照片预览" data-autofocus @click.stop="closeLightbox"><sa-icon name="x"/></button>
          <img :src="lightbox.url" :alt="lightbox.filename">
          <div class="lightbox-cap">{{ lightbox.filename }}</div>
        </div>

        <!-- 用手机现场检查：① 同一局域网扫码连网 ② 离线任务文件（微信分享给远程检查员） -->
        <div v-if="mobileModal" class="modal-backdrop qr-backdrop" @mousedown.self="closeMobileModal">
          <div class="modal qr-modal" role="dialog" aria-modal="true" aria-label="用手机现场检查" v-dialog="closeMobileModal">
            <div class="modal-head">
              <div><div class="eyebrow">MOBILE INSPECTION · 手机现场检查</div><h2>用手机现场检查</h2></div>
              <button type="button" class="icon-btn" title="关闭" aria-label="关闭手机检查弹窗" @click="closeMobileModal"><sa-icon name="x"/></button>
            </div>
            <div class="modal-body qr-body">
              <div class="editor-mode-tabs qr-mode-tabs" role="tablist" aria-label="选择任务分发方式">
                <button type="button" class="editor-mode-tab" :class="{ active: mobileTab === 'lan' }" role="tab" :aria-selected="mobileTab === 'lan' ? 'true' : 'false'" @click="switchMobileTab('lan')"><sa-icon name="smartphone" :size="15"/>扫码连网</button>
                <button type="button" class="editor-mode-tab" :class="{ active: mobileTab === 'offline' }" role="tab" :aria-selected="mobileTab === 'offline' ? 'true' : 'false'" @click="switchMobileTab('offline')"><sa-icon name="download" :size="15"/>离线任务文件</button>
              </div>
              <template v-if="mobileTab === 'lan'">
              <div v-if="mobileLinkBusy" class="qr-loading">
                <span class="spinner big"></span><p>正在获取本机局域网地址并生成二维码…</p>
              </div>
              <template v-else-if="mobileLink">
                <div v-if="mobileLink.loopback_only" class="qr-blocked" role="alert">
                  <div class="qr-blocked-icon"><sa-icon name="alert-triangle" :size="24"/></div>
                  <div class="qr-blocked-copy">
                    <strong>当前服务只监听本机 127.0.0.1，手机无法连接</strong>
                    <p>请关闭当前启动窗口，双击项目目录下的 <code>start.bat</code> 重新启动（自动监听 0.0.0.0:8000 并开启 HTTPS:8443），刷新本页后即可扫码。</p>
                    <p class="qr-blocked-alt">暂时不方便重启？切换到 <button type="button" class="text-btn accent" @click="switchMobileTab('offline')">离线任务文件</button> 可直接通过微信发给检查员。</p>
                  </div>
                </div>
                <template v-else>
                <div class="qr-net-card" :class="{ manual: mobileMode === 'manual' }">
                  <div class="qr-net-head">
                    <div class="qr-net-status">
                      <span class="qr-net-dot" :class="{ manual: mobileMode === 'manual', error: !!mobilePollError }"></span>
                      <strong>{{ mobileMode === 'manual' ? '手动指定地址' : '当前网络' }}</strong>
                      <span class="qr-net-cur" v-if="activeMobileChoice"><code>{{ activeMobileChoice.ip }}</code> · {{ String(activeMobileChoice.scheme || '').toUpperCase() }} :{{ activeMobileChoice.port }}</span>
                      <span class="qr-net-refreshing" v-if="mobileRefreshing">检测中…</span>
                    </div>
                    <div class="qr-net-actions">
                      <span class="qr-net-time" v-if="mobileLastLabel">{{ mobileLastLabel }}</span>
                      <button type="button" class="btn small ghost qr-redetect-btn" :disabled="mobileRefreshing || mobileManualBusy" :title="mobileMode === 'manual' ? '退出手动地址并重新检测当前网络' : '立即重新检测当前网络环境'" @click="redetectMobile"><sa-icon name="refresh" :size="13" :class="{ spin: mobileRefreshing }"/>重新检测</button>
                    </div>
                  </div>
                  <p class="qr-poll-error" v-if="mobilePollError"><sa-icon name="alert-triangle" :size="14"/><span>{{ mobilePollError }}</span></p>
                </div>

                <div class="qr-layout">
                  <div class="qr-box">
                    <div ref="qrBox" class="qr-canvas" role="img" :aria-label="'手机扫码打开检查任务 ' + mobileLink.record_id + ' 的二维码'"></div>
                    <div class="qr-task mono">{{ mobileLink.record_id }}</div>
                    <div class="qr-caption">手机相机扫码打开</div>
                  </div>
                  <div class="qr-info">
                    <div class="qr-steps">
                      <div><span>1</span><p>手机与电脑连接同一 Wi-Fi 或热点</p></div>
                      <div><span>2</span><p>系统相机扫码，自动拉取当前任务</p></div>
                      <div><span>3</span><p>按提示信任证书后，可断网检查、拍照、签字</p></div>
                    </div>
                  </div>
                </div>

                <div v-if="activeMobileWarning" class="qr-warning"><sa-icon name="alert-triangle" :size="14"/><span>{{ activeMobileWarning }}</span></div>

                <div class="qr-link-row">
                  <div class="qr-link-head">
                    <span class="field-label">手机入口链接</span>
                    <a v-if="activeMobileChoice && activeMobileChoice.scheme === 'https'" class="text-btn accent" :href="activeMobileCaUrl" target="_blank" rel="noopener">下载 CA 证书（手机首次安装）</a>
                  </div>
                  <div class="qr-url-box"><code>{{ activeMobileUrl }}</code><button class="btn small secondary" @click="copyMobileLink(activeMobileUrl)"><sa-icon name="copy" :size="15"/>复制链接</button></div>
                </div>

                <details class="qr-more">
                  <summary>网络地址与高级设置</summary>
                  <div class="qr-more-body">
                    <div class="qr-switch-line" v-if="mobileChoices.length && mobileMode !== 'manual'">
                      <label class="field-label" for="mobileChoice">切换检测到的网络地址</label>
                      <select id="mobileChoice" class="input qr-choice-select" :value="mobileChoiceKey" @change="applyMobileChoice">
                        <option v-for="c in mobileChoices" :key="c.key" :value="c.key">{{ c.label }}</option>
                      </select>
                    </div>
                    <p class="qr-switch-hint" v-if="mobileMode !== 'manual'">每 3 秒自动检测网络；更换 Wi-Fi 或热点后二维码自动更新，无需重启。</p>
                    <p class="qr-switch-hint" v-else>自动检测已暂停，可重新填写地址或恢复自动检测。</p>
                    <div class="qr-manual-toggle">
                      <button type="button" class="text-btn" @click="toggleMobileManual">{{ mobileManualOpen ? '收起手动创建' : '手动指定 IP / 地址' }}</button>
                      <button type="button" class="text-btn accent" v-if="mobileMode === 'manual'" :disabled="mobileRefreshing" @click="restoreAutoMobile">恢复自动检测</button>
                    </div>
                    <div class="qr-manual-panel" v-if="mobileManualOpen">
                      <div class="qr-manual-fields">
                        <label class="qr-manual-field grow"><span>电脑 IP / 主机名</span><input class="input" v-model.trim="mobileManualHost" placeholder="如 192.168.1.100 或 my-pc" autocomplete="off" spellcheck="false" @keyup.enter="applyManualMobile"></label>
                        <label class="qr-manual-field scheme"><span>协议</span><select class="input" v-model="mobileManualScheme" @change="onManualSchemeChange"><option value="https" :disabled="mobileLink && !mobileLink.https_enabled">HTTPS</option><option value="http">HTTP</option></select></label>
                        <label class="qr-manual-field port"><span>端口</span><input class="input" type="number" min="1" max="65535" v-model="mobileManualPort" @keyup.enter="applyManualMobile"></label>
                        <button type="button" class="btn small primary qr-manual-go" :disabled="mobileManualBusy" @click="applyManualMobile"><sa-icon :name="mobileManualBusy ? 'refresh' : 'link'" :size="14" :class="{ spin: mobileManualBusy }"/>{{ mobileManualBusy ? '生成中…' : '生成二维码' }}</button>
                      </div>
                      <p class="qr-manual-err" v-if="mobileManualError"><sa-icon name="alert-circle" :size="14"/><span>{{ mobileManualError }}</span></p>
                      <p class="qr-manual-tip">手动地址仅本次生效，不写入配置。</p>
                    </div>
                    <div class="qr-notice" v-if="mobileNotice" role="status"><sa-icon name="info" :size="14"/><span>{{ mobileNotice }}</span><button type="button" class="qr-notice-x" title="知道了" aria-label="关闭提示" @click="mobileNotice = ''">×</button></div>
                    <p class="qr-more-text">手机端数据保存在浏览器中，回传前请勿清除浏览器数据；没有局域网时，可在手机端导出 ZIP 回传，或改用「离线任务文件」。</p>
                  </div>
                </details>

                <details class="qr-more qr-wifi-more">
                  <summary>审核员不在同一 Wi-Fi？生成 Wi-Fi 连接二维码</summary>
                  <div class="qr-more-body wifi-connect">
                    <p class="qr-more-text">手机系统相机先扫 Wi-Fi 二维码加入网络，再扫上方任务二维码。适用于同一热点下的多位审核员，免去手输密码。</p>
                    <div class="wifi-form">
                      <label class="wifi-field grow"><span>Wi-Fi 名称（SSID）</span><input class="input" v-model.trim="wifiSsid" placeholder="如：OPPO A3x 5G" autocomplete="off" spellcheck="false"></label>
                      <label class="wifi-field grow"><span>Wi-Fi 密码</span><input class="input" v-model="wifiPassword" type="text" placeholder="开放网络可留空" autocomplete="off" spellcheck="false"></label>
                      <label class="wifi-field sec"><span>加密方式</span><select class="input" v-model="wifiSecurity"><option value="WPA">WPA / WPA2 / WPA3</option><option value="WEP">WEP</option><option value="nopass">无密码</option></select></label>
                      <button type="button" class="btn small primary wifi-gen-btn" @click="buildWifiQr"><sa-icon name="wifi" :size="15"/>生成 Wi-Fi 二维码</button>
                    </div>
                    <p class="qr-manual-err" v-if="wifiQrError"><sa-icon name="alert-circle" :size="14"/><span>{{ wifiQrError }}</span></p>
                    <div class="wifi-qr-wrap" v-if="wifiQrText">
                      <div ref="wifiQrBox" class="wifi-qr-canvas" role="img" :aria-label="'连接 Wi-Fi ' + wifiSsid + ' 的二维码'"></div>
                      <div class="wifi-qr-side">
                        <strong>{{ wifiSsid }}</strong>
                        <p>用手机系统相机扫左侧二维码加入 Wi-Fi，再扫上方任务二维码打开任务。</p>
                        <p class="wifi-qr-note">微信扫一扫可能只显示文本，扫码连 Wi-Fi 请用系统相机。</p>
                      </div>
                    </div>
                  </div>
                </details>
                </template>
              </template>
              </template>

              <!-- 离线任务文件：不在电脑身边、无法扫码连网的检查员 -->
              <div v-else class="offline-panel">
                <div class="offline-hero">
                  <div class="offline-hero-icon"><sa-icon name="package" :size="24"/></div>
                  <div class="offline-hero-copy">
                    <strong>导出离线检查任务</strong>
                    <p>发给不在电脑身边的检查员，微信发送即可，无需联网。</p>
                  </div>
                </div>
                <div class="offline-action">
                  <button type="button" class="btn primary offline-export-btn" :disabled="offlineBusy" @click="downloadOfflineTask"><sa-icon :name="offlineBusy ? 'refresh' : 'download'" :class="{ spin: offlineBusy }"/>{{ offlineBusy ? '正在打包任务与照片…' : '导出离线检查任务 (.html)' }}</button>
                  <span class="offline-action-meta">含 {{ items.length }} 个检查项 · {{ offlineSubCount }} 个核查点 · {{ offlinePhotoCount }} 张现场照片<template v-if="offlineSignatureImageCount"> · {{ offlineSignatureImageCount }} 张手写签名</template></span>
                </div>
                <ol class="offline-flow">
                  <li><span class="offline-step-no">1</span><div><strong>微信发送</strong><p>把下载的 HTML 文件发给检查员</p></div></li>
                  <li><span class="offline-step-no">2</span><div><strong>离线填写</strong><p>对方用手机浏览器打开，完成后导出回传文件</p></div></li>
                  <li><span class="offline-step-no">3</span><div><strong>导入合并</strong><p>工作台点「导入手机数据包」选择回传 JSON</p></div></li>
                </ol>
                <details class="qr-more">
                  <summary>文件内容与合并说明</summary>
                  <div class="qr-more-body">
                    <p class="qr-more-text">任务文件只在本机生成，不包含电脑 IP、端口或访问令牌，可安全通过微信发送。回传文件只含本次检查结果、新增照片与签名，导入时与 PC 最新记录合并，不覆盖整改评审数据。</p>
                  </div>
                </details>
              </div>
            </div>
            <div class="modal-foot">
              <span class="foot-note"><sa-icon name="shield" :size="14"/>{{ mobileTab === 'offline' ? '文件仅在本机生成，不含电脑地址与访问令牌' : '仅在同一局域网内传输，数据不经过外网' }}</span>
              <div class="foot-right"><button class="btn ghost" @click="closeMobileModal">关闭</button></div>
            </div>
          </div>
        </div>
      </section>

      <div v-else-if="loading" class="page loading-page">
        <div class="spinner big"></div>
        <p>正在载入检查记录…</p>
      </div>

      <div v-else class="page">
        <div class="empty-state error">
          <div class="empty-illus danger"><sa-icon name="alert-circle" :size="34"/></div>
          <h3>无法打开检查记录</h3>
          <p>{{ loadError || '记录不存在或已删除。' }}</p>
          <div class="empty-actions"><button class="btn primary" @click="$emit('back')">返回工作台</button></div>
        </div>
      </div>
    `,
  };
})();
