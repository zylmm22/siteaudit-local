# -*- coding: utf-8 -*-
"""SiteAudit Local 主入口（FastAPI）。

启动方式：
    python app.py                # 推荐：HTTP 8000 + 自签名 HTTPS 8443（手机 PWA）
    python scripts/run_server.py # 同上，可带 --http-port / --https-port / --no-https
    uvicorn app:app --host 0.0.0.0 --port 8000   # 仅单端口 HTTP（开发/测试）

同一服务同时提供：
- /api/*    PC 主控台与手机同步 REST 接口
- /mobile   手机离线 PWA（/mobile/sw.js、/mobile/manifest.json）
- /static/* 离线前端静态资源（Vue 3、JSZip、QRCode、jsQR 全部本地文件）
- /media/*  本地检查照片
- /         主控台单页应用
"""
from __future__ import annotations

import ipaddress
import os
import re
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlsplit

from fastapi import Body, FastAPI, File, Form, Query, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.background import BackgroundTask
from starlette.concurrency import run_in_threadpool
from pydantic import BaseModel, Field
from starlette.exceptions import HTTPException as StarletteHTTPException

import config
from config import (
    APP_NAME,
    APP_NAME_CN,
    APP_VERSION,
    HTTP_PORT,
    HTTPS_PORT,
    MAX_ARCHIVE_UPLOAD,
    MAX_MOBILE_UPLOAD,
    MAX_PHOTO_UPLOAD,
    MAX_TEMPLATE_UPLOAD,
    MOBILE_DIR,
    PHASE,
    SCHEMA_VERSION,
    STATIC_DIR,
    WORD_TEMPLATE_PATH,
)
from services.ai_routes import build_ai_router
from services.auth import build_auth_middleware, get_or_create_token
from services.archive import (
    export_json_bytes,
    export_xml_bytes,
    import_archive_bytes,
    parse_archive_preview,
)
from services.docx_exporter import render_docx
from services.domain import (
    create_record_from_template,
    normalize_record,
    normalize_template,
)
from services.errors import NotFoundError, ServiceError, ValidationError
from services.https_cert import ensure_cert
from services.mobile_sync import sync_mobile_form, sync_mobile_zip, sync_result_payload, with_signature_baseline
from services.network import detect_bind_scope, get_current_wifi_info, get_lan_ips, get_network_interfaces
from services.offline_task import offline_task_filename, render_offline_task_html
from services.parsers import parse_template_file
from services.pdf_exporter import export_pdf
from services.rectify_routes import build_rectify_router
from services.storage import Storage, content_disposition
from services.title_rules import default_title_template, is_process_template, normalize_template_name

DATE_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2}$")
# 手动创建手机链接时允许的主机名（RFC 1123 标签，可带点分域名或单标签主机名）
_MANUAL_HOST_RE = re.compile(r"^(?=.{1,253}$)(?!-)[A-Za-z0-9-]{1,63}(?<!-)(?:\.(?!-)[A-Za-z0-9-]{1,63}(?<!-))*$")
_BIND_SCOPE_CACHE: dict[tuple[int, int], tuple[float, str]] = {}
_BIND_SCOPE_TTL = 5.0


def _cached_bind_scope(port: int) -> str:
    """手机链接弹窗每 3 秒轮询一次：监听范围检测会遍历系统 TCP 连接，结果缓存 5 秒。"""
    import time

    fn = detect_bind_scope
    key = (int(port), id(fn))
    now = time.monotonic()
    hit = _BIND_SCOPE_CACHE.get(key)
    if hit is not None and now - hit[0] < _BIND_SCOPE_TTL:
        return hit[1]
    scope = fn(port)
    _BIND_SCOPE_CACHE[key] = (now, scope)
    return scope


def _normalize_manual_host(raw: str) -> dict[str, Any]:
    """校验并规范化用户在扫码弹窗中手动填写的地址（支持 IP、主机名或粘贴完整 URL）。"""
    text = str(raw or "").strip()
    if not text:
        raise ValidationError("请输入电脑的 IP 地址或主机名，例如 192.168.1.100。")
    parsed_scheme = ""
    parsed_port: int | None = None
    host_part = text
    if "://" in text:
        try:
            parsed = urlsplit(text)
            parsed_scheme = (parsed.scheme or "").lower()
            host_part = parsed.hostname or ""
            parsed_port = parsed.port
        except ValueError as exc:
            raise ValidationError("手动填写的地址格式不正确，请检查后重试（例如 http://192.168.1.100:8000/mobile/）。") from exc
        if parsed_scheme and parsed_scheme not in ("http", "https"):
            raise ValidationError("手动地址仅支持 http:// 或 https:// 协议。")
    else:
        host_part = text.split("/")[0].split("?")[0].split("#")[0].strip()
        if host_part.count(":") == 1:
            maybe_host, maybe_port = host_part.rsplit(":", 1)
            if maybe_port.isdigit():
                host_part = maybe_host
                parsed_port = int(maybe_port)
    host = host_part.strip().strip("[]").rstrip(".").strip()
    if not host:
        raise ValidationError("请输入电脑的 IP 地址或主机名，例如 192.168.1.100。")
    addr = None
    try:
        addr = ipaddress.ip_address(host)
    except ValueError:
        addr = None
    if addr is not None:
        if addr.version != 4:
            raise ValidationError("手动地址暂仅支持 IPv4 地址或主机名，请输入类似 192.168.1.100 的地址。")
        if addr.is_unspecified or addr.is_multicast or str(addr) == "255.255.255.255":
            raise ValidationError("手动填写的 IP 地址不可用，请输入电脑在当前网络中的实际 IPv4 地址。")
        host = str(addr)
    else:
        if re.fullmatch(r"[0-9.]+", host) or not _MANUAL_HOST_RE.match(host):
            raise ValidationError("手动地址不合法：请输入有效的 IPv4 地址或主机名（例如 192.168.1.100 或 my-pc.local）。")
    if parsed_port is not None and not (1 <= parsed_port <= 65535):
        raise ValidationError("端口需为 1~65535 的整数。")
    return {"host": host, "scheme": parsed_scheme, "port": parsed_port, "is_ip": addr is not None}


