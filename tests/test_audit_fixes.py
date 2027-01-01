# -*- coding: utf-8 -*-
"""ponytail-audit 审计问题逐条修复的回归测试（全部离线、使用临时数据目录）。"""
from __future__ import annotations

import base64
import copy
import io
from pathlib import Path

import pytest
from PIL import Image

from services import ai_service
from services.domain import create_record_from_template, normalize_record, normalize_template
from services.mobile_sync import sync_mobile_form
from services.receipts import merge_receipts
from services.storage import Storage


@pytest.fixture()
def mini_template() -> dict:
    raw = {
        "name": "迷你检查表",
        "items": [
            {"item_no": 1, "max_score": 5, "sub_items": [{"text": "子项 1？"}, {"text": "子项 2？"}]},
            {"item_no": 2, "max_score": 5, "sub_items": [{"text": "子项 3？"}]},
        ],
    }
    return normalize_template(raw, "tpl_mini_audit")


def _jpeg_bytes(color: str = "red") -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (40, 30), color).save(buf, "JPEG")
    return buf.getvalue()


def _make_saved_record(storage: Storage, tpl: dict, rid: str = "GCJL-2026-501", fail_sub: int = 0) -> dict:
    rec = create_record_from_template(tpl, rid, "测试工序", "2026-04-10", today="2026-04-10")
    if fail_sub is not None:
        rec["checklist_items"][0]["sub_items"][fail_sub]["status"] = "fail"
    rec = normalize_record(rec, today="2026-04-10")
    return storage.save_record(rec)


# --------------------------------------------------------------------------- #1 AI 写回只合并 AI 字段
def test_fix1_ai_analyze_preserves_edits_during_inference(storage, mini_template, monkeypatch):
    rec = _make_saved_record(storage, mini_template, fail_sub=None)
    photo = storage.save_image(rec["meta"]["record_id"], _jpeg_bytes(), "p.jpg")
    cur = storage.get_record(rec["meta"]["record_id"])
    cur["checklist_items"][0]["photos"] = [photo]
    storage.save_record(cur)

    def slow_ocr(_raw):
        # 模拟 AI 推理期间 PC 保存了检查记录摘要和得分、手机/其它端加了新 NC
        other = storage.get_record(rec["meta"]["record_id"])
        other["checklist_items"][0]["record_summary"] = "推理期间人工写入"
        other["checklist_items"][0]["score"] = 5
        storage.save_record(other)
        return {"text": "有效期至 2027-05-01", "confidence": 0.9, "blocks": [], "elapsed_ms": 5}

    monkeypatch.setattr(ai_service, "run_ocr", slow_ocr)
    out = ai_service.analyze_record_photo(
        storage,
        rec["meta"]["record_id"],
        {"target_type": "item", "item_no": 1, "photo_id": photo["id"], "mode": "ocr_verify"},
    )
    assert "有效期至 2027-05-01" in out["note"]
    on_disk = storage.get_record(rec["meta"]["record_id"])
    assert on_disk["checklist_items"][0]["record_summary"] == "推理期间人工写入"
    assert on_disk["checklist_items"][0]["score"] == 5
    assert on_disk["checklist_items"][0]["ai_ocr_note"] == out["note"]
    assert on_disk["checklist_items"][0]["photos"][0]["ai_modes"] == ["ocr_verify"]


