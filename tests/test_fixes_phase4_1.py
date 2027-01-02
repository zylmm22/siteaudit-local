# -*- coding: utf-8 -*-
"""第 4 阶段修复 1~5 专项回归测试（不依赖根目录样例 PDF，可独立运行）。

覆盖：
1. 动态网卡探测/优先级、实际端口与协议、/api/mobile/link 选择切换；
2. Word 附件行高 atLeast 自适应、照片按比例限制在 5.8×5.0cm 内、表头两行；
3. 标题规则（过程监督检查智能后缀 / 供方调查表自定义 / title_template 占位符 / 文档标题提取）；
4. meta.document_title 保存、手动标题保留与旧记录兼容回退。
"""
from __future__ import annotations

import base64
import json
import re
import zipfile
from io import BytesIO
from pathlib import Path

import pytest
from docx import Document
from docx.shared import Cm
from pypdf import PdfReader
from PIL import Image, ImageDraw

from services import network
from services.docx_exporter import _fit_image_cm, render_docx
from services.domain import create_record_from_template, normalize_record, normalize_template
from services.pdf_exporter import render_pdf_fallback
from services.parsers import parse_template_file
from services.storage import Storage
from services.title_rules import compose_document_title, is_process_template, normalize_template_name


# =========================================================================== 公共夹具
def _img_bytes(w: int, h: int, color=(70, 110, 150), fmt: str = "JPEG") -> bytes:
    im = Image.new("RGB", (w, h), color)
    d = ImageDraw.Draw(im)
    d.rectangle((8, 8, w - 9, h - 9), outline=(240, 220, 180), width=4)
    out = BytesIO()
    im.save(out, fmt, quality=88)
    return out.getvalue()


def _sig_png_data_url() -> str:
    im = Image.new("RGBA", (240, 80), (255, 255, 255, 0))
    d = ImageDraw.Draw(im)
    d.line((10, 60, 70, 15, 120, 60, 180, 20, 230, 55), fill=(15, 35, 80, 255), width=4)
    out = BytesIO()
    im.save(out, "PNG")
    return "data:" + "image/png;base64," + base64.b64encode(out.getvalue()).decode("ascii")


def _supplier_template() -> dict:
    return normalize_template(
        {
            "name": "供方调查表（通用）",
            "template_name": "供方调查表",
            "items": [
                {"item_no": 1, "max_score": 5, "sub_items": [{"text": "供应商资质证书是否在有效期内？"}]},
                {"item_no": 2, "max_score": 5, "sub_items": [{"text": "现场物料防护是否到位？"}]},
            ],
        },
        "tpl_supplier_test",
    )


def _need_photo_record(storage: Storage) -> dict:
    """构造一张含竖版整改前照片、横版整改后照片与电子签名的供方调查表记录。"""
    tpl = _supplier_template()
    rec = create_record_from_template(tpl, "GCJL-2026-030", "勤宇", "2026-04-12", today="2026-04-12")
    rec["checklist_items"][0]["sub_items"][0]["status"] = "fail"
    rec["checklist_items"][0]["score"] = 0
    rec["checklist_items"][1]["sub_items"][0]["status"] = "fail"
    rec["checklist_items"][1]["score"] = 0
    rec = normalize_record(rec, today="2026-04-12")
    nc1, nc2 = rec["nc_records"]
    nc1.update({"description": "供应商资质证书已过期。", "resp_dept": "采购部", "resp_person": "王工", "due_date": "2026-04-20"})
    nc2.update({"description": "现场物料未离地存放。", "resp_dept": "仓储部", "resp_person": "李工", "due_date": "2026-04-21"})
    nc1["photos_before"].append(storage.save_image("GCJL-2026-030", _img_bytes(800, 1600), "竖版整改前.jpg"))
    nc1["rectification"] = {
        "measures": "已更换有效资质证书并完成供方重新评价。",
        "finish_date": "2026-04-15",
        "photos_after": [storage.save_image("GCJL-2026-030", _img_bytes(1600, 600, (50, 130, 100)), "横版整改后.jpg")],
        "resp_sign": _sig_png_data_url(),
    }
    nc1["review"] = {"decision": "accepted", "comment": "资质已更新，同意关闭。", "close_date": ""}
    nc2["photos_before"].append(storage.save_image("GCJL-2026-030", _img_bytes(900, 900, (140, 90, 70)), "整改前方形.jpg"))
    nc2["review"] = {"decision": "rejected", "comment": "缺少整改后照片，请补充。", "close_date": ""}
    rec = normalize_record(rec, today="2026-04-16")
    storage.save_record(rec)
    return rec


