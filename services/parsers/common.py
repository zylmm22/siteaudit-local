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

FIELD_LABELS = {
    FIELD_ITEM_NO: "序号",
    FIELD_MAX_SCORE: "分值",
    FIELD_SCORE: "得分",
    FIELD_ITEM_TEXT: "检查项目",
    FIELD_RECORD: "检查记录",
    FIELD_RESP_DEPT: "责任部门",
    FIELD_RESP_PERSON: "责任人",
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
    if any(k in t for k in ("检查记录", "检查情况", "问题描述", "不符合描述", "记录情况", "现场记录")):
        return FIELD_RECORD
    if any(k in t for k in ("检查得分", "实得分", "得分", "评分")):
        return FIELD_SCORE
    if any(k in t for k in ("分值", "标准分", "满分", "配分", "基准分", "权重")):
        return FIELD_MAX_SCORE
    if any(k in t for k in ("检查项目", "检查内容", "检查条款", "检查要素", "审核内容", "检查要求", "检查点", "项目内容")):
        return FIELD_ITEM_TEXT
    if low in ("项目", "内容", "条款", "检查项"):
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
    if no in ("合计", "小计", "总分", "总计"):
        return True
    return False


def rows_to_items(
    rows: list[list[str]],
    mapping: dict[str, int],
    default_max_score: int = 5,
    unwrap_pdf: bool = False,
    merge_continuations: bool = False,
) -> tuple[list[dict], list[str]]:
    """把数据行按列映射转换为模板条目（含子问题），并返回提示信息。

    merge_continuations=True（PDF）时，序号为空但“检查项目”有内容的行视为
    上一检查项跨页续行，合并回上一项的子问题，而不是新建一项。
    """
    warnings: list[str] = []
    items: list[dict] = []
    used_numbers: set[int] = set()
    last_no = 0
    duplicate_nos: list[int] = []

    def cell(row: list[str], field: str) -> str:
        col = mapping.get(field)
        if col is None or col >= len(row):
            return ""
        return normalize_cell(row[col])

    for row in rows:
        if not row:
            continue
        item_no_raw = cell(row, FIELD_ITEM_NO)
        item_text_raw = cell(row, FIELD_ITEM_TEXT)
        if not item_text_raw.strip():
            continue  # 空行（例如样本 PDF 中第 3 项所在的空行）直接跳过
        if _is_summary_row(item_no_raw, item_text_raw):
            continue
        # 跨页时可能重复出现的表头行
        repeated = header_mapping(row)
        if FIELD_ITEM_TEXT in repeated and is_header_mapping(repeated):
            continue

        # 跨页续行/纵向合并续行：仅当映射了“序号”列时，序号为空且检查项目有内容的行才合并回上一项
        if merge_continuations and FIELD_ITEM_NO in mapping and not item_no_raw.strip() and items:
            cont_lines = unwrap_pdf_lines(item_text_raw) if unwrap_pdf else clean_multiline(item_text_raw)
            cont_texts = split_questions(cont_lines)
            if cont_texts:
                prev = items[-1]
                merged_texts = [s["text"] for s in prev["sub_items"]] + cont_texts
                prev["sub_items"] = [
                    {"sub_id": f"{prev['item_no']}-{i}", "text": text}
                    for i, text in enumerate(merged_texts, start=1)
                ]
                prev["raw_text"] = "\n".join(merged_texts)
                continue

        # 序号：优先使用原表数字；缺失时自动补下一个未使用序号
        parsed_no = _parse_int(item_no_raw, 0)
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

        # 分值：原表有数字则采用，否则用表头推断的默认值（通常 5）
        max_raw = cell(row, FIELD_MAX_SCORE)
        max_score = _parse_int(max_raw, 0) if max_raw else 0
        if max_score <= 0 or max_score > 100:
            max_score = default_max_score

        logical_lines = unwrap_pdf_lines(item_text_raw) if unwrap_pdf else clean_multiline(item_text_raw)
        sub_texts = split_questions(logical_lines)
        if not sub_texts:
            continue
        sub_items = [
            {"sub_id": f"{item_no}-{i}", "text": text}
            for i, text in enumerate(sub_texts, start=1)
        ]
        items.append(
            {
                "item_no": item_no,
                "max_score": max_score,
                "raw_text": "\n".join(sub_texts),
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
