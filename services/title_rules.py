# -*- coding: utf-8 -*-
"""第 4 阶段修复 5：模板标题名称与最终报告标题规则（前后端共用同一套约定的 Python 实现）。

- 模板元数据：
    name            模板库显示名称（用户可编辑）
    template_name   模板自身的规范名称，如“过程监督检查记录”“供方调查表”
    title_template  可选标题格式，占位符 {name}=受检对象输入，{template}=template_name；
                    为空时按内置规则：过程监督检查记录走智能后缀，其他模板默认 "{name} - {template_name}"
- 记录元数据：
    meta.document_title 最终报告标题（所见即所得，允许用户任意修改）；
                        旧记录没有该字段时回退到 build_title(title_prefix) 的原标题逻辑。
"""
from __future__ import annotations

import re

PROCESS_TEMPLATE_NAME = "过程监督检查记录"
PROCESS_KEYWORDS = ("过程监督检查记录", "监督检查记录", "过程监督检查", "监督检查", "过程监督", "考核办法", "工序/部门")
GENERIC_TITLE_KEYWORDS = ("调查表", "检查表", "记录表", "考核表", "点检表", "确认表", "评审表", "自评表", "表单", "台账", "清单", "报告")
ORG_SUFFIXES = ("工序", "部门", "部", "车间", "科室", "班组", "中心", "分厂", "产线", "公司")
ORG_CONTAINS = ("工序", "部门", "生产线", "产线", "车间", "科室", "班组")


def clean_title_text(value: object) -> str:
    """清理从文档/文件名提取的标题：去书名号、序号、副本/版本后缀与末尾括号说明。"""
    text = str(value or "").strip()
    if not text:
        return ""
    text = text.replace("　", " ")
    text = re.sub(r"[\r\n\t]+", " ", text)
    text = re.sub(r"[《》〈〉]", "", text)
    text = re.sub(r"^(?:\d{1,3}\s*[\.、．)）]\s*)+", "", text)
    text = re.sub(r"\s+", " ", text).strip()
    # 去掉末尾 (1) / （1） / - 副本 / _final 等
    text = re.sub(r"\s*[\(（]\s*\d+\s*[\)）]\s*$", "", text)
    text = re.sub(r"\s*[-_－—]\s*(?:副本|copy|final|终稿|终版)\s*$", "", text, flags=re.I)
    # 去掉末尾的短括号说明，如“供方调查表（通用）” → “供方调查表”
    text = re.sub(r"\s*[\(（][^()（）]{1,16}[\)）]\s*$", "", text)
    return text.strip(" -_—－·:：|/\\")


def is_process_template(template_name: object, title_template: object = "", raw_name: object = "") -> bool:
    text = f"{template_name or ''} {title_template or ''} {raw_name or ''}"
    return any(k in text for k in PROCESS_KEYWORDS)


def normalize_template_name(template_name: object, fallback_name: object = "") -> str:
    """规范 template_name：过程监督检查类统一为“过程监督检查记录”，其他保留清理后的文档标题。"""
    raw = clean_title_text(template_name) or clean_title_text(fallback_name)
    if not raw:
        return "检查表"
    if is_process_template(raw, "", fallback_name):
        return PROCESS_TEMPLATE_NAME
    # 过长时截断，避免标题不可读
    return raw[:40]


def default_title_template(template_name: object) -> str:
    """返回模板默认标题格式：过程监督检查记录使用内置智能后缀（空串），其余为 "{name} - {template_name}"。"""
    tname = str(template_name or "").strip()
    if not tname or is_process_template(tname):
        return ""
    return "{name} - " + tname


def _render_title_template(title_prefix: str, template_name: str, title_template: str) -> str:
    rendered = title_template
    rendered = rendered.replace("{name}", title_prefix)
    rendered = rendered.replace("{title_prefix}", title_prefix)
    rendered = rendered.replace("{template}", template_name)
    rendered = rendered.replace("{template_name}", template_name)
    rendered = rendered.replace("{模板名称}", template_name)
    rendered = re.sub(r"[ \t]+", " ", rendered).strip()
    rendered = re.sub(r"^[\s\-–—_/|:：]+", "", rendered)
    rendered = re.sub(r"[\s\-–—_/|:：]+$", "", rendered)
    return rendered


def compose_document_title(title_prefix: object, template_name: object = "", title_template: object = "") -> str:
    """按模板规则生成建议标题。

    - 有 title_template：替换 {name}/{template} 占位符；
    - 无 title_template 且 template_name 非过程监督检查类：`{输入名称} - {template_name}`（输入为空则为 template_name）；
    - 过程监督检查记录或未提供 template_name：保留第 1 阶段智能规则（含 工序/部门/生产线 等后缀/关键字时拼
      `{输入}过程监督检查记录`，否则 `{输入}工序/部门过程监督检查记录`；输入为空为 `工序/部门过程监督检查记录`）。
    """
    prefix = str(title_prefix or "").strip()
    tname = str(template_name or "").strip()
    ttpl = str(title_template or "").strip()
    if ttpl:
        rendered = _render_title_template(prefix, tname, ttpl)
        if rendered:
            return rendered
        return tname or prefix or "工序/部门过程监督检查记录"
    if tname and not is_process_template(tname):
        return f"{prefix} - {tname}" if prefix else tname
    # 过程监督检查记录：智能后缀
    if not prefix:
        return "工序/部门过程监督检查记录"
    if prefix.endswith(ORG_SUFFIXES) or any(k in prefix for k in ORG_CONTAINS):
        return f"{prefix}过程监督检查记录"
    return f"{prefix}工序/部门过程监督检查记录"


def build_title(title_prefix: object, template_name: object = "", title_template: object = "") -> str:
    """统一入口：无模板信息时等价于第 1 阶段 build_title(prefix)。"""
    return compose_document_title(title_prefix, template_name, title_template)
