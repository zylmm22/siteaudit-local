# -*- coding: utf-8 -*-
from __future__ import annotations

import base64
import io
import json
import zipfile


from services.domain import create_record_from_template, normalize_record
from services.storage import Storage


def _mobile_record(template, today="2026-04-12"):
    rec = create_record_from_template(template, "GCJL-2026-007", "精密加工二工序", today, today=today)
    item = rec["checklist_items"][0]
    item["sub_items"][0]["status"] = "fail"
    item["score"] = 0
    rec = normalize_record(rec, today=today)
    nc = rec["nc_records"][0]
    nc["description"] = "手机端填写：作业指导书未放置在工位。"
    nc["severity"] = "严重"
    nc["resp_dept"] = "精密加工二部"
    nc["resp_person"] = "李工"
    nc["due_date"] = "2026-04-20"
    nc["photos_before"] = [{"id": "ph_mobile_01", "filename": "mobile_photo.jpg", "mime": "image/jpeg", "path": "images/mobile_photo.jpg", "caption": ""}]
    # 手机端 syncSummary() 会把关联 NC 摘要写入大项 record_summary
    rec["checklist_items"][0]["record_summary"] = "不符合：1-1；责任部门：精密加工二部；责任人：李工；整改期限：2026-04-20；现场照片 1 张"
    rec["meta"]["signatures"]["leader"] = "data:" + "image/png;base64,AAAA"  # 占位，真实测试用 fixture
    rec["prev_unclosed_ncs"] = [
        {
            "nc_id": "NC-2026-003-01",
            "source_record_id": "GCJL-2026-003",
            "severity": "一般",
            "description": "上期问题：量具标识脱落。",
            "resp_dept": "品质部",
            "resp_person": "王工",
            "onsite_review": {
                "result": "closed",
                "note": "手机端复查已整改",
                "checked_at": today,
                "photos": [{"id": "ph_prev_01", "filename": "prev_photo.jpg", "mime": "image/jpeg", "path": "images/prev_photo.jpg", "caption": ""}],
            },
        }
    ]
    return rec