# --------------------------------------------------------------------------- #2 手机回传合并不覆盖 PC 整改/评审
def test_fix2_mobile_sync_preserves_pc_rectification_review_and_photo_files(storage, mini_template, sample_photo_bytes):
    rid = "GCJL-2026-502"
    pc_base = _make_saved_record(storage, mini_template, rid=rid, fail_sub=0)
    nc_id = pc_base["nc_records"][0]["nc_id"]
    # 手机拉取时的旧快照
    phone_snapshot = copy.deepcopy(pc_base)

    # 拉取后 PC 端导入回执、评审关闭，并写了检查项 AI 参考
    pc_rec = copy.deepcopy(pc_base)
    pc_rec["nc_records"][0]["rectification"].update({"measures": "已按品质部回执整改", "finish_date": "2026-04-12", "resp_sign": "王工"})
    pc_rec["nc_records"][0]["review"].update({"decision": "accepted", "close_date": "2026-04-13"})
    pc_rec["checklist_items"][0]["ai_ocr_note"] = "PC 端 OCR 参考结论"
    storage.save_record(pc_rec)

    # 手机离线修改 NC 描述并拍了一张整改前照片后回传
    mob = phone_snapshot
    mob["nc_records"][0]["description"] = "手机补充的现场不符合描述"
    mob["nc_records"][0]["photos_before"] = [
        {
            "id": "ph_new_mob_1",
            "filename": "mob1.jpg",
            "mime": "image/jpeg",
            "path": "images/mob1.jpg",
            "data": base64.b64encode(sample_photo_bytes).decode("ascii"),
        }
    ]
    updated, action = sync_mobile_form(mob, [], storage)
    assert action == "updated"
    nc = updated["nc_records"][0]
    assert nc["description"] == "手机补充的现场不符合描述"
    assert nc["rectification"]["measures"] == "已按品质部回执整改"
    assert nc["review"]["decision"] == "accepted" and nc["review"]["close_date"] == "2026-04-13"
    assert updated["checklist_items"][0]["ai_ocr_note"] == "PC 端 OCR 参考结论"
    assert len(nc["photos_before"]) == 1

    # 再次回传同一份手机数据：复用已落盘照片，图片目录文件数不增长
    img_dir = storage.images_dir / rid
    files_after_first = len(list(img_dir.iterdir()))
    updated2, _ = sync_mobile_form(mob, [], storage)
    assert len(list(img_dir.iterdir())) == files_after_first
    assert updated2["nc_records"][0]["rectification"]["measures"] == "已按品质部回执整改"


# --------------------------------------------------------------------------- #3 版本冲突 409 防陈旧 PUT 覆盖
def test_fix3_stale_put_revision_conflict_returns_409(client, mini_template):
    tpl = client.post("/api/templates", json=mini_template).json()
    rec = client.post("/api/records", json={"template_id": tpl["template_id"], "title_prefix": "车间A", "check_date": "2026-04-10"}).json()
    rid = rec["meta"]["record_id"]
    stale_copy = copy.deepcopy(rec)
    assert rec["meta"]["revision"] >= 1

    # 另一客户端（如手机回传后的 PC 操作）基于最新版本修改并成功保存
    fresh = client.get(f"/api/records/{rid}").json()
    fresh["checklist_items"][0]["record_summary"] = "另一端的新修改"
    r_ok = client.put(f"/api/records/{rid}", json=fresh)
    assert r_ok.status_code == 200, r_ok.text
    assert r_ok.json()["meta"]["revision"] > stale_copy["meta"]["revision"]

    # 旧快照带着旧 revision 全量 PUT -> 409，且服务器内容不被覆盖
    stale_copy["title_prefix"] = "旧页面标题覆盖"
    r_conflict = client.put(f"/api/records/{rid}", json=stale_copy)
    assert r_conflict.status_code == 409, r_conflict.text
    assert r_conflict.json()["code"] == "revision_conflict"
    assert client.get(f"/api/records/{rid}").json()["checklist_items"][0]["record_summary"] == "另一端的新修改"


# --------------------------------------------------------------------------- #11 重复 nc_id 自动去重
def test_fix11_duplicate_nc_ids_reassigned_and_receipt_targets_one(storage, mini_template):
    rec = _make_saved_record(storage, mini_template, rid="GCJL-2026-503", fail_sub=0)
    work = copy.deepcopy(rec)
    dup = copy.deepcopy(work["nc_records"][0])
    dup["linked_sub_id"] = "1-2"
    work["checklist_items"][0]["sub_items"][1]["status"] = "fail"
    work["nc_records"] = [work["nc_records"][0], dup]
    norm = normalize_record(work)
    ids = [n["nc_id"] for n in norm["nc_records"]]
    assert len(ids) == len(set(ids)) == 2
    storage.save_record(norm)

    import json

    receipt = {
        "format": "siteaudit-rectify-v1",
        "record_id": rec["meta"]["record_id"],
        "rectifications": [{"nc_id": ids[0], "measures": "只更新第一张", "finish_date": "2026-04-12", "photos_after": [], "resp_sign": ""}],
    }
    out = merge_receipts(storage, rec["meta"]["record_id"], [("r.json", json.dumps(receipt).encode("utf-8"))])
    matched = [n for n in out["record"]["nc_records"] if n["nc_id"] == ids[0]]
    other = [n for n in out["record"]["nc_records"] if n["nc_id"] == ids[1]]
    assert matched[0]["rectification"]["measures"] == "只更新第一张"
    assert other[0]["rectification"]["measures"] == ""


