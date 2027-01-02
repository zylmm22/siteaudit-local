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
  const CORE = window.SiteAuditCore;
  if (!CORE) throw new Error('SiteAuditCore 未加载：请确认 audit-core.js 在 mobile-utils.js 之前引入。');
  M.isDataImage = CORE.isSafeImage;
  M.newSignerId = CORE.newSignerId;
  M.signatureNames = CORE.signatureNames;
  M.signatureImageList = CORE.signatureImageList;
  M.signersFromLegacy = CORE.signersFromLegacy;
  M.ensureSigners = CORE.ensureSigners;
  M.syncLegacySignatures = CORE.syncLegacySignatures;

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
    const base = CORE.nextSignature((record && record.meta) || {}, role.key, role.label);
    return Object.assign({}, base, { index: M.signatureEntries(record, role).length });
  };
  M.applySignerImage = function (record, roleKey, signerId, dataUrl) {
    return CORE.applySignerImage((record && record.meta) || {}, roleKey, signerId, dataUrl);
  };
  M.clearSignerImage = function (record, roleKey, signerId) {
    return CORE.clearSignerImage((record && record.meta) || {}, roleKey, signerId);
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
  const TOKEN_MAP_KEY = 'siteaudit_mobile_tokens_v1';
  function normalizeOrigin(origin) {
    try { return new URL(String(origin || window.location.origin)).origin; } catch (e) { return ''; }
  }
  function readTokenMap() {
    try {
      const raw = JSON.parse(localStorage.getItem(TOKEN_MAP_KEY) || '{}');
      return raw && typeof raw === 'object' && !Array.isArray(raw) ? raw : {};
    } catch (e) { return {}; }
  }
  // 令牌按来源隔离：只发送给当前页面同源或曾明确为该来源保存过令牌的 PC，绝不把 A 来源的令牌带给任意新来源。
  M.getAuthToken = function (origin) {
    const target = normalizeOrigin(origin || window.location.origin);
    if (!target) return '';
    const map = readTokenMap();
    if (typeof map[target] === 'string' && map[target]) return map[target];
    if (target === window.location.origin) {
      try { return sessionStorage.getItem(TOKEN_KEY) || localStorage.getItem(TOKEN_KEY) || ''; } catch (e) { return ''; }
    }
    return '';
  };
  M.setAuthToken = function (token, origin) {
    const t = String(token || '').trim();
    const target = normalizeOrigin(origin || window.location.origin);
    if (!t || !target) return;
    const map = readTokenMap();
    map[target] = t;
    try { localStorage.setItem(TOKEN_MAP_KEY, JSON.stringify(map)); } catch (e) { /* 隐私模式忽略 */ }
    if (target === window.location.origin) {
      try { sessionStorage.setItem(TOKEN_KEY, t); localStorage.setItem(TOKEN_KEY, t); } catch (e) { /* 隐私模式忽略 */ }
    }
  };
  M.authHeaders = function (extra, origin) {
    const headers = Object.assign({}, extra || {});
    const token = M.getAuthToken(origin || window.location.origin);
    if (token) headers['X-SiteAudit-Token'] = token;
    return headers;
  };

  // 显式删除的照片 id 随回传带给 PC；PC 只移除这些 id，不再用“手机列表里没有”推断删除（避免误删 PC 后补照片）。
  M.markPhotoRemoved = function (meta, photoId) {
    if (!meta || typeof meta !== 'object' || !photoId) return;
    const list = Array.isArray(meta.removed_photo_ids) ? meta.removed_photo_ids.slice() : [];
    if (list.indexOf(photoId) < 0) list.push(photoId);
    meta.removed_photo_ids = list;
  };
  M.clearRemovedPhotoIds = function (meta) {
    if (meta && typeof meta === 'object') delete meta.removed_photo_ids;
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

  M.ncPrefix = CORE.ncPrefix;
  M.nextNcId = CORE.nextNcId;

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
      throw new Error('无法读取该图片，请使用 JPG / PNG 等常见格式', { cause: e });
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
    try { src = await decodeImage(file); } catch (e) { throw new Error('无法读取二维码图片', { cause: e }); }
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
