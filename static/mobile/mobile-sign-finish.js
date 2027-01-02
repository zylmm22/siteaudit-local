/* SiteAudit Local · 手机端手写签名板、ZIP 打包、双通道回传 */
(function () {
  const M = window.SiteAuditMobile;
  const DB = window.SiteAuditDB;

  Object.assign(M.options.methods, {
    // ------------------------------------------------------------ 手写签名
    async removeSig(slot) {
      if (!this.record) return;
      const label = (slot.name ? slot.roleLabel + ' · ' + slot.name : slot.roleLabel) || '';
      if (!window.confirm(`确定清除“${label}”的签名吗？`)) return;
      M.clearSignerImage(this.record, slot.role, slot.id);
      await this.touchAndSave(true);
    },
    openSig(slot) {
      this.sigRole = slot.role;
      this.sigId = slot.id;
      this.sigRoleLabel = slot.name ? `${slot.roleLabel} · ${slot.name}` : slot.roleLabel;
      this.sigInitial = slot.image || '';
      this.sigOpen = true;
      this.$nextTick(() => this.initSigCanvas());
    },
    closeSig() { this.sigOpen = false; this.sigDrawing = false; },
    initSigCanvas(preserveSnapshot) {
      const canvas = this.$refs.sigCanvas;
      if (!canvas) return;
      const rect = canvas.getBoundingClientRect();
      const dpr = window.devicePixelRatio || 1;
      canvas.width = Math.max(1, Math.round(rect.width * dpr));
      canvas.height = Math.max(1, Math.round(rect.height * dpr));
      const ctx = canvas.getContext('2d');
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      ctx.lineWidth = 3.4;
      ctx.lineCap = 'round';
      ctx.lineJoin = 'round';
      ctx.strokeStyle = '#1b1b1b';
      this.sigCtx = ctx;
      this.sigHasStroke = false;
      this.sigDrawing = false;
      this.sigLast = null;
      const token = (this._sigCanvasToken = (this._sigCanvasToken || 0) + 1);
      // 旋转/尺寸变化：把刚手写的位图快照同步画回新画布，并保持“本次有新笔迹”状态，
      // 否则确认保存时会被误判为未修改而静默丢弃签名。
      if (preserveSnapshot) {
        const w = rect.width;
        const h = rect.height;
        ctx.drawImage(preserveSnapshot, 0, 0, preserveSnapshot.width, preserveSnapshot.height, 0, 0, w, h);
        this.sigHasStroke = true;
        return;
      }
      if (M.isDataImage(this.sigInitial)) {
        const img = new Image();
        img.onload = () => {
          if (!this.sigCtx || token !== this._sigCanvasToken) return;
          const w = rect.width;
          const h = rect.height;
          const scale = Math.min(w / img.width, h / img.height);
          const dw = img.width * scale;
          const dh = img.height * scale;
          this.sigCtx.drawImage(img, (w - dw) / 2, (h - dh) / 2, dw, dh);
        };
        img.src = this.sigInitial;
      }
    },
    sigPos(e) {
      const rect = this.$refs.sigCanvas.getBoundingClientRect();
      return { x: e.clientX - rect.left, y: e.clientY - rect.top };
    },
    sigStart(e) {
      if (!this.sigCtx) return;
      e.preventDefault();
      this.sigDrawing = true;
      this.sigHasStroke = true;
      const p = this.sigPos(e);
      this.sigCtx.beginPath();
      this.sigCtx.moveTo(p.x, p.y);
      this.sigCtx.lineTo(p.x + 0.01, p.y + 0.01);
      this.sigCtx.stroke();
      this.sigLast = p;
      if (this.$refs.sigCanvas.setPointerCapture) {
        try { this.$refs.sigCanvas.setPointerCapture(e.pointerId); } catch (err) { /* ignore */ }
      }
    },
    sigMove(e) {
      if (!this.sigDrawing || !this.sigCtx) return;
      e.preventDefault();
      const p = this.sigPos(e);
      const mid = { x: (this.sigLast.x + p.x) / 2, y: (this.sigLast.y + p.y) / 2 };
      this.sigCtx.beginPath();
      this.sigCtx.moveTo(this.sigLast.x, this.sigLast.y);
      this.sigCtx.quadraticCurveTo(this.sigLast.x, this.sigLast.y, mid.x, mid.y);
      this.sigCtx.stroke();
      this.sigLast = p;
    },
    sigEnd() { this.sigDrawing = false; },
    sigClear() {
      const canvas = this.$refs.sigCanvas;
      if (!canvas || !this.sigCtx) return;
      this.sigCtx.save();
      this.sigCtx.setTransform(1, 0, 0, 1, 0, 0);
      this.sigCtx.clearRect(0, 0, canvas.width, canvas.height);
      this.sigCtx.restore();
      this.sigHasStroke = false;
      this.sigInitial = '';
    },
    async sigApply() {
      if (!this.sigHasStroke) {
        if (this.sigInitial) { this.closeSig(); return; }
        this.toast('请先在签名区域手写签名。', 'warn');
        return;
      }
      const canvas = this.$refs.sigCanvas;
      const out = document.createElement('canvas');
      out.width = 640;
      out.height = 220;
      const octx = out.getContext('2d');
      octx.drawImage(canvas, 0, 0, out.width, out.height);
      const dataUrl = out.toDataURL('image/png');
      M.applySignerImage(this.record, this.sigRole, this.sigId, dataUrl);
      this.sigOpen = false;
      await this.touchAndSave(true);
      this.toast(this.sigRoleLabel + '签名已保存到本机', 'success', 2200);
    },

    // ------------------------------------------------------------ 完成检查与 ZIP 打包
    openFinish() {
      this.finishMsg = '';
      this.uploadOk = false;
      this.online = navigator.onLine;
      this.finishOpen = true;
    },
    closePreview() { this.previewPhoto = null; },
    closeFinish() { if (!this.finishBusy) this.finishOpen = false; },

    referencedPhotoNames() {
      const names = new Set();
      const add = (arr) => (arr || []).forEach((p) => { if (p && p.filename) names.add(p.filename); });
      (this.record.nc_records || []).forEach((nc) => {
        add(nc.photos_before);
        add(nc.rectification && nc.rectification.photos_after);
      });
      (this.record.prev_unclosed_ncs || []).forEach((p) => {
        add(p.onsite_review && p.onsite_review.photos);
      });
      return names;
    },

    async buildZipBlob() {
      if (!this.record) throw new Error('没有可导出的任务');
      if (typeof window.JSZip !== 'function') throw new Error('JSZip 库未加载，请刷新页面后重试');
      const record = M.clone(this.record);
      // 规范数据在 meta.signers（含稳定 id）；同时刷新旧字段镜像，兼容不带清单的旧任务回传。
      M.ensureSigners(record.meta);
      M.syncLegacySignatures(record.meta);
      record.meta.updated_at = new Date().toISOString();
      const zip = new JSZip();
      zip.file('record.json', JSON.stringify(record, null, 2));
      const rows = await DB.getPhotoRows(record.meta.record_id);
      const byName = {};
      rows.forEach((r) => { byName[r.filename] = r; });
      const names = this.referencedPhotoNames();
      let added = 0;
      for (const filename of names) {
        const row = byName[filename];
        if (!row || !row.blob) throw new Error('本机照片数据缺失：' + filename);
        zip.file('images/' + filename, row.blob);
        added += 1;
      }
      const blob = await zip.generateAsync({ type: 'blob', compression: 'DEFLATE', compressionOptions: { level: 6 } });
      return { blob, filename: `${record.meta.record_id}_mobile.zip`, photoCount: added };
    },

    async downloadZip() {
      if (this.finishBusy) return;
      this.finishBusy = true;
      this.finishMsg = '';
      try {
        const { blob, filename, photoCount } = await this.buildZipBlob();
        this.lastZipBlob = blob;
        this.lastZipName = filename;
        M.triggerDownload(blob, filename);
        this.uploadOk = true;
        this.finishMsg = `已生成 ${filename}（${photoCount} 张压缩照片 + record.json），请在浏览器下载列表中查看。`;
        this.toast('离线数据包已开始下载。', 'success', 3000);
      } catch (e) {
        this.uploadOk = false;
        this.finishMsg = '导出失败：' + (e.message || '未知错误');
        this.toast(this.finishMsg, 'error');
      } finally {
        this.finishBusy = false;
      }
    },

    async uploadToPC() {
      if (this.finishBusy) return;
      if (!navigator.onLine) {
        this.uploadOk = false;
        this.finishMsg = '当前没有网络，请关闭飞行模式并连接与 PC 相同的 Wi-Fi / 热点后重试。';
        return;
      }
      this.finishBusy = true;
      this.finishMsg = '';
      this.uploadOk = false;
      try {
        const { blob, filename, photoCount } = await this.buildZipBlob();
        this.lastZipBlob = blob;
        this.lastZipName = filename;
        const origin = ((this.taskMeta && this.taskMeta.source_origin) || window.location.origin).replace(/\/$/, '');
        const fd = new FormData();
        fd.append('file', blob, filename);
        let resp;
        try {
          resp = await fetch(origin + '/api/mobile/sync_upload', { method: 'POST', body: fd, headers: M.authHeaders(null, origin) });
        } catch (e) {
          throw new Error('无法连接 PC，请确认手机与 PC 在同一网络且 PC 服务正在运行', { cause: e });
        }
        let data = null;
        try { data = await resp.json(); } catch (e) { data = null; }
        if (!resp.ok) throw new Error((data && data.detail) || ('回传失败（HTTP ' + resp.status + '）'));
        // 回传成功后采用服务端返回的权威签字人记录与基线：否则第二次补签/重签/清除会被
        // 误判为“基于旧基线的陈旧修改”而静默忽略。
        const savedMeta = data && data.record && data.record.meta;
        if (savedMeta && this.record && this.record.meta) {
          this.record.meta.signers = M.clone(savedMeta.signers || {});
          this.record.meta.signature_manifest = M.clone(savedMeta.signature_manifest || {});
          this.record.meta.signature_baseline = M.clone(savedMeta.signature_baseline || {});
          if (savedMeta.updated_at) this.record.meta.updated_at = savedMeta.updated_at;
          if (savedMeta.revision !== undefined) this.record.meta.revision = savedMeta.revision;
          M.syncLegacySignatures(this.record.meta);
          M.clearRemovedPhotoIds(this.record.meta);
        }
        this.lastZipBlob = null;
        this.lastZipName = '';
        const now = new Date().toISOString();
        await this.persistNow({ dirty: false, synced_at: now, source_origin: origin });
        this.uploadOk = true;
        this.finishMsg = `已成功回传 PC：${data.record_id}（${data.action === 'updated' ? '更新已有记录' : '新建记录'}，${photoCount} 张照片）。现在可以在 PC 端导出 Word / PDF。`;
        this.toast('数据已成功回传到 PC。', 'success', 3600);
        await this.refreshTaskList();
      } catch (e) {
        this.uploadOk = false;
        this.finishMsg = '回传失败：' + (e.message || '未知错误') + '。可改用通道 B 导出 ZIP 后通过微信或数据线传回 PC。';
        this.toast('回传失败，请查看提示或改用离线导出。', 'error');
      } finally {
        this.finishBusy = false;
      }
    },

    async shareZip() {
      if (this.finishBusy) return;
      this.finishBusy = true;
      try {
        // 每次分享都重新打包，避免复用旧 Blob 把补签/新增照片/改分前的旧数据发出去。
        const built = await this.buildZipBlob();
        const blob = built.blob;
        const filename = built.filename;
        this.lastZipBlob = blob;
        this.lastZipName = filename;
        const file = new File([blob], filename, { type: 'application/zip' });
        if (navigator.canShare && navigator.canShare({ files: [file] })) {
          await navigator.share({ files: [file], title: filename, text: 'SiteAudit 离线检查数据包' });
        } else {
          M.triggerDownload(blob, filename);
          this.toast('当前浏览器不支持文件分享，已改为下载 ZIP。', 'info');
        }
      } catch (e) {
        if (e && e.name !== 'AbortError') this.toast('分享失败：' + (e.message || '未知错误'), 'error');
      } finally {
        this.finishBusy = false;
      }
    },
  });
})();
