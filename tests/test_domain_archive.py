# -*- coding: utf-8 -*-
from __future__ import annotations

import base64
import copy
import json

import pytest

from conftest import build_sample_record
from services.archive import (
    decode_archive_bytes,
    export_json_bytes,
    export_xml_bytes,
    import_archive_bytes,
    parse_archive_preview,
    record_to_xml,
    xml_to_record,
)
from services.domain import (
    build_title,
    create_record_from_template,
    extract_unclosed_ncs,
    normalize_record,
    normalize_template,
    summarize_record,
)
from services.errors import ConflictError, ParseError, ValidationError
from services.storage import Storage


def test_build_title():
    assert build_title("") == "工序/部门过程监督检查记录"
    assert build_title("精密加工一工序") == "精密加工一工序过程监督检查记录"
    assert build_title("品质部") == "品质部过程监督检查记录"
    assert build_title("精密加工一") == "精密加工一工序/部门过程监督检查记录"


def test_template_normalize_validation(sample_template):
    assert len(sample_template["items"]) == 20
    assert sample_template["items"][0]["sub_items"][0]["sub_id"] == "1-1"
    with pytest.raises(ValidationError):
        normalize_template({"name": "空", "items": []}, "tpl_x")
    with pytest.raises(ValidationError):
        normalize_template(
            {"items": [{"item_no": 1, "max_score": 5, "sub_items": [{"text": "a"}]}, {"item_no": 1, "max_score": 5, "sub_items": [{"text": "b"}]}]},
            "tpl_x",
        )
    with pytest.raises(ValidationError):
        normalize_template({"items": [{"item_no": 1, "max_score": 5, "sub_items": [{"text": "   "}]}]}, "tpl_x")
    # raw_text 自动拆问号
    tpl = normalize_template({"name": "T", "items": [{"item_no": 1, "max_score": 5, "raw_text": "问题一？问题二？"}]}, "tpl_raw")
    assert [s["text"] for s in tpl["items"][0]["sub_items"]] == ["问题一？", "问题二？"]


def test_record_initial_totals(sample_template):
    rec = create_record_from_template(sample_template, "GCJL-2026-001", "精密加工一工序", "2026-03-31", today="2026-03-31")
    assert rec["meta"]["total_score"] == 0
    assert rec["meta"]["max_total_score"] == 100
    assert rec["meta"]["status"] == "draft"
    assert len(rec["checklist_items"]) == 20
    assert all(s["status"] == "pending" for it in rec["checklist_items"] for s in it["sub_items"])
    assert rec["nc_records"] == []


def test_nc_auto_link_ids_and_totals(sample_template):
    rec = create_record_from_template(sample_template, "GCJL-2026-001", "测试工序", "2026-03-31", today="2026-03-31")
    item1 = rec["checklist_items"][0]
    item1["sub_items"][0]["status"] = "fail"
    item1["sub_items"][1]["status"] = "fail"
    item1["score"] = 99  # 超上限，应被钳制到 max_score=5
    by_no = {it["item_no"]: it for it in rec["checklist_items"]}
    item4 = by_no[4]
    item4["sub_items"][0]["status"] = "fail"
    item4["score"] = -3
    rec = normalize_record(rec, today="2026-03-31")
    assert [nc["nc_id"] for nc in rec["nc_records"]] == ["NC-2026-001-01", "NC-2026-001-02", "NC-2026-001-03"]
    assert [nc["linked_sub_id"] for nc in rec["nc_records"]] == ["1-1", "1-2", "4-1"]
    assert rec["checklist_items"][0]["score"] == 5
    assert {it["item_no"]: it["score"] for it in rec["checklist_items"]}[4] == 0
    assert rec["meta"]["total_score"] == 5
    # 再次规范化：编号保持稳定，不重复建卡
    rec2 = normalize_record(copy.deepcopy(rec), today="2026-03-31")
    assert [nc["nc_id"] for nc in rec2["nc_records"]] == ["NC-2026-001-01", "NC-2026-001-02", "NC-2026-001-03"]
    # 新增失败子项 -> 递增编号
    item5 = {it["item_no"]: it for it in rec2["checklist_items"]}[5]
    item5["sub_items"][0]["status"] = "fail"
    rec3 = normalize_record(rec2, today="2026-03-31")
    assert rec3["nc_records"][-1]["nc_id"] == "NC-2026-001-04"
    assert rec3["nc_records"][-1]["linked_sub_id"] == "5-1"


