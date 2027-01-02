# -*- coding: utf-8 -*-
"""通用检查表结构识别回归：
- 图 1 类型：大部类（技术部分/质量部分）→ 分类（A/B/C…）→ 每题独立评分的调查表；
- 图 2 类型：每个评分大项一行、一行内多个检查问题共享该行分值的过程检查记录；
- 分类/来源元数据贯穿模板保存与记录创建，旧模板缺失字段时保持兼容。
"""
from __future__ import annotations

from io import BytesIO

from docx import Document
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill

from services.parsers import parse_template_file


def _survey_excel_bytes() -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "供方调查表"
    ws["A1"] = "供方调查表（通用）"
    ws["A1"].font = Font(bold=True, size=16)
    ws["A2"] = "评分规则：0-4分，4分为最高分"
    ws.merge_cells("A3:D3")
    ws["A3"] = "技术部分"
    ws["A3"].font = Font(bold=True, size=18, color="FFCC00CC")
    yellow = PatternFill("solid", fgColor="FFFFFF00")
    ws["B4"] = "A.技术与标准管理"
    ws["B4"].font = Font(bold=True)
    ws["C4"] = "评分"
    ws["C4"].fill = yellow
    ws["D4"] = "简单描述并准备实物或文件审核时查看"
    ws["D4"].fill = yellow
    for r, no, txt in [
        (5, 1, "公司是否配备了满足产品技术要求的专职研发、工艺工程师及技术团队？"),
        (6, 2, "是否有收集、识别并更新国家标准、行业标准或客户技术规范的管理机制，以确保生产使用最新有效版本？"),
    ]:
        ws.cell(row=r, column=1, value=no)
        ws.cell(row=r, column=2, value=txt)
    ws["B7"] = "B.设计管理能力（若无自主设计，此部分可填N/A）"
    ws["B7"].font = Font(bold=True)
    for r, no, txt in [
        (8, 1, "针对自主设计的产品，是否建立了规范的设计与开发流程（含输入、输出、评审、验证和确认）并保留相关记录？"),
        (9, 2, "设计输出的技术文件（如图纸、BOM表、工艺规范）在发布至生产线前，是否经过严格的审批并受控分发？"),
    ]:
        ws.cell(row=r, column=1, value=no)
        ws.cell(row=r, column=2, value=txt)
    ws.merge_cells("A10:D10")
    ws["A10"] = "质量部分"
    ws["A10"].font = Font(bold=True, size=18)
    ws["B11"] = "A.质量管理体系"
    ws["B11"].font = Font(bold=True)
    for r, no, txt in [
        (12, 1, "是否建立了符合 GB/T 19001 的质量管理体系并能提供有效证书？"),
        (13, 2, "是否按计划开展内部质量体系审核并闭环整改？"),
    ]:
        ws.cell(row=r, column=1, value=no)
        ws.cell(row=r, column=2, value=txt)
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _process_docx_bytes() -> bytes:
    doc = Document()
    doc.add_paragraph("工序/部门过程监督检查记录")
    table = doc.add_table(rows=4, cols=6)
    headers = ["序号", "分值（0-5）", "检查项目", "检查记录", "责任部门", "责任人"]
    for i, h in enumerate(headers):
        table.rows[0].cells[i].text = h
    data = [
        ("1", "", "现场是否有文件指导生产？\n现场执行文件是否完整有效？\n员工实际操作是否一致？"),
        ("2", "", "工作令、检验记录是否真实完整？\n记录数据是否扣除计量偏差？"),
        ("3", "10", "工艺参数设置是否符合？\n工艺参数记录是否符合？"),
    ]
    for ri, (no, score, txt) in enumerate(data, start=1):
        table.rows[ri].cells[0].text = no
        table.rows[ri].cells[1].text = score
        table.rows[ri].cells[2].text = txt
    buf = BytesIO()
    doc.save(buf)
    return buf.getvalue()


