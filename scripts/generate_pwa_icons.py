# -*- coding: utf-8 -*-
"""生成手机端 PWA 图标（192 / 512 / apple-touch-icon 180）。

风格与 PC 端 favicon 一致：Windows 11 Fluent 强调色蓝渐变圆角方块 + 白色「审」字。
运行：python scripts/generate_pwa_icons.py
依赖 Pillow 与系统中文字体；找不到 Windows 字体时自动退回默认字体。
"""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "static" / "mobile" / "icons"

FONT_CANDIDATES = [
    "C:/Windows/Fonts/msyhbd.ttc",
    "C:/Windows/Fonts/msyh.ttc",
    "C:/Windows/Fonts/simhei.ttf",
    "C:/Windows/Fonts/simsun.ttc",
    "/mnt/c/Windows/Fonts/msyhbd.ttc",
    "/mnt/c/Windows/Fonts/msyh.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
]


def _font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for path in FONT_CANDIDATES:
        if Path(path).is_file():
            try:
                return ImageFont.truetype(path, size, index=0) if path.endswith(".ttc") else ImageFont.truetype(path, size)
            except Exception:
                continue
    return ImageFont.load_default()


def _lerp(a: tuple[int, int, int], b: tuple[int, int, int], t: float) -> tuple[int, int, int]:
    return (
        int(round(a[0] + (b[0] - a[0]) * t)),
        int(round(a[1] + (b[1] - a[1]) * t)),
        int(round(a[2] + (b[2] - a[2]) * t)),
    )


def make_icon(size: int, out_path: Path, *, maskable: bool = False) -> None:
    scale = size / 512
    img = Image.new("RGBA", (size, size), (0, 103, 192, 255))
    d = ImageDraw.Draw(img)
    # 背景：Windows 11 强调色蓝渐变（#3A97EA → #0067C0 → #00539C，逐行绘制兼容各版本 Pillow）
    top, mid, bottom = (58, 151, 234), (0, 103, 192), (0, 83, 156)
    for y in range(size):
        t = y / max(1, size - 1)
        color = _lerp(top, mid, t / 0.52) if t < 0.52 else _lerp(mid, bottom, (t - 0.52) / 0.48)
        d.line([(0, y), (size, y)], fill=color + (255,))
    # 左上角柔和高光，呼应 Fluent 图标的层次感
    glow = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    gd.ellipse([-size * 0.35, -size * 0.5, size * 0.75, size * 0.45], fill=(255, 255, 255, 38))
    img = Image.alpha_composite(img, glow)
    d = ImageDraw.Draw(img)

    pad = int((72 if maskable else 96) * scale)
    radius = int(92 * scale)
    # 内层白色圆角描边（与 favicon 的印章线框一致）
    frame_box = [pad, pad, size - pad, size - pad]
    d.rounded_rectangle(frame_box, radius=radius, outline=(255, 255, 255, 118), width=max(2, int(8 * scale)))
    # 白色「审」字
    font = _font(int(236 * scale))
    text = "审"
    bbox = d.textbbox((0, 0), text, font=font)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    tx = (size - tw) / 2 - bbox[0]
    ty = (size - th) / 2 - bbox[1] - int(6 * scale)
    d.text((tx, ty), text, font=font, fill=(255, 255, 255, 255))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.convert("RGB").save(out_path, "PNG", optimize=True)


def main() -> None:
    make_icon(192, OUT_DIR / "icon-192.png")
    make_icon(512, OUT_DIR / "icon-512.png")
    make_icon(512, OUT_DIR / "icon-maskable-512.png", maskable=True)
    make_icon(180, OUT_DIR / "apple-touch-icon.png")
    print(f"已生成 PWA 图标：{OUT_DIR}")


if __name__ == "__main__":
    main()
