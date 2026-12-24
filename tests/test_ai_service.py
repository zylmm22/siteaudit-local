# -*- coding: utf-8 -*-
"""第 3 阶段：本地离线 AI 引擎测试（全部离线，不依赖真实 Ollama 服务）。

覆盖：
- 识别模式自动推荐（ocr_verify / vision_defect / record_transcribe）
- 日期解析（多种格式、区间起止、OCR 噪声、发证日期排除）与过期 / 临期 / 有效 / 未知判定
- 温湿度指标提取（℃ / °F / %RH / 范围 / 普通百分数防误判 / 全角）
- 图像预处理（EXIF、透明通道、最长边 ≤ 1280px）
- 设置校验（仅允许本机回环 Ollama 地址）与持久化
- /api/ai/status、/api/ai/settings、/api/ai/analyze 全链路（模拟 OCR 与 Ollama）
- AI 只写参考字段、不覆盖人工描述；Ollama 不可用快速失败且不改记录
- Ollama 全局串行锁；检查项照片归档往返；手机回传保留检查项照片
- 真实 RapidOCR（rapidocr-onnxruntime）读取生成标签图片的集成测试（未安装时跳过）
"""
from __future__ import annotations

import base64
import json
import threading
import time
from datetime import date
from io import BytesIO
from pathlib import Path

import pytest
from PIL import Image, ImageDraw, ImageFont

from services import ai_service
from services.domain import create_record_from_template, normalize_record
from services.errors import ServiceError, ValidationError
from services.mobile_sync import sync_mobile_form
from services.presentation import build_document_context

REF = date(2026, 3, 31)


# =========================================================================== 纯函数：模式推荐
def test_recommend_mode_by_item_text():
    assert ai_service.recommend_mode("关键工序操作人员是否持有上岗证且证件在有效期内？")["mode"] == "ocr_verify"
    assert ai_service.recommend_mode("现场设备、仪器仪表是否在合格证有效期内使用？")["mode"] == "ocr_verify"
    assert ai_service.recommend_mode("原材料是否有检验合格的批号？原材料是否在有效期内？")["mode"] == "ocr_verify"
    vision_text = (
        "操作台面、设备台面是否干净整洁，符合6S管理要求？设备、台面夹缝、角落等位置是否有散落的产品？"
        "在流转过程中是否进行了合理的码放和采用转运工装？流转过程或操作台面是否存在混阻、混批风险？"
    )
    vision = ai_service.recommend_mode(vision_text)
    assert vision["mode"] == "vision_defect" and "6s" in vision["hits"]
    assert ai_service.recommend_mode("不合格品区域管理、标识是否到位？")["mode"] == "vision_defect"
    assert ai_service.recommend_mode("工作令、检验记录等现场记录是否真实、完整，与实物和指导文件要求一致？")["mode"] == "record_transcribe"
    assert ai_service.recommend_mode("部门之间产品流转是否有正确、完整的交接记录？")["mode"] == "record_transcribe"
    assert ai_service.recommend_mode("现场是否有温湿度记录？温湿度记录是否齐全、无误？")["mode"] == "record_transcribe"
    # 无关键词默认视觉隐患分析
    default = ai_service.recommend_mode("")
    assert default["mode"] == "vision_defect" and "默认" in default["reason"]


# =========================================================================== 纯函数：效期核验
def test_verify_expiry_flags_expired_and_ignores_issue_date():
    text = "特种作业操作证\n证号：T123456\n发证日期：2021-01-05\n有效期至：2025-12-31"
    res = ai_service.verify_expiry(text, REF)
    assert res["expiry_status"] == "expired"
    assert "【AI 核验预警：识别到日期 2025-12-31 已过期】" in res["note"]
    expired_alerts = [a for a in res["alerts"] if a["level"] == "expired"]
    assert len(expired_alerts) == 1
    assert expired_alerts[0]["date"] == "2025-12-31" and expired_alerts[0]["days_left"] == -90
    kinds = {t["date"]: t["kind"] for t in res["dates"]}
    assert kinds == {"2021-01-05": "other", "2025-12-31": "expiry"}
    assert res["governing_date"] == "2025-12-31"
    # 发证日期早于检查日期，但绝不能被误判为过期
    assert "2021-01-05 已过期" not in res["note"]
    assert "识别日期：2021-01-05（发证日期）；2025-12-31（有效期至）" in res["note"]


@pytest.mark.parametrize(
    ("text", "status", "expected_date", "marker"),
    [
        ("有效期至：2026年4月10日", "near_expiry", "2026-04-10", "【临期提醒：2026-04-10 即将到期】"),
        ("失效日期 2026.04.30", "near_expiry", "2026-04-30", "【临期提醒：2026-04-30 即将到期】"),
        ("有效期至2026/05/01", "valid", "2026-05-01", "【效期核验通过：2026-05-01 在有效期内】"),
        ("有效日期：2027年1月1日", "valid", "2027-01-01", "【效期核验通过：2027-01-01 在有效期内】"),
        ("下次校准日期：2026-04-20", "near_expiry", "2026-04-20", "【临期提醒：2026-04-20 即将到期】"),
        ("2026-04-01到期", "near_expiry", "2026-04-01", "【临期提醒：2026-04-01 即将到期】"),
        ("有效期至2026年4月", "near_expiry", "2026-04-30", "【临期提醒：2026-04-30 即将到期】"),
        ("有效期至20260331", "near_expiry", "2026-03-31", "【临期提醒：2026-03-31 即将到期】"),
    ],
)
def test_verify_expiry_date_formats_and_thresholds(text, status, expected_date, marker):
    res = ai_service.verify_expiry(text, REF)
    assert res["expiry_status"] == status
    assert res["governing_date"] == expected_date
    assert marker in res["note"]


