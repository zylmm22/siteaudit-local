# -*- coding: utf-8 -*-
"""手机端离线数据包解析与回传落盘。

支持两种输入：
1. .zip 数据包：record.json + images/*.jpg（手机 JSZip 导出，或 PC 主控台手动导入）；
2. JSON + 图片表单：record 字段（JSON 字符串）与 images 文件列表，或 JSON 内照片自带 data Base64。

回传后的照片统一交给 Storage.save_image() 校验、重命名并归档到
data/images/<record_id>/，记录经 normalize_record() 规范化后写入 data/records/。
"""
from __future__ import annotations

import base64
import copy
import hashlib
import json
import zipfile
from io import BytesIO
from pathlib import PurePosixPath
from typing import Callable

from config import MAX_MOBILE_UPLOAD
from services.domain import (
    DATA_IMAGE_PREFIX,
    SIGNATURE_ROLES,
    _next_nc_id,
    canonical_signers,
    copy_photo_ai_meta,
    nc_prefix,
    normalize_record,
    signature_image_list,
    signature_name_list,
    summarize_record,
)
from services.errors import ValidationError
from services.storage import Storage, decode_data_url, validate_id

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif"}
# 解压后总大小上限，防止 zip 炸弹（压缩包本身限制 160MB，解压后允许 3 倍）
MAX_UNCOMPRESSED = MAX_MOBILE_UPLOAD * 3


def _norm_zip_name(name: str) -> str:
    name = str(name or "").replace("\\", "/")
    while name.startswith("./"):
        name = name[2:]
    return name.lstrip("/")


def _decode_inline_photo(photo: dict) -> bytes | None:
    data = photo.get("data")
    if not isinstance(data, str) or not data.strip():
        return None
    if data.startswith("data:"):
        _, raw = decode_data_url(data)
        return raw
    try:
        return base64.b64decode(data, validate=True)
    except Exception as exc:
        raise ValidationError(f"照片 {photo.get('filename') or photo.get('path') or ''} 的内嵌 Base64 数据损坏。") from exc


def _local_existing_photo(photo: dict, storage: Storage, record_id: str, existing_by_id: dict[str, dict]) -> dict | None:
    """照片已在本机当前记录目录落盘时直接复用引用，避免每次回传重复写新文件留下孤儿图片。"""
    pid = str(photo.get("id") or "")
    ex = existing_by_id.get(pid) if pid else None
    if ex:
        try:
            ex_path = storage.resolve_photo_path(ex)
            if ex_path.is_file():
                reused = dict(ex)
                reused["id"] = pid
                reused["caption"] = str(photo.get("caption") or ex.get("caption") or "")
                return copy_photo_ai_meta(ex, reused)
        except (ValidationError, OSError):
            pass
    # 手机从 PC 拉取的原照片：filename 或 path basename 即磁盘存储文件名
    folder = (storage.images_dir / record_id).resolve()
    names = [PurePosixPath(_norm_zip_name(str(photo.get("path") or ""))).name, str(photo.get("filename") or "")]
    for name in names:
        if not name or PurePosixPath(name).name != name:
            continue
        candidate = (folder / name).resolve()
        if candidate.parent == folder and candidate.is_file():
            reused = {
                "id": pid or f"ph_local_{name}",
                "filename": str(photo.get("filename") or name),
                "mime": str(photo.get("mime") or "image/jpeg"),
                "path": f"images/{record_id}/{name}",
                "caption": str(photo.get("caption") or ""),
            }
            return copy_photo_ai_meta(photo, reused)
    return None


def _materialize_photo_list(
    photos,
    storage: Storage,
    record_id: str,
    lookup: Callable[[str], bytes | None],
    existing_photos: list[dict] | None = None,
) -> None:
    if not isinstance(photos, list):
        return
    existing_by_id = {
        str(p.get("id")): p for p in (existing_photos or []) if isinstance(p, dict) and p.get("id")
    }
    saved_list = []
    for photo in photos:
        if not isinstance(photo, dict):
            continue
        reused = _local_existing_photo(photo, storage, record_id, existing_by_id)
        if reused is not None:
            saved_list.append(reused)
            continue
        raw = _decode_inline_photo(photo)
        source_name = str(photo.get("path") or photo.get("filename") or "photo.jpg")
        if raw is None:
            candidates: list[str] = []
            norm = _norm_zip_name(source_name)
            basename = PurePosixPath(norm).name if norm else ""
            for cand in (norm, f"images/{basename}" if basename else "", basename, str(photo.get("filename") or "")):
                if cand and cand not in candidates:
                    candidates.append(cand)
            for cand in candidates:
                raw = lookup(cand)
                if raw is not None:
                    break
        if raw is None:
            raise ValidationError(f"数据包缺少照片文件：{source_name}。请重新导出或检查压缩包是否完整。")
        saved = storage.save_image(
            record_id,
            raw,
            filename=str(photo.get("filename") or PurePosixPath(source_name).name or "photo.jpg"),
            photo_id=str(photo.get("id") or "") or None,
            caption=str(photo.get("caption") or ""),
        )
        saved_list.append(copy_photo_ai_meta(photo, saved))
    photos[:] = saved_list


