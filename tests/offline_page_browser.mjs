// 离线检查任务单文件的真实浏览器冒烟测试（只用 Node 内置模块 + 本机 Chrome / Edge，无第三方依赖）。
// 用法：node tests/offline_page_browser.mjs <生成的离线任务 html 路径>
// 退出码：0 通过；1 失败；2 本机没有可用的 Chromium 浏览器（由 pytest 记为跳过）。
import http from 'node:http';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import crypto from 'node:crypto';
import { spawn, spawnSync } from 'node:child_process';

const htmlPath = process.argv[2];
if (!htmlPath) { console.error('usage: node offline_page_browser.mjs <html>'); process.exit(1); }
const html = fs.readFileSync(htmlPath);
const JPEG_PREFIX = 'data:' + 'image/jpeg;base64,';
const PNG_PREFIX = 'data:' + 'image/png;base64,';

function findBrowser() {
  const win = [
    'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe',
    'C:\\Program Files (x86)\\Google\\Chrome\\Application\\chrome.exe',
    'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe',
    'C:\\Program Files\\Microsoft\\Edge\\Application\\msedge.exe',
  ];
  const mac = ['/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', '/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge'];
  const linux = ['/usr/bin/google-chrome', '/usr/bin/chromium', '/usr/bin/chromium-browser'];
  const list = process.platform === 'win32' ? win : (process.platform === 'darwin' ? mac : linux);
  return [process.env.SITE_AUDIT_TEST_BROWSER, ...list].find((p) => p && fs.existsSync(p)) || '';
}
const BROWSER = findBrowser();
if (!BROWSER) { console.log('SKIP: 未找到 Chrome / Edge'); process.exit(2); }

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const sha256 = (s) => crypto.createHash('sha256').update(s, 'utf8').digest('hex');
const results = [];
const check = (name, ok, detail) => {
  results.push(!!ok);
  console.log((ok ? 'PASS ' : 'FAIL ') + name + (detail !== undefined ? ' :: ' + JSON.stringify(detail).slice(0, 300) : ''));
};

const server = http.createServer((req, res) => {
  res.writeHead(200, { 'Content-Type': 'text/html; charset=utf-8', 'Cache-Control': 'no-store' });
  res.end(html);
});
await new Promise((r) => server.listen(0, '127.0.0.1', r));
const origin = `http://127.0.0.1:${server.address().port}`;

const profile = fs.mkdtempSync(path.join(os.tmpdir(), 'sa-offline-page-'));
const chrome = spawn(BROWSER, [
  '--headless=new', '--disable-gpu', '--no-first-run', '--no-default-browser-check',
  `--user-data-dir=${profile}`, '--remote-debugging-pipe', 'about:blank',
], { stdio: ['ignore', 'ignore', 'ignore', 'pipe', 'pipe'] });

// Chrome DevTools 管道：fd3 发命令、fd4 收消息，每条消息以 \0 结尾
const pending = new Map();
let nextId = 1;
let buf = Buffer.alloc(0);
const pageErrors = [];
chrome.stdio[4].on('data', (chunk) => {
  buf = Buffer.concat([buf, chunk]);
  let idx;
  while ((idx = buf.indexOf(0)) >= 0) {
    const raw = buf.subarray(0, idx).toString('utf8');
    buf = buf.subarray(idx + 1);
    let msg;
    try { msg = JSON.parse(raw); } catch (e) { continue; }
    if (msg.id && pending.has(msg.id)) {
      const { resolve, reject } = pending.get(msg.id);
      pending.delete(msg.id);
      if (msg.error) reject(new Error(JSON.stringify(msg.error))); else resolve(msg.result);
    } else if (msg.method === 'Runtime.exceptionThrown') {
      pageErrors.push(msg.params.exceptionDetails.exception?.description || msg.params.exceptionDetails.text);
    } else if (msg.method === 'Runtime.consoleAPICalled' && msg.params.type === 'error') {
      pageErrors.push(msg.params.args.map((a) => a.value || a.description).join(' '));
    }
  }
});
const send = (method, params = {}, sessionId) => new Promise((resolve, reject) => {
  const id = nextId++;
  pending.set(id, { resolve, reject });
  const m = { id, method, params };
  if (sessionId) m.sessionId = sessionId;
  chrome.stdio[3].write(JSON.stringify(m) + '\0');
});