def test_verify_expiry_30_day_boundary():
    assert ai_service.verify_expiry("有效期至2026-04-30", REF)["expiry_status"] == "near_expiry"
    assert ai_service.verify_expiry("有效期至2026-05-01", REF)["expiry_status"] == "valid"
    # 可通过设置调整临期天数
    assert ai_service.verify_expiry("有效期至2026-04-30", REF, near_days=20)["expiry_status"] == "valid"


def test_verify_expiry_range_uses_end_date_only():
    res = ai_service.verify_expiry("证书有效期：2025-01-01 至 2026-12-31", REF)
    assert res["expiry_status"] == "valid"
    kinds = {t["date"]: t["kind"] for t in res["dates"]}
    assert kinds["2025-01-01"] == "other" and kinds["2026-12-31"] == "expiry"
    assert not any(a["level"] == "expired" for a in res["alerts"])
    assert res["governing_date"] == "2026-12-31"
    # “自 A 至 B”：A 是起始日、B 是到期日；B 早于检查日期才算过期
    res2 = ai_service.verify_expiry("有效期自2025-01-01至2026-01-15", REF)
    assert res2["expiry_status"] == "expired"
    assert [a["date"] for a in res2["alerts"] if a["level"] == "expired"] == ["2026-01-15"]
    assert {t["date"]: t["kind"] for t in res2["dates"]} == {"2025-01-01": "other", "2026-01-15": "expiry"}


def test_verify_expiry_unlabeled_unknown_and_noise():
    # 完全没有效期标签时，退而比对“未标注”日期并提示人工核对
    res = ai_service.verify_expiry("合格证\n2025-06-30", REF)
    assert res["expiry_status"] == "expired"
    assert "【AI 核验预警：识别到日期 2025-06-30 已过期】" in res["note"]
    # 无日期
    res2 = ai_service.verify_expiry("作业指导书 A 版，未见日期", REF)
    assert res2["expiry_status"] == "unknown"
    assert "【未识别到明确的有效期日期，请人工核对】" in res2["note"]
    assert res2["alerts"][0]["level"] == "unknown"
    # OCR 把 0 误读为 O / 全角数字
    res3 = ai_service.verify_expiry("有效期至：2O26-12-31", REF)
    assert res3["expiry_status"] == "valid" and res3["governing_date"] == "2026-12-31"
    res4 = ai_service.verify_expiry("有效期至：２０２６年４月１０日", REF)
    assert res4["expiry_status"] == "near_expiry" and res4["governing_date"] == "2026-04-10"
    # 非法日期忽略
    assert ai_service.verify_expiry("有效期至：2026-13-45", REF)["expiry_status"] == "unknown"


# =========================================================================== 纯函数：温湿度指标
def test_extract_metrics_temperature_humidity_and_ranges():
    metrics = ai_service.extract_metrics("温度：23.5℃  湿度：45%RH")
    assert [(m["name"], m["value"], m["unit"]) for m in metrics] == [("温度", "23.5", "℃"), ("湿度", "45", "%RH")]

    text2 = "工艺要求温度 18~26℃，相对湿度 45～75%RH；低温限值 -5℃"
    names = [(m["name"], m["value"], m["unit"]) for m in ai_service.extract_metrics(text2)]
    assert ("温度", "18~26", "℃") in names
    assert ("湿度", "45~75", "%RH") in names
    assert ("温度", "-5", "℃") in names

    # 不带 RH 的百分数仅在“湿度”附近才识别为湿度；合格率不会被当作湿度
    m3 = ai_service.extract_metrics("相对湿度：60%，产品合格率 98%")
    assert [(m["name"], m["value"], m["unit"]) for m in m3] == [("湿度", "60", "%")]
    assert [m["name"] for m in ai_service.extract_metrics("产品合格率 98%，温度 25℃")] == ["温度"]

    # 全角数字 / 符号
    full = ai_service.extract_metrics("温度：２３．５℃　湿度：４５％ＲＨ")
    assert [(m["name"], m["value"], m["unit"]) for m in full] == [("温度", "23.5", "℃"), ("湿度", "45", "%RH")]

    res = ai_service.verify_expiry("温度：23.5℃ 湿度：45%RH", REF)
    assert "识别指标：温度 23.5℃；湿度 45%RH" in res["note"]


