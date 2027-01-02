# -*- coding: utf-8 -*-
from __future__ import annotations

import zipfile

import pytest
from docx import Document
from pypdf import PdfReader

from conftest import build_sample_record
from config import WORD_TEMPLATE_PATH
from services.domain import normalize_record
from services.docx_exporter import render_docx
from services.errors import ExportError
from services.pdf_exporter import export_pdf, render_pdf_fallback
from services.storage import Storage


def test_word_template_exists_and_has_placeholders():
    assert WORD_TEMPLATE_PATH.is_file()
    with zipfile.ZipFile(WORD_TEMPLATE_PATH) as z:
        xml = z.read("word/document.xml").decode("utf-8")
    for marker in (
        "{{ title }}",
        "{%tr for item in items %}",
        "{%tr endfor %}",
        "检查组组长签字：",
        "检查组副组长签字：",
        "检查组成员签字：",
        "被检查人签字：",
        "附件：不符合项（NC）及整改闭环追踪表",
    ):
        assert marker in xml, marker


def test_render_docx_with_photos_signature_and_appendix(sample_template, tmp_path, sample_photo_bytes, signature_data_url):
    storage = Storage(tmp_path / "data")
    rec = build_sample_record(sample_template, storage, sample_photo_bytes, signature_data_url)
    out = tmp_path / "out" / "record.docx"
    path = render_docx(rec, storage, out)
    assert path == out and out.stat().st_size > 20000

    with zipfile.ZipFile(out) as z:
        xml = z.read("word/document.xml").decode("utf-8")
        media = [n for n in z.namelist() if n.startswith("word/media/")]
    assert "{{" not in xml and "{%" not in xml and "}}" not in xml
    assert xml.count("<w:drawing>") >= 4  # 组长签名 + 3 张现场照片
    # 测试里三张照片字节完全相同，Word 可复用同一个 media 文件；至少应有签名 PNG 与照片 JPG
    assert len(media) >= 2
    assert "附件：不符合项（NC）及整改闭环追踪表" in xml
    assert "NC-2026-001-01" in xml and "NC-2026-001-02" in xml

    doc = Document(str(out))
    # 签字区沿用原始检查表版式：段落而不是单独的大表格；表序仍为主表、NC 附件表、上期复查表
    assert len(doc.tables) == 3
    leader_para = next(p for p in doc.paragraphs if p.text.startswith("检查组组长签字："))
    assert "检查组副组长签字：" in leader_para.text
    assert leader_para._p.xpath(".//w:drawing")  # 组长手写签名内嵌在标签后
    members_para = next(p for p in doc.paragraphs if p.text.startswith("检查组成员签字："))
    auditee_para = next(p for p in doc.paragraphs if p.text.startswith("被检查人签字："))
    assert members_para.text == "检查组成员签字："  # 组员未录姓名
    assert auditee_para.text == "被检查人签字： 张工"  # 被检查人仅录姓名：文字兜底
    main = doc.tables[0]
    assert len(main.rows) == len(sample_template["items"]) + 2  # 表头 + 检查项 + 检查得分
    assert [c.text for c in main.rows[0].cells][:2] == ["序号", "分值\n（0-5）"]
    first_row = main.rows[1]
    assert first_row.cells[0].text == "1"
    assert first_row.cells[1].text == "3"
    assert "现场是否有文件指导生产？\n现场执行文件是否完整有效、为受控版本？" in first_row.cells[2].text
    assert "NC-2026-001-01" in first_row.cells[3].text
    assert first_row.cells[4].text == "精密加工一部"
    assert first_row.cells[5].text == "张工"
    assert "满分 100 分" in main.rows[-1].cells[3].text
    # 附件追踪表包含 NC 事实、照片/整改/评审文字
    nc_table = doc.tables[1]
    nc_text = "\n".join(c.text for row in nc_table.rows for c in row.cells)
    assert "作业指导书为 A 版" in nc_text
    assert "收回旧版文件" in nc_text
    assert "接受关闭" in nc_text
    assert "待整改 / 待评审" in nc_text
    # 上期复查表：无遗留时给出空态
    prev_table = doc.tables[2]
    assert "本期无上期遗留未关闭项" in "\n".join(c.text for row in prev_table.rows for c in row.cells)


