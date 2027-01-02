# -*- coding: utf-8 -*-
"""PDF 导出：优先本机 Microsoft Word（独立实例 COM 转换），无 Word 时自动回退内置排版引擎。

- Windows + Microsoft Word：用 DispatchEx 启动独立 Word 实例将套打 DOCX 转 PDF，
  结束后只退出该独立实例（不影响用户正在编辑的其它 Word 文档），版式与 Word 一致；
- 未安装 Word / 非 Windows：ReportLab 按同一套原表列宽、文案和附件结构直接生成 PDF，
  保证“一键导出 PDF”在任何环境都可用，并在响应头 X-PDF-Engine 标明实际引擎。

也可通过 ?engine=word 强制要求 Word 转换（失败返回 503 提示），
或 ?engine=fallback 强制使用内置排版引擎。
"""
from __future__ import annotations

import os
import sys
import threading
import uuid
from io import BytesIO
from pathlib import Path
from xml.sax.saxutils import escape as xml_escape

from PIL import Image as PILImage
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_RIGHT
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import cm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Image as RLImage
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from services.docx_exporter import render_docx
from services.errors import ExportError
from services.presentation import build_document_context
from services.storage import Storage, decode_data_url

_FONT_LOCK = threading.Lock()
_FONTS: dict | None = None
WORD_COM_TIMEOUT = max(10, min(600, int(os.environ.get("SITE_AUDIT_WORD_TIMEOUT", "60") or 60)))
INK = colors.HexColor("#111111")
MUTED = colors.HexColor("#555555")
LINE = colors.HexColor("#222222")
SHADE_LABEL = colors.HexColor("#F3F0E8")
SHADE_HEADER = colors.HexColor("#F5F5F3")
SHADE_NC = colors.HexColor("#FBE9E7")


def _register_fonts() -> dict:
    global _FONTS
    if _FONTS is not None:
        return _FONTS
    with _FONT_LOCK:
        if _FONTS is not None:
            return _FONTS
        win_dirs = []
        windir = os.environ.get("WINDIR")
        if windir:
            win_dirs.append(Path(windir) / "Fonts")
        win_dirs.extend([Path("C:/Windows/Fonts"), Path("/mnt/c/Windows/Fonts")])
        song_candidates = []
        hei_candidates = []
        for d in win_dirs:
            song_candidates += [d / "simsun.ttc", d / "simfang.ttf", d / "simhei.ttf"]
            hei_candidates += [d / "simhei.ttf", d / "msyh.ttc", d / "simsun.ttc"]
        # Linux 常见中文字体
        song_candidates += [
            Path("/usr/share/fonts/truetype/arphic/uming.ttc"),
            Path("/usr/share/fonts/opentype/noto/NotoSerifCJK-Regular.ttc"),
            Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"),
        ]
        hei_candidates += [
            Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"),
            Path("/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc"),
        ]

        def try_register(name: str, candidates: list[Path]) -> str | None:
            for path in candidates:
                if not path.is_file():
                    continue
                try:
                    if path.suffix.lower() == ".ttc":
                        font = TTFont(name, str(path), subfontIndex=0)
                    else:
                        font = TTFont(name, str(path))
                    pdfmetrics.registerFont(font)
                    return name
                except Exception:
                    continue
            return None

        song = try_register("SA-Song", song_candidates)
        hei = try_register("SA-Hei", hei_candidates) or song
        if not song:
            # 最终兜底：ReportLab 内置中文 CID 字体（不嵌入，由阅读器渲染）
            pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"))
            song = "STSong-Light"
            hei = hei or song
        _FONTS = {"song": song, "hei": hei}
        return _FONTS


