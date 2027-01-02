// P0 移动端 JS 回归（纯 Node + vm，无第三方依赖）
// 覆盖：令牌按来源隔离、data URL 结构校验、照片下载失败中止、显式删除墓碑、回传后刷新签字基线、分享重建 Blob、旋转后签名不丢失。
import fs from 'node:fs';
import path from 'node:path';
import vm from 'node:vm';
import assert from 'node:assert/strict';
import { fileURLToPath } from 'node:url';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
class MemoryStorage {
  constructor() { this.map = new Map(); }
  get length() { return this.map.size; }
  key(i) { return Array.from(this.map.keys())[i] ?? null; }
  getItem(k) { return this.map.has(k) ? this.map.get(k) : null; }
  setItem(k, v) { this.map.set(String(k), String(v)); }
  removeItem(k) { this.map.delete(String(k)); }
  clear() { this.map.clear(); }
}
function makeCanvas() {
  const ctx = {
    calls: [],
    setTransform() {}, beginPath() {}, moveTo() {}, lineTo() {}, quadraticCurveTo() {}, stroke() {},
    save() {}, restore() {}, clearRect() {},
    drawImage(...args) { this.calls.push(args); },
  };
  return {
    width: 0, height: 0, _ctx: ctx,
    getBoundingClientRect: () => ({ width: 300, height: 120, left: 0, top: 0 }),
    getContext: () => ctx,
    toDataURL: () => 'data:' + 'image/png;base64,QUJD',
  };
}

const localStorage = new MemoryStorage();
const sessionStorage = new MemoryStorage();
const location = new URL('https://pc-a.example:8443/mobile/');
const navigator = { onLine: true, canShare: () => false };
const document = { createElement: () => makeCanvas(), addEventListener() {}, removeEventListener() {} };
const window = { location, localStorage, sessionStorage, navigator, confirm: () => true, addEventListener() {}, removeEventListener() {} };
const sandbox = {
  window, document, navigator, localStorage, sessionStorage, URL, Blob, File, FormData,
  setTimeout, clearTimeout, console, JSON, Math, Date, Object, Array, String, Number, Boolean, RegExp, Error, Promise, Map, Set, Uint8Array,
  fetch: async () => { throw new Error('fetch not mocked'); },
};
sandbox.globalThis = sandbox;
vm.createContext(sandbox);
for (const rel of ['static/js/audit-core.js', 'static/mobile/mobile-utils.js', 'static/mobile/mobile-state.js', 'static/mobile/mobile-check.js', 'static/mobile/mobile-sign-finish.js']) {
  vm.runInContext(fs.readFileSync(path.join(ROOT, rel), 'utf8'), sandbox, { filename: rel });
}
const M = window.SiteAuditMobile;
const methods = M.options.methods;

// 1) data URL 结构校验：合法栅格签名通过，属性逃逸串被拒绝
assert.equal(M.isDataImage('data:' + 'image/png;base64,QUJD'), true);
assert.equal(M.isDataImage('data:' + 'image/png;base64,QUJD" onerror="alert(1)'), false);
assert.equal(M.isDataImage('data:' + 'image/svg+xml;base64,PHN2Zz4='), false);

// 2) 令牌按来源隔离：A 来源的令牌绝不发送给攻击者来源
M.setAuthToken('secret-a', 'https://pc-a.example:8443');
assert.equal(M.authHeaders(null, 'https://pc-a.example:8443')['X-SiteAudit-Token'], 'secret-a');
assert.equal(M.authHeaders()['X-SiteAudit-Token'], 'secret-a');
assert.equal(M.authHeaders(null, 'https://attacker.example')['X-SiteAudit-Token'], undefined);
assert.equal(M.getAuthToken('https://attacker.example'), '');
// 链接里带 token 只绑定到该链接自己的来源，不覆盖当前 PC 的令牌
const parsedNoToken = methods.parseTaskInput.call({ taskMeta: null }, 'https://attacker.example/mobile/?task=GCJL-2026-001');
assert.equal(parsedNoToken.origin, 'https://attacker.example');
assert.equal(M.authHeaders(null, parsedNoToken.origin)['X-SiteAudit-Token'], undefined);
const parsedWithToken = methods.parseTaskInput.call({ taskMeta: null }, 'https://other.example/mobile/?task=GCJL-2026-001&token=other-token');
assert.equal(parsedWithToken.origin, 'https://other.example');
assert.equal(M.authHeaders(null, 'https://other.example')['X-SiteAudit-Token'], 'other-token');
assert.equal(M.authHeaders(null, 'https://pc-a.example:8443')['X-SiteAudit-Token'], 'secret-a');

