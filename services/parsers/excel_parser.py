# -*- coding: utf-8 -*-
"""Excel (.xlsx / .xlsm) 检查表解析（openpyxl）。"""
from __future__ import annotations

from datetime import date, datetime
from io import BytesIO

from openpyxl import load_workbook

from services.errors import ParseError
from services.parsers.common import (
    default_max_score_from_header,
    find_header,
    normalize_cell,
    rows_to_items,
)


def _cell_text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d")
    if isinstance(value, date):
        return value.isoformat()
    return normalize_cell(value)


def parse_excel(data: bytes) -> tuple[list[dict], list[str], int]:
    if not data:
        raise ParseError("上传的 Excel 文件为空。")
    try:
        wb = load_workbook(BytesIO(data), data_only=True, read_only=False)
    except Exception as exc:
        raise ParseError("无法打开 Excel 文件，请确认为 .xlsx / .xlsm 格式（旧版 .xls 请先另存为 .xlsx）。") from exc

    all_items: list[dict] = []
    warnings: list[str] = []
    found_header = False
    default_max = 5

    try:
        for ws in wb.worksheets:
            if ws.max_row < 2 or ws.max_column < 2:
                continue
            max_row = min(ws.max_row, 5000)
            max_col = min(ws.max_column, 60)
            grid = [
                [_cell_text(ws.cell(row=r, column=c).value) for c in range(1, max_col + 1)]
                for r in range(1, max_row + 1)
            ]
            # 展开合并单元格：把左上角的值填到整个合并区域，保证表头/项目文本不错列
            for merged in ws.merged_cells.ranges:
                if merged.min_row > max_row or merged.min_col > max_col:
                    continue
                top_left = grid[merged.min_row - 1][merged.min_col - 1]
                if not top_left:
                    continue
                for r in range(merged.min_row, min(merged.max_row, max_row) + 1):
                    for c in range(merged.min_col, min(merged.max_col, max_col) + 1):
                        if r != merged.min_row or c != merged.min_col:
                            grid[r - 1][c - 1] = top_left
            header = find_header(grid, scan_rows=min(20, len(grid)))
            if header is None:
                continue
            found_header = True
            header_idx, mapping = header
            sheet_default = default_max_score_from_header(grid[header_idx], mapping)
            default_max = sheet_default
            items, item_warnings = rows_to_items(
                grid[header_idx + 1 :], mapping, default_max_score=sheet_default, unwrap_pdf=False
            )
            if items:
                all_items.extend(items)
            for w in item_warnings:
                text = f"工作表“{ws.title}”：{w}" if len(wb.worksheets) > 1 else w
                if text not in warnings:
                    warnings.append(text)
    finally:
        wb.close()

    if not found_header:
        raise ParseError("未在 Excel 中找到包含“检查项目”“序号/分值”等表头的表格。")
    if not all_items:
        raise ParseError("Excel 表格中没有解析到有效检查项，请检查“检查项目”列是否有文字。")
    return all_items, warnings, default_max