# =========================================================================== 图像预处理
def test_prepare_image_for_ollama_resizes_long_side():
    im = Image.new("RGB", (3200, 1800), (90, 130, 170))
    buf = BytesIO()
    im.save(buf, "JPEG", quality=90)
    b64, info = ai_service.prepare_image_for_ollama(buf.getvalue())
    with Image.open(BytesIO(base64.b64decode(b64))) as out:
        assert out.format == "JPEG" and out.mode == "RGB"
        assert out.size == (1280, 720) and max(out.size) <= 1280
    assert info["orig_width"] == 3200 and info["orig_height"] == 1800 and info["max_side"] == 1280

    # 小图不放大
    small = Image.new("RGB", (400, 300), (10, 20, 30))
    sbuf = BytesIO()
    small.save(sbuf, "PNG")
    _, sinfo = ai_service.prepare_image_for_ollama(sbuf.getvalue())
    assert (sinfo["width"], sinfo["height"]) == (400, 300)

    # 透明 PNG 压平为 RGB JPEG
    rgba = Image.new("RGBA", (640, 480), (255, 0, 0, 128))
    rbuf = BytesIO()
    rgba.save(rbuf, "PNG")
    rb64, _ = ai_service.prepare_image_for_ollama(rbuf.getvalue())
    with Image.open(BytesIO(base64.b64decode(rb64))) as rout:
        assert rout.format == "JPEG" and rout.mode == "RGB" and rout.size == (640, 480)


def test_prepare_image_rejects_garbage():
    with pytest.raises(ValidationError):
        ai_service.prepare_image_for_ollama(b"not an image")


# =========================================================================== 设置校验与持久化
def test_settings_validation_restricts_ollama_to_loopback():
    assert ai_service.normalize_ollama_url("http://localhost:11500/") == "http://localhost:11500"
    assert ai_service.normalize_ollama_url("http://127.0.0.1") == "http://127.0.0.1:11500"
    assert ai_service.normalize_ollama_url("http://[::1]:11434") == "http://[::1]:11434"
    for bad in (
        "http://192.168.1.20:11434",
        "https://api.openai.com/v1",
        "http://localhost.evil.com:11434",
        "ftp://localhost:11434",
        "http://user:pw@localhost:11434",
        "http://localhost:11434/api/chat",
        "",
    ):
        with pytest.raises(ValidationError):
            ai_service.normalize_ollama_url(bad)


def test_settings_persist_partial_update(storage, monkeypatch):
    monkeypatch.delenv("SITE_AUDIT_OLLAMA_URL", raising=False)
    monkeypatch.delenv("SITE_AUDIT_VISION_MODEL", raising=False)
    defaults = ai_service.load_settings(storage)
    assert defaults["ollama_url"] == "http://localhost:11500"
    assert defaults["near_expiry_days"] == 30 and defaults["request_timeout"] == 120
    assert "制造业质量过程监督审核员" in defaults["prompt_vision"]
    assert "键值对" in defaults["prompt_transcribe"]

    saved = ai_service.update_settings(storage, {"vision_model": "qwen3-vl:8b", "near_expiry_days": 15, "prompt_vision": "自定义审核提示词"})
    assert saved["vision_model"] == "qwen3-vl:8b" and saved["near_expiry_days"] == 15
    assert saved["prompt_transcribe"] == defaults["prompt_transcribe"]
    assert ai_service.load_settings(storage) == saved
    assert (Path(storage.root) / "ai_settings.json").is_file()

    # 局部更新保留其余字段；空白提示词回退默认
    saved2 = ai_service.update_settings(storage, {"prompt_vision": "   ", "request_timeout": 180})
    assert saved2["prompt_vision"] == defaults["prompt_vision"]
    assert saved2["vision_model"] == "qwen3-vl:8b" and saved2["request_timeout"] == 180
    with pytest.raises(ValidationError):
        ai_service.update_settings(storage, {"near_expiry_days": 0})
    with pytest.raises(ValidationError):
        ai_service.update_settings(storage, {"request_timeout": 5})
    with pytest.raises(ValidationError):
        ai_service.update_settings(storage, {"vision_model": "bad model name!"})
    with pytest.raises(ValidationError):
        ai_service.update_settings(storage, {"ollama_url": "http://10.0.0.8:11434"})

    # 配置文件损坏时回退默认值
    (Path(storage.root) / "ai_settings.json").write_text("{broken", encoding="utf-8")
    assert ai_service.load_settings(storage)["ollama_url"] == "http://localhost:11500"


