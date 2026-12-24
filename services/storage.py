# -*- coding: utf-8 -*-
"""本地文件存储层。

数据全部以可读的 JSON 文件保存在 data/ 下，不依赖数据库：
    data/templates/<template_id>.json   检查表模板
    data/records/<record_id>.json       检查任务归档
    data/images/<record_id>/<file>      现场照片
    data/exports/                       导出缓存文件

所有路径型参数都经过白名单校验，防止路径穿越。
"""
from __future__ import annotations

import json
import os
import re
import shutil
import threading
import uuid
from datetime import datetime
from io import BytesIO
from pathlib import Path
from typing import Any

from PIL import Image, ImageOps

from config import ALLOWED_IMAGE_FORMATS
from services.errors import ConflictError, NotFoundError, ServiceError, ValidationError

ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{1,80}$")
RECORD_ID_PATTERN = re.compile(r"^GCJL-(\d{4})-(\d{3,})$")


def now_iso() -> str:
    """本地时区的 ISO 时间戳（精确到秒）。"""
    return datetime.now().astimezone().isoformat(timespec="seconds")


def validate_id(value: str, label: str = "ID") -> str:
    value = str(value or "").strip()
    if not ID_PATTERN.match(value):
        raise ValidationError(f"{label} 不合法：只允许字母、数字、下划线和连字符，长度 2-81。")
    return value


def _atomic_write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + f".{uuid.uuid4().hex[:6]}.tmp")
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path)


def _read_json(path: Path) -> Any:
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def safe_filename(filename: str, fallback: str = "file") -> str:
    """只保留文件名本身，去掉目录和非法字符，用于展示或下载。"""
    name = os.path.basename(str(filename or "").replace("\\", "/")).strip()
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name)
    return name[:160] or fallback


