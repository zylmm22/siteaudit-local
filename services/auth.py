# -*- coding: utf-8 -*-
"""局域网访问令牌与同源/本地源校验。

威胁模型：服务默认监听 0.0.0.0，局域网（Wi-Fi / 蒲公英组网）内其他设备不可信，
同时本机浏览器可能访问到外部网页（Origin 为外网域名），需防止跨站调用本地写接口。

规则：
- 静态页面、PWA 离线壳与 CA 公钥证书下载保持公开，保证手机能先装证书再扫码；
- /api/*（除 /api/health 与 CA 证书）和 /media/*：只有“回环客户端 + 可验证的本地 Host”
  （localhost 或回环/私网 IP 字面量）才免令牌；非回环客户端，或 Host 为自定义域名
  （DNS Rebinding 公网域名、可被伪造的 .local、单标签主机名等）时，必须携带
  `X-SiteAudit-Token` 请求头或 `?token=` 查询参数；
- 浏览器若带 Origin 头：只允许与请求 Host 同源的来源，或同一本地主机的 HTTP/HTTPS
  服务端口之间跨端口访问；其他来源一律 403。CORS 头只对通过该校验的来源回显，不再
  信任任意私网来源。
"""
from __future__ import annotations

import ipaddress
import os
import secrets
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import Request
from fastapi.responses import JSONResponse, Response

import config

TOKEN_HEADER = "x-siteaudit-token"
PUBLIC_API_PATHS = ("/api/health", "/api/mobile/ca.crt")
CORS_METHODS = ("GET", "POST", "OPTIONS")


def is_loopback_host(host: str) -> bool:
    text = str(host or "").strip().strip("[]").lower()
    if text == "testclient":
        # testclient 是 Starlette TestClient 的合成客户端标识（仅测试场景）
        return True
    if not text:
        return False
    try:
        return ipaddress.ip_address(text).is_loopback
    except ValueError:
        return False


def is_local_hostname(host: str) -> bool:
    """Host 是否可安全获得回环免令牌待遇。

    只接受 localhost / *.localhost、回环/私网/链路本地 IP 字面量，以及 Starlette
    TestClient 的合成主机名。*.local（mDNS 可被局域网设备伪造）、单标签主机名与
    任意公网 FQDN 都不再自动免令牌：通过自定义主机名访问时仍可使用二维码/配置中的
    访问令牌，但 DNS Rebinding 或 mDNS 欺骗无法仅凭 Host 获得本机信任。
    """
    text = str(host or "").strip().strip("[]").rstrip(".").lower()
    if not text:
        return False
    if text in ("testserver", "testclient"):
        return True
    if text == "localhost" or text.endswith(".localhost"):
        return True
    try:
        addr = ipaddress.ip_address(text)
        return bool(addr.is_loopback or addr.is_private or addr.is_link_local)
    except ValueError:
        return False


def _split_host_header(value: str) -> tuple[str, int | None]:
    """解析 Host 头为 (hostname, port)，兼容 IPv6 字面量。"""
    text = str(value or "").strip()
    if not text:
        return "", None
    port: int | None = None
    if text.startswith("["):
        end = text.find("]")
        if end < 0:
            return "", None
        host = text[1:end]
        rest = text[end + 1 :]
        if rest.startswith(":") and rest[1:].isdigit():
            port = int(rest[1:])
    elif text.count(":") == 1:
        host, port_text = text.rsplit(":", 1)
        if port_text.isdigit():
            port = int(port_text)
        else:
            host = text
    else:
        host = text
    return host.strip().strip("[]").rstrip(".").lower(), port


def _default_port(scheme: str) -> int:
    return 443 if scheme == "https" else 80


def _service_ports(app) -> set[int]:
    ports: set[int] = set()
    for value in (
        getattr(getattr(app, "state", None), "http_port", None),
        getattr(getattr(app, "state", None), "https_port", None),
        config.HTTP_PORT,
        config.HTTPS_PORT,
    ):
        try:
            port = int(value)
        except (TypeError, ValueError):
            continue
        if 1 <= port <= 65535:
            ports.add(port)
    return ports


