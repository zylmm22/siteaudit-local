# -*- coding: utf-8 -*-
"""生成手机端 PWA 图标（192 / 512 / apple-touch-icon 180）。

运行：python scripts/generate_pwa_icons.py
依赖 Pillow 与系统中文字体；找不到 Windows 字体时自动退回默认字体。
"""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "static" / "mobile" / "icons"

FONT_CANDIDATES = [
    "C:/Windows/Fonts/simsun.ttc",
    "C:/Windows/Fonts/msyhbd.ttc",
    "C:/Windows/Fonts/simhei.ttf",
    "/mnt/c/Windows/Fonts/simsun.ttc",
    "/mnt/c/Windows/Fonts/msyhbd.ttc",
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


def make_icon(size: int, out_path: Path, *, maskable: bool = False) -> None:
    scale = size / 512
    img = Image.new("RGBA", (size, size), (19, 37, 45, 255))
    d = ImageDraw.Draw(img)
    # 背景：墨蓝渐变（逐行绘制，兼容 Pillow 各版本）
    for y in range(size):
        t = y / max(1, size - 1)
        r = int(19 + (13 - 19) * t)
        g = int(37 + (30 - 37) * t)
        b = int(45 + (38 - 45) * t)
        d.line([(0, y), (size, y)], fill=(r, g, b, 255))
    # 顶部暖色光晕
    glow = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    gd.ellipse([-size * 0.3, -size * 0.45, size * 0.8, size * 0.45], fill=(227, 96, 58, 34))
    img = Image.alpha_composite(img, glow)
    d = ImageDraw.Draw(img)

    pad = int((72 if maskable else 96) * scale)
    radius = int(92 * scale)
    # 朱砂印章底
    seal_box = [pad, pad, size - pad, size - pad]
    d.rounded_rectangle(seal_box, radius=radius, fill=(207, 78, 43, 255), outline=(255, 224, 200, 130), width=max(2, int(8 * scale)))
    inner_pad = int(26 * scale)
    inner_box = [pad + inner_pad, pad + inner_pad, size - pad - inner_pad, size - pad - inner_pad]
    d.rounded_rectangle(inner_box, radius=max(8, radius - int(24 * scale)), outline=(255, 238, 220, 170), width=max(2, int(5 * scale)))
    # “审”字
    font = _font(int(244 * scale))
    text = "审"
    bbox = d.textbbox((0, 0), text, font=font)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    tx = (size - tw) / 2 - bbox[0]
    ty = (size - th) / 2 - bbox[1] - int(4 * scale)
    d.text((tx, ty), text, font=font, fill=(255, 247, 234, 255))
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
