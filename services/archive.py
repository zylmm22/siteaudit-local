# -*- coding: utf-8 -*-
"""JSON / XML 归档包导入导出。

设计目标：单文件自包含、跨电脑可还原。
- JSON：记录本身 + 每张现场照片以 base64 放入 photo.data 字段；
- XML ：使用 xmltodict 做带类型标记的字段映射（siteaudit-typed-v1），
        数字/布尔/空数组/空对象/Unicode 均可无损往返；
- 导入：识别内嵌图片并重新落盘到本机 data/images/，随后去掉 data 字段。

注意：本机 data/records/*.json 是工作存档（照片只存相对路径）；
      “导出 JSON/XML”生成的是带图片数据的交换归档包。
"""
from __future__ import annotations

import base64
import copy
import json
import re
from pathlib import PurePath
from typing import Any

import xmltodict

from services.domain import copy_photo_ai_meta, extract_unclosed_ncs, normalize_record, summarize_record
from services.errors import ConflictError, ParseError, ValidationError
from services.storage import Storage, decode_data_url

XML_ROOT = "SiteAuditRecord"
XML_FORMAT = "siteaudit-typed-v1"
_XML_ILLEGAL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
_KEY_PATTERN = re.compile(r"^[A-Za-z_][A-Za-z0-9_.-]*$")


# --------------------------------------------------------------------------- JSON 导出
def _embed_record_photos(bundle: dict, storage: Storage) -> None:
    """内嵌检查项照片、当前 NC、整改后照片以及上期复查照片（手机端现场复查拍照）。"""
    for item in bundle.get("checklist_items", []) or []:
        if isinstance(item, dict):
            _embed_photos(item.get("photos", []), storage)
    for nc in list(bundle.get("nc_records", [])) + list(bundle.get("prev_unclosed_ncs", [])):
        _embed_photos(nc.get("photos_before", []), storage)
        _embed_photos(nc.get("photos_after", []), storage)
        rect = nc.get("rectification")
        if isinstance(rect, dict):
            _embed_photos(rect.get("photos_after", []), storage)
        onsite = nc.get("onsite_review")
        if isinstance(onsite, dict):
            _embed_photos(onsite.get("photos", []), storage)


def export_json_bytes(record: dict, storage: Storage) -> bytes:
    """生成自包含 JSON 归档包（照片 base64 内嵌）。"""
    bundle = copy.deepcopy(record)
    _embed_record_photos(bundle, storage)
    return json.dumps(bundle, ensure_ascii=False, indent=2).encode("utf-8")


def _embed_photos(photos: Any, storage: Storage) -> None:
    if not isinstance(photos, list):
        return
    for photo in photos:
        if not isinstance(photo, dict):
            continue
        try:
            raw = storage.read_photo_bytes(photo)
        except ValidationError:
            raw = None
        if raw is not None:
            photo["data"] = base64.b64encode(raw).decode("ascii")


# --------------------------------------------------------------------------- XML 类型编解码
def _encode_value(value: Any) -> dict:
    """把 JSON 值编码成带 @type 的 xmltodict 节点。"""
    if value is None:
        return {"@type": "null"}
    if isinstance(value, bool):
        return {"@type": "boolean", "#text": "true" if value else "false"}
    if isinstance(value, int):
        return {"@type": "integer", "#text": str(value)}
    if isinstance(value, float):
        return {"@type": "float", "#text": repr(value)}
    if isinstance(value, str):
        safe = _XML_ILLEGAL.sub("", value)
        node = {"@type": "string"}
        if safe != "":
            node["#text"] = safe
        return node
    if isinstance(value, list):
        node = {"@type": "array"}
        if value:
            node["item"] = [_encode_value(item) for item in value]
        return node
    if isinstance(value, dict):
        node = {"@type": "object"}
        for key, val in value.items():
            if not isinstance(key, str) or not _KEY_PATTERN.match(key):
                raise ValidationError(f"字段名无法写入 XML：{key!r}")
            node[key] = _encode_value(val)
        return node
    # 其他类型（如 datetime）统一转字符串，保证可序列化
    return _encode_value(str(value))