def _origin_allowed(origin: str, req_scheme: str, req_host: str, req_port: int | None, service_ports: set[int]) -> bool:
    try:
        parsed = urlsplit(origin)
        origin_scheme = (parsed.scheme or "").lower()
        origin_host = (parsed.hostname or "").lower().rstrip(".")
        origin_port_raw = parsed.port
    except ValueError:
        return False
    if origin_scheme not in ("http", "https") or not origin_host or not req_host:
        return False
    origin_port = origin_port_raw or _default_port(origin_scheme)
    request_port = req_port or _default_port(req_scheme)
    if origin_host != req_host:
        return False
    if origin_scheme == req_scheme and origin_port == request_port:
        return True
    # 同一主机 HTTP↔HTTPS 跨端口（例如 HTTP 页面调用 HTTPS 接口）：只允许服务自身端口。
    return origin_port in service_ports and request_port in service_ports


def _cors_headers(origin: str) -> dict[str, str]:
    return {"Access-Control-Allow-Origin": origin, "Vary": "Origin"}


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
    """注册 HTTP 中间件：校验 Origin/CORS + 非本地来源令牌。"""

    @app.middleware("http")
    async def _auth_middleware(request: Request, call_next):
        path = request.url.path
        origin = (request.headers.get("origin") or "").strip()
        req_scheme = (getattr(request.url, "scheme", "") or "http").lower()
        req_host, req_port = _split_host_header(request.headers.get("host") or "")
        origin_allowed = False

        if origin:
            if not _origin_allowed(origin, req_scheme, req_host, req_port, _service_ports(app)):
                return JSONResponse(
                    status_code=403,
                    content={"detail": "禁止来自外部或未受信任来源的跨站请求访问本机检查系统。", "code": "origin_forbidden"},
                )
            origin_allowed = True

        # 预检请求不带自定义令牌头：仅在 Origin 已通过校验时返回允许的跨端口 CORS 头。
        if request.method == "OPTIONS" and origin_allowed and request.headers.get("access-control-request-method"):
            requested_method = request.headers.get("access-control-request-method", "").upper()
            if requested_method not in CORS_METHODS:
                return JSONResponse(
                    status_code=403,
                    content={"detail": "不支持的跨源请求方法。", "code": "cors_method_forbidden"},
                    headers=_cors_headers(origin),
                )
            requested_headers = request.headers.get("access-control-request-headers") or "Content-Type, X-SiteAudit-Token"
            headers = _cors_headers(origin)
            headers.update(
                {
                    "Access-Control-Allow-Methods": ", ".join(CORS_METHODS),
                    "Access-Control-Allow-Headers": requested_headers,
                    "Access-Control-Max-Age": "600",
                }
            )
            return Response(status_code=204, headers=headers)

        is_api_or_media = path.startswith("/api/") or path.startswith("/media/")
        if is_api_or_media and path not in PUBLIC_API_PATHS:
            client_host = request.client.host if request.client else ""
            # 只有回环客户端 + 本地 Host 才免令牌；DNS Rebinding（Host 为公网域名）仍需令牌。
            trusted_loopback = is_loopback_host(client_host) and is_local_hostname(req_host)
            if not trusted_loopback:
                supplied = request.headers.get(TOKEN_HEADER) or request.query_params.get("token") or ""
                if not supplied or not secrets.compare_digest(str(supplied), str(token)):
                    headers = _cors_headers(origin) if origin_allowed else None
                    return JSONResponse(
                        status_code=401,
                        content={
                            "detail": "需要局域网访问令牌。请扫描 PC 端最新的手机二维码，或在请求头 X-SiteAudit-Token 中携带令牌。",
                            "code": "unauthorized",
                        },
                        headers=headers,
                    )
        response = await call_next(request)
        if origin_allowed:
            response.headers["Access-Control-Allow-Origin"] = origin
            response.headers.append("Vary", "Origin")
        return response
