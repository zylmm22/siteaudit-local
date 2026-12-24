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
import json
import zipfile
from io import BytesIO
from pathlib import PurePosixPath
from typing import Callable

from config import MAX_MOBILE_UPLOAD
from services.domain import copy_photo_ai_meta, normalize_record, summarize_record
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


def _materialize_photo_list(photos, storage: Storage, record_id: str, lookup: Callable[[str], bytes | None]) -> None:
    if not isinstance(photos, list):
        return
    saved_list = []
    for photo in photos:
        if not isinstance(photo, dict):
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


def _save_record_with_photos(raw: dict, storage: Storage, lookup: Callable[[str], bytes | None]) -> tuple[dict, str]:
    if not isinstance(raw, dict) or not isinstance(raw.get("meta"), dict):
        raise ValidationError("手机回传数据缺少 meta 基本信息，无法导入。")
    record_id = validate_id(str(raw.get("meta", {}).get("record_id") or "").strip(), "记录编号")
    work = copy.deepcopy(raw)

    # 先做结构校验，避免无效记录写入图片后留下垃圾文件
    normalize_record(copy.deepcopy(work))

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

    existing = storage.get_record(record_id) if storage.record_exists(record_id) else None
    if existing is not None:
        work.setdefault("meta", {})["created_at"] = existing.get("meta", {}).get("created_at") or work["meta"].get("created_at")
    record = normalize_record(work)
    storage.save_record(record)
    return record, ("updated" if existing is not None else "created")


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
            if info is None and "/" not in key:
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
    }
