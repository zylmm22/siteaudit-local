# -*- coding: utf-8 -*-
"""P0 安全与数据丢失回归测试。

覆盖：照片路径越界/任意文件读取、签名 data URL 注入、回执签名真实图片校验、
Origin/CORS/DNS Rebinding 边界、手机回传签字基线刷新、照片并集/墓碑、NC 编号碰撞。
"""
from __future__ import annotations

import base64
import copy
import shutil
import subprocess
from io import BytesIO
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

from services.auth import is_loopback_host, is_local_hostname
from services.domain import canonical_signers, create_record_from_template, normalize_record, normalize_template
from services.errors import ValidationError
from services.mobile_sync import _merge_into_existing, sync_mobile_form, sync_result_payload, with_signature_baseline
from services.offline_task import render_offline_task_html
from services.receipts import _validate_signature
from services.storage import Storage, is_safe_image_data_url, validate_signature_data_url


def _template() -> dict:
    return normalize_template(
        {
            "name": "P0回归检查表",
            "template_name": "P0回归检查表",
            "items": [
                {"item_no": 1, "max_score": 5, "sub_items": [{"text": "问题一"}]},
                {"item_no": 2, "max_score": 5, "sub_items": [{"text": "问题二"}]},
            ],
        },
        "tpl_p0_regression",
    )


def _record(template: dict | None = None) -> dict:
    return create_record_from_template(template or _template(), "GCJL-2026-001", today="2026-01-02")


def _sig(tag: bytes) -> str:
    return "data:" + "image/png;base64," + base64.b64encode(tag).decode("ascii")


def _valid_png_data_url() -> str:
    im = Image.new("RGBA", (180, 60), (255, 255, 255, 0))
    draw = ImageDraw.Draw(im)
    draw.line((10, 45, 60, 15, 110, 45, 170, 20), fill=(15, 35, 80, 255), width=4)
    buf = BytesIO()
    im.save(buf, "PNG")
    return "data:" + "image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")


def _photo(pid: str) -> dict:
    return {"id": pid, "filename": f"{pid}.jpg", "mime": "image/jpeg", "path": f"images/GCJL-2026-001/{pid}.jpg", "caption": ""}


def _jpeg_bytes() -> bytes:
    im = Image.new("RGB", (48, 36), (70, 110, 150))
    buf = BytesIO()
    im.save(buf, "JPEG")
    return buf.getvalue()


# --------------------------------------------------------------------------- 1. 任意文件读取
def test_photo_path_is_confined_to_images_directory(tmp_path):
    storage = Storage(tmp_path / "data")
    (storage.root / "auth_token.txt").write_text("SECRET-TOKEN", encoding="utf-8")
    (storage.root / "certs").mkdir(parents=True, exist_ok=True)
    (storage.root / "certs" / "ca-key.pem").write_text("PRIVATE-KEY", encoding="utf-8")

    bad_paths = [
        "auth_token.txt",
        "certs/ca-key.pem",
        "images/../auth_token.txt",
        "images/GCJL-2026-001/../../certs/ca-key.pem",
        "/etc/passwd",
        "C:/Windows/win.ini",
        "images//x.jpg",
        "images/./x.jpg",
        "other/x.jpg",
        "",
    ]
    for bad in bad_paths:
        with pytest.raises(ValidationError):
            storage.resolve_photo_path({"path": bad})

    im = Image.new("RGB", (40, 30), (10, 20, 30))
    buf = BytesIO()
    im.save(buf, "JPEG")
    saved = storage.save_image("GCJL-2026-001", buf.getvalue(), "ok.jpg")
    resolved = storage.resolve_photo_path(saved)
    assert resolved.is_file() and storage.images_dir.resolve() in resolved.parents


def test_api_rejects_photo_path_exfiltration(client):
    storage: Storage = client.app.state.storage
    storage.save_template(_template())
    token = client.app.state.auth_token
    created = client.post("/api/records", json={"template_id": "tpl_p0_regression"})
    assert created.status_code == 200
    rec = created.json()
    rid = rec["meta"]["record_id"]

    rec["checklist_items"][0]["photos"] = [
        {"id": "ph_probe", "filename": "x.jpg", "mime": "image/jpeg", "path": "auth_token.txt"}
    ]
    updated = client.put(f"/api/records/{rid}", json=rec)
    assert updated.status_code == 200
    # 非法路径在规范化阶段即被丢弃，不会进入记录，更不会在导出时被读取
    assert updated.json()["checklist_items"][0]["photos"] == []

    exported = client.get(f"/api/records/{rid}/export/json")
    assert exported.status_code == 200
    assert token not in exported.text
    assert "ph_probe" not in exported.text

    # 即使绕过规范化直接把越界路径交给导出层，_embed_photos 也只会跳过，不会读取 data/ 根目录文件
    raw = {"checklist_items": [{"photos": [{"id": "ph_raw", "path": "auth_token.txt"}]}]}
    from services.archive import export_json_bytes

    dumped = export_json_bytes(raw, storage).decode("utf-8")
    assert token not in dumped
    assert "data" not in raw["checklist_items"][0]["photos"][0]


