// 零依赖前端语法门禁：检查独立 JS 文件与单文件 HTML 模板中的内联脚本（不执行代码）。
import fs from 'node:fs';
import path from 'node:path';
import vm from 'node:vm';
import { spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const errors = [];
let checked = 0;

function checkScript(code, filename) {
  try {
    new vm.Script(code, { filename });
    checked += 1;
  } catch (err) {
    errors.push(`${filename}: ${err.message}`);
  }
}

function walk(dir, filter) {
  const out = [];
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) out.push(...walk(full, filter));
    else if (filter(full)) out.push(full);
  }
  return out;
}

for (const relDir of ['static/js', 'static/mobile']) {
  for (const file of walk(path.join(ROOT, relDir), (f) => f.endsWith('.js'))) {
    checkScript(fs.readFileSync(file, 'utf8'), path.relative(ROOT, file));
  }
}
for (const rel of ['templates/offline_task_template.html', 'templates/rectify_template.html']) {
  const html = fs.readFileSync(path.join(ROOT, rel), 'utf8');
  const re = /<script(?![^>]*\bsrc=)[^>]*>([\s\S]*?)<\/script>/gi;
  let m;
  let index = 0;
  while ((m = re.exec(html)) !== null) {
    index += 1;
    if (String(m[0]).includes('application/json')) continue;
    checkScript(m[1], `${rel}#inline-script-${index}`);
  }
}
for (const rel of ['tests/test_p0_mobile_js.mjs', 'tests/test_p1_frontend_js.mjs', 'tests/offline_page_browser.mjs']) {
  const file = path.join(ROOT, rel);
  if (!fs.existsSync(file)) continue;
  const res = spawnSync(process.execPath, ['--check', file], { encoding: 'utf8' });
  if (res.status !== 0) errors.push(`${rel}: ${(res.stderr || '').trim().split('\n')[0]}`);
  else checked += 1;
}

if (errors.length) {
  console.error(`JS syntax check failed (${errors.length}):\n` + errors.join('\n'));
  process.exit(1);
}
console.log(`JS syntax OK: ${checked} script blocks/files checked`);
