# -*- coding: utf-8 -*-
"""Excel (.xlsx / .xlsm) 检查表解析（openpyxl）。"""
from __future__ import annotations

from datetime import date, datetime
from io import BytesIO

from openpyxl import load_workbook

from services.errors import ParseError
from services.parsers.common import (
    find_layout,
    normalize_cell,
    renumber_items_if_needed,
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
        # read_only 模式不暴露 merged_cells（纵向合并影响评分项合并），因此保留完整模式；
        # 解压体积/压缩比已由 parse_template_file 的 zip 预检在上游限制。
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
            grid: list[list[str]] = []
            row_styles: list[dict] = []
            for row_cells in ws.iter_rows(min_row=1, max_row=max_row, min_col=1, max_col=max_col):
                vals: list[str] = []
                bold = False
                fill = False
                max_sz = 0.0
                for cell in row_cells:
                    vals.append(_cell_text(cell.value))
                    if cell.value is None:
                        continue
                    font = cell.font
                    if font is not None:
                        if font.bold:
                            bold = True
                        try:
                            sz = float(font.sz or 0)
                        except (TypeError, ValueError):
                            sz = 0.0
                        if sz > max_sz:
                            max_sz = sz
                    fl = cell.fill
                    try:
                        if fl is not None and getattr(fl, "fill_type", None) not in (None, "none"):
                            fg = getattr(fl, "fg_color", None)
                            rgb = getattr(fg, "rgb", None) if fg is not None else None
                            if isinstance(rgb, str) and rgb.upper() not in ("00000000", "FFFFFFFF"):
                                fill = True
                    except Exception:
                        pass
                grid.append(vals)
                row_styles.append({"bold": bold, "large": max_sz >= 13, "fill": fill, "font_size": max_sz})
            # 合并单元格：仅对“同一行内的横向合并”填充值保持列对齐；
            # 纵向合并的后续行保持空值，交由 rows_to_items 的续行规则合并回上一评分项。
            for merged in ws.merged_cells.ranges:
                if merged.min_row > max_row or merged.min_col > max_col or merged.min_row < 1:
                    continue
                top_left = grid[merged.min_row - 1][merged.min_col - 1]
                if not top_left:
                    continue
                for c in range(merged.min_col, min(merged.max_col, max_col) + 1):
                    if c != merged.min_col:
                        grid[merged.min_row - 1][c - 1] = top_left
            layout = find_layout(grid, row_styles=row_styles, scan_rows=min(20, len(grid)))
            if layout is None:
                continue
            found_header = True
            header_idx = layout["header_idx"]
            mapping = layout["mapping"]
            sheet_default = layout["default_max_score"]
            default_max = sheet_default
            items, item_warnings = rows_to_items(
                grid[header_idx + 1 :],
                mapping,
                default_max_score=sheet_default,
                unwrap_pdf=False,
                merge_continuations=True,
                row_styles=row_styles[header_idx + 1 :],
                initial_section=layout["initial_section"],
                initial_category=layout["initial_category"],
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
        raise ParseError(
            "未在 Excel 中找到可识别的检查表表头：需要包含“检查项目/检查内容”等题目列，"
            "或包含“评分/得分/分值”等评分列（支持 A/B/C 分类 + 每题单独评分的调查表）。"
        )
    if not all_items:
        raise ParseError("Excel 表格中没有解析到有效检查项，请检查“检查项目”列是否有文字。")
    if renumber_items_if_needed(all_items):
        warnings.append(f"多个工作表的检查项序号存在重复，已统一重排为 1..{len(all_items)}。")
    return all_items, warnings, default_max
