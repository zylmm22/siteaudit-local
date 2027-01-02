# -*- coding: utf-8 -*-
"""第 4 阶段：整改回执（JSON / XML）解析与多回执智能合并。

回执格式 ``siteaudit-rectify-v1``（由单文件整改 HTML 导出，也兼容手工构造的同格式文件）：

JSON::

    {
      "format": "siteaudit-rectify-v1",
      "schema_version": "1.0",
      "record_id": "GCJL-2026-001",
      "exported_at": "2026-04-02T10:00:00+08:00",
      "exported_by": "品质部",
      "rectifications": [
        {
          "nc_id": "NC-2026-001-01",
          "measures": "……",
          "finish_date": "2026-04-02",
          "photos_after": [
            {"id": "ph_after_x", "filename": "整改后.jpg", "mime": "image/jpeg", "caption": "", "data": "data:image/jpeg;base64,..."}
          ],
          "resp_sign": "data:image/png;base64,..."   // 或文字确认信息
        }
      ]
    }

XML 根节点 ``<SiteAuditRectifyReceipt format="siteaudit-rectify-v1">``，字段同名嵌套。

合并规则（智能、局部、不越权）：
- 只更新回执中 ``nc_id`` 精确匹配当前记录 ``nc_records[].rectification`` 的四个字段：
  ``measures`` / ``finish_date`` / ``photos_after`` / ``resp_sign``；
- 空白条目（未填写任何整改内容的 NC）直接跳过——多部门共用同一份 HTML 时，
  导出的空白卡片或未修改的他人卡片绝不会清空主控台已有数据；
- 不改动任何其他 NC、主表 ``checklist_items``、得分 ``meta``、``prev_unclosed_ncs``，
  也不改动 ``review``（复审仍由审核员在评审台操作）；
- 整改后照片（data URL 或纯 Base64）解码校验后保存到本机 ``data/images/<record_id>/``；
- 所有文件解析/校验通过后才应用到工作副本，最后统一经 ``normalize_record()`` 保存。
"""
from __future__ import annotations

import base64
import copy
import json
import re
from datetime import datetime
from io import BytesIO
from pathlib import PurePath
from typing import Any

import xmltodict
from PIL import Image

from config import ALLOWED_IMAGE_FORMATS, MAX_PHOTO_UPLOAD
from services.domain import normalize_record
from services.errors import ParseError, ServiceError, ValidationError
from services.storage import Storage, validate_signature_data_url

RECEIPT_FORMAT = "siteaudit-rectify-v1"
RECEIPT_XML_ROOT = "SiteAuditRectifyReceipt"
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


# --------------------------------------------------------------------------- 解析工具
def _text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, dict):
        return str(value.get("#text") or "").strip()
    if isinstance(value, list):
        return "".join(_text(v) for v in value).strip()
    return str(value).strip()


def _as_list(value: Any) -> list:
    if value is None:
        return []
    if isinstance(value, list):
        return value
    return [value]


def _normalize_photos(raw_photos: Any, nc_id: str) -> list[dict]:
    photos: list[dict] = []
    for raw in _as_list(raw_photos):
        if not isinstance(raw, dict):
            continue
        photos.append(
            {
                "id": _text(raw.get("id")),
                "filename": _text(raw.get("filename")) or "整改后照片.jpg",
                "mime": _text(raw.get("mime")) or "image/jpeg",
                "caption": _text(raw.get("caption")),
                "data": str(raw.get("data") or "").strip(),
            }
        )
    return photos


