# -*- coding: utf-8 -*-
"""把规范化的检查记录转换为 Word / PDF 导出所需的展示上下文。

Word 套打和 PDF 内置排版引擎共用这里的文案拼装逻辑，
保证两种导出结果的文字内容、NC 追踪信息一致。
"""
from __future__ import annotations

import re

from services.domain import (
    DECISION_LABELS,
    ONSITE_LABELS,
    STATUS_LABELS,
    build_title,
    normalize_prev_ncs,
    signature_image_list,
    signature_name_list,
)

SIGNATURE_ROLE_LABELS = (
    ("leader", "检查组组长"),
    ("deputy", "检查组副组长"),
    ("members", "检查组成员"),
    ("auditee", "被检查人"),
)


def format_date_cn(value: str) -> str:
    """2026-03-31 -> 2026 年 3 月 31 日；无法识别时原样返回。"""
    text = str(value or "").strip()
    m = re.match(r"^(\d{4})-(\d{1,2})-(\d{1,2})", text)
    if not m:
        return text
    return f"{int(m.group(1))} 年 {int(m.group(2))} 月 {int(m.group(3))} 日"


def nc_status_label(nc: dict) -> str:
    decision = ((nc.get("review") or {}).get("decision")) or "pending"
    if decision == "accepted":
        return "已接受关闭"
    if decision == "rejected":
        return "已驳回重改"
    return "待整改 / 待评审"


def signature_slots(meta: dict) -> list[dict]:
    """按实际已签图片生成签字位；未签姓名只在完全没有图片时作为文字兜底。"""
    signatures = meta.get("signatures") or {}
    images = meta.get("signature_images") or {}
    slots: list[dict] = []
    for role, role_label in SIGNATURE_ROLE_LABELS:
        names = signature_name_list(signatures.get(role))
        role_images = signature_image_list(images.get(role))
        if not role_images and isinstance(signatures.get(role), str) and str(signatures.get(role)).startswith("data:"):
            role_images = [str(signatures[role])]
        signed = [
            (index, image)
            for index, image in enumerate(role_images)
            if isinstance(image, str) and image.startswith("data:" + "image/")
        ]
        if signed:
            for index, image in signed:
                slots.append(
                    {
                        "role": role,
                        "role_label": role_label,
                        "index": index,
                        "name": names[index] if index < len(names) else "",
                        "image": image,
                    }
                )
        else:
            slots.append(
                {
                    "role": role,
                    "role_label": role_label,
                    "index": 0,
                    "name": "、".join(names),
                    "image": "",
                }
            )
    return slots