class Storage:
    """数据目录访问对象。测试时传入临时目录即可完全隔离。"""

    def __init__(self, root: str | Path):
        self.root = Path(root).expanduser().resolve()
        self.templates_dir = self.root / "templates"
        self.records_dir = self.root / "records"
        self.images_dir = self.root / "images"
        self.exports_dir = self.root / "exports"
        for folder in (self.templates_dir, self.records_dir, self.images_dir, self.exports_dir):
            folder.mkdir(parents=True, exist_ok=True)
        self._id_lock = threading.Lock()

    # ------------------------------------------------------------------ 模板
    def list_templates(self) -> list[dict]:
        result = []
        for path in self.templates_dir.glob("*.json"):
            try:
                result.append(_read_json(path))
            except (OSError, ValueError):
                continue  # 单个损坏文件不影响其余模板
        result.sort(key=lambda t: t.get("updated_at", ""), reverse=True)
        return result

    def get_template(self, template_id: str) -> dict:
        template_id = validate_id(template_id, "模板 ID")
        path = self.templates_dir / f"{template_id}.json"
        if not path.exists():
            raise NotFoundError(f"检查表模板不存在：{template_id}")
        return _read_json(path)

    def save_template(self, template: dict) -> dict:
        template_id = validate_id(template["template_id"], "模板 ID")
        template = dict(template)
        existing = self.templates_dir / f"{template_id}.json"
        template.setdefault("created_at", now_iso())
        template["updated_at"] = now_iso()
        _atomic_write_json(existing, template)
        return template

    def delete_template(self, template_id: str) -> None:
        template_id = validate_id(template_id, "模板 ID")
        path = self.templates_dir / f"{template_id}.json"
        if not path.exists():
            raise NotFoundError(f"检查表模板不存在：{template_id}")
        path.unlink()

    def new_template_id(self) -> str:
        stamp = datetime.now().strftime("%Y%m%d%H%M%S")
        return f"tpl_{stamp}_{uuid.uuid4().hex[:4]}"

    # ------------------------------------------------------------------ 记录
    def list_records(self) -> list[dict]:
        result = []
        for path in self.records_dir.glob("*.json"):
            try:
                result.append(_read_json(path))
            except (OSError, ValueError):
                continue
        result.sort(key=lambda r: r.get("meta", {}).get("updated_at", ""), reverse=True)
        return result

    def get_record(self, record_id: str) -> dict:
        record_id = validate_id(record_id, "记录编号")
        path = self.records_dir / f"{record_id}.json"
        if not path.exists():
            raise NotFoundError(f"检查记录不存在：{record_id}")
        return _read_json(path)

    def record_exists(self, record_id: str) -> bool:
        try:
            record_id = validate_id(record_id, "记录编号")
        except ValidationError:
            return False
        return (self.records_dir / f"{record_id}.json").exists()

    def save_record(self, record: dict) -> dict:
        record_id = validate_id(record["meta"]["record_id"], "记录编号")
        path = self.records_dir / f"{record_id}.json"
        _atomic_write_json(path, record)
        return record

    def delete_record(self, record_id: str) -> None:
        record_id = validate_id(record_id, "记录编号")
        path = self.records_dir / f"{record_id}.json"
        if not path.exists():
            raise NotFoundError(f"检查记录不存在：{record_id}")
        path.unlink()
        image_dir = self.images_dir / record_id
        if image_dir.exists() and image_dir.is_dir():
            shutil.rmtree(image_dir, ignore_errors=True)

    def next_record_id(self, year: int | None = None) -> str:
        """按 GCJL-{年份}-{三位流水号} 生成下一个编号。"""
        year = int(year or datetime.now().year)
        with self._id_lock:
            max_seq = 0
            pattern = re.compile(rf"^GCJL-{year}-(\d{{3,}})$")
            for path in self.records_dir.glob("*.json"):
                try:
                    rec = _read_json(path)
                    rid = str(rec.get("meta", {}).get("record_id", ""))
                except (OSError, ValueError):
                    rid = path.stem
                m = pattern.match(rid)
                if m:
                    max_seq = max(max_seq, int(m.group(1)))
            return f"GCJL-{year}-{max_seq + 1:03d}"

    # ------------------------------------------------------------------ 图片
    def save_image(
        self,
        record_id: str,
        data: bytes,
        filename: str = "photo.jpg",
        photo_id: str | None = None,
        caption: str = "",
    ) -> dict:
        """校验图片并按记录编号归档，返回规范化的照片元数据。"""
        record_id = validate_id(record_id, "记录编号")
        if not data:
            raise ServiceError("图片内容为空。", 422, "invalid_image")
        try:
            with Image.open(BytesIO(data)) as probe:
                fmt = (probe.format or "").upper()
                probe.verify()
        except Exception as exc:  # Pillow 对损坏文件会抛出多种异常
            raise ServiceError("上传的文件不是有效图片，或图片已损坏。", 422, "invalid_image") from exc
        if fmt not in ALLOWED_IMAGE_FORMATS:
            raise ServiceError(f"暂不支持该图片格式（{fmt or '未知'}），请使用 JPG / PNG / WEBP / BMP / GIF。", 422, "invalid_image")

        ext, mime = ALLOWED_IMAGE_FORMATS[fmt]
        folder = self.images_dir / record_id
        folder.mkdir(parents=True, exist_ok=True)
        stored_name = f"{uuid.uuid4().hex[:16]}.{ext}"
        target = folder / stored_name
        target.write_bytes(data)
        return {
            "id": photo_id or f"ph_{uuid.uuid4().hex[:10]}",
            "filename": safe_filename(filename, f"photo.{ext}"),
            "mime": mime,
            "path": f"images/{record_id}/{stored_name}",
            "caption": caption or "",
        }

    def resolve_photo_path(self, photo_or_path: str | dict) -> Path:
        rel = photo_or_path.get("path", "") if isinstance(photo_or_path, dict) else str(photo_or_path or "")
        rel = rel.replace("\\", "/").lstrip("/")
        candidate = (self.root / rel).resolve()
        root = self.root.resolve()
        if candidate != root and root not in candidate.parents:
            raise ValidationError("图片路径越界。")
        return candidate

    def read_photo_bytes(self, photo_or_path: str | dict) -> bytes | None:
        path = self.resolve_photo_path(photo_or_path)
        if not path.is_file():
            return None
        return path.read_bytes()

    def read_photo_as_png_or_jpeg(self, photo_or_path: str | dict) -> bytes | None:
        """转为 Word / PDF 均可稳定嵌入的 JPEG 字节（修正 EXIF 方向、压平透明通道）。"""
        raw = self.read_photo_bytes(photo_or_path)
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
                # 控制最大边长，避免原始手机大图拖慢导出
                im.thumbnail((1800, 1800))
                out = BytesIO()
                im.save(out, format="JPEG", quality=86, optimize=True)
                return out.getvalue()
        except Exception:
            return None

    def export_dir_for(self, record_id: str) -> Path:
        record_id = validate_id(record_id, "记录编号")
        folder = self.exports_dir / record_id
        folder.mkdir(parents=True, exist_ok=True)
        return folder


def decode_data_url(data_url: str) -> tuple[str, bytes]:
    """解析 data:image/png;base64,...，返回 (mime, bytes)。"""
    import base64

    if not isinstance(data_url, str) or not data_url.startswith("data:"):
        raise ValidationError("签名图片不是有效的 data URL。")
    try:
        header, payload = data_url.split(",", 1)
    except ValueError as exc:
        raise ValidationError("签名图片格式错误。") from exc
    if ";base64" not in header:
        raise ValidationError("签名图片必须为 base64 编码。")
    mime = header[5:].split(";")[0] or "image/png"
    try:
        raw = base64.b64decode(payload, validate=True)
    except Exception as exc:
        raise ValidationError("签名图片 base64 解码失败。") from exc
    if len(raw) > 2 * 1024 * 1024:
        raise ValidationError("签名图片过大（上限 2MB）。")
    return mime, raw
