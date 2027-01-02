# -*- coding: utf-8 -*-
"""领域规则：模板/记录规范化、编号生成、NC 自动联动与分数汇总。

这里是整个系统的“业务真相”所在。无论数据来自 PC 界面、JSON/XML 导入
还是后续第 4 阶段的整改回执，保存前都会经过 normalize_record()，
从而保证归档结构一致、分数与 NC 关联不会漂移。
"""
from __future__ import annotations

import copy
import hashlib
import mimetypes
import re
import uuid
from datetime import date
from typing import Any

from config import AI_MODES, SCHEMA_VERSION
from services.errors import ValidationError
from services.parsers.common import clean_multiline, normalize_cell, split_questions
from services.storage import is_safe_image_data_url, now_iso, validate_id
from services.title_rules import (
    build_title as _compose_title,
    default_title_template,
    is_process_template,
    normalize_template_name,
)

SUB_STATUSES = ("pending", "pass", "fail", "na")
NC_DECISIONS = ("pending", "accepted", "rejected")
RECORD_STATUSES = ("draft", "completed", "closed")
SEVERITIES = ("一般", "严重", "观察项")
ONSITE_RESULTS = ("pending", "closed", "open")
DATA_IMAGE_PREFIX = "data:" + "image/"
SIGNATURE_ROLES = ("leader", "deputy", "members", "auditee")

DECISION_LABELS = {"pending": "待评审", "accepted": "接受关闭", "rejected": "驳回重改"}
STATUS_LABELS = {"draft": "草稿", "completed": "已完成", "closed": "已归档"}
SUB_STATUS_LABELS = {"pending": "未检", "pass": "符合", "fail": "不符合", "na": "不适用"}
ONSITE_LABELS = {"pending": "待复查", "closed": "已整改关闭", "open": "仍未关闭"}


# --------------------------------------------------------------------------- 基础工具
def _to_int(value: Any, default: int = 0) -> int:
    if value is None or value == "":
        return default
    if isinstance(value, bool):
        return int(value)
    try:
        if isinstance(value, float):
            return int(round(value))
        if isinstance(value, str):
            m = re.search(r"-?\d+", value)
            return int(m.group(0)) if m else default
        return int(value)
    except (TypeError, ValueError):
        return default


def _text(value: Any) -> str:
    if value is None:
        return ""
    return str(value).strip()


def signature_image_list(value: Any) -> list[str]:
    """把单签字符串或多签数组统一成按签字人顺序排列的图片列表。"""
    values = [value] if isinstance(value, str) else (value if isinstance(value, list) else [])
    return [item.strip() if isinstance(item, str) else "" for item in values]


def signature_name_list(value: Any) -> list[str]:
    """拆分签字栏内的多人姓名，保留输入顺序。"""
    text = _text(value)
    if not text or text.startswith(DATA_IMAGE_PREFIX):
        return []
    return [part.strip() for part in re.split(r"[、,，;；\n]+", text) if part.strip()]


def _is_signature_image(value: Any) -> bool:
    return is_safe_image_data_url(value)


def _safe_photo_path(value: Any) -> str:
    """照片路径只能是 images/ 下的规范相对路径，拒绝绝对路径、盘符与 .. 穿越。"""
    path = _text(value).replace("\\", "/")
    if not path or path.startswith("/") or re.match(r"^[A-Za-z]:", path):
        return ""
    parts = path.split("/")
    if any(part in ("", ".", "..") for part in parts) or parts[0] != "images":
        return ""
    return path


def _legacy_signer_id(role: str, index: int, name: str, image: str) -> str:
    """为没有 id 的旧数据生成确定性 id，保证重复读取/规范化时基线 id 不漂移。"""
    digest = hashlib.sha1()
    for part in (role, str(index), name, image):
        digest.update(part.encode("utf-8"))
        digest.update(b"\x1f")
    return "sg-" + digest.hexdigest()[:16]