def test_render_docx_with_prev_ncs(sample_template, tmp_path):
    storage = Storage(tmp_path / "data_prev")
    rec = build_sample_record(sample_template, storage)
    rec["prev_unclosed_ncs"] = [
        {
            "nc_id": "NC-2025-012-01",
            "source_record_id": "GCJL-2025-012",
            "severity": "一般",
            "description": "上期问题：量具超期未校准。",
            "resp_dept": "品质部",
            "resp_person": "王工",
            "due_date": "2026-03-01",
            "rectification": {"measures": "送检并更换标签", "finish_date": "2026-02-20", "photos_after": [], "resp_sign": "王工"},
            "review": {"decision": "rejected", "comment": "需补充校准证书", "close_date": ""},
            "onsite_review": {"result": "open", "note": "现场仍有一把旧标签量具", "checked_at": "2026-03-31"},
        }
    ]
    rec["meta"]["prev_record_id"] = "GCJL-2025-012"
    rec = normalize_record(rec, today="2026-03-31")
    storage.save_record(rec)
    out = tmp_path / "prev.docx"
    render_docx(rec, storage, out)
    doc = Document(str(out))
    prev_text = "\n".join(c.text for row in doc.tables[2].rows for c in row.cells)
    assert "NC-2025-012-01" in prev_text
    assert "量具超期未校准" in prev_text
    assert "仍未关闭" in prev_text
    assert "现场仍有一把旧标签量具" in prev_text
    assert "本期无上期遗留未关闭项" not in prev_text


def test_word_and_pdf_signature_table_scales_with_signer_count(sample_template, tmp_path, signature_data_url):
    storage = Storage(tmp_path / "data_multi_sig")
    rec = build_sample_record(sample_template, storage, signature=signature_data_url)
    rec["meta"]["signers"] = {
        "leader": [
            {"id": "sg-l1", "name": "李组长", "image": signature_data_url},
            {"id": "sg-l2", "name": "王组长", "image": signature_data_url},
        ],
        "members": [
            {"id": "sg-m1", "name": "丁一", "image": ""},
            {"id": "sg-m2", "name": "丁二", "image": signature_data_url},
            {"id": "sg-m3", "name": "丁三", "image": ""},
        ],
        "auditee": [
            {"id": "sg-a1", "name": "张工", "image": signature_data_url},
            {"id": "sg-a2", "name": "赵工", "image": ""},
        ],
    }
    rec = normalize_record(rec, today="2026-03-31")
    storage.save_record(rec)

    out = tmp_path / "multi.docx"
    render_docx(rec, storage, out)
    doc = Document(str(out))
    # 沿用原始检查表版式：不新增签字表格，标签仍各出现一次
    assert len(doc.tables) == 3
    sig_paras = [p for p in doc.paragraphs if "签字：" in p.text]
    sig_text = "\n".join(p.text for p in sig_paras)
    assert sig_text.count("检查组组长签字：") == 1 and sig_text.count("检查组副组长签字：") == 1
    assert sig_text.count("检查组成员签字：") == 1 and sig_text.count("被检查人签字：") == 1
    leader_para = next(p for p in sig_paras if p.text.startswith("检查组组长签字："))
    members_para = next(p for p in sig_paras if p.text.startswith("检查组成员签字："))
    auditee_para = next(p for p in sig_paras if p.text.startswith("被检查人签字："))
    # 组长 2 位都有手写图：同一标签后内嵌 2 张图；副组长为空只留标签
    assert len(leader_para._p.xpath(".//w:drawing")) == 2
    # 组员：丁二有手写图，丁一/丁三为待签文字兜底，姓名只写一次
    assert len(members_para._p.xpath(".//w:drawing")) == 1
    assert members_para.text.startswith("检查组成员签字：") and "丁一" in members_para.text and "丁三" in members_para.text
    assert members_para.text.count("丁一") == 1 and members_para.text.count("丁三") == 1
    # 被检查人：张工有手写图，赵工为待签文字兜底
    assert len(auditee_para._p.xpath(".//w:drawing")) == 1
    assert auditee_para.text.startswith("被检查人签字：") and auditee_para.text.strip().endswith("赵工")
    assert auditee_para.text.count("赵工") == 1
    assert "李组长" not in sig_text and "王组长" not in sig_text and "丁二" not in sig_text and "张工" not in sig_text

    pdf = tmp_path / "multi.pdf"
    render_pdf_fallback(rec, storage, pdf)
    text = "\n".join((page.extract_text() or "") for page in PdfReader(str(pdf)).pages)
    assert text.count("检查组组长签字：") == 1 and text.count("检查组副组长签字：") == 1
    assert text.count("检查组成员签字：") == 1 and text.count("被检查人签字：") == 1
    for name in ("丁一", "丁三", "赵工"):
        assert text.count(name) == 1, name


