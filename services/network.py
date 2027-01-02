# -*- coding: utf-8 -*-
"""局域网地址探测（仅使用标准库 + 可选 psutil，不访问外网、不发送业务数据）。

第 4 阶段修复 1：
- 动态枚举本机所有非回环 IPv4 接口（psutil 可用时读取网卡名称、启用状态与类型）；
- 过滤 127.0.0.0/8、169.254.0.0/16（APIPA）、组播/未指定地址与已禁用网卡；
- 识别 VMware / VirtualBox / WSL / Hyper-V / Docker / Oray(蒲公英) / 向日葵 / Tailscale /
  ZeroTier / VPN(TAP/TUN) / 蓝牙 等虚拟网卡并**降低优先级**（仍保留在候选中供手动选择）；
- 活跃的无线网卡 / 移动热点（WLAN / Wi-Fi / Wireless / 热点）优先于有线以太网，再优先
  默认路由出口、私有网段（192.168 > 10 > 172.16-31 > 其他）。
"""
from __future__ import annotations

import ipaddress
import locale
import os
import re
import socket
import subprocess

try:  # 可选依赖：缺失时自动退回 UDP 路由 + 主机名解析
    import psutil  # type: ignore
except Exception:  # pragma: no cover - 环境未安装 psutil 时走降级分支
    psutil = None  # type: ignore

# 虚拟 / 隧道 / 远程组网网卡关键字（小写匹配网卡名称或描述）
VIRTUAL_KEYWORDS = (
    "vmware", "vmnet", "virtualbox", "vbox", "hyper-v", "hyperv", "vethernet", "wsl",
    "docker", "default switch", "oray", "pgy", "蒲公英", "ovis", "sunlogin", "向日葵",
    "tailscale", "zerotier", "wireguard", "wintun", "tap-windows", "tap adapter", "tun",
    "openvpn", "npcap", "loopback", "bluetooth", "蓝牙", "wan miniport", "kernel debug",
    "isatap", "teredo", "6to4", "virtual", "虚拟", "vnic", "host-only", "nat network",
    "sandboxie", "parallels", "qemu", "xen", "cloudbox", "easytier", "n2n", "frp",
    "vgate", "virtual gateway", "sangfor", "easyconnect", "atrust", "深信服", "mihomo",
    "clash", "sing-box", "surge", "shadowrocket", "meta tunnel", "utun",
)
WIRELESS_KEYWORDS = (
    "wlan", "wi-fi", "wifi", "wireless", "无线", "移动热点", "mobile hotspot", "hotspot",
    "热点", "wwan", "wlp", "wlan0", "ath0", "ra0",
)
ETHERNET_KEYWORDS = (
    "ethernet", "以太网", "本地连接", "local area connection", "lan", "eth", "enp", "eno",
    "ens", "gigabit", "2.5g", "realtek", "intel(r) ethernet", "usb ethernet", "usb-lan",
)
# 仅用于兼容旧调用
def _is_usable_lan_ip(ip: str) -> bool:
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return False
    if addr.version != 4:
        return False
    return not (addr.is_loopback or addr.is_link_local or addr.is_multicast or addr.is_unspecified)


def _route_source_ips() -> list[str]:
    """通过 UDP connect（不发包）让系统选择默认出口网卡，返回候选源 IP。"""
    result: list[str] = []
    for target in (("10.255.255.255", 1), ("192.168.0.1", 80), ("8.8.8.8", 80), ("1.1.1.1", 80)):
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sock.settimeout(0.25)
            sock.connect(target)
            ip = sock.getsockname()[0]
            if ip and ip not in result:
                result.append(ip)
        except OSError:
            pass
        finally:
            sock.close()
    return result


def _is_virtual_name(text: str) -> bool:
    low = str(text or "").lower()
    return any(k in low for k in VIRTUAL_KEYWORDS)


def _iface_kind(name: str, is_virtual: bool) -> str:
    if is_virtual:
        return "virtual"
    low = str(name or "").lower()
    if any(k in low for k in WIRELESS_KEYWORDS):
        return "wireless"
    if any(k in low for k in ETHERNET_KEYWORDS):
        return "ethernet"
    return "other"