def _canonical_role_entries(role: str, items: Any) -> list[dict[str, str]]:
    if not isinstance(items, list):
        return []
    seen: set[str] = set()
    entries: list[dict[str, str]] = []
    for index, item in enumerate(items):
        if not isinstance(item, dict):
            continue
        name = _text(item.get("name"))
        image_raw = item.get("image")
        image = image_raw.strip() if _is_signature_image(image_raw) else ""
        if not name and not image:
            continue
        signer_id = _text(item.get("id"))
        if not signer_id or signer_id in seen:
            base = _legacy_signer_id(role, index, name, image)
            signer_id = base
            suffix = 1
            while signer_id in seen:
                signer_id = f"{base}-{suffix}"
                suffix += 1
        seen.add(signer_id)
        entries.append({"id": signer_id, "name": name, "image": image})
    return entries


def _legacy_role_entries(source: dict, role: str) -> list[dict[str, str]]:
    raw_sigs = source.get("signatures") if isinstance(source.get("signatures"), dict) else {}
    raw_imgs = source.get("signature_images") if isinstance(source.get("signature_images"), dict) else {}
    sig_val = _text(raw_sigs.get(role))
    images = signature_image_list(raw_imgs.get(role))
    if _is_signature_image(sig_val):
        # 旧客户端把唯一签名图写在 signatures[role]；与 signature_images 不一致时视为现场重签，以它为准。
        if not any(_is_signature_image(img) for img in images) or sig_val.strip() not in {img.strip() for img in images}:
            images = [sig_val]
        sig_val = ""
    names = signature_name_list(sig_val)
    count = max(len(names), len(images))
    entries: list[dict[str, str]] = []
    for index in range(count):
        name = names[index] if index < len(names) else ""
        image = images[index] if index < len(images) and _is_signature_image(images[index]) else ""
        if not name and not image:
            continue
        entries.append({"id": _legacy_signer_id(role, index, name, image), "name": name, "image": image})
    return entries


def canonical_signers(meta: Any) -> dict[str, list[dict[str, str]]]:
    """返回各角色按签字人排列的规范记录：``[{id, name, image}]``。

    - 每个角色独立判断权威来源：``meta.signers[role]`` 含至少一个有效签字人时使用规范记录
      （包含尚未手写的待签姓名，此时 image 为空串）；该角色缺失/为空/全部无效时，仅对该角色
      回退迁移旧字段 ``signatures`` / ``signature_images``；
    - 这样旧缓存页面或只提交部分角色的客户端不会因其他角色已有规范数据而清空旧签名；
    - 对同一份旧数据结果稳定（id 由内容确定性生成），可在每次读取时重复调用。
    """
    source = meta if isinstance(meta, dict) else {}
    raw = source.get("signers") if isinstance(source.get("signers"), dict) else {}
    result: dict[str, list[dict[str, str]]] = {}
    for role in SIGNATURE_ROLES:
        entries = _canonical_role_entries(role, raw.get(role))
        if not entries:
            entries = _legacy_role_entries(source, role)
        if entries:
            result[role] = entries
    return result


def legacy_signature_mirrors(signers: dict[str, list[dict[str, str]]]) -> tuple[dict[str, str], dict[str, str | list[str]]]:
    """由规范签字人记录派生旧版 ``signatures`` / ``signature_images`` 镜像，兼容旧读取方。"""
    names_map: dict[str, str] = {}
    images_map: dict[str, str | list[str]] = {}
    for role in SIGNATURE_ROLES:
        entries = signers.get(role) or []
        names_map[role] = "、".join(entry["name"] for entry in entries if entry.get("name"))
        last_signed = -1
        for index, entry in enumerate(entries):
            if _is_signature_image(entry.get("image")):
                last_signed = index
        if last_signed >= 0:
            images = [entry.get("image") or "" for entry in entries[: last_signed + 1]]
            images_map[role] = images[0] if len(images) == 1 else images
    return names_map, images_map


def _today_iso(today: str | None = None) -> str:
    return today or date.today().isoformat()


# --------------------------------------------------------------------------- 模板
def _item_group_fields(raw: dict) -> dict:
    """提取可选的分类/来源元数据（旧模板/旧记录缺失时返回空字典，不虚构字段）。

    统一模型：每个带独立评分的行 = 一个评分项；分类标题只作为 section/category/group_path
    元数据挂在评分项上，不占评分项、不参与计分。
    """
    if not isinstance(raw, dict):
        return {}
    out: dict = {}
    section = normalize_cell(raw.get("section"))
    category = normalize_cell(raw.get("category"))
    path_raw = raw.get("group_path")
    path = [normalize_cell(x) for x in path_raw if normalize_cell(x)] if isinstance(path_raw, list) else []
    if not path:
        path = [p for p in (section, category) if p]
    if not section and path:
        section = path[0]
    if not category and len(path) > 1:
        category = path[1]
    if section:
        out["section"] = section
    if category:
        out["category"] = category
    if path:
        out["group_path"] = path
    source_no = _text(raw.get("source_no"))
    source_label = _text(raw.get("source_label"))
    if source_no:
        out["source_no"] = source_no
    if source_label:
        out["source_label"] = source_label
    return out