# --------------------------------------------------------------------------- 2. 签名 data URL / 回执校验 / 离线模板 XSS
def test_signature_data_url_blocks_attribute_injection_and_offline_xss(tmp_path):
    malicious = "data:" + 'image/png;base64,QUJD" onerror="window.P0XSSMARKER=1'
    assert is_safe_image_data_url(_valid_png_data_url())
    assert not is_safe_image_data_url(malicious)
    assert not is_safe_image_data_url("data:" + "image/svg+xml;base64,PHN2Zz4=")

    signers = canonical_signers({"signers": {"leader": [{"id": "sg1", "name": "王五", "image": malicious}]}})
    assert signers["leader"] == [{"id": "sg1", "name": "王五", "image": ""}]

    rec = _record()
    rec["meta"]["signers"] = {"leader": [{"id": "sg1", "name": "王五", "image": malicious}]}
    rec["meta"]["signatures"] = {"leader": "王五"}
    rec["meta"]["signature_images"] = {"leader": malicious}
    rec = normalize_record(rec)
    html = render_offline_task_html(rec, Storage(tmp_path / "data"))
    assert "P0XSSMARKER" not in html
    # 模板本身必须继续对签字/照片动态属性转义
    template = Path(__file__).resolve().parent.parent.joinpath("templates", "offline_task_template.html").read_text(encoding="utf-8")
    assert "esc(entry.image)" in template
    assert "esc(src)" in template
    assert "cleanupStaleCopies" not in template


def test_receipt_signature_requires_real_raster_image():
    _validate_signature("王工")
    _validate_signature("")
    _validate_signature(_valid_png_data_url())

    fake_png = "data:" + "image/png;base64," + base64.b64encode(b"not an image").decode("ascii")
    with pytest.raises(ValidationError):
        _validate_signature(fake_png)
    svg = "data:" + "image/svg+xml;base64," + base64.b64encode(b"<svg onload=alert(1)>").decode("ascii")
    with pytest.raises(ValidationError):
        _validate_signature(svg)
    with pytest.raises(ValidationError):
        validate_signature_data_url("data:" + 'image/png;base64,QUJD" onerror="x')


# --------------------------------------------------------------------------- 3. Origin / CORS / Rebinding
def test_rebinding_host_requires_token(client):
    assert is_loopback_host("") is False
    assert is_loopback_host("testclient") is True
    assert is_local_hostname("127.0.0.1") and is_local_hostname("192.168.1.20")
    # 自定义主机名（含 .local / 单标签）不再自动免令牌，必须携带访问令牌
    assert not is_local_hostname("my-pc.local")
    assert not is_local_hostname("rebind.attacker.example")

    headers = {"Host": "rebind.attacker.example:8000", "Origin": "http://rebind.attacker.example:8000"}
    r = client.get("/api/records", headers=headers)
    assert r.status_code == 401 and r.json()["code"] == "unauthorized"
    # 即使 Host 是自定义内部域名，只要携带正确令牌（二维码/手动配置）仍可使用
    r_ok = client.get("/api/records", headers={**headers, "X-SiteAudit-Token": client.app.state.auth_token})
    assert r_ok.status_code == 200


