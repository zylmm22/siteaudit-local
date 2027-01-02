// P2 结构治理回归：共享核心规则 + record-editor 拆分后的方法装配。
import fs from 'node:fs';
import path from 'node:path';
import vm from 'node:vm';
import assert from 'node:assert/strict';
import { fileURLToPath } from 'node:url';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const SA = { components: {} };
const window = { SiteAudit: SA, SiteAuditCore: undefined };
const sandbox = {
  window, SA, console, JSON, Math, Date, Object, Array, String, Number, Boolean, RegExp, Error, Promise,
  setTimeout, clearTimeout, URL, Blob, File, FormData, document: { addEventListener() {}, removeEventListener() {} },
};
sandbox.globalThis = sandbox;
vm.createContext(sandbox);
function load(rel) {
  vm.runInContext(fs.readFileSync(path.join(ROOT, rel), 'utf8'), sandbox, { filename: rel });
}
load('static/js/audit-core.js');
const CORE = window.SiteAuditCore;
assert.ok(CORE && typeof CORE.ensureSigners === 'function');

// NC 编号规则：跳过已有最大号、避开碰撞、非 GCJL 记录前缀
assert.equal(CORE.nextNcId('GCJL-2026-001', ['NC-2026-001-01', 'NC-2026-001-03']), 'NC-2026-001-04');
assert.equal(CORE.nextNcId('LOCAL-01', ['NC-LOCAL-01-01']), 'NC-LOCAL-01-02');
assert.equal(CORE.ncPrefix('GCJL-2026-001'), '2026-001');

// 签字人：旧字段迁移 → 规范化 → 增删改 → 镜像同步
const img = 'data:' + 'image/png;base64,QUJD';
const meta = { signatures: { leader: '张三、李四' }, signature_images: { leader: img } };
const signers = CORE.ensureSigners(meta);
assert.equal(signers.leader.length, 2);
assert.equal(signers.leader[0].image, img);
assert.equal(signers.leader[1].image, '');
const next = CORE.nextSignature(meta, 'leader', '检查组组长');
assert.equal(next.id, signers.leader[1].id);
CORE.applySignerImage(meta, 'leader', next.id, 'data:' + 'image/png;base64,QkJD');
assert.equal(meta.signature_images.leader.length, 2);
assert.equal(meta.signatures.leader, '张三、李四');
CORE.clearSignerImage(meta, 'leader', next.id);
assert.equal(meta.signature_images.leader, img);

// PC utils 必须委托共享核心（不再维护第二套实现）
load('static/js/utils.js');
assert.equal(SA.isSignatureImage, CORE.isSafeImage);
assert.equal(SA.ensureSigners, CORE.ensureSigners);
assert.equal(SA.nextNcId, CORE.nextNcId);
assert.equal(SA.isSignatureImage('data:' + 'image/png;base64,QUJD" onerror="x'), false);

// 标题规则：唯一实现在 audit-core.js，PC 与手机只做委托（与 services/title_rules.py 一致）
assert.equal(SA.composeTitle, CORE.composeTitle);
assert.equal(CORE.composeTitle('精密加工一工序', '过程监督检查记录', ''), '精密加工一工序过程监督检查记录');
assert.equal(CORE.composeTitle('品质部', '过程监督检查记录', ''), '品质部过程监督检查记录');
assert.equal(CORE.composeTitle('精密加工一', '过程监督检查记录', ''), '精密加工一工序/部门过程监督检查记录');
assert.equal(CORE.composeTitle('勤宇', '供方调查表', ''), '勤宇 - 供方调查表');
assert.equal(CORE.composeTitle('勤宇', '供方调查表', '{name}供方调查表'), '勤宇供方调查表');
load('static/mobile/mobile-utils.js');
assert.equal(window.SiteAuditMobile.buildTitle, CORE.composeTitle);

// record-editor 主体 + AI/手机联动混入：方法在 app 挂载前全部装配
load('static/js/components/record-editor.js');
load('static/js/components/record-editor-ai.js');
load('static/js/components/record-editor-mobile.js');
const methods = SA.components.RecordEditor.methods;
for (const name of ['save', 'onReviewDecided', 'applyAiResponse', 'startAiBatch', 'convertExpiryToNc', 'openMobileLink', 'applyManualMobile', 'downloadOfflineTask', 'deleteRecord']) {
  assert.equal(typeof methods[name], 'function', `RecordEditor.methods.${name} 未装配`);
}
const editorSrc = fs.readFileSync(path.join(ROOT, 'static/js/components/record-editor.js'), 'utf8');
assert.ok(!editorSrc.includes('async startAiBatch('), 'AI 批处理应保留在 record-editor-ai.js');
assert.ok(!editorSrc.includes('async openMobileLink('), '手机联动应保留在 record-editor-mobile.js');

console.log('PASS test_p2_audit_core: shared core + editor mixins');
