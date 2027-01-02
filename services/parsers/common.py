# -*- coding: utf-8 -*-
"""检查表解析公共逻辑：列识别、PDF 折行还原、子问题拆分、序号处理。

三种来源（PDF / Word / Excel）最终都会转换成同样的“二维文本行”，
再交给这里的公共函数生成统一的模板条目结构，保证拆解规则一致。
"""
from __future__ import annotations

import re
from typing import Any, Iterable

# 表头列 -> 业务字段
FIELD_ITEM_NO = "item_no"
FIELD_MAX_SCORE = "max_score"
FIELD_SCORE = "score"
FIELD_ITEM_TEXT = "item_text"
FIELD_RECORD = "record"
FIELD_RESP_DEPT = "resp_dept"
FIELD_RESP_PERSON = "resp_person"
FIELD_EVIDENCE = "evidence"

FIELD_LABELS = {
    FIELD_ITEM_NO: "序号",
    FIELD_MAX_SCORE: "分值",
    FIELD_SCORE: "得分",
    FIELD_ITEM_TEXT: "检查项目",
    FIELD_RECORD: "检查记录",
    FIELD_RESP_DEPT: "责任部门",
    FIELD_RESP_PERSON: "责任人",
    FIELD_EVIDENCE: "审核证据/说明",
}

_TERMINAL_PUNCT = re.compile(r"[。！？!?；;]\s*$")


def normalize_cell(value: Any) -> str:
    """把任意单元格值转成干净的字符串，统一空白字符。"""
    if value is None:
        return ""
    if isinstance(value, bool):
        text = "是" if value else "否"
    elif isinstance(value, float) and value.is_integer():
        text = str(int(value))
    else:
        text = str(value)
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\xa0", " ").replace("　", " ")
    text = text.replace("​", "")
    return text.strip()


def compact(text: str) -> str:
    return re.sub(r"\s+", "", normalize_cell(text))


def detect_header_field(cell_text: str) -> str | None:
    """根据表头单元格文本判断它属于哪一列。顺序很重要（先具体后宽泛）。"""
    t = compact(cell_text)
    if not t or len(t) > 40:
        return None
    t = t.strip("：:")
    low = t.lower()

    if t in ("序号", "项次", "编号", "no", "no.", "序号/编号") or t.startswith("序号"):
        return FIELD_ITEM_NO
    if any(k in t for k in ("责任部门", "责任单位", "负责部门", "整改部门")):
        return FIELD_RESP_DEPT
    if any(k in t for k in ("责任人", "负责人", "担当人", "整改人")):
        return FIELD_RESP_PERSON
    if any(k in t for k in ("简单描述", "提供实物", "审核时查看", "审核文件", "查看证据", "证据材料", "评分说明", "审核说明", "评价说明", "审核证据")):
        return FIELD_EVIDENCE
    if any(k in t for k in ("检查记录", "检查情况", "问题描述", "不符合描述", "记录情况", "现场记录")):
        return FIELD_RECORD
    if any(k in t for k in ("检查得分", "实得分", "得分", "评分")):
        return FIELD_SCORE
    if any(k in t for k in ("分值", "标准分", "满分", "配分", "基准分", "权重")):
        return FIELD_MAX_SCORE
    if any(k in t for k in ("检查项目", "检查内容", "检查条款", "检查要素", "审核内容", "审核项目", "审核条目", "检查要求", "检查点", "项目内容", "检查题目", "检查问题", "检查条目", "核查项目", "核查内容", "评估项目", "调查项目", "调查内容")):
        return FIELD_ITEM_TEXT
    if low in ("项目", "内容", "条款", "检查项", "题目", "问题", "检查题目", "调查项"):
        return FIELD_ITEM_TEXT
    return None


def header_mapping(cells: Iterable[Any]) -> dict[str, int]:
    """返回 {字段: 列下标}；同一字段重复出现时保留第一个。"""
    mapping: dict[str, int] = {}
    for idx, cell in enumerate(cells):
        field = detect_header_field(normalize_cell(cell))
        if field and field not in mapping:
            mapping[field] = idx
    return mapping