# =========================================================================== 修复 1：动态网络与端口
def test_rank_interfaces_prefers_active_physical_wlan_and_deprioritizes_virtual():
    raw = [
        {"ip": "127.0.0.1", "name": "Loopback Pseudo-Interface 1"},
        {"ip": "169.254.12.34", "name": "WLAN"},  # APIPA 不应进入候选
        {"ip": "172.24.64.1", "name": "vEthernet (WSL)"},
        {"ip": "192.168.56.1", "name": "VMware Network Adapter VMnet8"},
        {"ip": "10.8.0.6", "name": "OrayBox VPN"},
        {"ip": "192.168.56.1", "name": "VirtualBox Host-Only Network"},  # 重复 IP 去重
        {"ip": "192.168.137.1", "name": "Microsoft Wi-Fi Direct Virtual Adapter"},  # 虚拟关键字 “virtual”
        {"ip": "10.10.20.30", "name": "以太网"},  # 有线未被 UDP 路由选中
        {"ip": "192.168.78.197", "name": "WLAN"},  # 活跃无线 + 默认路由
        {"ip": "192.168.78.200", "name": "WLAN 2", "is_up": False},  # 已断开网卡排除
    ]
    ranked = network.rank_interfaces(raw, route_ips=["192.168.78.197", "172.24.64.1"])
    ips = [i["ip"] for i in ranked]
    assert ips[0] == "192.168.78.197"
    assert ranked[0]["kind"] == "wireless" and ranked[0]["is_virtual"] is False and ranked[0]["is_default_route"] is True
    assert "127.0.0.1" not in ips and "169.254.12.34" not in ips and "192.168.78.200" not in ips
    assert ips.count("192.168.56.1") == 1
    # 物理有线优先于所有虚拟网卡
    assert ips.index("10.10.20.30") < min(ips.index(ip) for ip in ("172.24.64.1", "192.168.56.1", "10.8.0.6"))
    # 虚拟网卡被标记并排在后面
    for ip in ("172.24.64.1", "192.168.56.1", "10.8.0.6"):
        item = next(i for i in ranked if i["ip"] == ip)
        assert item["is_virtual"] is True and "虚拟网卡" in item["label"]
    assert all(i["is_virtual"] for i in ranked[ips.index("10.10.20.30") + 1:])


def _make_link_record(client) -> str:
    tpl = normalize_template({"name": "链接测试表", "template_name": "过程监督检查记录", "items": [{"item_no": 1, "max_score": 5, "sub_items": [{"text": "是否按文件执行？"}]}]}, "tpl_link_test")
    storage: Storage = client.app.state.storage
    storage.save_template(tpl)
    rec = create_record_from_template(tpl, "GCJL-2026-040", "精密加工一工序", "2026-04-12", today="2026-04-12")
    storage.save_record(rec)
    return rec["meta"]["record_id"]


