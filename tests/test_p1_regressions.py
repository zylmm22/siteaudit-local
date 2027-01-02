# -*- coding: utf-8 -*-
"""P1 回归测试：闭环状态机、回执保护、真实 Excel 解析、Word 签名、签字人兼容、模板冲突、AI 缓存、解析预算与导出超时。"""
from __future__ import annotations

import base64
import copy
import json
import shutil
import subprocess
import time
import zipfile
from io import BytesIO
from pathlib import Path

import pytest
from docx import Document
from openpyxl import Workbook

from services import ai_service
from services.docx_exporter import render_docx
from services.domain import canonical_signers, create_record_from_template, normalize_record, normalize_template
from services.errors import ExportError, ParseError, ValidationError
from services.parsers import parse_template_file
from services.receipts import RECEIPT_FORMAT, merge_receipts
from services.storage import Storage


def _template_payload() -> dict:
    return {
        "name": "P1回归检查表",
        "template_name": "P1回归检查表",
        "items": [
            {"item_no": 1, "max_score": 5, "sub_items": [{"text": "问题一"}]},
            {"item_no": 2, "max_score": 5, "sub_items": [{"text": "问题二"}]},
        ],
    }


def _template() -> dict:
    return normalize_template(_template_payload(), "tpl_p1_regression")


def _record(template: dict | None = None) -> dict:
    return create_record_from_template(template or _template(), "GCJL-2026-001", today="2026-01-02")


def _sig(tag: bytes) -> str:
    return "data:" + "image/png;base64," + base64.b64encode(tag).decode("ascii")


# --------------------------------------------------------------------------- 1. 闭环状态机
def test_closed_status_requires_all_nc_accepted(client):
    rec = _record()
    rec["checklist_items"][0]["sub_items"][0]["status"] = "fail"
    rec = normalize_record(rec)
    assert rec["nc_records"][0]["review"]["decision"] == "pending"
    rec["meta"]["status"] = "closed"
    with pytest.raises(ValidationError) as exc:
        normalize_record(rec)
    assert exc.value.code == "closed_requires_all_accepted"

    rec["nc_records"][0]["review"].update({"decision": "accepted", "close_date": "2026-01-03"})
    closed = normalize_record(rec, today="2026-01-03")
    assert closed["meta"]["status"] == "closed"

    # API 同样拒绝 closed + 待评审并存；全部接受后允许 closed；重开为 completed + rejected 合法
    storage: Storage = client.app.state.storage
    storage.save_template(_template())
    created = client.post("/api/records", json={"template_id": "tpl_p1_regression"}).json()
    rid = created["meta"]["record_id"]
    created["checklist_items"][0]["sub_items"][0]["status"] = "fail"
    created = normalize_record(created)
    created["meta"]["status"] = "closed"
    bad = client.put(f"/api/records/{rid}", json=created)
    assert bad.status_code == 422 and "接受关闭" in bad.json()["detail"]
    created["nc_records"][0]["review"].update({"decision": "accepted", "close_date": "2026-01-03"})
    ok = client.put(f"/api/records/{rid}", json=created)
    assert ok.status_code == 200 and ok.json()["meta"]["status"] == "closed"
    reopened = ok.json()
    reopened["meta"]["status"] = "completed"
    reopened["nc_records"][0]["review"].update({"decision": "rejected", "close_date": ""})
    reopened_res = client.put(f"/api/records/{rid}", json=reopened)
    assert reopened_res.status_code == 200 and reopened_res.json()["meta"]["status"] == "completed"


# --------------------------------------------------------------------------- 2. 回执保护
def _receipt(record_id: str, entries: list[dict]) -> bytes:
    return json.dumps(
        {
            "format": RECEIPT_FORMAT,
            "schema_version": "1.0",
            "record_id": record_id,
            "exported_at": "2026-01-04T10:00:00+08:00",
            "exported_by": "责任部门",
            "scope": "filled",
            "rectifications": entries,
        },
        ensure_ascii=False,
    ).encode("utf-8")


