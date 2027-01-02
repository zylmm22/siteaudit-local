/* 记录编辑器 · 本地 AI 识图混入（单张识别 / 批量识别 / 结果合并 / 有效期转 NC）
 * 由 record-editor.js 保持组件主体精简；本文件只向 RecordEditor.methods 追加方法，不改变组件状态定义。
 */
(function () {
  const SA = window.SiteAudit;
  Object.assign(SA.components.RecordEditor.methods, {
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
        // 后端 analyze 已把 AI 结果落盘并递增 revision。若本端没有未保存的人工修改，
        // 直接采用服务端返回的权威记录（含最新 revision 及并发写入），否则后续保存会带旧版本号必然 409。
        // 若识别期间用户又编辑了本页（dirty=true），仍只合并 AI 字段并保留旧 revision，让冲突保护生效。
        const server = res.record;
        if (!this.dirty) {
          this.record = server;
          this.lastSavedAt = new Date().toISOString();
          return;
        }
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
  });
})();
