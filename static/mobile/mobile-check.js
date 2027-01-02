/* SiteAudit Local · 手机端检查项、NC 卡片、上期复查与照片处理逻辑 */
(function () {
  const M = window.SiteAuditMobile;
  const DB = window.SiteAuditDB;

  M.options.computed.allCollapsed = function () {
    return this.items.length > 0 && this.items.every((it) => !!this.collapsed[it.item_no]);
  };

  Object.assign(M.options.methods, {
    // ------------------------------------------------------------ 展开 / 收起
    initCollapsed() {
      const map = {};
      this.items.forEach((it, idx) => {
        const hasWork = (it.sub_items || []).some((s) => s.status !== 'pending');
        map[it.item_no] = !(idx === 0 || hasWork);
      });
      this.collapsed = map;
    },
    isCollapsed(item) { return !!this.collapsed[item.item_no]; },
    toggleItem(item) {
      this.collapsed = Object.assign({}, this.collapsed, { [item.item_no]: !this.collapsed[item.item_no] });
    },
    toggleAll() {
      const target = !this.allCollapsed;
      const map = {};
      if (target) this.items.forEach((it) => { map[it.item_no] = true; });
      this.collapsed = map;
    },

    // ------------------------------------------------------------ 检查项状态与评分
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
    scoreOptions(item) {
      const max = Math.max(0, Number(item.max_score) || 0);
      return Array.from({ length: max + 1 }, (_, i) => i);
    },
    setScore(item, n) {
      item.score = Number(n);
      this.touchAndSave(true);
    },
    onScoreInput(item, e) {
      const max = Number(item.max_score) || 0;
      const val = Math.round(Number(e.target.value) || 0);
      item.score = Math.max(0, Math.min(max, val));
      e.target.value = item.score;
      this.touchAndSave(true);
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

    // ------------------------------------------------------------ NC 自动联动
    findNcById(ncId) { return this.ncs.find((n) => n.nc_id === ncId) || null; },
    findItemByNo(itemNo) { return this.items.find((it) => it.item_no === itemNo) || null; },
    findNc(itemNo, subId) { return this.ncs.find((nc) => nc.linked_item_no === itemNo && nc.linked_sub_id === subId) || null; },
    ncsForSub(item, sub) {
      if (sub.status !== 'fail') return [];
      return this.ncs.filter((nc) => nc.linked_item_no === item.item_no && nc.linked_sub_id === sub.sub_id);
    },
    ensureNc(item, sub) {
      let nc = this.findNc(item.item_no, sub.sub_id);
      if (nc) return nc;
      const ids = this.ncs.map((n) => n.nc_id);
      nc = {
        nc_id: M.nextNcId(this.record.meta.record_id, ids),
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
      return nc;
    },
    ncStatus(nc) {
      const decision = (nc.review && nc.review.decision) || 'pending';
      if (decision === 'accepted') return '已关闭';
      if (decision === 'rejected') return '驳回重改';
      return '待整改';
    },
    sevClass(sev) { return M.severityClass(sev); },

    async removeNcInternal(item, nc) {
      if (!nc) return;
      const rid = this.record.meta.record_id;
      try { await DB.deletePhotosForNc(rid, nc.nc_id); } catch (e) { /* ignore */ }
      [].concat(nc.photos_before || [], (nc.rectification && nc.rectification.photos_after) || []).forEach((p) => {
        if (this.photoUrls[p.id]) {
          try { URL.revokeObjectURL(this.photoUrls[p.id]); } catch (e) { /* ignore */ }
          const copy = Object.assign({}, this.photoUrls);
          delete copy[p.id];
          this.photoUrls = copy;
        }
      });
      const idx = this.record.nc_records.findIndex((n) => n.nc_id === nc.nc_id);
      if (idx >= 0) this.record.nc_records.splice(idx, 1);
      if (item) this.syncSummary(item);
    },

    async setSub(item, sub, target) {
      if (sub.status === target) return;
      const old = sub.status;
      if (old === 'fail' && target !== 'fail') {
        const nc = this.findNc(item.item_no, sub.sub_id);
        if (nc) {
          if (!M.isUntouchedNc(nc)) {
            const label = { pass: '符合', na: '不适用', pending: '未检' }[target] || target;
            const ok = window.confirm(`该不符合项已填写内容，改为“${label}”将删除此 NC 卡片及照片，是否继续？`);
            if (!ok) return;
          }
          await this.removeNcInternal(item, nc);
        }
      }
      sub.status = target;
      if (target === 'fail') this.ensureNc(item, sub);
      this.autoScore(item);
      this.syncSummary(item);
      await this.touchAndSave(true);
    },

    async allPass(item) {
      const linked = this.ncs.filter((nc) => nc.linked_item_no === item.item_no);
      if (linked.some((nc) => !M.isUntouchedNc(nc))) {
        if (!window.confirm('“全选符合”将删除本项下已填写的不符合项及照片，是否继续？')) return;
      }
      for (const nc of linked) await this.removeNcInternal(item, nc);
      (item.sub_items || []).forEach((s) => { s.status = 'pass'; });
      item.score = Number(item.max_score) || 0;
      this.syncSummary(item);
      await this.touchAndSave(true);
      this.toast(`检查项 ${item.item_no} 已全选符合，得分 ${item.score} 分`, 'success', 2000);
    },

    setNcSeverity(item, nc, sev) {
      nc.severity = sev;
      this.touchAndSave(true);
    },

    syncSummary(item) {
      if (!item) return;
      const linked = this.ncs.filter((nc) => nc.linked_item_no === item.item_no);
      if (!linked.length) { item.record_summary = ''; return; }
      const parts = [`不符合：${M.uniq(linked.map((n) => n.linked_sub_id)).join('、')}`];
      const depts = M.uniq(linked.map((n) => n.resp_dept));
      if (depts.length) parts.push(`责任部门：${depts.join('、')}`);
      const persons = M.uniq(linked.map((n) => n.resp_person));
      if (persons.length) parts.push(`责任人：${persons.join('、')}`);
      const dues = M.uniq(linked.map((n) => n.due_date)).sort();
      if (dues.length) parts.push(`整改期限：${dues[0]}`);
      const photos = linked.reduce((sum, n) => sum + ((n.photos_before && n.photos_before.length) || 0), 0);
      if (photos) parts.push(`现场照片 ${photos} 张`);
      item.record_summary = parts.join('；');
    },

    onNcInput(item, nc) {
      this.syncSummary(item);
      this.touchAndSave(false);
    },

    setDue(nc, days) {
      nc.due_date = M.todayISO(days);
      const item = this.findItemByNo(nc.linked_item_no);
      this.syncSummary(item);
      this.touchAndSave(true);
    },

    // ------------------------------------------------------------ 上期遗留 NC 复查
    setPrevResult(p, result) {
      if (!p.onsite_review) p.onsite_review = { result: 'pending', note: '', checked_at: '', photos: [] };
      p.onsite_review.result = result;
      p.onsite_review.checked_at = M.todayISO();
      this.touchAndSave(true);
    },
    onPrevNote(p) { this.touchAndSave(false); },

    // ------------------------------------------------------------ 照片：压缩后存入 IndexedDB
    makePhotoFilename(recordId, ncId, kind) {
      const stamp = Date.now().toString(36);
      const rand = Math.random().toString(36).slice(2, 6);
      return M.safeFilename(`${recordId}_${ncId}_${kind}_${stamp}${rand}.jpg`, 'photo.jpg');
    },

    async addPhotos(recordId, ncId, kind, files, appendPhoto) {
      if (!files || !files.length || this.photoBusy) return;
      this.photoBusy = true;
      let added = 0;
      try {
        for (const file of Array.from(files)) {
          this.autoSaveLabel = '正在压缩照片…';
          const blob = await M.compressImage(file, 1600, 0.75);
          const filename = this.makePhotoFilename(recordId, ncId, kind);
          const photo = { id: M.uid('ph_'), filename, mime: 'image/jpeg', path: 'images/' + filename, caption: '' };
          await DB.putPhoto(recordId, ncId, kind, photo, blob);
          this.setPhotoUrl(photo.id, blob);
          appendPhoto(photo);
          added += 1;
        }
        if (kind !== 'prev') {
          const nc = this.findNcById(ncId);
          if (nc) this.syncSummary(this.findItemByNo(nc.linked_item_no));
        }
        await this.touchAndSave(true);
        if (added) this.toast(`已压缩并保存 ${added} 张照片`, 'success', 2200);
      } catch (e) {
        if (added) await this.touchAndSave(true);
        this.toast('照片处理失败：' + (e.message || '未知错误'), 'error');
      } finally {
        this.photoBusy = false;
      }
    },

    async onNcPhoto(e, item, nc) {
      const files = Array.from(e.target.files || []);
      e.target.value = '';
      if (!files.length) return;
      await this.addPhotos(this.record.meta.record_id, nc.nc_id, 'before', files, (photo) => {
        if (!Array.isArray(nc.photos_before)) nc.photos_before = [];
        nc.photos_before.push(photo);
      });
    },

    async onPrevPhoto(e, p) {
      const files = Array.from(e.target.files || []);
      e.target.value = '';
      if (!files.length) return;
      if (!p.onsite_review) p.onsite_review = { result: 'pending', note: '', checked_at: '', photos: [] };
      if (!Array.isArray(p.onsite_review.photos)) p.onsite_review.photos = [];
      await this.addPhotos(this.record.meta.record_id, p.nc_id, 'prev', files, (photo) => {
        p.onsite_review.photos.push(photo);
      });
    },

    async removeNcPhoto(item, nc, kind, photo) {
      const arr = kind === 'before' ? nc.photos_before : (nc.rectification && nc.rectification.photos_after);
      if (!arr) return;
      const idx = arr.findIndex((p) => p.id === photo.id);
      if (idx >= 0) {
        arr.splice(idx, 1);
        M.markPhotoRemoved(this.record.meta, photo.id);
      }
      try { await DB.deletePhoto(this.record.meta.record_id, nc.nc_id, kind, photo.id); } catch (e) { /* ignore */ }
      if (this.photoUrls[photo.id]) {
        try { URL.revokeObjectURL(this.photoUrls[photo.id]); } catch (e) { /* ignore */ }
        const copy = Object.assign({}, this.photoUrls);
        delete copy[photo.id];
        this.photoUrls = copy;
      }
      this.syncSummary(item);
      await this.touchAndSave(true);
    },

    async removePrevPhoto(p, photo) {
      if (!p.onsite_review || !Array.isArray(p.onsite_review.photos)) return;
      const idx = p.onsite_review.photos.findIndex((x) => x.id === photo.id);
      if (idx >= 0) {
        p.onsite_review.photos.splice(idx, 1);
        M.markPhotoRemoved(this.record.meta, photo.id);
      }
      try { await DB.deletePhoto(this.record.meta.record_id, p.nc_id, 'prev', photo.id); } catch (e) { /* ignore */ }
      if (this.photoUrls[photo.id]) {
        try { URL.revokeObjectURL(this.photoUrls[photo.id]); } catch (e) { /* ignore */ }
        const copy = Object.assign({}, this.photoUrls);
        delete copy[photo.id];
        this.photoUrls = copy;
      }
      await this.touchAndSave(true);
    },
  });
})();