def test_cross_host_origin_forbidden_and_same_host_service_ports_allowed(client):
    app = client.app
    token = app.state.auth_token

    async def lan_app(scope, receive, send):
        if scope["type"] == "http":
            scope = dict(scope)
            scope["client"] = ("192.168.1.77", 54321)
        await app(scope, receive, send)

    lan = TestClient(lan_app)
    host = "192.168.1.20:8443"
    origin = "http://192.168.1.20:8000"
    # 同主机 HTTP→HTTPS 跨端口：无令牌 401，带令牌 200 且只回显该确切来源
    r_no_token = lan.get("/api/records", headers={"Host": host, "Origin": origin})
    assert r_no_token.status_code == 401
    r_ok = lan.get("/api/records", headers={"Host": host, "Origin": origin, "X-SiteAudit-Token": token})
    assert r_ok.status_code == 200 and r_ok.headers.get("access-control-allow-origin") == origin
    # 其他主机来源、同主机非服务端口来源一律 403
    assert lan.get("/api/records", headers={"Host": host, "Origin": "http://192.168.1.21:8000", "X-SiteAudit-Token": token}).status_code == 403
    assert lan.get("/api/records", headers={"Host": host, "Origin": "http://192.168.1.20:9999", "X-SiteAudit-Token": token}).status_code == 403
    # 预检只对允许的来源返回 204，且只允许 GET/POST/OPTIONS
    pre = lan.options(
        "/api/mobile/task/GCJL-2026-001",
        headers={
            "Host": host,
            "Origin": origin,
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "x-siteaudit-token",
        },
    )
    assert pre.status_code == 204
    assert pre.headers.get("access-control-allow-origin") == origin
    assert "x-siteaudit-token" in pre.headers.get("access-control-allow-headers", "").lower()
    bad_pre = lan.options(
        "/api/mobile/task/GCJL-2026-001",
        headers={"Host": host, "Origin": "https://evil.example", "Access-Control-Request-Method": "GET"},
    )
    assert bad_pre.status_code == 403


# --------------------------------------------------------------------------- 4. 手机同步数据丢失链路
def test_signer_baseline_refresh_enables_second_resign(tmp_path):
    storage = Storage(tmp_path / "data")
    rec = _record()
    rec["meta"]["signers"] = {"leader": [{"id": "sg1", "name": "", "image": _sig(b"A")}]}
    rec = normalize_record(rec)
    storage.save_record(rec)

    task = with_signature_baseline(rec)
    first = copy.deepcopy(task)
    first["meta"]["signers"]["leader"][0]["image"] = _sig(b"B")
    saved1, action1 = sync_mobile_form(first, [], storage)
    assert saved1["meta"]["signers"]["leader"][0]["image"] == _sig(b"B")
    payload = sync_result_payload(saved1, action1)
    assert payload["record"]["meta"]["signature_manifest"]["leader"][0]["fp"] != task["meta"]["signature_manifest"]["leader"][0]["fp"]

    # 模拟手机端收到响应后刷新 signers / manifest / baseline，再进行第二次重签
    second = copy.deepcopy(first)
    second["meta"]["signers"] = copy.deepcopy(payload["record"]["meta"]["signers"])
    second["meta"]["signature_manifest"] = copy.deepcopy(payload["record"]["meta"]["signature_manifest"])
    second["meta"]["signature_baseline"] = copy.deepcopy(payload["record"]["meta"]["signature_baseline"])
    second["meta"]["signers"]["leader"][0]["image"] = _sig(b"C")
    saved2, _ = sync_mobile_form(second, [], storage)
    assert saved2["meta"]["signers"]["leader"][0]["image"] == _sig(b"C")


def test_photo_merge_preserves_pc_additions_and_honors_explicit_tombstones(tmp_path):
    storage = Storage(tmp_path / "data")
    rid = "GCJL-2026-001"
    p1, p2, p3 = _photo("p1"), _photo("p2"), _photo("p3")
    q1, q2, q3 = _photo("q1"), _photo("q2"), _photo("q3")

    existing_raw = _record()
    existing_raw["nc_records"] = [
        {
            "nc_id": "NC-2026-001-01", "linked_item_no": 1, "linked_sub_id": "1-1", "description": "PC 描述",
            "photos_before": [p1, p2],
            "rectification": {"measures": "已整改", "finish_date": "2026-01-03", "photos_after": [], "resp_sign": ""},
            "review": {"decision": "pending", "comment": "", "close_date": ""},
        }
    ]
    existing_raw["prev_unclosed_ncs"] = [
        {
            "nc_id": "PREV-01", "source_record_id": "GCJL-2025-001", "linked_item_no": 1, "linked_sub_id": "1-1",
            "description": "上期项", "photos_before": [], "rectification": {}, "review": {"decision": "pending"},
            "onsite_review": {"result": "open", "note": "PC备注", "checked_at": "", "photos": [q1, q2]},
        }
    ]
    existing = normalize_record(existing_raw, today="2026-01-03")

    work_raw = _record()
    work_raw["nc_records"] = [
        {
            "nc_id": "NC-2026-001-01", "linked_item_no": 1, "linked_sub_id": "1-1", "description": "手机描述",
            "photos_before": [p1, p3], "rectification": {}, "review": {"decision": "pending"},
        }
    ]
    work_raw["prev_unclosed_ncs"] = [
        {
            "nc_id": "PREV-01", "source_record_id": "GCJL-2025-001", "linked_item_no": 1, "linked_sub_id": "1-1",
            "description": "上期项", "photos_before": [], "rectification": {}, "review": {"decision": "pending"},
            "onsite_review": {"result": "closed", "note": "手机复查", "checked_at": "2026-01-02", "photos": [q1, q3]},
        }
    ]
    work = normalize_record(work_raw, today="2026-01-03")

    merged = _merge_into_existing(
        existing, work, storage, rid, lookup=lambda _c: _jpeg_bytes(), removed_photo_ids={"p1", "q1"}
    )
    nc = next(n for n in merged["nc_records"] if n["nc_id"] == "NC-2026-001-01")
    assert [p["id"] for p in nc["photos_before"]] == ["p2", "p3"]  # 显式删 p1；PC 后补 p2 保留；手机新增 p3 追加
    assert nc["rectification"]["measures"] == "已整改" and nc["description"] == "手机描述"
    prev = next(p for p in merged["prev_unclosed_ncs"] if p["nc_id"] == "PREV-01")
    assert [p["id"] for p in prev["onsite_review"]["photos"]] == ["q2", "q3"]
    assert prev["onsite_review"]["result"] == "closed"


