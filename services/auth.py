# -*- coding: utf-8 -*-
"""局域网访问令牌与同源/本地源校验。

威胁模型：服务默认监听 0.0.0.0，局域网（Wi-Fi / 蒲公英组网）内其他设备不可信，
同时本机浏览器可能访问到外部网页（Origin 为外网域名），需防止跨站调用本地写接口。

规则：
- 静态页面、PWA 离线壳与 CA 公钥证书下载保持公开，保证手机能先装证书再扫码；
- /api/*（除 /api/health 与 CA 证书）和 /media/*：回环客户端免令牌；非回环客户端必须携带
  `X-SiteAudit-Token` 请求头或 `?token=` 查询参数；
- 浏览器若带 Origin 头，Origin 必须是本机回环 / 私有网段 / .local 或与 Host 同源，
  外部网页来源一律 403，防止外网网页借本机回环身份发起 CSRF 覆盖数据。
"""
from __future__ import annotations

import ipaddress
import os
import secrets
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import Request
from fastapi.responses import JSONResponse

TOKEN_HEADER = "x-siteaudit-token"
PUBLIC_API_PATHS = ("/api/health", "/api/mobile/ca.crt")


def is_loopback_host(host: str) -> bool:
    text = str(host or "").strip().strip("[]").lower()
    if text in ("localhost", "testclient", ""):
        # testclient 是 Starlette TestClient 的合成客户端标识（仅测试场景）
        return True
    try:
        return ipaddress.ip_address(text).is_loopback
    except ValueError:
        return False


def is_local_origin_host(host: str) -> bool:
    text = str(host or "").strip().strip("[]").lower()
    if text in ("localhost",) or text.endswith(".local"):
        return True
    try:
        addr = ipaddress.ip_address(text)
    except ValueError:
        return False
    return addr.is_loopback or addr.is_private or addr.is_link_local


def get_or_create_token(data_dir: Path | str) -> str:
    """优先取环境变量 SITE_AUDIT_TOKEN；否则生成并持久化到 <data_dir>/auth_token.txt。"""
    env_token = os.environ.get("SITE_AUDIT_TOKEN", "").strip()
    if env_token:
        return env_token
    root = Path(data_dir)
    token_path = root / "auth_token.txt"
    root.mkdir(parents=True, exist_ok=True)
    try:
        if token_path.is_file():
            existing = token_path.read_text(encoding="utf-8").strip()
            if len(existing) >= 16:
                return existing
    except OSError:
        pass
    token = secrets.token_urlsafe(24)
    tmp = token_path.with_suffix(".tmp")
    tmp.write_text(token + "\n", encoding="utf-8")
    os.replace(tmp, token_path)
    try:
        os.chmod(token_path, 0o600)
    except OSError:
        pass
    return token


def build_auth_middleware(app, token: str):
    """注册 HTTP 中间件：校验 Origin（防外网 CSRF）+ 非回环客户端令牌。"""

    @app.middleware("http")
    async def _auth_middleware(request: Request, call_next):
        path = request.url.path
        origin = request.headers.get("origin") or ""
        if origin:
            parsed_origin = urlsplit(origin)
            req_host = (request.headers.get("host") or "").split(":")[0].lower()
            origin_host = (parsed_origin.hostname or "").lower()
            if (
                parsed_origin.scheme not in ("http", "https")
                or not origin_host
                or (origin_host != req_host and not is_local_origin_host(origin_host))
            ):
                return JSONResponse(
                    status_code=403,
                    content={"detail": "禁止来自外部网页来源的跨站请求访问本机检查系统。", "code": "origin_forbidden"},
                )

        is_api_or_media = path.startswith("/api/") or path.startswith("/media/")
        if is_api_or_media and path not in PUBLIC_API_PATHS:
            client_host = request.client.host if request.client else ""
            if not is_loopback_host(client_host):
                supplied = request.headers.get(TOKEN_HEADER) or request.query_params.get("token") or ""
                if not supplied or not secrets.compare_digest(str(supplied), str(token)):
                    return JSONResponse(
                        status_code=401,
                        content={
                            "detail": "需要局域网访问令牌。请扫描 PC 端最新的手机二维码，或在请求头 X-SiteAudit-Token 中携带令牌。",
                            "code": "unauthorized",
                        },
                    )
        return await call_next(request)
