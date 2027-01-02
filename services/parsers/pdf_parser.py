# -*- coding: utf-8 -*-
"""PDF 检查表解析（pdfplumber 线框表格）。"""
from __future__ import annotations

import re
from io import BytesIO

import pdfplumber

from services.errors import ParseError
from services.parsers.common import (
    default_max_score_from_header,
    find_header,
    normalize_cell,
    rows_to_items,
    split_questions,
    unwrap_pdf_lines,
)


_SECTION_LINE_RE = re.compile(r"^(?:[A-Z]\s*[\.、．]\s*\S+|\S{1,10}部分)$")
MAX_PDF_PAGES = 120


def _try_parse_supplier_survey(pdf: pdfplumber.PDF) -> tuple[list[dict], int] | None:
    """供方调查/供应商自评表回退解析：4 列网格 [序号, 题目, 评分(空), 描述]，序号各小节重复。

    仅提取编号数字开头且评分列为空的题目行（跳过表头“评分/简单描述”与分节标题行），
    重新按 1..N 顺序编号，默认单项满分按评分规则（如 0~4）推断。
    """
    first_text = pdf.pages[0].extract_text() or "" if pdf.pages else ""
    scale = [int(m) for m in re.findall(r"(?:^|\s)(\d{1,2})\s*=", first_text) if 1 <= int(m) <= 100]
    default_max = max(scale) if scale else 5

    items: list[dict] = []
    for page in pdf.pages:
        for table in page.extract_tables() or []:
            for raw_row in table or []:
                row = [normalize_cell(c) for c in raw_row]
                c0 = row[0].strip() if row else ""
                txt = row[1].strip() if len(row) > 1 else ""
                col2 = row[2].strip() if len(row) > 2 else ""
                if not txt:
                    continue
                if re.fullmatch(r"\d{1,3}", c0) and len(txt) >= 4 and not col2:
                    sub_texts = split_questions(unwrap_pdf_lines(txt))
                    if not sub_texts:
                        continue
                    seq = len(items) + 1
                    items.append(
                        {
                            "item_no": seq,
                            "max_score": default_max,
                            "raw_text": "\n".join(sub_texts),
                            "sub_items": [{"sub_id": f"{seq}-{i}", "text": t} for i, t in enumerate(sub_texts, start=1)],
                        }
                    )
                elif not c0 and items and len(txt) >= 6 and not _SECTION_LINE_RE.match(txt) and "评分" not in txt and "简单描述" not in txt:
                    # 跨页/跨段无编号续行：合并回上一题
                    cont = split_questions(unwrap_pdf_lines(txt))
                    if cont:
                        prev = items[-1]
                        merged = [s["text"] for s in prev["sub_items"]] + cont
                        prev["sub_items"] = [{"sub_id": f"{prev['item_no']}-{i}", "text": t} for i, t in enumerate(merged, start=1)]
                        prev["raw_text"] = "\n".join(merged)
    if len(items) < 5:
        return None
    return items, default_max


def parse_pdf(data: bytes) -> tuple[list[dict], list[str], int]:
    """解析 PDF，返回 (items, warnings, default_max_score)。"""
    if not data:
        raise ParseError("上传的 PDF 文件为空。")
    try:
        pdf = pdfplumber.open(BytesIO(data))
    except Exception as exc:
        raise ParseError("无法打开 PDF 文件，请确认文件未损坏且未加密。") from exc

    all_rows: list[list[str]] = []
    mapping: dict[str, int] | None = None
    default_max = 5
    found_table = False
    found_header = False
    mapped_col_count: int | None = None
    warnings: list[str] = []

    try:
        with pdf:
            if not pdf.pages:
                raise ParseError("PDF 中没有任何页面。")
            if len(pdf.pages) > MAX_PDF_PAGES:
                raise ParseError(f"PDF 页数过多（{len(pdf.pages)} 页，上限 {MAX_PDF_PAGES} 页），请拆分后再上传。")
            for page_index, page in enumerate(pdf.pages, start=1):
                try:
                    tables = page.extract_tables()
                except Exception as exc:
                    warnings.append(f"第 {page_index} 页表格提取失败，已跳过：{exc}")
                    continue
                for table in tables:
                    if not table:
                        continue
                    grid = [[normalize_cell(c) for c in row] for row in table if row]
                    if not grid:
                        continue
                    found_table = True
                    header = find_header(grid, scan_rows=min(8, len(grid)))
                    if header is not None:
                        header_idx, mapping = header
                        found_header = True
                        default_max = default_max_score_from_header(grid[header_idx], mapping)
                        mapped_col_count = max(len(r) for r in grid[: header_idx + 1]) if header_idx >= 0 else len(grid[0])
                        data_rows = grid[header_idx + 1 :]
                    elif mapping is not None and mapped_col_count is not None and max(len(r) for r in grid) == mapped_col_count:
                        # 跨页续表列网格一致才复用上一表头映射，避免把不同结构的表格串列
                        data_rows = grid
                    else:
                        continue
                    all_rows.extend(data_rows)
    except ParseError:
        raise
    except Exception as exc:
        raise ParseError(f"解析 PDF 时发生错误：{exc}") from exc

    if not found_table:
        raise ParseError(
            "未在 PDF 中识别到表格。请确认上传的是带表格线、可选中文字的检查表（扫描图片版 PDF 需等第 3 阶段 OCR）。"
        )
    if not found_header or mapping is None:
        with pdfplumber.open(BytesIO(data)) as pdf_retry:
            survey = _try_parse_supplier_survey(pdf_retry)
        if survey is not None:
            items, survey_max = survey
            warnings.append(
                f"已按供方调查/供应商自评表结构解析（共 {len(items)} 题，原表各小节序号重复已统一顺延为 1..{len(items)}，"
                f"单项默认满分 {survey_max} 分），请在预览中核对分值后保存。"
            )
            return items, warnings, survey_max
        raise ParseError("找到了表格，但未识别到包含“检查项目”“序号/分值”等列的表头。")

    items, item_warnings = rows_to_items(
        all_rows, mapping, default_max_score=default_max, unwrap_pdf=True, merge_continuations=True
    )
    warnings.extend(item_warnings)
    if not items:
        raise ParseError("表格中没有解析到有效检查项，请检查“检查项目”列是否有文字。")
    return items, warnings, default_max