def test_receipt_cannot_overwrite_accepted_nc_or_closed_record(tmp_path):
    storage = Storage(tmp_path / "data")
    rid = "GCJL-2026-001"
    rec = _record()
    for idx in (0, 1):
        rec["checklist_items"][idx]["sub_items"][0]["status"] = "fail"
    rec = normalize_record(rec, today="2026-01-03")
    ncs = rec["nc_records"]
    ncs[0]["review"].update({"decision": "accepted", "close_date": "2026-01-03"})
    ncs[0]["rectification"]["measures"] = "已接受关闭的原始整改证据"
    ncs[1]["rectification"]["measures"] = ""
    rec = normalize_record(rec, today="2026-01-03")
    storage.save_record(rec)
    receipt = _receipt(
        rid,
        [
            {"nc_id": ncs[0]["nc_id"], "measures": "迟到回执企图覆盖已关闭项", "finish_date": "2026-01-04", "photos_after": [], "resp_sign": ""},
            {"nc_id": ncs[1]["nc_id"], "measures": "待评审项的正常整改", "finish_date": "2026-01-04", "photos_after": [], "resp_sign": ""},
        ],
    )
    res = merge_receipts(storage, rid, [("late.json", receipt)])
    assert res["applied_nc_ids"] == [ncs[1]["nc_id"]]
    assert res["files"][0]["skipped_locked"] == [ncs[0]["nc_id"]]
    saved = storage.get_record(rid)
    assert saved["nc_records"][0]["rectification"]["measures"] == "已接受关闭的原始整改证据"
    assert saved["nc_records"][1]["rectification"]["measures"] == "待评审项的正常整改"

    # 全部接受并归档后，任何回执都不得再改写
    saved["nc_records"][1]["review"].update({"decision": "accepted", "close_date": "2026-01-04"})
    saved["meta"]["status"] = "closed"
    saved = normalize_record(saved, today="2026-01-04")
    storage.save_record(saved)
    receipt2 = _receipt(
        rid,
        [{"nc_id": ncs[1]["nc_id"], "measures": "归档后的重放回执", "finish_date": "2026-01-05", "photos_after": [], "resp_sign": ""}],
    )
    with pytest.raises(ValidationError) as exc:
        merge_receipts(storage, rid, [("replay.json", receipt2)])
    assert exc.value.code == "record_closed"
    assert storage.get_record(rid)["nc_records"][1]["rectification"]["measures"] == "待评审项的正常整改"


# --------------------------------------------------------------------------- 3. 真实版式 Excel 解析
def _real_style_workbook() -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "供应商自评表"
    ws["A1"] = "供方调查表（通用）"
    ws["B4"] = "评分标准:"
    for i, text in enumerate(
        ["0=无相应计划，无相关意愿", "1=有计划，尚无行动", "2=实施初级阶段", "3=大部分实施", "4=完全实施，表现持续一致", "N/A=此问题不适用"]
    ):
        ws.cell(row=5 + i, column=3, value=text)
    ws["B12"] = "技术部分"
    ws["B13"] = "A.技术与标准管理"
    ws["C13"] = "评分"
    ws["D13"] = "简单描述并准备实物或文件审核时查看"
    for r, no, txt in [
        (14, 1, "公司是否配备了满足产品技术要求的专职研发、工艺工程师及技术团队？"),
        (15, 2, "是否有收集、识别并更新标准或客户技术规范的管理机制？"),
    ]:
        ws.cell(row=r, column=1, value=no)
        ws.cell(row=r, column=2, value=txt)
    ws["B17"] = "自评分："
    ws["C17"] = 97.35
    ws["B19"] = "评分规则表"
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_real_style_excel_scale_and_footer_are_not_parsed_as_items():
    parsed = parse_template_file("供方调查表（通用）.xlsx", _real_style_workbook())
    assert parsed["default_max_score"] == 4
    assert len(parsed["items"]) == 2
    assert all(it["max_score"] == 4 for it in parsed["items"])
    assert all("自评分" not in it["raw_text"] and "评分规则表" not in it["raw_text"] for it in parsed["items"])

    real_file = Path(__file__).resolve().parent.parent / "供方调查表（通用）.xlsx"
    if real_file.is_file():
        real = parse_template_file(real_file.name, real_file.read_bytes())
        assert real["default_max_score"] == 4
        assert len(real["items"]) == 46
        assert {it["max_score"] for it in real["items"]} == {4}
        assert all("自评分" not in it["raw_text"] and "评分规则表" not in it["raw_text"] for it in real["items"])


# --------------------------------------------------------------------------- 4. Word 签名与签字人兼容
def test_docx_does_not_leak_invalid_signature_data_url(tmp_path):
    storage = Storage(tmp_path / "data")
    rec = _record()
    rec["checklist_items"][0]["sub_items"][0]["status"] = "fail"
    rec = normalize_record(rec)
    rec["nc_records"][0]["description"] = "签名损坏回归"
    rec["nc_records"][0]["rectification"]["measures"] = "已整改"
    rec["nc_records"][0]["rectification"]["resp_sign"] = "data:" + "image/png;base64," + base64.b64encode(b"not-an-image").decode("ascii")
    out = tmp_path / "bad_sign.docx"
    render_docx(rec, storage, out)
    doc = Document(str(out))
    text = "\n".join(p.text for p in doc.paragraphs) + "\n" + "\n".join(c.text for t in doc.tables for row in t.rows for c in row.cells)
    assert "签名图片无法解析" in text
    assert "bm90LWFuLWltYWdl" not in text and "data:image/png;base64" not in text


