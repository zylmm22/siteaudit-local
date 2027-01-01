# -*- coding: utf-8 -*-
"""Word 套打导出：使用 docxtpl 将记录填入 templates/check_record_template.docx。

- 主表按原表列宽还原，自动跨页并重复表头；
- 末尾自动追加《附件：不符合项（NC）及整改闭环追踪表》：
  每张 NC 以“整改前照片（左）| 整改后照片（右）”并排嵌入同一行两个单元格，
  同时展示责任部门/人、期限、问题描述、整改措施、完成日期、责任方签字图片（或文字）与评审闭环信息；
- 支持四个签字角色按签字人分别保存的手写签名图片（meta.signature_images），
  签名表按实际人数动态增行，没有图片的签字位回退为姓名文字；
- 支持 NC 整改前后照片嵌入与上期遗留 NC 复查表。
"""
from __future__ import annotations

from io import BytesIO
from pathlib import Path

from docx.oxml.ns import qn
from docx.shared import Cm
from docxtpl import DocxTemplate, InlineImage
from PIL import Image

from config import WORD_TEMPLATE_PATH
from services.errors import ExportError
from services.presentation import build_document_context
from services.storage import Storage, decode_data_url


def _data_url_to_png(data_url: str) -> bytes | None:
    try:
        _, raw = decode_data_url(data_url)
        with Image.open(BytesIO(raw)) as im:
            im = im.convert("RGBA")
            out = BytesIO()
            im.save(out, format="PNG")
            return out.getvalue()
    except Exception:
        return None


def _signature_value(tpl: DocxTemplate, data_url: str, width_cm: float, keepalive: list) -> InlineImage | None:
    if not data_url or not data_url.startswith("data:" + "image/"):
        return None
    png = _data_url_to_png(data_url)
    if not png:
        return None
    bio = BytesIO(png)
    keepalive.append(bio)
    try:
        return InlineImage(tpl, bio, width=Cm(width_cm))
    except Exception:
        return None


def _fit_image_cm(w_px: int, h_px: int, max_w_cm: float, max_h_cm: float) -> tuple[float, float]:
    """按原图比例等比缩放到 (max_w_cm, max_h_cm) 的边界框内，返回 (宽cm, 高cm)。"""
    if w_px <= 0 or h_px <= 0:
        return max_w_cm, max_w_cm * 0.75
    width_cm = float(max_w_cm)
    height_cm = width_cm * h_px / w_px
    if height_cm > max_h_cm:
        height_cm = float(max_h_cm)
        width_cm = height_cm * w_px / h_px
    return width_cm, height_cm


def _photos_to_inline(
    tpl: DocxTemplate,
    photos: list,
    storage: Storage,
    max_w_cm: float = 5.8,
    max_h_cm: float = 5.0,
    keepalive: list | None = None,
) -> list:
    """把整改前后照片按原图比例缩放为不超过 5.8×5.0cm 的 InlineImage，避免纵向截断或撑破单元格。"""
    images = []
    keepalive = keepalive if keepalive is not None else []
    for photo in photos or []:
        raw = storage.read_photo_as_png_or_jpeg(photo)
        if not raw:
            continue
        try:
            with Image.open(BytesIO(raw)) as im:
                w_px, h_px = im.size
            width_cm, height_cm = _fit_image_cm(w_px, h_px, max_w_cm, max_h_cm)
            bio = BytesIO(raw)
            keepalive.append(bio)
            images.append(InlineImage(tpl, bio, width=Cm(width_cm), height=Cm(height_cm)))
        except Exception:
            continue
    return images


def _photo_grid_inline(
    tpl: DocxTemplate,
    photos: list,
    storage: Storage,
    max_w_cm: float,
    max_h_cm: float,
    keepalive: list,
) -> InlineImage | None:
    """把一组照片拼图嵌入为一个单元格图片，避免 docxtpl 多图段落循环兼容问题。"""
    if not photos:
        return None
    try:
        grid = storage.render_photo_grid_jpeg(photos)
        if not grid:
            return None
        data, w_px, h_px = grid
        width_cm, height_cm = _fit_image_cm(w_px, h_px, max_w_cm, max_h_cm)
        bio = BytesIO(data)
        keepalive.append(bio)
        return InlineImage(tpl, bio, width=Cm(width_cm), height=Cm(height_cm))
    except Exception:
        return None