# =========================================================================== 状态与设置接口
def test_status_api_reports_rapidocr_and_models(client, monkeypatch):
    fake_models = [
        {"name": "qwen3-vl:8b", "size": 6_000_000_000, "modified_at": "", "family": "qwen3vl", "families": ["qwen3vl", "clip"], "parameter_size": "8.2B", "quantization_level": "Q4_K_M"},
        {"name": "qwen2.5vl:7b", "size": 5_000_000_000, "modified_at": "", "family": "qwen25vl", "families": ["qwen25vl", "clip"], "parameter_size": "7.6B", "quantization_level": "Q4_K_M"},
        {"name": "llama3.1:8b", "size": 4_000_000_000, "modified_at": "", "family": "llama", "families": ["llama"], "parameter_size": "8.0B", "quantization_level": "Q4_K_M"},
        {"name": "llava:7b", "size": 4_000_000_000, "modified_at": "", "family": "llama", "families": ["llama"], "parameter_size": "7B", "quantization_level": "Q4_0"},
    ]
    monkeypatch.setattr(ai_service, "get_ocr_engine", lambda: (object(), ""))
    monkeypatch.setattr(ai_service, "fetch_ollama_models", lambda base_url, timeout=2.0: [dict(m) for m in fake_models])
    data = client.get("/api/ai/status").json()
    assert data["rapidocr_ready"] is True and data["rapidocr_error"] == ""
    assert data["ollama_online"] is True and data["ollama_error"] == ""
    assert data["recommended_model"] == "qwen3-vl:8b"
    assert data["current_model"] == "qwen3-vl:8b" and data["model_installed"] is True
    vision = {m["name"]: m["vision"] for m in data["models"]}
    assert vision == {"qwen3-vl:8b": True, "qwen2.5vl:7b": True, "llama3.1:8b": False, "llava:7b": True}
    assert data["vision_models"] == ["qwen3-vl:8b", "qwen2.5vl:7b", "llava:7b"]
    assert data["image_max_side"] == 1280
    assert data["settings"]["ollama_url"] == "http://localhost:11500"

    # 通过设置接口切换模型
    r = client.put("/api/ai/settings", json={"vision_model": "qwen2.5vl:7b", "near_expiry_days": 20, "prompt_vision": "自定义提示词"})
    assert r.status_code == 200, r.text
    assert r.json()["settings"]["vision_model"] == "qwen2.5vl:7b"
    data2 = client.get("/api/ai/status").json()
    assert data2["current_model"] == "qwen2.5vl:7b" and data2["model_installed"] is True
    assert data2["settings"]["near_expiry_days"] == 20 and data2["settings"]["prompt_vision"] == "自定义提示词"

    # 配置了未下载的模型 → 状态明确提示未安装
    client.put("/api/ai/settings", json={"vision_model": "qwen9-vl:99b"})
    data3 = client.get("/api/ai/status").json()
    assert data3["current_model"] == "qwen9-vl:99b" and data3["model_installed"] is False


