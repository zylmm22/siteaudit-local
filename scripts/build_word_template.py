# -*- coding: utf-8 -*-
"""生成 templates/check_record_template.docx（docxtpl 套打模板）。

运行：python scripts/build_word_template.py
生成的模板完全复刻《工序/部门过程监督检查记录》的横向 A4 表格布局：
- 顶部：检查时间、记录编号、检查组签字、标题
- 主表：序号 / 分值（0-5）/ 检查项目 / 检查记录 / 责任部门 / 责任人，含重复表头
- 表尾：检查得分、被检查人签字
- 附件页：《不符合项（NC）及整改闭环追踪表》（整改前照片左 / 整改后照片右并排）、上期遗留未关闭项复查表

所有 {{ }} 与 {%tr %} 占位符均可在 Word 中直接微调。
"""
from __future__ import annotations

import sys
from pathlib import Path

from docx import Document
from docx.enum.section import WD_ORIENT
from docx.enum.table import WD_ALIGN_VERTICAL, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
from docx.enum.table import WD_ROW_HEIGHT_RULE
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

ROOT = Path(__file__).resolve().parent.parent
OUT_PATH = ROOT / "templates" / "check_record_template.docx"

BODY_CN = "宋体"
HEAD_CN = "宋体"
LATIN = "Times New Roman"
COLOR_INK = "000000"
COLOR_MUTED = "444444"
SHADE_LABEL = "F3F0E8"
SHADE_NC_HEAD = "FBE9E7"
SHADE_HEADER = "F5F5F3"
BORDER_COLOR = "222222"


# --------------------------------------------------------------------------- XML 小工具
def _set_run_font(run, size: float = 10, bold: bool = False, cn_font: str = BODY_CN, color: str = COLOR_INK):
    run.font.name = LATIN
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.color.rgb = RGBColor.from_string(color)
    rpr = run._element.get_or_add_rPr()
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.insert(0, rfonts)
    rfonts.set(qn("w:ascii"), LATIN)
    rfonts.set(qn("w:hAnsi"), LATIN)
    rfonts.set(qn("w:eastAsia"), cn_font)
    rfonts.set(qn("w:cs"), LATIN)


def _set_cell_margins(cell, top: int = 30, start: int = 100, bottom: int = 30, end: int = 100):
    tc_pr = cell._tc.get_or_add_tcPr()
    tc_mar = tc_pr.find(qn("w:tcMar"))
    if tc_mar is None:
        tc_mar = OxmlElement("w:tcMar")
        tc_pr.append(tc_mar)
    for tag, val in (("top", top), ("start", start), ("left", start), ("bottom", bottom), ("end", end), ("right", end)):
        node = tc_mar.find(qn(f"w:{tag}"))
        if node is None:
            node = OxmlElement(f"w:{tag}")
            tc_mar.append(node)
        node.set(qn("w:w"), str(val))
        node.set(qn("w:type"), "dxa")


def _set_cell_shading(cell, fill: str):
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = tc_pr.find(qn("w:shd"))
    if shd is None:
        shd = OxmlElement("w:shd")
        tc_pr.append(shd)
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), fill)


def _set_cell_vertical(cell, valign=WD_ALIGN_VERTICAL.CENTER):
    cell.vertical_alignment = valign


def _set_table_borders(table, sz: int = 6, color: str = BORDER_COLOR):
    tbl_pr = table._tbl.tblPr
    borders = tbl_pr.find(qn("w:tblBorders"))
    if borders is None:
        borders = OxmlElement("w:tblBorders")
        tbl_pr.append(borders)
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        el = borders.find(qn(f"w:{edge}"))
        if el is None:
            el = OxmlElement(f"w:{edge}")
            borders.append(el)
        el.set(qn("w:val"), "single")
        el.set(qn("w:sz"), str(sz))
        el.set(qn("w:space"), "0")
        el.set(qn("w:color"), color)