def test_mobile_link_api_dynamic_interfaces_ports_and_switch(client, monkeypatch):
    rid = _make_link_record(client)
    fake_ifaces = [
        {"ip": "192.168.78.197", "name": "WLAN", "kind": "wireless", "is_virtual": False, "is_up": True, "is_default_route": True, "speed_mbps": 866, "label": "WLAN · 192.168.78.197"},
        {"ip": "10.10.20.30", "name": "以太网", "kind": "ethernet", "is_virtual": False, "is_up": True, "is_default_route": False, "speed_mbps": 1000, "label": "以太网 · 10.10.20.30"},
        {"ip": "192.168.56.1", "name": "VMware Network Adapter VMnet8", "kind": "virtual", "is_virtual": True, "is_up": True, "is_default_route": False, "speed_mbps": 100, "label": "VMware Network Adapter VMnet8 · 192.168.56.1（虚拟网卡）"},
    ]
    monkeypatch.setattr("app.get_network_interfaces", lambda: [dict(i) for i in fake_ifaces])
    monkeypatch.delenv("SITE_AUDIT_MOBILE_HOST", raising=False)
    client.app.state.http_port = 8000
    client.app.state.https_port = 8443
    client.app.state.https_enabled = True

    r = client.get(f"/api/mobile/link/{rid}")
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["lan_ip"] == "192.168.78.197" and data["lan_ips"] == ["192.168.78.197", "10.10.20.30", "192.168.56.1"]
    assert [i["ip"] for i in data["interfaces"]] == data["lan_ips"]
    assert data["https_enabled"] is True and data["https_port"] == 8443 and data["http_port"] == 8000
    assert data["scheme"] == "https" and data["port"] == 8443
    assert data["url"] == f"https://192.168.78.197:8443/mobile/?task={rid}"
    # 所有网卡 × 协议端口组合均生成候选，默认选中第一个推荐项
    assert len(data["choices"]) == 3 * 2
    assert data["recommended_key"] == data["selected_key"] == "192.168.78.197|https|8443"
    assert data["choices"][0]["url"] == data["url"]
    assert any(c["key"] == "10.10.20.30|http|8000" for c in data["choices"])

    # 切换到虚拟网卡 + HTTP + 实际监听端口 8010（如 uvicorn --port 8010）
    r2 = client.get(f"/api/mobile/link/{rid}?ip=192.168.56.1&scheme=http&port=8010")
    d2 = r2.json()
    assert d2["lan_ip"] == "192.168.56.1" and d2["scheme"] == "http" and d2["port"] == 8010
    assert d2["url"] == f"http://192.168.56.1:8010/mobile/?task={rid}"
    assert d2["selected_key"] == "192.168.56.1|http|8010"
    assert "虚拟网卡" in d2["warning"]
    assert d2["ca_http_url"] == "http://192.168.56.1:8000/api/mobile/ca.crt"

    # 非法 IP 自动回退最优接口；HTTPS 不可用时只提供 HTTP 候选
    r3 = client.get(f"/api/mobile/link/{rid}?ip=8.8.8.8&scheme=https")
    assert r3.json()["lan_ip"] == "192.168.78.197" and r3.json()["scheme"] == "https"
    client.app.state.https_enabled = False
    r4 = client.get(f"/api/mobile/link/{rid}?scheme=https")
    d4 = r4.json()
    assert d4["https_enabled"] is False and d4["scheme"] == "http" and d4["url"].startswith("http://192.168.78.197:8000/")
    assert all(c["scheme"] == "http" for c in d4["choices"])
    assert "未启用 HTTPS" in d4["warning"]

    # 实际请求端口优先于 app.state 中的旧默认端口（uvicorn 单端口 CLI 场景）
    from fastapi.testclient import TestClient

    with TestClient(client.app, base_url="http://testserver:8010") as c2:
        d5 = c2.get(f"/api/mobile/link/{rid}").json()
    assert d5["scheme"] == "http" and d5["port"] == 8010 and d5["http_port"] == 8010


def _link_test_interfaces() -> list[dict]:
    return [
        {"ip": "192.168.78.197", "name": "WLAN", "kind": "wireless", "is_virtual": False, "is_up": True, "is_default_route": True, "speed_mbps": 866, "label": "WLAN · 192.168.78.197"},
        {"ip": "10.10.20.30", "name": "以太网", "kind": "ethernet", "is_virtual": False, "is_up": True, "is_default_route": False, "speed_mbps": 1000, "label": "以太网 · 10.10.20.30"},
        {"ip": "192.168.56.1", "name": "VMware Network Adapter VMnet8", "kind": "virtual", "is_virtual": True, "is_up": True, "is_default_route": False, "speed_mbps": 100, "label": "VMware Network Adapter VMnet8 · 192.168.56.1（虚拟网卡）"},
    ]