def normalize_template(payload: dict, template_id: str) -> dict:
    """规范化检查表模板；items 里的子问题会重新生成 sub_id 与 raw_text。"""
    if not isinstance(payload, dict):
        raise ValidationError("模板数据格式不正确。")
    raw_items = payload.get("items")
    if not isinstance(raw_items, list) or not raw_items:
        raise ValidationError("检查表至少需要包含一个检查项。")

    items: list[dict] = []
    used_numbers: set[int] = set()
    for index, raw in enumerate(raw_items, start=1):
        if not isinstance(raw, dict):
            raise ValidationError(f"第 {index} 个检查项格式不正确。")
        item_no = _to_int(raw.get("item_no"), index)
        if item_no <= 0:
            raise ValidationError(f"第 {index} 个检查项的序号必须是正整数。")
        if item_no in used_numbers:
            raise ValidationError(f"检查项序号重复：{item_no}。请修改后再保存。")
        used_numbers.add(item_no)

        max_score = _to_int(raw.get("max_score"), 5)
        if max_score < 1 or max_score > 100:
            raise ValidationError(f"检查项 {item_no} 的分值必须在 1-100 之间。")

        sub_texts: list[str] = []
        raw_subs = raw.get("sub_items")
        if isinstance(raw_subs, list):
            for sub in raw_subs:
                if isinstance(sub, dict):
                    txt = normalize_cell(sub.get("text", ""))
                else:
                    txt = normalize_cell(sub)
                if txt:
                    sub_texts.append(txt)
        if not sub_texts:
            raw_text = _text(raw.get("raw_text"))
            if raw_text:
                sub_texts = split_questions(clean_multiline(raw_text))
        if not sub_texts:
            raise ValidationError(f"检查项 {item_no} 至少需要一个非空的子问题。")

        sub_items = [
            {"sub_id": f"{item_no}-{i}", "text": text}
            for i, text in enumerate(sub_texts, start=1)
        ]
        item = {
            "item_no": item_no,
            "max_score": max_score,
            "raw_text": "\n".join(sub_texts),
            "sub_items": sub_items,
        }
        item.update(_item_group_fields(raw))
        items.append(item)

    source_type = _text(payload.get("source_type")) or "manual"
    warnings = payload.get("warnings") if isinstance(payload.get("warnings"), list) else []
    # 第 4 阶段修复 5：模板自身名称 template_name 与可选标题格式 title_template
    raw_name = _text(payload.get("name")) or "未命名检查表"
    template_name = normalize_template_name(_text(payload.get("template_name")) or raw_name, raw_name)
    title_template = _text(payload.get("title_template"))
    if not title_template and not is_process_template(template_name):
        title_template = default_title_template(template_name)
    result = {
        "schema_version": SCHEMA_VERSION,
        "template_id": validate_id(template_id, "模板 ID"),
        "name": raw_name,
        "template_name": template_name,
        "title_template": title_template,
        "source_filename": _text(payload.get("source_filename")),
        "source_type": source_type,
        "default_max_score": _to_int(payload.get("default_max_score"), 5) or 5,
        "items": items,
        "warnings": [str(w) for w in warnings if str(w).strip()],
    }
    if payload.get("created_at"):
        result["created_at"] = _text(payload.get("created_at"))
    return result


# --------------------------------------------------------------------------- 标题 / NC 编号
def build_title(title_prefix: str, template_name: str = "", title_template: str = "") -> str:
    """生成报告标题（第 4 阶段修复 5）。

    - 无模板信息时保持第 1 阶段智能规则：精密加工一工序 → 精密加工一工序过程监督检查记录；
    - 过程监督检查记录模板：按输入是否含 工序/部门/生产线 等智能拼接；
    - 供方调查表等自定义模板：默认 `{输入名称} - {template_name}`，或按 title_template 占位符渲染；
    - 最终记录标题保存在 meta.document_title，允许用户手动修改成任意完整标题。
    """
    return _compose_title(title_prefix, template_name, title_template)


