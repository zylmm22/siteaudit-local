# -*- coding: utf-8 -*-
"""离线检查任务单文件（HTML）生成器。

用途：当检查员不在电脑身边、无法扫码连入同一局域网时，由 PC 主控台导出一个
``{record_id}_离线检查任务.html``，通过微信 / 邮件发给检查员。该文件 100% 自包含：
- 内联 ``static/mobile/mobile.css`` 与原生 JavaScript，不引用 CDN、外部脚本、字体或图片；
- 内嵌当前记录（检查项、NC 卡片、上期遗留项、签字信息）；
- 现有现场照片 / 复查照片压缩为最长边 ≤1280px 的 JPEG 预览图内嵌，仅用于离线查看；
- 检查员在手机浏览器中离线完成判定、打分、拍照、签字后，页面导出
  ``{record_id}_offline_return.json``（新增照片以 Base64 内嵌），发回审核员；
- 审核员在 PC 工作台「导入手机数据包」选择该 JSON，经 ``/api/mobile/sync_upload``
  的 ``sync_mobile_form`` 合并进原记录（与手机 PWA 回传共用同一套合并逻辑）。

模板位于 ``templates/offline_task_template.html``，占位符：
- ``/*__MOBILE_CSS__*/``：移动端样式表；
- ``/*__OFFLINE_TASK__*/null``：内嵌任务 JSON。
"""
from __future__ import annotations

import copy
from pathlib import Path

from config import BASE_DIR
from services.domain import DATA_IMAGE_PREFIX, canonical_signers, now_iso, signature_image_list
from services.errors import ExportError
from services.mobile_sync import signature_baseline, signature_manifest
from services.rectify_export import compress_photo_data_url, json_for_inline_script
from services.storage import Storage

OFFLINE_TEMPLATE_PATH = BASE_DIR / "templates" / "offline_task_template.html"
MOBILE_CSS_PATH = BASE_DIR / "static" / "mobile" / "mobile.css"
AUDIT_CORE_PATH = BASE_DIR / "static" / "js" / "audit-core.js"
TASK_TOKEN = "/*__OFFLINE_TASK__*/null"
CSS_TOKEN = "/*__MOBILE_CSS__*/"
CORE_TOKEN = "/*__AUDIT_CORE_JS__*/"
TASK_FORMAT = "siteaudit-offline-task-v1"
PREVIEW_MAX_SIDE = 1280
PREVIEW_QUALITY = 72
ROLES = ("leader", "deputy", "members", "auditee")


def offline_task_filename(record_id: str) -> str:
    return f"{record_id}_离线检查任务.html"


def _add_photo_previews(photos, storage: Storage) -> None:
    """为照片对象附加 ``preview`` 字段（压缩 JPEG data URL），供离线页面显示。"""
    if not isinstance(photos, list):
        return
    for photo in photos:
        if not isinstance(photo, dict):
            continue
        raw = None
        try:
            raw = storage.read_photo_bytes(photo)
        except Exception:
            raw = None
        if not raw:
            continue
        data_url = compress_photo_data_url(raw, max_side=PREVIEW_MAX_SIDE, quality=PREVIEW_QUALITY)
        if data_url:
            photo["preview"] = data_url


def build_offline_task(record: dict, storage: Storage) -> dict:
    """构造嵌入离线 HTML 的任务数据（不改动磁盘上的原记录）。"""
    rec = copy.deepcopy(record)
    meta = rec.setdefault("meta", {})

    # 姓名文字保留在 signatures，按签字人排序的图片列表单独放在 signature_images。
    sigs = dict(meta.get("signatures") or {})
    sig_imgs = dict(meta.get("signature_images") or {})
    for role in ROLES:
        cur = sigs.get(role)
        images = signature_image_list(sig_imgs.get(role))
        if isinstance(cur, str) and cur.startswith(DATA_IMAGE_PREFIX):
            if not any(images):
                images = [cur]
            cur = ""
        sigs[role] = cur if isinstance(cur, str) else ""
        if any(images):
            sig_imgs[role] = images[0] if len(images) == 1 else images
        else:
            sig_imgs.pop(role, None)
    meta["signatures"] = sigs
    if sig_imgs:
        meta["signature_images"] = sig_imgs
    else:
        meta.pop("signature_images", None)
    # 规范签字人记录（含稳定 id 与待签姓名）是离线页面编辑与回传合并的事实来源。
    meta["signers"] = canonical_signers(meta)
    # 记录下发时各角色签名图片的指纹：旧客户端/旧协议合并时据此判断检查员是否真的重写了签名
    meta["signature_baseline"] = signature_baseline(rec)
    # 新协议：按签字人 id 记录基线指纹与姓名，回传时做三方合并
    meta["signature_manifest"] = signature_manifest(rec)

    # 离线页面只读展示“整改前现场照片”和“上期复查照片”；其他照片（整改后 / 检查项照片）保持原引用不动
    for nc in rec.get("nc_records") or []:
        if isinstance(nc, dict):
            _add_photo_previews(nc.get("photos_before"), storage)
    for prev in rec.get("prev_unclosed_ncs") or []:
        if not isinstance(prev, dict):
            continue
        onsite = prev.get("onsite_review")
        if isinstance(onsite, dict):
            _add_photo_previews(onsite.get("photos"), storage)

    return {"format": TASK_FORMAT, "generated_at": now_iso(), "record": rec}


def render_offline_task_html(
    record: dict,
    storage: Storage,
    template_path: str | Path = OFFLINE_TEMPLATE_PATH,
    css_path: str | Path = MOBILE_CSS_PATH,
) -> str:
    """生成完整的离线检查任务 HTML 字符串。"""
    template_path = Path(template_path)
    css_path = Path(css_path)
    if not template_path.is_file():
        raise ExportError(f"离线任务页面模板不存在：{template_path}", 500, "offline_template_missing")
    if not css_path.is_file():
        raise ExportError(f"手机端样式表不存在：{css_path}", 500, "offline_css_missing")
    core_path = AUDIT_CORE_PATH
    if not core_path.is_file():
        raise ExportError(f"共享核心脚本不存在：{core_path}", 500, "offline_core_missing")
    html = template_path.read_text(encoding="utf-8")
    if TASK_TOKEN not in html:
        raise ExportError("离线任务模板缺少数据占位符 /*__OFFLINE_TASK__*/null。", 500, "offline_template_invalid")
    if CSS_TOKEN not in html:
        raise ExportError("离线任务模板缺少样式占位符 /*__MOBILE_CSS__*/。", 500, "offline_template_invalid")
    if CORE_TOKEN not in html:
        raise ExportError("离线任务模板缺少共享核心占位符 /*__AUDIT_CORE_JS__*/。", 500, "offline_template_invalid")
    task = build_offline_task(record, storage)
    css = css_path.read_text(encoding="utf-8")
    core_js = core_path.read_text(encoding="utf-8").replace("</script", "<\\/script")
    html = html.replace(CSS_TOKEN, css, 1)
    html = html.replace(CORE_TOKEN, core_js, 1)
    return html.replace(TASK_TOKEN, json_for_inline_script(task), 1)