def _styles() -> dict:
    f = _register_fonts()
    song, hei = f["song"], f["hei"]

    def ps(name, **kw):
        base = dict(fontName=song, fontSize=10, leading=15.5, textColor=INK, wordWrap="CJK", splitLongWords=1)
        base.update(kw)
        return ParagraphStyle(name, **base)

    return {
        "meta": ps("meta", fontSize=12, leading=16.5, spaceAfter=5),
        "title": ps("title", fontSize=16, leading=22, alignment=TA_CENTER, spaceBefore=3, spaceAfter=5),
        "th": ps("th", fontName=hei, fontSize=10.5, leading=14.5, alignment=TA_CENTER),
        "td": ps("td", fontSize=9.8, leading=15.3),
        "td_c": ps("td_c", fontSize=10, leading=15.5, alignment=TA_CENTER),
        "td_small_c": ps("td_small_c", fontSize=9.5, leading=14.5, alignment=TA_CENTER),
        "footer": ps("footer", fontName=hei, fontSize=10.5, leading=15, alignment=TA_CENTER),
        "app_title": ps("app_title", fontName=hei, fontSize=16, leading=22, alignment=TA_CENTER, spaceAfter=5),
        "app_meta": ps("app_meta", fontSize=10.5, leading=15.5, alignment=TA_CENTER, textColor=MUTED, spaceAfter=4),
        "nc_head": ps("nc_head", fontName=hei, fontSize=10.5, leading=15.5),
        "label": ps("label", fontName=hei, fontSize=10, leading=15.5, alignment=TA_CENTER),
        "nc_body": ps("nc_body", fontSize=10, leading=15.5),
        "nc_muted": ps("nc_muted", fontSize=10, leading=15.5, textColor=MUTED),
        "photo_cap": ps("photo_cap", fontName=hei, fontSize=9.5, leading=13.5, textColor=MUTED, spaceAfter=2),
        "center_muted": ps("center_muted", fontSize=10.5, leading=15.5, alignment=TA_CENTER, textColor=MUTED),
        "prev_th": ps("prev_th", fontName=hei, fontSize=9.5, leading=13.5, alignment=TA_CENTER),
        "prev_td": ps("prev_td", fontSize=9, leading=13.5),
        "prev_td_c": ps("prev_td_c", fontSize=9, leading=13.5, alignment=TA_CENTER),
        "section": ps("section", fontName=hei, fontSize=13, leading=18, spaceBefore=8, spaceAfter=3),
        "section_note": ps("section_note", fontSize=9.5, leading=14, textColor=MUTED, spaceAfter=4),
    }


def _para(text: object, style: ParagraphStyle) -> Paragraph:
    safe = xml_escape(str(text if text is not None else "")).replace("\n", "<br/>")
    return Paragraph(safe, style)


def _img_from_bytes(raw: bytes, max_w_cm: float, max_h_cm: float | None = None) -> RLImage | None:
    try:
        with PILImage.open(BytesIO(raw)) as im:
            w_px, h_px = im.size
        if w_px <= 0 or h_px <= 0:
            return None
        width = max_w_cm * cm
        height = width * h_px / w_px
        if max_h_cm is not None and height > max_h_cm * cm:
            height = max_h_cm * cm
            width = height * w_px / h_px
        return RLImage(BytesIO(raw), width=width, height=height)
    except Exception:
        return None


def _data_url_png(data_url: str) -> bytes | None:
    if not data_url or not data_url.startswith("data:" + "image/"):
        return None
    try:
        _, raw = decode_data_url(data_url)
        with PILImage.open(BytesIO(raw)) as im:
            rgba = im.convert("RGBA")
            bg = PILImage.new("RGB", rgba.size, (255, 255, 255))
            bg.paste(rgba, mask=rgba.split()[-1])
            out = BytesIO()
            bg.save(out, format="PNG")
            return out.getvalue()
    except Exception:
        return None


def _data_url_image(data_url: str, width_cm: float = 3.0, keepalive: list | None = None) -> RLImage | None:
    png = _data_url_png(data_url)
    if png is None:
        return None
    img = _img_from_bytes(png, width_cm, max_h_cm=1.8)
    if img is not None and keepalive is not None:
        keepalive.append(BytesIO(png))
    return img


def _photo_images(photos: list, storage: Storage, max_w_cm: float = 4.1, max_h_cm: float = 3.0) -> list:
    images = []
    for photo in photos or []:
        raw = storage.read_photo_as_png_or_jpeg(photo)
        if not raw:
            continue
        img = _img_from_bytes(raw, max_w_cm, max_h_cm)
        if img is not None:
            images.append(img)
    return images


def _grid_rl_image(photos: list, storage: Storage, max_w_cm: float, max_h_cm: float, keepalive: list) -> RLImage | None:
    if not photos:
        return None
    grid = storage.render_photo_grid_jpeg(photos)
    if not grid:
        return None
    data, _, _ = grid
    img = _img_from_bytes(data, max_w_cm, max_h_cm)
    if img is not None:
        keepalive.append(BytesIO(data))
    return img


