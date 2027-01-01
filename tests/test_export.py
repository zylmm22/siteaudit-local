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
        "{%tr for row in signature_rows %}",
        "{{ row[0].caption }}",
        "{%tr endfor %}",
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
    assert len(doc.tables) == 4
    sig_table = doc.tables[0]
    assert len(sig_table.rows) == 2
    assert "检查组组长 · 李组长" in sig_table.cell(0, 0).text
    assert sig_table.cell(0, 0)._tc.xpath(".//w:drawing")
    main = doc.tables[1]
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
    nc_table = doc.tables[2]
    nc_text = "\n".join(c.text for row in nc_table.rows for c in row.cells)
    assert "作业指导书为 A 版" in nc_text
    assert "收回旧版文件" in nc_text
    assert "接受关闭" in nc_text
    assert "待整改 / 待评审" in nc_text
    # 上期复查表：无遗留时给出空态
    prev_table = doc.tables[3]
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
    prev_text = "\n".join(c.text for row in doc.tables[3].rows for c in row.cells)
    assert "NC-2025-012-01" in prev_text
    assert "量具超期未校准" in prev_text
    assert "仍未关闭" in prev_text
    assert "现场仍有一把旧标签量具" in prev_text
    assert "本期无上期遗留未关闭项" not in prev_text


def test_word_and_pdf_signature_table_scales_with_signer_count(sample_template, tmp_path, signature_data_url):
    storage = Storage(tmp_path / "data_multi_sig")
    rec = build_sample_record(sample_template, storage, signature=signature_data_url)
    rec["meta"]["signatures"].update(
        {
            "leader": "李组长、王组长",
            "deputy": "",
            "members": "丁一、丁二、丁三",
            "auditee": "张工、赵工",
        }
    )
    rec["meta"]["signature_images"] = {
        "leader": [signature_data_url, signature_data_url],
        "members": ["", signature_data_url, ""],
        "auditee": [signature_data_url, ""],
    }
    rec = normalize_record(rec, today="2026-03-31")
    storage.save_record(rec)

    out = tmp_path / "multi.docx"
    render_docx(rec, storage, out)
    doc = Document(str(out))
    # 只按实际已签图片排表：组长 2 + 副组长空白 1 + 组员 1 + 被检查人 1 = 5 格，共 3 行。
    assert len(doc.tables[0].rows) == 3
    sig_text = "\n".join(cell.text for row in doc.tables[0].rows for cell in row.cells)
    for name in ("李组长", "王组长", "丁二", "张工"):
        assert name in sig_text
    for unsigned in ("丁一", "丁三", "赵工"):
        assert unsigned not in sig_text
    assert len(doc.tables[0]._element.xpath(".//w:drawing")) >= 3

    pdf = tmp_path / "multi.pdf"
    render_pdf_fallback(rec, storage, pdf)
    text = "\n".join((page.extract_text() or "") for page in PdfReader(str(pdf)).pages)
    for name in ("李组长", "王组长", "丁二", "张工"):
        assert name in text
    for unsigned in ("丁一", "丁三", "赵工"):
        assert unsigned not in text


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