def _normalize_entry(raw: Any) -> dict:
    if not isinstance(raw, dict):
        raise ParseError("回执中的整改条目格式不正确。")
    nc_id = _text(raw.get("nc_id"))
    if not nc_id:
        raise ParseError("回执中存在缺少 nc_id 的整改条目。")
    finish_date = _text(raw.get("finish_date"))
    if finish_date:
        if not _DATE_RE.match(finish_date):
            raise ParseError(f"回执中 {nc_id} 的整改完成日期格式应为 YYYY-MM-DD。")
        try:
            datetime.strptime(finish_date, "%Y-%m-%d")
        except ValueError as exc:
            raise ParseError(f"回执中 {nc_id} 的整改完成日期不合法：{finish_date}。") from exc
    measures = raw.get("measures")
    measures_text = _text(measures)
    # 保留多行整改措施内部的换行（_text 只去掉首尾空白）
    resp_sign = raw.get("resp_sign")
    return {
        "nc_id": nc_id,
        "measures": measures_text,
        "finish_date": finish_date,
        "photos_after": _normalize_photos(raw.get("photos_after"), nc_id),
        "resp_sign": _text(resp_sign),
    }


def _parse_json_receipt(data: bytes) -> dict:
    try:
        obj = json.loads(data.decode("utf-8-sig"))
    except Exception as exc:
        raise ParseError("JSON 整改回执解析失败，请确认文件是有效的 UTF-8 JSON。") from exc
    if not isinstance(obj, dict):
        raise ParseError("JSON 整改回执根节点必须是对象。")
    fmt = str(obj.get("format") or "").strip()
    if fmt and fmt != RECEIPT_FORMAT:
        raise ParseError(f"回执格式标记不匹配（需要 {RECEIPT_FORMAT}），可能不是本系统导出的整改回执。")
    record_id = _text(obj.get("record_id"))
    raw_rects = obj.get("rectifications")
    if not isinstance(raw_rects, list):
        raise ParseError("JSON 整改回执缺少 rectifications 列表。")
    return {
        "format": RECEIPT_FORMAT,
        "record_id": record_id,
        "exported_at": _text(obj.get("exported_at")),
        "exported_by": _text(obj.get("exported_by")),
        "scope": _text(obj.get("scope")),
        "rectifications": [_normalize_entry(item) for item in raw_rects],
    }


def _parse_xml_receipt(data: bytes) -> dict:
    try:
        parsed = xmltodict.parse(data, disable_entities=True)
    except Exception as exc:
        raise ParseError("XML 整改回执解析失败，请确认文件是完整的 UTF-8 XML。") from exc
    if not isinstance(parsed, dict) or RECEIPT_XML_ROOT not in parsed:
        raise ParseError(f"XML 根节点不是 {RECEIPT_XML_ROOT}，可能不是本系统导出的整改回执。")
    root = parsed[RECEIPT_XML_ROOT]
    if not isinstance(root, dict):
        raise ParseError("XML 整改回执结构不正确。")
    fmt = str(root.get("@format") or "").strip()
    if fmt and fmt != RECEIPT_FORMAT:
        raise ParseError(f"回执格式标记不匹配（需要 {RECEIPT_FORMAT}），可能不是本系统导出的整改回执。")
    raw_entries: list = []
    rects_node = root.get("rectifications")
    if isinstance(rects_node, dict):
        raw_entries = _as_list(rects_node.get("rectification"))
    elif isinstance(rects_node, list):
        for node in rects_node:
            if isinstance(node, dict):
                raw_entries.extend(_as_list(node.get("rectification")))
    entries: list[dict] = []
    for node in raw_entries:
        if not isinstance(node, dict):
            continue
        photos_node = node.get("photos_after")
        raw_photos: list = []
        if isinstance(photos_node, dict):
            raw_photos = _as_list(photos_node.get("photo"))
        elif isinstance(photos_node, list):
            for pnode in photos_node:
                if isinstance(pnode, dict):
                    raw_photos.extend(_as_list(pnode.get("photo")))
        entry = {
            "nc_id": _text(node.get("nc_id")),
            "measures": _text(node.get("measures")),
            "finish_date": _text(node.get("finish_date")),
            "resp_sign": _text(node.get("resp_sign")),
            "photos_after": raw_photos,
        }
        entries.append(_normalize_entry(entry))
    return {
        "format": RECEIPT_FORMAT,
        "record_id": _text(root.get("record_id")),
        "exported_at": _text(root.get("exported_at")),
        "exported_by": _text(root.get("exported_by")),
        "scope": _text(root.get("scope")),
        "rectifications": entries,
    }


