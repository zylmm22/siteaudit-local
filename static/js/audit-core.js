/* SiteAudit 共享核心规则（PC / 手机 PWA / 离线单文件共用）
 * 单一事实来源：签字人规范化与增删改、旧字段迁移/镜像、NC 编号生成。
 * 后端权威实现位于 services/domain.py；本文件只服务浏览器端，不依赖 DOM 或 Vue。
 */
(function (root) {
  const CORE = (root.SiteAuditCore = root.SiteAuditCore || {});
  const ROLES = ['leader', 'deputy', 'members', 'auditee'];
  const SAFE_IMAGE_DATA_URL = /^data:image\/(?:png|jpe?g|webp);base64,[A-Za-z0-9+/]+={0,2}$/;

  CORE.ROLES = ROLES;
  CORE.SAFE_IMAGE_DATA_URL = SAFE_IMAGE_DATA_URL;

  CORE.isSafeImage = function (value) {
    return typeof value === 'string' && SAFE_IMAGE_DATA_URL.test(value);
  };

  CORE.signatureNames = function (value) {
    const text = typeof value === 'string' && !CORE.isSafeImage(value) ? value.trim() : '';
    return text ? text.split(/[、,，;；\n]+/).map((name) => name.trim()).filter(Boolean) : [];
  };

  CORE.newSignerId = function () {
    const rand = Math.random().toString(36).slice(2, 10);
    return 'sg-' + Date.now().toString(36) + rand;
  };

  CORE.signatureImageList = function (value) {
    const values = Array.isArray(value) ? value : (typeof value === 'string' ? [value] : []);
    return values.map((image) => (CORE.isSafeImage(image) ? image : ''));
  };

  // 旧记录/旧缓存没有 meta.signers：按旧姓名文本与图片下标迁移成带 id 的签字人记录。
  CORE.signersFromLegacy = function (meta) {
    const result = {};
    ROLES.forEach((role) => {
      const text = (((meta || {}).signatures || {})[role]);
      const legacy = CORE.isSafeImage(text) ? [text] : [];
      const raw = (((meta || {}).signature_images || {})[role]);
      const stored = Array.isArray(raw) ? raw.slice() : (typeof raw === 'string' ? [raw] : []);
      const images = (stored.some(CORE.isSafeImage) ? stored : legacy).map((img) => (CORE.isSafeImage(img) ? img : ''));
      const names = CORE.signatureNames(text);
      const count = Math.max(names.length, images.length);
      const entries = [];
      for (let i = 0; i < count; i += 1) {
        const name = names[i] || '';
        const image = images[i] || '';
        if (name || image) entries.push({ id: CORE.newSignerId(), name, image });
      }
      if (entries.length) result[role] = entries;
    });
    return result;
  };

  // 取得（必要时懒迁移）规范签字人记录。所有增删改只操作 meta.signers，姓名与图片永远在同一条记录里。
  CORE.ensureSigners = function (meta) {
    if (!meta || typeof meta !== 'object') return {};
    if (!meta.signers || typeof meta.signers !== 'object' || Array.isArray(meta.signers)) {
      meta.signers = CORE.signersFromLegacy(meta);
    }
    const seen = new Set();
    ROLES.forEach((role) => {
      const list = Array.isArray(meta.signers[role]) ? meta.signers[role] : [];
      const clean = [];
      list.forEach((item) => {
        if (!item || typeof item !== 'object') return;
        const name = typeof item.name === 'string' ? item.name.trim() : '';
        const image = CORE.isSafeImage(item.image) ? item.image : '';
        if (!name && !image) return;
        let id = typeof item.id === 'string' ? item.id.trim() : '';
        if (!id || seen.has(id)) id = CORE.newSignerId();
        seen.add(id);
        clean.push({ id, name, image });
      });
      // 渲染期会反复调用本函数：内容未变时绝不回写响应式对象，否则触发无限重渲染。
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
  CORE.syncLegacySignatures = function (meta) {
    if (!meta || typeof meta !== 'object') return;
    const signers = CORE.ensureSigners(meta);
    const signatures = {};
    const imagesMap = {};
    ROLES.forEach((role) => {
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

  CORE.nextSignature = function (meta, roleKey, roleLabel) {
    const list = CORE.ensureSigners(meta)[roleKey] || [];
    // 先补已录姓名但还没手写的待签位，其次才新建未命名签字位；不再用数组长度当身份。
    const pending = list.find((entry) => !entry.image);
    if (pending) {
      return { id: pending.id, role: roleKey, roleLabel, name: pending.name || '', image: '', isNew: false };
    }
    const names = CORE.signatureNames((((meta || {}).signatures || {})[roleKey]));
    const used = {};
    list.forEach((entry) => { if (entry.name) used[entry.name] = (used[entry.name] || 0) + 1; });
    let name = '';
    for (let i = 0; i < names.length; i += 1) {
      const candidate = names[i];
      if (used[candidate]) { used[candidate] -= 1; continue; }
      name = candidate;
      break;
    }
    return { id: CORE.newSignerId(), role: roleKey, roleLabel, name, image: '', isNew: true };
  };

  CORE.applySignerImage = function (meta, roleKey, signerId, dataUrl) {
    const signers = CORE.ensureSigners(meta);
    const list = signers[roleKey] || (signers[roleKey] = []);
    let entry = list.find((item) => item.id === signerId);
    if (!entry) {
      entry = { id: signerId || CORE.newSignerId(), name: '', image: '' };
      list.push(entry);
    }
    entry.image = dataUrl;
    CORE.syncLegacySignatures(meta);
    return entry;
  };

  CORE.clearSignerImage = function (meta, roleKey, signerId) {
    const signers = CORE.ensureSigners(meta);
    const list = signers[roleKey] || [];
    const index = list.findIndex((item) => item.id === signerId);
    if (index < 0) return;
    if (list[index].name) list[index].image = '';
    else list.splice(index, 1); // 未命名且未签的空位没有保留价值
    if (!list.length) delete signers[roleKey];
    CORE.syncLegacySignatures(meta);
  };

  CORE.renameSigner = function (meta, roleKey, signerId, name) {
    const signers = CORE.ensureSigners(meta);
    const list = signers[roleKey] || [];
    const entry = list.find((item) => item.id === signerId);
    if (!entry) return;
    entry.name = typeof name === 'string' ? name.trim() : '';
    CORE.syncLegacySignatures(meta);
  };

  // 姓名输入框改动：已签的人按姓名保留记录，仅重建未签待签位；删除已签姓名不会让后面的签名换人。
  CORE.reconcileSignerNames = function (meta, roleKey, text) {
    const signers = CORE.ensureSigners(meta);
    const existing = (signers[roleKey] || []).slice();
    const planned = CORE.signatureNames(text);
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
        result.push({ id: CORE.newSignerId(), name, image: '' });
      }
    });
    existing.forEach((entry) => {
      if (!entry.image) return;
      if (!consumed.has(entry.id)) result.push(entry);
    });
    if (result.length) signers[roleKey] = result;
    else delete signers[roleKey];
    return signers[roleKey] || [];
  };

  // 报告标题生成规则：与 services/title_rules.py 的 compose_document_title 保持一致（PC / 手机 / 离线单文件共用这一份 JS）
  CORE.PROCESS_KEYWORDS = ['过程监督检查记录', '监督检查记录', '过程监督检查', '监督检查', '过程监督', '考核办法', '工序/部门'];
  CORE.isProcessTemplate = function (name) {
    const text = String(name || '');
    return CORE.PROCESS_KEYWORDS.some((k) => text.indexOf(k) >= 0);
  };
  CORE.composeTitle = function (prefix, templateName, titleTemplate) {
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
    if (tname && !CORE.isProcessTemplate(tname)) {
      return p ? `${p} - ${tname}` : tname;
    }
    if (!p) return '工序/部门过程监督检查记录';
    const suffixes = ['工序', '部门', '部', '车间', '科室', '班组', '中心', '分厂', '产线', '公司'];
    const contains = ['工序', '部门', '生产线', '产线', '车间', '科室', '班组'];
    if (suffixes.some((s) => p.endsWith(s)) || contains.some((s) => p.indexOf(s) >= 0)) return `${p}过程监督检查记录`;
    return `${p}工序/部门过程监督检查记录`;
  };

  CORE.ncPrefix = function (recordId) {
    const rid = String(recordId || '');
    if (rid.indexOf('GCJL-') === 0) return rid.slice(5);
    return rid.replace(/[^A-Za-z0-9]+/g, '-').replace(/^-+|-+$/g, '') || 'LOCAL';
  };

  CORE.nextNcId = function (recordId, existingIds) {
    const prefix = CORE.ncPrefix(recordId);
    const escaped = prefix.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
    const re = new RegExp('^NC-' + escaped + '-(\\d+)$');
    const ids = Array.from(existingIds || []);
    let max = 0;
    ids.forEach((id) => {
      const m = re.exec(id || '');
      if (m) max = Math.max(max, Number(m[1]));
    });
    const used = new Set(ids);
    let seq = max + 1;
    let candidate = 'NC-' + prefix + '-' + String(seq).padStart(2, '0');
    while (used.has(candidate)) {
      seq += 1;
      candidate = 'NC-' + prefix + '-' + String(seq).padStart(2, '0');
    }
    return candidate;
  };
})(typeof window !== 'undefined' ? window : globalThis);