def test_mobile_link_ignores_stale_saved_host_and_follows_current_network(client, monkeypatch):
    """换 Wi-Fi / 热点后：遗留的 old IP 不得再占据默认二维码；每次调用都返回当前实时网络。"""
    rid = _make_link_record(client)
    state = {"ifaces": _link_test_interfaces()}
    monkeypatch.setattr("app.get_network_interfaces", lambda: [dict(i) for i in state["ifaces"]])
    monkeypatch.delenv("SITE_AUDIT_MOBILE_HOST", raising=False)
    client.app.state.http_port = 8000
    client.app.state.https_port = 8443
    client.app.state.https_enabled = True
    # 模拟旧版本遗留的固定 IP 配置（该地址在当前网络已不存在）
    (Path(client.app.state.storage.root) / "mobile_host.txt").write_text("172.16.0.202\n", encoding="utf-8")

    r = client.get(f"/api/mobile/link/{rid}")
    assert r.status_code == 200
    assert "no-store" in r.headers.get("cache-control", "")
    data = r.json()
    assert data["lan_ip"] == "192.168.78.197"
    assert data["ignored_override"] == "172.16.0.202"
    assert "172.16.0.202" not in data["lan_ips"] and "172.16.0.202" not in data["url"]
    assert data["selected_key"] == data["recommended_key"] == "192.168.78.197|https|8443"
    assert all("手动指定" not in c["label"] and c["kind"] != "manual" for c in data["choices"])
    assert "已忽略过期" in data["warning"] and "172.16.0.202" in data["warning"]

    # 切换到另一个 Wi-Fi / 热点：接口列表实时变化，旧地址立即从候选与默认链接中消失
    state["ifaces"] = [
        {"ip": "10.20.30.40", "name": "WLAN", "kind": "wireless", "is_virtual": False, "is_up": True, "is_default_route": True, "speed_mbps": 1201, "label": "WLAN · 10.20.30.40"},
        {"ip": "172.24.64.1", "name": "vEthernet (WSL)", "kind": "virtual", "is_virtual": True, "is_up": True, "is_default_route": False, "speed_mbps": 4294, "label": "vEthernet (WSL) · 172.24.64.1（虚拟网卡）"},
    ]
    d2 = client.get(f"/api/mobile/link/{rid}").json()
    assert d2["lan_ip"] == "10.20.30.40" and d2["lan_ips"] == ["10.20.30.40", "172.24.64.1"]
    assert d2["url"] == f"https://10.20.30.40:8443/mobile/?task={rid}"
    assert "192.168.78.197|https|8443" not in [c["key"] for c in d2["choices"]]
    assert d2["ca_url"] == "https://10.20.30.40:8443/api/mobile/ca.crt"

    # 固定地址若仍是当前在线网卡，则可继续优先；否则不应凭空造出一个不可达候选
    (Path(client.app.state.storage.root) / "mobile_host.txt").write_text("10.20.30.40\n", encoding="utf-8")
    monkeypatch.setenv("SITE_AUDIT_MOBILE_HOST", "172.16.0.202")
    d3 = client.get(f"/api/mobile/link/{rid}").json()
    # 环境变量优先于文件，但两者都必须通过“当前在线”校验
    assert d3["lan_ip"] == "10.20.30.40" and d3["ignored_override"] == "172.16.0.202"