try {
  let target = null;
  for (let i = 0; i < 80 && !target; i += 1) {
    try { target = ((await send('Target.getTargets')).targetInfos || []).find((x) => x.type === 'page'); } catch (e) { /* 等浏览器就绪 */ }
    if (!target) await sleep(250);
  }
  if (!target) throw new Error('浏览器未就绪：找不到页面目标');
  const sid = (await send('Target.attachToTarget', { targetId: target.targetId, flatten: true })).sessionId;
  await send('Runtime.enable', {}, sid);
  await send('Page.enable', {}, sid);
  const evaluate = async (expression) => {
    const r = await send('Runtime.evaluate', { expression, awaitPromise: true, returnByValue: true, userGesture: true }, sid);
    if (r.exceptionDetails) throw new Error('页面脚本求值失败：' + (r.exceptionDetails.exception?.description || r.exceptionDetails.text));
    return r.result.value;
  };

  await send('Page.navigate', { url: `${origin}/task.html` }, sid);
  await sleep(2000);

  // 1) 初始渲染
  const init = await evaluate(`(() => ({
    items: document.querySelectorAll('.m-item').length,
    signs: document.querySelectorAll('.m-sign-done').length,
    nc: document.querySelectorAll('.m-nc').length,
  }))()`);
  check('初始渲染出检查项与已签手写图', init.items > 0 && init.signs === 1 && init.nc >= 2, init);

  // 2) 满分 >10 的检查项：在输入框改分后，卡片标题的得分同步刷新
  const score = await evaluate(`(async () => {
    const input = document.querySelector('.m-score-input');
    if (!input) return { missing: true };
    const holder = input.closest('.m-item');
    const no = holder.getAttribute('data-item');
    const before = holder.querySelector('.m-item-score b').textContent;
    input.value = '12';
    input.dispatchEvent(new Event('change', { bubbles: true }));
    await new Promise((r) => setTimeout(r, 200));
    const after = document.querySelector('.m-item[data-item="' + no + '"] .m-item-score b').textContent;
    return { before, after };
  })()`);
  check('输入框改分后卡片标题得分同步刷新', score.before === '15' && score.after === '12', score);

  // 3) 判不符合生成 NC 卡片
  const created = await evaluate(`(() => {
    const sub = document.querySelector('.m-sub.sub-pending');
    if (!sub) return { error: '未找到未检子项' };
    const before = document.querySelectorAll('.m-nc').length;
    sub.querySelector('.m-judge.fail').click();
    return { before, after: document.querySelectorAll('.m-nc').length };
  })()`);
  check('判不符合后生成新的 NC 卡片', created.after === created.before + 1, created);

  // 4) 给新 NC 拍照（canvas 生成图片文件 → input change）
  const photo = await evaluate(`(async () => {
    let target = null;
    for (const nc of document.querySelectorAll('.m-nc')) {
      if (nc.querySelectorAll('.m-thumb img').length === 0 && nc.querySelector('input[data-nc-photo]')) { target = nc; break; }
    }
    if (!target) return { error: '没有空白的 NC 卡片' };
    const ncId = target.getAttribute('data-nc');
    const canvas = document.createElement('canvas'); canvas.width = 640; canvas.height = 480;
    const ctx = canvas.getContext('2d'); ctx.fillStyle = '#336699'; ctx.fillRect(0, 0, 640, 480);
    const blob = await new Promise((res) => canvas.toBlob(res, 'image/jpeg', 0.8));
    const dt = new DataTransfer(); dt.items.add(new File([blob], 'photo.jpg', { type: 'image/jpeg' }));
    const input = document.querySelector('input[data-nc-photo="' + ncId + '"]');
    input.files = dt.files;
    input.dispatchEvent(new Event('change', { bubbles: true }));
    await new Promise((r) => setTimeout(r, 1500));
    const imgs = document.querySelector('.m-nc[data-nc="' + ncId + '"]').querySelectorAll('.m-thumb img');
    return { ncId, thumbs: imgs.length, loaded: !!(imgs[0] && imgs[0].complete && imgs[0].naturalWidth > 0), jpeg: !!(imgs[0] && imgs[0].src.indexOf(${JSON.stringify(JPEG_PREFIX)}) === 0) };
  })()`);
  check('新 NC 添加照片并显示缩略图', photo.thumbs === 1 && photo.loaded && photo.jpeg, photo);

  // 5) 记录（含照片）写入 IndexedDB，不占用 localStorage
  await sleep(800);
  const stored = await evaluate(`(async () => {
    const db = await new Promise((res, rej) => { const r = indexedDB.open('siteaudit_offline_task', 1); r.onsuccess = () => res(r.result); r.onerror = () => rej(r.error); });
    const keys = await new Promise((res) => { const r = db.transaction('tasks', 'readonly').objectStore('tasks').getAllKeys(); r.onsuccess = () => res(r.result); });
    const saved = await new Promise((res) => { const r = db.transaction('tasks', 'readonly').objectStore('tasks').get(keys[0]); r.onsuccess = () => res(r.result); });
    let legacy = 0;
    for (let i = 0; i < localStorage.length; i += 1) { if (String(localStorage.key(i)).indexOf('siteaudit_offline_task_v1::') === 0) legacy += 1; }
    const nc = saved.record.nc_records.find((n) => (n.photos_before || []).some((p) => p.data));
    return { keys: keys.length, hasPhoto: !!(nc && nc.photos_before[0].data.indexOf(${JSON.stringify(JPEG_PREFIX)}) === 0), legacy, dirty: saved.dirty };
  })()`);
  check('IndexedDB 写入记录与照片，localStorage 未被占用', stored.keys === 1 && stored.hasPhoto && stored.legacy === 0 && stored.dirty === true, stored);

  // 6) 刷新后恢复进度
  await send('Page.reload', {}, sid);
  await sleep(2200);
  const restored = await evaluate(`(() => {
    const im = document.querySelector('.m-nc .m-thumb img');
    return { nc: document.querySelectorAll('.m-nc').length, thumbLoaded: !!(im && im.complete && im.naturalWidth > 0), label: document.getElementById('bottomLabel').textContent };
  })()`);
  check('刷新后从 IndexedDB 恢复进度', restored.nc >= created.after && restored.thumbLoaded && restored.label === '已存本机 · 待导出', restored);

  // 7) 已有手写签名：不落笔直接“确认保存”再导出，签名保持原图且与基线一致
  const unchanged = await evaluate(`(async () => {
    const orig = URL.createObjectURL.bind(URL);
    URL.createObjectURL = (b) => { if (b && b.type === 'application/json') window.__lastBlob = b; return orig(b); };
    const origImg = document.querySelector('.m-sign-main[data-role="leader"] img').getAttribute('src');
    document.querySelector('.m-sign-main[data-role="leader"]').click();
    await new Promise((r) => setTimeout(r, 900));
    const enabled = !document.getElementById('sigApply').disabled;
    document.getElementById('sigApply').click();
    await new Promise((r) => setTimeout(r, 500));
    document.getElementById('btnFinish').click();
    await new Promise((r) => setTimeout(r, 400));
    document.getElementById('btnExportReturn').click();
    await new Promise((r) => setTimeout(r, 600));
    const rec = JSON.parse(await window.__lastBlob.text());
    const withData = rec.nc_records.find((n) => (n.photos_before || []).some((p) => p.data));
    return {
      enabled, origImg, leader: rec.meta.signatures.leader, baseline: rec.meta.signature_baseline,
      ncCount: rec.nc_records.length, photoJpeg: !!(withData && withData.photos_before[0].data.indexOf(${JSON.stringify(JPEG_PREFIX)}) === 0),
      hasSigImages: 'signature_images' in rec.meta,
    };
  })()`);
  const base = unchanged.baseline || {};
  check('未落笔点确认保存：导出签名仍是原图（未重编码）',
    unchanged.enabled && unchanged.leader === unchanged.origImg && base.leader === sha256(unchanged.leader) && base.auditee === '' && base.leader !== '',
    { enabled: unchanged.enabled, sameAsOriginal: unchanged.leader === unchanged.origImg, baselineMatches: base.leader === sha256(unchanged.leader) });
  check('导出回传 JSON 含新 NC、照片数据与四个角色的基线，不含 signature_images',
    unchanged.ncCount === created.after && unchanged.photoJpeg && !unchanged.hasSigImages && ['leader', 'deputy', 'members', 'auditee'].every((k) => k in base),
    { ncCount: unchanged.ncCount, photoJpeg: unchanged.photoJpeg, baselineRoles: Object.keys(base) });

  // 8) 落笔重签组长后导出：签名与基线不同
  const redrawn = await evaluate(`(async () => {
    const orig = URL.createObjectURL.bind(URL);
    URL.createObjectURL = (b) => { if (b && b.type === 'application/json') window.__lastBlob = b; return orig(b); };
    document.getElementById('finishBack').click();
    document.querySelector('.m-sign-main[data-role="leader"]').click();
    await new Promise((r) => setTimeout(r, 900));
    const cv = document.getElementById('sigCanvas');
    const rc = cv.getBoundingClientRect();
    const fire = (type, x, y) => cv.dispatchEvent(new PointerEvent(type, { bubbles: true, cancelable: true, pointerId: 1, pointerType: 'touch', clientX: rc.left + x, clientY: rc.top + y }));
    fire('pointerdown', 40, 80); fire('pointermove', 120, 40); fire('pointermove', 200, 95); fire('pointerup', 200, 95);
    await new Promise((r) => setTimeout(r, 150));
    const enabled = !document.getElementById('sigApply').disabled;
    document.getElementById('sigApply').click();
    await new Promise((r) => setTimeout(r, 500));
    document.getElementById('btnFinish').click();
    await new Promise((r) => setTimeout(r, 400));
    document.getElementById('btnExportReturn').click();
    await new Promise((r) => setTimeout(r, 600));
    const rec = JSON.parse(await window.__lastBlob.text());
    return { enabled, leader: rec.meta.signatures.leader, baseLeader: rec.meta.signature_baseline.leader };
  })()`);
  check('落笔重签后导出：新签名与下发基线不同',
    redrawn.enabled && redrawn.leader.indexOf(PNG_PREFIX) === 0 && sha256(redrawn.leader) !== redrawn.baseLeader,
    { enabled: redrawn.enabled, png: redrawn.leader.indexOf(PNG_PREFIX) === 0, differsFromBaseline: sha256(redrawn.leader) !== redrawn.baseLeader });

  check('整个流程无页面脚本异常', pageErrors.length === 0, pageErrors);
} catch (e) {
  check('测试执行完成', false, String(e && e.stack || e));
} finally {
  try {
    if (process.platform === 'win32') spawnSync('taskkill', ['/PID', String(chrome.pid), '/T', '/F']);
    else chrome.kill();
  } catch (e) { /* ignore */ }
  server.close();
  await sleep(500);
  try { fs.rmSync(profile, { recursive: true, force: true }); } catch (e) { /* ignore */ }
}
const failed = results.filter((ok) => !ok).length;
console.log(`SUMMARY: ${results.length - failed}/${results.length} passed`);
process.exit(failed ? 1 : 0);
