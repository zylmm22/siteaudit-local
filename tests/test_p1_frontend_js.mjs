// P1 PC 前端纯 JS 回归（Node vm，无第三方依赖）
// 覆盖：签名板清除重写不回写旧图/保持宽高比、评审台缺失 review 兜底与快照、父组件保存失败回滚、归档失败回滚。
import fs from 'node:fs';
import path from 'node:path';
import vm from 'node:vm';
import assert from 'node:assert/strict';
import { fileURLToPath } from 'node:url';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const SA = { components: {}, todayISO: () => '2026-01-03' };
const window = { SiteAudit: SA };
const sandbox = {
  window, SA, console, JSON, Math, Date, Object, Array, String, Number, Boolean, RegExp, Error, Promise,
  setTimeout, clearTimeout, URL, Blob, File, FormData,
};
sandbox.globalThis = sandbox;
vm.createContext(sandbox);
for (const rel of [
  'static/js/audit-core.js',
  'static/js/components/signature-pad.js',
  'static/js/components/rectify-review.js',
  'static/js/components/record-editor.js',
]) {
  vm.runInContext(fs.readFileSync(path.join(ROOT, rel), 'utf8'), sandbox, { filename: rel });
}

// --------------------------------------------------------------------------- 1. 签名板
const pad = SA.components.SignaturePad;
function padCtx(extra = {}) {
  const emitted = [];
  return Object.assign(pad.data(), {
    initial: 'data:' + 'image/png;base64,QUJD',
    $emit: (ev, val) => emitted.push([ev, val]),
    _emitted: emitted,
    ...extra,
  });
}
{
  const drawCtx = { save() {}, restore() {}, setTransform() {}, clearRect() {} };
  const canvas = { width: 600, height: 200, getContext: () => drawCtx };
  const ctx = padCtx({ hasStroke: true, ctx: drawCtx, $refs: { canvas } });
  pad.methods.clear.call(ctx);
  assert.equal(ctx.hasStroke, false);
  assert.equal(ctx.cleared, true);
  pad.methods.apply.call(ctx);
  assert.equal(ctx._emitted.length, 0, '清除重写后未落笔不应把旧签名写回');
}
{
  // 未清除时保留原签名图（不重新编码），合并基线才能识别“未重签”
  const ctx = padCtx({ hasStroke: false, cleared: false });
  pad.methods.apply.call(ctx);
  assert.equal(ctx._emitted.length, 1);
  assert.equal(ctx._emitted[0][0], 'apply');
  assert.equal(ctx._emitted[0][1], ctx.initial);
}
{
  let created = null;
  sandbox.document = {
    createElement: () => {
      created = { width: 0, height: 0, _draw: null, getContext: () => ({ drawImage(...args) { created._draw = args; } }), toDataURL: () => 'data:' + 'image/png;base64,QUJD' };
      return created;
    },
  };
  const canvas = { width: 600, height: 200, getContext: () => ({}) };
  const ctx = padCtx({ hasStroke: true, $refs: { canvas } });
  pad.methods.apply.call(ctx);
  assert.equal(created.width, 600);
  assert.equal(created.height, 200);
  assert.ok(Math.abs(created.width / created.height - canvas.width / canvas.height) < 1e-9);
  assert.equal(ctx._emitted[0][0], 'apply');
}
{
  let created = null;
  sandbox.document = {
    createElement: () => {
      created = { width: 0, height: 0, getContext: () => ({ drawImage() {} }), toDataURL: () => 'data:' + 'image/png;base64,QUJD' };
      return created;
    },
  };
  const ctx = padCtx({ hasStroke: true, $refs: { canvas: { width: 2000, height: 1000, getContext: () => ({}) } } });
  pad.methods.apply.call(ctx);
  assert.equal(created.width, 1200);
  assert.equal(created.height, 600);
}