def _signature_inline(label: str, text: str, data_url: str, styles: dict, keepalive: list, label_size: float = 12, label_style=None):
    """签名：有手写图则生成 [标签 | 图片] 内嵌小表，否则返回普通段落。"""
    style = label_style or styles["meta"]
    img = _data_url_image(data_url, width_cm=2.9, keepalive=keepalive)
    if img is None:
        return _para(label + (text or ""), style)
    font = _register_fonts()["song"]
    size = style.fontSize if label_style is not None else label_size
    label_w = pdfmetrics.stringWidth(label, font, size) + 4
    inner = Table([[Paragraph(xml_escape(label), style), img]], colWidths=[label_w, img.drawWidth + 3])
    inner.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "BOTTOM"),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                ("TOPPADDING", (0, 0), (-1, -1), 0),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
            ]
        )
    )
    return inner


def _signature_role_block(
    label: str,
    slots: list[dict],
    styles: dict,
    keepalive: list,
    max_width_cm: float = 27.1,
    para_style: ParagraphStyle | None = None,
):
    """一个签字角色的完整签名：标签后按签字人顺序横排签名图，未手写姓名作文字兜底。

    保持原始检查表版式（标签 + 并排签名），可用宽度不够时等比缩小签名图。
    """
    style = para_style or styles["meta"]
    cell_style = styles["meta"]  # 单元格内不能用右缩进样式，否则窄标签列会提前折行
    items: list[tuple[str, object]] = []
    for slot in slots:
        png = _data_url_png(slot.get("image") or "")
        if png is not None:
            items.append(("img", png))
        else:
            name = (slot.get("name") or "").strip()
            if name:
                items.append(("text", name))
    image_count = sum(1 for kind, _ in items if kind == "img")
    if image_count == 0:
        return _para(label + "、".join(str(value) for _, value in items), style)
    font = _register_fonts()["song"]
    size = cell_style.fontSize
    label_w = pdfmetrics.stringWidth(label, font, size) + 6
    gap = 3.0
    text_w = sum(pdfmetrics.stringWidth(str(value), font, size) + gap for kind, value in items if kind == "text")
    available = max_width_cm * cm - label_w - text_w - gap * len(items)
    width_cm = min(2.9, max(0.9, available / image_count / cm))
    cells: list = [Paragraph(xml_escape(label), cell_style)]
    widths: list = [label_w]
    for kind, value in items:
        if kind == "img":
            img = _img_from_bytes(value, width_cm, max_h_cm=1.8)
            if img is None:
                continue
            keepalive.append(BytesIO(value))
            cells.append(img)
            widths.append(img.drawWidth + gap)
        else:
            cells.append(Paragraph(xml_escape(str(value)), cell_style))
            widths.append(pdfmetrics.stringWidth(str(value), font, size) + gap)
    table = Table([cells], colWidths=widths, hAlign="LEFT")
    table.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "BOTTOM"),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                ("TOPPADDING", (0, 0), (-1, -1), 0),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
            ]
        )
    )
    return table