def test_mobile_link_manual_host_builds_custom_url_qr_payload_and_cert_san(client, monkeypatch):
    rid = _make_link_record(client)
    monkeypatch.setattr("app.get_network_interfaces", lambda: [dict(i) for i in _link_test_interfaces()])
    monkeypatch.delenv("SITE_AUDIT_MOBILE_HOST", raising=False)
    client.app.state.http_port = 8000
    client.app.state.https_port = 8443
    client.app.state.https_enabled = True

    # 1) 手动指定 IP + HTTP + 自定义端口：直接生成对应链接（二维码内容即该 url）
    r = client.get(f"/api/mobile/link/{rid}", params={"host": "192.168.50.88", "scheme": "http", "port": "8123"})
    assert r.status_code == 200, r.text
    d = r.json()
    expected = f"http://192.168.50.88:8123/mobile/?task={rid}"
    assert d["is_manual"] is True and d["selected_key"] == "manual|192.168.50.88|http|8123"
    assert d["url"] == expected and d["lan_ip"] == "192.168.50.88" and d["scheme"] == "http" and d["port"] == 8123
    assert d["choices"][0]["url"] == expected and d["choices"][0]["is_manual"] is True
    assert d["choices"][0]["iface_label"] == "手动指定 · 192.168.50.88"
    # 自动探测结果与推荐项不被手动输入污染
    assert d["lan_ips"] == ["192.168.78.197", "10.10.20.30", "192.168.56.1"]
    assert d["recommended_key"] == "192.168.78.197|https|8443"
    assert d["ca_http_url"] == "http://192.168.50.88:8000/api/mobile/ca.crt"
    assert "不在当前检测到的网卡列表" in d["warning"]

    # 2) 直接粘贴完整 URL：自动解析协议、主机与端口，路径统一为当前任务的 /mobile/?task=...
    d2 = client.get(f"/api/mobile/link/{rid}", params={"host": f"https://192.168.50.88:9443/mobile/?task=OLD"}).json()
    assert d2["selected_key"] == "manual|192.168.50.88|https|9443"
    assert d2["url"] == f"https://192.168.50.88:9443/mobile/?task={rid}"
    # 手动 HTTPS IP 会立即写入服务器证书 SAN（CA 不变），手机扫描后不会因证书不含新 IP 而报错
    from cryptography import x509

    cert_dir = Path(client.app.state.cert_dir)
    leaf = x509.load_pem_x509_certificate((cert_dir / "server.crt").read_bytes())
    san = leaf.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
    assert "192.168.50.88" in {str(ip) for ip in san.get_values_for_type(x509.IPAddress)}

    # 3) 手动主机名 + 默认端口：URL 使用主机名，HTTPS 证书 SAN 同步加入该域名
    d3 = client.get(f"/api/mobile/link/{rid}", params={"host": "my-pc.local", "scheme": "https"}).json()
    assert d3["selected_key"] == "manual|my-pc.local|https|8443"
    assert d3["url"] == f"https://my-pc.local:8443/mobile/?task={rid}"
    leaf2 = x509.load_pem_x509_certificate((cert_dir / "server.crt").read_bytes())
    san2 = leaf2.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
    assert "my-pc.local" in set(san2.get_values_for_type(x509.DNSName))

    # 4) 非法地址 / 端口必须被拒绝并给出明确原因（不能拼出危险或无效链接）
    for bad_host in ("not a host", "999.999.999.999", "ftp://192.168.1.5", "javascript:alert(1)", "0.0.0.0", "::1"):
        rb = client.get(f"/api/mobile/link/{rid}", params={"host": bad_host})
        assert rb.status_code == 422, (bad_host, rb.text)
        assert rb.json()["detail"]
    for bad_port in ("0", "70000", "abc"):
        rb = client.get(f"/api/mobile/link/{rid}", params={"host": "192.168.50.88", "scheme": "http", "port": bad_port})
        assert rb.status_code == 422, (bad_port, rb.text)

    # 5) HTTPS 未启用时，手动 HTTPS 自动降级为 HTTP 并提示
    client.app.state.https_enabled = False
    d4 = client.get(f"/api/mobile/link/{rid}", params={"host": "192.168.50.88", "scheme": "https"}).json()
    assert d4["selected_key"] == "manual|192.168.50.88|http|8000"
    assert d4["url"] == f"http://192.168.50.88:8000/mobile/?task={rid}"
    assert "已改用 HTTP" in d4["warning"]