# --------------------------------------------------------------------------- #4 局域网令牌与 Origin 防跨站
def test_fix4_lan_token_required_and_origin_checked(client):
    from fastapi.testclient import TestClient

    app = client.app
    token = app.state.auth_token

    async def lan_app(scope, receive, send):
        if scope["type"] == "http":
            scope = dict(scope)
            scope["client"] = ("192.168.1.77", 54321)
        await app(scope, receive, send)

    lan = TestClient(lan_app)
    # 局域网未带 token：读、写、删均 401；健康检查和 CA 证书保持公开
    assert lan.get("/api/records").status_code == 401
    assert lan.get("/media/GCJL-2026-001/x.jpg").status_code == 401
    assert lan.delete("/api/records/ANY-001").status_code == 401
    assert lan.get("/api/health").status_code == 200
    # 带 token（请求头或查询参数）可正常访问
    assert lan.get("/api/records", headers={"X-SiteAudit-Token": token}).status_code == 200
    assert lan.get(f"/api/records?token={token}").status_code == 200
    # 错误 token 拒绝
    assert lan.get("/api/records", headers={"X-SiteAudit-Token": "wrong-token-value-123456"}).status_code == 401

    # 本机回环（TestClient 默认回环标识）免 token，但带外网 Origin 的请求被拒绝
    assert client.get("/api/records").status_code == 200
    bad_origin = client.post(
        "/api/records/import",
        headers={"Origin": "https://evil.example.com"},
        files={"file": ("a.json", b"{}", "application/json")},
    )
    assert bad_origin.status_code == 403 and bad_origin.json()["code"] == "origin_forbidden"
    # 通配 CORS 不再对任意外网 Origin 返回 *
    r_cors = client.get("/api/records", headers={"Origin": "https://evil.example.com"})
    assert r_cors.status_code == 403
    r_local_cors = client.get("/api/records", headers={"Origin": "http://192.168.1.20:8000"})
    assert r_local_cors.status_code == 200
    assert r_local_cors.headers.get("access-control-allow-origin") != "*"


# --------------------------------------------------------------------------- #5 CA 重建与密钥错配自动重签
def test_fix5_ensure_cert_resigns_leaf_when_ca_or_keys_mismatch(tmp_path):
    from cryptography import x509
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import padding, rsa
    from services.https_cert import ensure_cert

    cert_dir = tmp_path / "certs"
    ensure_cert(str(cert_dir))

    # 场景 A：ca-key.pem 丢失 -> 生成新 CA，旧 server.crt 必须重签并能被新 CA 验签通过
    (cert_dir / "ca-key.pem").unlink()
    ensure_cert(str(cert_dir))
    ca_cert = x509.load_pem_x509_certificate((cert_dir / "ca.crt").read_bytes())
    srv_cert = x509.load_pem_x509_certificate((cert_dir / "server.crt").read_bytes())
    ca_cert.public_key().verify(
        srv_cert.signature, srv_cert.tbs_certificate_bytes, padding.PKCS1v15(), srv_cert.signature_hash_algorithm
    )

    # 场景 B：ca.crt 被换成另一个 CA（主题名完全相同），ensure_cert 也应重签服务器证书
    new_ca_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    (cert_dir / "ca-key.pem").write_bytes(
        new_ca_key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.TraditionalOpenSSL, serialization.NoEncryption())
    )
    # ca-key 与 ca.crt 不配对 -> 下次 ensure_cert 应重建整套一致 CA 与 leaf
    ensure_cert(str(cert_dir))
    ca_key = serialization.load_pem_private_key((cert_dir / "ca-key.pem").read_bytes(), password=None)
    ca_cert2 = x509.load_pem_x509_certificate((cert_dir / "ca.crt").read_bytes())
    assert ca_cert2.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo) == (
        ca_key.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    )
    ca_cert2.public_key().verify(
        x509.load_pem_x509_certificate((cert_dir / "server.crt").read_bytes()).signature,
        x509.load_pem_x509_certificate((cert_dir / "server.crt").read_bytes()).tbs_certificate_bytes,
        padding.PKCS1v15(),
        srv_cert.signature_hash_algorithm,
    )