def render_pdf_fallback(record: dict, storage: Storage, output_path: str | Path) -> Path:
    """使用 ReportLab 直接排版生成 PDF（无 Word 环境的兼容引擎）。"""
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    styles = _styles()
    ctx = build_document_context(record)
    keepalive: list = []

    doc = SimpleDocTemplate(
        str(output_path),
        pagesize=landscape(A4),
        leftMargin=1.3 * cm,
        rightMargin=1.3 * cm,
        topMargin=1.0 * cm,
        bottomMargin=0.9 * cm,
        title=ctx["title"],
        author="SiteAudit Local",
        subject=f"检查记录 {ctx['record_id']}",
    )
    story: list = []

    # ------------------------------------------------------------------ 顶部元数据
    story.append(_para(f"检查时间：　　{ctx['check_date_cn']}", styles["meta"]))
    story.append(_para(f"记录编号：　　{ctx['record_id']}", styles["meta"]))
    by_role: dict[str, list[dict]] = {}
    for slot in ctx.get("signature_slots") or []:
        by_role.setdefault(slot.get("role") or "", []).append(slot)
    sig_row = Table(
        [
            [
                _signature_role_block("检查组组长签字：", by_role.get("leader") or [], styles, keepalive, max_width_cm=8.4),
                _signature_role_block("检查组副组长签字：", by_role.get("deputy") or [], styles, keepalive, max_width_cm=18.7),
            ]
        ],
        colWidths=[8.4 * cm, 18.7 * cm],
    )
    sig_row.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "BOTTOM"),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                ("TOPPADDING", (0, 0), (-1, -1), 0),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    story.append(sig_row)
    story.append(_signature_role_block("检查组成员签字：", by_role.get("members") or [], styles, keepalive))
    story.append(Spacer(1, 4))
    story.append(_para(ctx["title"], styles["title"]))

    # ------------------------------------------------------------------ 主表
    main_widths = [1.15 * cm, 1.95 * cm, 9.1 * cm, 9.9 * cm, 2.5 * cm, 2.5 * cm]
    main_data: list[list] = [
        [
            _para("序号", styles["th"]),
            _para("分值\n（0-5）", styles["th"]),
            _para("检查项目", styles["th"]),
            _para("检查记录\n（记录清楚不符合的项目的详细情况）", styles["th"]),
            _para("责任部门", styles["th"]),
            _para("责任人", styles["th"]),
        ]
    ]
    for it in ctx["items"]:
        rec_flow: list = []
        if it["record_text"]:
            rec_flow.append(_para(it["record_text"], styles["td"]))
        item_img = _grid_rl_image(it.get("item_photos"), storage, max_w_cm=8.4, max_h_cm=4.5, keepalive=keepalive)
        if item_img is not None:
            rec_flow.append(Spacer(1, 3))
            rec_flow.append(item_img)
        main_data.append(
            [
                _para(it["item_no"], styles["td_c"]),
                _para(it["score"], styles["td_c"]),
                _para(it["item_text"], styles["td"]),
                rec_flow if rec_flow else "",
                _para(it["resp_dept"], styles["td_small_c"]) if it["resp_dept"] else "",
                _para(it["resp_person"], styles["td_small_c"]) if it["resp_person"] else "",
            ]
        )
    main_data.append(
        [
            _para("检查得分：", styles["footer"]),
            "",
            "",
            _para(ctx["total_display"], styles["footer"]),
            "",
            "",
        ]
    )
    last_row = len(main_data) - 1
    main_table = Table(main_data, colWidths=main_widths, repeatRows=1)
    main_table.setStyle(
        TableStyle(
            [
                ("GRID", (0, 0), (-1, -1), 0.7, LINE),
                ("BACKGROUND", (0, 0), (-1, 0), SHADE_HEADER),
                ("BACKGROUND", (0, last_row), (2, last_row), colors.HexColor("#FAF8F3")),
                ("SPAN", (0, last_row), (2, last_row)),
                ("SPAN", (3, last_row), (5, last_row)),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LEFTPADDING", (0, 0), (-1, -1), 5),
                ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                ("TOPPADDING", (0, 0), (-1, 0), 6),
                ("BOTTOMPADDING", (0, 0), (-1, 0), 6),
                ("TOPPADDING", (0, 1), (-1, -1), 5.5),
                ("BOTTOMPADDING", (0, 1), (-1, -1), 5.5),
                # 检查项目 / 检查记录两列文字较长：略收窄内边距，避免单字或问号被挤到下一行
                ("LEFTPADDING", (2, 1), (3, -1), 4.2),
                ("RIGHTPADDING", (2, 1), (3, -1), 4.2),
            ]
        )
    )
    story.append(main_table)
    story.append(Spacer(1, 10))

    aud_style = ParagraphStyle("aud", parent=styles["meta"], alignment=TA_RIGHT, rightIndent=1.0 * cm, spaceAfter=0)
    auditee = _signature_role_block("被检查人签字：", by_role.get("auditee") or [], styles, keepalive, para_style=aud_style)
    if isinstance(auditee, Table):
        auditee.hAlign = "RIGHT"
        wrapper = Table([[auditee]], colWidths=[27.1 * cm])
        wrapper.setStyle(
            TableStyle(
                [
                    ("ALIGN", (0, 0), (-1, -1), "RIGHT"),
                    ("LEFTPADDING", (0, 0), (-1, -1), 0),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 1.0 * cm),
                    ("TOPPADDING", (0, 0), (-1, -1), 0),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
                ]
            )
        )
        story.append(wrapper)
    else:
        story.append(auditee)

    # ------------------------------------------------------------------ 附件页
    story.append(PageBreak())
    story.append(_para("附件：不符合项（NC）及整改闭环追踪表", styles["app_title"]))
    story.append(
        _para(
            f"记录编号：{ctx['record_id']}　　检查日期：{ctx['check_date_cn']}　　受检对象：{ctx['title_prefix_display']}",
            styles["app_meta"],
        )
    )
    story.append(
        _para(
            f"本期不符合项：{ctx['nc_count']} 项　　记录状态：{ctx['status_label']}　　检查得分：{ctx['total_display']}",
            styles["app_meta"],
        )
    )
    story.append(Spacer(1, 2))

    # 3 列布局：标签 | 整改前（左） | 整改后（右）；文字类行合并后两列，照片行左右并排。
    nc_widths = [3.1 * cm, 12.0 * cm, 12.0 * cm]
    nc_data: list[list] = []
    nc_cmds: list[tuple] = [
        ("GRID", (0, 0), (-1, -1), 0.6, LINE),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]

    def _nc_photo_cell(title: str, photos: list, empty_text: str) -> list:
        flow: list = [Paragraph(xml_escape(title), styles["photo_cap"])]
        imgs = _photo_images(photos, storage, max_w_cm=5.8, max_h_cm=5.0)
        if not imgs:
            flow.append(_para(empty_text, styles["nc_muted"]))
        elif len(imgs) == 1:
            flow.append(imgs[0])
        else:
            # 同一侧多张照片：每行最多 2 张并排，避免整行过高
            rows = []
            for i in range(0, len(imgs), 2):
                pair = list(imgs[i : i + 2])
                if len(pair) == 1:
                    pair.append("")
                rows.append(pair)
            grid = Table(rows, colWidths=[5.75 * cm, 5.75 * cm])
            grid.setStyle(
                TableStyle(
                    [
                        ("VALIGN", (0, 0), (-1, -1), "TOP"),
                        ("LEFTPADDING", (0, 0), (-1, -1), 0),
                        ("RIGHTPADDING", (0, 0), (-1, -1), 2),
                        ("TOPPADDING", (0, 0), (-1, -1), 1),
                        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
                    ]
                )
            )
            flow.append(grid)
        return flow

    def _append_merged_row(label: str, content_flow: list) -> None:
        r = len(nc_data)
        nc_data.append([_para(label, styles["label"]), content_flow, ""])
        nc_cmds.extend(
            [
                ("SPAN", (1, r), (2, r)),
                ("BACKGROUND", (0, r), (0, r), SHADE_LABEL),
                ("VALIGN", (0, r), (0, r), "MIDDLE"),
                ("TOPPADDING", (0, r), (-1, r), 6.5),
                ("BOTTOMPADDING", (0, r), (-1, r), 6.5),
            ]
        )

    def add_nc_record(nc: dict) -> None:
        r0 = len(nc_data)
        nc_data.append([_para(nc["header_text"], styles["nc_head"]), "", ""])
        nc_cmds.extend([("SPAN", (0, r0), (2, r0)), ("BACKGROUND", (0, r0), (2, r0), SHADE_NC), ("TOPPADDING", (0, r0), (-1, r0), 7), ("BOTTOMPADDING", (0, r0), (-1, r0), 7)])
        _append_merged_row("不符合事实", [_para(nc["description_text"], styles["nc_body"])])

        # 整改前照片（左）与整改后照片（右）并排
        rp = len(nc_data)
        before_flow = _nc_photo_cell("整改前照片", nc.get("before_photos", []), "（无现场照片）")
        after_flow = _nc_photo_cell("整改后照片", nc.get("after_photos", []), "（尚未提交整改后照片）")
        nc_data.append([_para("整改前后\n对比照片", styles["label"]), before_flow, after_flow])
        nc_cmds.extend(
            [
                ("BACKGROUND", (0, rp), (0, rp), SHADE_LABEL),
                ("BACKGROUND", (1, rp), (1, rp), colors.HexColor("#FBF8F6")),
                ("BACKGROUND", (2, rp), (2, rp), colors.HexColor("#F6FAF8")),
                ("VALIGN", (0, rp), (0, rp), "MIDDLE"),
                ("TOPPADDING", (0, rp), (-1, rp), 6.5),
                ("BOTTOMPADDING", (0, rp), (-1, rp), 6.5),
            ]
        )

        # 整改情况：措施 / 完成日期 / 责任方签字（电子签名图片优先）
        resp_sign = nc.get("resp_sign") or ""
        rect_flow: list = [
            _para(f"整改措施：{nc.get('measures') or '—'}", styles["nc_body"]),
            _para(f"整改完成日期：{nc.get('finish_date') or '—'}", styles["nc_body"]),
        ]
        if resp_sign.startswith("data:" + "image/"):
            rect_flow.append(_signature_inline("责任方签字：", "", resp_sign, styles, keepalive, label_style=styles["nc_body"]))
        else:
            rect_flow.append(_para(f"责任方签字：{resp_sign or '—'}", styles["nc_body"]))
        _append_merged_row("整改情况", rect_flow)
        _append_merged_row("评审结论", [_para(nc["review_line"], styles["nc_body"])])

    if ctx["ncs"]:
        for nc in ctx["ncs"]:
            add_nc_record(nc)
    else:
        nc_data.append([_para("本期检查未发现不符合项。", styles["center_muted"]), "", ""])
        nc_cmds.extend([("SPAN", (0, 0), (2, 0)), ("TOPPADDING", (0, 0), (-1, 0), 11), ("BOTTOMPADDING", (0, 0), (-1, 0), 11)])

    nc_table = Table(nc_data, colWidths=nc_widths)
    nc_table.setStyle(TableStyle(nc_cmds))
    story.append(nc_table)

    # ------------------------------------------------------------------ 上期遗留复查表
    story.append(_para("上期遗留未关闭不符合项复查表", styles["section"]))
    story.append(
        _para(
            f"上期记录：{ctx['prev_record_display']}　　遗留未关闭：{ctx['prev_count']} 项（现场逐条核对，复查结果同步回主控台）",
            styles["section_note"],
        )
    )
    prev_widths = [3.0 * cm, 3.3 * cm, 7.0 * cm, 6.0 * cm, 3.5 * cm, 4.3 * cm]
    prev_data: list[list] = [
        [_para(h, styles["prev_th"]) for h in ("原 NC 编号", "原责任部门/责任人", "问题描述", "上期整改措施", "上期评审结论", "本次现场复查")]
    ]
    prev_cmds: list[tuple] = [
        ("GRID", (0, 0), (-1, -1), 0.6, LINE),
        ("BACKGROUND", (0, 0), (-1, 0), SHADE_HEADER),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]
    if ctx["prev_ncs"]:
        for p in ctx["prev_ncs"]:
            onsite_flow: list = [_para(p["onsite_text"], styles["prev_td_c"])]
            onsite_img = _grid_rl_image(p.get("onsite_photos"), storage, max_w_cm=3.6, max_h_cm=4.0, keepalive=keepalive)
            if onsite_img is not None:
                onsite_flow.extend([Spacer(1, 3), onsite_img])
            prev_data.append(
                [
                    _para(p["nc_id"], styles["prev_td_c"]),
                    _para(p["resp_text"], styles["prev_td_c"]),
                    _para(p["description_text"], styles["prev_td"]),
                    _para(p["measures_text"], styles["prev_td"]),
                    _para(p["orig_review_text"], styles["prev_td_c"]),
                    onsite_flow,
                ]
            )
    else:
        prev_data.append([_para("本期无上期遗留未关闭项。", styles["center_muted"]), "", "", "", "", ""])
        prev_cmds.append(("SPAN", (0, 1), (5, 1)))
    prev_table = Table(prev_data, colWidths=prev_widths, repeatRows=1)
    prev_table.setStyle(TableStyle(prev_cmds))
    story.append(prev_table)

    try:
        doc.build(story)
    except Exception as exc:
        raise ExportError(f"内置 PDF 排版引擎生成失败：{exc}", 500, "pdf_fallback_failed") from exc
    if not output_path.exists() or output_path.stat().st_size == 0:
        raise ExportError("PDF 生成后为空，请重试。", 500, "pdf_empty")
    return output_path


