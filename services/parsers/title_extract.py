# -*- coding: utf-8 -*-
"""从上传的检查表原文档中尽量提取标题（PDF 元数据/首页文字、Word 属性/段落、Excel 首表顶部单元格）。"""
from __future__ import annotations

import re
from io import BytesIO
from pathlib import PurePath

from services.title_rules import GENERIC_TITLE_KEYWORDS, clean_title_text

_COMPANY_ONLY_RE = re.compile(r"(?:有限责任公司|股份有限公司|有限公司|集团公司|集团|公司)$")
_STRONG_TITLE_KEYWORDS = (
    "过程监督", "监督检查", "检查记录", "调查表", "检查表", "考核办法", "点检表",
    "确认表", "评审表", "自评表", "台账", "清单",
)


def _stem_hint(filename: str) -> str:
    stem = PurePath(str(filename or "").replace("\\", "/")).stem
    return clean_title_text(stem)


def _looks_like_company(line: str) -> bool:
    """纯公司/集团名称（如 PDF 作者软件写入元数据 Title 的“北京XX有限公司”）不是文档标题。"""
    return bool(_COMPANY_ONLY_RE.search(str(line or "").strip()))


def _pick_line(lines: list[str]) -> str:
    candidates: list[str] = []
    for raw in lines:
        line = clean_title_text(raw)
        if not line or len(line) > 60:
            continue
        if len(line) < 2:
            continue
        # 跳过纯序号/表头行与题目问句（含“记录”等词的问题句不能被当作标题）
        if line in ("序号", "检查项目", "检查记录", "责任部门", "责任人", "分值", "分值（0-5）"):
            continue
        if line.endswith(("？", "?")) or _looks_like_company(line):
            continue
        candidates.append(line)
        if any(k in line for k in _STRONG_TITLE_KEYWORDS):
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
        lines: list[str] = []
        for page in pdf.pages[:2]:
            text = page.extract_text() or ""
            lines.extend(text.splitlines()[:20])
            if len(lines) >= 20:
                break
        page_pick = _pick_line(lines)
        meta_ok = bool(
            meta_title and 2 <= len(meta_title) <= 60
            and meta_title.lower() not in ("untitled", "无标题")
            and not _looks_like_company(meta_title)
            and not meta_title.endswith(("？", "?"))
        )
        # 元数据是公司名等无效标题时优先用正文标题；两者皆无时用文件名回退，不拿公司名冒充模板名
        if page_pick and (not meta_ok or _looks_like_company(meta_title)):
            return page_pick
        if meta_ok:
            return meta_title
        return page_pick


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
    from services.parsers.common import find_header

    wb = load_workbook(BytesIO(data), data_only=True, read_only=True)
    try:
        for ws in wb.worksheets[:1]:
            grid = [
                [str(v) if v is not None else "" for v in row]
                for row in ws.iter_rows(min_row=1, max_row=min(25, ws.max_row or 1), max_col=min(12, ws.max_column or 1), values_only=True)
            ]
            # 只扫描表格表头“上方”的行作为标题来源：若第 1 行就是表头则没有标题行，直接回退文件名
            header = find_header(grid, scan_rows=min(20, len(grid)))
            top_rows = grid[: header[0]] if header is not None else grid[: min(8, len(grid))]
            lines = [value.strip() for row in top_rows for value in row if value and value.strip()]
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