# --------------------------------------------------------------------------- #6 标题提取不误取公司名/问句
def test_fix6_title_extraction_ignores_company_metadata_and_question_lines(tmp_path):
    from services.parsers.title_extract import extract_document_title
    from services.parsers import parse_template_file

    pdf = Path("检查表样式/《生产过程监督检查考核办法》表单(1).pdf")
    if not pdf.is_file():
        pytest.skip("缺少《生产过程监督检查考核办法》样例 PDF")
    got = extract_document_title("pdf", pdf.read_bytes(), pdf.name)
    assert "有限公司" not in got
    parsed = parse_template_file(pdf.name, pdf.read_bytes())
    assert parsed["template_name"] == "过程监督检查记录"

    # Excel 第 1 行就是表头（无独立标题行）：不能拿含“记录”的 B1 题目当标题，回退文件名
    xlsx = Path("检查表样式/供方调查表（）通用.xlsx")
    if xlsx.is_file():
        p2 = parse_template_file(xlsx.name, xlsx.read_bytes())
        assert len(p2["name"]) <= 20 and "技术-B1" not in p2["name"]
        assert p2["template_name"] != p2["items"][0]["raw_text"][:40]


# --------------------------------------------------------------------------- #7 Excel 纵向合并单元格不翻倍满分
def test_fix7_excel_vertical_merge_keeps_single_item_score():
    from openpyxl import Workbook
    from services.parsers import parse_template_file

    wb = Workbook()
    ws = wb.active
    ws.append(["序号", "分值", "检查项目", "检查记录"])
    ws.append([1, 5, "设备点检要求？", ""])
    ws.append([None, None, "安全防护措施要求？", ""])
    ws.merge_cells("A2:A3")
    ws.merge_cells("B2:B3")
    # 另一个完全合并整行的 5 分项
    ws.append([2, 5, "工装定置摆放要求？", ""])
    ws.append([None, None, None, ""])
    ws.merge_cells("A4:A5")
    ws.merge_cells("B4:B5")
    ws.merge_cells("C4:C5")
    buf = io.BytesIO()
    wb.save(buf)

    res = parse_template_file("merged.xlsx", buf.getvalue())
    assert len(res["items"]) == 2, res["items"]
    assert sum(it["max_score"] for it in res["items"]) == 10
    assert res["items"][0]["item_no"] == 1 and res["items"][1]["item_no"] == 2
    texts = res["items"][0]["raw_text"]
    assert "设备点检要求" in texts and "安全防护措施要求" in texts


# --------------------------------------------------------------------------- #8 PDF 无序号列不并项 + 不同网格表不错列
def test_fix8_pdf_without_item_no_column_keeps_rows_separate():
    from services.parsers.common import header_mapping, rows_to_items

    rows = [["检查项目", "分值"], ["第一项问题A？", "5"], ["第二项问题B？", "5"], ["第三项问题C？", "5"]]
    mapping = header_mapping(rows[0])
    items, _ = rows_to_items(rows[1:], mapping, merge_continuations=True)
    assert len(items) == 3

    # 构造真实 PDF（reportlab 线框表格）验证端到端 parse_pdf
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.cidfonts import UnicodeCIDFont
    from reportlab.platypus import SimpleDocTemplate, Table, TableStyle
    from reportlab.lib import colors
    from services.parsers.pdf_parser import parse_pdf

    pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"))
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=landscape(A4))
    t = Table([["检查项目", "分值"], ["第一项问题A？", "5"], ["第二项问题B？", "5"]], colWidths=[300, 60])
    t.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 0.8, colors.black),
        ("FONTNAME", (0, 0), (-1, -1), "STSong-Light"),
    ]))
    doc.build([t])
    parsed_items, _, _ = parse_pdf(buf.getvalue())
    assert len(parsed_items) == 2