def test_vision_detection_prefers_ollama_capabilities_and_recommends_qwen35():
    # 新版 Ollama /api/tags 的 capabilities 优先于名称启发式：qwen3.5:9b 名称无 vl 但具备 vision
    real_like = [
        {"name": "bge-m3:latest", "capabilities": ["embedding"], "family": "bert", "families": ["bert"]},
        {"name": "mineru:latest", "capabilities": ["completion", "vision"], "family": "qwen2vl", "families": ["qwen2vl"]},
        {"name": "ornith:1.5-9b", "capabilities": ["tools", "thinking", "completion"], "family": "qwen35", "families": ["qwen35"]},
        {"name": "qwen3.5:9b", "capabilities": ["completion", "vision", "tools", "thinking"], "family": "qwen35", "families": ["qwen35"]},
        {"name": "qwen2.5:7b", "capabilities": ["completion", "tools"], "family": "qwen2", "families": ["qwen2"]},
    ]
    flags = {m["name"]: ai_service.is_vision_model(m) for m in real_like}
    assert flags == {"bge-m3:latest": False, "mineru:latest": True, "ornith:1.5-9b": False, "qwen3.5:9b": True, "qwen2.5:7b": False}
    vision_names = [m["name"] for m in real_like if flags[m["name"]]]
    assert ai_service.pick_recommended_model(vision_names) == "qwen3.5:9b"
    # 无 capabilities 的旧版 Ollama 继续使用名称/family 启发式
    assert ai_service.is_vision_model({"name": "qwen3-vl:8b"}) is True
    assert ai_service.is_vision_model({"name": "llama3.1:8b", "family": "llama", "families": ["llama"]}) is False
    # 未知命名的视觉模型：回退到首个候选，而不是返回空导致“未选择视觉模型”
    assert ai_service.pick_recommended_model(["custom-vlm:latest"]) == "custom-vlm:latest"
    assert ai_service.pick_recommended_model([]) == ""
    # 解析 /api/tags 时保留 capabilities 字段（用本机回环 HTTP 模拟响应验证）
    import json as _json
    from http.server import BaseHTTPRequestHandler, HTTPServer
    import threading as _threading

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            body = _json.dumps({"models": [{"name": "qwen3.5:9b", "size": 6550825550, "details": {"family": "qwen35", "families": ["qwen35"], "parameter_size": "9.0B"}, "capabilities": ["completion", "vision", "thinking"]}]}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    server = HTTPServer(("127.0.0.1", 0), Handler)
    thread = _threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        models = ai_service.fetch_ollama_models(f"http://127.0.0.1:{server.server_port}", timeout=2.0)
    finally:
        server.shutdown()
        server.server_close()
    assert models[0]["name"] == "qwen3.5:9b"
    assert models[0]["capabilities"] == ["completion", "vision", "thinking"]
    assert ai_service.is_vision_model(models[0]) is True


def test_status_api_offline_and_ocr_not_ready(client, monkeypatch):
    monkeypatch.setattr(ai_service, "get_ocr_engine", lambda: (None, "ImportError: no rapidocr"))

    def boom(base_url, timeout=2.0):
        raise ServiceError("无法连接本机 Ollama 服务", 503, "ollama_unavailable")

    monkeypatch.setattr(ai_service, "fetch_ollama_models", boom)
    data = client.get("/api/ai/status").json()
    assert data["rapidocr_ready"] is False and "no rapidocr" in data["rapidocr_error"]
    assert data["ollama_online"] is False and data["models"] == [] and data["current_model"] == ""
    assert "Ollama" in data["ollama_error"]


def test_settings_api_rejects_remote_ollama_and_bad_values(client):
    r = client.put("/api/ai/settings", json={"ollama_url": "http://192.168.1.8:11434"})
    assert r.status_code == 422 and "本机" in r.json()["detail"]
    assert client.put("/api/ai/settings", json={"near_expiry_days": 0}).status_code == 422
    assert client.put("/api/ai/settings", json={"request_timeout": 5}).status_code == 422
    r = client.get("/api/ai/settings")
    assert r.status_code == 200
    body = r.json()
    assert "prompt_vision" in body["defaults"] and "prompt_transcribe" in body["defaults"]
    assert body["settings"]["ollama_url"].startswith("http://localhost")
    # 推荐接口
    rr = client.post("/api/ai/recommend", json={"raw_text": "关键工序操作人员是否持有上岗证且证件在有效期内？"})
    assert rr.status_code == 200 and rr.json()["mode"] == "ocr_verify"


# =========================================================================== 识图全链路（模拟 OCR / Ollama）
def _make_ai_record(client, sample_photo_bytes):
    tpl = client.post(
        "/api/templates",
        json={
            "name": "AI 识别测试表",
            "items": [
                {"item_no": 1, "max_score": 5, "sub_items": [{"text": "关键工序操作人员是否持有上岗证且证件在有效期内？"}]},
                {"item_no": 2, "max_score": 5, "sub_items": [{"text": "操作台面是否干净整洁，符合6S管理要求？设备台面是否有散落的产品？"}]},
                {"item_no": 3, "max_score": 5, "sub_items": [{"text": "部门之间产品流转是否有正确、完整的交接记录？"}]},
            ],
        },
    ).json()
    rec = client.post("/api/records", json={"template_id": tpl["template_id"], "title_prefix": "精密加工一工序", "check_date": "2026-03-31"}).json()
    rid = rec["meta"]["record_id"]
    # 检查项 1 拍照但尚未判定（仍为未检）
    up = client.post(f"/api/records/{rid}/photos?kind=item", files={"file": ("上岗证.jpg", sample_photo_bytes, "image/jpeg")}).json()
    assert up["kind"] == "item"
    rec["checklist_items"][0]["photos"].append(up["photo"])
    # 检查项 2 判为不符合 → 自动生成 NC，写入人工描述并上传整改前照片
    rec["checklist_items"][1]["sub_items"][0]["status"] = "fail"
    rec = client.put(f"/api/records/{rid}", json=rec).json()
    nc = rec["nc_records"][0]
    nc["description"] = "审核员手写描述：现场台面存在杂物。"
    up2 = client.post(f"/api/records/{rid}/photos?kind=before", files={"file": ("工位台面.jpg", sample_photo_bytes, "image/jpeg")}).json()
    nc["photos_before"].append(up2["photo"])
    rec = client.put(f"/api/records/{rid}", json=rec).json()
    return rec


def test_api_analyze_ocr_verify_item_photo(client, sample_photo_bytes, monkeypatch):
    rec = _make_ai_record(client, sample_photo_bytes)
    rid = rec["meta"]["record_id"]
    photo_id = rec["checklist_items"][0]["photos"][0]["id"]
    fake_ocr = {
        "text": "特种作业操作证\n发证日期：2021-01-05\n有效期至：2025-12-31\n温度：23.5℃ 湿度：45%RH",
        "lines": ["特种作业操作证", "发证日期：2021-01-05", "有效期至：2025-12-31", "温度：23.5℃ 湿度：45%RH"],
        "confidence": 0.97,
        "blocks": [{"text": "有效期至：2025-12-31", "score": 0.97, "box": [[1, 2], [3, 4], [5, 6], [7, 8]]}],
        "elapsed_ms": 12,
    }
    monkeypatch.setattr(ai_service, "run_ocr", lambda raw: fake_ocr)
    r = client.post("/api/ai/analyze", json={"record_id": rid, "target_type": "item", "item_no": 1, "photo_id": photo_id, "mode": "ocr_verify"})
    assert r.status_code == 200, r.text
    res = r.json()
    assert res["ok"] is True and res["mode"] == "ocr_verify" and res["field"] == "ai_ocr_note"
    assert res["analysis"]["expiry_status"] == "expired" and res["analysis"]["days_left"] == -90
    assert "【AI 核验预警：识别到日期 2025-12-31 已过期】" in res["note"]
    assert "识别指标：温度 23.5℃；湿度 45%RH" in res["note"]
    assert res["target"] == {"type": "item", "item_no": 1, "label": "检查项 1"}

    saved = client.get(f"/api/records/{rid}").json()
    s_item = saved["checklist_items"][0]
    assert s_item["ai_ocr_note"] == res["note"] and s_item["ai_vision_note"] == ""
    # AI 绝不直接覆盖人工字段：检查记录、判定、得分保持原样
    assert s_item["record_summary"] == "" and s_item["score"] == 0
    assert s_item["sub_items"][0]["status"] == "pending"
    assert s_item["photos"][0]["ai_modes"] == ["ocr_verify"] and s_item["photos"][0]["ai_updated_at"]
    # 其它 NC 卡片与人工描述不受影响
    assert saved["nc_records"][0]["description"] == "审核员手写描述：现场台面存在杂物。"
    assert saved["nc_records"][0]["ai_ocr_note"] == "" and saved["nc_records"][0]["ai_vision_note"] == ""
    assert saved["meta"]["total_score"] == 0
    assert res["record"] == saved


def test_api_analyze_auto_mode_and_archive_roundtrip(client, sample_photo_bytes, monkeypatch):
    rec = _make_ai_record(client, sample_photo_bytes)
    rid = rec["meta"]["record_id"]
    photo_id = rec["checklist_items"][0]["photos"][0]["id"]
    monkeypatch.setattr(
        ai_service,
        "run_ocr",
        lambda raw: {"text": "工作令\n2026-03-30\n温度 22℃", "lines": ["工作令", "2026-03-30", "温度 22℃"], "confidence": 0.9, "blocks": [], "elapsed_ms": 8},
    )
    r = client.post("/api/ai/analyze", json={"record_id": rid, "target_type": "item", "item_no": 1, "photo_id": photo_id, "mode": "auto"})
    assert r.status_code == 200, r.text
    res = r.json()
    assert res["requested_mode"] == "auto" and res["recommended_mode"] == "ocr_verify" and res["mode"] == "ocr_verify"
    assert res["record"]["checklist_items"][0]["photos"][0]["ai_modes"] == ["ocr_verify"]
    # 再次运行自动模式：ai_modes 不重复
    r2 = client.post("/api/ai/analyze", json={"record_id": rid, "target_type": "item", "item_no": 1, "photo_id": photo_id, "mode": "auto"})
    assert r2.status_code == 200
    assert r2.json()["record"]["checklist_items"][0]["photos"][0]["ai_modes"] == ["ocr_verify"]

    # 归档包内嵌检查项照片与 AI 标记
    raw_json = client.get(f"/api/records/{rid}/export/json").content
    bundle = json.loads(raw_json.decode("utf-8"))
    iphoto = bundle["checklist_items"][0]["photos"][0]
    assert iphoto["data"] and base64.b64decode(iphoto["data"]) == sample_photo_bytes
    assert iphoto["ai_modes"] == ["ocr_verify"]
    rxml = client.get(f"/api/records/{rid}/export/xml")
    assert rxml.status_code == 200 and b"ai_ocr_note" in rxml.content and b"ai_modes" in rxml.content
    # 覆盖导入后 AI 参考、检查项照片文件与识别标记保留
    rimp = client.post("/api/records/import", files={"file": (f"{rid}.json", raw_json, "application/json")}, data={"overwrite": "true"})
    assert rimp.status_code == 200, rimp.text
    restored = rimp.json()["checklist_items"][0]
    assert restored["ai_ocr_note"] == res["note"]
    assert restored["photos"][0]["ai_modes"] == ["ocr_verify"]
    assert "data" not in restored["photos"][0]
    assert client.get("/media/" + restored["photos"][0]["path"][7:]).status_code == 200


def test_api_analyze_vision_and_transcribe_use_ollama_and_keep_human_text(client, sample_photo_bytes, monkeypatch):
    rec = _make_ai_record(client, sample_photo_bytes)
    rid = rec["meta"]["record_id"]
    nc = rec["nc_records"][0]
    nc_photo_id = nc["photos_before"][0]["id"]
    item_photo_id = rec["checklist_items"][0]["photos"][0]["id"]
    calls = []

    def fake_chat(settings, model, system_prompt, user_text, image_b64, num_predict):
        calls.append({"settings": dict(settings), "model": model, "system": system_prompt, "user": user_text, "image": image_b64, "num_predict": num_predict})
        if "转录" in system_prompt:
            return "```\n日期：2026-03-30\n班次：白班\n首件确认：已签字\n温度：23℃\n```"
        return "<think>先判断台面情况……</think>\n现场操作台面存在散落产品，工装未定置码放，存在混批风险。"

    monkeypatch.setattr(ai_service, "_do_ollama_chat", fake_chat)
    rset = client.put(
        "/api/ai/settings",
        json={"vision_model": "qwen3-vl:8b", "prompt_vision": "你是制造业质量过程监督审核员。自定义提示词V3。", "prompt_transcribe": "你是纸质记录转录员。自定义转录提示词T3。"},
    )
    assert rset.status_code == 200, rset.text

    # 场景 B：NC 卡片照片 → 视觉隐患描述
    r = client.post("/api/ai/analyze", json={"record_id": rid, "target_type": "nc", "nc_id": nc["nc_id"], "photo_id": nc_photo_id, "mode": "vision_defect"})
    assert r.status_code == 200, r.text
    res = r.json()
    assert res["mode"] == "vision_defect" and res["field"] == "ai_vision_note"
    assert res["note"] == "现场操作台面存在散落产品，工装未定置码放，存在混批风险。"
    assert "<think>" not in res["note"]
    assert len(calls) == 1
    c0 = calls[0]
    assert c0["model"] == "qwen3-vl:8b" and c0["system"] == "你是制造业质量过程监督审核员。自定义提示词V3。"
    assert "操作台面是否干净整洁" in c0["user"] and "检查标准原文" in c0["user"]
    with Image.open(BytesIO(base64.b64decode(c0["image"]))) as img:
        assert img.format == "JPEG" and max(img.size) <= 1280
    saved = client.get(f"/api/records/{rid}").json()
    snc = saved["nc_records"][0]
    assert snc["ai_vision_note"] == res["note"] and snc["ai_ocr_note"] == ""
    # 人工描述、严重程度、评审结论均未被 AI 改写
    assert snc["description"] == "审核员手写描述：现场台面存在杂物。"
    assert snc["severity"] == "一般" and snc["review"]["decision"] == "pending"
    assert snc["photos_before"][0]["ai_modes"] == ["vision_defect"]
    # 导出展示上下文：人工描述 + AI 视觉辅助记录（供 Word/PDF 附件追踪表展示）
    ctx = build_document_context(saved)
    assert "审核员手写描述：现场台面存在杂物。" in ctx["ncs"][0]["description_text"]
    assert "AI 视觉辅助记录：现场操作台面存在散落产品" in ctx["ncs"][0]["description_text"]

    # 场景 C 快速：RapidOCR 转录检查项照片，不调用 Ollama
    monkeypatch.setattr(
        ai_service,
        "run_ocr",
        lambda raw: {"text": "工作令\n编号：WL-2026-0330\n首件确认：张三", "lines": [], "confidence": 0.93, "blocks": [], "elapsed_ms": 9},
    )
    rf = client.post("/api/ai/analyze", json={"record_id": rid, "target_type": "item", "item_no": 1, "photo_id": item_photo_id, "mode": "record_transcribe"})
    assert rf.status_code == 200, rf.text
    fres = rf.json()
    assert fres["deep"] is False and fres["analysis"]["engine"] == "rapidocr"
    assert fres["note"] == "工作令\n编号：WL-2026-0330\n首件确认：张三"
    assert fres["record"]["checklist_items"][0]["ai_ocr_note"] == fres["note"]
    assert fres["record"]["checklist_items"][0]["record_summary"] == ""
    assert len(calls) == 1

    # 场景 C 深度：切换视觉大模型整理为键值对（代码块围栏被清理）
    rd = client.post("/api/ai/analyze", json={"record_id": rid, "target_type": "item", "item_no": 1, "photo_id": item_photo_id, "mode": "record_transcribe", "deep": True})
    assert rd.status_code == 200, rd.text
    dres = rd.json()
    assert dres["deep"] is True and dres["analysis"]["engine"] == "ollama"
    assert dres["note"] == "日期：2026-03-30\n班次：白班\n首件确认：已签字\n温度：23℃"
    assert len(calls) == 2
    c1 = calls[1]
    assert c1["model"] == "qwen3-vl:8b" and c1["system"] == "你是纸质记录转录员。自定义转录提示词T3。"
    assert "纸质记录" in c1["user"] and "上岗证" in c1["user"]
    assert c1["num_predict"] >= 512
    saved2 = client.get(f"/api/records/{rid}").json()
    sitem = saved2["checklist_items"][0]
    assert sitem["ai_ocr_note"] == dres["note"] and sitem["photos"][0]["ai_modes"] == ["record_transcribe"]
    # NC 的人工描述仍未被任何 AI 结果覆盖
    assert saved2["nc_records"][0]["description"] == "审核员手写描述：现场台面存在杂物。"


def test_api_analyze_reports_ollama_unavailable_without_touching_record(client, sample_photo_bytes):
    rec = _make_ai_record(client, sample_photo_bytes)
    rid = rec["meta"]["record_id"]
    nc = rec["nc_records"][0]
    pid = nc["photos_before"][0]["id"]
    # 仅允许回环地址：127.0.0.1:9 为本机未监听端口，快速失败
    client.put("/api/ai/settings", json={"ollama_url": "http://127.0.0.1:9", "vision_model": "qwen3-vl:8b", "request_timeout": 10})
    r = client.post("/api/ai/analyze", json={"record_id": rid, "target_type": "nc", "nc_id": nc["nc_id"], "photo_id": pid, "mode": "vision_defect"})
    assert r.status_code in (503, 504), r.text
    body = r.json()
    assert body["code"] in ("ollama_unavailable", "ollama_timeout")
    assert "Ollama" in body["detail"]
    after = client.get(f"/api/records/{rid}").json()
    assert after["nc_records"][0]["ai_vision_note"] == ""
    assert after["nc_records"][0]["photos_before"][0].get("ai_modes") is None
    assert after["nc_records"][0]["description"] == "审核员手写描述：现场台面存在杂物。"


def test_api_analyze_validation_errors(client, sample_photo_bytes):
    rec = _make_ai_record(client, sample_photo_bytes)
    rid = rec["meta"]["record_id"]
    pid = rec["checklist_items"][0]["photos"][0]["id"]
    assert client.post("/api/ai/analyze", json={"record_id": rid, "target_type": "item", "item_no": 1, "photo_id": pid, "mode": "unknown_mode"}).status_code == 422
    assert client.post("/api/ai/analyze", json={"record_id": rid, "target_type": "bad", "photo_id": pid}).status_code == 422
    assert client.post("/api/ai/analyze", json={"record_id": rid, "target_type": "item", "item_no": 1, "photo_id": "ph_missing"}).status_code == 404
    assert client.post("/api/ai/analyze", json={"record_id": rid, "target_type": "nc", "nc_id": "NC-2026-001-99", "photo_id": pid}).status_code == 404
    assert client.post("/api/ai/analyze", json={"record_id": rid, "target_type": "item", "item_no": 99, "photo_id": pid}).status_code == 404
    assert client.post("/api/ai/analyze", json={"record_id": "GCJL-2026-999", "target_type": "item", "item_no": 1, "photo_id": pid}).status_code == 404
    assert client.post("/api/ai/analyze", json={"record_id": rid}).status_code == 422
    # 照片记录存在但磁盘文件丢失 → 明确 404，不产生 AI 备注
    data_dir = Path(client.app.state.storage.root)
    photo = client.get(f"/api/records/{rid}").json()["checklist_items"][0]["photos"][0]
    (data_dir / photo["path"]).unlink()
    r = client.post("/api/ai/analyze", json={"record_id": rid, "target_type": "item", "item_no": 1, "photo_id": pid, "mode": "ocr_verify"})
    assert r.status_code == 404 and "照片文件不存在" in r.json()["detail"]
    assert client.get(f"/api/records/{rid}").json()["checklist_items"][0]["ai_ocr_note"] == ""


# =========================================================================== 并发保护
def test_ollama_requests_are_serialized_by_global_lock(monkeypatch):
    state = {"active": 0, "max_active": 0}
    guard = threading.Lock()

    def fake_chat(settings, model, system_prompt, user_text, image_b64, num_predict):
        with guard:
            state["active"] += 1
            state["max_active"] = max(state["max_active"], state["active"])
        time.sleep(0.12)
        with guard:
            state["active"] -= 1
        return "ok"

    monkeypatch.setattr(ai_service, "_do_ollama_chat", fake_chat)
    settings = ai_service.default_settings()
    results: list[str] = []
    threads = [threading.Thread(target=lambda: results.append(ai_service.ollama_chat(settings, "m", "s", "u"))) for _ in range(3)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=5)
    assert results == ["ok", "ok", "ok"]
    assert state["max_active"] == 1


# =========================================================================== 领域 / 归档 / 手机回传兼容
def test_domain_normalizes_item_ai_fields_and_photo_modes(sample_template):
    rec = create_record_from_template(sample_template, "GCJL-2026-011", "测试工序", "2026-03-31", today="2026-03-31")
    first = rec["checklist_items"][0]
    assert first["photos"] == [] and first["ai_ocr_note"] == "" and first["ai_vision_note"] == ""
    first["ai_ocr_note"] = "【AI 核验预警：识别到日期 2025-12-31 已过期】"
    first["photos"] = [
        {
            "id": "ph_1",
            "filename": "a.jpg",
            "path": "images/GCJL-2026-011/a.jpg",
            "ai_modes": ["ocr_verify", "bogus", "ocr_verify", "vision_defect"],
            "ai_updated_at": "2026-03-31T10:00:00+08:00",
        }
    ]
    rec2 = normalize_record(rec, today="2026-03-31")
    assert rec2["checklist_items"][0]["ai_ocr_note"].startswith("【AI 核验预警")
    assert rec2["checklist_items"][0]["photos"][0]["ai_modes"] == ["ocr_verify", "vision_defect"]
    assert rec2["checklist_items"][0]["photos"][0]["ai_updated_at"] == "2026-03-31T10:00:00+08:00"


def test_mobile_sync_preserves_or_drops_item_photos_softly(storage, sample_photo_bytes, sample_template):
    rec = create_record_from_template(sample_template, "GCJL-2026-010", "测试工序", "2026-03-31", today="2026-03-31")
    saved_photo = storage.save_image("GCJL-2026-010", sample_photo_bytes, "设备合格证.jpg")
    saved_photo["ai_modes"] = ["ocr_verify"]
    rec["checklist_items"][0]["photos"] = [
        saved_photo,
        {"id": "ph_ghost", "filename": "手机没有的图.jpg", "mime": "image/jpeg", "path": "images/GCJL-2026-010/missing.jpg", "caption": ""},
    ]
    rec = normalize_record(rec, today="2026-03-31")
    synced, _action = sync_mobile_form(rec, [], storage)
    photos = synced["checklist_items"][0]["photos"]
    # 本机已有文件的检查项照片原样保留；本机也没有的孤立引用被丢弃，不阻塞手机回传
    assert [p["id"] for p in photos] == [saved_photo["id"]]
    assert photos[0]["ai_modes"] == ["ocr_verify"]
    assert (storage.root / photos[0]["path"]).is_file()


# =========================================================================== 真实 RapidOCR 集成
def test_real_rapidocr_reads_digits_from_generated_label():
    engine, err = ai_service.get_ocr_engine()
    if engine is None:
        pytest.skip(f"RapidOCR 未安装或无法加载：{err}")
    font = None
    for candidate in (
        r"C:\Windows\Fonts\arial.ttf",
        r"C:\Windows\Fonts\msyh.ttc",
        r"C:\Windows\Fonts\simhei.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ):
        if Path(candidate).is_file():
            try:
                font = ImageFont.truetype(candidate, 56)
                break
            except Exception:
                continue
    if font is None:
        pytest.skip("未找到可用于绘制测试标签的字体")
    im = Image.new("RGB", (1200, 260), (255, 255, 255))
    draw = ImageDraw.Draw(im)
    draw.text((40, 80), "VALID UNTIL 2025-12-31", fill=(0, 0, 0), font=font)
    buf = BytesIO()
    im.save(buf, "PNG")
    ocr = ai_service.run_ocr(buf.getvalue())
    assert ocr["blocks"] and ocr["confidence"] > 0.5
    compact = ocr["text"].upper().replace(" ", "")
    assert "2025" in compact and "12" in compact and "31" in compact
    res = ai_service.verify_expiry(ocr["text"], REF)
    assert res["expiry_status"] == "expired"
    assert any(a["date"] == "2025-12-31" for a in res["alerts"])