def _set_table_fixed_layout(table, total_width_cm: float = 27.1):
    tbl_pr = table._tbl.tblPr
    layout = OxmlElement("w:tblLayout")
    layout.set(qn("w:type"), "fixed")
    tbl_pr.append(layout)
    tbl_w = tbl_pr.find(qn("w:tblW"))
    if tbl_w is None:
        tbl_w = OxmlElement("w:tblW")
        tbl_pr.append(tbl_w)
    tbl_w.set(qn("w:w"), str(int(Cm(total_width_cm).twips)))
    tbl_w.set(qn("w:type"), "dxa")
    # 默认单元格边距
    cell_mar = OxmlElement("w:tblCellMar")
    for tag, val in (("top", 30), ("left", 100), ("bottom", 30), ("right", 100)):
        node = OxmlElement(f"w:{tag}")
        node.set(qn("w:w"), str(val))
        node.set(qn("w:type"), "dxa")
        cell_mar.append(node)
    tbl_pr.append(cell_mar)


def _set_col_widths(table, widths_cm: list[float]):
    for idx, width in enumerate(widths_cm):
        table.columns[idx].width = Cm(width)
    for row in table.rows:
        for idx, cell in enumerate(row.cells):
            if idx < len(widths_cm):
                # 合并单元格的宽度由 gridSpan 自动决定，此处仅设置未合并单元格
                pass


def _set_grid_widths(table, widths_cm: list[float]):
    """直接写 w:tblGrid 与各单元格 tcW，确保 Word / WPS 列宽严格生效。"""
    tbl = table._tbl
    grid = tbl.tblGrid
    for grid_col, width in zip(grid.gridCol_lst, widths_cm):
        grid_col.set(qn("w:w"), str(int(Cm(width).twips)))
    for tr in tbl.tr_lst:
        col = 0
        for tc in tr.tc_lst:
            tc_pr = tc.get_or_add_tcPr()
            span = 1
            gs = tc_pr.find(qn("w:gridSpan"))
            if gs is not None:
                span = int(gs.get(qn("w:val")))
            total = sum(widths_cm[col : col + span])
            tc_w = tc_pr.find(qn("w:tcW"))
            if tc_w is None:
                tc_w = OxmlElement("w:tcW")
                tc_pr.insert(0, tc_w)
            tc_w.set(qn("w:w"), str(int(Cm(total).twips)))
            tc_w.set(qn("w:type"), "dxa")
            col += span


def _set_row_height(row, cm: float):
    row.height = Cm(cm)
    row.height_rule = WD_ROW_HEIGHT_RULE.AT_LEAST


def _row_cant_split(row):
    tr_pr = row._tr.get_or_add_trPr()
    el = OxmlElement("w:cantSplit")
    tr_pr.append(el)


def _row_repeat_header(row):
    tr_pr = row._tr.get_or_add_trPr()
    el = OxmlElement("w:tblHeader")
    tr_pr.append(el)


def _normalize_tr_heights(doc):
    """确保全文所有表格行高为 atLeast / 自动撑开，清除任何 exact 固定行高限制。

    Word 的 ``w:trHeight w:hRule="exact"`` 会把增高后的单元格（尤其是整改前后对比照片）裁剪成固定高度；
    这里统一改为 ``atLeast``（最小行高），照片、长描述与多行签字均可自然向下撑开。
    """
    body = doc.element.body
    for tr_height in body.iter(qn("w:trHeight")):
        rule = (tr_height.get(qn("w:hRule")) or "").lower()
        if rule in ("", "exact"):
            tr_height.set(qn("w:hRule"), "atLeast")


def _clear_cell(cell):
    # 清掉默认空段落，保留一个干净段落
    for p in list(cell.paragraphs)[1:]:
        p._element.getparent().remove(p._element)
    p = cell.paragraphs[0]
    for child in list(p._p):
        if child.tag != qn("w:pPr"):
            p._p.remove(child)
    return p


def _write_cell(
    cell,
    text: str,
    *,
    size: float = 10,
    bold: bool = False,
    align=WD_ALIGN_PARAGRAPH.LEFT,
    cn_font: str = BODY_CN,
    color: str = COLOR_INK,
    line_spacing: float | None = None,
    valign=WD_ALIGN_VERTICAL.CENTER,
):
    """把文本写入单元格；支持 \n 生成 Word 换行符，不拆成多个段落。"""
    cell.vertical_alignment = valign
    p = _clear_cell(cell)
    p.alignment = align
    pf = p.paragraph_format
    pf.space_before = Pt(0)
    pf.space_after = Pt(0)
    if line_spacing is not None:
        pf.line_spacing = Pt(line_spacing)
    else:
        pf.line_spacing = 1.0
    lines = str(text).split("\n")
    for i, line in enumerate(lines):
        run = p.add_run(line)
        _set_run_font(run, size=size, bold=bold, cn_font=cn_font, color=color)
        if i < len(lines) - 1:
            run.add_break()
    return p


