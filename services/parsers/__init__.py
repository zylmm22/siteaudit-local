# -*- coding: utf-8 -*-
"""检查表模板解析统一入口。

支持格式：
- .pdf               pdfplumber 线框表格
- .docx              python-docx 表格
- .xlsx / .xlsm      openpyxl 表格

统一返回可直接进入“可编辑预览”的模板草稿：
{
  "name": "...", "source_filename": "...", "source_type": "pdf|word|excel",
  "default_max_score": 5, "items": [...], "warnings": [...]
}
"""
from __future__ import annotations

from pathlib import PurePath

from config import MAX_TEMPLATE_UPLOAD
from services.errors import ParseError
from services.parsers.excel_parser import parse_excel
from services.parsers.pdf_parser import parse_pdf
from services.parsers.title_extract import extract_document_title
from services.parsers.word_parser import parse_word
from services.storage import safe_filename
from services.title_rules import default_title_template, normalize_template_name


def parse_template_file(filename: str, data: bytes) -> dict:
    if len(data) > MAX_TEMPLATE_UPLOAD:
        raise ParseError(f"文件过大，检查表模板上传上限为 {MAX_TEMPLATE_UPLOAD // 1024 // 1024}MB。")
    original = safe_filename(filename, "checklist")
    ext = PurePath(original).suffix.lower()
    if ext == ".pdf":
        source_type = "pdf"
        items, warnings, default_max = parse_pdf(data)
    elif ext == ".docx":
        source_type = "word"
        items, warnings, default_max = parse_word(data)
    elif ext in (".xlsx", ".xlsm"):
        source_type = "excel"
        items, warnings, default_max = parse_excel(data)
    elif ext in (".doc", ".xls"):
        raise ParseError(f"暂不支持旧版 {ext} 格式，请用 Office/WPS 另存为 {ext}x 后再上传。")
    else:
        raise ParseError("不支持的检查表格式，请上传 .pdf、.docx、.xlsx 或 .xlsm 文件。")

    # 第 4 阶段修复 5：自动提取原文档标题/文件名作为模板名称，不再硬编码“工序/部门过程监督检查记录”
    title_hint = extract_document_title(source_type, data, original)
    template_name = normalize_template_name(title_hint, PurePath(original).stem)
    return {
        "name": title_hint or PurePath(original).stem.strip() or "未命名检查表",
        "template_name": template_name,
        "title_template": default_title_template(template_name),
        "source_filename": original,
        "source_type": source_type,
        "default_max_score": default_max,
        "items": items,
        "warnings": warnings,
    }