def _normalize_row_heights(doc) -> None:
    """将套打结果中所有表格行高规则统一为 atLeast（或移除 exact），允许照片/长文本自动撑开。"""
    try:
        body = doc.element.body
        for tr_height in body.iter(qn("w:trHeight")):
            rule = (tr_height.get(qn("w:hRule")) or "").lower()
            if rule in ("", "exact"):
                tr_height.set(qn("w:hRule"), "atLeast")
    except Exception:
        pass


def render_docx(
    record: dict,
    storage: Storage,
    output_path: str | Path,
    template_path: str | Path = WORD_TEMPLATE_PATH,
) -> Path:
    template_path = Path(template_path)
    output_path = Path(output_path)
    if not template_path.is_file():
        raise ExportError(
            f"Word 套打模板不存在：{template_path}。请运行 python scripts/build_word_template.py 重新生成。",
            500,
            "word_template_missing",
        )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        tpl = DocxTemplate(str(template_path))
        ctx = build_document_context(record)
        keepalive: list = []

        # ---- 多人签名表：每行两格，行数随实际签字位数量变化（图片优先，姓名兜底）
        signature_rows: list[list[dict]] = []
        signature_cells: list[dict] = []
        for slot in ctx.get("signature_slots") or []:
            name = slot.get("name") or ""
            label = slot.get("role_label") or ""
            caption = f"{label}签字：" if not name else f"{label} · {name} 签字："
            img = _signature_value(tpl, slot.get("image") or "", 2.8, keepalive)
            signature_cells.append({"caption": caption, "image": img if img is not None else name})
        for index in range(0, len(signature_cells), 2):
            row = signature_cells[index : index + 2]
            if len(row) == 1:
                row.append({"caption": "", "image": ""})
            signature_rows.append(row)
        ctx["signature_rows"] = signature_rows

        # ---- NC 整改前后对比照片（左前 / 右后并排；按比例限制在 5.8×5.0cm 内，行高 atLeast 自适应）与责任方电子签名图片
        for nc in ctx["ncs"]:
            nc["before_imgs"] = _photos_to_inline(tpl, nc.get("before_photos", []), storage, max_w_cm=5.8, max_h_cm=5.0, keepalive=keepalive)
            nc["after_imgs"] = _photos_to_inline(tpl, nc.get("after_photos", []), storage, max_w_cm=5.8, max_h_cm=5.0, keepalive=keepalive)
            resp_sign = nc.get("resp_sign") or ""
            sign_img = _signature_value(tpl, resp_sign, 2.8, keepalive) if resp_sign.startswith("data:" + "image/") else None
            if sign_img is not None:
                nc["resp_sign"] = sign_img

        # ---- 检查项现场照片（检查记录栏内拼图）与上期复查现场照片
        for item in ctx["items"]:
            item["item_photo"] = _photo_grid_inline(tpl, item.get("item_photos") or [], storage, max_w_cm=8.4, max_h_cm=4.5, keepalive=keepalive) or ""
        for p in ctx["prev_ncs"]:
            p["onsite_photo_img"] = _photo_grid_inline(tpl, p.get("onsite_photos") or [], storage, max_w_cm=3.6, max_h_cm=4.0, keepalive=keepalive) or ""

        tpl.render(ctx)
        _normalize_row_heights(tpl.docx)
        tpl.save(str(output_path))
        if not output_path.exists() or output_path.stat().st_size == 0:
            raise ExportError("Word 文档生成后为空，请检查套打模板。", 500)
        return output_path
    except ExportError:
        raise
    except Exception as exc:
        raise ExportError(f"生成 Word 文档失败：{exc}", 500, "docx_export_failed") from exc