def nc_prefix(record_id: str) -> str:
    rid = _text(record_id)
    if rid.startswith("GCJL-"):
        base = rid[5:]
    else:
        base = re.sub(r"[^A-Za-z0-9]+", "-", rid).strip("-") or "LOCAL"
    return base


def _next_nc_id(prefix: str, used_ids: set[str]) -> str:
    pattern = re.compile(rf"^NC-{re.escape(prefix)}-(\d+)$")
    max_seq = 0
    for nid in used_ids:
        m = pattern.match(nid)
        if m:
            max_seq = max(max_seq, int(m.group(1)))
    seq = max_seq + 1
    candidate = f"NC-{prefix}-{seq:02d}"
    while candidate in used_ids:
        seq += 1
        candidate = f"NC-{prefix}-{seq:02d}"
    used_ids.add(candidate)
    return candidate


# --------------------------------------------------------------------------- NC / 照片
def _guess_mime(path: str, mime: str = "") -> str:
    if mime:
        return mime
    guessed, _ = mimetypes.guess_type(path)
    return guessed or "image/jpeg"


def copy_photo_ai_meta(source: dict, target: dict) -> dict:
    """把照片上的第 3 阶段 AI 跟踪字段（ai_modes / ai_updated_at）复制到新照片对象。

    归档导入、手机回传重新落盘照片时会生成新的照片字典，需保留“已识别模式”标记，
    避免批量识别把已分析过的照片再次当作待分析。返回 target 便于链式使用。
    """
    if not isinstance(source, dict) or not isinstance(target, dict):
        return target
    modes_raw = source.get("ai_modes")
    if isinstance(modes_raw, list):
        modes: list[str] = []
        for m in modes_raw:
            if isinstance(m, str) and m in AI_MODES and m not in modes:
                modes.append(m)
        if modes:
            target["ai_modes"] = modes
    updated = _text(source.get("ai_updated_at"))
    if updated:
        target["ai_updated_at"] = updated
    return target


def _normalize_photo(photo: Any) -> dict | None:
    if isinstance(photo, str):
        path = _safe_photo_path(photo)
        if not path:
            return None
        filename = path.split("/")[-1]
        return {
            "id": f"ph_{uuid.uuid4().hex[:10]}",
            "filename": filename,
            "mime": _guess_mime(filename),
            "path": path,
            "caption": "",
        }
    if not isinstance(photo, dict):
        return None
    path = _safe_photo_path(photo.get("path"))
    if not path:
        return None
    filename = _text(photo.get("filename")) or path.split("/")[-1]
    result = {
        "id": _text(photo.get("id")) or f"ph_{uuid.uuid4().hex[:10]}",
        "filename": filename,
        "mime": _guess_mime(filename, _text(photo.get("mime"))),
        "path": path,
        "caption": _text(photo.get("caption")),
    }
    # 第 3 阶段：照片级 AI 识别标记（可选字段，旧记录/旧归档缺省时自动忽略）
    return copy_photo_ai_meta(photo, result)


def _normalize_photos(value: Any) -> list[dict]:
    if not isinstance(value, list):
        return []
    result: list[dict] = []
    seen_ids: set[str] = set()
    for raw in value:
        photo = _normalize_photo(raw)
        if not photo:
            continue
        if photo["id"] in seen_ids:
            photo["id"] = f"ph_{uuid.uuid4().hex[:10]}"
        seen_ids.add(photo["id"])
        result.append(photo)
    return result


def new_nc(record_id: str, item_no: int, sub_id: str, used_ids: set[str] | None = None, today: str | None = None) -> dict:
    """创建一张空白 NC 卡片（自动编号）。"""
    used = used_ids if used_ids is not None else set()
    prefix = nc_prefix(record_id)
    nc_id = _next_nc_id(prefix, used)
    return {
        "nc_id": nc_id,
        "linked_item_no": item_no,
        "linked_sub_id": sub_id,
        "severity": "一般",
        "description": "",
        "photos_before": [],
        "ai_ocr_note": "",
        "ai_vision_note": "",
        "resp_dept": "",
        "resp_person": "",
        "due_date": "",
        "rectification": {
            "measures": "",
            "finish_date": "",
            "photos_after": [],
            "resp_sign": "",
        },
        "review": {"decision": "pending", "comment": "", "close_date": ""},
    }


