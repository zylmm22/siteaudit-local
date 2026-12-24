# -*- coding: utf-8 -*-
"""PDF 检查表解析（pdfplumber 线框表格）。"""
from __future__ import annotations

from io import BytesIO

import pdfplumber

from services.errors import ParseError
from services.parsers.common import (
    default_max_score_from_header,
    find_header,
    normalize_cell,
    rows_to_items,
)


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
    warnings: list[str] = []

    try:
        with pdf:
            if not pdf.pages:
                raise ParseError("PDF 中没有任何页面。")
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
                        data_rows = grid[header_idx + 1 :]
                    elif mapping is not None:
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
        raise ParseError("找到了表格，但未识别到包含“检查项目”“序号/分值”等列的表头。")

    items, item_warnings = rows_to_items(
        all_rows, mapping, default_max_score=default_max, unwrap_pdf=True, merge_continuations=True
    )
    warnings.extend(item_warnings)
    if not items:
        raise ParseError("表格中没有解析到有效检查项，请检查“检查项目”列是否有文字。")
    return items, warnings, default_max