class RecordCreateRequest(BaseModel):
    template_id: str
    title_prefix: str = ""
    document_title: str = ""
    check_date: str | None = None
    prev_record_id: str = ""
    prev_unclosed_ncs: list[dict] = Field(default_factory=list)


async def _read_upload(file: UploadFile, limit: int, label: str) -> bytes:
    """分块读取上传内容，超过上限立即停止，避免先整包读入内存再判断大小。"""
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await file.read(1024 * 1024)
        if not chunk:
            break
        total += len(chunk)
        if total > limit:
            raise ServiceError(f"{label}过大，上限为 {limit // 1024 // 1024}MB。", 413, "file_too_large")
        chunks.append(chunk)
    return b"".join(chunks)


def _unlink_file_quietly(path: Path) -> None:
    try:
        Path(path).unlink(missing_ok=True)
    except OSError:
        pass


def _save_incoming_record(storage: Storage, record_id: str, payload: dict[str, Any], expected_rev: int | None) -> dict:
    """在工作线程内完成整记录覆盖保存（写锁只在线程池里等待，不阻塞事件循环）。"""
    with storage._write_lock:
        existing = storage.get_record(record_id)
        payload["meta"]["created_at"] = existing.get("meta", {}).get("created_at") or payload["meta"].get("created_at")
        record = normalize_record(payload)
        return storage.save_record(record, expected_revision=expected_rev)


def _enrich_template(template: dict) -> dict:
    items = template.get("items", [])
    enriched = dict(template)
    enriched["item_count"] = len(items)
    enriched["sub_count"] = sum(len(it.get("sub_items", [])) for it in items)
    enriched["max_total_score"] = sum(int(it.get("max_score", 0) or 0) for it in items)
    # 第 4 阶段修复 5：旧模板缺少标题元数据时按名称推导，供前端新建任务时实时生成建议标题
    raw_name = str(template.get("name") or "")
    tname = str(template.get("template_name") or "").strip() or normalize_template_name(raw_name, template.get("source_filename", ""))
    ttpl = template.get("title_template")
    if ttpl is None:
        ttpl = "" if is_process_template(tname) else default_title_template(tname)
    enriched["template_name"] = tname
    enriched["title_template"] = str(ttpl or "")
    enriched["revision"] = int(template.get("revision") or 0)
    return enriched