def _convert_docx_to_pdf_word(docx_path: Path, pdf_path: Path, holder: dict | None = None) -> None:
    """用独立 Word COM 实例把 DOCX 转 PDF（不调用 docx2pdf，不关闭用户正在使用的 Word）。"""
    import pythoncom  # 延迟导入：非 Windows 环境不加载 COM 依赖
    import win32com.client

    pythoncom.CoInitialize()
    word = None
    doc = None
    try:
        word = win32com.client.DispatchEx("Word.Application")  # 独立进程，不复用用户已打开的交互实例
        if holder is not None:
            try:
                import win32process

                holder["pid"] = int(win32process.GetWindowThreadProcessId(int(word.Hwnd))[1])
            except Exception:
                pass
        try:
            word.Visible = False
        except Exception:
            pass
        try:
            word.DisplayAlerts = 0
        except Exception:
            pass
        doc = word.Documents.Open(str(docx_path.resolve()), ReadOnly=True)
        doc.SaveAs(str(pdf_path.resolve()), FileFormat=17)  # wdFormatPDF = 17
    finally:
        try:
            if doc is not None:
                doc.Close(0)
        except Exception:
            pass
        try:
            if word is not None:
                word.Quit()
        except Exception:
            pass
        pythoncom.CoUninitialize()