# =========================================================================== 修复 2：Word/PDF 附件行高、照片尺寸与表头
def test_fit_image_cm_respects_box_and_aspect_ratio():
    w, h = _fit_image_cm(1600, 600, 5.8, 5.0)
    assert abs(w - 5.8) < 1e-6 and abs(h - 2.175) < 1e-6
    w2, h2 = _fit_image_cm(800, 1600, 5.8, 5.0)
    assert abs(h2 - 5.0) < 1e-6 and abs(w2 - 2.5) < 1e-6
    assert w <= 5.8 + 1e-9 and h <= 5.0 + 1e-9 and w2 <= 5.8 + 1e-9 and h2 <= 5.0 + 1e-9


def test_word_archive_row_heights_auto_grow_and_photos_fit_cells(tmp_path, monkeypatch):
    storage = Storage(tmp_path / "data")
    rec = _need_photo_record(storage)
    out = render_docx(rec, storage, tmp_path / "out" / "compare.docx")
    with zipfile.ZipFile(out) as z:
        xml = z.read("word/document.xml").decode("utf-8")
    # 所有行高规则均不得为 exact，只允许 atLeast（或不存在固定行高）
    assert 'w:hRule="exact"' not in xml
    rules = set(re.findall(r'w:hRule="([^"]+)"', xml))
    assert rules <= {"atLeast"}, rules
    # 模板本身也已清除 exact 行高
    from config import WORD_TEMPLATE_PATH

    with zipfile.ZipFile(WORD_TEMPLATE_PATH) as z:
        tpl_xml = z.read("word/document.xml").decode("utf-8")
    assert 'w:hRule="exact"' not in tpl_xml
    assert set(re.findall(r'w:hRule="([^"]+)"', tpl_xml)) <= {"atLeast"}

    doc = Document(str(out))
    nc_table = doc.tables[1]
    assert len(nc_table.columns) == 3
    # 表头两行展示且不挤在单行；含状态与左右内边距
    header_text = nc_table.rows[0].cells[0].text
    assert "NC-2026-030-01" in header_text and "\n" in header_text and "状态：" in header_text and "责任部门：" in header_text
    # NC-01 照片行：左整改前（竖版 800×1600 → 2.5×5.0cm），右整改后（横版 1600×600 → 5.8×2.175cm）
    photo_row = nc_table.rows[2]
    assert "整改前照片" in photo_row.cells[1].text and "整改后照片" in photo_row.cells[2].text
    emu_per_cm = 360000
    before_ext = re.findall(r'<wp:extent cx="(\d+)" cy="(\d+)"', photo_row.cells[1]._tc.xml)
    after_ext = re.findall(r'<wp:extent cx="(\d+)" cy="(\d+)"', photo_row.cells[2]._tc.xml)
    assert before_ext and after_ext
    bw, bh = [int(v) / emu_per_cm for v in before_ext[0]]
    aw, ah = [int(v) / emu_per_cm for v in after_ext[0]]
    assert abs(bw - 2.5) < 0.03 and abs(bh - 5.0) < 0.03
    assert abs(aw - 5.8) < 0.03 and abs(ah - 2.175) < 0.03

    # PDF 回退引擎同样限制照片最大宽度/高度，且包含闭环标题与措施
    pdf_path = tmp_path / "out" / "compare.pdf"
    render_pdf_fallback(rec, storage, pdf_path)
    reader = PdfReader(str(pdf_path))
    text = "\n".join((p.extract_text() or "") for p in reader.pages)
    assert "附件：不符合项（NC）及整改闭环追踪表" in text
    assert "勤宇 - 供方调查表" in text
    assert "已更换有效资质证书" in text and "缺少整改后照片" in text
    assert "data:" + "image/" not in text