def _make_zip(record, images: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("record.json", json.dumps(record, ensure_ascii=False))
        for name, data in images.items():
            zf.writestr("images/" + name, data)
    return buf.getvalue()


def test_mobile_pages_and_task_endpoints(client, sample_pdf_bytes, sample_template):
    # 静态入口：/mobile 重定向到 /mobile/，SW 与 manifest 可访问
    r = client.get("/mobile?task=GCJL-2026-001", follow_redirects=False)
    assert r.status_code == 307
    assert r.headers["location"].startswith("/mobile/?task=GCJL-2026-001")
    r = client.get("/mobile/")
    assert r.status_code == 200 and "mobile-app" in r.text
    r = client.get("/mobile/sw.js")
    assert r.status_code == 200 and "Service-Worker-Allowed" in r.headers and "siteaudit-mobile" in r.text
    r = client.get("/mobile/manifest.json")
    assert r.status_code == 200 and r.json()["start_url"] == "/mobile/"
    for path in ("/static/libs/jszip.min.js", "/static/libs/qrcode.min.js", "/static/libs/jsQR.js", "/static/mobile/db.js", "/static/mobile/mobile.js", "/static/mobile/icons/icon-192.png"):
        assert client.get(path).status_code == 200, path

    tpl = client.post("/api/templates", json=sample_template).json()
    rec = client.post("/api/records", json={"template_id": tpl["template_id"], "title_prefix": "精密加工一工序", "check_date": "2026-04-12"}).json()
    rid = rec["meta"]["record_id"]
    # 下发完整任务 JSON
    r = client.get(f"/api/mobile/task/{rid}")
    assert r.status_code == 200
    task = r.json()
    assert task["meta"]["record_id"] == rid and len(task["checklist_items"]) == 20
    assert "prev_unclosed_ncs" in task
    assert client.get("/api/mobile/task/GCJL-2026-999").status_code == 404
    # 手机入口链接与局域网 IP
    r = client.get(f"/api/mobile/link/{rid}")
    assert r.status_code == 200
    link = r.json()
    assert link["record_id"] == rid and link["lan_ip"]
    assert "/mobile/?task=" + rid in link["url"]
    assert link["http_url"].startswith("http://") and link["https_url"].startswith("https://")
    assert link["https_enabled"] is False  # TestClient 默认单端口 HTTP
    # 系统信息包含手机配置
    info = client.get("/api/system/info").json()
    assert info["http_port"] == 8000 and info["https_port"] == 8443 and info["mobile_path"] == "/mobile"
    # CA 证书可生成下载
    r = client.get("/api/mobile/ca.crt")
    assert r.status_code == 200 and b"BEGIN CERTIFICATE" in r.content


def test_sync_zip_creates_and_updates_with_photos_and_signatures(client, sample_template, sample_photo_bytes, signature_data_url):
    client.post("/api/templates", json=sample_template)
    rec = _mobile_record(sample_template)
    rec["meta"]["signatures"]["leader"] = signature_data_url
    zip_bytes = _make_zip(rec, {"mobile_photo.jpg": sample_photo_bytes, "prev_photo.jpg": sample_photo_bytes})
    # 首次回传：记录不存在 -> 新建
    r = client.post("/api/mobile/sync_upload", files={"file": ("GCJL-2026-007_mobile.zip", zip_bytes, "application/zip")})
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["ok"] is True and data["action"] == "created" and data["record_id"] == "GCJL-2026-007"
    stored = client.get("/api/records/GCJL-2026-007").json()
    # 手机端存入 meta.signatures 的签名 data URL 迁移到 signature_images
    assert stored["meta"]["signatures"]["leader"] == ""
    assert stored["meta"]["signature_images"]["leader"] == signature_data_url
    nc = stored["nc_records"][0]
    assert nc["description"].startswith("手机端填写")
    assert nc["severity"] == "严重" and nc["resp_dept"] == "精密加工二部"
    assert len(nc["photos_before"]) == 1
    photo = nc["photos_before"][0]
    assert photo["id"] == "ph_mobile_01" and photo["path"].startswith("images/GCJL-2026-007/")
    assert client.get("/media/" + photo["path"][7:]).content == sample_photo_bytes
    prev = stored["prev_unclosed_ncs"][0]
    assert prev["onsite_review"]["result"] == "closed" and prev["onsite_review"]["note"] == "手机端复查已整改"
    assert len(prev["onsite_review"]["photos"]) == 1
    assert client.get("/media/" + prev["onsite_review"]["photos"][0]["path"][7:]).content == sample_photo_bytes
    # 汇总信息同步
    item1 = stored["checklist_items"][0]
    assert "不符合：1-1" in item1["record_summary"]
    # 再次回传：更新已有记录
    rec["nc_records"][0]["description"] = "手机端补充：已增加现场照片并更新描述。"
    rec["nc_records"][0]["photos_before"][0]["path"] = "images/mobile_photo.jpg"
    rec["prev_unclosed_ncs"][0]["onsite_review"]["photos"][0]["path"] = "images/prev_photo.jpg"
    zip_bytes2 = _make_zip(rec, {"mobile_photo.jpg": sample_photo_bytes, "prev_photo.jpg": sample_photo_bytes})
    r = client.post("/api/mobile/sync_upload", files={"file": ("GCJL-2026-007_mobile.zip", zip_bytes2, "application/zip")})
    assert r.status_code == 200 and r.json()["action"] == "updated"
    updated = client.get("/api/records/GCJL-2026-007").json()
    assert updated["nc_records"][0]["description"].startswith("手机端补充")
    assert updated["meta"]["created_at"] == stored["meta"]["created_at"]
    # 更新后的手机端记录可直接导出带签名与照片的 Word / PDF
    docx = client.get("/api/records/GCJL-2026-007/export/docx")
    assert docx.status_code == 200 and docx.content[:2] == b"PK"
    pdf = client.get("/api/records/GCJL-2026-007/export/pdf")
    assert pdf.status_code == 200 and pdf.content[:5] == b"%PDF-"


def test_sync_form_json_plus_images(client, sample_template, sample_photo_bytes):
    client.post("/api/templates", json=sample_template)
    rec = _mobile_record(sample_template)
    rec["meta"]["signatures"]["leader"] = ""
    rec["prev_unclosed_ncs"] = []
    # 表单方式：record 字段 + images 文件（按文件名匹配 photo.path 的 basename）
    form_data = {"record": json.dumps(rec, ensure_ascii=False)}
    files = [("images", ("mobile_photo.jpg", sample_photo_bytes, "image/jpeg"))]
    r = client.post("/api/mobile/sync_upload", data=form_data, files=files)
    assert r.status_code == 200, r.text
    stored = client.get("/api/records/GCJL-2026-007").json()
    photo = stored["nc_records"][0]["photos_before"][0]
    assert client.get("/media/" + photo["path"][7:]).content == sample_photo_bytes
    # 内嵌 Base64 data 字段、不带图片文件也可还原
    rec2 = _mobile_record(sample_template)
    rec2["meta"]["record_id"] = "GCJL-2026-008"
    rec2["meta"]["signatures"]["leader"] = ""
    rec2["prev_unclosed_ncs"] = []
    rec2["nc_records"][0]["photos_before"] = [
        {"id": "ph_inline", "filename": "inline.jpg", "mime": "image/jpeg", "path": "images/inline.jpg", "data": base64.b64encode(sample_photo_bytes).decode("ascii")}
    ]
    r = client.post("/api/mobile/sync_upload", data={"record": json.dumps(rec2, ensure_ascii=False)})
    assert r.status_code == 200, r.text
    stored2 = client.get("/api/records/GCJL-2026-008").json()
    p2 = stored2["nc_records"][0]["photos_before"][0]
    assert client.get("/media/" + p2["path"][7:]).content == sample_photo_bytes


def test_sync_errors(client, sample_template, sample_photo_bytes):
    client.post("/api/templates", json=sample_template)
    rec = _mobile_record(sample_template)
    rec["meta"]["signatures"]["leader"] = ""
    rec["prev_unclosed_ncs"] = []
    # 缺少照片文件
    bad_zip = _make_zip(rec, {})
    r = client.post("/api/mobile/sync_upload", files={"file": ("bad_mobile.zip", bad_zip, "application/zip")})
    assert r.status_code == 422 and "缺少照片文件" in r.json()["detail"]
    # 非 zip / 空请求
    r = client.post("/api/mobile/sync_upload", files={"file": ("x.zip", b"not a zip", "application/zip")})
    assert r.status_code == 422
    r = client.post("/api/mobile/sync_upload")
    assert r.status_code == 422
    # zip 中没有 record.json
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("images/a.jpg", sample_photo_bytes)
    r = client.post("/api/mobile/sync_upload", files={"file": ("no_record.zip", buf.getvalue(), "application/zip")})
    assert r.status_code == 422 and "record.json" in r.json()["detail"]
    # 非法 JSON 表单
    r = client.post("/api/mobile/sync_upload", data={"record": "{bad json"})
    assert r.status_code == 422


def test_domain_prev_onsite_photos_roundtrip(sample_template, tmp_path, sample_photo_bytes, signature_data_url):
    from services.archive import export_json_bytes, import_archive_bytes

    src = Storage(tmp_path / "src")
    rec = _mobile_record(sample_template)
    rec["meta"]["signatures"]["leader"] = signature_data_url
    photo = src.save_image("GCJL-2026-007", sample_photo_bytes, "mobile_photo.jpg", photo_id="ph_mobile_01")
    prev_photo = src.save_image("GCJL-2026-007", sample_photo_bytes, "prev_photo.jpg", photo_id="ph_prev_01")
    rec["nc_records"][0]["photos_before"] = [photo]
    rec["prev_unclosed_ncs"][0]["onsite_review"]["photos"] = [prev_photo]
    rec = normalize_record(rec, today="2026-04-12")
    src.save_record(rec)
    assert rec["meta"]["signature_images"]["leader"] == signature_data_url
    assert len(rec["prev_unclosed_ncs"][0]["onsite_review"]["photos"]) == 1
    raw = export_json_bytes(rec, src)
    bundle = json.loads(raw.decode("utf-8"))
    assert bundle["prev_unclosed_ncs"][0]["onsite_review"]["photos"][0].get("data")
    dst = Storage(tmp_path / "dst")
    imported = import_archive_bytes(raw, "GCJL-2026-007.json", dst)
    onsite_photo = imported["prev_unclosed_ncs"][0]["onsite_review"]["photos"][0]
    assert (dst.root / onsite_photo["path"]).read_bytes() == sample_photo_bytes


def test_return_with_dropped_empty_nc_keeps_inline_photo_on_right_card(sample_template, tmp_path, sample_photo_bytes):
    from services.mobile_sync import sync_mobile_form

    st = Storage(tmp_path / "data")
    rec = create_record_from_template(sample_template, "GCJL-2026-030", "测试工序", "2026-04-12", today="2026-04-12")
    rec["checklist_items"][0]["sub_items"][0]["status"] = "fail"
    rec["checklist_items"][1]["sub_items"][0]["status"] = "fail"
    rec = st.save_record(normalize_record(rec, today="2026-04-12"))
    mob = json.loads(json.dumps(rec))
    # 手机把 1-1 改回符合但保留了空白 NC 卡片；第二张 NC 带内嵌照片
    mob["checklist_items"][0]["sub_items"][0]["status"] = "pass"
    mob["nc_records"][1]["description"] = "现场记录不完整"
    mob["nc_records"][1]["photos_before"] = [
        {
            "id": "ph_inline_1",
            "filename": "现场.jpg",
            "mime": "image/jpeg",
            "path": "images/GCJL-2026-030/inline.jpg",
            "caption": "",
            "data": "data:image/jpeg;base64," + base64.b64encode(sample_photo_bytes).decode("ascii"),
        }
    ]
    saved, action = sync_mobile_form(mob, [], st)
    assert action == "updated"
    assert [n["linked_sub_id"] for n in saved["nc_records"]] == ["2-1"]
    photo = saved["nc_records"][0]["photos_before"][0]
    assert photo["id"] == "ph_inline_1"
    assert st.resolve_photo_path(photo).read_bytes() == sample_photo_bytes


def test_mobile_return_keeps_newer_pc_ai_note(sample_template, tmp_path):
    from services.mobile_sync import sync_mobile_form

    st = Storage(tmp_path / "data")
    rec = create_record_from_template(sample_template, "GCJL-2026-031", "测试工序", "2026-04-12", today="2026-04-12")
    rec["checklist_items"][0]["sub_items"][0]["status"] = "fail"
    rec = normalize_record(rec, today="2026-04-12")
    rec["nc_records"][0]["description"] = "旧描述"
    rec["nc_records"][0]["ai_ocr_note"] = "旧 AI 备注"
    rec = st.save_record(normalize_record(rec, today="2026-04-12"))
    mob = json.loads(json.dumps(rec))  # 手机带回的是下发时的旧备注
    pc = st.get_record("GCJL-2026-031")
    pc["nc_records"][0]["ai_ocr_note"] = "PC 新 AI 备注"
    st.save_record(normalize_record(pc, today="2026-04-12"))
    mob["nc_records"][0]["description"] = "手机更新后的描述"
    saved, _ = sync_mobile_form(mob, [], st)
    nc = saved["nc_records"][0]
    assert nc["description"] == "手机更新后的描述"
    assert nc["ai_ocr_note"] == "PC 新 AI 备注"