def test_nc_id_collision_does_not_rebind_pc_card(tmp_path):
    storage = Storage(tmp_path / "data")
    rid = "GCJL-2026-001"

    existing_raw = _record()
    existing_raw["checklist_items"][1]["sub_items"][0]["status"] = "fail"
    existing_raw["nc_records"] = [
        {
            "nc_id": "NC-2026-001-02", "linked_item_no": 2, "linked_sub_id": "2-1", "severity": "严重",
            "description": "PC 为第 2 项新建", "photos_before": [],
            "rectification": {"measures": "PC 已整改", "finish_date": "2026-01-03", "photos_after": [], "resp_sign": ""},
            "review": {"decision": "accepted", "comment": "PC 已评审", "close_date": "2026-01-03"},
        }
    ]
    existing = normalize_record(existing_raw, today="2026-01-03")

    work_raw = _record()
    work_raw["checklist_items"][0]["sub_items"][0]["status"] = "fail"
    work_raw["nc_records"] = [
        {
            "nc_id": "NC-2026-001-02", "linked_item_no": 1, "linked_sub_id": "1-1", "severity": "一般",
            "description": "手机为第 1 项离线新建", "photos_before": [],
            "rectification": {"measures": "", "finish_date": "", "photos_after": [], "resp_sign": ""},
            "review": {"decision": "pending", "comment": "", "close_date": ""},
        }
    ]
    work = normalize_record(work_raw, today="2026-01-03")

    merged = normalize_record(_merge_into_existing(existing, work, storage, rid, lookup=lambda _c: None), today="2026-01-03")
    by_desc = {n["description"]: n for n in merged["nc_records"]}
    assert set(by_desc) == {"PC 为第 2 项新建", "手机为第 1 项离线新建"}
    pc_card = by_desc["PC 为第 2 项新建"]
    mobile_card = by_desc["手机为第 1 项离线新建"]
    assert pc_card["nc_id"] == "NC-2026-001-02"
    assert (pc_card["linked_item_no"], pc_card["linked_sub_id"]) == (2, "2-1")
    assert pc_card["rectification"]["measures"] == "PC 已整改" and pc_card["review"]["decision"] == "accepted"
    assert mobile_card["nc_id"] != pc_card["nc_id"]
    assert (mobile_card["linked_item_no"], mobile_card["linked_sub_id"]) == (1, "1-1")


# --------------------------------------------------------------------------- 5. 移动端 JS 回归（Node）
def test_mobile_js_p0_harness():
    node = shutil.which("node")
    if not node:
        pytest.skip("未安装 Node.js，跳过移动端纯 JS 回归")
    root = Path(__file__).resolve().parent.parent
    proc = subprocess.run(
        [node, str(root / "tests" / "test_p0_mobile_js.mjs")],
        cwd=str(root),
        capture_output=True,
        text=True,
        timeout=60,
        encoding="utf-8",
        errors="replace",
    )
    assert proc.returncode == 0, (proc.stdout or "") + (proc.stderr or "")
    assert "PASS test_p0_mobile_js" in proc.stdout
