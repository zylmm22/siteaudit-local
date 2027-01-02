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
  await send('Emulation.setDeviceMetricsOverride', {
    width: 390, height: 844, deviceScaleFactor: 1, mobile: true,
    screenOrientation: { type: 'portraitPrimary', angle: 0 },
  }, sid);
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
    signs: document.querySelectorAll('.m-sign-entry').length,
    groups: document.querySelectorAll('.m-sign-slot').length,
    nextLeader: !!document.querySelector('[data-add-role="leader"]'),
    noPlaceholder: !document.querySelector('.m-sign-preview[data-slot-name="王组长"]'),
    statAligned: Array.from(document.querySelectorAll('.m-top-pill')).every((pill) => {
      const box = pill.getBoundingClientRect();
      const center = box.top + box.height / 2;
      return Array.from(pill.children).every((child) => {
        const rect = child.getBoundingClientRect();
        if (!rect.width || !rect.height) return true;
        return Math.abs(rect.top + rect.height / 2 - center) <= 1.5;
      });
    }),
    statOffsets: Array.from(document.querySelectorAll('.m-top-pill')).map((pill) => {
      const box = pill.getBoundingClientRect();
      const center = box.top + box.height / 2;
      return Array.from(pill.children).map((child) => {
        const rect = child.getBoundingClientRect();
        if (!rect.width || !rect.height) return 0;
        return Number((rect.top + rect.height / 2 - center).toFixed(2));
      });
    }),
    compactRows: Array.from(document.querySelectorAll('.m-sign-slot')).every((slot) => slot.getBoundingClientRect().height <= 125),
    clearContained: Array.from(document.querySelectorAll('.m-sign-entry')).every((entry) => {
      const box = entry.getBoundingClientRect();
      const clear = entry.querySelector('.m-sign-remove').getBoundingClientRect();
      return clear.left >= box.left && clear.right <= box.right + 0.5 && clear.top >= box.top && clear.bottom <= box.bottom + 0.5;
    }),
    noHorizontalOverflow: document.documentElement.scrollWidth <= window.innerWidth + 1,
    nc: document.querySelectorAll('.m-nc').length,
  }))()`);
  check('初始只渲染已完成的签名与四个紧凑签字栏，不预占未签姓名',
    init.items > 0 && init.signs === 1 && init.groups === 4 && init.nextLeader && init.noPlaceholder && init.statAligned && init.compactRows && init.clearContained && init.noHorizontalOverflow && init.nc >= 2, init);

  const warning = await evaluate(`(async () => {
    const tip = document.createElement('div');
    tip.className = 'm-sw-tip';
    tip.style.width = '350px';
    tip.innerHTML = '<span class="m-icon" aria-hidden="true">!</span><button type="button" class="m-sw-tip-text" aria-expanded="false"><span>当前浏览器不支持 Service Worker，断网后可能无法从桌面重新打开本页。请使用 HTTPS 地址打开并刷新，或完成当前任务后立即导出回传文件。</span></button><button type="button" class="m-sw-tip-close">×</button>';
    document.querySelector('.m-main').prepend(tip);
    const text = tip.querySelector('.m-sw-tip-text span');
    const collapsedHeight = tip.getBoundingClientRect().height;
    const collapsedTruncated = text.scrollWidth > text.clientWidth;
    tip.classList.add('expanded');
    tip.querySelector('.m-sw-tip-text').setAttribute('aria-expanded', 'true');
    await new Promise((r) => requestAnimationFrame(r));
    const expandedHeight = tip.getBoundingClientRect().height;
    const expanded = getComputedStyle(text).whiteSpace === 'normal' && text.scrollWidth <= text.clientWidth + 1;
    tip.remove();
    return { collapsedHeight, expandedHeight, collapsedTruncated, expanded };
  })()`);
  check('黄色离线警告默认单行截断，展开后显示全文且高度按内容增长',
    warning.collapsedTruncated && warning.expanded && warning.expandedHeight > warning.collapsedHeight + 10,
    warning);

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
    const origImg = document.querySelector('.m-sign-preview[data-slot-role="leader"][data-slot-index="0"] img').getAttribute('src');
    document.querySelector('.m-sign-preview[data-slot-role="leader"][data-slot-index="0"]').click();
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
      enabled, origImg, leader: Array.isArray(rec.meta.signature_images.leader) ? rec.meta.signature_images.leader[0] : rec.meta.signature_images.leader, leaderNames: rec.meta.signatures.leader, baseline: rec.meta.signature_baseline,
      ncCount: rec.nc_records.length, photoJpeg: !!(withData && withData.photos_before[0].data.indexOf(${JSON.stringify(JPEG_PREFIX)}) === 0),
      hasSigImages: 'signature_images' in rec.meta,
    };
  })()`);
  const base = unchanged.baseline || {};
  const baseLeader = Array.isArray(base.leader) ? base.leader[0] : base.leader;
  check('未落笔点确认保存：导出签名仍是原图（未重编码）',
    unchanged.enabled && unchanged.leader === unchanged.origImg && unchanged.leaderNames === '李组长、王组长' && baseLeader === sha256(unchanged.leader) && base.auditee === '' && baseLeader !== '',
    { enabled: unchanged.enabled, sameAsOriginal: unchanged.leader === unchanged.origImg, baselineMatches: baseLeader === sha256(unchanged.leader) });
  check('导出回传 JSON 含新 NC、照片数据、多人签名与四个角色的基线',
    unchanged.ncCount === created.after && unchanged.photoJpeg && unchanged.hasSigImages && ['leader', 'deputy', 'members', 'auditee'].every((k) => k in base),
    { ncCount: unchanged.ncCount, photoJpeg: unchanged.photoJpeg, baselineRoles: Object.keys(base) });

  // 8) 两位组长分别落笔：第一位重签、第二位新签，互不覆盖
  const redrawn = await evaluate(`(async () => {
    const orig = URL.createObjectURL.bind(URL);
    URL.createObjectURL = (b) => { if (b && b.type === 'application/json') window.__lastBlob = b; return orig(b); };
    document.getElementById('finishBack').click();
    document.querySelector('.m-sign-preview[data-slot-role="leader"][data-slot-index="0"]').click();
    await new Promise((r) => setTimeout(r, 900));
    const cv = document.getElementById('sigCanvas');
    const rc = cv.getBoundingClientRect();
    const fire = (type, x, y) => cv.dispatchEvent(new PointerEvent(type, { bubbles: true, cancelable: true, pointerId: 1, pointerType: 'touch', clientX: rc.left + x, clientY: rc.top + y }));
    fire('pointerdown', 40, 80); fire('pointermove', 120, 40); fire('pointermove', 200, 95); fire('pointerup', 200, 95);
    await new Promise((r) => setTimeout(r, 150));
    const enabled = !document.getElementById('sigApply').disabled;
    document.getElementById('sigApply').click();
    await new Promise((r) => setTimeout(r, 500));
    document.querySelector('[data-add-role="leader"]').click();
    await new Promise((r) => setTimeout(r, 900));
    const cv2 = document.getElementById('sigCanvas');
    const rc2 = cv2.getBoundingClientRect();
    const fire2 = (type, x, y) => cv2.dispatchEvent(new PointerEvent(type, { bubbles: true, cancelable: true, pointerId: 2, pointerType: 'touch', clientX: rc2.left + x, clientY: rc2.top + y }));
    fire2('pointerdown', 55, 95); fire2('pointermove', 145, 35); fire2('pointermove', 225, 105); fire2('pointerup', 225, 105);
    await new Promise((r) => setTimeout(r, 150));
    const enabled2 = !document.getElementById('sigApply').disabled;
    document.getElementById('sigApply').click();
    await new Promise((r) => setTimeout(r, 500));
    const entryBoxes = Array.from(document.querySelectorAll('.m-sign-entry')).map((el) => el.getBoundingClientRect());
    const horizontalOrder = entryBoxes.length === 2
      && Math.abs(entryBoxes[0].top - entryBoxes[1].top) <= 1
      && entryBoxes[0].left < entryBoxes[1].left;
    document.getElementById('btnFinish').click();
    await new Promise((r) => setTimeout(r, 400));
    document.getElementById('btnExportReturn').click();
    await new Promise((r) => setTimeout(r, 600));
    const rec = JSON.parse(await window.__lastBlob.text());
    return {
      enabled: enabled && enabled2,
      leaders: rec.meta.signature_images.leader,
      leaderNames: rec.meta.signatures.leader,
      baseLeader: Array.isArray(rec.meta.signature_baseline.leader) ? rec.meta.signature_baseline.leader[0] : rec.meta.signature_baseline.leader,
      horizontalOrder,
    };
  })()`);
  check('两位组长独立签字并导出：一张重签、一张新签，姓名顺序保持不变',
    redrawn.enabled && redrawn.horizontalOrder && redrawn.leaderNames === '李组长、王组长' && redrawn.leaders.length === 2 && redrawn.leaders.every((x) => x.indexOf(PNG_PREFIX) === 0) && sha256(redrawn.leaders[0]) !== redrawn.baseLeader && sha256(redrawn.leaders[1]) !== '',
    { enabled: redrawn.enabled, horizontalOrder: redrawn.horizontalOrder, count: redrawn.leaders && redrawn.leaders.length, firstDiffers: redrawn.leaders && sha256(redrawn.leaders[0]) !== redrawn.baseLeader, secondSigned: redrawn.leaders && sha256(redrawn.leaders[1]) !== '' });

  // 9) 竖屏落笔后旋转为横屏：画布重排为宽幅，已落笔内容仍可保存。
  const landscape = await evaluate(`(async () => {
    document.getElementById('finishBack').click();
    document.querySelector('.m-sign-preview[data-slot-role="leader"][data-slot-index="0"]').click();
    await new Promise((r) => setTimeout(r, 900));
    const cv = document.getElementById('sigCanvas');
    const rc = cv.getBoundingClientRect();
    const fire = (type, x, y) => cv.dispatchEvent(new PointerEvent(type, { bubbles: true, cancelable: true, pointerId: 9, pointerType: 'touch', clientX: rc.left + x, clientY: rc.top + y }));
    fire('pointerdown', 45, 75); fire('pointermove', 130, 35); fire('pointerup', 130, 35);
    return { ready: !document.getElementById('sigApply').disabled };
  })()`);
  await send('Emulation.setDeviceMetricsOverride', {
    width: 844, height: 390, deviceScaleFactor: 1, mobile: true,
    screenOrientation: { type: 'landscapePrimary', angle: 90 },
  }, sid);
  await sleep(600);
  const landscapeLayout = await evaluate(`(() => {
    const canvas = document.getElementById('sigCanvas').getBoundingClientRect();
    const actions = document.querySelector('.m-sig-actions').getBoundingClientRect();
    return {
      ready: !document.getElementById('sigApply').disabled,
      width: canvas.width, height: canvas.height,
      separated: canvas.right <= actions.left + 0.5,
      actionsVisible: actions.width > 0 && actions.height > 0 && actions.bottom <= window.innerHeight + 1,
      noHorizontalOverflow: document.documentElement.scrollWidth <= window.innerWidth + 1,
    };
  })()`);
  check('竖屏落笔后旋转横屏：画布保持签名并按横屏重排',
    landscape.ready && landscapeLayout.ready && landscapeLayout.width > landscapeLayout.height && landscapeLayout.separated && landscapeLayout.actionsVisible && landscapeLayout.noHorizontalOverflow,
    { beforeRotate: landscape, afterRotate: landscapeLayout });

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