def _decode_value(node: Any) -> Any:
    """把 xmltodict 节点按 @type 还原为 Python/JSON 值。"""
    if not isinstance(node, dict):
        return node
    typ = node.get("@type")
    if typ == "object":
        return {k: _decode_value(v) for k, v in node.items() if not k.startswith("@") and k != "#text"}
    if typ == "array":
        items = node.get("item")
        if items is None:
            return []
        if not isinstance(items, list):
            items = [items]
        return [_decode_value(item) for item in items]
    if typ == "string":
        text = node.get("#text", "")
        return "" if text is None else str(text)
    if typ == "integer":
        try:
            return int(str(node.get("#text") or "0").strip())
        except ValueError as exc:
            raise ParseError("XML 中存在无法解析的整数。") from exc
    if typ == "float":
        try:
            return float(str(node.get("#text") or "0").strip())
        except ValueError as exc:
            raise ParseError("XML 中存在无法解析的小数。") from exc
    if typ == "boolean":
        return str(node.get("#text") or "").strip().lower() in ("true", "1", "yes")
    if typ == "null":
        return None
    # 非本系统格式：原样返回去掉属性的字典
    return {k: _decode_value(v) for k, v in node.items() if not k.startswith("@")}


def export_xml_bytes(record: dict, storage: Storage) -> bytes:
    """生成自包含 XML 归档包：先内嵌照片 base64，再做类型无损映射。"""
    bundle = copy.deepcopy(record)
    _embed_record_photos(bundle, storage)
    return record_to_xml(bundle)


def record_to_xml(record: dict) -> bytes:
    """记录 -> 带类型的 XML 字节流（UTF-8）；纯结构转换，不读写图片文件。

    如需生成可跨电脑还原的 XML 归档包，请使用 export_xml_bytes(record, storage)。
    """
    root = {"@format": XML_FORMAT}
    for key, value in record.items():
        if not _KEY_PATTERN.match(str(key)):
            raise ValidationError(f"字段名无法写入 XML：{key!r}")
        root[key] = _encode_value(value)
    text = xmltodict.unparse({XML_ROOT: root}, pretty=True, encoding="utf-8", full_document=True)
    if isinstance(text, bytes):
        return text
    return text.encode("utf-8")


def xml_to_record(data: bytes | str) -> dict:
    """XML 字节流 -> 记录字典；结构不符时抛出 ParseError。"""
    try:
        parsed = xmltodict.parse(data, disable_entities=True)
    except Exception as exc:
        raise ParseError("XML 解析失败，请确认文件是完整的 SiteAudit 归档 XML。") from exc
    if not isinstance(parsed, dict) or XML_ROOT not in parsed:
        raise ParseError("XML 根节点不是 SiteAuditRecord，可能不是本系统导出的归档文件。")
    root = parsed[XML_ROOT]
    if not isinstance(root, dict) or root.get("@format") != XML_FORMAT:
        raise ParseError("XML 格式标记不匹配（需要 siteaudit-typed-v1），无法保证无损还原。")
    result = _decode_value({**root, "@type": "object"})
    if not isinstance(result, dict):
        raise ParseError("XML 归档内容结构不正确。")
    return result


# --------------------------------------------------------------------------- 导入
def decode_archive_bytes(data: bytes, filename: str = "") -> dict:
    """根据扩展名/内容识别 JSON 或 XML 归档并返回记录字典（未落盘）。"""
    if not data:
        raise ParseError("上传的归档文件为空。")
    suffix = PurePath(filename or "").suffix.lower()
    head = data.lstrip()[:1]
    if suffix == ".xml" or (suffix != ".json" and head == b"<"):
        raw = xml_to_record(data)
    elif suffix == ".json" or head == b"{":
        try:
            raw = json.loads(data.decode("utf-8-sig"))
        except Exception as exc:
            raise ParseError("JSON 解析失败，请确认文件是有效的 UTF-8 JSON 归档。") from exc
    else:
        raise ParseError("无法识别的归档格式，请上传本系统导出的 .json 或 .xml 文件。")
    if not isinstance(raw, dict) or not isinstance(raw.get("meta"), dict):
        raise ParseError("归档文件缺少 meta 基本信息，不是有效的 SiteAudit 记录。")
    return raw


