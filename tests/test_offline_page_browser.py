# -*- coding: utf-8 -*-
"""离线检查任务单文件（templates/offline_task_template.html）的真实浏览器冒烟测试。

逻辑在 tests/offline_page_browser.mjs：用 Node 内置模块驱动本机 Chrome / Edge 无头模式，
不引入任何第三方依赖。本机没有 Node 或 Chromium 浏览器时自动跳过。
"""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

from conftest import build_sample_record
from services.domain import normalize_record
from services.offline_task import render_offline_task_html


def test_offline_page_script_in_real_browser(sample_template, storage, sample_photo_bytes, signature_data_url, tmp_path):
    node = shutil.which("node")
    if not node:
        pytest.skip("未安装 Node.js，跳过离线页浏览器测试")

    # 第一个检查项设为 20 分制并已有 15 分：页面会显示数字输入框，用来验证改分后卡片标题同步刷新
    rec = build_sample_record(sample_template, storage, sample_photo_bytes, signature_data_url)
    rec["checklist_items"][0]["max_score"] = 20
    rec["checklist_items"][0]["score"] = 15
    # 组长已签李组长，王组长是已录姓名但未手写的待签位（规范签字人记录 meta.signers）
    rec["meta"]["signers"]["leader"].append({"id": "sg-test-wang", "name": "王组长", "image": ""})
    rec = normalize_record(rec)
    storage.save_record(rec)

    page = tmp_path / "offline_task.html"
    page.write_text(render_offline_task_html(rec, storage), encoding="utf-8")
    script = Path(__file__).with_name("offline_page_browser.mjs")

    proc = subprocess.run(
        [node, str(script), str(page)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=150,
    )
    if proc.returncode == 2:
        pytest.skip(proc.stdout.strip() or "未找到 Chrome / Edge，跳过离线页浏览器测试")
    assert proc.returncode == 0, "离线页浏览器测试失败：\n" + proc.stdout + "\n" + proc.stderr