def is_header_mapping(mapping: dict[str, int]) -> bool:
    """合法表头：必须有“检查项目”，并且还有序号/分值/记录等至少一个辅助列。"""
    if FIELD_ITEM_TEXT not in mapping:
        return False
    helpers = {FIELD_ITEM_NO, FIELD_MAX_SCORE, FIELD_RECORD, FIELD_SCORE, FIELD_RESP_DEPT, FIELD_RESP_PERSON}
    return len(helpers.intersection(mapping.keys())) >= 1


def find_header(rows: list[list[str]], scan_rows: int = 10) -> tuple[int, dict[str, int]] | None:
    """在前若干行中寻找表头，返回 (行号, 列映射)。"""
    best: tuple[int, dict[str, int]] | None = None
    for idx, row in enumerate(rows[:scan_rows]):
        mapping = header_mapping(row)
        if is_header_mapping(mapping):
            # 如果有多行都像表头，优先字段更完整的一行
            if best is None or len(mapping) > len(best[1]):
                best = (idx, mapping)
    return best


def default_max_score_from_header(cells: Iterable[Any], mapping: dict[str, int]) -> int:
    """从“分值（0-5）”等表头推断默认满分，识别失败时返回 5。"""
    cell_list = list(cells)
    col = mapping.get(FIELD_MAX_SCORE)
    header_text = compact(cell_list[col]) if col is not None and col < len(cell_list) else ""
    # 典型写法：分值（0-5）、标准分（10）、满分 5 分
    m = re.search(r"[（(]?\s*0\s*[-~—–至]\s*(\d{1,3})\s*[）)]?", header_text)
    if m:
        val = int(m.group(1))
        if 0 < val <= 100:
            return val
    m = re.search(r"[（(](\d{1,3})分?[）)]", header_text)
    if m:
        val = int(m.group(1))
        if 0 < val <= 100:
            return val
    m = re.fullmatch(r"(?:分值|标准分|满分|配分|基准分)[：:]?(\d{1,3})分?", header_text)
    if m:
        val = int(m.group(1))
        if 0 < val <= 100:
            return val
    return 5


def clean_multiline(text: str) -> list[str]:
    """Word / Excel：保留手工换行，逐行清理。"""
    text = normalize_cell(text)
    return [re.sub(r"[ \t]+", " ", line).strip() for line in text.split("\n") if line.strip()]


def unwrap_pdf_lines(text: str) -> list[str]:
    """PDF 单元格：把因列宽造成的自动折行拼回整句。

    规则：如果上一行不是以句末标点（。！？；）结尾，则认为下一行是同一句的延续。
    例如“...与实物和” + “指导文件要求一致？...” 会被重新拼接。
    """
    lines = clean_multiline(text)
    merged: list[str] = []
    for line in lines:
        if merged and not _TERMINAL_PUNCT.search(merged[-1]):
            prev = merged[-1]
            # 英文/数字交界保留一个空格，中文直接拼接
            sep = " " if re.search(r"[A-Za-z0-9]$", prev) and re.match(r"[A-Za-z0-9]", line) else ""
            merged[-1] = prev + sep + line
        else:
            merged.append(line)
    return merged


def split_questions(logical_lines: Iterable[str]) -> list[str]:
    """按换行与问号拆解为子问题；问号保留在前一个子问题末尾。"""
    sub_texts: list[str] = []
    for raw_line in logical_lines:
        line = re.sub(r"[ \t]+", " ", normalize_cell(raw_line))
        if not line:
            continue
        # 每个问号（中英文）都作为切分点，同时保留问号；最后一个无问号的尾巴也保留
        parts = re.findall(r"[^？?]*[？?]|[^？?]+$", line)
        for part in parts:
            part = part.strip()
            if not part or re.fullmatch(r"[？?。；;，,、\s]+", part):
                continue
            sub_texts.append(part)
    return sub_texts


def _parse_int(value: str, default: int) -> int:
    m = re.search(r"-?\d+", normalize_cell(value))
    if not m:
        return default
    try:
        return int(m.group(0))
    except ValueError:
        return default


def _is_summary_row(item_no: str, item_text: str) -> bool:
    no = compact(item_no)
    txt = compact(item_text)
    if not txt:
        return True
    if any(k in txt for k in ("检查得分：", "检查得分:", "合计得分", "总得分")):
        return True
    if txt.startswith(("自评分", "合计得分", "总得分", "评分规则表", "评分规则：", "评分规则:")):
        return True
    if no in ("合计", "小计", "总分", "总计", "自评分"):
        return True
    return False


