# -*- coding: utf-8 -*-
"""第 4 阶段：免安装整改 HTML 生成、整改回执 JSON/XML 智能合并、评审闭环与对比归档测试。"""
from __future__ import annotations

import base64
import copy
import json
import re
from io import BytesIO
from xml.sax.saxutils import escape as xml_escape

import pytest
from docx import Document
from pypdf import PdfReader
from PIL import Image

from services.domain import create_record_from_template, normalize_record
from services.errors import ParseError, ServiceError, ValidationError
from services.pdf_exporter import render_pdf_fallback
from services.docx_exporter import render_docx
from services.receipts import RECEIPT_FORMAT, merge_receipts, parse_receipt_bytes
from services.rectify_export import (
    build_rectify_task,
    compress_photo_data_url,
    json_for_inline_script,
    rectify_html_filename,
    render_rectify_html,
)
from services.storage import Storage

RID = "GCJL-2026-020"


# =========================================================================== 测试夹具
def _make_record(storage: Storage, sample_template: dict, sample_photo_bytes: bytes, signature_data_url: str) -> dict:
    """3 张待评审 NC：品质部 NC-01、生产部 NC-02 / NC-03；另有一个已评分符合项用于校验主表不被合并改动。"""
    rec = create_record_from_template(sample_template, RID, "精密加工一工序", "2026-03-31", today="2026-03-31")
    by_no = {it["item_no"]: it for it in rec["checklist_items"]}
    by_no[1]["sub_items"][0]["status"] = "fail"
    by_no[1]["score"] = 0
    by_no[2]["sub_items"][0]["status"] = "fail"
    by_no[2]["score"] = 0
    by_no[4]["sub_items"][0]["status"] = "fail"
    by_no[4]["score"] = 0
    by_no[3]["sub_items"][0]["status"] = "pass"
    by_no[3]["score"] = 4
    rec = normalize_record(rec, today="2026-03-31")
    nc1, nc2, nc3 = rec["nc_records"]
    nc1.update({"description": "问题一：作业指导书为旧版。", "resp_dept": "品质部", "resp_person": "张工", "due_date": "2026-04-05"})
    nc2.update({"description": "问题二：工位台面散落产品。", "resp_dept": "生产部", "resp_person": "李工", "due_date": "2026-04-06"})
    nc3.update({"description": "问题三：工装未定置码放。", "resp_dept": "生产部", "resp_person": "王工", "due_date": "2026-04-07"})
    for nc in (nc1, nc2, nc3):
        nc["photos_before"].append(storage.save_image(RID, sample_photo_bytes, f"整改前_{nc['nc_id']}.jpg"))
    # NC-03 在主控台已有生产部此前提交的整改数据，用于验证 A 部门回执中的空白 NC-03 不会覆盖它
    nc3["rectification"] = {
        "measures": "生产部此前已提交：工装已定置并标识。",
        "finish_date": "2026-04-03",
        "photos_after": [storage.save_image(RID, sample_photo_bytes, "生产部已有整改后.jpg")],
        "resp_sign": "王工",
    }
    rec = normalize_record(rec, today="2026-03-31")
    storage.save_record(rec)
    return rec


def _photo_data_url(sample_photo_bytes: bytes, filename: str = "整改后.jpg") -> dict:
    return {
        "id": "ph_after_test01",
        "filename": filename,
        "mime": "image/jpeg",
        "caption": "",
        "data": "data:image/jpeg;base64," + base64.b64encode(sample_photo_bytes).decode("ascii"),
    }


def _receipt(record_id: str, entries: list[dict], exported_by: str = "生产部") -> dict:
    return {
        "format": RECEIPT_FORMAT,
        "schema_version": "1.0",
        "record_id": record_id,
        "exported_at": "2026-04-02T10:00:00+08:00",
        "exported_by": exported_by,
        "scope": "filled",
        "rectifications": entries,
    }


def _entry(nc_id: str, measures: str, finish_date: str, photos: list[dict] | None = None, resp_sign: str = "") -> dict:
    return {
        "nc_id": nc_id,
        "measures": measures,
        "finish_date": finish_date,
        "photos_after": photos or [],
        "resp_sign": resp_sign,
    }


