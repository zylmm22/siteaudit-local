# -*- coding: utf-8 -*-
from __future__ import annotations

from io import BytesIO

import pytest
from docx import Document
from openpyxl import Workbook

from services.errors import ParseError
from services.parsers import parse_template_file
from services.parsers.common import default_max_score_from_header, header_mapping, split_questions, unwrap_pdf_lines


def test_sample_pdf_parse_structure(parsed_sample):
    items = parsed_sample["items"]
    assert parsed_sample["source_type"] == "pdf"
    assert len(items) == 20
    assert sum(len(it["sub_items"]) for it in items) == 42
    assert sum(it["max_score"] for it in items) == 100
    assert [it["item_no"] for it in items] == list(range(1, 21))
    assert parsed_sample["warnings"] == []
    # 当前样本 PDF 第 14 项跨页被拆成两行，续行应合并回第 14 项而不是新增一项
    by_no = {it["item_no"]: it for it in items}
    assert len(by_no[14]["sub_items"]) == 4
    assert len(by_no[15]["sub_items"]) == 2
    assert [s["text"] for s in by_no[3]["sub_items"]] == ["工艺参数设置是否符合？", "工艺参数记录是否符合？"]


def test_sample_pdf_unwrap_and_split_questions(parsed_sample):
    items = {it["item_no"]: it for it in parsed_sample["items"]}
    # 第 2 项在 PDF 中被列宽折成 3 行，需要还原为 2 个完整问句
    q2 = [s["text"] for s in items[2]["sub_items"]]
    assert len(q2) == 2
    assert q2[0] == "工作令、检验记录等现场记录是否真实、完整，与实物和指导文件要求一致？"
    assert q2[1] == "记录真实数据时是否扣除了设备计量偏差，最终真实值是否在工艺要求范围内？"
    # 第 14 项 4 个子问题；第 16 项无问号但仍是一个子问题
    assert len(items[14]["sub_items"]) == 4
    assert len(items[15]["sub_items"]) == 2
    assert len(items[16]["sub_items"]) == 1
    assert items[16]["sub_items"][0]["text"].endswith("真实原因。")
    # 子问题编号规则 {item_no}-{序号}
    assert [s["sub_id"] for s in items[14]["sub_items"]] == ["14-1", "14-2", "14-3", "14-4"]
    for it in items.values():
        assert it["raw_text"] == "\n".join(s["text"] for s in it["sub_items"])


def test_common_split_and_unwrap_helpers():
    assert split_questions(["问题一？问题二？", "问题三"]) == ["问题一？", "问题二？", "问题三"]
    assert split_questions(["是否 A? 是否 B? 尾巴"]) == ["是否 A?", "是否 B?", "尾巴"]
    merged = unwrap_pdf_lines("工作令是否真实、完整，与实物和\n指导文件要求一致？记录真实\n数据时是否扣除偏差？")
    # unwrap 只负责把被列宽折断的行拼回；同一逻辑行里的多个问句由 split_questions 再拆
    assert merged == ["工作令是否真实、完整，与实物和指导文件要求一致？记录真实数据时是否扣除偏差？"]
    assert split_questions(merged) == ["工作令是否真实、完整，与实物和指导文件要求一致？", "记录真实数据时是否扣除偏差？"]
    mapping = header_mapping(["序号", "分值\n（0-5）", "检查项目", "检查记录\n（说明）", "责任部门", "责任人"])
    assert mapping == {"item_no": 0, "max_score": 1, "item_text": 2, "record": 3, "resp_dept": 4, "resp_person": 5}
    assert default_max_score_from_header(["序号", "分值\n（0-5）"], mapping) == 5


def _make_docx_bytes() -> bytes:
    doc = Document()
    doc.add_paragraph("某工序过程监督检查记录")
    table = doc.add_table(rows=5, cols=6)
    headers = ["序号", "分值（0-5）", "检查项目", "检查记录", "责任部门", "责任人"]
    for i, h in enumerate(headers):
        table.rows[0].cells[i].text = h
    data = [
        ["1", "", "现场是否有文件指导生产？\n文件是否为受控版本？", "", "", ""],
        ["2", "10", "记录是否真实？问题是否闭环？", "", "品质部", "张三"],
        ["", "", "", "", "", ""],
        ["4", "", "设备是否在校准有效期内？", "", "", ""],
    ]
    for r, row in enumerate(data, start=1):
        for c, val in enumerate(row):
            table.rows[r].cells[c].text = val
    buf = BytesIO()
    doc.save(buf)
    return buf.getvalue()


def test_parse_word_docx():
    result = parse_template_file("检查表.docx", _make_docx_bytes())
    assert result["source_type"] == "word"
    items = result["items"]
    assert [it["item_no"] for it in items] == [1, 2, 4]
    assert [it["max_score"] for it in items] == [5, 10, 5]
    assert [s["text"] for s in items[0]["sub_items"]] == ["现场是否有文件指导生产？", "文件是否为受控版本？"]
    # 同一行内多个问号也拆开
    assert [s["text"] for s in items[1]["sub_items"]] == ["记录是否真实？", "问题是否闭环？"]
    assert any("缺少序号 3" in w for w in result["warnings"])


def _make_xlsx_bytes() -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "检查表"
    ws.merge_cells("A1:F1")
    ws["A1"] = "工序过程监督检查记录"
    headers = ["序号", "分值", "检查项目", "检查记录", "责任部门", "责任人"]
    for i, h in enumerate(headers, start=1):
        ws.cell(row=2, column=i, value=h)
    rows = [
        (3, 1, 5, "是否按作业指导书操作？\n首件是否确认？", "", "", ""),
        (4, 2, 8, "不合格品是否隔离并标识？", "", "生产部", "李四"),
        (5, 3, 5, "培训记录是否完整？是否有效？", "", "", ""),
    ]
    for row in rows:
        # row = (Excel 行号, 序号, 分值, 检查项目, 检查记录, 责任部门, 责任人)
        ws.cell(row=row[0], column=1, value=row[1])
        for c, val in enumerate(row[2:], start=2):
            ws.cell(row=row[0], column=c, value=val)
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_parse_excel_xlsx():
    result = parse_template_file("检查表.xlsx", _make_xlsx_bytes())
    assert result["source_type"] == "excel"
    items = result["items"]
    assert [it["item_no"] for it in items] == [1, 2, 3]
    assert [it["max_score"] for it in items] == [5, 8, 5]
    assert len(items[0]["sub_items"]) == 2
    assert [s["text"] for s in items[2]["sub_items"]] == ["培训记录是否完整？", "是否有效？"]


def test_parse_invalid_inputs():
    with pytest.raises(ParseError):
        parse_template_file("notes.txt", b"hello")
    with pytest.raises(ParseError):
        parse_template_file("old.doc", b"fake")
    with pytest.raises(ParseError):
        parse_template_file("broken.pdf", b"not a pdf")
    with pytest.raises(ParseError):
        parse_template_file("empty.docx", b"")
    with pytest.raises(ParseError):
        parse_template_file("empty.xlsx", b"")