_NUMBER_CELL_RE = re.compile(r"^\d{1,3}(?:\.\d+)?\s*分?$")
_SECTION_HEADING_RE = re.compile(r"(?:部分|篇|章|模块|板块)\s*(?:[（(][^（）()]{1,20}[）)])?\s*$")
_CATEGORY_HEADING_RE = re.compile(
    r"^(?:[A-Za-zＡ-Ｚａ-ｚ]\s*[\.、．]|[一二三四五六七八九十]+\s*[、.．]|[（(][A-Za-zＡ-Ｚａ-ｚ一二三四五六七八九十]+[）)]|\d+\.\d+\s*)"
)
_NOTE_PREFIX_RE = re.compile(r"^(?:注|备注|说明|填写说明|评分规则|评分说明|温馨提示|提示)[:：]?")
_QUESTION_WORDS = ("是否", "能否", "有无", "有没有", "如何", "哪些", "什么", "吗")


def _is_number_cell(text: str) -> bool:
    return bool(_NUMBER_CELL_RE.match(compact(text)))


def _looks_like_question(text: str) -> bool:
    t = normalize_cell(text)
    return ("？" in t) or ("?" in t) or any(k in t for k in _QUESTION_WORDS)


def _is_note_text(text: str) -> bool:
    return bool(_NOTE_PREFIX_RE.match(compact(text)))


def _row_style_at(row_styles: list[dict] | None, idx: int) -> dict | None:
    if row_styles and 0 <= idx < len(row_styles) and isinstance(row_styles[idx], dict):
        return row_styles[idx]
    return None


def detect_row_heading(row: list[str], style: dict | None = None, allow_style: bool = True) -> tuple[str, str] | None:
    """判断一行是“大部类/分类标题”而不是评分项或子问题。

    返回 ("section", 文本) / ("category", 文本) / None。
    强文本信号（“技术部分”“A.技术与标准管理”“一、…”）优先；Excel 的加粗/填充/大字号
    只作为无编号短标题的补充信号，且整行像表头时禁用样式推断，避免把表头或说明误当分类。
    """
    if not row:
        return None
    header_hits = sum(1 for c in row if detect_header_field(c))
    if header_hits >= 2:
        allow_style = False
    best: tuple[str, str, int] | None = None
    seen: set[str] = set()
    for raw in row:
        t = re.sub(r"\s+", " ", normalize_cell(raw)).strip()
        if not t or t in seen:
            continue
        seen.add(t)
        if detect_header_field(t):
            continue
        if len(t) > 80 or _looks_like_question(t):
            continue
        cand: tuple[str, str, int] | None = None
        if len(t) <= 50 and _SECTION_HEADING_RE.search(t):
            cand = ("section", t, 3)
        elif len(t) <= 80 and _CATEGORY_HEADING_RE.match(t):
            cand = ("category", t, 2)
        elif allow_style and style and (style.get("bold") or style.get("fill") or style.get("large")):
            if len(t) <= 50 and not _is_note_text(t) and not re.search(r"[。；;，,！!]", t) and re.search(r"[\u4e00-\u9fffA-Za-z]", t):
                cand = ("category", t, 1)
        if cand is None:
            continue
        if best is None or cand[2] > best[2] or (cand[2] == best[2] and len(cand[1]) > len(best[1])):
            best = cand
    return (best[0], best[1]) if best else None


def _seed_group(rows_before: list[list[str]], styles_before: list[dict] | None = None) -> tuple[str, str]:
    """从表头之前的行里恢复最近的大部类与分类标题（仅强文本信号）。"""
    section = ""
    category = ""
    for idx, row in enumerate(rows_before):
        heading = detect_row_heading(row, _row_style_at(styles_before, idx), allow_style=False)
        if not heading:
            continue
        kind, text = heading
        if kind == "section":
            section, category = text, ""
        else:
            category = text
    return section, category


