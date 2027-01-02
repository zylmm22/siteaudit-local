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

import base64
import copy
import json
import os
import re
import shutil
import threading
import uuid
from datetime import datetime
from io import BytesIO
from pathlib import Path
from typing import Any, Callable
from urllib.parse import quote

from PIL import Image, ImageOps

from config import ALLOWED_IMAGE_FORMATS, MAX_PHOTO_UPLOAD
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


def content_disposition(filename: str, ascii_fallback: str) -> str:
    """同时兼容老浏览器的 ASCII 文件名与 UTF-8 中文文件名的 Content-Disposition。"""
    return f"attachment; filename=\"{ascii_fallback}\"; filename*=UTF-8''{quote(filename)}"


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
        # 同一 Storage 实例的所有读-改-写串行（HTTP/HTTPS 两个事件循环及线程池共享同一 Storage）
        self._write_lock = threading.RLock()
        self._summary_cache: dict[str, tuple[int, int, dict]] = {}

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

    def save_template(self, template: dict, expected_revision: int | None = None) -> dict:
        template_id = validate_id(template["template_id"], "模板 ID")
        template = dict(template)
        with self._write_lock:
            existing = self.templates_dir / f"{template_id}.json"
            cur_rev = 0
            if existing.exists():
                try:
                    cur_rev = int(_read_json(existing).get("revision") or 0)
                except (OSError, ValueError, TypeError):
                    cur_rev = 0
                if expected_revision is not None and cur_rev != int(expected_revision):
                    raise ConflictError(
                        "检查表模板已被其他窗口或标签页更新，请关闭编辑后重新加载最新模板，或另存为新模板。",
                        "template_revision_conflict",
                    )
            template.setdefault("created_at", now_iso())
            template["updated_at"] = now_iso()
            template["revision"] = cur_rev + 1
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

    def list_record_summaries(self) -> list[dict]:
        """返回记录摘要列表（按 mtime/size 缓存，避免每次列表都解析含签名 base64 的完整 JSON）。"""
        from services.domain import summarize_record

        result: list[dict] = []
        seen: set[str] = set()
        with self._write_lock:
            cache = self._summary_cache
            for path in self.records_dir.glob("*.json"):
                key = str(path)
                try:
                    st = path.stat()
                    seen.add(key)
                    hit = cache.get(key)
                    if hit and hit[0] == st.st_mtime_ns and hit[1] == st.st_size:
                        result.append(dict(hit[2]))
                        continue
                    summary = summarize_record(_read_json(path))
                    cache[key] = (st.st_mtime_ns, st.st_size, summary)
                    result.append(dict(summary))
                except (OSError, ValueError):
                    continue
            for stale_key in list(cache):
                if stale_key not in seen:
                    cache.pop(stale_key, None)
        result.sort(key=lambda r: r.get("updated_at", ""), reverse=True)
        return result

    def count_records(self) -> int:
        return sum(1 for _ in self.records_dir.glob("*.json"))

    def count_templates(self) -> int:
        return sum(1 for _ in self.templates_dir.glob("*.json"))

    def save_record(self, record: dict, expected_revision: int | None = None) -> dict:
        """原子写入记录并递增 ``meta.revision``。

        ``expected_revision`` 不为 None 且与磁盘当前 revision 不一致时抛出
        ``ConflictError(code='revision_conflict')``，防止陈旧页面整记录覆盖新数据。
        """
        record_id = validate_id(record["meta"]["record_id"], "记录编号")
        path = self.records_dir / f"{record_id}.json"
        with self._write_lock:
            cur_rev = 0
            if path.exists():
                try:
                    cur = _read_json(path)
                    cur_rev = int(cur.get("meta", {}).get("revision") or 0)
                except (OSError, ValueError, TypeError):
                    cur_rev = 0
                if expected_revision is not None and cur_rev != int(expected_revision):
                    raise ConflictError(
                        f"记录 {record_id} 已被手机回传或其他操作更新，请重新加载最新内容后再保存（本地未保存修改可先导出备份）。",
                        "revision_conflict",
                    )
            data = copy.deepcopy(record)
            data.setdefault("meta", {})["revision"] = cur_rev + 1
            _atomic_write_json(path, data)
            return data

    def mutate_record(self, record_id: str, mutator: Callable[[dict], Any]) -> dict:
        """在写锁内重新读取最新记录并应用 ``mutator(record)`` 后保存（用于局部字段写回）。"""
        validate_id(record_id, "记录编号")
        with self._write_lock:
            current = self.get_record(record_id)
            result = mutator(current)
            return self.save_record(result if isinstance(result, dict) else current)

    def delete_record(self, record_id: str) -> None:
        record_id = validate_id(record_id, "记录编号")
        path = self.records_dir / f"{record_id}.json"
        with self._write_lock:
            if not path.exists():
                raise NotFoundError(f"检查记录不存在：{record_id}")
            path.unlink()
            image_dir = self.images_dir / record_id
            if image_dir.exists() and image_dir.is_dir():
                shutil.rmtree(image_dir, ignore_errors=True)
            export_dir = self.exports_dir / record_id
            if export_dir.exists() and export_dir.is_dir():
                shutil.rmtree(export_dir, ignore_errors=True)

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
        if len(data) > MAX_PHOTO_UPLOAD:
            raise ServiceError(
                f"单张图片过大，上限为 {MAX_PHOTO_UPLOAD // 1024 // 1024}MB。",
                413,
                "photo_too_large",
            )
        try:
            with Image.open(BytesIO(data)) as probe:
                fmt = (probe.format or "").upper()
                if int(getattr(probe, "width", 0) or 0) * int(getattr(probe, "height", 0) or 0) > 80_000_000:
                    raise ServiceError("图片像素尺寸过大（上限约 8000 万像素），请压缩后再上传。", 413, "photo_too_large")
                probe.verify()
        except ServiceError:
            raise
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
        """把照片元数据解析为 data/images 内的真实文件路径。

        只允许 ``images/...`` 下的相对路径；绝对路径、盘符、``..`` 与符号链接逃逸一律拒绝。
        导出、AI 识图、离线任务等所有读取照片的入口都经由此处，不能读取 auth_token.txt、
        证书私钥或 data/ 下的其他文件。
        """
        rel = photo_or_path.get("path", "") if isinstance(photo_or_path, dict) else str(photo_or_path or "")
        rel = rel.replace("\\", "/").strip()
        if not rel or rel.startswith("/") or re.match(r"^[A-Za-z]:", rel):
            raise ValidationError("图片路径不合法。")
        parts = rel.split("/")
        if any(part in ("", ".", "..") for part in parts) or parts[0] != "images":
            raise ValidationError("图片路径不合法。")
        images_root = self.images_dir.resolve()
        candidate = (self.root / rel).resolve()
        if candidate == images_root or images_root not in candidate.parents:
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

    def render_photo_grid_jpeg(
        self,
        photos: list,
        max_items: int = 6,
        cell_w_px: int = 600,
        cell_h_px: int = 450,
    ) -> tuple[bytes, int, int] | None:
        """把多张照片拼成一张白底网格 JPEG（保持单张原比例），供 Word/PDF 单元格内一次性嵌入。

        返回 ``(jpeg_bytes, 宽px, 高px)``；无可用照片时返回 None。
        """
        thumbs: list[Image.Image] = []
        for photo in (photos or [])[:max_items]:
            raw = self.read_photo_bytes(photo) if isinstance(photo, dict) else None
            if not raw:
                continue
            try:
                with Image.open(BytesIO(raw)) as im:
                    im = ImageOps.exif_transpose(im)
                    if im.mode != "RGB":
                        bg = Image.new("RGB", im.size, (255, 255, 255))
                        rgba = im.convert("RGBA")
                        bg.paste(rgba, mask=rgba.split()[-1])
                        im = bg
                    else:
                        im = im.copy()
                    im.thumbnail((cell_w_px, cell_h_px), Image.LANCZOS)
                    thumbs.append(im)
            except Exception:
                continue
        if not thumbs:
            return None
        n = len(thumbs)
        cols = 1 if n == 1 else (2 if n <= 4 else 3)
        rows = (n + cols - 1) // cols
        pad = 10
        canvas_w = cols * cell_w_px + (cols + 1) * pad
        canvas_h = rows * cell_h_px + (rows + 1) * pad
        canvas = Image.new("RGB", (canvas_w, canvas_h), (255, 255, 255))
        for idx, im in enumerate(thumbs):
            r, c = divmod(idx, cols)
            x0 = pad + c * (cell_w_px + pad)
            y0 = pad + r * (cell_h_px + pad)
            x = x0 + (cell_w_px - im.width) // 2
            y = y0 + (cell_h_px - im.height) // 2
            canvas.paste(im, (x, y))
        out = BytesIO()
        canvas.save(out, format="JPEG", quality=84, optimize=True)
        return out.getvalue(), canvas_w, canvas_h

    def export_dir_for(self, record_id: str) -> Path:
        record_id = validate_id(record_id, "记录编号")
        folder = self.exports_dir / record_id
        folder.mkdir(parents=True, exist_ok=True)
        return folder