# =========================================================================== 修复 5：标题规则、模板元数据与最终标题
def test_title_rule_compositions():
    assert compose_document_title("精密加工一工序", "过程监督检查记录", "") == "精密加工一工序过程监督检查记录"
    assert compose_document_title("品质部", "过程监督检查记录", "") == "品质部过程监督检查记录"
    assert compose_document_title("总装生产线", "过程监督检查记录", "") == "总装生产线过程监督检查记录"
    assert compose_document_title("精密加工一", "过程监督检查记录", "") == "精密加工一工序/部门过程监督检查记录"
    assert compose_document_title("勤宇", "供方调查表", "{name} - 供方调查表") == "勤宇 - 供方调查表"
    assert compose_document_title("勤宇", "供方调查表", "") == "勤宇 - 供方调查表"
    assert compose_document_title("", "供方调查表", "") == "供方调查表"
    assert compose_document_title("勤宇", "供方调查表", "{name}供方调查表") == "勤宇供方调查表"
    assert compose_document_title("", "供方调查表", "{name}供方调查表") == "供方调查表"
    assert compose_document_title("华东区", "供应商年度评审表", "{name}·{template}（{template}）") == "华东区·供应商年度评审表（供应商年度评审表）"
    # 旧调用（不传模板信息）完全保持第 1 阶段行为
    assert compose_document_title("") == "工序/部门过程监督检查记录"
    assert compose_document_title("精密加工一工序") == "精密加工一工序过程监督检查记录"
    assert normalize_template_name("供方调查表（通用）") == "供方调查表"
    assert normalize_template_name("《生产过程监督检查考核办法》表单(1)") == "过程监督检查记录"
    assert is_process_template("过程监督检查记录") and not is_process_template("供方调查表")


def test_parse_document_title_metadata_from_docx():
    doc = Document()
    doc.add_paragraph("供方调查表（通用）")
    table = doc.add_table(rows=3, cols=6)
    headers = ["序号", "分值（0-5）", "检查项目", "检查记录", "责任部门", "责任人"]
    for i, h in enumerate(headers):
        table.rows[0].cells[i].text = h
    row = ["1", "5", "供应商资质是否有效？", "", "采购部", "王工"]
    for i, v in enumerate(row):
        table.rows[1].cells[i].text = v
    buf = BytesIO()
    doc.save(buf)
    parsed = parse_template_file("供方调查表（通用）.docx", buf.getvalue())
    assert parsed["name"] == "供方调查表"
    assert parsed["template_name"] == "供方调查表"
    assert parsed["title_template"] == "{name} - 供方调查表"
    tpl = normalize_template(parsed, "tpl_parsed_supplier")
    assert tpl["template_name"] == "供方调查表" and tpl["title_template"] == "{name} - 供方调查表"