def _terminate_word_pid(pid: int) -> None:
    """仅终止本次 DispatchEx 启动的独立 Word 进程（超时看门狗使用）。"""
    try:
        import psutil

        proc = psutil.Process(int(pid))
        proc.terminate()
        try:
            proc.wait(timeout=3)
        except Exception:
            proc.kill()
    except Exception:
        pass


def _convert_docx_to_pdf_word_with_timeout(docx_path: Path, pdf_path: Path, timeout: float | None = None) -> None:
    limit = float(timeout if timeout is not None else WORD_COM_TIMEOUT)
    holder: dict = {}
    errors: list[BaseException] = []

    def _run() -> None:
        try:
            _convert_docx_to_pdf_word(docx_path, pdf_path, holder)
        except BaseException as exc:  # noqa: BLE001 - 透传给导出层统一转换错误信息
            errors.append(exc)

    worker = threading.Thread(target=_run, name="siteaudit-word-export", daemon=True)
    worker.start()
    worker.join(limit)
    if worker.is_alive():
        pid = holder.get("pid")
        if isinstance(pid, int) and pid > 0:
            _terminate_word_pid(pid)
            worker.join(3)
        raise ExportError(
            f"调用本机 Microsoft Word 转换 PDF 超时（超过 {int(limit)} 秒），已中止本次独立 Word 实例。",
            503,
            "word_timeout",
        )
    if errors:
        raise errors[0]