def _normalize_review(raw: Any, today: str) -> dict:
    raw = raw if isinstance(raw, dict) else {}
    decision = _text(raw.get("decision")) or "pending"
    if decision not in NC_DECISIONS:
        decision = "pending"
    close_date = _text(raw.get("close_date"))
    if decision == "accepted":
        if not close_date:
            close_date = today
    else:
        close_date = ""
    return {"decision": decision, "comment": _text(raw.get("comment")), "close_date": close_date}


def _normalize_rectification(raw: Any) -> dict:
    raw = raw if isinstance(raw, dict) else {}
    return {
        "measures": _text(raw.get("measures")),
        "finish_date": _text(raw.get("finish_date")),
        "photos_after": _normalize_photos(raw.get("photos_after")),
        "resp_sign": _text(raw.get("resp_sign")),
    }


def _is_untouched_nc(nc: dict) -> bool:
    """自动生成后用户尚未填写任何内容的 NC，可在子项改回符合时自动撤销。"""
    rect = nc.get("rectification", {})
    review = nc.get("review", {})
    return not any(
        [
            nc.get("description"),
            nc.get("photos_before"),
            nc.get("ai_ocr_note"),
            nc.get("ai_vision_note"),
            nc.get("resp_dept"),
            nc.get("resp_person"),
            nc.get("due_date"),
            rect.get("measures"),
            rect.get("finish_date"),
            rect.get("photos_after"),
            rect.get("resp_sign"),
            review.get("decision") != "pending",
            review.get("comment"),
            review.get("close_date"),
        ]
    )


def _normalize_current_nc(raw: dict, record_id: str, used_ids: set[str], today: str) -> dict:
    nc_id = _text(raw.get("nc_id"))
    if not nc_id:
        nc_id = _next_nc_id(nc_prefix(record_id), used_ids)
    elif nc_id in used_ids:
        # 同一记录内 nc_id 必须唯一（回执合并/AI 定位均按 nc_id 匹配），重复时自动分配新编号
        nc_id = _next_nc_id(nc_prefix(record_id), used_ids)
    else:
        used_ids.add(nc_id)
    linked_item_raw = raw.get("linked_item_no")
    linked_item_no: int | None = None
    if linked_item_raw not in (None, ""):
        parsed = _to_int(linked_item_raw, 0)
        linked_item_no = parsed if parsed > 0 else None
    severity = _text(raw.get("severity")) or "一般"
    if severity not in SEVERITIES:
        severity = "一般"
    return {
        "nc_id": nc_id,
        "linked_item_no": linked_item_no,
        "linked_sub_id": _text(raw.get("linked_sub_id")),
        "severity": severity,
        "description": _text(raw.get("description")),
        "photos_before": _normalize_photos(raw.get("photos_before")),
        "ai_ocr_note": _text(raw.get("ai_ocr_note")),
        "ai_vision_note": _text(raw.get("ai_vision_note")),
        "resp_dept": _text(raw.get("resp_dept")),
        "resp_person": _text(raw.get("resp_person")),
        "due_date": _text(raw.get("due_date")),
        "rectification": _normalize_rectification(raw.get("rectification")),
        "review": _normalize_review(raw.get("review"), today),
    }