def test_untouched_nc_removed_touched_nc_kept(sample_template):
    rec = create_record_from_template(sample_template, "GCJL-2026-001", "测试工序", "2026-03-31", today="2026-03-31")
    sub = rec["checklist_items"][0]["sub_items"][0]
    sub["status"] = "fail"
    rec = normalize_record(rec, today="2026-03-31")
    assert len(rec["nc_records"]) == 1
    # 空白卡片：子项改回符合 -> 自动撤销
    rec["checklist_items"][0]["sub_items"][0]["status"] = "pass"
    rec = normalize_record(rec, today="2026-03-31")
    assert rec["nc_records"] == []
    # 已填写内容：子项改回符合 -> 卡片保留为孤立项
    sub = rec["checklist_items"][0]["sub_items"][0]
    sub["status"] = "fail"
    rec = normalize_record(rec, today="2026-03-31")
    rec["nc_records"][0]["description"] = "已填写的现场事实"
    rec = normalize_record(rec, today="2026-03-31")
    rec["checklist_items"][0]["sub_items"][0]["status"] = "pass"
    rec = normalize_record(rec, today="2026-03-31")
    assert len(rec["nc_records"]) == 1
    assert rec["nc_records"][0]["description"] == "已填写的现场事实"


def test_review_decision_and_close_date(sample_template):
    rec = create_record_from_template(sample_template, "GCJL-2026-001", "测试工序", "2026-03-31", today="2026-03-31")
    rec["checklist_items"][0]["sub_items"][0]["status"] = "fail"
    rec = normalize_record(rec, today="2026-03-31")
    nc = rec["nc_records"][0]
    nc["review"] = {"decision": "accepted", "comment": "验证有效", "close_date": ""}
    rec = normalize_record(rec, today="2026-04-02")
    assert rec["nc_records"][0]["review"]["close_date"] == "2026-04-02"
    nc = rec["nc_records"][0]
    nc["review"] = {"decision": "rejected", "comment": "证据不足", "close_date": "2026-04-02"}
    rec = normalize_record(rec, today="2026-04-03")
    assert rec["nc_records"][0]["review"]["close_date"] == ""


def test_xml_roundtrip_is_lossless(sample_template, storage, sample_photo_bytes, signature_data_url):
    rec = build_sample_record(sample_template, storage, sample_photo_bytes, signature_data_url)
    xml_bytes = record_to_xml(rec)
    assert xml_bytes.startswith(b"<?xml")
    assert "siteaudit-typed-v1".encode() in xml_bytes
    back = xml_to_record(xml_bytes)
    assert back == rec
    # 空数组 / 空字符串 / 整数 / 布尔 / None 等类型无损
    tricky = {
        "schema_version": "1.0",
        "meta": {"record_id": "GCJL-2026-009", "empty": "", "n": 0, "f": 1.5, "b": True, "null": None, "arr": [], "nested": [{"x": "中文 & <xml>", "y": []}]},
    }
    assert xml_to_record(record_to_xml(tricky)) == tricky
    with pytest.raises(ParseError):
        xml_to_record(b"<WrongRoot/>")
    with pytest.raises(ParseError):
        decode_archive_bytes(b"{}", "bad.json")


