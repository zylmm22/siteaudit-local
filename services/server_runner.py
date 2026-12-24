# -*- coding: utf-8 -*-
"""双端口启动器：HTTP（默认 8000）+ 可选自签名 HTTPS（默认 8443）。

- 手机通过局域网访问 PWA 时，浏览器要求 HTTPS 才能注册 Service Worker；
- 首次运行自动用 cryptography 生成 data/certs/ 下的本地根 CA 与服务器证书；
- HTTP 与 HTTPS 共享同一个 FastAPI app 与同一份 data/ 数据目录；
- 使用 `uvicorn app:app` 仍可只启动单端口 HTTP（测试/开发用）。
"""
from __future__ import annotations

import os
import socket
import sys
import threading
import time
import webbrowser
from pathlib import Path

import uvicorn

import config
from config import APP_NAME, APP_NAME_CN, APP_VERSION, DATA_DIR, HOST, HTTP_PORT, HTTPS_ENABLED, HTTPS_PORT, PHASE
from services.https_cert import ensure_cert
from services.network import get_lan_ips


def _port_available(host: str, port: int) -> bool:
    """粗略检查端口是否被占用（仅用于启动前给出友好提示）。"""
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.settimeout(0.3)
        sock.bind((host, port))
        return True
    except OSError:
        return False
    finally:
        sock.close()