def normalize_prev_ncs(raw_list: Any, today: str | None = None, default_source: str = "") -> list[dict]:
    """规范化上期遗留未关闭 NC（保留原始 NC 内容，附加现场复查字段）。"""
    if not isinstance(raw_list, list):
        return []
    today = _today_iso(today)
    result: list[dict] = []
    used: set[str] = set()
    for idx, raw in enumerate(raw_list, start=1):
        if not isinstance(raw, dict):
            continue
        nc = _normalize_current_nc(copy.deepcopy(raw), _text(raw.get("source_record_id")) or default_source or "PREV", used, today)
        if not _text(raw.get("nc_id")):
            cand = f"PREV-{idx:02d}"
            suffix = 2
            while cand in used:
                cand = f"PREV-{idx:02d}-{suffix}"
                suffix += 1
            nc["nc_id"] = cand
            used.add(cand)
        source = _text(raw.get("source_record_id")) or default_source
        nc["source_record_id"] = source
        onsite_raw = raw.get("onsite_review") if isinstance(raw.get("onsite_review"), dict) else {}
        onsite_result = _text(onsite_raw.get("result")) or "pending"
        if onsite_result not in ONSITE_RESULTS:
            onsite_result = "pending"
        nc["onsite_review"] = {
            "result": onsite_result,
            "note": _text(onsite_raw.get("note")),
            "checked_at": _text(onsite_raw.get("checked_at")),
            "photos": _normalize_photos(onsite_raw.get("photos")),
        }
        result.append(nc)
    return result


def extract_unclosed_ncs(record: dict) -> list[dict]:
    """从归档记录中筛选 review.decision != accepted 的 NC，用于新任务“上期遗留复查”。"""
    meta = record.get("meta", {}) if isinstance(record, dict) else {}
    source_id = _text(meta.get("record_id"))
    ncs = record.get("nc_records", []) if isinstance(record, dict) else []
    unclosed = []
    for nc in ncs:
        if not isinstance(nc, dict):
            continue
        decision = _text((nc.get("review") or {}).get("decision")) or "pending"
        if decision != "accepted":
            unclosed.append(copy.deepcopy(nc))
    return normalize_prev_ncs(unclosed, default_source=source_id)