_SAFE_IMAGE_DATA_URL_RE = re.compile(
    r"^data:image/(png|jpeg|jpg|webp);base64,([A-Za-z0-9+/]+={0,2})$"
)
_SIGNATURE_MAX_BYTES = 2 * 1024 * 1024


def is_safe_image_data_url(value: Any) -> bool:
    """结构化校验图片 data URL：限定栅格 MIME + 纯 Base64 字符集，杜绝属性/标签逃逸。

    仅做语法层校验（不解码），供规范化高频调用；需要确认字节确实是图片时使用
    ``validate_signature_data_url``。
    """
    if not isinstance(value, str):
        return False
    text = value.strip()
    if len(text) > _SIGNATURE_MAX_BYTES * 2:
        return False
    return bool(_SAFE_IMAGE_DATA_URL_RE.match(text))


def validate_signature_data_url(value: Any, *, max_bytes: int = _SIGNATURE_MAX_BYTES) -> str:
    """严格校验电子签名 data URL：安全结构 + Base64 解码 + Pillow 实际图片校验。

    仅接受 PNG / JPEG / WEBP 栅格图；SVG、HTML 或任意伪装成 image/* 的字节都会被拒绝。
    """
    if not isinstance(value, str):
        raise ValidationError("签名图片格式不正确。")
    text = value.strip()
    match = _SAFE_IMAGE_DATA_URL_RE.match(text)
    if not match:
        raise ValidationError("签名图片必须是 PNG / JPEG / WEBP 的 Base64 data URL。")
    if len(text) > max_bytes * 2:
        raise ValidationError("签名图片过大（上限 2MB）。")
    try:
        raw = base64.b64decode(match.group(2), validate=True)
    except Exception as exc:
        raise ValidationError("签名图片 base64 解码失败。") from exc
    if not raw or len(raw) > max_bytes:
        raise ValidationError("签名图片过大（上限 2MB）。")
    try:
        with Image.open(BytesIO(raw)) as probe:
            fmt = (probe.format or "").upper()
            probe.verify()
    except Exception as exc:
        raise ValidationError("签名图片不是有效图片或已损坏。") from exc
    if fmt not in ("PNG", "JPEG", "WEBP"):
        raise ValidationError("签名图片格式不受支持（仅支持 PNG / JPEG / WEBP）。")
    return text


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