def _receipt_xml(receipt: dict) -> bytes:
    esc = lambda v: xml_escape(str(v if v is not None else ""), {'"': "&quot;", "'": "&apos;"})  # noqa: E731
    lines = ['<?xml version="1.0" encoding="utf-8"?>', f'<SiteAuditRectifyReceipt format="{esc(receipt.get("format", RECEIPT_FORMAT))}">']
    for key in ("record_id", "exported_at", "exported_by", "scope"):
        lines.append(f"  <{key}>{esc(receipt.get(key, ''))}</{key}>")
    lines.append("  <rectifications>")
    for e in receipt.get("rectifications", []):
        lines.append("    <rectification>")
        for key in ("nc_id", "measures", "finish_date", "resp_sign"):
            lines.append(f"      <{key}>{esc(e.get(key, ''))}</{key}>")
        lines.append("      <photos_after>")
        for p in e.get("photos_after", []):
            lines.append("        <photo>")
            for key in ("id", "filename", "mime", "caption", "data"):
                lines.append(f"          <{key}>{esc(p.get(key, ''))}</{key}>")
            lines.append("        </photo>")
        lines.append("      </photos_after>")
        lines.append("    </rectification>")
    lines.append("  </rectifications>")
    lines.append("</SiteAuditRectifyReceipt>")
    return "\n".join(lines).encode("utf-8")


def _extract_task(html: str) -> dict:
    marker = "const INITIAL_DATA = "
    start = html.index(marker) + len(marker)
    m = re.search(r";\s*\(function", html[start:])
    assert m, "未找到内嵌初始数据结束位置"
    return json.loads(html[start:start + m.start()])


# =========================================================================== 单文件整改 HTML
def test_compress_photo_data_url_resizes_to_1200_jpeg():
    im = Image.new("RGB", (3200, 1800), (120, 140, 160))
    buf = BytesIO()
    im.save(buf, "PNG")
    data_url = compress_photo_data_url(buf.getvalue())
    assert data_url.startswith("data:" + "image/jpeg;base64,")
    raw = base64.b64decode(data_url.split(",", 1)[1])
    with Image.open(BytesIO(raw)) as out:
        assert out.format == "JPEG" and out.mode == "RGB"
        assert out.size == (1200, 675)


def test_rectify_html_is_self_contained_and_only_includes_open_ncs(storage, sample_template, sample_photo_bytes, signature_data_url):
    rec = _make_record(storage, sample_template, sample_photo_bytes, signature_data_url)
    nc1, nc2, nc3 = rec["nc_records"]
    # NC-01 已接受关闭 → 不应打包；NC-02 被驳回 → 带驳回意见与已有整改内容；NC-03 待整改 → 带主控台已有整改内容
    nc1["review"] = {"decision": "accepted", "comment": "同意关闭", "close_date": "2026-04-01"}
    nc2["review"] = {"decision": "rejected", "comment": "照片不清晰，请补充整体对比照片。", "close_date": ""}
    nc2["rectification"] = {
        "measures": "已清理散落产品并培训班组。",
        "finish_date": "2026-04-02",
        "photos_after": [storage.save_image(RID, sample_photo_bytes, "李工整改后.jpg")],
        "resp_sign": signature_data_url,
    }
    rec = normalize_record(rec, today="2026-04-02")
    storage.save_record(rec)

    html = render_rectify_html(rec, storage)
    assert html.startswith("<!DOCTYPE html>")
    assert "<style>" in html and "</style>" in html and html.count("<script") == 1 and html.count("</script>") == 1
    lower = html.lower()
    markup_only = re.sub(r"<script>.*?</script>", "", html, flags=re.S).lower()
    assert "<link" not in lower
    assert not re.search(r"<script[^>]+\bsrc\s*=", lower)
    assert not re.search(r"<(?:img|iframe|source|video|audio)[^>]+\bsrc\s*=\s*[\"'](?!data:)", markup_only)
    assert not re.search(r"<img[^>]+\bsrc\s*=", markup_only)  # 静态标记中不出现任何 img src（运行时均为 data URL）
    assert "http://" not in html and "https://" not in html
    assert "@import" not in lower and "url(http" not in lower
    assert "xmlhttprequest" not in lower and "fetch(" not in lower and "websocket" not in lower
    assert "__INITIAL_DATA__" not in html

    task = _extract_task(html)
    assert task["format"] == "siteaudit-rectify-task-v1"
    assert task["record_id"] == RID and task["title_prefix"] == "精密加工一工序" and task["check_date"] == "2026-03-31"
    assert task["nc_count"] == 2 and task["rejected_count"] == 1
    ids = [n["nc_id"] for n in task["ncs"]]
    assert ids == [nc2["nc_id"], nc3["nc_id"]] and nc1["nc_id"] not in ids

    t2, t3 = task["ncs"]
    assert t2["review"] == {"decision": "rejected", "comment": "照片不清晰，请补充整体对比照片。", "close_date": ""}
    assert t2["rectification"]["measures"] == "已清理散落产品并培训班组。"
    assert t2["rectification"]["finish_date"] == "2026-04-02"
    assert t2["rectification"]["resp_sign"] == signature_data_url
    assert len(t2["rectification"]["photos_after"]) == 1
    assert t2["rectification"]["photos_after"][0]["data"].startswith("data:" + "image/jpeg;base64,")
    # 整改前照片已压缩为 ≤1200px JPEG data URL 内嵌
    assert len(t2["photos_before"]) == 1
    before = t2["photos_before"][0]
    assert before["filename"] == "整改前_" + nc2["nc_id"] + ".jpg"
    assert before["data"].startswith("data:" + "image/jpeg;base64,")
    with Image.open(BytesIO(base64.b64decode(before["data"].split(",", 1)[1]))) as img:
        assert img.format == "JPEG" and max(img.size) <= 1200
    assert t3["rectification"]["measures"] == "生产部此前已提交：工装已定置并标识。"
    assert t3["rectification"]["resp_sign"] == "王工"
    assert t3["rectification"]["photos_after"][0]["data"].startswith("data:" + "image/jpeg;base64,")
    assert rectify_html_filename(RID) == f"整改任务_{RID}.html"


