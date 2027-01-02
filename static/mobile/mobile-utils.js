/* SiteAudit Local · 手机端公共工具与离线图片压缩（无构建依赖） */
(function () {
  const DATA_IMG = 'data:' + 'image/';
  const M = (window.SiteAuditMobile = window.SiteAuditMobile || {});

  M.ROLES = [
    { key: 'leader', label: '检查组组长' },
    { key: 'deputy', label: '检查组副组长' },
    { key: 'members', label: '检查组成员' },
    { key: 'auditee', label: '被检查人' },
  ];
  M.DATA_IMG = DATA_IMG;

  M.isDataImage = function (value) {
    return typeof value === 'string' && value.indexOf(DATA_IMG) === 0;
  };

  M.newSignerId = function () {
    const rand = Math.random().toString(36).slice(2, 10);
    return 'sg-' + Date.now().toString(36) + rand;
  };
  M.signatureNames = function (value) {
    const text = typeof value === 'string' && !M.isDataImage(value) ? value.trim() : '';
    return text ? text.split(/[、,，;；\n]+/).map((name) => name.trim()).filter(Boolean) : [];
  };
  M.signatureImageList = function (value) {
    const values = Array.isArray(value) ? value : (typeof value === 'string' ? [value] : []);
    return values.map((image) => (M.isDataImage(image) ? image : ''));
  };
  // 旧缓存/旧任务没有 meta.signers：按旧姓名文本与图片下标迁移成带 id 的签字人记录。
  M.signersFromLegacy = function (meta) {
    const result = {};
    M.ROLES.forEach((role) => {
      const text = (((meta || {}).signatures || {})[role.key]);
      const legacy = M.isDataImage(text) ? [text] : [];
      const raw = (((meta || {}).signature_images || {})[role.key]);
      const stored = Array.isArray(raw) ? raw.slice() : (typeof raw === 'string' ? [raw] : []);
      const images = (stored.some(M.isDataImage) ? stored : legacy).map((img) => (M.isDataImage(img) ? img : ''));
      const names = M.signatureNames(text);
      const count = Math.max(names.length, images.length);
      const entries = [];
      for (let i = 0; i < count; i += 1) {
        const name = names[i] || '';
        const image = images[i] || '';
        if (name || image) entries.push({ id: M.newSignerId(), name, image });
      }
      if (entries.length) result[role.key] = entries;
    });
    return result;
  };
  M.ensureSigners = function (meta) {
    if (!meta || typeof meta !== 'object') return {};
    if (!meta.signers || typeof meta.signers !== 'object' || Array.isArray(meta.signers)) {
      meta.signers = M.signersFromLegacy(meta);
    }
    const seen = new Set();
    M.ROLES.forEach((role) => {
      const list = Array.isArray(meta.signers[role.key]) ? meta.signers[role.key] : [];
      const clean = [];
      list.forEach((item) => {
        if (!item || typeof item !== 'object') return;
        const name = typeof item.name === 'string' ? item.name.trim() : '';
        const image = M.isDataImage(item.image) ? item.image : '';
        if (!name && !image) return;
        let id = typeof item.id === 'string' ? item.id.trim() : '';
        if (!id || seen.has(id)) id = M.newSignerId();
        seen.add(id);
        clean.push({ id, name, image });
      });
      // 渲染期会反复调用本函数（computed/render）：内容未变时绝不回写响应式对象，否则触发无限重渲染。
      if (clean.length) {
        const same = Array.isArray(meta.signers[role.key]) && clean.length === list.length &&
          clean.every((entry, index) => entry.id === list[index].id && entry.name === list[index].name && entry.image === list[index].image);
        if (!same) meta.signers[role.key] = clean;
      } else if (Object.prototype.hasOwnProperty.call(meta.signers, role.key)) {
        delete meta.signers[role.key];
      }
    });
    return meta.signers;
  };
  // 旧字段镜像：旧缓存页面或没有签字人清单的旧任务回传时仍能识别姓名、图片与清除操作。
  M.syncLegacySignatures = function (meta) {
    if (!meta || typeof meta !== 'object') return;
    const signers = M.ensureSigners(meta);
    const signatures = {};
    const imagesMap = {};
    M.ROLES.forEach((role) => {
      const entries = signers[role.key] || [];
      signatures[role.key] = entries.filter((e) => e.name).map((e) => e.name).join('、');
      let lastSigned = -1;
      entries.forEach((entry, index) => { if (entry.image) lastSigned = index; });
      if (lastSigned >= 0) {
        const images = entries.slice(0, lastSigned + 1).map((entry) => entry.image || '');
        imagesMap[role.key] = images.length === 1 ? images[0] : images;
      }
    });
    meta.signatures = signatures;
    meta.signature_images = imagesMap;
  };
  M.signatureEntries = function (record, role) {
    const meta = (record && record.meta) || {};
    const entries = M.ensureSigners(meta)[role.key] || [];
    return entries.filter((entry) => !!entry.image).map((entry, index) => ({
      id: entry.id,
      role: role.key,
      roleLabel: role.label,
      index,
      name: entry.name || '',
      image: entry.image,
    }));
  };
  M.signatureSlots = function (record, role) {
    return M.signatureEntries(record, role);
  };
  M.nextSignature = function (record, role) {
    const meta = (record && record.meta) || {};
    const list = M.ensureSigners(meta)[role.key] || [];
    // 先补已录姓名但未手写的待签位；手机新增且未命名时再用全新 id，绝不按数组长度复用位置。
    const pending = list.find((entry) => !entry.image);
    if (pending) {
      return { id: pending.id, role: role.key, roleLabel: role.label, index: M.signatureEntries(record, role).length, name: pending.name || '', image: '', isNew: false };
    }
    return { id: M.newSignerId(), role: role.key, roleLabel: role.label, index: M.signatureEntries(record, role).length, name: '', image: '', isNew: true };
  };
  M.applySignerImage = function (record, roleKey, signerId, dataUrl) {
    const meta = (record && record.meta) || {};
    const signers = M.ensureSigners(meta);
    const list = signers[roleKey] || (signers[roleKey] = []);
    let entry = list.find((item) => item.id === signerId);
    if (!entry) {
      entry = { id: signerId || M.newSignerId(), name: '', image: '' };
      list.push(entry);
    }
    entry.image = dataUrl;
    M.syncLegacySignatures(meta);
    return entry;
  };
  M.clearSignerImage = function (record, roleKey, signerId) {
    const meta = (record && record.meta) || {};
    const signers = M.ensureSigners(meta);
    const list = signers[roleKey] || [];
    const index = list.findIndex((item) => item.id === signerId);
    if (index < 0) return;
    if (list[index].name) list[index].image = ''; // 已录姓名的保留为待签位
    else list.splice(index, 1); // 现场新增的未命名签名清除后不保留空位
    if (!list.length) delete signers[roleKey];
    M.syncLegacySignatures(meta);
  };
  M.signatureGroups = function (record) {
    return M.ROLES.map((role) => ({
      role: role.key,
      roleLabel: role.label,
      entries: M.signatureEntries(record, role),
      next: M.nextSignature(record, role),
    }));
  };
  M.allSignatureSlots = function (record) {
    return M.ROLES.flatMap((role) => M.signatureEntries(record, role));
  };

  const TOKEN_KEY = 'siteaudit_mobile_token';
  M.getAuthToken = function () {
    try { return sessionStorage.getItem(TOKEN_KEY) || localStorage.getItem(TOKEN_KEY) || ''; } catch (e) { return ''; }
  };
  M.setAuthToken = function (token) {
    const t = String(token || '').trim();
    if (!t) return;
    try { sessionStorage.setItem(TOKEN_KEY, t); localStorage.setItem(TOKEN_KEY, t); } catch (e) { /* 隐私模式忽略 */ }
  };
  M.authHeaders = function (extra) {
    const headers = Object.assign({}, extra || {});
    const token = M.getAuthToken();
    if (token) headers['X-SiteAudit-Token'] = token;
    return headers;
  };

  M.pad = function (n) {
    return String(n).padStart(2, '0');
  };

  M.uid = function (prefix) {
    return (prefix || 'id_') + Date.now().toString(36) + Math.random().toString(36).slice(2, 8);
  };

  M.clone = function (obj) {
    return JSON.parse(JSON.stringify(obj));
  };

  M.uniq = function (arr) {
    return Array.from(new Set((arr || []).filter((v) => v !== undefined && v !== null && String(v).trim() !== '')));
  };

  M.todayISO = function (offsetDays) {
    const d = new Date();
    d.setDate(d.getDate() + Number(offsetDays || 0));
    const local = new Date(d.getTime() - d.getTimezoneOffset() * 60000);
    return local.toISOString().slice(0, 10);
  };

  M.formatTime = function (iso) {
    if (!iso) return '—';
    const d = new Date(iso);
    if (isNaN(d.getTime())) return String(iso);
    const p = M.pad;
    return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`;
  };

  M.buildTitle = function (prefix, templateName, titleTemplate) {
    const p = String(prefix || '').trim();
    const tname = String(templateName || '').trim();
    const ttpl = String(titleTemplate || '').trim();
    const processKeywords = ['过程监督检查记录', '监督检查记录', '过程监督检查', '监督检查', '过程监督', '考核办法', '工序/部门'];
    if (ttpl) {
      let rendered = ttpl
        .replace(/\{name\}/g, p).replace(/\{title_prefix\}/g, p)
        .replace(/\{template\}/g, tname).replace(/\{template_name\}/g, tname).replace(/\{模板名称\}/g, tname);
      rendered = rendered.replace(/[ \t]+/g, ' ').trim().replace(/^[\s\-–—_/|:：]+/, '').replace(/[\s\-–—_/|:：]+$/, '');
      if (rendered) return rendered;
      return tname || p || '工序/部门过程监督检查记录';
    }
    const isProcess = !tname || processKeywords.some((k) => tname.indexOf(k) >= 0);
    if (!isProcess) return p ? `${p} - ${tname}` : tname;
    if (!p) return '工序/部门过程监督检查记录';
    const suffixes = ['工序', '部门', '部', '车间', '科室', '班组', '中心', '分厂', '产线', '公司'];
    const contains = ['工序', '部门', '生产线', '产线', '车间', '科室', '班组'];
    if (suffixes.some((s) => p.endsWith(s)) || contains.some((s) => p.indexOf(s) >= 0)) return `${p}过程监督检查记录`;
    return `${p}工序/部门过程监督检查记录`;
  };
  /** 统一读取记录最终标题：优先 meta.document_title，旧缓存回退规则生成 */
  M.documentTitle = function (meta) {
    if (!meta) return '工序/部门过程监督检查记录';
    const explicit = String(meta.document_title || '').trim();
    if (explicit) return explicit;
    return M.buildTitle(meta.title_prefix || '', meta.template_name || '', meta.title_template || '');
  };

  M.ncPrefix = function (recordId) {
    const rid = String(recordId || '');
    if (rid.indexOf('GCJL-') === 0) return rid.slice(5);
    return rid.replace(/[^A-Za-z0-9]+/g, '-').replace(/^-+|-+$/g, '') || 'LOCAL';
  };

  M.nextNcId = function (recordId, existingIds) {
    const prefix = M.ncPrefix(recordId);
    const re = new RegExp('^NC-' + prefix.replace(/[.*+?^${}()|[\]\\]/g, '\\$&') + '-(\\d+)$');
    let max = 0;
    (existingIds || []).forEach((id) => {
      const m = re.exec(id || '');
      if (m) max = Math.max(max, Number(m[1]));
    });
    const used = new Set(existingIds || []);
    let seq = max + 1;
    let candidate = `NC-${prefix}-${String(seq).padStart(2, '0')}`;
    while (used.has(candidate)) {
      seq += 1;
      candidate = `NC-${prefix}-${String(seq).padStart(2, '0')}`;
    }
    return candidate;
  };

  /** 与 PC 端 services/domain.py::_is_untouched_nc 保持一致 */
  M.isUntouchedNc = function (nc) {
    if (!nc) return false;
    const rect = nc.rectification || {};
    const review = nc.review || {};
    return !(
      nc.description ||
      (nc.photos_before && nc.photos_before.length) ||
      nc.ai_ocr_note ||
      nc.ai_vision_note ||
      nc.resp_dept ||
      nc.resp_person ||
      nc.due_date ||
      rect.measures ||
      rect.finish_date ||
      (rect.photos_after && rect.photos_after.length) ||
      rect.resp_sign ||
      (review.decision && review.decision !== 'pending') ||
      review.comment ||
      review.close_date
    );
  };

  M.severityClass = function (sev) {
    return { '一般': 'normal', '严重': 'critical', '观察项': 'observation' }[sev] || 'normal';
  };

  M.dataUrlToBlob = function (dataUrl) {
    const text = String(dataUrl || '');
    const comma = text.indexOf(',');
    if (comma < 0) throw new Error('无效的 data URL');
    const header = text.slice(0, comma);
    const body = text.slice(comma + 1);
    const mimeMatch = /data:([^;]+)/.exec(header);
    const mime = mimeMatch ? mimeMatch[1] : 'application/octet-stream';
    if (header.indexOf(';base64') >= 0) return M.base64ToBlob(body, mime);
    return new Blob([decodeURIComponent(body)], { type: mime });
  };

  M.base64ToBlob = function (b64, mime) {
    const bin = atob(String(b64 || '').replace(/\s+/g, ''));
    const arr = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i += 1) arr[i] = bin.charCodeAt(i);
    return new Blob([arr], { type: mime || 'application/octet-stream' });
  };

  M.safeFilename = function (name, fallback) {
    let text = String(name || '').replace(/[\\/:*?"<>|\s]+/g, '_').replace(/^_+|_+$/g, '');
    if (!text) text = fallback || 'file';
    return text.slice(-120);
  };

  M.triggerDownload = function (blob, filename) {
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = filename || 'download';
    a.rel = 'noopener';
    document.body.appendChild(a);
    a.click();
    setTimeout(() => {
      document.body.removeChild(a);
      URL.revokeObjectURL(url);
    }, 2000);
  };

  async function decodeImage(file) {
    if (window.createImageBitmap) {
      try { return await createImageBitmap(file, { imageOrientation: 'from-image' }); } catch (e) { /* try next */ }
      try { return await createImageBitmap(file); } catch (e) { /* try next */ }
    }
    return await new Promise((resolve, reject) => {
      const url = URL.createObjectURL(file);
      const img = new Image();
      img.onload = () => { URL.revokeObjectURL(url); resolve(img); };
      img.onerror = () => { URL.revokeObjectURL(url); reject(new Error('无法读取图片')); };
      img.src = url;
    });
  }

  /** 前端压缩：最长边不超过 1600px，JPEG 质量 0.75，返回 Blob（用于存入 IndexedDB / ZIP） */
  M.compressImage = async function (file, maxSide, quality) {
    maxSide = maxSide || 1600;
    quality = quality || 0.75;
    if (!file || !/^image\//.test(file.type || 'image/')) throw new Error('请选择图片文件');
    let src;
    try {
      src = await decodeImage(file);
    } catch (e) {
      throw new Error('无法读取该图片，请使用 JPG / PNG 等常见格式');
    }
    const w = src.width || src.naturalWidth;
    const h = src.height || src.naturalHeight;
    if (!w || !h) throw new Error('图片尺寸无效');
    const scale = Math.min(1, maxSide / Math.max(w, h));
    const cw = Math.max(1, Math.round(w * scale));
    const ch = Math.max(1, Math.round(h * scale));
    const canvas = document.createElement('canvas');
    canvas.width = cw;
    canvas.height = ch;
    const ctx = canvas.getContext('2d');
    ctx.fillStyle = '#ffffff';
    ctx.fillRect(0, 0, cw, ch);
    ctx.drawImage(src, 0, 0, cw, ch);
    if (src.close) { try { src.close(); } catch (e) { /* ignore */ } }
    return await new Promise((resolve, reject) => {
      canvas.toBlob((blob) => (blob ? resolve(blob) : reject(new Error('图片压缩失败'))), 'image/jpeg', quality);
    });
  };

  /** 从二维码图片中识别内容（使用本地 jsQR，不调用 getUserMedia） */
  M.decodeQrImage = async function (file) {
    if (typeof window.jsQR !== 'function') throw new Error('二维码识别库未加载');
    let src;
    try { src = await decodeImage(file); } catch (e) { throw new Error('无法读取二维码图片'); }
    const w = src.width || src.naturalWidth;
    const h = src.height || src.naturalHeight;
    const scale = Math.min(1, 1200 / Math.max(w, h));
    const canvas = document.createElement('canvas');
    canvas.width = Math.max(1, Math.round(w * scale));
    canvas.height = Math.max(1, Math.round(h * scale));
    const ctx = canvas.getContext('2d', { willReadFrequently: true });
    ctx.drawImage(src, 0, 0, canvas.width, canvas.height);
    if (src.close) { try { src.close(); } catch (e) { /* ignore */ } }
    const imageData = ctx.getImageData(0, 0, canvas.width, canvas.height);
    const code = window.jsQR(imageData.data, imageData.width, imageData.height);
    if (!code || !code.data) throw new Error('未识别到二维码，请靠近拍摄并保持清晰');
    return code.data;
  };

  /* ------------------------------------------------------------------------
     可访问弹层（v-dialog 指令）：焦点陷阱 / Esc 关闭 / 背景滚动锁定 / 关闭后焦点归还
     与 PC 端 static/js/utils.js 中的实现保持同一行为（手机端不加载 PC 端脚本）。
     ------------------------------------------------------------------------ */
  const FOCUSABLE = [
    'a[href]', 'area[href]', 'button:not([disabled])', 'input:not([disabled]):not([type="hidden"])',
    'select:not([disabled])', 'textarea:not([disabled])', 'iframe', 'summary',
    '[tabindex]:not([tabindex="-1"])', '[contenteditable="true"]',
  ].join(',');
  const dialogStack = [];
  let savedOverflow = '';

  function isVisible(el) {
    if (!el || el.disabled || el.hidden || el.closest('[hidden]')) return false;
    const style = window.getComputedStyle(el);
    if (style.visibility === 'hidden' || style.display === 'none') return false;
    return !!(el.offsetWidth || el.offsetHeight || el.getClientRects().length);
  }

  function focusables(root) {
    return Array.from(root.querySelectorAll(FOCUSABLE)).filter(isVisible);
  }

  function onKeydown(e) {
    if (!dialogStack.length || e.isComposing) return;
    const top = dialogStack[dialogStack.length - 1];
    if (e.key === 'Escape') {
      e.preventDefault();
      e.stopPropagation();
      if (typeof top.onEscape === 'function') top.onEscape();
      return;
    }
    if (e.key !== 'Tab') return;
    const list = focusables(top.el);
    if (!list.length) { e.preventDefault(); top.el.focus({ preventScroll: true }); return; }
    const first = list[0];
    const last = list[list.length - 1];
    const active = document.activeElement;
    if (!top.el.contains(active)) { e.preventDefault(); (e.shiftKey ? last : first).focus(); return; }
    if (e.shiftKey && (active === first || active === top.el)) { e.preventDefault(); last.focus(); }
    else if (!e.shiftKey && active === last) { e.preventDefault(); first.focus(); }
  }

  function openDialog(el, onEscape) {
    if (dialogStack.some((entry) => entry.el === el)) return;
    const entry = { el, onEscape, opener: document.activeElement instanceof HTMLElement ? document.activeElement : null };
    dialogStack.push(entry);
    if (dialogStack.length === 1) {
      savedOverflow = document.body.style.overflow;
      document.body.style.overflow = 'hidden';
    }
    if (!el.hasAttribute('tabindex')) el.setAttribute('tabindex', '-1');
    try {
      const target = el.querySelector('[data-autofocus]') || focusables(el)[0] || el;
      target.focus({ preventScroll: true });
    } catch (err) { /* ignore */ }
  }

  function closeDialog(el) {
    const idx = dialogStack.findIndex((entry) => entry.el === el);
    if (idx < 0) return;
    const [entry] = dialogStack.splice(idx, 1);
    if (!dialogStack.length) document.body.style.overflow = savedOverflow;
    const opener = entry.opener;
    if (opener && document.contains(opener) && isVisible(opener) && typeof opener.focus === 'function') {
      try { opener.focus({ preventScroll: true }); } catch (err) { /* ignore */ }
      return;
    }
    if (dialogStack.length) {
      const top = dialogStack[dialogStack.length - 1];
      try { (focusables(top.el)[0] || top.el).focus({ preventScroll: true }); } catch (err) { /* ignore */ }
    }
  }

  document.addEventListener('keydown', onKeydown, true);
  M.dialog = { open: openDialog, close: closeDialog, stack: dialogStack };
  M.dialogDirective = {
    mounted(el, binding) {
      el.__saOnEscape = binding.value;
      openDialog(el, () => {
        if (typeof el.__saOnEscape === 'function') el.__saOnEscape();
      });
    },
    updated(el, binding) { el.__saOnEscape = binding.value; },
    unmounted(el) { closeDialog(el); delete el.__saOnEscape; },
  };
})();