def test_json_export_embeds_photos_and_import_restores(sample_template, tmp_path, sample_photo_bytes, signature_data_url):
    src = Storage(tmp_path / "source")
    rec = build_sample_record(sample_template, src, sample_photo_bytes, signature_data_url)
    assert len(rec["nc_records"][0]["photos_before"]) == 1
    raw_json = export_json_bytes(rec, src)
    bundle = json.loads(raw_json.decode("utf-8"))
    embedded = bundle["nc_records"][0]["photos_before"][0]["data"]
    assert base64.b64decode(embedded) == sample_photo_bytes
    # 签名图也随 JSON 保留
    assert bundle["meta"]["signature_images"]["leader"].startswith("data:")

    dst = Storage(tmp_path / "target")
    imported = import_archive_bytes(raw_json, "GCJL-2026-001.json", dst)
    assert imported["meta"]["record_id"] == "GCJL-2026-001"
    assert imported["meta"]["total_score"] == rec["meta"]["total_score"]
    assert imported["meta"]["signature_images"] == rec["meta"]["signature_images"]
    photo = imported["nc_records"][0]["photos_before"][0]
    assert "data" not in photo
    assert photo["filename"] == "现场照片_作业指导书.jpg"
    assert (dst.root / photo["path"]).read_bytes() == sample_photo_bytes
    assert imported["nc_records"][0]["description"] == rec["nc_records"][0]["description"]
    assert imported["nc_records"][0]["review"]["decision"] == "accepted"
    # 已存在 -> 冲突；覆盖导入成功
    with pytest.raises(ConflictError):
        import_archive_bytes(raw_json, "GCJL-2026-001.json", dst)
    again = import_archive_bytes(raw_json, "GCJL-2026-001.json", dst, overwrite=True)
    assert again["meta"]["record_id"] == "GCJL-2026-001"


def test_xml_import_restores_photos(sample_template, tmp_path, sample_photo_bytes):
    src = Storage(tmp_path / "src_xml")
    rec = build_sample_record(sample_template, src, sample_photo_bytes)
    # 纯结构转换不内嵌图片；跨电脑归档包必须使用 export_xml_bytes 才会携带照片数据
    assert b'<data type="string">' not in record_to_xml(rec)
    xml_bytes = export_xml_bytes(rec, src)
    assert b'<data type="string">' in xml_bytes
    dst = Storage(tmp_path / "dst_xml")
    imported = import_archive_bytes(xml_bytes, "GCJL-2026-001.xml", dst)
    assert imported["meta"]["total_score"] == rec["meta"]["total_score"]
    photo = imported["nc_records"][0]["photos_before"][0]
    assert (dst.root / photo["path"]).is_file()
    assert (dst.root / photo["path"]).read_bytes() == sample_photo_bytes
    assert len(imported["prev_unclosed_ncs"]) == 0


def test_unclosed_nc_extraction_and_archive_preview(sample_template, tmp_path, sample_photo_bytes):
    src = Storage(tmp_path / "src_prev")
    rec = build_sample_record(sample_template, src, sample_photo_bytes)
    # 测试数据中 nc1 已接受关闭，nc2 仍待评审
    unclosed = extract_unclosed_ncs(rec)
    assert [nc["nc_id"] for nc in unclosed] == ["NC-2026-001-02"]
    assert unclosed[0]["onsite_review"] == {"result": "pending", "note": "", "checked_at": "", "photos": []}
    preview = parse_archive_preview(export_json_bytes(rec, src), "prev.json")
    assert preview["record_id"] == "GCJL-2026-001"
    assert preview["unclosed_count"] == 1
    assert preview["unclosed_ncs"][0]["linked_sub_id"] == "2-1"
    # 带入新任务并保存复查结果
    new_rec = create_record_from_template(
        sample_template,
        "GCJL-2026-002",
        "品质部",
        "2026-04-10",
        prev_record_id=preview["record_id"],
        prev_unclosed_ncs=preview["unclosed_ncs"],
        today="2026-04-10",
    )
    assert len(new_rec["prev_unclosed_ncs"]) == 1
    new_rec["prev_unclosed_ncs"][0]["onsite_review"] = {"result": "closed", "note": "已验证", "checked_at": "2026-04-10"}
    new_rec = normalize_record(new_rec, today="2026-04-10")
    assert new_rec["prev_unclosed_ncs"][0]["onsite_review"]["result"] == "closed"
    assert new_rec["meta"]["prev_record_id"] == "GCJL-2026-001"
    summary = summarize_record(new_rec)
    assert summary["prev_unclosed_count"] == 1
    assert summary["max_total_score"] == 100