def test_rectify_html_escapes_script_breakout(storage, sample_template, sample_photo_bytes, signature_data_url):
    rec = _make_record(storage, sample_template, sample_photo_bytes, signature_data_url)
    evil = '现场发现 </script><script>window.__pwned=1</script> & "危险引号"'
    rec["nc_records"][0]["description"] = evil
    rec = normalize_record(rec, today="2026-03-31")
    storage.save_record(rec)
    html = render_rectify_html(rec, storage)
    assert "</script><script>window.__pwned" not in html
    assert html.count("</script>") == 1
    task = _extract_task(html)
    assert task["ncs"][0]["description"] == evil
    literal = json_for_inline_script({"x": "</script>&\u2028\u2029"})
    assert "<" not in literal and ">" not in literal and "&" not in literal
    assert "\\u003c/script\\u003e" in literal and "\\u2028" in literal and "\\u2029" in literal


def test_rectify_html_requires_open_ncs(storage, sample_template, sample_photo_bytes):
    rec = _make_record(storage, sample_template, sample_photo_bytes, "")
    # 全部接受关闭
    for nc in rec["nc_records"]:
        nc["review"] = {"decision": "accepted", "comment": "关闭", "close_date": "2026-04-02"}
    rec = normalize_record(rec, today="2026-04-02")
    storage.save_record(rec)
    assert build_rectify_task(rec, storage)["ncs"] == []
    with pytest.raises(ServiceError) as exc:
        render_rectify_html(rec, storage)
    assert exc.value.status_code == 409 and exc.value.code == "no_open_nc"
    # 没有任何 NC 的记录同样拒绝生成
    empty = create_record_from_template(sample_template, "GCJL-2026-021", "测试", "2026-04-02", today="2026-04-02")
    storage.save_record(empty)
    with pytest.raises(ServiceError):
        render_rectify_html(empty, storage)


