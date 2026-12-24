# -*- coding: utf-8 -*-
"""从上传的检查表原文档中尽量提取标题（PDF 元数据/首页文字、Word 属性/段落、Excel 首表顶部单元格）。"""
from __future__ import annotations

from io import BytesIO
from pathlib import PurePath

from services.title_rules import GENERIC_TITLE_KEYWORDS, clean_title_text


def _stem_hint(filename: str) -> str:
    stem = PurePath(str(filename or "").replace("\\", "/")).stem
    return clean_title_text(stem)


def _pick_line(lines: list[str]) -> str:
    candidates: list[str] = []
    for raw in lines:
        line = clean_title_text(raw)
        if not line or len(line) > 60:
            continue
        if len(line) < 2:
            continue
        # 跳过纯序号/表头/日期行
        if line in ("序号", "检查项目", "检查记录", "责任部门", "责任人", "分值", "分值（0-5）"):
            continue
        candidates.append(line)
        if any(k in line for k in ("过程监督", "监督检查", "检查记录", "调查表", "检查表", "考核办法", "点检表", "确认表", "评审表", "台账", "清单")):
            return line
    for line in candidates:
        if any(k in line for k in GENERIC_TITLE_KEYWORDS):
            return line
    return candidates[0] if candidates else ""


def _pdf_title(data: bytes) -> str:
    import pdfplumber

    with pdfplumber.open(BytesIO(data)) as pdf:
        meta = pdf.metadata or {}
        meta_title = clean_title_text(meta.get("Title") or meta.get("title") or "")
        if meta_title and len(meta_title) >= 2 and meta_title.lower() not in ("untitled", "无标题"):
            return meta_title
        lines: list[str] = []
        for page in pdf.pages[:2]:
            text = page.extract_text() or ""
            lines.extend(text.splitlines()[:20])
            if len(lines) >= 20:
                break
        return _pick_line(lines)


def _word_title(data: bytes) -> str:
    from docx import Document

    doc = Document(BytesIO(data))
    try:
        meta_title = clean_title_text(doc.core_properties.title or "")
        if meta_title and len(meta_title) >= 2 and not meta_title.lower().startswith("microsoft word"):
            return meta_title
    except Exception:
        pass
    lines = [p.text for p in doc.paragraphs if str(p.text or "").strip()]
    picked = _pick_line(lines[:12])
    if picked:
        return picked
    for table in doc.tables[:1]:
        for row in table.rows[:2]:
            for cell in row.cells[:3]:
                picked = _pick_line([cell.text])
                if picked:
                    return picked
    return ""


def _excel_title(data: bytes) -> str:
    from openpyxl import load_workbook

    wb = load_workbook(BytesIO(data), data_only=True, read_only=True)
    try:
        for ws in wb.worksheets[:1]:
            lines: list[str] = []
            for row in ws.iter_rows(min_row=1, max_row=min(8, ws.max_row or 1), max_col=min(6, ws.max_column or 1), values_only=True):
                for value in row:
                    if value is not None and str(value).strip():
                        lines.append(str(value))
            picked = _pick_line(lines)
            if picked:
                return picked
    finally:
        try:
            wb.close()
        except Exception:
            pass
    return ""


def extract_document_title(source_type: str, data: bytes, filename: str = "") -> str:
    """提取原文档标题，失败时回退为清理后的文件名（不含扩展名）。"""
    try:
        if source_type == "pdf":
            got = _pdf_title(data)
        elif source_type == "word":
            got = _word_title(data)
        elif source_type == "excel":
            got = _excel_title(data)
        else:
            got = ""
    except Exception:
        got = ""
    got = clean_title_text(got)
    if got:
        return got
    return _stem_hint(filename) or "检查表"
