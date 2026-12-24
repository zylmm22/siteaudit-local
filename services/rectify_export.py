# -*- coding: utf-8 -*-
"""第 4 阶段：免安装单文件整改分发包（HTML）生成器。

设计要点：
- 输出 `整改任务_{record_id}.html` 是 100% 自包含的单个 HTML：内联 CSS + 内联原生 JavaScript，
  不引用任何 CDN、外部本地 JS/CSS、字体或图片路径；责任部门在完全断网的办公电脑上双击即可填报。
- 只打包当前记录中评审结论非 ``accepted`` 的 NC（``pending`` 与 ``rejected``，被驳回项带上次驳回意见
  与已填整改内容，便于修改后重新提交）。
- ``photos_before`` 与已有 ``rectification.photos_after`` 读取本地图片后压缩为最长边 ≤1200px 的 JPEG
  Base64 data URL 内嵌；责任人电子签名（``resp_sign`` 为 PNG data URL 时）原样内嵌。
- 初始数据通过 ``/*__INITIAL_DATA__*/null`` 占位符注入，并转义 ``< > &`` 与 U+2028/2029，避免脚本注入。
- 实际页面模板位于 ``templates/rectify_template.html``，可直接修改文案/样式/字段。
"""
from __future__ import annotations

import base64
import copy
import json
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageOps

from config import BASE_DIR
from services.domain import build_title
from services.errors import ExportError, ServiceError
from services.storage import Storage, now_iso

RECTIFY_TEMPLATE_PATH = BASE_DIR / "templates" / "rectify_template.html"
INITIAL_DATA_TOKEN = "/*__INITIAL_DATA__*/null"
TASK_FORMAT = "siteaudit-rectify-task-v1"
EMBED_IMAGE_MAX_SIDE = 1200
EMBED_IMAGE_QUALITY = 78
DATA_IMAGE_PREFIX = "data:" + "image/"


def compress_photo_data_url(raw: bytes, max_side: int = EMBED_IMAGE_MAX_SIDE, quality: int = EMBED_IMAGE_QUALITY) -> str | None:
    """把原始图片字节压缩为最长边 ≤ max_side 的 JPEG data URL；无法解析时返回 None。"""
    if not raw:
        return None
    try:
        with Image.open(BytesIO(raw)) as im:
            im = ImageOps.exif_transpose(im)
            if im.mode in ("RGBA", "LA", "P"):
                rgba = im.convert("RGBA")
                bg = Image.new("RGB", rgba.size, (255, 255, 255))
                bg.paste(rgba, mask=rgba.split()[-1])
                im = bg
            elif im.mode != "RGB":
                im = im.convert("RGB")
            im.thumbnail((max_side, max_side), Image.LANCZOS)
            out = BytesIO()
            im.save(out, format="JPEG", quality=quality, optimize=True)
            data = out.getvalue()
    except Exception:
        return None
    return DATA_IMAGE_PREFIX + "jpeg;base64," + base64.b64encode(data).decode("ascii")


def _embed_photos(photos: list, storage: Storage) -> list[dict]:
    """把记录中的照片对象转为带内嵌 data URL 的清单（缺失/损坏文件跳过）。"""
    result: list[dict] = []
    for photo in photos or []:
        if not isinstance(photo, dict):
            continue
        try:
            raw = storage.read_photo_bytes(photo)
        except Exception:
            raw = None
        data_url = compress_photo_data_url(raw) if raw else None
        if not data_url:
            continue
        result.append(
            {
                "id": str(photo.get("id") or ""),
                "filename": str(photo.get("filename") or "现场照片.jpg"),
                "mime": "image/jpeg",
                "caption": str(photo.get("caption") or ""),
                "data": data_url,
            }
        )
    return result


def is_open_nc(nc: dict) -> bool:
    """待整改/需重改的 NC：评审结论不是 accepted（pending 或 rejected）。"""
    decision = str(((nc.get("review") or {}).get("decision")) or "pending")
    return decision != "accepted"