# =========================================================================== 回执解析与多回执智能合并
def test_parse_receipt_json_and_xml_roundtrip(sample_photo_bytes, signature_data_url):
    receipt = _receipt(RID, [_entry("NC-2026-020-02", "更换工装并定置", "2026-04-02", [_photo_data_url(sample_photo_bytes)], signature_data_url)])
    js = parse_receipt_bytes(json.dumps(receipt, ensure_ascii=False).encode("utf-8"), "回执.json")
    assert js["record_id"] == RID and js["exported_by"] == "生产部"
    assert js["rectifications"][0]["measures"] == "更换工装并定置"
    assert js["rectifications"][0]["photos_after"][0]["data"].startswith("data:" + "image/")
    assert js["rectifications"][0]["resp_sign"] == signature_data_url
    xml = parse_receipt_bytes(_receipt_xml(receipt), "回执.xml")
    assert xml["record_id"] == RID and xml["exported_by"] == "生产部"
    assert xml["rectifications"] == js["rectifications"]
    with pytest.raises(ParseError):
        parse_receipt_bytes(b"", "empty.json")
    with pytest.raises(ParseError):
        parse_receipt_bytes(b'{"format":"other","record_id":"X","rectifications":[]}', "bad.json")
    with pytest.raises(ParseError):
        parse_receipt_bytes(b"<WrongRoot/>", "bad.xml")
    with pytest.raises(ParseError):
        parse_receipt_bytes(b'{"record_id":"","rectifications":[]}', "no_record.json")
    with pytest.raises(ParseError):
        parse_receipt_bytes(b'{"record_id":"X","rectifications":[{"nc_id":"NC-1","finish_date":"2026/04/02"}]}', "bad_date.json")


def test_merge_updates_only_matching_nc_and_keeps_other_departments_data(storage, sample_template, sample_photo_bytes, signature_data_url):
    rec = _make_record(storage, sample_template, sample_photo_bytes, signature_data_url)
    nc1, nc2, nc3 = rec["nc_records"]
    before_nc3_rect = copy.deepcopy(nc3["rectification"])
    before_items = copy.deepcopy(rec["checklist_items"])
    before_meta = {k: rec["meta"][k] for k in ("total_score", "max_total_score", "status", "title_prefix", "check_date")}

    receipt = _receipt(RID, [
        _entry(nc2["nc_id"], "已清理散落产品，工装重新定置并标识。", "2026-04-02", [_photo_data_url(sample_photo_bytes, "整改后_台面.jpg")], signature_data_url),
        # 空白条目：模拟多部门共用 HTML 时未填写/未修改的 NC-03，绝不能覆盖主控台已有整改数据
        _entry(nc3["nc_id"], "", "", [], ""),
        _entry("NC-2026-020-99", "未知 NC", "2026-04-02"),
    ])
    result = merge_receipts(storage, RID, [("整改回执_品质部.json", json.dumps(receipt, ensure_ascii=False).encode("utf-8"))])
    assert result["ok"] is True and result["applied_count"] == 1 and result["applied_nc_ids"] == [nc2["nc_id"]]
    fr = result["files"][0]
    assert fr["ok"] is True and fr["applied_nc_ids"] == [nc2["nc_id"]]
    assert fr["skipped_empty"] == [nc3["nc_id"]] and fr["skipped_unknown"] == ["NC-2026-020-99"]

    saved = storage.get_record(RID)
    s1, s2, s3 = saved["nc_records"]
    # NC-02 精准更新
    assert s2["rectification"]["measures"] == "已清理散落产品，工装重新定置并标识。"
    assert s2["rectification"]["finish_date"] == "2026-04-02"
    assert s2["rectification"]["resp_sign"] == signature_data_url
    assert len(s2["rectification"]["photos_after"]) == 1
    photo = s2["rectification"]["photos_after"][0]
    assert photo["path"].startswith(f"images/{RID}/") and "data" not in photo
    assert photo["filename"] == "整改后_台面.jpg"
    assert (storage.root / photo["path"]).read_bytes() == sample_photo_bytes
    # 合并只更新 rectification，不改评审结论与人工事实
    assert s2["review"] == {"decision": "pending", "comment": "", "close_date": ""}
    assert s2["description"] == nc2["description"] and s2["severity"] == "一般"
    # NC-03 原有整改数据（另一部门）未被空白条目覆盖
    assert s3["rectification"]["measures"] == before_nc3_rect["measures"]
    assert s3["rectification"]["finish_date"] == before_nc3_rect["finish_date"]
    assert s3["rectification"]["resp_sign"] == before_nc3_rect["resp_sign"]
    assert [p["path"] for p in s3["rectification"]["photos_after"]] == [p["path"] for p in before_nc3_rect["photos_after"]]
    # NC-01 与主表检查项、得分、状态完全未变
    assert s1["rectification"] == nc1["rectification"] and s1["review"] == nc1["review"]
    assert saved["checklist_items"] == before_items
    assert {k: saved["meta"][k] for k in before_meta} == before_meta
    assert saved["prev_unclosed_ncs"] == rec["prev_unclosed_ncs"]