def _infer_survey_mapping(rows: list[list[str]], header_idx: int) -> dict[str, int] | None:
    """识别“无标准检查项目表头”的调查/自评表布局。

    典型：A.技术与标准管理 | （题目列无表头） | 评分 | 简单描述并准备实物或文件审核时查看。
    通过“评分/得分/分值”或“简单描述/审核证据”等表头词定位表头行，再推断题目列与序号列。
    """
    header = rows[header_idx]
    mapping = header_mapping(header)
    aux_cols = {i for i, c in enumerate(header) if detect_header_field(c) == FIELD_EVIDENCE}
    score_like = FIELD_SCORE in mapping or FIELD_MAX_SCORE in mapping
    if not (score_like or aux_cols):
        return None
    if any(_looks_like_question(c) and len(normalize_cell(c)) > 15 for c in header):
        return None
    data_rows = [r for r in rows[header_idx + 1 :] if any(normalize_cell(c) for c in r)]
    if not data_rows:
        return None
    max_cols = max((len(r) for r in rows[header_idx:]), default=0)
    if FIELD_ITEM_TEXT not in mapping:
        excluded = set(mapping.values()) | aux_cols
        best: tuple[float, int] | None = None
        for col in range(max_cols):
            if col in excluded:
                continue
            vals = [normalize_cell(r[col]) for r in data_rows if col < len(r) and normalize_cell(r[col])]
            if not vals:
                continue
            q_count = sum(1 for v in vals if _looks_like_question(v))
            avg_len = sum(len(v) for v in vals) / len(vals)
            score = avg_len * 2 + q_count * 8
            if best is None or score > best[0]:
                best = (score, col)
        if best is None:
            return None
        mapping[FIELD_ITEM_TEXT] = best[1]
    if FIELD_ITEM_NO not in mapping:
        text_col = mapping[FIELD_ITEM_TEXT]
        excluded = set(mapping.values()) | aux_cols
        best_no: int | None = None
        for col in range(text_col):
            if col in excluded:
                continue
            vals = [compact(r[col]) for r in data_rows if col < len(r) and compact(r[col])]
            if not vals:
                continue
            numeric = sum(1 for v in vals if re.fullmatch(r"\d{1,3}", v))
            if numeric / len(vals) >= 0.5:
                best_no = col
        if best_no is not None:
            mapping[FIELD_ITEM_NO] = best_no
    return mapping


def infer_default_max_score(rows: list[list[str]], header_idx: int, mapping: dict[str, int]) -> int:
    """从表头及表格顶部说明里推断单项默认满分（如“0-4”“满分5分”“5分制”）。"""
    val = default_max_score_from_header(rows[header_idx], mapping)
    if val != 5:
        return val
    texts: list[str] = []
    for row in rows[: min(len(rows), header_idx + 3)]:
        texts.extend(normalize_cell(c) for c in row)
    blob = " ".join(t for t in texts if t)
    for pat in (r"0\s*[-~—–至]\s*(\d{1,3})", r"满分\s*(\d{1,3})", r"最高\s*(\d{1,3})\s*分", r"每项\s*(\d{1,3})\s*分", r"单项\s*(\d{1,3})\s*分", r"(\d{1,3})\s*分制"):
        m = re.search(pat, blob)
        if m:
            v = int(m.group(1))
            if 1 <= v <= 100:
                return v
    # 真实调查表常见的逐行量表：0=无相应计划…、1=有计划…、4=完全实施…、N/A=不适用。
    # 至少出现 3 个不同档位且包含 0 档时，取最大档位作为默认满分，避免把 0–4 分量表静默当成 5 分。
    scale_values: set[int] = set()
    for text in texts:
        for m in re.finditer(r"(?<![\d.])(\d{1,3})\s*[=＝]\s*\S", text):
            v = int(m.group(1))
            if 0 <= v <= 100:
                scale_values.add(v)
    if len(scale_values) >= 3 and 0 in scale_values and max(scale_values) > 0:
        return max(scale_values)
    return 5