# --------------------------------------------------------------------------- 记录
def normalize_record(record: dict, today: str | None = None) -> dict:
    """规范化检查记录：校验字段、同步 NC、汇总总分，返回全新的规范结构。"""
    if not isinstance(record, dict):
        raise ValidationError("检查记录格式不正确。")
    today = _today_iso(today)
    raw_meta = record.get("meta") if isinstance(record.get("meta"), dict) else {}
    record_id = validate_id(_text(raw_meta.get("record_id")), "记录编号")

    # ---- 检查项
    raw_items = record.get("checklist_items")
    if not isinstance(raw_items, list):
        raise ValidationError("检查记录缺少 checklist_items。")
    items: list[dict] = []
    used_item_nos: set[int] = set()
    for idx, raw in enumerate(raw_items, start=1):
        if not isinstance(raw, dict):
            raise ValidationError(f"第 {idx} 个检查项格式不正确。")
        item_no = _to_int(raw.get("item_no"), idx)
        if item_no <= 0 or item_no in used_item_nos:
            raise ValidationError(f"检查项序号非法或重复：{item_no}。")
        used_item_nos.add(item_no)
        max_score = _to_int(raw.get("max_score"), 5)
        if max_score < 1 or max_score > 100:
            max_score = 5
        score = _to_int(raw.get("score"), 0)
        score = max(0, min(max_score, score))

        raw_subs = raw.get("sub_items")
        subs: list[dict] = []
        if isinstance(raw_subs, list) and raw_subs:
            used_sub_ids: set[str] = set()
            for s_idx, sub in enumerate(raw_subs, start=1):
                if isinstance(sub, dict):
                    text = normalize_cell(sub.get("text", ""))
                    sub_id = _text(sub.get("sub_id"))
                    status = _text(sub.get("status")) or "pending"
                else:
                    text = normalize_cell(sub)
                    sub_id = ""
                    status = "pending"
                if not text:
                    continue
                if not sub_id:
                    sub_id = f"{item_no}-{s_idx}"
                while sub_id in used_sub_ids:
                    sub_id = f"{sub_id}-{s_idx}"
                used_sub_ids.add(sub_id)
                if status not in SUB_STATUSES:
                    status = "pending"
                subs.append({"sub_id": sub_id, "text": text, "status": status})
        else:
            raw_text = _text(raw.get("raw_text"))
            for s_idx, text in enumerate(split_questions(clean_multiline(raw_text)), start=1):
                subs.append({"sub_id": f"{item_no}-{s_idx}", "text": text, "status": "pending"})
        if not subs:
            raise ValidationError(f"检查项 {item_no} 至少需要一个子问题。")

        rec_item = {
            "item_no": item_no,
            "max_score": max_score,
            "score": score,
            "raw_text": "\n".join(s["text"] for s in subs),
            "sub_items": subs,
            "record_summary": _text(raw.get("record_summary")),
            "resp_dept": _text(raw.get("resp_dept")),
            "resp_person": _text(raw.get("resp_person")),
            # 第 3 阶段：检查项级现场照片与只读 AI 参考（未判不符合的检查项也可拍照识别）
            "photos": _normalize_photos(raw.get("photos")),
            "ai_ocr_note": _text(raw.get("ai_ocr_note")),
            "ai_vision_note": _text(raw.get("ai_vision_note")),
        }
        rec_item.update(_item_group_fields(raw))
        items.append(rec_item)
    if not items:
        raise ValidationError("检查记录至少需要一个检查项。")

    # ---- NC 规范化 + 自动联动
    raw_ncs = record.get("nc_records") if isinstance(record.get("nc_records"), list) else []
    used_nc_ids: set[str] = set()
    normalized_ncs: list[dict] = []
    for raw in raw_ncs:
        if not isinstance(raw, dict):
            continue
        nc = _normalize_current_nc(raw, record_id, used_nc_ids, today)
        normalized_ncs.append(nc)

    sub_status: dict[tuple[int, str], str] = {}
    failed_subs: list[tuple[int, str]] = []
    for item in items:
        for sub in item["sub_items"]:
            key = (item["item_no"], sub["sub_id"])
            sub_status[key] = sub["status"]
            if sub["status"] == "fail":
                failed_subs.append(key)

    # 子项已不再“不符合”且卡片仍为空白时，自动撤销误触发的空卡片
    kept: list[dict] = []
    for nc in normalized_ncs:
        key = (nc.get("linked_item_no"), nc.get("linked_sub_id"))
        if key in sub_status and sub_status[key] != "fail" and _is_untouched_nc(nc):
            continue
        kept.append(nc)

    linked_keys = {(nc.get("linked_item_no"), nc.get("linked_sub_id")) for nc in kept}
    for item_no, sub_id in failed_subs:
        if (item_no, sub_id) in linked_keys:
            continue
        nc = new_nc(record_id, item_no, sub_id, used_ids=used_nc_ids, today=today)
        kept.append(nc)
        linked_keys.add((item_no, sub_id))

    # ---- meta
    # 签字人记录是唯一事实来源：新客户端提交 meta.signers；旧记录/旧客户端从
    # signatures（姓名文本）+ signature_images（按位置排列的图片）迁移，id 确定性生成。
    signers = canonical_signers(raw_meta)
    signatures, signature_images = legacy_signature_mirrors(signers)

    status = _text(raw_meta.get("status")) or "draft"
    if status not in RECORD_STATUSES:
        status = "draft"
    if status == "closed":
        # 闭环不变量：已归档任务必须有 NC，且全部为“接受关闭”；不接受 status=closed 与待评审/驳回并存。
        if not kept or any(((nc.get("review") or {}).get("decision") or "pending") != "accepted" for nc in kept):
            raise ValidationError("主任务标记为已归档前，必须所有不符合项均已“接受关闭”。", "closed_requires_all_accepted")

    prev_raw = record.get("prev_unclosed_ncs") or []
    prev_record_id = _text(raw_meta.get("prev_record_id"))
    if not prev_record_id and isinstance(prev_raw, list):
        for p in prev_raw:
            if isinstance(p, dict) and _text(p.get("source_record_id")):
                prev_record_id = _text(p.get("source_record_id"))
                break
    prev_ncs = normalize_prev_ncs(prev_raw, today=today, default_source=prev_record_id)

    title_prefix = _text(raw_meta.get("title_prefix"))
    template_id = _text(raw_meta.get("template_id"))
    template_name = _text(raw_meta.get("template_name"))
    title_template = _text(raw_meta.get("title_template"))
    # 最终报告标题：优先用户可编辑的 document_title；旧记录缺失时回退原标题逻辑（不报错）
    document_title = _text(raw_meta.get("document_title")) or _compose_title(title_prefix, template_name, title_template)
    meta = {
        "record_id": record_id,
        "title_prefix": title_prefix,
        "document_title": document_title,
        "template_id": template_id,
        "template_name": template_name,
        "title_template": title_template,
        "check_date": _text(raw_meta.get("check_date")) or today,
        "total_score": sum(it["score"] for it in items),
        "max_total_score": sum(it["max_score"] for it in items),
        "status": status,
        "prev_record_id": prev_record_id,
        "signatures": signatures,
        "signers": signers,
        "created_at": _text(raw_meta.get("created_at")) or now_iso(),
        "updated_at": now_iso(),
    }
    rev = _to_int(raw_meta.get("revision"), 0)
    if rev > 0:
        meta["revision"] = rev
    if signature_images:
        meta["signature_images"] = signature_images

    return {
        "schema_version": SCHEMA_VERSION,
        "meta": meta,
        "checklist_items": items,
        "nc_records": kept,
        "prev_unclosed_ncs": prev_ncs,
    }