def test_canonical_signers_partial_roles_fall_back_to_legacy():
    img_a, img_b = _sig(b"LEADER"), _sig(b"AUDITEE")
    legacy = {
        "signatures": {"leader": "张三", "auditee": "李四"},
        "signature_images": {"leader": img_a, "auditee": img_b},
    }
    # 空列表不覆盖旧签名
    m1 = copy.deepcopy(legacy)
    m1["signers"] = {"leader": []}
    s1 = canonical_signers(m1)
    assert [(e["name"], e["image"]) for e in s1["leader"]] == [("张三", img_a)]
    assert [(e["name"], e["image"]) for e in s1["auditee"]] == [("李四", img_b)]
    # 只有 leader 规范数据时，auditee 仍从旧字段迁移
    m2 = copy.deepcopy(legacy)
    m2["signers"] = {"leader": [{"id": "sg-wang", "name": "王五", "image": ""}]}
    s2 = canonical_signers(m2)
    assert [(e["id"], e["name"]) for e in s2["leader"]] == [("sg-wang", "王五")]
    assert [(e["name"], e["image"]) for e in s2["auditee"]] == [("李四", img_b)]
    # 未知角色不导致已知角色旧签名丢失
    m3 = copy.deepcopy(legacy)
    m3["signers"] = {"observer": [{"id": "o1", "name": "观察员", "image": ""}]}
    s3 = canonical_signers(m3)
    assert [(e["name"], e["image"]) for e in s3["leader"]] == [("张三", img_a)]
    assert [(e["name"], e["image"]) for e in s3["auditee"]] == [("李四", img_b)]


# --------------------------------------------------------------------------- 5. 模板 revision 冲突
def test_template_revision_conflict_returns_409(client):
    created = client.post("/api/templates", json=_template_payload())
    assert created.status_code == 200
    t1 = created.json()
    assert t1["revision"] == 1
    tid = t1["template_id"]

    p2 = copy.deepcopy(_template_payload())
    p2["name"] = "窗口A修改"
    p2["revision"] = 1
    r2 = client.put(f"/api/templates/{tid}", json=p2)
    assert r2.status_code == 200 and r2.json()["revision"] == 2

    p3 = copy.deepcopy(_template_payload())
    p3["name"] = "窗口B基于旧快照覆盖"
    p3["revision"] = 1
    r3 = client.put(f"/api/templates/{tid}", json=p3)
    assert r3.status_code == 409 and r3.json()["code"] == "template_revision_conflict"
    latest = client.get(f"/api/templates/{tid}").json()
    assert latest["name"] == "窗口A修改" and latest["revision"] == 2


# --------------------------------------------------------------------------- 6. AI 状态缓存
def test_ai_status_cache_avoids_repeated_probe_and_invalidates_on_settings(tmp_path, monkeypatch):
    storage = Storage(tmp_path / "ai_cache_data")
    calls = []
    monkeypatch.setattr(ai_service, "get_ocr_engine", lambda: (object(), ""))
    monkeypatch.setattr(
        ai_service,
        "fetch_ollama_models",
        lambda base_url, timeout=2.0: calls.append(base_url) or [{"name": "qwen3-vl:8b"}],
    )
    d1 = ai_service.get_status(storage)
    d2 = ai_service.get_status(storage)
    assert len(calls) == 1
    assert d1["ollama_online"] is True and d2["recommended_model"] == "qwen3-vl:8b"
    # 返回副本可自由修改，不污染缓存
    d2["models"][0]["vision"] = False
    d3 = ai_service.get_status(storage)
    assert len(calls) == 1 and d3["models"][0]["vision"] is True
    # 保存设置后主动失效缓存
    ai_service.update_settings(storage, {"vision_model": "qwen3-vl:8b"})
    d4 = ai_service.get_status(storage)
    assert len(calls) == 2 and d4["current_model"] == "qwen3-vl:8b"


# --------------------------------------------------------------------------- 7. 解析预算 / 导出超时
def test_office_zip_bomb_is_rejected_before_parsing():
    buf = BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("xl/worksheets/sheet1.xml", b"0" * (10 * 1024 * 1024))
    data = buf.getvalue()
    assert len(data) < 1024 * 1024
    with pytest.raises(ParseError) as exc:
        parse_template_file("bomb.xlsx", data)
    assert "压缩比异常" in exc.value.message or "过大" in exc.value.message


def test_word_conversion_timeout_raises_export_error(monkeypatch):
    import services.pdf_exporter as pe

    def slow(docx_path, pdf_path, holder=None):
        time.sleep(0.6)

    monkeypatch.setattr(pe, "_convert_docx_to_pdf_word", slow)
    started = time.time()
    with pytest.raises(ExportError) as exc:
        pe._convert_docx_to_pdf_word_with_timeout(Path("a.docx"), Path("a.pdf"), timeout=0.05)
    assert exc.value.code == "word_timeout"
    assert time.time() - started < 0.5


# --------------------------------------------------------------------------- 8. PC 前端 JS 回归（Node）
def test_pc_frontend_p1_js_harness():
    node = shutil.which("node")
    if not node:
        pytest.skip("未安装 Node.js，跳过 PC 前端纯 JS 回归")
    root = Path(__file__).resolve().parent.parent
    proc = subprocess.run(
        [node, str(root / "tests" / "test_p1_frontend_js.mjs")],
        cwd=str(root),
        capture_output=True,
        text=True,
        timeout=60,
        encoding="utf-8",
        errors="replace",
    )
    assert proc.returncode == 0, (proc.stdout or "") + (proc.stderr or "")
    assert "PASS test_p1_frontend_js" in proc.stdout