def build_rectify_task(record: dict, storage: Storage) -> dict:
    """构造嵌入 HTML 的初始任务数据（仅非 accepted 的 NC）。"""
    meta = record.get("meta") or {}
    open_ncs = [nc for nc in (record.get("nc_records") or []) if isinstance(nc, dict) and is_open_nc(nc)]
    ncs: list[dict] = []
    for nc in open_ncs:
        rect = nc.get("rectification") if isinstance(nc.get("rectification"), dict) else {}
        review = nc.get("review") if isinstance(nc.get("review"), dict) else {}
        resp_sign = str(rect.get("resp_sign") or "")
        ncs.append(
            {
                "nc_id": str(nc.get("nc_id") or ""),
                "linked_item_no": nc.get("linked_item_no"),
                "linked_sub_id": str(nc.get("linked_sub_id") or ""),
                "severity": str(nc.get("severity") or "一般"),
                "description": str(nc.get("description") or ""),
                "resp_dept": str(nc.get("resp_dept") or ""),
                "resp_person": str(nc.get("resp_person") or ""),
                "due_date": str(nc.get("due_date") or ""),
                "photos_before": _embed_photos(nc.get("photos_before") or [], storage),
                "rectification": {
                    "measures": str(rect.get("measures") or ""),
                    "finish_date": str(rect.get("finish_date") or ""),
                    # 上一次提交的整改后照片也内嵌，驳回重改时可保留或删除重传
                    "photos_after": _embed_photos(rect.get("photos_after") or [], storage),
                    # 电子签名（data URL）或手写确认文字
                    "resp_sign": resp_sign,
                },
                "review": {
                    "decision": str(review.get("decision") or "pending"),
                    "comment": str(review.get("comment") or ""),
                    "close_date": str(review.get("close_date") or ""),
                },
            }
        )
    return {
        "format": TASK_FORMAT,
        "generated_at": now_iso(),
        "record_id": str(meta.get("record_id") or ""),
        "title_prefix": str(meta.get("title_prefix") or ""),
        "title": str(meta.get("document_title") or "") or build_title(meta.get("title_prefix") or "", meta.get("template_name") or "", meta.get("title_template") or ""),
        "check_date": str(meta.get("check_date") or ""),
        "status": str(meta.get("status") or "draft"),
        "total_score": meta.get("total_score", 0),
        "max_total_score": meta.get("max_total_score", 0),
        "nc_count": len(ncs),
        "rejected_count": sum(1 for n in ncs if n["review"]["decision"] == "rejected"),
        "ncs": ncs,
    }


def json_for_inline_script(data: object) -> str:
    """安全嵌入 <script> 的 JSON 字面量：转义 < > & 与行分隔符。"""
    raw = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    return (
        raw.replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("&", "\\u0026")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )


def rectify_html_filename(record_id: str) -> str:
    return f"整改任务_{record_id}.html"


def render_rectify_html(record: dict, storage: Storage, template_path: str | Path = RECTIFY_TEMPLATE_PATH) -> str:
    """生成完整的免安装整改 HTML 字符串。"""
    template_path = Path(template_path)
    if not template_path.is_file():
        raise ExportError(f"整改页面模板不存在：{template_path}", 500, "rectify_template_missing")
    task = build_rectify_task(record, storage)
    if not task["ncs"]:
        raise ServiceError(
            "当前任务没有待整改的 NC（尚未生成不符合项，或全部 NC 均已接受关闭），无需生成整改分发包。",
            409,
            "no_open_nc",
        )
    html = template_path.read_text(encoding="utf-8")
    if INITIAL_DATA_TOKEN not in html:
        raise ExportError("整改页面模板缺少初始数据占位符 /*__INITIAL_DATA__*/null。", 500, "rectify_template_invalid")
    return html.replace(INITIAL_DATA_TOKEN, json_for_inline_script(task), 1)
