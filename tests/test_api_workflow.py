# -*- coding: utf-8 -*-
from __future__ import annotations

import json


def _upload_template(client, sample_pdf_bytes):
    r = client.post("/api/templates/parse", files={"file": ("sample.pdf", sample_pdf_bytes, "application/pdf")})
    assert r.status_code == 200, r.text
    parsed = r.json()
    assert len(parsed["items"]) == 20
    parsed["name"] = "工序/部门过程监督检查记录"
    r = client.post("/api/templates", json=parsed)
    assert r.status_code == 200, r.text
    return r.json()


def test_health_and_system_info(client):
    assert client.get("/api/health").json()["status"] == "ok"
    info = client.get("/api/system/info").json()
    assert info["version"] == "0.4.0"
    assert info["word_template_exists"] is True
    assert "pdf_strategy" in info
    # 首页与离线静态资源
    r = client.get("/")
    assert r.status_code == 200 and "SiteAudit Local" in r.text
    assert client.get("/static/vendor/vue.global.prod.js").status_code == 200
    for css in ("base.css", "dashboard.css", "editor.css", "responsive.css"):
        assert client.get(f"/static/css/{css}").status_code == 200


def test_template_crud_and_validation(client, sample_pdf_bytes):
    tpl = _upload_template(client, sample_pdf_bytes)
    tid = tpl["template_id"]
    assert tpl["item_count"] == 20 and tpl["sub_count"] == 42 and tpl["max_total_score"] == 100
    assert len(client.get("/api/templates").json()) == 1
    # 更新：新增第 21 项
    tpl["items"].append({"item_no": 21, "max_score": 5, "sub_items": [{"text": "新增的第 21 项检查内容？"}]})
    r = client.put(f"/api/templates/{tid}", json=tpl)
    assert r.status_code == 200, r.text
    updated = r.json()
    assert updated["item_count"] == 21 and updated["max_total_score"] == 105
    assert updated["created_at"] == tpl["created_at"]
    # 重复序号校验
    bad = updated
    bad["items"].append({"item_no": 21, "max_score": 5, "sub_items": [{"text": "重复"}]})
    r = client.put(f"/api/templates/{tid}", json=bad)
    assert r.status_code == 422 and "重复" in r.json()["detail"]
    # 不支持的格式
    r = client.post("/api/templates/parse", files={"file": ("bad.txt", b"hello", "text/plain")})
    assert r.status_code == 422
    # 删除
    assert client.delete(f"/api/templates/{tid}").status_code == 200
    assert client.get(f"/api/templates/{tid}").status_code == 404


