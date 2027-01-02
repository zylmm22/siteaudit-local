# -*- coding: utf-8 -*-
"""照片落盘的公共逻辑：归档导入、手机回传与检查项照片共用同一套内嵌图片解码与复用规则。"""
from __future__ import annotations

import base64
from pathlib import PurePosixPath
from typing import Callable

from services.domain import copy_photo_ai_meta
from services.errors import ValidationError
from services.storage import Storage, decode_data_url


def norm_zip_name(name: str) -> str:
    name = str(name or "").replace("\\", "/")
    while name.startswith("./"):
        name = name[2:]
    return name.lstrip("/")


def decode_inline_photo(photo: dict) -> bytes | None:
    """解码照片对象里的内嵌 `data`（data URL 或纯 Base64）；没有内嵌数据时返回 None。"""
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
    names = [PurePosixPath(norm_zip_name(str(photo.get("path") or ""))).name, str(photo.get("filename") or "")]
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


def _lookup_candidates(source_name: str, photo: dict) -> list[str]:
    candidates: list[str] = []
    norm = norm_zip_name(source_name)
    basename = PurePosixPath(norm).name if norm else ""
    for cand in (norm, f"images/{basename}" if basename else "", basename, str(photo.get("filename") or "")):
        if cand and cand not in candidates:
            candidates.append(cand)
    return candidates


def materialize_photo_list(
    photos,
    storage: Storage,
    record_id: str,
    *,
    lookup: Callable[[str], bytes | None] | None = None,
    existing_photos: list[dict] | None = None,
    missing: str = "raise",
    copy_referenced: bool = False,
) -> list[dict]:
    """把照片列表落到当前记录的图片目录，返回新列表。

    - ``existing_photos``：手机回传时按 id / 文件名复用本机已有照片，不重复写盘；
    - ``lookup``：手机数据包里按文件名查找图片字节；
    - ``copy_referenced``：归档导入时，没有内嵌数据的本机引用就地保留或复制到当前记录；
    - ``missing``：没有拿到字节时 ``raise`` 报缺图 / ``drop`` 仅保留本机存在的引用 / ``keep`` 原样保留引用。
    """
    if not isinstance(photos, list):
        return []
    existing_by_id = {str(p.get("id")): p for p in (existing_photos or []) if isinstance(p, dict) and p.get("id")}
    target_dir = (storage.images_dir / record_id).resolve()
    result: list[dict] = []
    for photo in photos:
        if not isinstance(photo, dict):
            continue
        if existing_photos is not None:
            reused = _local_existing_photo(photo, storage, record_id, existing_by_id)
            if reused is not None:
                result.append(reused)
                continue
        raw = decode_inline_photo(photo)
        source_name = str(photo.get("path") or photo.get("filename") or "photo.jpg")
        if raw is None and lookup is not None:
            for cand in _lookup_candidates(source_name, photo):
                raw = lookup(cand)
                if raw is not None:
                    break
        if raw is None and copy_referenced:
            try:
                src_path = storage.resolve_photo_path(photo)
            except ValidationError:
                src_path = None
            if src_path is not None and src_path.is_file():
                if src_path.parent == target_dir:
                    result.append(photo)
                    continue
                try:
                    raw = src_path.read_bytes()
                except OSError:
                    raw = None
        if raw is None:
            if missing == "raise":
                raise ValidationError(f"数据包缺少照片文件：{source_name}。请重新导出或检查压缩包是否完整。")
            if missing == "drop":
                try:
                    if storage.resolve_photo_path(photo).is_file():
                        result.append(photo)
                except ValidationError:
                    pass
                continue
            result.append(photo)
            continue
        saved = storage.save_image(
            record_id,
            raw,
            filename=str(photo.get("filename") or PurePosixPath(source_name).name or "photo.jpg"),
            photo_id=str(photo.get("id") or "") or None,
            caption=str(photo.get("caption") or ""),
        )
        result.append(copy_photo_ai_meta(photo, saved))
    return result