def _private_rank(addr: ipaddress.IPv4Address) -> int:
    if addr in ipaddress.ip_network("192.168.0.0/16"):
        return 0
    if addr in ipaddress.ip_network("10.0.0.0/8"):
        return 1
    if addr in ipaddress.ip_network("172.16.0.0/12"):
        return 2
    return 3


def rank_interfaces(interfaces: list[dict], route_ips: list[str] | None = None) -> list[dict]:
    """对接口列表按可用性排序：物理活跃 WLAN/热点 > 物理有线/其他 > 虚拟网卡。"""
    routes = set(route_ips or [])
    ranked: list[tuple[tuple, dict]] = []
    seen: set[str] = set()
    for raw in interfaces or []:
        if not isinstance(raw, dict):
            continue
        ip = str(raw.get("ip") or "").strip()
        if not ip or ip in seen or not _is_usable_lan_ip(ip):
            continue
        if raw.get("is_up") is False:
            continue  # 已断开 / 禁用的网卡不作为可用候选
        seen.add(ip)
        name = str(raw.get("name") or "本地网络").strip() or "本地网络"
        is_virtual = bool(raw.get("is_virtual")) or _is_virtual_name(name)
        kind = "virtual" if is_virtual else _iface_kind(name, False)
        is_up = raw.get("is_up", True)
        is_up = True if is_up is None else bool(is_up)
        addr = ipaddress.ip_address(ip)
        kind_rank = {"wireless": 0, "ethernet": 1, "other": 2, "virtual": 4}.get(kind, 2)
        item = {
            "ip": ip,
            "name": name,
            "kind": kind,
            "is_virtual": bool(is_virtual),
            "is_up": is_up,
            "is_default_route": ip in routes,
            "speed_mbps": int(raw.get("speed_mbps") or 0),
            "label": f"{name} · {ip}" + ("（虚拟网卡）" if is_virtual else ""),
        }
        sort_key = (
            1 if is_virtual else 0,
            0 if is_up else 1,
            kind_rank,
            0 if ip in routes else 1,
            _private_rank(addr),
            -int(item["speed_mbps"] or 0),
            ip,
        )
        ranked.append((sort_key, item))
    ranked.sort(key=lambda pair: pair[0])
    return [item for _, item in ranked]


def detect_network_interfaces() -> list[dict]:
    """枚举本机可用 IPv4 接口（已排序）。psutil 不可用时退回 UDP 路由 + 主机名解析。"""
    raw: list[dict] = []
    if psutil is not None:
        try:
            stats = psutil.net_if_stats()
        except Exception:
            stats = {}
        try:
            addrs = psutil.net_if_addrs()
        except Exception:
            addrs = {}
        for name, entries in addrs.items():
            st = stats.get(name)
            if st is not None and not bool(getattr(st, "isup", True)):
                continue  # 跳过已禁用/断开的网卡
            speed = int(getattr(st, "speed", 0) or 0) if st is not None else 0
            for entry in entries or []:
                family = getattr(entry, "family", None)
                if family != socket.AF_INET:
                    continue
                ip = str(getattr(entry, "address", "") or "").strip()
                if _is_usable_lan_ip(ip):
                    raw.append({"ip": ip, "name": name, "is_up": True, "speed_mbps": speed})

    if not raw:
        # 降级：UDP 路由出口 + 主机名解析（无网卡名称信息）
        for ip in _route_source_ips():
            raw.append({"ip": ip, "name": "默认出口网卡", "is_up": True})
        try:
            hostname = socket.gethostname()
            names: list[str] = []
            for info in socket.getaddrinfo(hostname, None, socket.AF_INET):
                names.append(info[4][0])
            try:
                names.extend(socket.gethostbyname_ex(hostname)[2])
            except OSError:
                pass
            for ip in names:
                raw.append({"ip": ip, "name": "本地网络", "is_up": True})
        except OSError:
            pass

    return rank_interfaces(raw, _route_source_ips())


def get_network_interfaces() -> list[dict]:
    """返回排序后的局域网接口列表（含名称/类型/是否虚拟/是否默认路由）。"""
    return detect_network_interfaces()