def find_layout(rows: list[list[str]], row_styles: list[dict] | None = None, scan_rows: int = 20) -> dict | None:
    """统一表格布局识别：优先标准表头，其次调查/自评表（评分列 + 题目列无表头）。"""
    header = find_header(rows, scan_rows=min(scan_rows, len(rows)))
    if header is not None:
        header_idx, mapping = header
        section, category = _seed_group(rows[:header_idx], row_styles[:header_idx] if row_styles else None)
        heading = detect_row_heading(rows[header_idx], _row_style_at(row_styles, header_idx), allow_style=False)
        if heading and heading[0] == "category":
            category = heading[1]
        return {
            "header_idx": header_idx,
            "mapping": mapping,
            "survey": False,
            "default_max_score": infer_default_max_score(rows, header_idx, mapping),
            "initial_section": section,
            "initial_category": category,
        }
    best: tuple[int, int, dict[str, int]] | None = None
    for idx in range(min(scan_rows, len(rows))):
        mapping = _infer_survey_mapping(rows, idx)
        if mapping is None:
            continue
        score = len(mapping) + (3 if FIELD_ITEM_TEXT in mapping else 0)
        if best is None or score > best[0]:
            best = (score, idx, mapping)
    if best is None:
        return None
    _, header_idx, mapping = best
    section, category = _seed_group(rows[:header_idx], row_styles[:header_idx] if row_styles else None)
    heading = detect_row_heading(rows[header_idx], _row_style_at(row_styles, header_idx), allow_style=False)
    if heading:
        if heading[0] == "section":
            section, category = heading[1], ""
        else:
            category = heading[1]
    return {
        "header_idx": header_idx,
        "mapping": mapping,
        "survey": True,
        "default_max_score": infer_default_max_score(rows, header_idx, mapping),
        "initial_section": section,
        "initial_category": category,
    }


def renumber_items_if_needed(items: list[dict]) -> bool:
    """多个工作表/多个 Word 表格合并后若序号冲突，统一重排为全表 1..N；返回是否重排。"""
    nos = [it.get("item_no") for it in items]
    if len(set(nos)) == len(nos):
        return False
    for seq, it in enumerate(items, start=1):
        it["item_no"] = seq
        for i, sub in enumerate(it.get("sub_items", []), start=1):
            sub["sub_id"] = f"{seq}-{i}"
    return True


def _source_label(category: str, source_no: str) -> str:
    m = re.match(r"^([A-Za-zＡ-Ｚａ-ｚ]+)\s*[\.、．]", category or "")
    code = m.group(1) if m else ""
    if code and source_no:
        return f"{code}{source_no}"
    return source_no


