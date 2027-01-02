# -*- coding: utf-8 -*-
"""P2 工程化回归：共享核心注入、质量门禁脚本、依赖锁定与前端工具链。"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

from services.domain import create_record_from_template, normalize_template
from services.offline_task import AUDIT_CORE_PATH, render_offline_task_html
from services.storage import Storage

ROOT = Path(__file__).resolve().parent.parent


def _minimal_record() -> dict:
    tpl = normalize_template(
        {
            "name": "P2最小模板",
            "template_name": "P2最小模板",
            "items": [{"item_no": 1, "max_score": 5, "sub_items": [{"text": "问题一"}]}],
        },
        "tpl_p2_minimal",
    )
    return create_record_from_template(tpl, "GCJL-2026-901", today="2026-01-02")


def test_offline_task_embeds_shared_audit_core(tmp_path):
    assert AUDIT_CORE_PATH.is_file()
    html = render_offline_task_html(_minimal_record(), Storage(tmp_path / "data"))
    assert "SiteAuditCore" in html
    assert "/*__AUDIT_CORE_JS__*/" not in html
    assert "function nextNcId() { return CORE.nextNcId(" in html
    # 离线单文件必须保持自包含：不引用外部 audit-core.js 路径
    assert '<script src="/static/js/audit-core.js"' not in html


def _write_junit(path: Path, tests: int, failures: int, errors: int, skipped: int) -> None:
    path.write_text(
        f'<?xml version="1.0" encoding="utf-8"?><testsuites><testsuite name="pytest" tests="{tests}" '
        f'failures="{failures}" errors="{errors}" skipped="{skipped}"/></testsuites>',
        encoding="utf-8",
    )


def test_ci_result_gate_detects_pass_drop_and_skip_growth(tmp_path):
    script = ROOT / "scripts" / "check_test_results.py"
    xml = tmp_path / "result.xml"
    _write_junit(xml, tests=10, failures=0, errors=0, skipped=2)
    # 复现 GitHub Actions windows-latest 的 cp1252 控制台：脚本运行时输出必须编码安全。
    env = dict(os.environ, PYTHONIOENCODING="cp1252")
    def run_gate(min_passed: str, max_skipped: str):
        return subprocess.run(
            [sys.executable, str(script), str(xml), "--min-passed", min_passed, "--max-skipped", max_skipped],
            capture_output=True, text=True, encoding="utf-8", env=env,
        )
    ok = run_gate("8", "2")
    assert ok.returncode == 0 and "[OK]" in ok.stdout and "UnicodeEncodeError" not in (ok.stderr or "")
    drop = run_gate("9", "2")
    assert drop.returncode == 1 and "below baseline" in drop.stdout and "UnicodeEncodeError" not in (drop.stderr or "")
    skipped = run_gate("8", "1")
    assert skipped.returncode == 1 and "exceeds baseline" in skipped.stdout
    _write_junit(xml, tests=10, failures=1, errors=0, skipped=2)
    failed = run_gate("7", "2")
    assert failed.returncode == 1 and "failing or errored" in failed.stdout


def test_dependencies_are_pinned_and_lock_is_complete():
    req_lines = [line.strip() for line in (ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines() if line.strip() and not line.startswith("#")]
    assert req_lines and all("==" in line for line in req_lines), "requirements.txt 应全部精确锁定直接依赖"
    assert all(">=" not in line and "<" not in line for line in req_lines)
    dev_lines = [line.strip() for line in (ROOT / "requirements-dev.txt").read_text(encoding="utf-8").splitlines() if line.strip() and not line.startswith("#") and not line.startswith("-r")]
    assert any(line.startswith("ruff==") for line in dev_lines) and all("==" in line for line in dev_lines)
    lock = (ROOT / "requirements.lock.txt").read_text(encoding="utf-8")
    lock_pkgs = {}
    for line in lock.splitlines():
        if "==" in line and not line.startswith("#"):
            name, version = line.split("==", 1)
            lock_pkgs[name.lower()] = version.split(";")[0].strip()
    for required in ("fastapi", "uvicorn", "pydantic", "pillow", "openpyxl", "python-docx", "pdfplumber", "reportlab", "rapidocr-onnxruntime", "pytest", "ruff"):
        assert required in lock_pkgs, f"lock 缺少 {required}"
    assert all(re.fullmatch(r"[0-9][A-Za-z0-9.]*", v) for v in lock_pkgs.values())


def test_frontend_tooling_and_ci_configs_exist_and_node_harness_passes():
    pkg = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))
    assert {"lint:js", "check:js", "test:js", "verify"} <= set(pkg["scripts"])
    assert (ROOT / "eslint.config.mjs").is_file()
    assert (ROOT / "pyproject.toml").is_file()
    assert (ROOT / ".github" / "workflows" / "ci.yml").is_file()
    assert (ROOT / "package-lock.json").is_file()
    node = shutil.which("node")
    if not node:
        return
    proc = subprocess.run([node, str(ROOT / "tests" / "test_p2_audit_core.mjs")], cwd=str(ROOT), capture_output=True, text=True, timeout=60, encoding="utf-8", errors="replace")
    assert proc.returncode == 0, (proc.stdout or "") + (proc.stderr or "")
    assert "PASS test_p2_audit_core" in proc.stdout