def test_merge_multiple_receipts_json_and_xml_together(storage, sample_template, sample_photo_bytes, signature_data_url):
    rec = _make_record(storage, sample_template, sample_photo_bytes, signature_data_url)
    nc1, nc2, nc3 = rec["nc_records"]
    receipt_a = _receipt(RID, [_entry(nc2["nc_id"], "A 部门：台面已清理。", "2026-04-02", [_photo_data_url(sample_photo_bytes, "A整改后.jpg")], signature_data_url)], exported_by="品质部")
    receipt_b = _receipt(RID, [_entry(nc3["nc_id"], "B 部门：工装已重新定置。", "2026-04-03", [_photo_data_url(sample_photo_bytes, "B整改后.jpg")], "王工电子确认")], exported_by="生产部")
    result = merge_receipts(storage, RID, [
        ("回执A.json", json.dumps(receipt_a, ensure_ascii=False).encode("utf-8")),
        ("回执B.xml", _receipt_xml(receipt_b)),
    ])
    assert result["ok"] is True and result["applied_count"] == 2
    assert [f["ok"] for f in result["files"]] == [True, True]
    saved = storage.get_record(RID)
    s2, s3 = saved["nc_records"][1], saved["nc_records"][2]
    assert s2["rectification"]["measures"] == "A 部门：台面已清理。"
    assert s3["rectification"]["measures"] == "B 部门：工装已重新定置。"
    assert s3["rectification"]["resp_sign"] == "王工电子确认"
    assert len(s3["rectification"]["photos_after"]) == 1
    assert (storage.root / s3["rectification"]["photos_after"][0]["path"]).read_bytes() == sample_photo_bytes
    # NC-01 仍保持原样
    assert saved["nc_records"][0]["rectification"] == nc1["rectification"]
    # 再次导入更新（重改后重新提交）替换原整改后照片引用
    receipt_b2 = _receipt(RID, [_entry(nc3["nc_id"], "B 部门：第二次提交，补充整体照片。", "2026-04-04", [_photo_data_url(sample_photo_bytes, "B整改后_v2.jpg")], "王工")], exported_by="生产部")
    result2 = merge_receipts(storage, RID, [("回执B_v2.json", json.dumps(receipt_b2, ensure_ascii=False).encode("utf-8"))])
    assert result2["applied_count"] == 1
    saved2 = storage.get_record(RID)
    s3b = saved2["nc_records"][2]
    assert s3b["rectification"]["measures"].startswith("B 部门：第二次提交")
    assert [p["filename"] for p in s3b["rectification"]["photos_after"]] == ["B整改后_v2.jpg"]
    # A 部门 NC-02 不受影响
    assert saved2["nc_records"][1]["rectification"]["measures"] == "A 部门：台面已清理。"


def test_merge_reports_bad_file_but_applies_valid_ones(storage, sample_template, sample_photo_bytes, signature_data_url):
    rec = _make_record(storage, sample_template, sample_photo_bytes, signature_data_url)
    nc2 = rec["nc_records"][1]
    good = _receipt(RID, [_entry(nc2["nc_id"], "有效回执整改措施", "2026-04-02", [], "李工")], exported_by="生产部")
    wrong = _receipt("GCJL-2026-999", [_entry(nc2["nc_id"], "不应写入", "2026-04-02")], exported_by="品质部")
    result = merge_receipts(storage, RID, [
        ("good.json", json.dumps(good, ensure_ascii=False).encode("utf-8")),
        ("wrong_record.json", json.dumps(wrong, ensure_ascii=False).encode("utf-8")),
        ("broken.xml", b"<not-valid"),
    ])
    assert result["applied_count"] == 1
    f0, f1, f2 = result["files"]
    assert f0["ok"] is True
    assert f1["ok"] is False and "不一致" in f1["error"]
    assert f2["ok"] is False and f2["error"]
    saved = storage.get_record(RID)
    assert saved["nc_records"][1]["rectification"]["measures"] == "有效回执整改措施"
    # 全部失败 → 422 业务错误且不改记录
    with pytest.raises(ValidationError) as exc:
        merge_receipts(storage, RID, [("wrong.json", json.dumps(wrong, ensure_ascii=False).encode("utf-8"))])
    assert exc.value.status_code == 422 and exc.value.code == "receipt_import_failed"
    assert storage.get_record(RID)["nc_records"][1]["rectification"]["measures"] == "有效回执整改措施"