def get_lan_ips() -> list[str]:
    """返回本机可用局域网 IPv4 地址列表（最优在前；不含回环与 169.254.x.x）。"""
    return [item["ip"] for item in detect_network_interfaces()]


def detect_bind_scope(port: int) -> str:
    """判断本机 TCP 端口当前实际监听范围。

    返回：
    - ``"loopback"``：只监听 127.0.0.1 / ::1（手机等局域网设备无法访问）；
    - ``"all"`` / ``"lan"``：监听 0.0.0.0 / :: 或具体局域网地址（可被局域网访问）；
    - ``"unknown"``：无法确定（例如测试客户端未真正占用端口，按可访问处理）。
    """
    if not port:
        return "unknown"
    if psutil is not None:
        try:
            addrs: list[str] = []
            for conn in psutil.net_connections(kind="tcp"):
                try:
                    if conn.status == psutil.CONN_LISTEN and conn.laddr and int(conn.laddr.port) == int(port):
                        addrs.append(str(conn.laddr.ip or ""))
                except Exception:
                    continue
            if addrs:
                if any(ip in ("0.0.0.0", "::", "") for ip in addrs):
                    return "all"
                if all(ip in ("127.0.0.1", "::1", "localhost") for ip in addrs):
                    return "loopback"
                return "lan"
        except Exception:
            pass
    # 回退：读取当前进程命令行里的 --host（uvicorn CLI 未指定 --host 时默认 127.0.0.1）
    try:
        cmdline = " ".join(psutil.Process().cmdline()) if psutil is not None else ""
    except Exception:
        cmdline = ""
    m = re.search(r"--host(?:=|\s+)([^\s\"']+)", cmdline)
    host = (m.group(1) if m else os.environ.get("SITE_AUDIT_HOST", "")).strip().lower()
    if host in ("127.0.0.1", "localhost", "::1"):
        return "loopback"
    if host:
        return "all"
    if "uvicorn" in cmdline.lower() and "run_server.py" not in cmdline.lower():
        return "loopback"
    return "unknown"


def _decode_console(raw: bytes) -> str:
    """解码 Windows 控制台命令输出（中文系统可能是 GBK/CP936，也可能是 UTF-8）。

    注意：不能把 locale.getpreferredencoding() 放在 GBK 之前——CI/非中文 Windows 上它可能是
    cp1252 等单字节编码，对任意 GBK 字节都会“成功”解码成乱码，导致“身份验证”等中文字段
    匹配失败。这里优先尝试 UTF-8 与中文 OEM 编码，最后才回退到系统区域编码。
    """
    for enc in ("utf-8-sig", "utf-8", "gbk", "cp936"):
        try:
            return raw.decode(enc)
        except (UnicodeDecodeError, LookupError):
            continue
    preferred = locale.getpreferredencoding(False)
    if preferred and preferred.lower() not in ("utf-8", "utf-8-sig", "gbk", "cp936"):
        try:
            return raw.decode(preferred)
        except (UnicodeDecodeError, LookupError):
            pass
    return raw.decode("utf-8", errors="replace")


def get_current_wifi_info() -> dict:
    """读取 Windows 当前已连接的 WLAN 名称与加密方式（只读 SSID / 认证类型，绝不读取或返回密码）。"""
    info = {"available": False, "ssid": "", "auth": "", "platform": os.name}
    if os.name != "nt":
        return info
    try:
        proc = subprocess.run(
            ["netsh", "wlan", "show", "interfaces"],
            capture_output=True,
            timeout=4,
            check=False,
        )
        text = _decode_console(proc.stdout or b"")
    except Exception:
        return info
    ssid = ""
    auth = ""
    for line in text.splitlines():
        s = line.strip()
        m = re.match(r"^SSID\s*:\s*(.+?)\s*$", s, re.IGNORECASE)
        if m and not ssid:
            ssid = m.group(1).strip()
            continue
        m = re.match(r"^(?:身份验证|Authentication)\s*[:：]\s*(.+?)\s*$", s, re.IGNORECASE)
        if m and not auth:
            auth = m.group(1).strip()
    if ssid:
        info.update({"available": True, "ssid": ssid, "auth": auth})
    return info