def parse_receipt_bytes(data: bytes, filename: str = "") -> dict:
    """按扩展名/内容识别并解析 JSON 或 XML 整改回执；格式不符抛出 ParseError。"""
    if not data or not data.strip():
        raise ParseError("整改回执文件为空。")
    suffix = PurePath(filename or "").suffix.lower()
    head = data.lstrip()[:1]
    if suffix == ".xml" or (suffix != ".json" and head == b"<"):
        receipt = _parse_xml_receipt(data)
    elif suffix == ".json" or head == b"{":
        receipt = _parse_json_receipt(data)
    else:
        raise ParseError("仅支持 .json 或 .xml 整改回执文件。")
    if not receipt["record_id"]:
        raise ParseError("整改回执缺少 record_id，无法确认归属记录。")
    return receipt


# --------------------------------------------------------------------------- 校验与合并
def _entry_has_content(entry: dict) -> bool:
    return bool(entry.get("measures") or entry.get("finish_date") or entry.get("photos_after") or entry.get("resp_sign"))


def _decode_photo_payload(data: str) -> bytes:
    raw = str(data or "").strip()
    if not raw:
        return b""
    if raw.startswith("data:"):
        try:
            header, payload = raw.split(",", 1)
        except ValueError as exc:
            raise ValidationError("整改后照片的 data URL 格式错误。") from exc
        if ";base64" not in header:
            raise ValidationError("整改后照片必须为 base64 编码。")
        raw = payload
    raw = re.sub(r"\s+", "", raw)
    try:
        return base64.b64decode(raw, validate=True)
    except Exception as exc:
        raise ValidationError("整改后照片 Base64 数据损坏。") from exc


def _validate_photo_bytes(raw: bytes) -> None:
    if not raw:
        raise ValidationError("整改后照片内容为空。")
    if len(raw) > MAX_PHOTO_UPLOAD:
        raise ValidationError(f"单张整改后照片过大（上限 {MAX_PHOTO_UPLOAD // 1024 // 1024}MB）。")
    try:
        with Image.open(BytesIO(raw)) as probe:
            fmt = (probe.format or "").upper()
            probe.verify()
    except Exception as exc:
        raise ValidationError("整改后照片不是有效图片或已损坏。") from exc
    if fmt not in ALLOWED_IMAGE_FORMATS:
        raise ValidationError(f"整改后照片格式不受支持：{fmt or '未知'}（仅支持 JPG/PNG/WEBP/BMP/GIF）。")


def _validate_signature(resp_sign: str) -> None:
    if not resp_sign or not resp_sign.startswith("data:"):
        return
    if not resp_sign.startswith("data:" + "image/"):
        raise ValidationError("责任人电子签名格式不正确：应为图片 data URL 或文字确认信息。")
    try:
        validate_signature_data_url(resp_sign)
    except ValidationError as exc:
        raise ValidationError(f"责任人电子签名无效：{exc.message}") from exc


def merge_receipts(storage: Storage, record_id: str, files: list[tuple[str, bytes]]) -> dict:
    """在存储写锁内串行合并回执，避免与 PC 保存/手机回传/AI 写回交叉覆盖。"""
    with storage._write_lock:
        return _merge_receipts_locked(storage, record_id, files)