def test_full_record_workflow_via_api(client, sample_pdf_bytes, sample_photo_bytes, tmp_path):
    tpl = _upload_template(client, sample_pdf_bytes)
    tid = tpl["template_id"]

    # 创建第一个任务
    r = client.post("/api/records", json={"template_id": tid, "title_prefix": "精密加工一工序", "check_date": "2026-03-31"})
    assert r.status_code == 200, r.text
    rec = r.json()
    rid = rec["meta"]["record_id"]
    assert rid == "GCJL-2026-001"
    assert rec["meta"]["max_total_score"] == 100 and rec["meta"]["total_score"] == 0
    assert client.get("/api/records/next-id?year=2026").json()["record_id"] == "GCJL-2026-002"

    # 标记两个不符合子项 -> 自动生成两张 NC
    item1 = rec["checklist_items"][0]
    item1["sub_items"][1]["status"] = "fail"
    item1["sub_items"][0]["status"] = "pass"
    item1["score"] = 3
    item1["record_summary"] = "文件版本失效"
    item2 = rec["checklist_items"][1]
    item2["sub_items"][0]["status"] = "fail"
    r = client.put(f"/api/records/{rid}", json=rec)
    assert r.status_code == 200, r.text
    rec = r.json()
    assert rec["meta"]["total_score"] == 3
    assert [(n["nc_id"], n["linked_sub_id"]) for n in rec["nc_records"]] == [("NC-2026-001-01", "1-2"), ("NC-2026-001-02", "2-1")]

    # 上传照片并挂到第一张 NC
    r = client.post(f"/api/records/{rid}/photos?kind=before", files={"file": ("现场照片.jpg", sample_photo_bytes, "image/jpeg")})
    assert r.status_code == 200, r.text
    photo = r.json()["photo"]
    assert photo["path"].startswith(f"images/{rid}/") and photo["mime"] == "image/jpeg"
    assert client.get(f"/media/{photo['path'][7:]}").status_code == 200
    nc1 = rec["nc_records"][0]
    nc1["description"] = "作业指导书为旧版 A，现行版为 B。"
    nc1["severity"] = "严重"
    nc1["resp_dept"] = "精密加工一部"
    nc1["resp_person"] = "张工"
    nc1["due_date"] = "2026-04-05"
    nc1["photos_before"].append(photo)
    # 第二张 NC 保持空白，第一张接受关闭
    nc1["review"] = {"decision": "accepted", "comment": "验证关闭", "close_date": ""}
    r = client.put(f"/api/records/{rid}", json=rec)
    assert r.status_code == 200, r.text
    rec = r.json()
    assert rec["nc_records"][0]["review"]["close_date"]  # 自动记录关闭日期
    assert rec["nc_records"][0]["photos_before"][0]["path"] == photo["path"]

    # 非法图片 / 不存在记录
    r = client.post(f"/api/records/{rid}/photos?kind=before", files={"file": ("x.jpg", b"not image", "image/jpeg")})
    assert r.status_code == 422
    r = client.post("/api/records/GCJL-2026-999/photos?kind=before", files={"file": ("x.jpg", sample_photo_bytes, "image/jpeg")})
    assert r.status_code == 404
    # 不允许改记录编号
    bad = json.loads(json.dumps(rec))
    bad["meta"]["record_id"] = "GCJL-2026-777"
    assert client.put(f"/api/records/{rid}", json=bad).status_code == 422

    # 导出 4 种格式
    rj = client.get(f"/api/records/{rid}/export/json")
    assert rj.status_code == 200 and rj.headers["content-type"].startswith("application/json")
    bundle = rj.json()
    assert bundle["nc_records"][0]["photos_before"][0]["data"]
    rx = client.get(f"/api/records/{rid}/export/xml")
    assert rx.status_code == 200 and rx.content.startswith(b"<?xml")
    rdoc = client.get(f"/api/records/{rid}/export/docx")
    assert rdoc.status_code == 200 and rdoc.content[:2] == b"PK" and len(rdoc.content) > 20000
    assert "attachment" in rdoc.headers["content-disposition"]
    rpdf = client.get(f"/api/records/{rid}/export/pdf")
    assert rpdf.status_code == 200 and rpdf.content[:5] == b"%PDF-"
    assert rpdf.headers.get("x-pdf-engine") in ("word-com", "reportlab-fallback")

    # 上期归档解析：第二张 NC 仍待评审 -> 提取 1 项
    prev = client.post("/api/records/parse-archive", files={"file": ("prev.json", rj.content, "application/json")})
    assert prev.status_code == 200, prev.text
    preview = prev.json()
    assert preview["unclosed_count"] == 1
    assert preview["unclosed_ncs"][0]["nc_id"] == "NC-2026-001-02"

    # 创建第二个任务并带入上期遗留 NC
    r = client.post(
        "/api/records",
        json={
            "template_id": tid,
            "title_prefix": "品质部",
            "check_date": "2026-04-10",
            "prev_record_id": preview["record_id"],
            "prev_unclosed_ncs": preview["unclosed_ncs"],
        },
    )
    assert r.status_code == 200, r.text
    rec2 = r.json()
    assert rec2["meta"]["record_id"] == "GCJL-2026-002"
    assert rec2["meta"]["prev_record_id"] == "GCJL-2026-001"
    assert len(rec2["prev_unclosed_ncs"]) == 1
    assert rec2["prev_unclosed_ncs"][0]["onsite_review"]["result"] == "pending"
    rec2["prev_unclosed_ncs"][0]["onsite_review"] = {"result": "closed", "note": "现场复查已关闭", "checked_at": "2026-04-10"}
    r = client.put(f"/api/records/{rec2['meta']['record_id']}", json=rec2)
    assert r.status_code == 200
    assert r.json()["prev_unclosed_ncs"][0]["onsite_review"]["result"] == "closed"

    # 列表摘要
    listing = client.get("/api/records").json()
    assert listing["total"] == 2
    first = next(x for x in listing["records"] if x["record_id"] == rid)
    assert first["nc_count"] == 2 and first["open_nc_count"] == 1
    assert first["sub_counts"]["fail"] == 2

    # 导入冲突 -> 覆盖
    r = client.post("/api/records/import", files={"file": ("GCJL-2026-001.json", rj.content, "application/json")})
    assert r.status_code == 409 and r.json()["code"] == "record_exists"
    r = client.post(
        "/api/records/import",
        files={"file": ("GCJL-2026-001.json", rj.content, "application/json")},
        data={"overwrite": "true"},
    )
    assert r.status_code == 200, r.text
    restored = r.json()
    assert restored["meta"]["record_id"] == rid
    photo_path = restored["nc_records"][0]["photos_before"][0]["path"]
    assert client.get(f"/media/{photo_path[7:]}").status_code == 200

    # 删除记录
    assert client.delete(f"/api/records/{rid}").status_code == 200
    assert client.get(f"/api/records/{rid}").status_code == 404


def test_api_validation_errors(client):
    assert client.get("/api/templates/nonexistent").status_code == 404
    assert client.get("/api/records/GCJL-2026-999").status_code == 404
    assert client.post("/api/records", json={"template_id": "missing"}).status_code == 404
    assert client.post("/api/records", json={}).status_code == 422
    assert client.get("/api/records/..%2F..%2Fetc/export/json").status_code in (400, 404, 422)