def test_create_record_title_api_custom_process_and_custom_manual_title(client):
    # 1) 自定义模板：自动标题 = 受检对象 - 模板名
    tpl = client.post("/api/templates", json=_supplier_template()).json()
    assert tpl["template_name"] == "供方调查表" and tpl["title_template"] == "{name} - 供方调查表"
    rec = client.post("/api/records", json={"template_id": tpl["template_id"], "title_prefix": "勤宇", "check_date": "2026-04-12"}).json()
    rid = rec["meta"]["record_id"]
    assert rec["meta"]["document_title"] == "勤宇 - 供方调查表"
    assert rec["meta"]["template_name"] == "供方调查表" and rec["meta"]["template_id"] == tpl["template_id"]
    listing = client.get("/api/records").json()["records"]
    assert next(r for r in listing if r["record_id"] == rid)["title"] == "勤宇 - 供方调查表"
    # 2) 用户手动修改最终标题（所见即所得），即使再改受检对象也不会被覆盖
    rec["meta"]["document_title"] = "勤宇供方调查表（2026年度复审）"
    rec["meta"]["title_prefix"] = "勤宇精密"
    saved = client.put(f"/api/records/{rid}", json=rec).json()
    assert saved["meta"]["document_title"] == "勤宇供方调查表（2026年度复审）"
    assert next(r for r in client.get("/api/records").json()["records"] if r["record_id"] == rid)["title"] == "勤宇供方调查表（2026年度复审）"

    # 3) 过程监督检查记录模板：保留智能后缀规则
    tpl2 = client.post("/api/templates", json={"name": "工序/部门过程监督检查记录（样例）", "items": [{"item_no": 1, "max_score": 5, "sub_items": [{"text": "是否按文件执行？"}]}]}).json()
    assert tpl2["template_name"] == "过程监督检查记录" and tpl2["title_template"] == ""
    for prefix, expected in [("精密加工一工序", "精密加工一工序过程监督检查记录"), ("总装生产线", "总装生产线过程监督检查记录"), ("品质部", "品质部过程监督检查记录"), ("精密加工一", "精密加工一工序/部门过程监督检查记录")]:
        r = client.post("/api/records", json={"template_id": tpl2["template_id"], "title_prefix": prefix, "check_date": "2026-04-12"}).json()
        assert r["meta"]["document_title"] == expected

    # 4) 仅传最终标题（API 直接调用/前端可编辑）也按传入值保存
    r2 = client.post("/api/records", json={"template_id": tpl2["template_id"], "title_prefix": "品质部", "document_title": "品质部2026年第一季度过程监督检查记录", "check_date": "2026-04-12"}).json()
    assert r2["meta"]["document_title"] == "品质部2026年第一季度过程监督检查记录"

    # 5) 旧模板文件缺少 template_name/title_template：列表接口自动推导，创建记录仍按正确规则
    storage: Storage = client.app.state.storage
    legacy_tpl = {
        "schema_version": "1.0",
        "template_id": "tpl_legacy_supplier",
        "name": "供方调查表（通用）",
        "source_filename": "供方调查表（通用）.xlsx",
        "source_type": "excel",
        "default_max_score": 5,
        "items": [{"item_no": 1, "max_score": 5, "raw_text": "供应商资质是否有效？", "sub_items": [{"sub_id": "1-1", "text": "供应商资质是否有效？"}]}],
        "warnings": [],
    }
    storage.save_template(legacy_tpl)
    listed = next(t for t in client.get("/api/templates").json() if t["template_id"] == "tpl_legacy_supplier")
    assert listed["template_name"] == "供方调查表" and listed["title_template"] == "{name} - 供方调查表"
    legacy_rec = client.post("/api/records", json={"template_id": "tpl_legacy_supplier", "title_prefix": "勤宇", "check_date": "2026-04-12"}).json()
    assert legacy_rec["meta"]["document_title"] == "勤宇 - 供方调查表"


def test_legacy_record_without_document_title_falls_back_safely():
    tpl = normalize_template({"name": "旧记录兼容", "items": [{"item_no": 1, "max_score": 5, "sub_items": [{"text": "是否按文件执行？"}]}]}, "tpl_old_compat")
    rec = create_record_from_template(tpl, "GCJL-2026-041", "精密加工一工序", "2026-04-12", today="2026-04-12")
    # 模拟第 1~3 阶段旧 JSON：meta 中没有 document_title/template_name/title_template/template_id
    old = json.loads(json.dumps(rec))
    for key in ("document_title", "template_name", "title_template", "template_id"):
        old["meta"].pop(key, None)
    back = normalize_record(old, today="2026-04-12")
    assert back["meta"]["document_title"] == "精密加工一工序过程监督检查记录"
    assert back["meta"]["template_name"] == ""  # 旧记录不虚构模板元数据
    # 无 document_title 的纯旧记录（只有 title_prefix）回退原标题逻辑，不报错
    minimal = {"meta": {"record_id": "GCJL-2026-042", "title_prefix": "品质部", "check_date": "2026-04-12"}, "checklist_items": old["checklist_items"]}
    assert normalize_record(minimal, today="2026-04-12")["meta"]["document_title"] == "品质部过程监督检查记录"
