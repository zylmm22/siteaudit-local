/* SiteAudit Local 前端公共工具（无构建依赖，挂载到 window.SiteAudit） */
(function () {
  const SA = (window.SiteAudit = window.SiteAudit || {});
  SA.components = SA.components || {};

  SA.labels = {
    status: { draft: '草稿', completed: '已完成', closed: '已归档' },
    subStatus: { pending: '未检', pass: '符合', fail: '不符合', na: '不适用' },
    decision: { pending: '待评审', accepted: '接受关闭', rejected: '驳回重改' },
    severity: { '一般': 'normal', '严重': 'critical', '观察项': 'observation' },
    source: { pdf: 'PDF', word: 'Word', excel: 'Excel', manual: '手动' },
    onsite: { pending: '待复查', closed: '已整改关闭', open: '仍未关闭' },
  };

  SA.statusLabel = function (status) {
    return SA.labels.status[status] || status || '草稿';
  };

  SA.sourceLabel = function (type) {
    return SA.labels.source[type] || (type ? String(type).toUpperCase() : '模板');
  };

  SA.severityClass = function (sev) {
    return SA.labels.severity[sev] || 'normal';
  };

  SA.SIGNATURE_ROLES = ['leader', 'deputy', 'members', 'auditee'];
  SA.isSignatureImage = function (value) {
    return typeof value === 'string' && value.indexOf('data:' + 'image/') === 0;
  };
  SA.signatureNames = function (value) {
    const text = typeof value === 'string' && !SA.isSignatureImage(value) ? value.trim() : '';
    return text ? text.split(/[、,，;；\n]+/).map((name) => name.trim()).filter(Boolean) : [];
  };
  SA.newSignerId = function () {
    const rand = Math.random().toString(36).slice(2, 10);
    return 'sg-' + Date.now().toString(36) + rand;
  };
  // 旧记录/旧缓存没有 meta.signers：按旧姓名文本与图片下标迁移成带稳定 id 的签字人记录。
  SA.signersFromLegacy = function (meta) {
    const result = {};
    SA.SIGNATURE_ROLES.forEach((role) => {
      const text = (((meta || {}).signatures || {})[role]);
      const legacy = SA.isSignatureImage(text) ? [text] : [];
      const raw = (((meta || {}).signature_images || {})[role]);
      const stored = Array.isArray(raw) ? raw.slice() : (typeof raw === 'string' ? [raw] : []);
      const images = (stored.some(SA.isSignatureImage) ? stored : legacy).map((img) => (SA.isSignatureImage(img) ? img : ''));
      const names = SA.signatureNames(text);
      const count = Math.max(names.length, images.length);
      const entries = [];
      for (let i = 0; i < count; i += 1) {
        const name = names[i] || '';
        const image = images[i] || '';
        if (name || image) entries.push({ id: SA.newSignerId(), name, image });
      }
      if (entries.length) result[role] = entries;
    });
    return result;
  };
  // 取得（必要时懒迁移）规范签字人记录。所有增删改只操作 meta.signers，姓名与图片永远在同一条记录里。
  SA.ensureSigners = function (meta) {
    if (!meta || typeof meta !== 'object') return {};
    if (!meta.signers || typeof meta.signers !== 'object' || Array.isArray(meta.signers)) {
      meta.signers = SA.signersFromLegacy(meta);
    }
    const seen = new Set();
    SA.SIGNATURE_ROLES.forEach((role) => {
      const list = Array.isArray(meta.signers[role]) ? meta.signers[role] : [];
      const clean = [];
      list.forEach((item) => {
        if (!item || typeof item !== 'object') return;
        const name = typeof item.name === 'string' ? item.name.trim() : '';
        const image = SA.isSignatureImage(item.image) ? item.image : '';
        if (!name && !image) return;
        let id = typeof item.id === 'string' ? item.id.trim() : '';
        if (!id || seen.has(id)) id = SA.newSignerId();
        seen.add(id);
        clean.push({ id, name, image });
      });
      // 渲染期会反复调用本函数（computed/render）：内容未变时绝不回写响应式对象，否则触发无限重渲染。
      if (clean.length) {
        const same = Array.isArray(meta.signers[role]) && clean.length === list.length &&
          clean.every((entry, index) => entry.id === list[index].id && entry.name === list[index].name && entry.image === list[index].image);
        if (!same) meta.signers[role] = clean;
      } else if (Object.prototype.hasOwnProperty.call(meta.signers, role)) {
        delete meta.signers[role];
      }
    });
    return meta.signers;
  };
  // 同步旧字段镜像，供旧缓存页面/旧协议回传兼容；规范数据仍只认 meta.signers。
  SA.syncLegacySignatures = function (meta) {
    if (!meta || typeof meta !== 'object') return;
    const signers = SA.ensureSigners(meta);
    const signatures = {};
    const imagesMap = {};
    SA.SIGNATURE_ROLES.forEach((role) => {
      const entries = signers[role] || [];
      signatures[role] = entries.filter((e) => e.name).map((e) => e.name).join('、');
      let lastSigned = -1;
      entries.forEach((entry, index) => { if (entry.image) lastSigned = index; });
      if (lastSigned >= 0) {
        const images = entries.slice(0, lastSigned + 1).map((entry) => entry.image || '');
        imagesMap[role] = images.length === 1 ? images[0] : images;
      }
    });
    meta.signatures = signatures;
    meta.signature_images = imagesMap;
  };
  SA.signedSigners = function (meta, role) {
    const list = (SA.ensureSigners(meta)[role.key] || []).filter((entry) => !!entry.image);
    return list.map((entry) => ({ id: entry.id, role: role.key, roleLabel: role.label, name: entry.name || '', image: entry.image }));
  };
  SA.nextSignature = function (meta, role) {
    const list = SA.ensureSigners(meta)[role.key] || [];
    // 先补已录姓名但还没手写的待签位，其次才新建未命名签字位；不再用数组长度当身份。
    const pending = list.find((entry) => !entry.image);
    if (pending) return { id: pending.id, role: role.key, roleLabel: role.label, name: pending.name || '', image: '', isNew: false };
    const names = SA.signatureNames((((meta || {}).signatures || {})[role.key]));
    const used = {};
    list.forEach((entry) => { if (entry.name) used[entry.name] = (used[entry.name] || 0) + 1; });
    let name = '';
    for (let i = 0; i < names.length; i += 1) {
      const candidate = names[i];
      if (used[candidate]) { used[candidate] -= 1; continue; }
      name = candidate;
      break;
    }
    return { id: SA.newSignerId(), role: role.key, roleLabel: role.label, name, image: '', isNew: true };
  };
  SA.applySignerImage = function (meta, roleKey, signerId, dataUrl) {
    const signers = SA.ensureSigners(meta);
    const list = signers[roleKey] || (signers[roleKey] = []);
    let entry = list.find((item) => item.id === signerId);
    if (!entry) {
      entry = { id: signerId || SA.newSignerId(), name: '', image: '' };
      list.push(entry);
    }
    entry.image = dataUrl;
    SA.syncLegacySignatures(meta);
    return entry;
  };
  SA.clearSignerImage = function (meta, roleKey, signerId) {
    const signers = SA.ensureSigners(meta);
    const list = signers[roleKey] || [];
    const index = list.findIndex((item) => item.id === signerId);
    if (index < 0) return;
    if (list[index].name) list[index].image = '';
    else list.splice(index, 1); // 未命名且未签的空位没有保留价值
    if (!list.length) delete signers[roleKey];
    SA.syncLegacySignatures(meta);
  };
  SA.renameSigner = function (meta, roleKey, signerId, name) {
    const signers = SA.ensureSigners(meta);
    const list = signers[roleKey] || [];
    const entry = list.find((item) => item.id === signerId);
    if (!entry) return;
    entry.name = typeof name === 'string' ? name.trim() : '';
    SA.syncLegacySignatures(meta);
  };
  // 姓名输入框改动时：已签的人按姓名保留其记录（改名请直接改签名位上的姓名），
  // 仅重建未签的待签位；删掉一个已签姓名不会让后面的签名换人。
  SA.reconcileSignerNames = function (meta, roleKey, text) {
    const signers = SA.ensureSigners(meta);
    const existing = (signers[roleKey] || []).slice();
    const planned = SA.signatureNames(text);
    const signedByName = {};
    const pendingByName = {};
    existing.forEach((entry) => {
      if (!entry.image) return;
      const key = entry.name || '';
      (signedByName[key] = signedByName[key] || []).push(entry);
    });
    existing.forEach((entry) => {
      if (entry.image) return;
      const key = entry.name || '';
      (pendingByName[key] = pendingByName[key] || []).push(entry);
    });
    const result = [];
    const consumed = new Set();
    planned.forEach((name) => {
      if (signedByName[name] && signedByName[name].length) {
        const hit = signedByName[name].shift();
        consumed.add(hit.id);
        result.push(hit);
      } else if (pendingByName[name] && pendingByName[name].length) {
        result.push(pendingByName[name].shift());
      } else {
        result.push({ id: SA.newSignerId(), name, image: '' });
      }
    });
    existing.forEach((entry) => {
      if (!entry.image) return;
      if (!consumed.has(entry.id)) result.push(entry); // 已签但姓名被从文本里删掉：签名保留在末尾
    });
    if (result.length) signers[roleKey] = result;
    else delete signers[roleKey];
    return signers[roleKey] || [];
  };

  SA.todayISO = function () {
    const d = new Date();
    const local = new Date(d.getTime() - d.getTimezoneOffset() * 60000);
    return local.toISOString().slice(0, 10);
  };

  SA.formatDateTime = function (iso) {
    if (!iso) return '—';
    const d = new Date(iso);
    if (isNaN(d.getTime())) return String(iso);
    const pad = (n) => String(n).padStart(2, '0');
    return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
  };

  SA.formatDateCN = function (value) {
    const m = /^(\d{4})-(\d{1,2})-(\d{1,2})/.exec(String(value || ''));
    if (!m) return value || '';
    return `${Number(m[1])} 年 ${Number(m[2])} 月 ${Number(m[3])} 日`;
  };

  /** 本地照片相对路径 images/<record>/<file> -> 静态 URL /media/<record>/<file> */
  SA.photoUrl = function (photo) {
    if (!photo) return '';
    let p = typeof photo === 'string' ? photo : photo.path || '';
    if (!p) return '';
    p = String(p).replace(/\\/g, '/').replace(/^\/+/, '');
    if (p.indexOf('images/') === 0) p = p.slice(7);
    return '/media/' + p.split('/').map(encodeURIComponent).join('/');
  };

  SA.deepClone = function (obj) {
    return JSON.parse(JSON.stringify(obj));
  };

  /** 第 4 阶段修复 5：模板名称 / 标题格式 / 最终标题规则（与 services/title_rules.py 保持一致） */
  SA.PROCESS_TEMPLATE_NAME = '过程监督检查记录';
  SA.PROCESS_TITLE_KEYWORDS = ['过程监督检查记录', '监督检查记录', '过程监督检查', '监督检查', '过程监督', '考核办法', '工序/部门'];
  SA.cleanTitleText = function (value) {
    let text = String(value == null ? '' : value).replace(/　/g, ' ').replace(/[\r\n\t]+/g, ' ').trim();
    if (!text) return '';
    text = text.replace(/[《》〈〉]/g, '');
    text = text.replace(/^(?:\d{1,3}\s*[\.、．)）]\s*)+/, '');
    text = text.replace(/\s+/g, ' ').trim();
    text = text.replace(/\s*[\(（]\s*\d+\s*[\)）]\s*$/, '');
    text = text.replace(/\s*[-_－—]\s*(?:副本|copy|final|终稿|终版)\s*$/i, '');
    text = text.replace(/\s*[\(（][^()（）]{1,16}[\)）]\s*$/, '');
    return text.replace(/^[\s\-_—－·:：|/\\]+|[\s\-_—－·:：|/\\]+$/g, '');
  };
  SA.isProcessTemplateName = function (name) {
    const text = String(name || '');
    return SA.PROCESS_TITLE_KEYWORDS.some((k) => text.indexOf(k) >= 0);
  };
  SA.normalizeTemplateName = function (name, fallback) {
    const raw = SA.cleanTitleText(name) || SA.cleanTitleText(fallback);
    if (!raw) return '检查表';
    if (SA.isProcessTemplateName(raw)) return SA.PROCESS_TEMPLATE_NAME;
    return raw.slice(0, 40);
  };
  SA.defaultTitleTemplate = function (templateName) {
    const t = String(templateName || '').trim();
    if (!t || SA.isProcessTemplateName(t)) return '';
    return '{name} - ' + t;
  };
  SA.composeTitle = function (prefix, templateName, titleTemplate) {
    const p = String(prefix || '').trim();
    const tname = String(templateName || '').trim();
    const ttpl = String(titleTemplate || '').trim();
    if (ttpl) {
      let rendered = ttpl
        .replace(/\{name\}/g, p)
        .replace(/\{title_prefix\}/g, p)
        .replace(/\{template\}/g, tname)
        .replace(/\{template_name\}/g, tname)
        .replace(/\{模板名称\}/g, tname);
      rendered = rendered.replace(/[ \t]+/g, ' ').trim()
        .replace(/^[\s\-–—_/|:：]+/, '')
        .replace(/[\s\-–—_/|:：]+$/, '');
      if (rendered) return rendered;
      return tname || p || '工序/部门过程监督检查记录';
    }
    if (tname && !SA.isProcessTemplateName(tname)) {
      return p ? `${p} - ${tname}` : tname;
    }
    if (!p) return '工序/部门过程监督检查记录';
    const suffixes = ['工序', '部门', '部', '车间', '科室', '班组', '中心', '分厂', '产线', '公司'];
    const contains = ['工序', '部门', '生产线', '产线', '车间', '科室', '班组'];
    if (suffixes.some((s) => p.endsWith(s)) || contains.some((s) => p.indexOf(s) >= 0)) return `${p}过程监督检查记录`;
    return `${p}工序/部门过程监督检查记录`;
  };
  SA.buildTitle = function (prefix, templateName, titleTemplate) {
    return SA.composeTitle(prefix, templateName || '', titleTemplate || '');
  };
  /** 记录最终标题：优先 meta.document_title，旧记录回退到规则生成的原标题 */
  SA.documentTitle = function (meta) {
    if (!meta) return '工序/部门过程监督检查记录';
    const explicit = String(meta.document_title || '').trim();
    if (explicit) return explicit;
    return SA.composeTitle(meta.title_prefix || '', meta.template_name || '', meta.title_template || '');
  };

  SA.ncPrefix = function (recordId) {
    const rid = String(recordId || '');
    if (rid.indexOf('GCJL-') === 0) return rid.slice(5);
    return rid.replace(/[^A-Za-z0-9]+/g, '-').replace(/^-+|-+$/g, '') || 'LOCAL';
  };

  SA.nextNcId = function (recordId, existingIds) {
    const prefix = SA.ncPrefix(recordId);
    const re = new RegExp('^NC-' + prefix.replace(/[.*+?^${}()|[\]\\]/g, '\\$&') + '-(\\d+)$');
    let max = 0;
    (existingIds || []).forEach((id) => {
      const m = re.exec(id || '');
      if (m) max = Math.max(max, Number(m[1]));
    });
    let seq = max + 1;
    let candidate = `NC-${prefix}-${String(seq).padStart(2, '0')}`;
    const used = new Set(existingIds || []);
    while (used.has(candidate)) {
      seq += 1;
      candidate = `NC-${prefix}-${String(seq).padStart(2, '0')}`;
    }
    return candidate;
  };

  /** 与后端 services/domain.py::_is_untouched_nc 保持一致 */
  SA.isUntouchedNc = function (nc) {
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

  SA.guessFilename = function (disposition, fallback) {
    if (!disposition) return fallback;
    const star = /filename\*\s*=\s*UTF-8''([^;]+)/i.exec(disposition);
    if (star) {
      try { return decodeURIComponent(star[1].trim().replace(/^"|"$/g, '')); } catch (e) { /* ignore */ }
    }
    const plain = /filename\s*=\s*"([^"]+)"|filename\s*=\s*([^;]+)/i.exec(disposition);
    if (plain) return (plain[1] || plain[2] || fallback).trim();
    return fallback;
  };

  SA.triggerDownload = function (blob, filename) {
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = filename || 'download';
    document.body.appendChild(a);
    a.click();
    setTimeout(() => {
      document.body.removeChild(a);
      URL.revokeObjectURL(url);
    }, 1200);
  };

  /* ------------------------------------------------------------------------
     可访问弹窗层（v-dialog 指令）
     - 打开时记录触发元素，把焦点移入弹窗并在弹窗内循环（Tab / Shift+Tab）
     - Esc 调用绑定值传入的关闭方法；关闭后把焦点还给触发元素
     - 锁定背景滚动并补偿滚动条宽度，避免页面横向跳动；支持多层弹窗叠加
     ------------------------------------------------------------------------ */
  const FOCUSABLE = [
    'a[href]', 'area[href]', 'button:not([disabled])', 'input:not([disabled]):not([type="hidden"])',
    'select:not([disabled])', 'textarea:not([disabled])', 'iframe', 'summary',
    '[tabindex]:not([tabindex="-1"])', '[contenteditable="true"]',
  ].join(',');
  const dialogStack = [];
  let savedOverflow = '';
  let savedPaddingRight = '';

  function isVisible(el) {
    if (!el || el.disabled || el.hidden) return false;
    if (el.closest('[hidden]')) return false;
    const style = window.getComputedStyle(el);
    if (style.visibility === 'hidden' || style.display === 'none') return false;
    return !!(el.offsetWidth || el.offsetHeight || el.getClientRects().length);
  }

  function dialogFocusables(root) {
    return Array.from(root.querySelectorAll(FOCUSABLE)).filter(isVisible);
  }

  function lockScroll() {
    if (dialogStack.length !== 1) return;
    savedOverflow = document.body.style.overflow;
    savedPaddingRight = document.body.style.paddingRight;
    const gap = window.innerWidth - document.documentElement.clientWidth;
    document.body.style.overflow = 'hidden';
    if (gap > 0) document.body.style.paddingRight = gap + 'px';
  }

  function unlockScroll() {
    if (dialogStack.length) return;
    document.body.style.overflow = savedOverflow;
    document.body.style.paddingRight = savedPaddingRight;
  }

  function onDialogKeydown(e) {
    if (!dialogStack.length || e.isComposing) return;
    const top = dialogStack[dialogStack.length - 1];
    if (e.key === 'Escape') {
      e.preventDefault();
      e.stopPropagation();
      if (typeof top.onEscape === 'function') top.onEscape();
      return;
    }
    if (e.key !== 'Tab') return;
    const list = dialogFocusables(top.el);
    if (!list.length) {
      e.preventDefault();
      top.el.focus({ preventScroll: true });
      return;
    }
    const first = list[0];
    const last = list[list.length - 1];
    const active = document.activeElement;
    if (!top.el.contains(active)) {
      e.preventDefault();
      (e.shiftKey ? last : first).focus();
      return;
    }
    if (e.shiftKey && (active === first || active === top.el)) {
      e.preventDefault();
      last.focus();
    } else if (!e.shiftKey && active === last) {
      e.preventDefault();
      first.focus();
    }
  }

  function openDialog(el, onEscape) {
    if (dialogStack.some((entry) => entry.el === el)) return;
    const entry = {
      el,
      onEscape,
      opener: document.activeElement instanceof HTMLElement ? document.activeElement : null,
    };
    dialogStack.push(entry);
    lockScroll();
    if (!el.hasAttribute('tabindex')) el.setAttribute('tabindex', '-1');
    try {
      const target = el.querySelector('[data-autofocus]') || dialogFocusables(el)[0] || el;
      target.focus({ preventScroll: true });
    } catch (err) { /* 旧浏览器不支持 focus options 时忽略 */ }
  }

  function closeDialog(el) {
    const idx = dialogStack.findIndex((entry) => entry.el === el);
    if (idx < 0) return;
    const [entry] = dialogStack.splice(idx, 1);
    unlockScroll();
    const opener = entry.opener;
    if (opener && document.contains(opener) && isVisible(opener) && typeof opener.focus === 'function') {
      try { opener.focus({ preventScroll: true }); } catch (err) { /* ignore */ }
      return;
    }
    if (dialogStack.length) {
      const top = dialogStack[dialogStack.length - 1];
      try { (dialogFocusables(top.el)[0] || top.el).focus({ preventScroll: true }); } catch (err) { /* ignore */ }
    }
  }

  document.addEventListener('keydown', onDialogKeydown, true);

  SA.dialog = { open: openDialog, close: closeDialog, stack: dialogStack };
  SA.dialogDirective = {
    mounted(el, binding) {
      el.__saOnEscape = binding.value;
      openDialog(el, () => {
        if (typeof el.__saOnEscape === 'function') el.__saOnEscape();
      });
    },
    updated(el, binding) {
      el.__saOnEscape = binding.value;
    },
    unmounted(el) {
      closeDialog(el);
      delete el.__saOnEscape;
    },
  };
})();