def test_pdf_fallback_renders_full_document(sample_template, tmp_path, sample_photo_bytes, signature_data_url):
    storage = Storage(tmp_path / "data_pdf")
    rec = build_sample_record(sample_template, storage, sample_photo_bytes, signature_data_url)
    outdir = tmp_path / "exports"
    path, engine = export_pdf(rec, storage, outdir, engine="auto")
    assert engine in ("reportlab-fallback", "word-com")
    assert path.is_file() and path.stat().st_size > 20000
    assert path.read_bytes()[:5] == b"%PDF-"
    reader = PdfReader(str(path))
    assert len(reader.pages) >= 3
    text = "\n".join((p.extract_text() or "") for p in reader.pages)
    assert "精密加工一工序过程监督检查记录" in text
    assert "GCJL-2026-001" in text
    assert "NC-2026-001-01" in text
    assert "附件" in text
    assert "满分 100 分" in text


def test_pdf_fallback_handles_empty_ncs_and_prev(sample_template, tmp_path):
    from services.domain import create_record_from_template, normalize_record

    storage = Storage(tmp_path / "data_pdf2")
    rec = create_record_from_template(sample_template, "GCJL-2026-003", "", "2026-04-01", today="2026-04-01")
    rec["prev_unclosed_ncs"] = [
        {
            "nc_id": "NC-2025-001-01",
            "source_record_id": "GCJL-2025-001",
            "description": "上期未关闭项",
            "rectification": {"measures": "已整改"},
            "review": {"decision": "pending"},
            "onsite_review": {"result": "closed", "note": "复查通过"},
        }
    ]
    rec = normalize_record(rec, today="2026-04-01")
    storage.save_record(rec)
    path = tmp_path / "empty.pdf"
    render_pdf_fallback(rec, storage, path)
    text = "\n".join((p.extract_text() or "") for p in PdfReader(str(path)).pages)
    assert "本期检查未发现不符合项" in text
    assert "NC-2025-001-01" in text
    assert "已整改关闭" in text


def test_pdf_engine_word_unavailable_on_non_windows(sample_template, tmp_path, monkeypatch):
    import services.pdf_exporter as pdf_exporter

    storage = Storage(tmp_path / "data_word")
    rec = build_sample_record(sample_template, storage)
    monkeypatch.setattr(pdf_exporter.sys, "platform", "linux")
    with pytest.raises(ExportError) as exc:
        export_pdf(rec, storage, tmp_path / "out", engine="word")
    assert exc.value.status_code == 503
    with pytest.raises(ExportError):
        export_pdf(rec, storage, tmp_path / "out", engine="invalid")