def rows_to_items(
    rows: list[list[str]],
    mapping: dict[str, int],
    default_max_score: int = 5,
    unwrap_pdf: bool = False,
    merge_continuations: bool = False,
    row_styles: list[dict] | None = None,
    initial_section: str = "",
    initial_category: str = "",
) -> tuple[list[dict], list[str]]:
    """把数据行按列映射转换为模板条目（含子问题），并返回提示信息。

    统一模型：**每个带独立评分的行 = 一个评分项（item）**；同一行内拆出的多个问句是该评分项共享分值的
    sub_items。因此：
    - “序号 | 分值 | 检查项目(多问)” 的过程检查表 → 每行一个大项，多问共享分值；
    - “技术部分 / A.技术与标准管理 / 每行一题 + 评分列” 的供方调查表 → 每个问题一个评分项，
      分类标题只写入 section/category/group_path 元数据，不占评分项；
    - 分类内重复的 1,2,3 序号在分层模式下统一重排为全表 1..N，同时保留 source_no/source_label。
    """
    warnings: list[str] = []
    current_section = normalize_cell(initial_section)
    current_category = normalize_cell(initial_category)
    records: list[dict] = []

    def cell(row: list[str], field: str) -> str:
        col = mapping.get(field)
        if col is None or col >= len(row):
            return ""
        return normalize_cell(row[col])

    for r_idx, row in enumerate(rows):
        if not row:
            continue
        style = _row_style_at(row_styles, r_idx)
        item_no_raw = cell(row, FIELD_ITEM_NO)
        item_text_raw = cell(row, FIELD_ITEM_TEXT)
        max_raw = cell(row, FIELD_MAX_SCORE)
        score_raw = cell(row, FIELD_SCORE) if FIELD_SCORE in mapping else ""
        has_numeric_no = bool(re.fullmatch(r"\d{1,3}", compact(item_no_raw)))
        numeric_score = _is_number_cell(max_raw) or _is_number_cell(score_raw)

        # 1) 分类/大部类标题：无数字序号、无数字分值，文本命中强标题模式或样式标题
        if not has_numeric_no and not numeric_score:
            heading = detect_row_heading(row, style, allow_style=True)
            if heading:
                kind, text = heading
                if kind == "section":
                    current_section, current_category = text, ""
                else:
                    current_category = text
                continue

        # 2) 重复表头 / 汇总行 / 空文本
        repeated = header_mapping(row)
        if FIELD_ITEM_TEXT in repeated and is_header_mapping(repeated):
            continue
        if not item_text_raw.strip():
            continue
        if _is_summary_row(item_no_raw, item_text_raw):
            continue
        if not has_numeric_no and not numeric_score and _is_note_text(item_text_raw):
            # 表尾“评分规则表/说明/备注”等注释行不是检查题，也不能被当成上一题的续行。
            continue

        # 3) 续行：仅当没有独立数字序号、没有独立数字分值，且合并开关打开时，并入上一条评分项
        if merge_continuations and FIELD_ITEM_NO in mapping and not item_no_raw.strip() and records and not numeric_score:
            if _is_note_text(item_text_raw) or _is_summary_row(item_no_raw, item_text_raw):
                continue
            cont_lines = unwrap_pdf_lines(item_text_raw) if unwrap_pdf else clean_multiline(item_text_raw)
            cont_texts = split_questions(cont_lines)
            if cont_texts:
                records[-1]["sub_texts"].extend(cont_texts)
                continue

        # 4) 评分项
        max_score = _parse_int(max_raw, 0) if max_raw else 0
        if max_score <= 0 or max_score > 100:
            max_score = default_max_score
        logical_lines = unwrap_pdf_lines(item_text_raw) if unwrap_pdf else clean_multiline(item_text_raw)
        sub_texts = split_questions(logical_lines)
        if not sub_texts:
            continue
        records.append(
            {
                "source_no_raw": item_no_raw.strip(),
                "max_score": max_score,
                "sub_texts": sub_texts,
                "section": current_section,
                "category": current_category,
            }
        )

    hierarchical = any(r["section"] or r["category"] for r in records)
    items: list[dict] = []
    duplicate_nos: list[int] = []
    used_numbers: set[int] = set()
    last_no = 0

    if hierarchical:
        for seq, rec in enumerate(records, start=1):
            item_no = seq
            source_no = rec["source_no_raw"] if re.fullmatch(r"\d{1,3}", rec["source_no_raw"] or "") else str(seq)
            source_label = _source_label(rec["category"], source_no)
            sub_items = [
                {"sub_id": f"{item_no}-{i}", "text": text}
                for i, text in enumerate(rec["sub_texts"], start=1)
            ]
            item = {
                "item_no": item_no,
                "max_score": rec["max_score"],
                "raw_text": "\n".join(rec["sub_texts"]),
                "sub_items": sub_items,
                "source_no": source_no,
                "source_label": source_label,
            }
            if rec["section"]:
                item["section"] = rec["section"]
            if rec["category"]:
                item["category"] = rec["category"]
            group_path = [p for p in (rec["section"], rec["category"]) if p]
            if group_path:
                item["group_path"] = group_path
            items.append(item)
        return items, warnings

    # 扁平结构（无分类标题）：保持原有编号行为，兼容旧模板与旧测试
    for rec in records:
        parsed_no = _parse_int(rec["source_no_raw"], 0)
        if parsed_no > 0:
            item_no = parsed_no
            if item_no in used_numbers:
                duplicate_nos.append(item_no)
                item_no = last_no + 1
                while item_no in used_numbers:
                    item_no += 1
        else:
            item_no = last_no + 1
            while item_no in used_numbers:
                item_no += 1
        used_numbers.add(item_no)
        last_no = item_no
        sub_items = [
            {"sub_id": f"{item_no}-{i}", "text": text}
            for i, text in enumerate(rec["sub_texts"], start=1)
        ]
        items.append(
            {
                "item_no": item_no,
                "max_score": rec["max_score"],
                "raw_text": "\n".join(rec["sub_texts"]),
                "sub_items": sub_items,
            }
        )

    if duplicate_nos:
        warnings.append(f"检测到重复序号 {sorted(set(duplicate_nos))}，已自动顺延，请在预览中核对。")
    if items:
        nums = {it["item_no"] for it in items}
        max_no = max(nums)
        missing = [n for n in range(1, max_no + 1) if n not in nums]
        if missing:
            missing_text = "、".join(str(n) for n in missing)
            warnings.append(
                f"源文件缺少序号 {missing_text}（对应行可能为空行），已按原序号保留其余条目；"
                f"请核对是否需要补充，当前满分合计 {sum(it['max_score'] for it in items)} 分。"
            )
        if items and items[0]["item_no"] != 1 and 1 not in nums:
            warnings.append("首个检查项序号不是 1，请确认是否按原表保留。")
    return items, warnings