def test_excel_survey_hierarchy_each_question_is_scored_item():
    res = parse_template_file("供方调查表（通用）.xlsx", _survey_excel_bytes())
    assert res["source_type"] == "excel"
    assert res["default_max_score"] == 4  # 从“评分规则：0-4分”推断
    items = res["items"]
    # 两个部分 × 两个分类 × 每题独立评分：6 个评分项，而不是把分类/部分当题或把多题并成一项
    assert len(items) == 6
    assert [it["item_no"] for it in items] == [1, 2, 3, 4, 5, 6]
    assert [it["max_score"] for it in items] == [4, 4, 4, 4, 4, 4]
    assert all(len(it["sub_items"]) == 1 for it in items)
    # 分类内重复的 1、2 序号：全表统一编号，同时保留原始题号与分层路径
    assert [it["source_label"] for it in items] == ["A1", "A2", "B1", "B2", "A1", "A2"]
    assert [it["section"] for it in items] == ["技术部分", "技术部分", "技术部分", "技术部分", "质量部分", "质量部分"]
    assert items[0]["category"] == "A.技术与标准管理"
    assert items[2]["category"].startswith("B.设计管理能力")
    assert items[4]["category"] == "A.质量管理体系"
    assert items[0]["group_path"] == ["技术部分", "A.技术与标准管理"]
    assert items[4]["group_path"] == ["质量部分", "A.质量管理体系"]
    # 分类标题和黄色表头都不能混进检查题目
    all_text = "\n".join(it["raw_text"] for it in items)
    assert "技术部分" not in all_text and "技术与标准管理" not in all_text
    assert "评分" not in all_text and "简单描述" not in all_text
    assert items[0]["raw_text"].startswith("公司是否配备了")


def test_word_process_checklist_shared_score_keeps_subquestions():
    res = parse_template_file("过程检查记录.docx", _process_docx_bytes())
    assert res["source_type"] == "word"
    items = res["items"]
    assert len(items) == 3
    assert [it["item_no"] for it in items] == [1, 2, 3]
    # 每行是一个评分大项；同一行的多个检查问题共享该行分值
    assert [it["max_score"] for it in items] == [5, 5, 10]
    assert [len(it["sub_items"]) for it in items] == [3, 2, 2]
    assert [s["text"] for s in items[0]["sub_items"]] == ["现场是否有文件指导生产？", "现场执行文件是否完整有效？", "员工实际操作是否一致？"]
    assert all("section" not in it and "category" not in it for it in items)


def test_group_metadata_roundtrip_template_and_record(client):
    res = parse_template_file("供方调查表（通用）.xlsx", _survey_excel_bytes())
    tpl = client.post("/api/templates", json=res).json()
    assert tpl["items"][0]["section"] == "技术部分"
    assert tpl["items"][0]["category"] == "A.技术与标准管理"
    assert tpl["items"][0]["group_path"] == ["技术部分", "A.技术与标准管理"]
    assert tpl["items"][0]["source_label"] == "A1"
    # 编辑模板保存（PUT）后元数据不丢
    tpl["items"][0]["max_score"] = 3
    saved = client.put(f"/api/templates/{tpl['template_id']}", json=tpl).json()
    assert saved["items"][0]["max_score"] == 3
    assert saved["items"][0]["group_path"] == ["技术部分", "A.技术与标准管理"]
    # 新建记录：检查项继承分层与来源题号；再次保存记录也不丢
    rec = client.post("/api/records", json={"template_id": tpl["template_id"], "title_prefix": "测试供方", "check_date": "2026-04-12"}).json()
    it0 = rec["checklist_items"][0]
    assert it0["section"] == "技术部分" and it0["category"] == "A.技术与标准管理"
    assert it0["source_label"] == "A1" and it0["max_score"] == 3
    rec["checklist_items"][0]["score"] = 2
    rec2 = client.put(f"/api/records/{rec['meta']['record_id']}", json=rec).json()
    assert rec2["checklist_items"][0]["source_label"] == "A1"
    assert rec2["checklist_items"][0]["section"] == "技术部分"
    assert rec2["meta"]["total_score"] == 2
