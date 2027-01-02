# -*- coding: utf-8 -*-
"""监听范围检测与 Wi-Fi 信息读取的单元测试（不依赖真实网卡/真实 netsh）。"""
from __future__ import annotations

from types import SimpleNamespace

import psutil

from services import network


def _listener(port: int, ip: str):
    return SimpleNamespace(status=psutil.CONN_LISTEN, laddr=SimpleNamespace(port=port, ip=ip))


def test_detect_bind_scope_loopback_vs_all(monkeypatch):
    monkeypatch.setattr(network.psutil, "net_connections", lambda kind="tcp": [_listener(8000, "127.0.0.1"), _listener(8000, "::1")])
    assert network.detect_bind_scope(8000) == "loopback"

    monkeypatch.setattr(network.psutil, "net_connections", lambda kind="tcp": [_listener(8000, "0.0.0.0")])
    assert network.detect_bind_scope(8000) == "all"

    monkeypatch.setattr(network.psutil, "net_connections", lambda kind="tcp": [_listener(8000, "192.168.1.20")])
    assert network.detect_bind_scope(8000) == "lan"

    monkeypatch.setattr(network.psutil, "net_connections", lambda kind="tcp": [])
    assert network.detect_bind_scope(8000) == "unknown"


def test_get_current_wifi_info_parses_chinese_netsh_output(monkeypatch):
    sample = (
        "系统上有 1 个接口:\r\n\r\n"
        "    名称                   : WLAN\r\n"
        "    状态                  : 已连接\r\n"
        "    SSID                   : OPPO A3x 5G\r\n"
        "    BSSID                  : 2e:1d:95:60:a1:3c\r\n"
        "    身份验证               : WPA3 - 个人\r\n"
        "    密码                 : CCMP\r\n"
    ).encode("gbk")
    monkeypatch.setattr(network.os, "name", "nt")
    # 复现 GitHub Actions windows-latest 的非中文区域：首选编码为 cp1252（单字节编码
    # 会把 GBK 中文误解码成乱码却不抛异常），仍必须正确识别中文“身份验证”字段。
    monkeypatch.setattr(network.locale, "getpreferredencoding", lambda *a, **k: "cp1252")
    monkeypatch.setattr(network.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout=sample))
    info = network.get_current_wifi_info()
    assert info["available"] is True
    assert info["ssid"] == "OPPO A3x 5G"
    assert info["auth"] == "WPA3 - 个人"
    assert "password" not in info and "key" not in info


def test_mobile_link_reports_loopback_only(client, sample_template, monkeypatch):
    import app as app_module

    tpl = client.post("/api/templates", json=sample_template).json()
    rec = client.post("/api/records", json={"template_id": tpl["template_id"], "title_prefix": "精密加工一工序", "check_date": "2026-04-12"}).json()
    rid = rec["meta"]["record_id"]

    # 正常可达（测试客户端未真正监听端口 → unknown，按可访问处理）
    normal = client.get(f"/api/mobile/link/{rid}").json()
    assert normal["loopback_only"] is False and "/mobile/?task=" in normal["url"]

    # 模拟 uvicorn --host 127.0.0.1：必须标记 loopback_only 并给出改用 start.bat 的提示
    monkeypatch.setattr(app_module, "detect_bind_scope", lambda port: "loopback")
    loop = client.get(f"/api/mobile/link/{rid}").json()
    assert loop["loopback_only"] is True
    assert loop["bind_scope"]["http"] == "loopback"
    assert "start.bat" in loop["warning"] and "127.0.0.1" in loop["warning"]