def _add_para(
    doc_or_cell,
    text: str = "",
    *,
    size: float = 12,
    bold: bool = False,
    align=WD_ALIGN_PARAGRAPH.LEFT,
    cn_font: str = BODY_CN,
    color: str = COLOR_INK,
    before: float = 0,
    after: float = 0,
    line_spacing: float | None = None,
):
    p = doc_or_cell.add_paragraph()
    p.alignment = align
    pf = p.paragraph_format
    pf.space_before = Pt(before)
    pf.space_after = Pt(after)
    if line_spacing is not None:
        pf.line_spacing = Pt(line_spacing)
    else:
        pf.line_spacing = 1.0
    if text:
        run = p.add_run(text)
        _set_run_font(run, size=size, bold=bold, cn_font=cn_font, color=color)
    return p


# --------------------------------------------------------------------------- 模板正文
def build_template(out_path: Path = OUT_PATH) -> Path:
    doc = Document()

    # 页面：A4 横向，窄边距
    section = doc.sections[0]
    section.orientation = WD_ORIENT.LANDSCAPE
    section.page_width = Cm(29.7)
    section.page_height = Cm(21.0)
    section.left_margin = Cm(1.3)
    section.right_margin = Cm(1.3)
    section.top_margin = Cm(1.0)
    section.bottom_margin = Cm(0.9)
    section.header_distance = Cm(0.5)
    section.footer_distance = Cm(0.5)

    # Normal 样式默认宋体
    normal = doc.styles["Normal"]
    normal.font.name = LATIN
    normal.font.size = Pt(10)
    normal.element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), BODY_CN)
    normal.paragraph_format.space_before = Pt(0)
    normal.paragraph_format.space_after = Pt(0)
    normal.paragraph_format.line_spacing = 1.0

    doc.core_properties.title = "工序/部门过程监督检查记录（SiteAudit Local 套打模板）"
    doc.core_properties.author = "SiteAudit Local"

    # ---------------- 顶部元数据
    _add_para(doc, "检查时间：　　{{ check_date_cn }}", size=12, after=7)
    _add_para(doc, "记录编号：　　{{ record_id }}", size=12, after=7)

    # 签字表固定两列，行数由实际签字位数量动态决定。
    sig_table = doc.add_table(rows=3, cols=2)
    sig_table.alignment = WD_TABLE_ALIGNMENT.CENTER
    sig_table.autofit = False
    _set_table_borders(sig_table, sz=4, color="B8B8B8")
    _set_table_fixed_layout(sig_table, 27.1)
    sig_widths = [13.55, 13.55]
    for row_idx, row in enumerate(sig_table.rows):
        if row_idx != 0:
            _row_cant_split(row)
            _set_row_height(row, 1.05)
        for col_idx, cell in enumerate(row.cells):
            _set_cell_margins(cell, top=100, bottom=100, start=120, end=120)
            if row_idx == 0:
                placeholder = "{%tr for row in signature_rows %}" if col_idx == 0 else ""
            elif row_idx == 2:
                placeholder = "{%tr endfor %}" if col_idx == 0 else ""
            else:
                placeholder = f"{{{{ row[{col_idx}].caption }}}}　{{{{ row[{col_idx}].image }}}}"
            _write_cell(cell, placeholder, size=10.5, align=WD_ALIGN_PARAGRAPH.CENTER)
    _set_grid_widths(sig_table, sig_widths)
    _add_para(doc, "", size=4, after=2)

    _add_para(
        doc,
        "{{ title }}",
        size=16,
        bold=False,
        align=WD_ALIGN_PARAGRAPH.CENTER,
        cn_font=HEAD_CN,
        before=2,
        after=5,
        line_spacing=22,
    )

    # ---------------- 主表
    widths = [1.15, 1.95, 9.1, 9.9, 2.5, 2.5]  # 合计 27.1cm
    table = doc.add_table(rows=5, cols=6)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False
    _set_table_borders(table, sz=8)
    _set_table_fixed_layout(table, 27.1)

    header_texts = [
        "序号",
        "分值\n（0-5）",
        "检查项目",
        "检查记录\n（记录清楚不符合的项目的详细情况）",
        "责任部门",
        "责任人",
    ]
    header_row = table.rows[0]
    _row_repeat_header(header_row)
    _row_cant_split(header_row)
    _set_row_height(header_row, 1.55)
    for idx, cell in enumerate(header_row.cells):
        _write_cell(
            cell,
            header_texts[idx],
            size=10.5,
            bold=True,
            align=WD_ALIGN_PARAGRAPH.CENTER,
            cn_font=HEAD_CN,
            line_spacing=14.5,
        )
        _set_cell_shading(cell, SHADE_HEADER)
        _set_cell_margins(cell, top=40, bottom=40, start=70, end=70)

    # docxtpl 行循环标签
    for_tag_row = table.rows[1]
    _write_cell(for_tag_row.cells[0], "{%tr for item in items %}", size=8, color="888888")

    data_row = table.rows[2]
    _row_cant_split(data_row)
    _set_row_height(data_row, 1.05)
    data_values = [
        ("{{ item.item_no }}", WD_ALIGN_PARAGRAPH.CENTER, 10, 70, 70),
        ("{{ item.score }}", WD_ALIGN_PARAGRAPH.CENTER, 10, 60, 60),
        ("{{ item.item_text }}", WD_ALIGN_PARAGRAPH.LEFT, 10, 100, 90),
        ("{{ item.record_text }}\n{{ item.item_photo }}", WD_ALIGN_PARAGRAPH.LEFT, 10, 100, 90),
        ("{{ item.resp_dept }}", WD_ALIGN_PARAGRAPH.CENTER, 9.5, 50, 50),
        ("{{ item.resp_person }}", WD_ALIGN_PARAGRAPH.CENTER, 9.5, 50, 50),
    ]
    for idx, (placeholder, align, size, start_pad, end_pad) in enumerate(data_values):
        cell = data_row.cells[idx]
        _set_cell_margins(cell, top=45, bottom=45, start=start_pad, end=end_pad)
        _write_cell(cell, placeholder, size=size, align=align, line_spacing=15.5)

    end_tag_row = table.rows[3]
    _write_cell(end_tag_row.cells[0], "{%tr endfor %}", size=8, color="888888")

    footer_row = table.rows[4]
    _row_cant_split(footer_row)
    _set_row_height(footer_row, 0.95)
    label_cell = footer_row.cells[0].merge(footer_row.cells[2])
    value_cell = footer_row.cells[3].merge(footer_row.cells[5])
    _set_cell_shading(label_cell, "FAF8F3")
    _set_cell_margins(label_cell, top=40, bottom=40, start=80, end=80)
    _set_cell_margins(value_cell, top=40, bottom=40, start=80, end=80)
    _write_cell(label_cell, "检查得分：", size=10.5, bold=True, align=WD_ALIGN_PARAGRAPH.CENTER)
    _write_cell(value_cell, "{{ total_display }}", size=10.5, bold=True, align=WD_ALIGN_PARAGRAPH.CENTER)
    _set_grid_widths(table, widths)

    _add_para(doc, "", size=4, after=6)

    # ---------------- 附件页：NC 及整改闭环追踪表（第 4 阶段升级为三列前后对比布局）
    break_para = doc.add_paragraph()
    break_para.add_run().add_break(WD_BREAK.PAGE)

    _add_para(
        doc,
        "附件：不符合项（NC）及整改闭环追踪表",
        size=16,
        bold=True,
        align=WD_ALIGN_PARAGRAPH.CENTER,
        cn_font=HEAD_CN,
        before=0,
        after=5,
    )
    _add_para(
        doc,
        "记录编号：{{ record_id }}　　检查日期：{{ check_date_cn }}　　受检对象：{{ title_prefix_display }}",
        size=10.5,
        align=WD_ALIGN_PARAGRAPH.CENTER,
        color=COLOR_MUTED,
        after=4,
    )
    _add_para(
        doc,
        "本期不符合项：{{ nc_count }} 项　　记录状态：{{ status_label }}　　检查得分：{{ total_display }}",
        size=10.5,
        color=COLOR_MUTED,
        after=6,
    )

    # 3 列布局：标签 | 整改前（左） | 整改后（右）。文字类行合并后两列，照片行左右并排。
    nc_widths = [3.1, 12.0, 12.0]  # 合计 27.1cm
    nc_table = doc.add_table(rows=0, cols=3)
    nc_table.alignment = WD_TABLE_ALIGNMENT.CENTER
    nc_table.autofit = False
    _set_table_borders(nc_table, sz=6)
    _set_table_fixed_layout(nc_table, 27.1)

    def add_nc_row(cant_split: bool = True):
        row = nc_table.add_row()
        if cant_split:
            _row_cant_split(row)
        return row

    tag_start = add_nc_row()
    _write_cell(tag_start.cells[0], "{%tr for nc in ncs %}", size=8, color="888888")

    row_head = add_nc_row()
    _set_row_height(row_head, 1.0)
    head_cell = row_head.cells[0].merge(row_head.cells[2])
    _set_cell_shading(head_cell, SHADE_NC_HEAD)
    # 表头两行展示 NC 编号 / 严重程度 / 关联项 / 责任部门 / 责任人 / 期限 / 状态；加宽左右与上下内边距避免贴边裁切
    _set_cell_margins(head_cell, top=95, bottom=95, start=180, end=180)
    _write_cell(head_cell, "{{ nc.header_text }}", size=10.5, bold=True, line_spacing=16.5)

    def add_label_merged(label: str, content: str, *, content_line: float = 15.5):
        """标签列 + 合并后的内容列（跨后两列）；行高只设最小值，随长文本自动撑开。"""
        row = add_nc_row()
        _set_row_height(row, 0.95)
        label_cell = row.cells[0]
        content_cell = row.cells[1].merge(row.cells[2])
        _set_cell_shading(label_cell, SHADE_LABEL)
        _set_cell_margins(label_cell, top=85, bottom=85, start=100, end=80)
        _set_cell_margins(content_cell, top=85, bottom=85, start=120, end=120)
        _write_cell(label_cell, label, size=10, bold=True, align=WD_ALIGN_PARAGRAPH.CENTER)
        _write_cell(content_cell, content, size=10, line_spacing=content_line, valign=WD_ALIGN_VERTICAL.TOP)
        return row

    add_label_merged("不符合事实", "{{ nc.description_text }}", content_line=15.5)

    # 整改前照片（左）与整改后照片（右）并排嵌入同一行两个单元格；行高 AT_LEAST 随图片自动撑开
    row_photos = add_nc_row(cant_split=False)
    _set_row_height(row_photos, 1.1)
    label_cell = row_photos.cells[0]
    before_cell, after_cell = row_photos.cells[1], row_photos.cells[2]
    _set_cell_shading(label_cell, SHADE_LABEL)
    _set_cell_margins(label_cell, top=85, bottom=85, start=100, end=80)
    _write_cell(label_cell, "整改前后\n对比照片", size=10, bold=True, align=WD_ALIGN_PARAGRAPH.CENTER)
    _set_cell_shading(before_cell, "FBF8F6")
    _set_cell_shading(after_cell, "F6FAF8")
    _set_cell_margins(before_cell, top=100, bottom=100, start=110, end=110)
    _set_cell_margins(after_cell, top=100, bottom=100, start=110, end=110)
    _write_cell(
        before_cell,
        "整改前照片\n{% if nc.before_imgs %}{% for img in nc.before_imgs %}{{ img }}　{% endfor %}{% else %}（无现场照片）{% endif %}",
        size=9.5,
        line_spacing=14.5,
        valign=WD_ALIGN_VERTICAL.TOP,
    )
    _write_cell(
        after_cell,
        "整改后照片\n{% if nc.after_imgs %}{% for img in nc.after_imgs %}{{ img }}　{% endfor %}{% else %}（尚未提交整改后照片）{% endif %}",
        size=9.5,
        line_spacing=14.5,
        valign=WD_ALIGN_VERTICAL.TOP,
    )

    add_label_merged(
        "整改情况",
        "整改措施：{{ nc.measures or '—' }}\n整改完成日期：{{ nc.finish_date or '—' }}\n责任方签字：{{ nc.resp_sign or '—' }}",
        content_line=15.5,
    )
    add_label_merged("评审结论", "{{ nc.review_line }}", content_line=15.5)

    tag_end = add_nc_row()
    _write_cell(tag_end.cells[0], "{%tr endfor %}", size=8, color="888888")

    if_tag = add_nc_row()
    _write_cell(if_tag.cells[0], "{%tr if not ncs %}", size=8, color="888888")
    empty_row = add_nc_row()
    empty_cell = empty_row.cells[0].merge(empty_row.cells[2])
    _set_cell_margins(empty_cell, top=110, bottom=110, start=100, end=100)
    _write_cell(empty_cell, "本期检查未发现不符合项。", size=10.5, align=WD_ALIGN_PARAGRAPH.CENTER, color=COLOR_MUTED)
    endif_row = add_nc_row()
    _write_cell(endif_row.cells[0], "{%tr endif %}", size=8, color="888888")
    _set_grid_widths(nc_table, nc_widths)

    # ---------------- 上期遗留未关闭项复查表
    _add_para(doc, "", size=6, after=4)
    _add_para(doc, "上期遗留未关闭不符合项复查表", size=13, bold=True, cn_font=HEAD_CN, before=6, after=3)
    _add_para(
        doc,
        "上期记录：{{ prev_record_display }}　　遗留未关闭：{{ prev_count }} 项（现场逐条核对，复查结果同步回主控台）",
        size=9.5,
        color=COLOR_MUTED,
        after=4,
    )

    prev_widths = [3.0, 3.3, 7.0, 6.0, 3.5, 4.3]  # 合计 27.1cm
    prev_table = doc.add_table(rows=0, cols=6)
    prev_table.alignment = WD_TABLE_ALIGNMENT.CENTER
    prev_table.autofit = False
    _set_table_borders(prev_table, sz=6)
    _set_table_fixed_layout(prev_table, 27.1)

    p_header = prev_table.add_row()
    _row_repeat_header(p_header)
    _row_cant_split(p_header)
    _set_row_height(p_header, 0.85)
    prev_headers = ["原 NC 编号", "原责任部门/责任人", "问题描述", "上期整改措施", "上期评审结论", "本次现场复查"]
    for idx, text in enumerate(prev_headers):
        cell = p_header.cells[idx]
        _set_cell_shading(cell, SHADE_HEADER)
        _set_cell_margins(cell, top=40, bottom=40, start=70, end=70)
        _write_cell(cell, text, size=9.5, bold=True, align=WD_ALIGN_PARAGRAPH.CENTER)

    p_tag_start = prev_table.add_row()
    _write_cell(p_tag_start.cells[0], "{%tr for p in prev_ncs %}", size=8, color="888888")
    p_data = prev_table.add_row()
    _row_cant_split(p_data)
    p_values = [
        "{{ p.nc_id }}",
        "{{ p.resp_text }}",
        "{{ p.description_text }}",
        "{{ p.measures_text }}",
        "{{ p.orig_review_text }}",
        "{{ p.onsite_text }}\n{{ p.onsite_photo_img }}",
    ]
    for idx, placeholder in enumerate(p_values):
        cell = p_data.cells[idx]
        _set_cell_margins(cell, top=55, bottom=55, start=80, end=80)
        _write_cell(
            cell,
            placeholder,
            size=9,
            align=WD_ALIGN_PARAGRAPH.CENTER if idx in (0, 4, 5) else WD_ALIGN_PARAGRAPH.LEFT,
            line_spacing=13.5,
        )
    p_tag_end = prev_table.add_row()
    _write_cell(p_tag_end.cells[0], "{%tr endfor %}", size=8, color="888888")
    p_if = prev_table.add_row()
    _write_cell(p_if.cells[0], "{%tr if not prev_ncs %}", size=8, color="888888")
    p_empty = prev_table.add_row()
    p_empty_cell = p_empty.cells[0].merge(p_empty.cells[5])
    _set_cell_margins(p_empty_cell, top=90, bottom=90, start=80, end=80)
    _write_cell(p_empty_cell, "本期无上期遗留未关闭项。", size=10, align=WD_ALIGN_PARAGRAPH.CENTER, color=COLOR_MUTED)
    p_endif = prev_table.add_row()
    _write_cell(p_endif.cells[0], "{%tr endif %}", size=8, color="888888")
    _set_grid_widths(prev_table, prev_widths)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    _normalize_tr_heights(doc)
    doc.save(str(out_path))
    return out_path


if __name__ == "__main__":
    path = build_template()
    print(f"已生成 Word 套打模板：{path}")