# --------------------------------------------------------------------------- #9 导出非阻塞、独立 Word 实例、临时文件清理
def test_fix9_export_runs_in_threadpool_uses_dispatch_ex_and_cleans_files(client, mini_template, monkeypatch, tmp_path):
    import inspect
    import sys
    import types
    from fastapi.routing import APIRoute
    import services.pdf_exporter as pe

    # 导出路由不再是 async def（FastAPI 会自动放进线程池）
    for route in client.app.routes:
        if isinstance(route, APIRoute) and "/export/" in route.path:
            assert not inspect.iscoroutinefunction(route.endpoint), f"{route.path} 仍是 async def 会阻塞事件循环"

    # 单元验证 _convert_docx_to_pdf_word 使用 DispatchEx 独立实例、CoInitialize，且只退出自己的 Word 实例
    events = []

    class FakeDoc:
        def SaveAs(self, path, FileFormat):
            events.append(("saveas", FileFormat))
            Path(path).write_bytes(b"%PDF-1.4 fake")

        def Close(self, code):
            events.append(("doc_close", code))

    class FakeWord:
        Visible = True
        DisplayAlerts = 1

        def __init__(self):
            self.Documents = types.SimpleNamespace(Open=lambda p, ReadOnly: FakeDoc())

        def Quit(self):
            events.append(("word_quit",))

    def fake_dispatch_ex(name):
        events.append(("dispatch_ex", name))
        return FakeWord()

    fake_pythoncom = types.SimpleNamespace(
        CoInitialize=lambda: events.append(("co_init",)),
        CoUninitialize=lambda: events.append(("co_uninit",)),
    )
    fake_win32com = types.ModuleType("win32com")
    fake_win32com_client = types.ModuleType("win32com.client")
    fake_win32com_client.DispatchEx = fake_dispatch_ex
    fake_win32com.client = fake_win32com_client
    monkeypatch.setitem(sys.modules, "pythoncom", fake_pythoncom)
    monkeypatch.setitem(sys.modules, "win32com", fake_win32com)
    monkeypatch.setitem(sys.modules, "win32com.client", fake_win32com_client)

    out_pdf = tmp_path / "word.pdf"
    pe._convert_docx_to_pdf_word(tmp_path / "in.docx", out_pdf)
    assert out_pdf.read_bytes().startswith(b"%PDF-")
    assert ("dispatch_ex", "Word.Application") in events and ("word_quit",) in events
    assert events.index(("co_init",)) < events.index(("dispatch_ex", "Word.Application"))
    assert events[-1] == ("co_uninit",)

    # API 导出完成后临时 PDF 被 BackgroundTask 清理（不互相覆盖也不残留）
    tpl = client.post("/api/templates", json=mini_template).json()
    rec = client.post("/api/records", json={"template_id": tpl["template_id"], "title_prefix": "A", "check_date": "2026-04-10"}).json()
    rid = rec["meta"]["record_id"]
    for _ in range(2):
        r = client.get(f"/api/records/{rid}/export/pdf?engine=fallback")
        assert r.status_code == 200 and r.content.startswith(b"%PDF-")
    leftover = list(client.app.state.storage.exports_dir.glob(f"{rid}/*.pdf"))
    assert leftover == [], f"导出临时文件未清理：{leftover}"

    # 直接并发 export_pdf 生成的路径互不冲突
    from concurrent.futures import ThreadPoolExecutor
    storage = client.app.state.storage
    disk_rec = storage.get_record(rid)
    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(pe.export_pdf, disk_rec, storage, tmp_path / "conc", "fallback")
        f2 = pool.submit(pe.export_pdf, disk_rec, storage, tmp_path / "conc", "fallback")
    p1, _ = f1.result()
    p2, _ = f2.result()
    assert p1 != p2 and p1.is_file() and p2.is_file()