def create_record_from_template(
    template: dict,
    record_id: str,
    title_prefix: str = "",
    check_date: str | None = None,
    prev_record_id: str = "",
    prev_unclosed_ncs: list[dict] | None = None,
    today: str | None = None,
    document_title: str | None = None,
) -> dict:
    today = _today_iso(today)
    # 解析模板元数据（旧模板缺少 template_name/title_template 时自动推导，保持向后兼容）
    raw_tpl_name = _text(template.get("template_name")) or _text(template.get("name"))
    template_name = normalize_template_name(raw_tpl_name, _text(template.get("source_filename"))) if raw_tpl_name else ""
    title_template = _text(template.get("title_template"))
    if not title_template and template_name and not is_process_template(template_name):
        title_template = default_title_template(template_name)
    final_title = _text(document_title) or _compose_title(_text(title_prefix), template_name, title_template)
    items = []
    for raw in template.get("items", []):
        sub_items = [
            {"sub_id": s["sub_id"], "text": s["text"], "status": "pending"}
            for s in raw.get("sub_items", [])
        ]
        rec_item = {
            "item_no": raw["item_no"],
            "max_score": raw.get("max_score", 5),
            "score": 0,
            "raw_text": "\n".join(s["text"] for s in sub_items),
            "sub_items": sub_items,
            "record_summary": "",
            "resp_dept": "",
            "resp_person": "",
            "photos": [],
            "ai_ocr_note": "",
            "ai_vision_note": "",
        }
        rec_item.update(_item_group_fields(raw))
        items.append(rec_item)
    draft = {
        "schema_version": SCHEMA_VERSION,
        "meta": {
            "record_id": record_id,
            "title_prefix": _text(title_prefix),
            "document_title": final_title,
            "template_id": _text(template.get("template_id")),
            "template_name": template_name,
            "title_template": title_template,
            "check_date": check_date or today,
            "status": "draft",
            "prev_record_id": prev_record_id,
            "signatures": {"leader": "", "deputy": "", "members": "", "auditee": ""},
        },
        "checklist_items": items,
        "nc_records": [],
        "prev_unclosed_ncs": prev_unclosed_ncs or [],
    }
    return normalize_record(draft, today=today)


def summarize_record(record: dict) -> dict:
    meta = record.get("meta", {})
    items = record.get("checklist_items", [])
    ncs = record.get("nc_records", [])
    counts = {status: 0 for status in SUB_STATUSES}
    for item in items:
        for sub in item.get("sub_items", []):
            st = sub.get("status", "pending")
            if st in counts:
                counts[st] += 1
    open_ncs = [nc for nc in ncs if (nc.get("review") or {}).get("decision") != "accepted"]
    return {
        "record_id": meta.get("record_id", ""),
        "title_prefix": meta.get("title_prefix", ""),
        "template_name": meta.get("template_name", ""),
        "title": meta.get("document_title") or _compose_title(meta.get("title_prefix", ""), meta.get("template_name", ""), meta.get("title_template", "")),
        "check_date": meta.get("check_date", ""),
        "status": meta.get("status", "draft"),
        "total_score": meta.get("total_score", 0),
        "max_total_score": meta.get("max_total_score", 0),
        "nc_count": len(ncs),
        "open_nc_count": len(open_ncs),
        "prev_unclosed_count": len(record.get("prev_unclosed_ncs", [])),
        "item_count": len(items),
        "sub_counts": counts,
        "updated_at": meta.get("updated_at", ""),
        "created_at": meta.get("created_at", ""),
    }