def test_merge_rejects_corrupt_photo_and_bad_signature(storage, sample_template, sample_photo_bytes, signature_data_url):
    rec = _make_record(storage, sample_template, sample_photo_bytes, signature_data_url)
    nc2 = rec["nc_records"][1]
    # Base64 损坏
    bad_photo = _receipt(RID, [_entry(nc2["nc_id"], "措施", "2026-04-02", [{"id": "ph_x", "filename": "x.jpg", "mime": "image/jpeg", "caption": "", "data": "data:" + "image/jpeg;base64,@@@notbase64@@@"}], "李工")])
    with pytest.raises(ValidationError):
        merge_receipts(storage, RID, [("bad_photo.json", json.dumps(bad_photo, ensure_ascii=False).encode("utf-8"))])
    # 伪造图片（Base64 合法但不是图片）
    fake_photo = _receipt(RID, [_entry(nc2["nc_id"], "措施", "2026-04-02", [{"id": "ph_y", "filename": "y.jpg", "mime": "image/jpeg", "caption": "", "data": "data:" + "image/jpeg;base64," + base64.b64encode(b"not an image").decode()}], "李工")])
    with pytest.raises(ValidationError):
        merge_receipts(storage, RID, [("fake_photo.json", json.dumps(fake_photo, ensure_ascii=False).encode("utf-8"))])
    # 电子签名 data URL 不是图片
    bad_sign = _receipt(RID, [_entry(nc2["nc_id"], "措施", "2026-04-02", [], "data:text/plain;base64,aGVsbG8=")])
    with pytest.raises(ValidationError):
        merge_receipts(storage, RID, [("bad_sign.json", json.dumps(bad_sign, ensure_ascii=False).encode("utf-8"))])
    # 校验失败后 NC-02 保持未填
    saved = storage.get_record(RID)
    assert saved["nc_records"][1]["rectification"] == {"measures": "", "finish_date": "", "photos_after": [], "resp_sign": ""}


# =========================================================================== REST API
def test_rectify_api_export_and_multi_receipt_import(client, sample_template, sample_photo_bytes, signature_data_url):
    storage: Storage = client.app.state.storage
    rec = _make_record(storage, sample_template, sample_photo_bytes, signature_data_url)
    nc1, nc2, nc3 = rec["nc_records"]

    # 生成免安装整改 HTML
    r = client.post(f"/api/export/rectify_html/{RID}")
    assert r.status_code == 200, r.text
    assert r.headers["content-type"].startswith("text/html")
    cd = r.headers["content-disposition"]
    assert "attachment" in cd and "filename*=UTF-8''" in cd
    assert "rectify_task_" + RID + ".html" in cd
    html = r.content.decode("utf-8")
    task = _extract_task(html)
    assert [n["nc_id"] for n in task["ncs"]] == [nc1["nc_id"], nc2["nc_id"], nc3["nc_id"]]

    # 多选导入：JSON（品质部更新 NC-01）+ XML（生产部更新 NC-02），另附一份空白 NC-03 不得覆盖原数据
    receipt_a = _receipt(RID, [
        _entry(nc1["nc_id"], "品质部：已收回旧版文件并发放 B 版。", "2026-04-02", [_photo_data_url(sample_photo_bytes, "A整改后.jpg")], signature_data_url),
        _entry(nc2["nc_id"], "", "", [], ""),
    ], exported_by="品质部")
    receipt_b = _receipt(RID, [_entry(nc2["nc_id"], "生产部：散落产品已清理，工装已定置。", "2026-04-03", [_photo_data_url(sample_photo_bytes, "B整改后.jpg")], "李工")], exported_by="生产部")
    r2 = client.post(
        f"/api/records/{RID}/rectify_receipts",
        files=[
            ("files", ("整改回执_品质部.json", json.dumps(receipt_a, ensure_ascii=False).encode("utf-8"), "application/json")),
            ("files", ("整改回执_生产部.xml", _receipt_xml(receipt_b), "application/xml")),
        ],
    )
    assert r2.status_code == 200, r2.text
    body = r2.json()
    assert body["ok"] is True and body["applied_count"] == 2
    assert set(body["applied_nc_ids"]) == {nc1["nc_id"], nc2["nc_id"]}
    assert [f["ok"] for f in body["files"]] == [True, True]
    saved = body["record"]
    assert saved["nc_records"][0]["rectification"]["measures"].startswith("品质部：")
    assert saved["nc_records"][1]["rectification"]["measures"].startswith("生产部：")
    assert saved["nc_records"][2]["rectification"]["measures"] == "生产部此前已提交：工装已定置并标识。"
    assert saved["meta"]["total_score"] == rec["meta"]["total_score"] == 4
    # 持久化且照片可通过 /media 访问
    got = client.get(f"/api/records/{RID}").json()
    p0 = got["nc_records"][0]["rectification"]["photos_after"][0]
    assert p0["filename"] == "A整改后.jpg"
    assert client.get("/media/" + p0["path"][7:]).status_code == 200

    # 错误场景：格式错误 → 422；记录不存在 → 404
    bad = client.post(f"/api/records/{RID}/rectify_receipts", files=[("files", ("bad.json", b"not-json", "application/json"))])
    assert bad.status_code == 422 and bad.json()["code"] == "receipt_import_failed"
    assert client.post("/api/records/GCJL-2026-999/rectify_receipts", files=[("files", ("a.json", b"{}", "application/json"))]).status_code == 404
    assert client.post("/api/export/rectify_html/GCJL-2026-999").status_code == 404