# --------------------------------------------------------------------------- #10 检查项照片与上期复查照片进入 Word/PDF
def test_fix10_item_and_prev_onsite_photos_embedded_in_word_and_pdf(storage, tmp_path, mini_template, sample_photo_bytes, monkeypatch):
    from docx import Document
    from services.docx_exporter import render_docx
    from services.pdf_exporter import render_pdf_fallback

    rec = _make_saved_record(storage, mini_template, rid="GCJL-2026-504", fail_sub=0)
    item_photo = storage.save_image(rec["meta"]["record_id"], sample_photo_bytes, "item1.jpg")
    onsite_photo = storage.save_image(rec["meta"]["record_id"], sample_photo_bytes, "prev1.jpg")
    rec["checklist_items"][0]["photos"] = [item_photo]
    rec["prev_unclosed_ncs"] = [
        {
            "nc_id": "PREV-01",
            "source_record_id": "GCJL-2025-099",
            "description": "上期未关闭",
            "onsite_review": {"result": "open", "note": "现场核查", "checked_at": "2026-04-10", "photos": [onsite_photo]},
        }
    ]
    rec = normalize_record(rec)
    storage.save_record(rec)

    docx_path = tmp_path / "with_item_photos.docx"
    render_docx(rec, storage, docx_path)
    doc = Document(str(docx_path))
    main_cell = doc.tables[1].rows[1].cells[3]
    prev_cell = doc.tables[3].rows[1].cells[5]
    assert main_cell._tc.xpath(".//w:drawing"), "检查项照片未嵌入主表检查记录单元格"
    assert prev_cell._tc.xpath(".//w:drawing"), "上期复查现场照片未嵌入上期复查表单元格"

    import services.pdf_exporter as pe

    calls = []
    orig = pe._grid_rl_image

    def spy(photos, *args, **kwargs):
        if photos:
            calls.append(len(photos))
        return orig(photos, *args, **kwargs)

    monkeypatch.setattr(pe, "_grid_rl_image", spy)
    render_pdf_fallback(rec, storage, tmp_path / "with_item_photos.pdf")
    assert calls.count(1) >= 2, f"PDF 未嵌入检查项/上期复查照片：{calls}"


# --------------------------------------------------------------------------- #12 归档导入跨记录照片复制与删除清理
def test_fix12_import_copies_referenced_photo_and_delete_cleans_exports(storage, mini_template, sample_photo_bytes):
    import json
    from services.archive import import_archive_bytes

    rid_a, rid_b = "GCJL-2026-510", "GCJL-2026-511"
    rec_a = _make_saved_record(storage, mini_template, rid=rid_a)
    rec_b = _make_saved_record(storage, mini_template, rid=rid_b)
    ph_a = storage.save_image(rid_a, sample_photo_bytes, "a.jpg")

    archive_b = copy.deepcopy(rec_b)
    archive_b["checklist_items"][0]["photos"] = [copy.deepcopy(ph_a)]  # 无 data，只有 A 的路径
    archive_b["meta"]["record_id"] = rid_b
    import_archive_bytes(json.dumps(archive_b).encode("utf-8"), "b.json", storage, overwrite=True)
    imported_b = storage.get_record(rid_b)
    path_b = imported_b["checklist_items"][0]["photos"][0]["path"]
    assert path_b.startswith(f"images/{rid_b}/"), f"未复制到 B 目录：{path_b}"

    # 创建导出缓存目录并验证删除 A 不破坏 B，且清理 A 的导出目录
    exp_a = storage.export_dir_for(rid_a)
    (exp_a / "old.pdf").write_bytes(b"%PDF")
    storage.delete_record(rid_a)
    assert not exp_a.exists()
    assert (storage.root / path_b).is_file()


# --------------------------------------------------------------------------- #13 供方调查表 PDF 回退解析
def test_fix13_supplier_survey_pdf_fallback_parse():
    from services.parsers import parse_template_file

    pdf = Path("检查表样式/供方调查表（通用）.pdf")
    if not pdf.is_file():
        pytest.skip("缺少供方调查表（通用）.pdf 样例")
    res = parse_template_file(pdf.name, pdf.read_bytes())
    assert len(res["items"]) == 46
    assert [it["item_no"] for it in res["items"]] == list(range(1, 47))
    assert all(it["max_score"] == 4 for it in res["items"])
    assert sum(it["max_score"] for it in res["items"]) == 184
    assert all(it["sub_items"] for it in res["items"])
    assert any("供方调查" in w for w in res["warnings"])
    assert "有限公司" not in res["name"]


