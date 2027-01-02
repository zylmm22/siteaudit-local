/* SiteAudit Local 前端 API 客户端（全部请求同源本地 FastAPI） */
(function () {
  const SA = (window.SiteAudit = window.SiteAudit || {});

  async function parseError(res) {
    let message = `请求失败（HTTP ${res.status}）`;
    try {
      const data = await res.json();
      if (data && data.detail) {
        message = typeof data.detail === 'string' ? data.detail : JSON.stringify(data.detail);
      }
    } catch (e) { /* 非 JSON 错误 */ }
    const err = new Error(message);
    err.status = res.status;
    return err;
  }

  function storedToken() {
    try {
      const qs = new URLSearchParams(window.location.search);
      const fromUrl = (qs.get('token') || '').trim();
      if (fromUrl) {
        sessionStorage.setItem('siteaudit_pc_token', fromUrl);
        return fromUrl;
      }
      return sessionStorage.getItem('siteaudit_pc_token') || '';
    } catch (e) { return ''; }
  }

  function withToken(headers) {
    const out = Object.assign({}, headers || {});
    const t = storedToken();
    if (t) out['X-SiteAudit-Token'] = t;
    return out;
  }

  async function requestJSON(url, options) {
    const opts = Object.assign({}, options || {});
    opts.headers = withToken(Object.assign({ Accept: 'application/json' }, opts.headers || {}));
    if (opts.body && !(opts.body instanceof FormData) && typeof opts.body !== 'string') {
      opts.headers['Content-Type'] = 'application/json';
      opts.body = JSON.stringify(opts.body);
    }
    let res;
    try {
      res = await fetch(url, opts);
    } catch (e) {
      throw new Error('无法连接本机服务，请确认 start.bat 窗口仍在运行。', { cause: e });
    }
    if (!res.ok) throw await parseError(res);
    if (res.status === 204) return null;
    return res.json();
  }

  const API = {
    // ---------------- 系统
    getSystemInfo() { return requestJSON('/api/system/info'); },

    // ---------------- 检查表模板
    getTemplates() { return requestJSON('/api/templates'); },
    parseTemplate(file) {
      const fd = new FormData();
      fd.append('file', file, file.name);
      return requestJSON('/api/templates/parse', { method: 'POST', body: fd });
    },
    saveTemplate(payload, templateId) {
      if (templateId) {
        return requestJSON(`/api/templates/${encodeURIComponent(templateId)}`, { method: 'PUT', body: payload });
      }
      return requestJSON('/api/templates', { method: 'POST', body: payload });
    },
    deleteTemplate(id) { return requestJSON(`/api/templates/${encodeURIComponent(id)}`, { method: 'DELETE' }); },

    // ---------------- 检查记录
    getRecords() { return requestJSON('/api/records'); },
    getRecord(id) { return requestJSON(`/api/records/${encodeURIComponent(id)}`); },
    createRecord(payload) { return requestJSON('/api/records', { method: 'POST', body: payload }); },
    updateRecord(id, record) { return requestJSON(`/api/records/${encodeURIComponent(id)}`, { method: 'PUT', body: record }); },
    deleteRecord(id) { return requestJSON(`/api/records/${encodeURIComponent(id)}`, { method: 'DELETE' }); },
    parseArchive(file) {
      const fd = new FormData();
      fd.append('file', file, file.name);
      return requestJSON('/api/records/parse-archive', { method: 'POST', body: fd });
    },
    importRecord(file, overwrite) {
      const fd = new FormData();
      fd.append('file', file, file.name);
      fd.append('overwrite', overwrite ? 'true' : 'false');
      return requestJSON('/api/records/import', { method: 'POST', body: fd });
    },
    uploadPhoto(recordId, file, kind) {
      const fd = new FormData();
      fd.append('file', file, file.name);
      return requestJSON(`/api/records/${encodeURIComponent(recordId)}/photos?kind=${encodeURIComponent(kind || 'before')}`, {
        method: 'POST',
        body: fd,
      });
    },

    // ---------------- 第 2 阶段：手机离线 PWA 联动
    getMobileLink(recordId, params) {
      const qs = new URLSearchParams();
      if (params && typeof params === 'object') {
        Object.keys(params).forEach((k) => {
          const v = params[k];
          if (v !== undefined && v !== null && v !== '') qs.set(k, String(v));
        });
      }
      qs.set('_', String(Date.now())); // 防缓存：网络环境/IP 变化后必须拿到最新地址
      return requestJSON(`/api/mobile/link/${encodeURIComponent(recordId)}?${qs.toString()}`, { cache: 'no-store' });
    },
    uploadMobileZip(file) {
      const fd = new FormData();
      fd.append('file', file, file.name);
      return requestJSON('/api/mobile/sync_upload', { method: 'POST', body: fd });
    },
    getWifiInfo() {
      return requestJSON('/api/mobile/wifi_info', { cache: 'no-store' });
    },
    async downloadOfflineTask(recordId) {
      const url = `/api/mobile/offline_task/${encodeURIComponent(recordId)}`;
      let res;
      try {
        res = await fetch(url, { method: 'GET', headers: withToken(), cache: 'no-store' });
      } catch (e) {
        throw new Error('无法连接本机服务，请确认 start.bat 窗口仍在运行。', { cause: e });
      }
      if (!res.ok) throw await parseError(res);
      const blob = await res.blob();
      const fallback = `${recordId}_离线检查任务.html`;
      const filename = SA.guessFilename(res.headers.get('Content-Disposition'), fallback);
      return { blob, filename };
    },

    // ---------------- 第 3 阶段：本地离线 AI（RapidOCR + 本机 Ollama）
    getAiStatus() { return requestJSON('/api/ai/status'); },
    getAiSettings() { return requestJSON('/api/ai/settings'); },
    saveAiSettings(payload) { return requestJSON('/api/ai/settings', { method: 'PUT', body: payload }); },
    analyzePhoto(payload) { return requestJSON('/api/ai/analyze', { method: 'POST', body: payload }); },

    // ---------------- 第 4 阶段：整改闭环（免安装整改 HTML / 多回执导入）
    async downloadRectifyHtml(recordId) {
      const url = `/api/export/rectify_html/${encodeURIComponent(recordId)}`;
      let res;
      try {
        res = await fetch(url, { method: 'POST', headers: withToken() });
      } catch (e) {
        throw new Error('无法连接本机服务，请确认 start.bat 窗口仍在运行。', { cause: e });
      }
      if (!res.ok) throw await parseError(res);
      const blob = await res.blob();
      const fallback = `整改任务_${recordId}.html`;
      const filename = SA.guessFilename(res.headers.get('Content-Disposition'), fallback);
      return { blob, filename };
    },
    uploadRectifyReceipts(recordId, files) {
      const fd = new FormData();
      Array.from(files || []).forEach((f) => fd.append('files', f, f.name));
      return requestJSON(`/api/records/${encodeURIComponent(recordId)}/rectify_receipts`, { method: 'POST', body: fd });
    },

    // ---------------- 导出下载
    async downloadExport(recordId, format) {
      const url = `/api/records/${encodeURIComponent(recordId)}/export/${encodeURIComponent(format)}`;
      let res;
      try {
        res = await fetch(url, { headers: withToken() });
      } catch (e) {
        throw new Error('无法连接本机服务，请确认 start.bat 窗口仍在运行。', { cause: e });
      }
      if (!res.ok) throw await parseError(res);
      const blob = await res.blob();
      const fallback = `${recordId}.${format}`;
      const filename = SA.guessFilename(res.headers.get('Content-Disposition'), fallback);
      return { blob, filename, engine: res.headers.get('X-PDF-Engine') || '' };
    },
  };

  SA.API = API;
})();