def test_rectify_api_review_closure_and_export_filtering(client, sample_template, sample_photo_bytes, signature_data_url):
    storage: Storage = client.app.state.storage
    rec = _make_record(storage, sample_template, sample_photo_bytes, signature_data_url)
    nc1, nc2, nc3 = rec["nc_records"]
    # 驳回 NC-02（带意见）→ 重新生成时仍包含 NC-02；接受关闭 NC-01 → 不再包含
    rec["nc_records"][0]["review"] = {"decision": "accepted", "comment": "验证有效，同意关闭", "close_date": ""}
    rec["nc_records"][1]["review"] = {"decision": "rejected", "comment": "请补充整改后整体照片", "close_date": ""}
    r = client.put(f"/api/records/{RID}", json=rec)
    assert r.status_code == 200, r.text
    saved = r.json()
    assert saved["nc_records"][0]["review"]["close_date"]  # accepted 自动记录当天关闭日期
    assert saved["nc_records"][1]["review"]["decision"] == "rejected" and saved["nc_records"][1]["review"]["close_date"] == ""
    task = _extract_task(client.post(f"/api/export/rectify_html/{RID}").content.decode("utf-8"))
    assert [n["nc_id"] for n in task["ncs"]] == [nc2["nc_id"], nc3["nc_id"]]
    rejected = task["ncs"][0]
    assert rejected["review"]["decision"] == "rejected" and "请补充整改后整体照片" in rejected["review"]["comment"]
    # 全部接受关闭并把主任务标记为 closed → 导出接口拒绝生成分发包；归档提取不再包含这些 NC
    saved["nc_records"][1]["review"] = {"decision": "accepted", "comment": "复审通过", "close_date": ""}
    saved["nc_records"][2]["review"] = {"decision": "accepted", "comment": "同意关闭", "close_date": ""}
    saved["meta"]["status"] = "closed"
    r = client.put(f"/api/records/{RID}", json=saved)
    assert r.status_code == 200
    closed = r.json()
    assert closed["meta"]["status"] == "closed"
    assert all(nc["review"]["decision"] == "accepted" and nc["review"]["close_date"] for nc in closed["nc_records"])
    r_html = client.post(f"/api/export/rectify_html/{RID}")
    assert r_html.status_code == 409 and r_html.json()["code"] == "no_open_nc"
    preview = client.post("/api/records/parse-archive", files={"file": (f"{RID}.json", client.get(f"/api/records/{RID}/export/json").content, "application/json")})
    assert preview.status_code == 200 and preview.json()["unclosed_count"] == 0