# --------------------------------------------------------------------------- #14 整改页只恢复已修改草稿
def test_fix14_rectify_template_draft_restores_only_touched():
    html = Path("templates/rectify_template.html").read_text(encoding="utf-8")
    start = html.index("function restoreDraft()")
    block = html[start : start + 900]
    assert "if (!touched" in block
    assert "state.touched[id] = true" in block


# --------------------------------------------------------------------------- #16 记录摘要缓存按 mtime 失效且列表不返回大字段
def test_fix16_list_record_summaries_cache_and_invalidation(client, mini_template):
    tpl = client.post("/api/templates", json=mini_template).json()
    rec = client.post("/api/records", json={"template_id": tpl["template_id"], "title_prefix": "缓存测试", "check_date": "2026-04-10"}).json()
    rid = rec["meta"]["record_id"]
    storage = client.app.state.storage

    s1 = storage.list_record_summaries()
    assert s1[0]["record_id"] == rid and "checklist_items" not in s1[0] and "signature_images" not in s1[0]
    # 修改记录后 mtime 变化 -> 缓存失效，摘要反映新值
    rec["checklist_items"][0]["score"] = 5
    r = client.put(f"/api/records/{rid}", json=rec)
    assert r.status_code == 200
    s2 = client.get("/api/records").json()["records"]
    assert s2[0]["total_score"] == 5
    info = client.get("/api/system/info").json()
    assert info["counts"] == {"templates": 1, "records": 1}


# --------------------------------------------------------------------------- #13 供方调查表 PDF 回退解析
def test_fix13_supplier_survey_pdf_fallback_parse():
    from services.parsers import parse_template_file

    pdf = Path("检查表样式/供方调查表（通用）.pdf")
    if not pdf.is_file():
        pytest.skip("缺少供方调查表（通用）.pdf 样例")
    res = parse_template_file(pdf.name, pdf.read_bytes())
    assert len(res["items"]) == 46
    assert [it["item_no"] for it in res["items"]] == list(range(1, 47))
    assert all(it["max_score"] == 4 for it in res["items"])
    assert sum(it["max_score"] for it in res["items"]) == 184
    assert all(it["sub_items"] for it in res["items"])
    assert any("供方调查" in w for w in res["warnings"])
    assert "有限公司" not in res["name"]


# --------------------------------------------------------------------------- #14 整改页只恢复已修改草稿
def test_fix14_rectify_template_draft_restores_only_touched():
    html = Path("templates/rectify_template.html").read_text(encoding="utf-8")
    start = html.index("function restoreDraft()")
    block = html[start : start + 900]
    assert "if (!touched" in block
    assert "state.touched[id] = true" in block


# --------------------------------------------------------------------------- #16 记录摘要缓存按 mtime 失效且列表不返回大字段
def test_fix16_list_record_summaries_cache_and_invalidation(client, mini_template):
    tpl = client.post("/api/templates", json=mini_template).json()
    rec = client.post("/api/records", json={"template_id": tpl["template_id"], "title_prefix": "缓存测试", "check_date": "2026-04-10"}).json()
    rid = rec["meta"]["record_id"]
    storage = client.app.state.storage

    s1 = storage.list_record_summaries()
    assert s1[0]["record_id"] == rid and "checklist_items" not in s1[0] and "signature_images" not in s1[0]
    # 修改记录后 mtime 变化 -> 缓存失效，摘要反映新值
    rec["checklist_items"][0]["score"] = 5
    r = client.put(f"/api/records/{rid}", json=rec)
    assert r.status_code == 200
    s2 = client.get("/api/records").json()["records"]
    assert s2[0]["total_score"] == 5
    info = client.get("/api/system/info").json()
    assert info["counts"] == {"templates": 1, "records": 1}