def create_app(data_dir: str | Path | None = None) -> FastAPI:
    storage = Storage(data_dir or config.DATA_DIR)
    app = FastAPI(
        title=APP_NAME,
        description=f"{APP_NAME_CN} · {PHASE}",
        version=APP_VERSION,
        docs_url="/api/docs",
        redoc_url=None,
        openapi_url="/api/openapi.json",
    )
    app.state.storage = storage
    app.state.http_port = HTTP_PORT
    app.state.https_port = HTTPS_PORT
    app.state.https_enabled = False
    app.state.cert_dir = Path(storage.root) / "certs"
    app.state.https_reload_event = None
    # 局域网访问令牌与 Origin/CORS 防跨站保护：仅“回环客户端 + 本地 Host”免令牌；
    # 跨源只允许同主机同源或服务自身 HTTP↔HTTPS 端口，CORS 头由中间件按白名单回显。
    auth_token = get_or_create_token(storage.root)
    app.state.auth_token = auth_token
    build_auth_middleware(app, auth_token)

    # ------------------------------------------------------------------ 异常处理
    @app.exception_handler(ServiceError)
    async def handle_service_error(_: Request, exc: ServiceError):
        return JSONResponse(status_code=exc.status_code, content={"detail": exc.message, "code": exc.code})

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(_: Request, exc: RequestValidationError):
        parts = []
        for err in exc.errors():
            loc = ".".join(str(x) for x in err.get("loc", []))
            parts.append(f"{loc}: {err.get('msg', '参数不合法')}")
        message = "请求参数不完整或不合法" + ("：" + "；".join(parts) if parts else "")
        return JSONResponse(status_code=422, content={"detail": message, "code": "request_validation"})

    @app.exception_handler(StarletteHTTPException)
    async def handle_http_error(_: Request, exc: StarletteHTTPException):
        return JSONResponse(status_code=exc.status_code, content={"detail": str(exc.detail), "code": "http_error"})

    @app.exception_handler(Exception)
    async def handle_unexpected_error(_: Request, exc: Exception):
        # 完整堆栈只打印到本机控制台，响应里不暴露内部路径或第三方库报错
        import traceback

        traceback.print_exc()
        return JSONResponse(status_code=500, content={"detail": "服务器内部错误，请查看本机服务窗口的控制台日志。", "code": "internal_error"})

    # ------------------------------------------------------------------ 静态资源
    class _NoCacheStaticFiles(StaticFiles):
        """静态 JS / CSS 每次加载都要求浏览器重新验证（ETag / Last-Modified）。

        本地工具升级后常出现 index.html 已刷新、个别脚本（如 api.js）仍命中旧缓存，
        导致前端调用新接口时报 “xxx is not a function”。禁止强缓存即可避免。
        """

        async def get_response(self, path: str, scope):
            response = await super().get_response(path, scope)
            if getattr(response, "status_code", 500) < 400:
                response.headers["Cache-Control"] = "no-cache"
            return response

    if STATIC_DIR.is_dir():
        app.mount("/static", _NoCacheStaticFiles(directory=str(STATIC_DIR)), name="static")
    app.mount("/media", StaticFiles(directory=str(storage.images_dir)), name="media")

    @app.get("/", include_in_schema=False)
    async def index_page():
        index = STATIC_DIR / "index.html"
        if not index.is_file():
            return JSONResponse(status_code=500, content={"detail": "前端页面 static/index.html 缺失。"})
        return FileResponse(str(index), media_type="text/html; charset=utf-8", headers={"Cache-Control": "no-cache"})

    # ------------------------------------------------------------------ 手机 PWA 页面与离线入口
    @app.get("/mobile", include_in_schema=False)
    async def mobile_redirect(request: Request):
        # 统一到带斜杠的 /mobile/，保证 Service Worker 作用域 /mobile/ 能控制离线导航
        query = request.url.query
        return RedirectResponse(url="/mobile/" + (f"?{query}" if query else ""), status_code=307)

    @app.get("/mobile/", include_in_schema=False)
    async def mobile_page():
        index = MOBILE_DIR / "index.html"
        if not index.is_file():
            return JSONResponse(status_code=404, content={"detail": "手机端页面 static/mobile/index.html 缺失。"})
        return FileResponse(
            str(index),
            media_type="text/html; charset=utf-8",
            headers={"Cache-Control": "no-cache", "Service-Worker-Allowed": "/mobile/"},
        )

    @app.get("/mobile/sw.js", include_in_schema=False)
    async def mobile_service_worker():
        sw = MOBILE_DIR / "sw.js"
        if not sw.is_file():
            return JSONResponse(status_code=404, content={"detail": "static/mobile/sw.js 缺失。"})
        return FileResponse(
            str(sw),
            media_type="application/javascript; charset=utf-8",
            headers={"Cache-Control": "no-cache", "Service-Worker-Allowed": "/mobile/"},
        )

    @app.get("/mobile/manifest.json", include_in_schema=False)
    async def mobile_manifest():
        manifest = MOBILE_DIR / "manifest.json"
        if not manifest.is_file():
            return JSONResponse(status_code=404, content={"detail": "static/mobile/manifest.json 缺失。"})
        return FileResponse(
            str(manifest),
            media_type="application/manifest+json; charset=utf-8",
            headers={"Cache-Control": "no-cache"},
        )

    # ------------------------------------------------------------------ 系统信息
    @app.get("/api/health", tags=["系统"])
    async def health():
        return {"status": "ok", "app": APP_NAME, "version": APP_VERSION, "phase": PHASE}

    @app.get("/api/system/info", tags=["系统"])
    async def system_info():
        return {
            "app": APP_NAME,
            "app_cn": APP_NAME_CN,
            "version": APP_VERSION,
            "phase": PHASE,
            "schema_version": SCHEMA_VERSION,
            "data_dir": str(storage.root),
            "word_template_exists": WORD_TEMPLATE_PATH.is_file(),
            "pdf_strategy": "Windows 下优先调用本机 Word（独立实例 COM 转换），未安装或失败时自动回退内置排版引擎",
            "counts": {
                "templates": storage.count_templates(),
                "records": storage.count_records(),
            },
            "http_port": getattr(app.state, "http_port", HTTP_PORT),
            "https_port": getattr(app.state, "https_port", HTTPS_PORT),
            "https_enabled": bool(getattr(app.state, "https_enabled", False)),
            "lan_ips": get_lan_ips(),
            "mobile_path": "/mobile",
        }

    # ------------------------------------------------------------------ 检查表模板
    @app.get("/api/templates", tags=["检查表模板"])
    async def list_templates():
        return [_enrich_template(t) for t in storage.list_templates()]

    @app.post("/api/templates/parse", tags=["检查表模板"])
    async def parse_template(file: UploadFile = File(...)):
        data = await _read_upload(file, MAX_TEMPLATE_UPLOAD, "检查表文件")
        result = await run_in_threadpool(parse_template_file, file.filename or "checklist", data)
        result["default_max_score"] = result.get("default_max_score", 5)
        return result

    @app.post("/api/templates", tags=["检查表模板"])
    async def save_new_template(payload: dict[str, Any] = Body(...)):
        template_id = str(payload.get("template_id") or "").strip() or storage.new_template_id()
        existing = None
        try:
            existing = storage.get_template(template_id)
        except (NotFoundError, ValidationError):
            existing = None
        if existing:
            payload["created_at"] = existing.get("created_at")
        expected_rev = None
        if existing and payload.get("revision") not in (None, ""):
            try:
                expected_rev = int(payload.get("revision"))
            except (TypeError, ValueError) as exc:
                raise ValidationError("模板 revision 格式不正确。") from exc
        template = normalize_template(payload, template_id)
        saved = storage.save_template(template, expected_revision=expected_rev)
        return _enrich_template(saved)

    @app.get("/api/templates/{template_id}", tags=["检查表模板"])
    async def get_template(template_id: str):
        return _enrich_template(storage.get_template(template_id))

    @app.put("/api/templates/{template_id}", tags=["检查表模板"])
    async def update_template(template_id: str, payload: dict[str, Any] = Body(...)):
        existing = storage.get_template(template_id)
        expected_rev = None
        if payload.get("revision") not in (None, ""):
            try:
                expected_rev = int(payload.get("revision"))
            except (TypeError, ValueError) as exc:
                raise ValidationError("模板 revision 格式不正确。") from exc
        payload["template_id"] = template_id
        payload["created_at"] = existing.get("created_at")
        template = normalize_template(payload, template_id)
        saved = storage.save_template(template, expected_revision=expected_rev)
        return _enrich_template(saved)

    @app.delete("/api/templates/{template_id}", tags=["检查表模板"])
    async def delete_template(template_id: str):
        storage.delete_template(template_id)
        return {"ok": True}

    # ------------------------------------------------------------------ 检查记录
    @app.get("/api/records", tags=["检查记录"])
    async def list_records():
        records = storage.list_record_summaries()
        return {"records": records, "total": len(records)}

    @app.get("/api/records/next-id", tags=["检查记录"])
    async def next_record_id(year: int | None = None):
        return {"record_id": storage.next_record_id(year)}

    @app.post("/api/records", tags=["检查记录"])
    def create_record(req: RecordCreateRequest):
        template = storage.get_template(req.template_id)
        check_date = (req.check_date or "").strip()
        if check_date and not DATE_PATTERN.match(check_date):
            raise ValidationError("检查日期格式应为 YYYY-MM-DD。")
        year = int(check_date[:4]) if check_date else None
        with storage._write_lock:
            record_id = storage.next_record_id(year)
            record = create_record_from_template(
                template,
                record_id=record_id,
                title_prefix=req.title_prefix,
                check_date=check_date or None,
                prev_record_id=req.prev_record_id or "",
                prev_unclosed_ncs=req.prev_unclosed_ncs or [],
                document_title=req.document_title or "",
            )
            return storage.save_record(record)

    @app.post("/api/records/import", tags=["检查记录"])
    async def import_record(file: UploadFile = File(...), overwrite: bool = Form(False)):
        data = await _read_upload(file, MAX_ARCHIVE_UPLOAD, "归档文件")
        return await run_in_threadpool(import_archive_bytes, data, file.filename or "archive.json", storage, overwrite)

    @app.post("/api/records/parse-archive", tags=["检查记录"])
    async def parse_archive(file: UploadFile = File(...)):
        data = await _read_upload(file, MAX_ARCHIVE_UPLOAD, "上期归档文件")
        return await run_in_threadpool(parse_archive_preview, data, file.filename or "archive.json")

    @app.get("/api/records/{record_id}", tags=["检查记录"])
    async def get_record(record_id: str):
        return storage.get_record(record_id)

    @app.put("/api/records/{record_id}", tags=["检查记录"])
    async def update_record(record_id: str, payload: dict[str, Any] = Body(...)):
        if not isinstance(payload.get("meta"), dict):
            raise ValidationError("检查记录缺少 meta 基本信息。")
        incoming_id = str(payload["meta"].get("record_id") or "").strip()
        if incoming_id and incoming_id != record_id:
            raise ValidationError("不允许修改记录编号。")
        raw_rev = payload["meta"].get("revision")
        expected_rev = None
        if raw_rev is not None and raw_rev != "":
            try:
                expected_rev = int(raw_rev)
            except (TypeError, ValueError) as exc:
                raise ValidationError("meta.revision 格式不正确。") from exc
        payload["meta"]["record_id"] = record_id
        return await run_in_threadpool(_save_incoming_record, storage, record_id, payload, expected_rev)

    @app.delete("/api/records/{record_id}", tags=["检查记录"])
    async def delete_record(record_id: str):
        storage.delete_record(record_id)
        return {"ok": True}

    @app.post("/api/records/{record_id}/photos", tags=["检查记录"])
    async def upload_photo(record_id: str, file: UploadFile = File(...), kind: str = Query("before")):
        storage.get_record(record_id)  # 校验记录存在
        if kind not in ("before", "after", "item"):
            raise ValidationError("照片类型 kind 只能是 before、after 或 item（检查项照片）。")
        data = await _read_upload(file, MAX_PHOTO_UPLOAD, "照片")
        photo = storage.save_image(record_id, data, filename=file.filename or "photo.jpg")
        return {"photo": photo, "kind": kind}

    # ------------------------------------------------------------------ 导出（同步 def 由 FastAPI 放入线程池，避免 Word COM / 排版阻塞事件循环）
    @app.get("/api/records/{record_id}/export/json", tags=["导出"])
    def export_record_json(record_id: str):
        record = storage.get_record(record_id)
        content = export_json_bytes(record, storage)
        return Response(
            content=content,
            media_type="application/json; charset=utf-8",
            headers={
                "Content-Disposition": content_disposition(f"{record_id}.json", f"{record_id}.json"),
                "X-SiteAudit-Format": "json",
            },
        )

    @app.get("/api/records/{record_id}/export/xml", tags=["导出"])
    def export_record_xml(record_id: str):
        record = storage.get_record(record_id)
        content = export_xml_bytes(record, storage)
        return Response(
            content=content,
            media_type="application/xml; charset=utf-8",
            headers={
                "Content-Disposition": content_disposition(f"{record_id}.xml", f"{record_id}.xml"),
                "X-SiteAudit-Format": "xml",
            },
        )

    @app.get("/api/records/{record_id}/export/docx", tags=["导出"])
    def export_record_docx(record_id: str):
        record = storage.get_record(record_id)
        outdir = storage.export_dir_for(record_id)
        outpath = outdir / f"{record_id}_check_record_{uuid.uuid4().hex[:10]}.docx"
        render_docx(record, storage, outpath)
        filename = f"{record_id}_检查记录.docx"
        return FileResponse(
            str(outpath),
            media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            headers={"Content-Disposition": content_disposition(filename, f"{record_id}.docx")},
            background=BackgroundTask(_unlink_file_quietly, outpath),
        )

    @app.get("/api/records/{record_id}/export/pdf", tags=["导出"])
    def export_record_pdf(record_id: str, engine: str = Query("auto")):
        record = storage.get_record(record_id)
        outdir = storage.export_dir_for(record_id)
        pdf_path, used_engine = export_pdf(record, storage, outdir, engine=engine)
        filename = f"{record_id}_检查记录.pdf"
        return FileResponse(
            str(pdf_path),
            media_type="application/pdf",
            headers={
                "Content-Disposition": content_disposition(filename, f"{record_id}.pdf"),
                "X-PDF-Engine": used_engine,
            },
            background=BackgroundTask(_unlink_file_quietly, pdf_path),
        )

    # ------------------------------------------------------------------ 手机端联动（第 2 阶段）
    @app.get("/api/mobile/link/{record_id}", tags=["手机端"])
    def mobile_link(
        record_id: str,
        request: Request,
        ip: str | None = None,
        scheme: str | None = None,
        protocol: str | None = None,
        port: int | None = None,
        host: str | None = None,
    ):
        """动态生成手机扫码入口。

        - 默认：每次调用都重新探测当前活跃网卡与实际监听端口，自动选最优地址；
        - ?ip=&scheme=&port= 可在已探测到的网卡/协议间切换（兼容旧调用）；
        - ?host=&scheme=&port= 可手动指定任意 IP / 主机名 / 端口 / 协议实时生成链接。
        """
        storage.get_record(record_id)
        interfaces = get_network_interfaces()
        # 可选的固定主机偏好（环境变量 SITE_AUDIT_MOBILE_HOST > data/mobile_host.txt）。
        # 只有当该地址仍是当前网络里真实在线的网卡地址时才优先；换 Wi-Fi / 热点后遗留的旧 IP
        # 一律忽略并回退到实时探测结果，避免二维码被过期地址“写死”。
        override = os.environ.get("SITE_AUDIT_MOBILE_HOST", "").strip()
        if not override:
            try:
                override = (Path(storage.root) / "mobile_host.txt").read_text(encoding="utf-8").splitlines()[0].strip()
            except Exception:
                override = ""
        override = re.sub(r"^https?://", "", override).split("/")[0].strip().strip("[]")
        if override.count(":") == 1:
            override = override.split(":", 1)[0].strip()
        ignored_override = ""
        if override:
            hit = next((item for item in interfaces if item["ip"] == override), None)
            if hit:
                interfaces = [hit] + [item for item in interfaces if item["ip"] != override]
            else:
                ignored_override = override
        lan_ok = bool(interfaces)
        if not interfaces:
            interfaces = [
                {
                    "ip": "127.0.0.1",
                    "name": "本机回环（未检测到局域网）",
                    "kind": "loopback",
                    "is_virtual": True,
                    "is_up": True,
                    "is_default_route": False,
                    "speed_mbps": 0,
                    "label": "本机回环 · 127.0.0.1",
                }
            ]

        # 读取当前 FastAPI 实际监听端口：双端口启动器写入 app.state；uvicorn 单端口 CLI 以请求实际端口为准
        state_http = int(getattr(app.state, "http_port", HTTP_PORT))
        state_https = int(getattr(app.state, "https_port", HTTPS_PORT))
        https_available = bool(getattr(app.state, "https_enabled", False))
        req_scheme = (getattr(request.url, "scheme", "") or "http").lower()
        req_port = request.url.port
        if req_scheme == "https":
            https_available = True  # 当前请求本身即通过 HTTPS 到达
            if req_port:
                state_https = int(req_port)
        elif req_port:
            state_http = int(req_port)
        http_port = int(state_http)
        https_port = int(state_https)

        # 判断实际监听范围：若服务只绑定 127.0.0.1（例如用 uvicorn --host 127.0.0.1 启动），
        # 任何局域网 IP 都不可达，必须明确提示改用 start.bat，而不是继续展示一个打不开的二维码。
        http_scope = _cached_bind_scope(http_port)
        https_scope = _cached_bind_scope(https_port) if https_available else "unknown"
        http_lan_ok = http_scope != "loopback"
        https_lan_ok = bool(https_available) and https_scope != "loopback"
        loopback_only = not http_lan_ok and not https_lan_ok
        https_available = https_available and https_lan_ok

        protocols: list[dict[str, Any]] = []
        if https_lan_ok:
            protocols.append({"scheme": "https", "port": https_port, "label": f"HTTPS :{https_port}（推荐 · 可离线缓存）", "recommended": True})
        if http_lan_ok:
            protocols.append({"scheme": "http", "port": http_port, "label": f"HTTP :{http_port}（备用 · 无需信任证书）", "recommended": not https_lan_ok})
        if not protocols:
            # 仅本机回环监听：保留占位协议避免后续索引报错；前端依据 loopback_only 显示修复指引
            protocols.append({"scheme": "http", "port": http_port, "label": f"HTTP :{http_port}", "recommended": True})

        req_scheme_wanted = (scheme or protocol or "").strip().lower()
        req_port_wanted = int(port) if isinstance(port, int) and 1 <= int(port) <= 65535 else None
        manual_info = _normalize_manual_host(host) if (host or "").strip() else None
        if manual_info is not None and port is not None and req_port_wanted is None:
            raise ValidationError("端口需为 1~65535 的整数。")
        # 旧调用 ?port= 会改写候选协议端口；手动模式只改手动候选，不影响自动探测出的网卡列表
        if req_port_wanted and manual_info is None:
            for proto in protocols:
                if not req_scheme_wanted or proto["scheme"] == req_scheme_wanted:
                    proto["port"] = req_port_wanted
                    proto["label"] = f"{proto['scheme'].upper()} :{req_port_wanted}" + ("（推荐 · 可离线缓存）" if proto["scheme"] == "https" else "（备用 · 无需信任证书）")

        mobile_path = f"/mobile/?task={quote(record_id)}"
        ip_list = [item["ip"] for item in interfaces]
        recommended_proto = next((p for p in protocols if p["recommended"]), protocols[0])

        def _build_url(iface_ip: str, proto: dict) -> str:
            return f"{proto['scheme']}://{iface_ip}:{proto['port']}{mobile_path}"

        choices: list[dict[str, Any]] = []
        for iface in interfaces:
            for proto in protocols:
                is_default = iface is interfaces[0] and proto is recommended_proto
                choices.append(
                    {
                        "key": f"{iface['ip']}|{proto['scheme']}|{proto['port']}",
                        "ip": iface["ip"],
                        "iface_name": iface["name"],
                        "iface_label": iface["label"],
                        "kind": iface.get("kind", "other"),
                        "is_virtual": bool(iface.get("is_virtual")),
                        "is_manual": False,
                        "scheme": proto["scheme"],
                        "port": proto["port"],
                        "url": _build_url(iface["ip"], proto),
                        "label": f"{iface['label']} → {proto['scheme'].upper()} :{proto['port']}" + ("（推荐）" if is_default else ""),
                        "recommended": is_default,
                        "ca_url": f"https://{iface['ip']}:{https_port}/api/mobile/ca.crt" if https_available else "",
                        "ca_http_url": f"http://{iface['ip']}:{http_port}/api/mobile/ca.crt",
                    }
                )

        # 手动创建：按用户填写的 IP/主机名 + 协议 + 端口实时生成候选并置顶选中，不写入任何配置文件
        manual_entry: dict[str, Any] | None = None
        manual_notes: list[str] = []
        if manual_info is not None:
            m_host = manual_info["host"]
            m_scheme = req_scheme_wanted if req_scheme_wanted in ("http", "https") else (manual_info["scheme"] or ("https" if https_available else "http"))
            if m_scheme == "https" and not https_available:
                m_scheme = "http"
                manual_notes.append("当前服务未启用 HTTPS，手动地址已改用 HTTP。")
            m_port = req_port_wanted or manual_info["port"] or (https_port if m_scheme == "https" else http_port)
            manual_entry = {
                "key": f"manual|{m_host}|{m_scheme}|{m_port}",
                "ip": m_host,
                "iface_name": "手动指定",
                "iface_label": f"手动指定 · {m_host}",
                "kind": "manual",
                "is_virtual": False,
                "is_manual": True,
                "scheme": m_scheme,
                "port": m_port,
                "url": f"{m_scheme}://{m_host}:{m_port}{mobile_path}",
                "label": f"手动指定 · {m_host} → {m_scheme.upper()} :{m_port}",
                "recommended": False,
                "ca_url": f"https://{m_host}:{https_port}/api/mobile/ca.crt" if https_available else "",
                "ca_http_url": f"http://{m_host}:{http_port}/api/mobile/ca.crt",
            }
            choices = [manual_entry] + choices

        # 选择接口：手动 host 优先；否则查询参数 ip（仅接受探测列表中的 IP）；否则最优接口
        if manual_entry is not None:
            selected_choice = manual_entry
            selected_iface = {
                "ip": manual_entry["ip"],
                "name": "手动指定",
                "kind": "manual",
                "is_virtual": False,
                "is_up": True,
                "is_default_route": False,
                "speed_mbps": 0,
                "label": manual_entry["iface_label"],
            }
        else:
            selected_ip = (ip or "").strip()
            if selected_ip not in ip_list:
                selected_ip = ip_list[0]
            selected_scheme = req_scheme_wanted if req_scheme_wanted in ("http", "https") else recommended_proto["scheme"]
            proto_match = next((p for p in protocols if p["scheme"] == selected_scheme), None)
            if proto_match is None:
                proto_match = recommended_proto
            selected_choice = next(
                (c for c in choices if c["ip"] == selected_ip and c["scheme"] == proto_match["scheme"] and c["port"] == proto_match["port"]),
                choices[0],
            )
            selected_iface = next((item for item in interfaces if item["ip"] == selected_choice["ip"]), interfaces[0])
        sel_ip, sel_port, sel_scheme = selected_choice["ip"], selected_choice["port"], selected_choice["scheme"]
        https_url = f"https://{sel_ip}:{https_port}{mobile_path}"
        http_url = f"http://{sel_ip}:{http_port}{mobile_path}"

        warnings: list[str] = []
        if loopback_only:
            warnings.append("当前服务只监听本机 127.0.0.1，手机无法访问。请关闭当前启动窗口，双击项目目录下的 start.bat 重新启动（自动监听 0.0.0.0）；或改用「离线任务文件」发给检查员。")
        if ignored_override:
            warnings.append(f"已忽略过期的固定地址 {ignored_override}（当前网络未检测到该地址），已自动使用当前探测到的最优地址。")
        if not lan_ok and manual_entry is None:
            warnings.append("未检测到局域网 IP，请先连接 Wi-Fi 或开启笔记本移动热点后重试。")
        elif manual_entry is None and selected_iface.get("is_virtual"):
            warnings.append("当前选择的是虚拟网卡 / 回环 IP，手机可能无法访问；建议改选活跃的 WLAN、移动热点或局域网以太网 IP。")
        if manual_entry is not None:
            warnings.extend(manual_notes)
            if sel_ip in ("127.0.0.1", "localhost") or sel_ip.startswith("127."):
                warnings.append("手动地址为本机回环地址，手机无法访问；请填写手机能访问到的电脑局域网 IP 或主机名。")
            elif sel_ip not in ip_list:
                warnings.append(f"手动地址 {sel_ip} 不在当前检测到的网卡列表中，请确认手机与电脑网络互通且该地址可访问。")
        if not https_available:
            warnings.append("当前服务未启用 HTTPS 端口，仅可使用 HTTP（浏览器可能无法注册离线缓存，首次断网后请勿关闭页面）。")

        # 让运行中的 HTTPS 证书 SAN 立即覆盖当前网络地址 / 手动指定主机（CA 不变，仅重签服务器证书）
        cert_warning = ""
        if https_available:
            want_extra_cert = manual_entry is not None and sel_scheme == "https" and manual_info is not None
            extra_ips = [sel_ip] if want_extra_cert and manual_info.get("is_ip") else []
            extra_dns = [sel_ip] if want_extra_cert and not manual_info.get("is_ip") else []
            try:
                cert_dir = Path(getattr(app.state, "cert_dir", None) or (Path(storage.root) / "certs"))
                ensure_cert(cert_dir, extra_ips=extra_ips, extra_dns=extra_dns)
                reload_event = getattr(app.state, "https_reload_event", None)
                if reload_event is not None:
                    reload_event.set()  # 通知 start.bat / run_server.py 的 HTTPS 服务热加载新证书
            except Exception as exc:  # 证书刷新失败不阻塞生成链接，但明确提示
                cert_warning = f"HTTPS 证书刷新失败：{exc}。如手机提示证书错误，请改用 HTTP 或重启服务。"
                warnings.append(cert_warning)

        payload = {
            "record_id": record_id,
            "loopback_only": loopback_only,
            "bind_scope": {"http": http_scope, "https": https_scope},
            "lan_ip": sel_ip,
            "lan_ips": ip_list,
            "interfaces": interfaces,
            "lan_ok": lan_ok,
            "https_enabled": https_available,
            "https_port": https_port,
            "http_port": http_port,
            "scheme": sel_scheme,
            "port": sel_port,
            "protocols": protocols,
            "choices": choices,
            "selected_key": selected_choice["key"],
            "recommended_key": next((c["key"] for c in choices if c.get("recommended")), choices[0]["key"]),
            "selected_iface": selected_iface,
            "is_manual": manual_entry is not None,
            "ignored_override": ignored_override,
            "cert_warning": cert_warning,
            "detected_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "https_url": https_url,
            "http_url": http_url,
            "url": selected_choice["url"],
            "token": auth_token,
            "mobile_path": mobile_path,
            "ca_url": f"https://{sel_ip}:{https_port}/api/mobile/ca.crt" if https_available else "",
            "ca_http_url": f"http://{sel_ip}:{http_port}/api/mobile/ca.crt",
            "warning": " ".join(warnings),
        }
        # 链接随网络环境实时变化，禁止浏览器/代理缓存旧地址
        return JSONResponse(content=payload, headers={"Cache-Control": "no-store, no-cache, must-revalidate", "Pragma": "no-cache"})

    @app.get("/api/mobile/ca.crt", tags=["手机端"])
    async def mobile_ca_cert():
        ca_path = Path(storage.root) / "certs" / "ca.crt"
        if not ca_path.is_file():
            try:
                ensure_cert(Path(storage.root) / "certs")
            except Exception as exc:
                raise ServiceError(f"生成本地 CA 证书失败：{exc}", 500, "cert_failed") from exc
        if not ca_path.is_file():
            raise NotFoundError("本地 CA 证书尚未生成。")
        return FileResponse(
            str(ca_path),
            media_type="application/x-x509-ca-cert",
            headers={"Content-Disposition": content_disposition("siteaudit-local-ca.crt", "siteaudit-local-ca.crt")},
        )

    @app.get("/api/mobile/task/{record_id}", tags=["手机端"])
    async def mobile_get_task(record_id: str):
        record = storage.get_record(record_id)
        # 附带签名基线指纹（仅下发，不落盘）：手机回传时据此判断签名是否被检查员重写
        return JSONResponse(content=with_signature_baseline(record), headers={"Cache-Control": "no-store"})

    # 以下接口内部有阻塞调用（netsh 命令、PS 图片压缩、psutil 连接扫描），用普通 def 让 FastAPI 放到工作线程执行，
    # 避免卡住事件循环拖慢其他请求（如弹窗打开时每 3 秒一次的手机链接轮询）。
    @app.get("/api/mobile/wifi_info", tags=["手机端"])
    def mobile_wifi_info():
        """读取当前 Windows 已连接 Wi-Fi 的名称 / 加密方式（只读，不返回密码），用于预填 Wi-Fi 连接二维码。"""
        return JSONResponse(content=get_current_wifi_info(), headers={"Cache-Control": "no-store"})

    @app.get("/api/mobile/offline_task/{record_id}", tags=["手机端"])
    def mobile_offline_task(record_id: str):
        """导出 100% 自包含的离线检查任务 HTML（微信发送给不在电脑身边的检查员）。

        检查员离线完成后导出 *_offline_return.json 回传，由
        POST /api/mobile/sync_upload（.json）合并进原记录。
        """
        record = storage.get_record(record_id)
        html = render_offline_task_html(record, storage)
        filename = offline_task_filename(record_id)
        return Response(
            content=html.encode("utf-8"),
            media_type="text/html; charset=utf-8",
            headers={
                "Content-Disposition": content_disposition(filename, f"{record_id}_offline_task.html"),
                "Cache-Control": "no-store",
                "X-SiteAudit-Format": "offline-task-html",
            },
        )

    async def _collect_form_images(images: list[UploadFile] | None) -> list[tuple[str, bytes]]:
        uploads = images or []
        if len(uploads) > 200:
            raise ServiceError("单次回传照片数量过多（上限 200 张）。", 413, "too_many_images")
        result: list[tuple[str, bytes]] = []
        total = 0
        for upload in uploads:
            data = await _read_upload(upload, MAX_PHOTO_UPLOAD, "照片")
            total += len(data)
            if total > MAX_MOBILE_UPLOAD:
                raise ServiceError(
                    f"单次回传照片总大小过大，上限为 {MAX_MOBILE_UPLOAD // 1024 // 1024}MB。",
                    413,
                    "files_too_large",
                )
            result.append((upload.filename or "photo.jpg", data))
        return result

    @app.post("/api/mobile/sync_upload", tags=["手机端"])
    async def mobile_sync_upload(
        file: UploadFile | None = File(None),
        record: str | None = Form(None),
        images: list[UploadFile] | None = File(None),
    ):
        """接收手机端 .zip 数据包或 JSON+图片表单，更新本机 data/ 档案。"""
        if file is not None and (file.filename or "").strip():
            data = await _read_upload(file, MAX_MOBILE_UPLOAD, "手机数据包")
            fname = (file.filename or "").lower()
            if fname.endswith(".zip"):
                rec, action = await run_in_threadpool(sync_mobile_zip, data, storage)
            elif fname.endswith(".json"):
                img_list = await _collect_form_images(images)
                rec, action = await run_in_threadpool(sync_mobile_form, data, img_list, storage)
            else:
                raise ValidationError("仅支持 .zip 数据包，或 .json 记录配合 images 图片表单。")
        elif record is not None and record.strip():
            img_list = await _collect_form_images(images)
            rec, action = await run_in_threadpool(sync_mobile_form, record, img_list, storage)
        else:
            raise ValidationError("请上传 .zip 数据包，或提交 record（JSON 字符串）与 images 图片。")
        return sync_result_payload(rec, action)

    # ------------------------------------------------------------------ 本地离线 AI（第 3 阶段）
    # 仅访问本机 RapidOCR 与本机 Ollama（回环地址），接口说明见 services/ai_routes.py
    app.include_router(build_ai_router(storage))

    # ------------------------------------------------------------------ 整改闭环（第 4 阶段）
    # 单文件整改 HTML 生成 + 多回执智能合并，接口说明见 services/rectify_routes.py
    app.include_router(build_rectify_router(storage))

    return app


app = create_app()


if __name__ == "__main__":
    from services.server_runner import run_dual_server

    run_dual_server()
