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

import zipfile
from io import BytesIO
from pathlib import PurePath

from config import MAX_TEMPLATE_UPLOAD
from services.errors import ParseError
from services.parsers.excel_parser import parse_excel
from services.parsers.pdf_parser import parse_pdf
from services.parsers.title_extract import extract_document_title
from services.parsers.word_parser import parse_word
from services.storage import safe_filename
from services.title_rules import default_title_template, normalize_template_name

# Office 文档（zip 容器）解压预算：防止 30MB 以内的高压缩比 XML 在工作簿/文档解析时耗尽内存。
MAX_OFFICE_MEMBERS = 2000
MAX_OFFICE_UNCOMPRESSED = 120 * 1024 * 1024
MAX_OFFICE_SINGLE_MEMBER = 48 * 1024 * 1024
MAX_OFFICE_RATIO = 250


def _preflight_office_zip(data: bytes, label: str) -> None:
    try:
        zf = zipfile.ZipFile(BytesIO(data))
    except zipfile.BadZipFile as exc:
        raise ParseError(f"无法打开 {label} 文件：不是有效的 Office Open XML 压缩包。") from exc
    try:
        infos = [i for i in zf.infolist() if not i.is_dir()]
        if len(infos) > MAX_OFFICE_MEMBERS:
            raise ParseError(f"{label} 文件内部成员过多（{len(infos)} 个），已拒绝解析。")
        total = 0
        for info in infos:
            size = max(0, int(info.file_size or 0))
            compressed = max(1, int(info.compress_size or 1))
            total += size
            if total > MAX_OFFICE_UNCOMPRESSED:
                raise ParseError(f"{label} 文件解压后体积过大（超过 {MAX_OFFICE_UNCOMPRESSED // 1024 // 1024}MB），已拒绝解析。")
            if size > MAX_OFFICE_SINGLE_MEMBER:
                raise ParseError(f"{label} 文件内部单个部件过大（{info.filename}），已拒绝解析。")
            if size > 8 * 1024 * 1024 and size / compressed > MAX_OFFICE_RATIO:
                raise ParseError(f"{label} 文件内部压缩比异常（{info.filename}），疑似压缩炸弹，已拒绝解析。")
    finally:
        zf.close()


def parse_template_file(filename: str, data: bytes) -> dict:
    if len(data) > MAX_TEMPLATE_UPLOAD:
        raise ParseError(f"文件过大，检查表模板上传上限为 {MAX_TEMPLATE_UPLOAD // 1024 // 1024}MB。")
    original = safe_filename(filename, "checklist")
    ext = PurePath(original).suffix.lower()
    if ext in (".docx", ".xlsx", ".xlsm"):
        _preflight_office_zip(data, "Word" if ext == ".docx" else "Excel")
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
