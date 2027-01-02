# -*- coding: utf-8 -*-
"""Word (.docx) 检查表解析（python-docx）。

直接遍历 w:tc 单元格，根据 gridSpan / vMerge 还原真实网格列位置，
避免合并单元格导致的列错位。
"""
from __future__ import annotations

from io import BytesIO

from docx import Document
from docx.oxml.ns import qn

from services.errors import ParseError
from services.parsers.common import (
    find_layout,
    renumber_items_if_needed,
    rows_to_items,
)


def _tc_to_text(tc) -> str:
    """提取单元格内文本，保留段落与手工换行。"""
    paragraphs: list[str] = []
    for p in tc.findall(qn("w:p")):
        buf: list[str] = []
        for node in p.iter():
            tag = node.tag
            if tag == qn("w:t"):
                buf.append(node.text or "")
            elif tag in (qn("w:br"), qn("w:cr")):
                buf.append("\n")
            elif tag == qn("w:tab"):
                buf.append("\t")
        paragraphs.append("".join(buf))
    return "\n".join(paragraphs).strip()


def _row_to_grid(row) -> list[str]:
    """把一个 Word 表格行转成按网格列对齐的文本数组。"""
    grid: list[str] = []
    for tc in row._tr.tc_lst:
        span = 1
        vmerge_continue = False
        tc_pr = tc.tcPr
        if tc_pr is not None:
            grid_span = tc_pr.find(qn("w:gridSpan"))
            if grid_span is not None:
                try:
                    span = max(1, int(grid_span.get(qn("w:val"))))
                except (TypeError, ValueError):
                    span = 1
            vmerge = tc_pr.find(qn("w:vMerge"))
            if vmerge is not None:
                # w:val 缺省或为 continue 表示纵向合并的延续单元格
                val = vmerge.get(qn("w:val"))
                if val in (None, "continue"):
                    vmerge_continue = True
        text = "" if vmerge_continue else _tc_to_text(tc)
        grid.append(text)
        # 横向合并占多个网格列：后续列留空占位，保证列下标与表头一致
        grid.extend([""] * (span - 1))
    return grid


def parse_word(data: bytes) -> tuple[list[dict], list[str], int]:
    if not data:
        raise ParseError("上传的 Word 文件为空。")
    try:
        doc = Document(BytesIO(data))
    except Exception as exc:
        raise ParseError("无法打开 Word 文件，请确认为 .docx 格式（旧版 .doc 请先另存为 .docx）。") from exc

    all_items: list[dict] = []
    warnings: list[str] = []
    found_header = False
    default_max = 5

    for table_index, table in enumerate(doc.tables, start=1):
        try:
            grids = [_row_to_grid(row) for row in table.rows]
        except Exception:
            continue
        if not grids:
            continue
        layout = find_layout(grids, scan_rows=min(12, len(grids)))
        if layout is None:
            continue
        found_header = True
        header_idx = layout["header_idx"]
        mapping = layout["mapping"]
        default_max = layout["default_max_score"]
        items, item_warnings = rows_to_items(
            grids[header_idx + 1 :],
            mapping,
            default_max_score=default_max,
            unwrap_pdf=False,
            initial_section=layout["initial_section"],
            initial_category=layout["initial_category"],
        )
        if items:
            all_items.extend(items)
        for w in item_warnings:
            text = f"表格 {table_index}：{w}" if len(doc.tables) > 1 else w
            if text not in warnings:
                warnings.append(text)

    if not found_header:
        raise ParseError("未在 Word 文档中找到可识别的检查表表格（需包含“检查项目/检查内容”等题目列，或“评分/得分/分值”等评分列）。")
    if not all_items:
        raise ParseError("Word 表格中没有解析到有效检查项，请检查“检查项目”列是否有文字。")
    if renumber_items_if_needed(all_items):
        warnings.append(f"多个表格的检查项序号存在重复，已统一重排为 1..{len(all_items)}。")
    return all_items, warnings, default_max