def _merge_receipts_locked(storage: Storage, record_id: str, files: list[tuple[str, bytes]]) -> dict:
    """把一份或多份整改回执智能合并进指定记录并保存。

    返回 ``{ok, record_id, applied_count, applied_nc_ids, files:[...], record}``；
    ``files`` 逐份列出 ``ok/error/applied_nc_ids/skipped_empty/skipped_unknown``。
    若所有文件均解析失败，抛出 422 ValidationError（code=receipt_import_failed）。
    """
    record = storage.get_record(record_id)
    if str((record.get("meta") or {}).get("status") or "") == "closed":
        raise ValidationError("记录已归档（closed），不能再合并整改回执；如需继续整改请先在评审台重开任务。", "record_closed")
    work = copy.deepcopy(record)
    nc_index: dict[str, dict] = {}
    for nc in work.get("nc_records") or []:
        if isinstance(nc, dict) and nc.get("nc_id"):
            nc_index[str(nc["nc_id"])] = nc

    results: list[dict] = []
    applied_all: list[str] = []
    any_ok = False

    for filename, data in files:
        result: dict = {
            "filename": filename or "receipt",
            "ok": False,
            "record_id": "",
            "exported_by": "",
            "exported_at": "",
            "applied_nc_ids": [],
            "skipped_empty": [],
            "skipped_unknown": [],
            "skipped_locked": [],
            "error": "",
            "code": "",
        }
        try:
            receipt = parse_receipt_bytes(data, filename)
            result["record_id"] = receipt["record_id"]
            result["exported_by"] = receipt["exported_by"]
            result["exported_at"] = receipt["exported_at"]
            if receipt["record_id"] != record_id:
                raise ValidationError(f"回执属于记录 {receipt['record_id']}，与当前记录 {record_id} 不一致，已跳过。")

            prepared: list[tuple[dict, list[tuple[dict, bytes]]]] = []
            for entry in receipt["rectifications"]:
                nc_id = entry["nc_id"]
                if nc_id not in nc_index:
                    result["skipped_unknown"].append(nc_id)
                    continue
                if str(((nc_index[nc_id].get("review") or {}).get("decision") or "pending")) == "accepted":
                    # 已接受关闭的 NC 证据已锁定：迟到的/重放的回执不得静默改写已归档结论。
                    result["skipped_locked"].append(nc_id)
                    continue
                if not _entry_has_content(entry):
                    # 空白卡片：多部门共用一份 HTML 时绝不覆盖主控台已有整改数据
                    result["skipped_empty"].append(nc_id)
                    continue
                _validate_signature(entry["resp_sign"])
                prepared_photos: list[tuple[dict, bytes]] = []
                for idx, photo in enumerate(entry["photos_after"]):
                    raw = _decode_photo_payload(photo.get("data", ""))
                    if not raw:
                        raise ValidationError(f"{nc_id} 的第 {idx + 1} 张整改后照片缺少图片数据。")
                    _validate_photo_bytes(raw)
                    prepared_photos.append((photo, raw))
                prepared.append((entry, prepared_photos))

            # 校验全部通过后才写入工作副本与本机图片目录
            for entry, prepared_photos in prepared:
                target = nc_index[entry["nc_id"]]
                saved_photos: list[dict] = []
                for photo, raw in prepared_photos:
                    saved = storage.save_image(
                        record_id,
                        raw,
                        filename=photo.get("filename") or "整改后照片.jpg",
                        photo_id=photo.get("id") or None,
                        caption=photo.get("caption") or "",
                    )
                    saved_photos.append(saved)
                target["rectification"] = {
                    "measures": entry["measures"],
                    "finish_date": entry["finish_date"],
                    "photos_after": saved_photos,
                    "resp_sign": entry["resp_sign"],
                }
                result["applied_nc_ids"].append(entry["nc_id"])
                applied_all.append(entry["nc_id"])
            result["ok"] = True
            any_ok = True
        except ServiceError as exc:
            result["error"] = exc.message
            result["code"] = exc.code
        except Exception as exc:  # 单份文件异常不影响其他回执
            result["error"] = f"解析回执失败：{exc}"
        results.append(result)

    if not any_ok:
        details = "；".join(f"{r['filename']}：{r['error']}" for r in results if r["error"]) or "没有可导入的回执。"
        raise ValidationError("未能导入任何整改回执：" + details, "receipt_import_failed")

    saved_record = storage.save_record(normalize_record(work)) if applied_all else record
    return {
        "ok": True,
        "record_id": record_id,
        "applied_count": len(applied_all),
        "applied_nc_ids": applied_all,
        "files": results,
        "record": saved_record,
    }