def build_document_context(record: dict) -> dict:
    meta = record.get("meta", {})
    items = record.get("checklist_items", [])
    ncs = record.get("nc_records", [])
    prev_ncs = record.get("prev_unclosed_ncs", [])
    if not prev_ncs and meta.get("prev_record_id"):
        prev_ncs = normalize_prev_ncs([], default_source=meta.get("prev_record_id"))

    item_by_no = {it.get("item_no"): it for it in items}

    def link_text(nc: dict) -> str:
        item_no = nc.get("linked_item_no")
        sub_id = nc.get("linked_sub_id") or ""
        if item_no is None:
            return "未关联检查项"
        return f"关联第 {item_no} 项" + (f" · 子项 {sub_id}" if sub_id else "")

    # ---- NC 展示数据
    ncs_ctx: list[dict] = []
    linked_by_item: dict[int, list[dict]] = {}
    for nc in ncs:
        linked_by_item.setdefault(nc.get("linked_item_no"), []).append(nc)
        rect = nc.get("rectification") or {}
        review = nc.get("review") or {}
        decision = review.get("decision") or "pending"
        dept = nc.get("resp_dept") or ""
        person = nc.get("resp_person") or ""
        due = nc.get("due_date") or ""
        desc = nc.get("description") or "（未填写不符合描述）"
        extra_notes = []
        if nc.get("ai_ocr_note"):
            extra_notes.append(f"AI-OCR 辅助记录：{nc['ai_ocr_note']}")
        if nc.get("ai_vision_note"):
            extra_notes.append(f"AI 视觉辅助记录：{nc['ai_vision_note']}")
        description_text = desc + ("\n" + "\n".join(extra_notes) if extra_notes else "")
        # 两行展示，避免右侧“状态”/NC 编号在附件表头单元格内贴边或被裁切
        header_text = (
            f"{nc.get('nc_id', '')}　｜　严重程度：{nc.get('severity') or '一般'}"
            f"　｜　{link_text(nc)}"
            f"\n责任部门：{dept or '—'}　｜　责任人：{person or '—'}"
            f"　｜　整改期限：{due or '—'}　｜　状态：{nc_status_label(nc)}"
        )
        review_line = (
            f"评审结论：{DECISION_LABELS.get(decision, '待评审')}"
            f"　　评审意见：{review.get('comment') or '—'}"
            f"　　关闭日期：{review.get('close_date') or '—'}"
        )
        ncs_ctx.append(
            {
                **nc,
                "link_text": link_text(nc),
                "header_text": header_text,
                "description_text": description_text,
                "review_line": review_line,
                "measures": rect.get("measures") or "",
                "finish_date": rect.get("finish_date") or "",
                "resp_sign": rect.get("resp_sign") or "",
                "before_photos": nc.get("photos_before") or [],
                "after_photos": nc.get("photos_after") or rect.get("photos_after") or [],
            }
        )

    # ---- 主表行
    items_ctx: list[dict] = []
    for item in items:
        item_no = item.get("item_no")
        linked = linked_by_item.get(item_no, [])
        parts: list[str] = []
        summary = (item.get("record_summary") or "").strip()
        if summary:
            parts.append(summary)
        for nc in linked:
            desc = nc.get("description") or "（待填写不符合描述）"
            line = f"【{nc.get('nc_id', '')} · {nc.get('severity') or '一般'}】{desc}"
            if nc.get("due_date"):
                line += f"；整改期限：{nc['due_date']}"
            parts.append(line)
        record_text = "\n".join(parts)
        resp_dept = item.get("resp_dept") or next((nc.get("resp_dept") for nc in linked if nc.get("resp_dept")), "")
        resp_person = item.get("resp_person") or next((nc.get("resp_person") for nc in linked if nc.get("resp_person")), "")
        item_text = item.get("raw_text") or "\n".join(s.get("text", "") for s in item.get("sub_items", []))
        items_ctx.append(
            {
                "item_no": item_no,
                "max_score": item.get("max_score", 5),
                "score": item.get("score", 0),
                "item_text": item_text,
                "record_text": record_text,
                "item_photos": item.get("photos") or [],
                "resp_dept": resp_dept,
                "resp_person": resp_person,
            }
        )

    # ---- 上期遗留 NC
    prev_ctx: list[dict] = []
    for p in prev_ncs:
        rect = p.get("rectification") or {}
        review = p.get("review") or {}
        onsite = p.get("onsite_review") or {}
        decision = review.get("decision") or "pending"
        resp_text = f"{p.get('resp_dept') or '—'} / {p.get('resp_person') or '—'}"
        desc = p.get("description") or "（未填写）"
        description_text = desc + (f"\n原整改期限：{p.get('due_date') or '—'}")
        measures = rect.get("measures") or "—"
        measures_text = measures + f"\n完成日期：{rect.get('finish_date') or '—'}"
        orig_review = DECISION_LABELS.get(decision, "待评审")
        if review.get("comment"):
            orig_review += f"\n{review['comment']}"
        onsite_result = onsite.get("result") or "pending"
        onsite_text = ONSITE_LABELS.get(onsite_result, "待复查")
        if onsite.get("note"):
            onsite_text += f"\n{onsite['note']}"
        if onsite.get("photos"):
            onsite_text += f"\n（附现场照片 {len(onsite['photos'])} 张）"
        prev_ctx.append(
            {
                **p,
                "resp_text": resp_text,
                "description_text": description_text,
                "measures_text": measures_text,
                "orig_review_text": orig_review,
                "onsite_text": onsite_text,
                "onsite_photos": onsite.get("photos") or [],
            }
        )

    total = meta.get("total_score", 0)
    max_total = meta.get("max_total_score", 0)
    slots = signature_slots(meta)
    return {
        "record_id": meta.get("record_id", ""),
        "check_date_cn": format_date_cn(meta.get("check_date", "")),
        "title": meta.get("document_title") or build_title(meta.get("title_prefix", ""), meta.get("template_name", ""), meta.get("title_template", "")),
        "title_prefix_display": meta.get("title_prefix") or meta.get("template_name") or "工序 / 部门",
        "total_score": total,
        "max_total_score": max_total,
        "total_display": f"{total} 分（满分 {max_total} 分）",
        "status_label": STATUS_LABELS.get(meta.get("status", "draft"), "草稿"),
        "items": items_ctx,
        "ncs": ncs_ctx,
        "nc_count": len(ncs_ctx),
        "prev_ncs": prev_ctx,
        "prev_count": len(prev_ctx),
        "prev_record_display": meta.get("prev_record_id") or "未关联",
        "signatures": meta.get("signatures") or {},
        "signature_images": meta.get("signature_images") or {},
        "signature_slots": slots,
    }