def export_pdf(
    record: dict,
    storage: Storage,
    output_dir: str | Path,
    engine: str = "auto",
) -> tuple[Path, str]:
    """导出 PDF，返回 (本次导出独立的 pdf 路径, 实际使用的引擎标识)。

    每次导出使用带随机后缀的文件名，避免并发导出互相覆盖或删除对方正在读取的文件。
    """
    engine = (engine or "auto").lower()
    if engine not in ("auto", "word", "fallback"):
        raise ExportError("PDF 导出引擎参数只能是 auto、word 或 fallback。", 422, "invalid_engine")
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    record_id = record["meta"]["record_id"]
    token = uuid.uuid4().hex[:10]
    pdf_path = output_dir / f"{record_id}_{token}.pdf"
    word_error = ""

    if engine in ("auto", "word") and sys.platform == "win32":
        docx_path = output_dir / f"{record_id}_pdf_source_{token}.docx"
        converted = False
        try:
            render_docx(record, storage, docx_path)
            _convert_docx_to_pdf_word_with_timeout(docx_path, pdf_path)
            if pdf_path.exists() and pdf_path.stat().st_size > 0:
                converted = True
                return pdf_path, "word-com"
            word_error = "Word 未生成 PDF 文件"
        except Exception as exc:
            word_error = str(exc)
        finally:
            for leftover in (docx_path,):
                try:
                    if leftover.exists():
                        leftover.unlink()
                except OSError:
                    pass
            if not converted:
                try:
                    if pdf_path.exists():
                        pdf_path.unlink()
                except OSError:
                    pass
        if engine == "word":
            raise ExportError(
                f"调用本机 Microsoft Word 转换 PDF 失败：{word_error}。请确认已安装并激活 Word，或改用自动/内置排版引擎。",
                503,
                "word_timeout" if "超时" in word_error else "word_pdf_failed",
            )
    elif engine == "word":
        raise ExportError("Word COM 转换仅支持安装了 Microsoft Word 的 Windows 系统；当前环境请使用自动或内置排版引擎。", 503, "word_unavailable")

    render_pdf_fallback(record, storage, pdf_path)
    return pdf_path, "reportlab-fallback"