def _sync_item_photos_soft(item: dict, storage: Storage, record_id: str, lookup: Callable[[str], bytes | None]) -> None:
    """手机回传时处理检查项照片（第 3 阶段新增）。

    手机端不编辑检查项照片：数据包里有图（内嵌 Base64 或 ZIP 图片）则重新落盘；
    没有图但本机已存在该文件（PC 端上传、手机原样带回）则保留原引用；都没有则丢弃该引用，
    不让手机端因缺少 PC 端专属照片而整包回传失败。
    """
    photos = item.get("photos")
    if not isinstance(photos, list):
        return
    kept: list[dict] = []
    for photo in photos:
        if not isinstance(photo, dict):
            continue
        raw = _decode_inline_photo(photo)
        source_name = str(photo.get("path") or photo.get("filename") or "photo.jpg")
        if raw is None:
            norm = _norm_zip_name(source_name)
            basename = PurePosixPath(norm).name if norm else ""
            for cand in (norm, f"images/{basename}" if basename else "", basename, str(photo.get("filename") or "")):
                if cand:
                    raw = lookup(cand)
                    if raw is not None:
                        break
        if raw is not None:
            saved = storage.save_image(
                record_id,
                raw,
                filename=str(photo.get("filename") or PurePosixPath(source_name).name or "photo.jpg"),
                photo_id=str(photo.get("id") or "") or None,
                caption=str(photo.get("caption") or ""),
            )
            kept.append(copy_photo_ai_meta(photo, saved))
            continue
        try:
            local_exists = storage.resolve_photo_path(photo).is_file()
        except ValidationError:
            local_exists = False
        if local_exists:
            kept.append(photo)
    item["photos"] = kept


_ROLES = SIGNATURE_ROLES