def run_dual_server(
    *,
    host: str | None = None,
    http_port: int | None = None,
    https_port: int | None = None,
    enable_https: bool | None = None,
    open_browser: bool | None = None,
    cert_dir: str | Path | None = None,
) -> None:
    from app import create_app  # 延迟导入，避免 app.py 模块级 create_app 与 __main__ 循环

    host = host or HOST
    http_port = int(http_port or HTTP_PORT)
    https_port = int(https_port or HTTPS_PORT)
    if enable_https is None:
        enable_https = HTTPS_ENABLED
    if open_browser is None:
        open_browser = os.environ.get("SITE_AUDIT_NO_BROWSER") != "1"

    app = create_app()
    app.state.http_port = http_port
    app.state.https_port = https_port
    app.state.https_enabled = False
    cert_info = None
    https_error = ""
    if enable_https:
        try:
            cert_info = ensure_cert(cert_dir or config.CERT_DIR)
            app.state.https_enabled = True
        except Exception as exc:  # 证书生成失败不阻塞 HTTP 主控台
            https_error = str(exc)
            print(f"[警告] HTTPS 证书生成失败，将仅启动 HTTP：{exc}")

    lan_ips = get_lan_ips()
    print("=" * 68)
    print(f"  {APP_NAME} v{APP_VERSION}  ·  {APP_NAME_CN}")
    print(f"  {PHASE}")
    print(f"  PC 主控台（本机）：http://127.0.0.1:{http_port}")
    if cert_info:
        print(f"  HTTPS 服务：https://127.0.0.1:{https_port}  （手机 PWA 需要）")
        print(f"  本地 CA 证书：{cert_info['ca_cert']}")
        for ip in lan_ips:
            print(f"  手机入口：https://{ip}:{https_port}/mobile")
    elif https_error:
        print(f"  HTTPS 未启用：{https_error}")
    else:
        print("  HTTPS 已关闭（SITE_AUDIT_HTTPS=0 / --no-https）")
    for ip in lan_ips:
        print(f"  局域网 HTTP 备用：http://{ip}:{http_port}/mobile")
    print(f"  数据目录：{DATA_DIR}")
    print("  按 Ctrl+C 停止服务")
    print("=" * 68)

    if not _port_available("127.0.0.1", http_port):
        print(f"[错误] HTTP 端口 {http_port} 已被占用，请关闭占用程序或设置 SITE_AUDIT_PORT。")
        sys.exit(1)
    if cert_info and not _port_available("127.0.0.1", https_port):
        print(f"[警告] HTTPS 端口 {https_port} 已被占用，将仅启动 HTTP。")
        app.state.https_enabled = False
        cert_info = None

    if open_browser:
        threading.Timer(1.4, lambda: webbrowser.open(f"http://127.0.0.1:{http_port}")).start()

    # HTTPS 服务运行状态：网络切换（Wi-Fi / 热点 / 手动指定主机）后证书需要热重载，
    # 旧连接读完新 URL 即可生效，无需重启整个程序。
    cert_dir_path = Path(cert_dir or config.CERT_DIR)
    https_state: dict = {"server": None, "thread": None, "snapshot": None}
    stop_watch = threading.Event()
    reload_cert = threading.Event()
    app.state.cert_dir = cert_dir_path
    app.state.https_reload_event = reload_cert

    def _cert_snapshot() -> tuple[bytes, bytes]:
        cert_file = cert_dir_path / "server.crt"
        key_file = cert_dir_path / "server-key.pem"
        return cert_file.read_bytes(), key_file.read_bytes()

    def _launch_https() -> tuple[uvicorn.Server, threading.Thread]:
        cfg = uvicorn.Config(
            app,
            host=host,
            port=https_port,
            ssl_certfile=str(cert_dir_path / "server.crt"),
            ssl_keyfile=str(cert_dir_path / "server-key.pem"),
            log_level="info",
        )
        srv = uvicorn.Server(cfg)
        th = threading.Thread(target=srv.run, name="siteaudit-https", daemon=True)
        th.start()
        return srv, th

    def _reload_https_if_needed() -> None:
        ensure_cert(cert_dir_path)
        try:
            latest = _cert_snapshot()
        except OSError:
            return
        if latest == https_state.get("snapshot"):
            return
        print("[证书] 检测到局域网地址变化，正在重新加载 HTTPS 证书…", flush=True)
        old_server = https_state.get("server")
        old_thread = https_state.get("thread")
        if old_server is not None:
            old_server.should_exit = True
        if old_thread is not None:
            old_thread.join(timeout=5)
        # 等旧监听端口完全释放后再用新证书启动（Windows 上偶有短暂延迟，重试几次）
        last_exc: Exception | None = None
        for _ in range(4):
            try:
                snapshot = _cert_snapshot()
                srv, th = _launch_https()
                https_state.update(server=srv, thread=th, snapshot=snapshot)
                time.sleep(0.3)
                if th.is_alive() and not srv.should_exit:
                    print(f"[证书] HTTPS 已热更新，当前可用地址：{', '.join(get_lan_ips()) or '无'}", flush=True)
                    return
            except Exception as exc:  # pragma: no cover - 仅在极端端口竞争时触发
                last_exc = exc
            time.sleep(0.4)
        if last_exc is not None:
            print(f"[警告] HTTPS 热重载失败：{last_exc}", flush=True)

    def _cert_watch_loop() -> None:
        while not stop_watch.is_set():
            reload_cert.wait(timeout=2.0)
            if stop_watch.is_set():
                break
            reload_cert.clear()
            try:
                _reload_https_if_needed()
            except Exception as exc:  # pragma: no cover - 监视线程不可拖垮主服务
                print(f"[警告] 刷新 HTTPS 证书失败：{exc}", flush=True)

    if cert_info:
        https_state["snapshot"] = _cert_snapshot()
        srv, th = _launch_https()
        https_state.update(server=srv, thread=th)
        time.sleep(0.25)
        threading.Thread(target=_cert_watch_loop, name="siteaudit-cert-watch", daemon=True).start()

    http_config = uvicorn.Config(app, host=host, port=http_port, log_level="info")
    http_server = uvicorn.Server(http_config)
    try:
        http_server.run()
    except KeyboardInterrupt:
        pass
    finally:
        stop_watch.set()
        reload_cert.set()
        current_server = https_state.get("server")
        current_thread = https_state.get("thread")
        if current_server is not None:
            current_server.should_exit = True
        if current_thread is not None:
            current_thread.join(timeout=3)


def main(argv: list[str] | None = None) -> None:
    import argparse

    parser = argparse.ArgumentParser(description="SiteAudit Local 双端口启动器")
    parser.add_argument("--host", default=HOST)
    parser.add_argument("--http-port", type=int, default=HTTP_PORT)
    parser.add_argument("--https-port", type=int, default=HTTPS_PORT)
    parser.add_argument("--no-https", action="store_true", help="只启动 HTTP，不生成证书")
    parser.add_argument("--no-browser", action="store_true", help="不自动打开浏览器")
    args = parser.parse_args(argv)
    run_dual_server(
        host=args.host,
        http_port=args.http_port,
        https_port=args.https_port,
        enable_https=False if args.no_https else HTTPS_ENABLED,
        open_browser=False if args.no_browser else None,
    )


if __name__ == "__main__":
    main()