// --------------------------------------------------------------------------- 2. 评审台兜底与快照
const review = SA.components.RectifyReview;
{
  const list = [{ nc_id: 'NC-1', review: { decision: 'pending', comment: '', close_date: '' } }, { nc_id: 'NC-2' }];
  const ctx = {
    selectedId: '',
    record: { meta: { status: 'completed' }, nc_records: list },
    pickDefault: (items) => items[0].nc_id,
    closeCompare() {},
  };
  review.watch.ncs.handler.call(ctx, list);
  assert.deepEqual(JSON.parse(JSON.stringify(list[1].review)), { decision: 'pending', comment: '', close_date: '' });
  assert.equal(ctx.selectedId, 'NC-1');
}
{
  const emitted = [];
  const nc = { nc_id: 'NC-1', review: { decision: 'pending', comment: '', close_date: '' } };
  const ctx = {
    busy: false, record: { meta: { status: 'closed' }, nc_records: [nc] }, $emit: (e, p) => emitted.push([e, p]),
    snapshotDecision: review.methods.snapshotDecision,
  };
  review.methods.accept.call(ctx, nc);
  assert.equal(nc.review.decision, 'accepted');
  assert.equal(nc.review.close_date, '2026-01-03');
  const decided = emitted.find((e) => e[0] === 'decided')[1];
  assert.deepEqual(JSON.parse(JSON.stringify(decided.previous)), { decision: 'pending', closeDate: '', status: 'closed' });
}
{
  const emitted = [];
  const toasts = [];
  const nc = { nc_id: 'NC-1', review: { decision: 'pending', comment: '   ', close_date: '' } };
  const ctx = { busy: false, record: { meta: { status: 'completed' } }, $emit: (e, p) => emitted.push([e, p]), $root: { toast: (m) => toasts.push(m) }, snapshotDecision: review.methods.snapshotDecision };
  review.methods.reject.call(ctx, nc);
  assert.equal(nc.review.decision, 'pending');
  assert.equal(emitted.length, 0);
  assert.ok(toasts.some((m) => m.includes('评审意见')));
}

// --------------------------------------------------------------------------- 3. 父组件保存失败回滚 / 归档重开
const editor = SA.components.RecordEditor;
{
  const nc = { nc_id: 'NC-1', review: { decision: 'rejected', close_date: '' } };
  const record = { meta: { status: 'completed' } };
  const toasts = [];
  const ctx = {
    record, ncs: [nc], dirty: true,
    save: async () => false,
    $root: { toast: (m) => toasts.push(m) },
  };
  await editor.methods.onReviewDecided.call(ctx, {
    ncId: 'NC-1', decision: 'rejected', previous: { decision: 'accepted', closeDate: '2026-01-02', status: 'completed' },
  });
  assert.equal(nc.review.decision, 'accepted');
  assert.equal(nc.review.close_date, '2026-01-02');
  assert.equal(ctx.dirty, true);
  assert.ok(toasts.some((m) => m.includes('恢复')));
}
{
  const nc = { nc_id: 'NC-1', review: { decision: 'rejected', close_date: '' } };
  const record = { meta: { status: 'closed' } };
  let savedStatus = '';
  const ctx = {
    record, ncs: [nc], dirty: true,
    save: async () => { savedStatus = record.meta.status; return true; },
    $root: { toast: () => {} },
  };
  await editor.methods.onReviewDecided.call(ctx, {
    ncId: 'NC-1', decision: 'rejected', previous: { decision: 'accepted', closeDate: '2026-01-02', status: 'closed' },
  });
  assert.equal(savedStatus, 'completed', '已归档任务被驳回时应自动重开为 completed 后再保存');
}
{
  const record = { meta: { status: 'completed' } };
  const toasts = [];
  const ctx = {
    saving: false, reviewAllClosed: true, dirty: false, record,
    save: async () => false,
    markDirty() { this.dirty = true; },
    $root: { toast: (m) => toasts.push(m) },
  };
  await editor.methods.closeRecord.call(ctx);
  assert.equal(record.meta.status, 'completed');
  assert.equal(ctx.dirty, true);
  assert.ok(toasts.some((m) => m.includes('恢复')));
}

console.log('PASS test_p1_frontend_js: 4 groups');