def _sig_fingerprint(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def signature_baseline(record: dict) -> dict[str, str | list[str]]:
    """各角色下发时签名图片的指纹（该角色没有图片签名时记为空串）。

    随任务下发给手机 / 离线文件，回传时原样带回；合并时据此判断检查员是否真的重写了签名。
    """
    meta = record.get("meta") or {}
    sigs = meta.get("signatures") or {}
    imgs = meta.get("signature_images") or {}
    out: dict[str, str | list[str]] = {}
    for role in _ROLES:
        val = sigs.get(role)
        images = signature_image_list(imgs.get(role))
        if not any(images) and isinstance(val, str) and val.startswith(DATA_IMAGE_PREFIX):
            images = [val]
        count = max(1, len(signature_name_list(val)), len(images))
        fingerprints = [
            _sig_fingerprint(img) if isinstance(img, str) and img.startswith(DATA_IMAGE_PREFIX) else ""
            for img in images[:count]
        ]
        fingerprints += [""] * (count - len(fingerprints))
        out[role] = fingerprints[0] if count == 1 else fingerprints
    return out


def signature_manifest(record: dict) -> dict[str, list[dict[str, str]]]:
    """按稳定签字人 id 记录下发时每个签字位的内容指纹与姓名，供新客户端回传时做三方合并。"""
    meta = record.get("meta") or {}
    signers = canonical_signers(meta)
    out: dict[str, list[dict[str, str]]] = {}
    for role in _ROLES:
        entries = []
        for entry in signers.get(role, []):
            image = entry.get("image") or ""
            entries.append(
                {
                    "id": entry["id"],
                    "name": entry.get("name") or "",
                    "fp": _sig_fingerprint(image) if image.startswith(DATA_IMAGE_PREFIX) else "",
                }
            )
        out[role] = entries
    return out


def with_signature_baseline(record: dict) -> dict:
    """返回附带签名基线与签字人清单的副本（仅用于下发手机端，不写入磁盘记录）。"""
    out = copy.deepcopy(record)
    meta = out.setdefault("meta", {})
    meta["signers"] = canonical_signers(meta)
    meta["signature_baseline"] = signature_baseline(out)
    meta["signature_manifest"] = signature_manifest(out)
    return out


def _signer_fp(entry: dict) -> str:
    image = entry.get("image") or ""
    return _sig_fingerprint(image) if image.startswith(DATA_IMAGE_PREFIX) else ""


def _merge_signers_by_id(meta: dict, m_meta: dict, manifest: dict) -> None:
    """新协议：以下发清单为共同祖先，按签字人 id 合并图片与姓名。

    - 手机端未改动的位（指纹等于基线）永远保留 PC 当前值，PC 改签/改名不会被旧包盖回；
    - PC 在发出后已改过的位，手机端的陈旧修改/清除也不会覆盖 PC（避免离线旧包删掉新签名）；
    - 未改动的 PC 位接受手机的新签名、重签、清除与改名；
    - 手机新加的签字人 id 不在基线中，只追加自己新增的条目，不再与 PC 新增条目撞下标；
    - 手机显式删除的已有签字人，只有 PC 未改过该位时才生效。
    """
    existing_entries = canonical_signers(meta)
    incoming_entries = canonical_signers(m_meta)
    merged: dict[str, list[dict[str, str]]] = {}
    for role in _ROLES:
        ex_list = existing_entries.get(role) or []
        in_list = incoming_entries.get(role) or []
        base_by_id: dict[str, dict[str, str]] = {}
        raw_manifest = manifest.get(role) if isinstance(manifest, dict) else None
        if isinstance(raw_manifest, list):
            for item in raw_manifest:
                if isinstance(item, dict) and str(item.get("id") or ""):
                    base_by_id[str(item["id"])] = {
                        "fp": str(item.get("fp") or ""),
                        "name": str(item.get("name") or ""),
                    }
        incoming_by_id = {entry["id"]: entry for entry in in_list}
        existing_ids = {entry["id"] for entry in ex_list}
        result: list[dict[str, str]] = []
        consumed: set[str] = set()
        for ex in ex_list:
            signer_id = ex["id"]
            ex_fp = _signer_fp(ex)
            base = base_by_id.get(signer_id)
            inc = incoming_by_id.get(signer_id)
            if inc is not None:
                consumed.add(signer_id)
                inc_fp = _signer_fp(inc)
                updated = dict(ex)
                if base is None:
                    # 清单里没有这个 id：按“PC 当前值优先，只补空位”处理，避免误覆盖 PC 新签。
                    if not ex_fp and inc_fp:
                        updated["image"] = inc.get("image") or ""
                    if not updated.get("name") and inc.get("name"):
                        updated["name"] = inc["name"]
                else:
                    base_fp = base["fp"]
                    if inc.get("name") != base["name"] and ex.get("name") == base["name"]:
                        updated["name"] = inc.get("name") or ""
                    if inc_fp == base_fp or inc_fp == ex_fp:
                        pass  # 手机未改图片，或两端改成了同一张
                    elif ex_fp != base_fp:
                        pass  # PC 在任务发出后已改过该签字位：保留 PC 的新值
                    else:
                        updated["image"] = inc.get("image") or ""  # 应用手机的重签或清除
                if updated.get("name") or updated.get("image"):
                    result.append(updated)
            else:
                if base is None or ex_fp != base["fp"]:
                    result.append(ex)  # PC 新建的签字位，或 PC 改过而手机旧包未包含：保留
                # 否则：该签字位在基线中存在且 PC 未改，手机端已删除 → 不保留
        for inc in in_list:
            signer_id = inc["id"]
            if signer_id in consumed or signer_id in existing_ids:
                continue
            base = base_by_id.get(signer_id)
            inc_fp = _signer_fp(inc)
            if base is not None:
                # 基线里有但 PC 已删除：手机没改就别复活旧签名；手机主动新签/改名才恢复
                if inc_fp == base["fp"]:
                    continue
                if inc.get("name") or inc.get("image"):
                    result.append(dict(inc))
            elif inc.get("name") or inc.get("image"):
                result.append(dict(inc))  # 手机现场新增的签字人
        if result:
            merged[role] = result
    meta["signers"] = merged
    meta.pop("signature_images", None)
    meta.pop("signatures", None)


def _collect_existing_photos(record: dict) -> list[dict]:
    result: list[dict] = []
    for item in record.get("checklist_items") or []:
        if isinstance(item, dict):
            result.extend(p for p in (item.get("photos") or []) if isinstance(p, dict))
    for nc in (record.get("nc_records") or []) + (record.get("prev_unclosed_ncs") or []):
        if not isinstance(nc, dict):
            continue
        result.extend(p for p in (nc.get("photos_before") or []) if isinstance(p, dict))
        rect = nc.get("rectification") or {}
        result.extend(p for p in (rect.get("photos_after") or []) if isinstance(p, dict))
        onsite = nc.get("onsite_review") or {}
        result.extend(p for p in (onsite.get("photos") or []) if isinstance(p, dict))
    return result


def _merge_photo_lists(existing_photos, incoming_photos, removed_ids: set[str] | None) -> list[dict]:
    """并集合并照片：保留 PC 现有及后补照片，只移除手机显式标记删除的 id，再追加手机新增照片。"""
    removed = removed_ids or set()
    merged: list[dict] = []
    seen: set[str] = set()
    for photo in existing_photos or []:
        if not isinstance(photo, dict):
            continue
        pid = str(photo.get("id") or "")
        if pid and (pid in removed or pid in seen):
            continue
        merged.append(copy.deepcopy(photo))
        if pid:
            seen.add(pid)
    for photo in incoming_photos or []:
        if not isinstance(photo, dict):
            continue
        pid = str(photo.get("id") or "")
        if pid and (pid in removed or pid in seen):
            continue
        merged.append(copy.deepcopy(photo))
        if pid:
            seen.add(pid)
    return merged


def _merge_into_existing(
    existing: dict,
    work: dict,
    storage: Storage,
    record_id: str,
    lookup: Callable[[str], bytes | None],
    baseline: dict | None = None,
    manifest: dict | None = None,
    sig_images_field_present: bool = False,
    removed_photo_ids: set[str] | None = None,
) -> dict:
    """以 PC 当前记录为基底，只合并手机端拥有且可编辑的字段。

    保护范围：PC/回执写入的当前 NC `rectification` 与 `review`、检查项照片与 AI 参考备注、
    PC 端新建或后补的 NC 与上期复查条目，均不被手机旧快照整记录覆盖。
    """
    ex_photos_all = _collect_existing_photos(existing)

    # 1) 规范化手机 NC 的照片（手机端每个不符合子项一张 NC）
    for nc in work.get("nc_records") or []:
        _materialize_photo_list(nc.get("photos_before"), storage, record_id, lookup, ex_photos_all)

    # 2) 合并检查项：状态/得分/摘要取手机，检查项照片与 AI 备注保留 PC
    mob_item_by_no = {it.get("item_no"): it for it in (work.get("checklist_items") or []) if isinstance(it, dict)}
    merged_items: list[dict] = []
    for ex_item in existing.get("checklist_items") or []:
        item = copy.deepcopy(ex_item)
        m_item = mob_item_by_no.get(ex_item.get("item_no"))
        if m_item:
            m_status = {s.get("sub_id"): s.get("status") for s in (m_item.get("sub_items") or [])}
            for sub in item.get("sub_items") or []:
                if sub.get("sub_id") in m_status:
                    sub["status"] = m_status[sub.get("sub_id")]
            item["score"] = m_item.get("score", item.get("score", 0))
            item["record_summary"] = m_item.get("record_summary", item.get("record_summary", ""))
        merged_items.append(item)

    # 3) 合并当前 NC：手机负责的描述/责任/期限/整改前照片合并进 PC 卡片，保留 PC 整改与评审四字段/review
    ex_ncs = [nc for nc in (existing.get("nc_records") or []) if isinstance(nc, dict)]
    ex_by_nc_id = {str(nc.get("nc_id")): nc for nc in ex_ncs if nc.get("nc_id")}
    ex_by_key: dict[tuple, dict] = {}
    for ex_nc in ex_ncs:
        key = (ex_nc.get("linked_item_no"), ex_nc.get("linked_sub_id") or "")
        if key != (None, "") and key not in ex_by_key:
            ex_by_key[key] = ex_nc
    used_ex_ids: set[str] = set()
    allocated_ids: set[str] = {str(nc.get("nc_id")) for nc in ex_ncs if nc.get("nc_id")}
    merged_ncs: list[dict] = []

    for m_nc in work.get("nc_records") or []:
        m_id = str(m_nc.get("nc_id") or "")
        key = (m_nc.get("linked_item_no"), m_nc.get("linked_sub_id") or "")
        ex = None
        # 只有“编号相同且关联子项也相同”才视为同一张 NC；编号碰撞但关联不同绝不能复用/改绑 PC 卡片。
        if m_id:
            candidate = ex_by_nc_id.get(m_id)
            if candidate is not None and str(candidate.get("nc_id")) not in used_ex_ids:
                candidate_key = (candidate.get("linked_item_no"), candidate.get("linked_sub_id") or "")
                if candidate_key == key:
                    ex = candidate
        if ex is None and key != (None, ""):
            candidate = ex_by_key.get(key)
            if candidate is not None and str(candidate.get("nc_id")) not in used_ex_ids:
                ex = candidate
        if ex is not None:
            used_ex_ids.add(str(ex.get("nc_id")))
            base = copy.deepcopy(ex)
            for field_name in ("linked_item_no", "linked_sub_id", "severity", "description", "resp_dept", "resp_person", "due_date"):
                base[field_name] = copy.deepcopy(m_nc.get(field_name))
            base["photos_before"] = _merge_photo_lists(ex.get("photos_before"), m_nc.get("photos_before"), removed_photo_ids)
            base["ai_ocr_note"] = m_nc.get("ai_ocr_note") or ex.get("ai_ocr_note", "")
            base["ai_vision_note"] = m_nc.get("ai_vision_note") or ex.get("ai_vision_note", "")
            merged_ncs.append(base)
        else:
            # 手机上新建、PC 上不存在的 NC：若编号与 PC 现有卡片碰撞（或为空/重复），重新分配编号。
            new_nc = copy.deepcopy(m_nc)
            result_ids = {str(n.get("nc_id")) for n in merged_ncs if n.get("nc_id")}
            if not m_id or m_id in allocated_ids or m_id in result_ids:
                new_nc["nc_id"] = _next_nc_id(nc_prefix(record_id), allocated_ids)
            else:
                allocated_ids.add(m_id)
            rect = new_nc.get("rectification")
            if isinstance(rect, dict):
                _materialize_photo_list(rect.get("photos_after"), storage, record_id, lookup, ex_photos_all)
            merged_ncs.append(new_nc)

    # PC 端后补/后建且不在手机回传里的 NC：保留，交给 normalize_record 处理已非不符合子项的空白卡片
    for ex in ex_ncs:
        if str(ex.get("nc_id")) not in used_ex_ids:
            merged_ncs.append(copy.deepcopy(ex))

    # 4) 上期复查：只合并 onsite_review（手机可编辑），保留原整改/历史评审与 PC 后补条目
    ex_prev_list = [p for p in (existing.get("prev_unclosed_ncs") or []) if isinstance(p, dict)]
    used_prev_idx: set[int] = set()
    merged_prev: list[dict] = []
    for m_prev in work.get("prev_unclosed_ncs") or []:
        onsite = m_prev.get("onsite_review")
        if isinstance(onsite, dict):
            _materialize_photo_list(onsite.get("photos"), storage, record_id, lookup, ex_photos_all)
        match_idx = None
        for idx, ex_p in enumerate(ex_prev_list):
            if idx in used_prev_idx:
                continue
            if m_prev.get("nc_id") and ex_p.get("nc_id") == m_prev.get("nc_id") and (
                not m_prev.get("source_record_id") or not ex_p.get("source_record_id")
                or ex_p.get("source_record_id") == m_prev.get("source_record_id")
            ):
                match_idx = idx
                break
        if match_idx is not None:
            used_prev_idx.add(match_idx)
            base_p = copy.deepcopy(ex_prev_list[match_idx])
            if isinstance(onsite, dict):
                merged_on = copy.deepcopy(onsite)
                ex_onsite = ex_prev_list[match_idx].get("onsite_review")
                ex_on_photos = ex_onsite.get("photos") if isinstance(ex_onsite, dict) else []
                merged_on["photos"] = _merge_photo_lists(ex_on_photos, onsite.get("photos"), removed_photo_ids)
                base_p["onsite_review"] = merged_on
            merged_prev.append(base_p)
        else:
            merged_prev.append(copy.deepcopy(m_prev))
    for idx, ex_p in enumerate(ex_prev_list):
        if idx not in used_prev_idx:
            merged_prev.append(copy.deepcopy(ex_p))

    merged = copy.deepcopy(existing)
    merged["checklist_items"] = merged_items
    merged["nc_records"] = merged_ncs
    merged["prev_unclosed_ncs"] = merged_prev

    # 签名：只有检查员真正重写的手写签名图片才覆盖 PC；文字姓名只在 PC 尚为空时采用。
    # 手机回传里带着下发时的旧签名图片，若与下发基线指纹一致（检查员没动），保留 PC 当前值，
    # 避免把 PC 在任务发出后改签的签名悄悄换回旧图。旧客户端不带基线时只在 PC 该角色为空时采用。
    # normalize_record 会把手机提交的图片 data URL 从 meta.signatures 迁到 meta.signature_images，两处都要检查。
    meta = merged.setdefault("meta", {})
    m_meta = work.get("meta") or {}
    if isinstance(manifest, dict):
        # 新协议：回传包带 meta.signers + 下发时的 meta.signature_manifest，按签字人 id 合并。
        _merge_signers_by_id(meta, m_meta, manifest)
        return merged
    # 旧协议（无签字人清单）：仅按旧字段镜像合并，最终由 normalize_record 重新生成规范记录。
    meta.pop("signers", None)
    m_sigs = m_meta.get("signatures") or {}
    m_sig_imgs = m_meta.get("signature_images") if isinstance(m_meta.get("signature_images"), dict) else {}
    cur_sigs = meta.setdefault("signatures", {})
    cur_imgs = meta.setdefault("signature_images", {})
    base_map = baseline if isinstance(baseline, dict) else {}
    for role in _ROLES:
        val = m_sigs.get(role)
        has_image_field = role in m_sig_imgs
        incoming = signature_image_list(m_sig_imgs.get(role)) if has_image_field else []
        legacy_image = isinstance(val, str) and val.startswith(DATA_IMAGE_PREFIX)
        if legacy_image:
            incoming = [val]
            val = ""
        current = signature_image_list(cur_imgs.get(role))
        if not any(current) and isinstance(cur_sigs.get(role), str) and str(cur_sigs[role]).startswith(DATA_IMAGE_PREFIX):
            current = [cur_sigs[role]]

        if role in base_map and (has_image_field or legacy_image):
            raw_base = base_map.get(role)
            previous = signature_image_list(raw_base)
            if isinstance(raw_base, str):
                previous = [raw_base]
            merged_images = current + [""] * max(0, len(incoming) - len(current), len(previous) - len(current))
            for index, img in enumerate(incoming):
                if isinstance(img, str) and img.startswith(DATA_IMAGE_PREFIX):
                    if index < len(previous) and _sig_fingerprint(img) == str(previous[index] or ""):
                        continue  # 与下发时的旧签名一致：检查员未重签
                    merged_images[index] = img
                elif index < len(previous) and previous[index]:
                    merged_images[index] = ""  # 新客户端用空位明确表示清除该签字人签名
            for index in range(len(incoming), len(previous)):
                if previous[index]:
                    merged_images[index] = ""  # 清除末尾签名后列表缩短，基线中的旧图也随之移除
            while merged_images and not merged_images[-1]:
                merged_images.pop()
            if any(merged_images):
                cur_imgs[role] = merged_images[0] if len(merged_images) == 1 else merged_images
            else:
                cur_imgs.pop(role, None)
        elif role in base_map and sig_images_field_present:
            # 会写 signature_images 的客户端清空某角色最后一位签字人时会删掉该角色的键。
            # 只有下发基线里该角色本来就有图片时才把“缺键”当作清除，避免误伤旧缓存页面或 PC 后补的签名。
            raw_base = base_map.get(role)
            previous = [raw_base] if isinstance(raw_base, str) else signature_image_list(raw_base)
            if any(previous):
                cur_imgs.pop(role, None)
        elif any(incoming):
            if cur_imgs.get(role) or cur_sigs.get(role):
                continue  # 旧客户端无基线：不覆盖 PC 已有签名
            cur_imgs[role] = incoming[0] if len(incoming) == 1 else incoming
        elif isinstance(val, str) and val and not cur_sigs.get(role):
            cur_sigs[role] = val
    return merged


def _carry_inline_data(src_list, dst_list) -> None:
    """normalize_record 会去掉照片内嵌 data 字段；落盘前把原始 data 映射回待写副本。"""
    if not isinstance(src_list, list) or not isinstance(dst_list, list):
        return
    for i, src in enumerate(src_list):
        if i < len(dst_list) and isinstance(src, dict) and src.get("data"):
            dst_list[i]["data"] = src["data"]


def _save_record_with_photos(raw: dict, storage: Storage, lookup: Callable[[str], bytes | None]) -> tuple[dict, str]:
    if not isinstance(raw, dict) or not isinstance(raw.get("meta"), dict):
        raise ValidationError("手机回传数据缺少 meta 基本信息，无法导入。")
    record_id = validate_id(str(raw.get("meta", {}).get("record_id") or "").strip(), "记录编号")

    # 下发时附带的签名基线与签字人清单：normalize_record 会丢弃未知 meta 字段，须先从原始上传数据取出
    raw_meta_in = raw["meta"]
    raw_baseline = raw_meta_in.get("signature_baseline")
    baseline = raw_baseline if isinstance(raw_baseline, dict) else None
    # 新协议必须同时带回规范签字人记录（meta.signers）与本机下发的清单；只有旧字段的回包走旧协议兼容路径。
    raw_manifest = raw_meta_in.get("signature_manifest")
    manifest = raw_manifest if isinstance(raw_manifest, dict) and isinstance(raw_meta_in.get("signers"), dict) else None
    legacy_field_present = isinstance(raw_meta_in.get("signature_images"), dict)
    raw_removed = raw_meta_in.get("removed_photo_ids")
    removed_photo_ids = {str(x) for x in raw_removed if isinstance(x, str) and x.strip()} if isinstance(raw_removed, list) else set()

    # 先做结构校验与规范化（不写图片），避免无效记录落垃圾文件
    work_raw = copy.deepcopy(raw)
    if manifest is None:
        # 旧协议回包可能附带已过时的 signers（例如客户端只改了旧字段）：按旧字段和旧基线合并。
        work_raw["meta"].pop("signers", None)
    work = normalize_record(work_raw)
    # 规范化丢弃了 photo.data（避免落盘 JSON 内嵌大字符串），为待落盘副本找回内嵌字节
    src_items = {it.get("item_no"): it for it in (work_raw.get("checklist_items") or []) if isinstance(it, dict)}
    for it in work.get("checklist_items") or []:
        s_it = src_items.get(it.get("item_no")) or {}
        _carry_inline_data(s_it.get("photos"), it.get("photos"))
    src_ncs = list(work_raw.get("nc_records") or [])
    for i, nc in enumerate(work.get("nc_records") or []):
        s_nc = src_ncs[i] if i < len(src_ncs) and isinstance(src_ncs[i], dict) else {}
        _carry_inline_data(s_nc.get("photos_before"), nc.get("photos_before"))
        s_rect = s_nc.get("rectification") if isinstance(s_nc.get("rectification"), dict) else {}
        rect = nc.get("rectification")
        if isinstance(rect, dict):
            _carry_inline_data(s_rect.get("photos_after"), rect.get("photos_after"))
    src_prevs = list(work_raw.get("prev_unclosed_ncs") or [])
    for i, prev in enumerate(work.get("prev_unclosed_ncs") or []):
        if not isinstance(prev, dict):
            continue
        s_prev = src_prevs[i] if i < len(src_prevs) and isinstance(src_prevs[i], dict) else {}
        s_on = s_prev.get("onsite_review") if isinstance(s_prev.get("onsite_review"), dict) else {}
        on = prev.get("onsite_review")
        if isinstance(on, dict):
            _carry_inline_data(s_on.get("photos"), on.get("photos"))

    with storage._write_lock:
        existing = storage.get_record(record_id) if storage.record_exists(record_id) else None
        if existing is None:
            for item in work.get("checklist_items") or []:
                if isinstance(item, dict):
                    _sync_item_photos_soft(item, storage, record_id, lookup)
            for nc in work.get("nc_records") or []:
                if not isinstance(nc, dict):
                    continue
                _materialize_photo_list(nc.get("photos_before"), storage, record_id, lookup)
                rect = nc.get("rectification")
                if isinstance(rect, dict):
                    _materialize_photo_list(rect.get("photos_after"), storage, record_id, lookup)
            for prev in work.get("prev_unclosed_ncs") or []:
                if not isinstance(prev, dict):
                    continue
                onsite = prev.get("onsite_review")
                if isinstance(onsite, dict):
                    _materialize_photo_list(onsite.get("photos"), storage, record_id, lookup)
            merged = work
        else:
            merged = _merge_into_existing(
                existing,
                work,
                storage,
                record_id,
                lookup,
                baseline,
                manifest=manifest,
                sig_images_field_present=legacy_field_present,
                removed_photo_ids=removed_photo_ids,
            )

        record = normalize_record(merged)
        saved = storage.save_record(record)
    return saved, ("updated" if existing is not None else "created")


def sync_mobile_zip(data: bytes, storage: Storage) -> tuple[dict, str]:
    """解析手机导出的 .zip 数据包并更新本机记录，返回 (record, 'created'|'updated')。"""
    if not data:
        raise ValidationError("上传的手机数据包为空。")
    if len(data) > MAX_MOBILE_UPLOAD:
        raise ValidationError(f"手机数据包过大，上限 {MAX_MOBILE_UPLOAD // 1024 // 1024}MB。")
    try:
        zf = zipfile.ZipFile(BytesIO(data))
    except zipfile.BadZipFile as exc:
        raise ValidationError("上传的文件不是有效的 .zip 数据包。") from exc
    with zf:
        infos = [i for i in zf.infolist() if not i.is_dir()]
        if len(infos) > 1500:
            raise ValidationError("数据包内文件数量过多，拒绝处理。")
        total_size = sum(max(0, i.file_size) for i in infos)
        if total_size > MAX_UNCOMPRESSED:
            raise ValidationError("数据包解压后体积过大，拒绝处理。")
        record_info = None
        for info in infos:
            name = _norm_zip_name(info.filename)
            if name.lower() == "record.json":
                record_info = info
                break
        if record_info is None:
            for info in infos:
                name = _norm_zip_name(info.filename)
                if "__MACOSX" not in name and PurePosixPath(name).name.lower() == "record.json":
                    record_info = info
                    break
        if record_info is None:
            raise ValidationError("数据包内未找到 record.json。")
        try:
            raw = json.loads(zf.read(record_info).decode("utf-8-sig"))
        except Exception as exc:
            raise ValidationError("数据包中的 record.json 不是有效的 UTF-8 JSON。") from exc

        image_map: dict[str, zipfile.ZipInfo] = {}
        for info in infos:
            if info is record_info:
                continue
            name = _norm_zip_name(info.filename)
            if PurePosixPath(name).suffix.lower() not in IMAGE_EXTS:
                continue
            image_map[name] = info
            image_map.setdefault(PurePosixPath(name).name, info)

        def lookup(candidate: str) -> bytes | None:
            key = _norm_zip_name(candidate)
            info = image_map.get(key)
            if info is None:
                base = PurePosixPath(key).name
                info = image_map.get(f"images/{base}") or image_map.get(base)
            if info is None:
                return None
            try:
                return zf.read(info)
            except Exception:
                return None

        return _save_record_with_photos(raw, storage, lookup)


def sync_mobile_form(record_data, images: list[tuple[str, bytes]] | None, storage: Storage) -> tuple[dict, str]:
    """解析 JSON + 图片表单（或 JSON 自带 data Base64）并更新本机记录。"""
    if isinstance(record_data, dict):
        raw = copy.deepcopy(record_data)
    else:
        if isinstance(record_data, bytes):
            try:
                text = record_data.decode("utf-8-sig", errors="strict")
            except UnicodeDecodeError as exc:
                raise ValidationError("record 字段不是有效的 UTF-8 编码。") from exc
        else:
            text = str(record_data or "")
        if not text.strip():
            raise ValidationError("缺少 record JSON 内容。")
        try:
            raw = json.loads(text)
        except Exception as exc:
            raise ValidationError("record 字段不是有效的 JSON。") from exc

    lookup_map: dict[str, bytes] = {}
    for filename, content in images or []:
        name = _norm_zip_name(filename)
        if not name:
            continue
        lookup_map[name] = content
        lookup_map.setdefault(PurePosixPath(name).name, content)

    def lookup(candidate: str) -> bytes | None:
        key = _norm_zip_name(candidate)
        if key in lookup_map:
            return lookup_map[key]
        base = PurePosixPath(key).name
        return lookup_map.get(base)

    return _save_record_with_photos(raw, storage, lookup)


def sync_result_payload(record: dict, action: str) -> dict:
    return {
        "ok": True,
        "action": action,
        "record_id": record["meta"]["record_id"],
        "summary": summarize_record(record),
        # 返回服务端权威签字人记录与新的合并基线：手机端首次回传后据此刷新基线，才能继续补签/重签/清除。
        "record": with_signature_baseline(record),
    }