def _decode_photo_data(photo: dict) -> bytes | None:
    data = photo.get("data")
    if not isinstance(data, str) or not data.strip():
        return None
    if data.startswith("data:"):
        _, raw = decode_data_url(data)
        return raw
    try:
        return base64.b64decode(data, validate=True)
    except Exception as exc:
        raise ValidationError(f"照片 {photo.get('filename', '')} 的内嵌 base64 数据损坏。") from exc


def _materialize_photo_list(photos: Any, record_id: str, storage: Storage) -> Any:
    if not isinstance(photos, list):
        return photos
    new_list = []
    for photo in photos:
        if not isinstance(photo, dict):
            continue
        raw = _decode_photo_data(photo)
        if raw is None:
            # 没有内嵌 data：若引用的是本机其它记录目录下的照片文件，复制一份归当前记录所有，
            # 避免删除被引用记录（整目录删除图片）时连带删掉本记录的照片。
            try:
                src_path = storage.resolve_photo_path(photo)
            except ValidationError:
                src_path = None
            target_dir = (storage.images_dir / record_id).resolve()
            if src_path is not None and src_path.is_file():
                if src_path.parent == target_dir:
                    new_list.append(photo)
                    continue
                try:
                    raw = src_path.read_bytes()
                except OSError:
                    raw = None
            if raw is None:
                new_list.append(photo)
                continue
        saved = storage.save_image(
            record_id,
            raw,
            filename=photo.get("filename") or "photo.jpg",
            photo_id=photo.get("id") or None,
            caption=photo.get("caption") or "",
        )
        new_list.append(copy_photo_ai_meta(photo, saved))
    return new_list


def _materialize_nc_photos(nc: dict, record_id: str, storage: Storage) -> None:
    for key in ("photos_before", "photos_after"):
        if key in nc:
            nc[key] = _materialize_photo_list(nc.get(key), record_id, storage)
    rect = nc.get("rectification")
    if isinstance(rect, dict) and "photos_after" in rect:
        rect["photos_after"] = _materialize_photo_list(rect.get("photos_after"), record_id, storage)
    onsite = nc.get("onsite_review")
    if isinstance(onsite, dict) and "photos" in onsite:
        onsite["photos"] = _materialize_photo_list(onsite.get("photos"), record_id, storage)


def import_archive_bytes(data: bytes, filename: str, storage: Storage, overwrite: bool = False) -> dict:
    """导入 JSON/XML 归档并保存到本机记录库。"""
    raw = decode_archive_bytes(data, filename)
    record_id = str(raw.get("meta", {}).get("record_id") or "").strip()
    if not record_id:
        raise ValidationError("归档文件缺少 meta.record_id，无法导入。")
    exists = storage.record_exists(record_id)
    if exists and not overwrite:
        raise ConflictError(f"记录 {record_id} 已存在。如需覆盖请选择“覆盖导入”。", "record_exists")

    # 先做一次规范化校验（此时不写图片，避免无效文件产生垃圾文件）
    normalize_record(copy.deepcopy(raw))

    work = copy.deepcopy(raw)
    for item in list(work.get("checklist_items") or []):
        if isinstance(item, dict) and "photos" in item:
            item["photos"] = _materialize_photo_list(item.get("photos"), record_id, storage)
    for nc in list(work.get("nc_records") or []):
        if isinstance(nc, dict):
            _materialize_nc_photos(nc, record_id, storage)
    for nc in list(work.get("prev_unclosed_ncs") or []):
        if isinstance(nc, dict):
            _materialize_nc_photos(nc, record_id, storage)

    record = normalize_record(work)
    return storage.save_record(record)


def parse_archive_preview(data: bytes, filename: str) -> dict:
    """解析归档用于“上期遗留 NC 提取”（只读，不写入记录库或图片）。"""
    raw = decode_archive_bytes(data, filename)
    record = normalize_record(copy.deepcopy(raw))
    unclosed = extract_unclosed_ncs(record)
    summary = summarize_record(record)
    return {
        "record_id": record["meta"]["record_id"],
        "title": summary["title"],
        "check_date": record["meta"]["check_date"],
        "total_score": record["meta"]["total_score"],
        "max_total_score": record["meta"]["max_total_score"],
        "nc_count": len(record.get("nc_records", [])),
        "unclosed_ncs": unclosed,
        "unclosed_count": len(unclosed),
    }