// 3) 照片下载失败必须中止拉取，不能带着缺照片的任务继续离线
sandbox.fetch = async () => ({ ok: false, status: 404, blob: async () => new Blob(['x']) });
const rawTask = {
  meta: { record_id: 'GCJL-2026-001', signers: {} },
  checklist_items: [],
  nc_records: [{ nc_id: 'NC-2026-001-01', photos_before: [{ id: 'ph1', filename: 'a.jpg', path: 'images/GCJL-2026-001/a.jpg' }], rectification: { photos_after: [] } }],
  prev_unclosed_ncs: [],
};
await assert.rejects(
  () => methods.fetchServerRecordData.call({}, rawTask, 'https://pc-a.example:8443'),
  /未能下载/,
);

// 4) 显式删除墓碑去重
const metaForRemoval = {};
M.markPhotoRemoved(metaForRemoval, 'ph1');
M.markPhotoRemoved(metaForRemoval, 'ph1');
M.markPhotoRemoved(metaForRemoval, 'ph2');
assert.deepEqual(Array.from(metaForRemoval.removed_photo_ids), ['ph1', 'ph2']);
M.clearRemovedPhotoIds(metaForRemoval);
assert.equal('removed_photo_ids' in metaForRemoval, false);

// 5) 回传成功后刷新权威签字基线/签字人并清理墓碑、失效旧 ZIP 缓存
let uploadUrl = '';
let uploadHeaders = null;
sandbox.fetch = async (url, opts) => {
  uploadUrl = String(url);
  uploadHeaders = opts.headers;
  return {
    ok: true, status: 200,
    json: async () => ({
      ok: true, action: 'updated', record_id: 'GCJL-2026-001',
      record: {
        meta: {
          signers: { leader: [{ id: 'sg1', name: '', image: 'data:' + 'image/png;base64,Qg==' }] },
          signature_manifest: { leader: [{ id: 'sg1', name: '', fp: 'new-fp' }] },
          signature_baseline: { leader: ['new-fp'] },
          revision: 2, updated_at: '2027-01-02T10:00:00+08:00',
        },
      },
    }),
  };
};
const uploadCtx = {
  record: { meta: { record_id: 'GCJL-2026-001', revision: 1, signers: { leader: [{ id: 'sg1', name: '', image: '' }] }, signature_manifest: { leader: [{ id: 'sg1', name: '', fp: 'old-fp' }] }, removed_photo_ids: ['ph1'] } },
  taskMeta: { source_origin: 'https://pc-a.example:8443', dirty: true },
  finishBusy: false, finishMsg: '', uploadOk: false, lastZipBlob: new Blob(['old']), lastZipName: 'old.zip',
  buildZipBlob: async () => ({ blob: new Blob(['zip']), filename: 'GCJL-2026-001_mobile.zip', photoCount: 0 }),
  persistNow: async (flags) => { uploadCtx._flags = flags; },
  refreshTaskList: async () => {},
  toast: () => {},
};
await methods.uploadToPC.call(uploadCtx);
assert.equal(uploadUrl, 'https://pc-a.example:8443/api/mobile/sync_upload');
assert.equal(uploadHeaders['X-SiteAudit-Token'], 'secret-a');
assert.equal(uploadCtx.record.meta.signature_manifest.leader[0].fp, 'new-fp');
assert.equal(uploadCtx.record.meta.revision, 2);
assert.equal('removed_photo_ids' in uploadCtx.record.meta, false);
assert.equal(uploadCtx.lastZipBlob, null);
assert.equal(uploadCtx._flags.dirty, false);

// 6) 每次分享都重新构建 ZIP，不复用旧 Blob
let builds = 0;
let downloads = 0;
M.triggerDownload = () => { downloads += 1; };
const shareCtx = {
  finishBusy: false, finishMsg: '', uploadOk: false,
  lastZipBlob: new Blob(['stale']), lastZipName: 'stale.zip',
  buildZipBlob: async () => { builds += 1; return { blob: new Blob(['fresh-' + builds]), filename: 'fresh.zip', photoCount: 0 }; },
  toast: () => {},
};
await methods.shareZip.call(shareCtx);
await methods.shareZip.call(shareCtx);
assert.equal(builds, 2);
assert.equal(downloads, 2);

// 7) 旋转/尺寸变化保留刚手写的笔迹，确认保存时真正写入签字人记录
const sigCtx = {
  sigOpen: true, sigHasStroke: true, sigInitial: '', sigRole: 'leader', sigId: 'sg1', sigRoleLabel: '组长',
  record: { meta: { signers: { leader: [{ id: 'sg1', name: '', image: '' }] } } },
  $refs: { sigCanvas: makeCanvas() },
  touchAndSave: async () => {},
  toast: () => {},
};
const snapshot = { width: 300, height: 120 };
methods.initSigCanvas.call(sigCtx, snapshot);
assert.equal(sigCtx.sigHasStroke, true);
assert.equal(sigCtx.sigCtx.calls.length, 1);
await methods.sigApply.call(sigCtx);
assert.equal(sigCtx.record.meta.signers.leader[0].image, 'data:' + 'image/png;base64,QUJD');
assert.equal(sigCtx.sigOpen, false);

console.log('PASS test_p0_mobile_js: 7 groups');