# =========================================================================== 归档 Word / PDF 对比图升级
def test_word_and_pdf_archives_embed_before_after_comparison(storage, sample_template, sample_photo_bytes, signature_data_url, tmp_path):
    rec = _make_record(storage, sample_template, sample_photo_bytes, signature_data_url)
    nc1, nc2, nc3 = rec["nc_records"]
    nc1["rectification"] = {
        "measures": "已收回旧版文件并重新发放受控 B 版。",
        "finish_date": "2026-04-02",
        "photos_after": [storage.save_image(RID, sample_photo_bytes, "品质部整改后.jpg")],
        "resp_sign": signature_data_url,
    }
    nc1["review"] = {"decision": "accepted", "comment": "现场验证新版已受控，同意关闭。", "close_date": ""}
    nc2["rectification"] = {
        "measures": "已清理台面散落产品并完成 6S 培训。",
        "finish_date": "2026-04-03",
        "photos_after": [],
        "resp_sign": "李工",
    }
    nc2["review"] = {"decision": "rejected", "comment": "缺少整改后对比照片，请补充。", "close_date": ""}
    rec = normalize_record(rec, today="2026-04-04")
    storage.save_record(rec)

    docx_path = render_docx(rec, storage, tmp_path / "final.docx")
    doc = Document(str(docx_path))
    assert len(doc.tables) == 3
    main = doc.tables[0]
    assert len(main.rows) == len(sample_template["items"]) + 2  # 主表结构保持原表
    assert [c.text for c in main.rows[0].cells][:2] == ["序号", "分值\n（0-5）"]
    nc_table = doc.tables[1]
    assert len(nc_table.columns) == 3
    texts = [[c.text for c in row.cells] for row in nc_table.rows]
    # 每张 NC 5 行：头部 / 不符合事实 / 整改前后对比照片 / 整改情况 / 评审结论
    assert len(texts) == 5 * 3
    first = texts[0:5]
    assert nc1["nc_id"] in first[0][0]
    assert "不符合事实" in first[1][0] and "问题一" in first[1][1]
    # 整改前（左）与整改后（右）在同一行相邻两个单元格，各自嵌入图片
    assert "整改前后" in first[2][0] and "整改前照片" in first[2][1] and "整改后照片" in first[2][2]
    photos_row = nc_table.rows[2]
    assert photos_row.cells[1]._tc.xpath(".//w:drawing")
    assert photos_row.cells[2]._tc.xpath(".//w:drawing")
    # 整改情况包含措施、完成日期、责任方签字图片；评审结论含接受关闭 / 驳回意见 / 关闭日期
    assert "已收回旧版文件" in first[3][1] and "2026-04-02" in first[3][1] and "责任方签字" in first[3][1]
    assert nc_table.rows[3].cells[1]._tc.xpath(".//w:drawing")  # 电子签名图片
    assert "接受关闭" in first[4][1] and "现场验证新版已受控" in first[4][1] and "关闭日期：2026-04-04" in first[4][1]
    second = texts[5:10]
    assert nc2["nc_id"] in second[0][0]
    assert "驳回重改" in second[4][1] and "缺少整改后对比照片" in second[4][1]
    assert "尚未提交整改后照片" in second[2][2]
    assert "李工" in second[3][1]
    import zipfile

    with zipfile.ZipFile(docx_path) as z:
        xml = z.read("word/document.xml").decode("utf-8")
    assert "附件：不符合项（NC）及整改闭环追踪表" in xml
    assert "{{" not in xml and "{%" not in xml
    assert "data:" + "image/" not in xml  # 电子签名已转为图片，而不是打印 data URL 文本

    # PDF 回退引擎：同样的三列并排对比结构与闭环文案
    pdf_path = tmp_path / "final.pdf"
    render_pdf_fallback(rec, storage, pdf_path)
    reader = PdfReader(str(pdf_path))
    text = "\n".join((p.extract_text() or "") for p in reader.pages)
    assert "附件：不符合项（NC）及整改闭环追踪表" in text
    assert "整改前后" in text and "整改前照片" in text and "整改后照片" in text
    assert "已收回旧版文件" in text and "接受关闭" in text and "驳回重改" in text and "缺少整改后对比照片" in text
    assert "data:" + "image/" not in text
    assert len(reader.pages) >= 3
