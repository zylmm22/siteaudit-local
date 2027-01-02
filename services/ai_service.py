# -*- coding: utf-8 -*-
"""第 3 阶段：本地离线 AI 图像识别与审核辅助引擎（纯本机运行，图像不出机）。

三大识别模式（``AI_MODES``）：
    ocr_verify        RapidOCR 提取证件 / 计量标签 / 温湿度仪表文字 → 解析日期与指标 →
                      与检查任务 meta.check_date 自动比对效期（过期标红 / 30 天内临期标黄）。
    vision_defect     现场照片 + 检查项标准原文 → 本机 Ollama 视觉模型 → 1~2 句规范审核描述。
    record_transcribe 纸质 / 手写记录转录：默认 RapidOCR 快速提取；deep=True 时改用
                      本机 Ollama 视觉模型整理为键值对 / 分段纯文本。

设计约束：
- 仅访问本机回环地址上的 Ollama（localhost / 127.0.0.1 / ::1），并在 httpx 中关闭
  环境变量代理（trust_env=False），避免照片被系统代理转发到外部网络。
- 8GB 显存保护：所有推理（RapidOCR 与 Ollama）通过模块级 ``_AI_LOCK`` 串行执行；
  送入 Ollama 前图像统一缩放至最长边 ≤ 1280px 的 JPEG。
- AI 只写入参考字段 ``ai_ocr_note`` / ``ai_vision_note``，绝不改动 description、
  record_summary、severity、review 等人工结论字段。
"""
from __future__ import annotations

import base64
import calendar
import importlib.metadata
import json
import os
import re
import threading
import time
import unicodedata
from datetime import date
from io import BytesIO
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx
from PIL import Image, ImageOps

from config import AI_MODES
from services.errors import NotFoundError, ServiceError, ValidationError
from services.storage import Storage, _atomic_write_json, now_iso

# --------------------------------------------------------------------------- 常量
OLLAMA_MAX_IMAGE_SIDE = 1280
DEFAULT_NEAR_EXPIRY_DAYS = 30
DEFAULT_REQUEST_TIMEOUT = 120
DEFAULT_OLLAMA_URL = "http://localhost:11500"
MAX_PROMPT_LENGTH = 6000
MAX_OCR_VERIFY_TEXT = 1200
MAX_TRANSCRIBE_TEXT = 6000
MAX_VISION_TEXT = 600

AI_FIELD_BY_MODE = {
    "ocr_verify": "ai_ocr_note",
    "vision_defect": "ai_vision_note",
    "record_transcribe": "ai_ocr_note",
}
MODE_LABELS = {
    "ocr_verify": "证件/效期核验",
    "vision_defect": "AI 看图写隐患",
    "record_transcribe": "纸质记录转录",
}

DEFAULT_VISION_PROMPT = """你是一名制造业质量过程监督审核员（熟悉 IATF 16949 与 6S 现场管理）。
请严格对照给定的检查标准原文，客观审视现场照片，指出照片中可能存在的不符合现象，例如：台面杂乱、产品/零件散落、工装夹具未定置摆放、混批混料风险、防护用品穿戴缺失、产品防护不到位、不合格品区域标识不清或缺失、物料标识不明等。
输出要求：
1. 只陈述照片中能够直接观察到的事实，不臆测照片之外的信息；看不清或无法判断时明确说明。
2. 用 1~2 句精简、规范的书面审核语言直接给出结论和事实，不要寒暄，不要分点，不要使用 Markdown，不要复述检查标准原文。
3. 若未发现明显不符合，请直接回答“未发现明显不符合项”，可用半句话补充观察到的情况。"""

DEFAULT_TRANSCRIBE_PROMPT = """你是一名严谨的质量记录转录员。请识别这张纸质记录 / 表单照片中的全部内容，并整理成清晰的键值对或分段纯文本：
1. 每一项按“字段：内容”单独成行，保留原有的日期、数字、单位、批号和签名信息，不要改写或编造。
2. 表格按行输出，同一行多个字段用“；”分隔；字迹模糊无法确认的内容用“【模糊】”标注。
3. 只输出转录结果，不要寒暄、不要解释、不要使用 Markdown 代码块。"""

_EXPIRY_KEYWORDS = [
    "有效期至", "有效期到", "有效期止", "有效期限至", "有效期限", "有效日期", "有效期", "有效至",
    "有效截止日期", "有效截止", "失效日期", "失效期", "失效日", "过期日期", "过期时间", "过期日",
    "到期日期", "到期日", "到期时间", "到期", "截止日期", "截止日", "限用日期", "限用期",
    "使用期限至", "使用期限", "保质期至", "保质期限", "保质期", "保存期至", "保存期限", "保存期",
    "校准有效期至", "校准有效期", "检定有效期至", "检定有效期", "检验有效期至", "合格有效期至",
    "下次检定日期", "下次校准日期", "下次检定", "下次校准", "复检日期", "复验日期", "复审日期",
    "换证日期", "年检日期", "有效日期至", "best before", "use by", "valid until", "valid thru",
    "valid through", "expiry date", "expiry", "exp date", "exp.",
]
_OTHER_KEYWORDS = [
    "出生日期", "出生年月", "出生", "生日", "发证日期", "发证时间", "签发日期", "签发时间",
    "颁发日期", "颁发时间", "发证机关", "签发机关", "生效日期", "生效时间", "生产日期", "生产时间",
    "制造日期", "制造时间", "出厂日期", "出厂时间", "投产日期", "启用日期", "购置日期",
    "检定日期", "校准日期", "校准时间", "检验日期", "检测日期", "试验日期", "测试日期",
    "批准日期", "注册日期", "成立日期", "入职日期", "开始日期", "起始日期", "批号", "批次",
    "编号", "证号", "工号", "卡号", "自", "从", "issue date", "issued", "date of issue", "mfg",
    "manufactured", "batch", "lot",
]
_EXPIRY_KEYWORDS_SORTED = sorted(_EXPIRY_KEYWORDS, key=len, reverse=True)
_OTHER_KEYWORDS_SORTED = sorted(_OTHER_KEYWORDS, key=len, reverse=True)

# 多模态模型识别（名称 / Ollama details.family 启发式，仅用于下拉框排序与默认推荐）
_VISION_NAME_PATTERN = re.compile(
    r"(?:^|[-_/.:])(?:vl|vision|llava|minicpm-v|minicpmv|moondream|gemma3|gemma4|pixtral|internvl|"
    r"smolvlm|granite3\.2-vision|llama4|mistral-small3|phi-?4-multimodal|glm-?4v|janus|kimi-vl|"
    r"deepseek-vl|ovis|mplug-owl|llama-?vision)(?:$|[-_/.:0-9])",
    re.I,
)
_VISION_ANYWHERE_PATTERN = re.compile(
    r"(qwen\d*(?:\.\d+)?[-_]?vl|llava|minicpm-v|moondream|gemma3|gemma4|pixtral|internvl|smolvlm|"
    r"vision|glm-?4v|janus|kimi-vl|deepseek-vl|llama4|mistral-small3|phi-?4-multimodal)",
    re.I,
)
_VISION_FAMILY_PATTERN = re.compile(
    r"(clip|mllama|qwen2vl|qwen25vl|qwen3vl|gemma3|gemma4|siglip|pixtral|internvl|llava|vision|"
    r"minicpmv|moondream|smolvlm)",
    re.I,
)
_MODEL_PREFERENCE = [
    re.compile(r"qwen3(?:\.\d+)?[-_.]?vl", re.I),
    re.compile(r"qwen3\.\d+", re.I),
    re.compile(r"qwen2\.5[-_.]?vl|qwen25[-_.]?vl", re.I),
    re.compile(r"qwen2[-_.]?vl", re.I),
    re.compile(r"llava", re.I),
    re.compile(r"minicpm[-_.]?v", re.I),
    re.compile(r"gemma3", re.I),
    re.compile(r"moondream", re.I),
    re.compile(r"llama3\.2[-_.]?vision", re.I),
    re.compile(r"internvl", re.I),
    re.compile(r"vision|pixtral|llama4|mistral-small3", re.I),
]

# 模式自动推荐关键词（前端 static/js/ai-shared.js 保持同一套词表）
MODE_KEYWORDS: dict[str, list[str]] = {
    "record_transcribe": [
        "手写", "纸质", "记录表", "记录单", "记录本", "记录", "台账", "点检表", "交接记录", "交接班",
        "工作令", "检验记录", "自检记录", "专检记录", "自检", "专检", "巡检记录", "原始记录", "填写",
        "签字确认", "签名", "表单", "笔录", "温湿度记录",
    ],
    "ocr_verify": [
        "上岗证", "资格证", "资质证", "证件", "证书", "有效期", "计量", "校准", "检定", "合格证",
        "标签", "批号", "保质期", "生产日期", "温湿度计", "温度计", "湿度计", "温湿度", "仪表",
        "读数", "示值", "工艺限值", "限值", "参数", "原材料", "物料标识", "限用日期", "压力表",
        "电子秤", "卡尺", "千分尺",
    ],
    "vision_defect": [
        "6s", "整理", "整顿", "清扫", "清洁", "素养", "安全", "散落", "码放", "摆放", "定置",
        "混批", "混料", "混放", "混阻", "防护", "穿戴", "劳保", "工装", "台面", "工位", "现场环境",
        "标识", "不合格品", "隔离", "堆放", "通道", "杂物", "油污", "跑冒滴漏", "隐患", "卫生",
        "状态标识", "区域", "整洁", "干净", "角落", "夹缝",
    ],
}

# --------------------------------------------------------------------------- 并发保护
_AI_LOCK = threading.Lock()        # 所有推理串行：保护 8GB 显存，杜绝并发请求 Ollama / OCR
_ENGINE_LOCK = threading.Lock()    # RapidOCR 引擎延迟初始化
_STATUS_CACHE: dict[tuple[str, str], tuple[float, bool, list[dict], str]] = {}
_STATUS_CACHE_LOCK = threading.Lock()
_STATUS_CACHE_TTL = 15.0           # Ollama 状态/模型列表缓存秒数：避免每次打开页面都等待本机探测超时
_OCR_ENGINE: Any = None
_OCR_ERROR: str = ""
_OCR_VERSION: str = ""


# =========================================================================== 设置
def default_settings() -> dict:
    """内置默认设置；可用环境变量 SITE_AUDIT_OLLAMA_URL / SITE_AUDIT_VISION_MODEL 覆盖初值。"""
    url = os.environ.get("SITE_AUDIT_OLLAMA_URL", "").strip() or DEFAULT_OLLAMA_URL
    try:
        url = normalize_ollama_url(url)
    except ValidationError:
        url = DEFAULT_OLLAMA_URL
    model = os.environ.get("SITE_AUDIT_VISION_MODEL", "").strip()
    return {
        "ollama_url": url,
        "vision_model": model,
        "prompt_vision": DEFAULT_VISION_PROMPT,
        "prompt_transcribe": DEFAULT_TRANSCRIBE_PROMPT,
        "near_expiry_days": DEFAULT_NEAR_EXPIRY_DAYS,
        "request_timeout": DEFAULT_REQUEST_TIMEOUT,
    }


def public_defaults() -> dict:
    """返回给前端“恢复默认”使用的只读默认值。"""
    d = default_settings()
    return {
        "ollama_url": d["ollama_url"],
        "vision_model": "",
        "prompt_vision": d["prompt_vision"],
        "prompt_transcribe": d["prompt_transcribe"],
        "near_expiry_days": d["near_expiry_days"],
        "request_timeout": d["request_timeout"],
    }


def normalize_ollama_url(value: Any) -> str:
    """校验并规范化 Ollama 地址：仅允许本机回环主机，缺省端口补 11500。"""
    raw = str(value or "").strip()
    if not raw:
        raise ValidationError("Ollama 地址不能为空。")
    parsed = urlparse(raw)
    if parsed.scheme not in ("http", "https"):
        raise ValidationError("Ollama 地址必须以 http:// 或 https:// 开头，例如 http://localhost:11500。")
    host = (parsed.hostname or "").lower()
    if host not in ("localhost", "127.0.0.1", "::1"):
        raise ValidationError("为保证现场图像不出本机，Ollama 地址仅允许 localhost、127.0.0.1 或 [::1]。")
    if parsed.username or parsed.password:
        raise ValidationError("Ollama 地址不能包含用户名或密码。")
    if parsed.path not in ("", "/") or parsed.query or parsed.fragment:
        raise ValidationError("Ollama 地址只需填写到端口，例如 http://localhost:11500。")
    try:
        port = parsed.port
    except ValueError as exc:
        raise ValidationError("Ollama 端口不合法。") from exc
    port = port or 11500
    host_part = f"[{host}]" if ":" in host else host
    return f"{parsed.scheme}://{host_part}:{port}"


def validate_settings(payload: Any, defaults: dict | None = None) -> dict:
    defaults = defaults or default_settings()
    if not isinstance(payload, dict):
        raise ValidationError("AI 设置格式不正确。")
    url = normalize_ollama_url(payload.get("ollama_url", defaults["ollama_url"]))
    model = str(payload.get("vision_model", defaults.get("vision_model", "")) or "").strip()
    if len(model) > 120 or (model and not re.match(r"^[A-Za-z0-9][A-Za-z0-9_.:/-]*$", model)):
        raise ValidationError("视觉模型名称不合法：仅允许字母、数字及 _ . : / - 字符，长度不超过 120。")

    def _prompt(key: str) -> str:
        raw = payload.get(key, defaults[key])
        if raw is None:
            raw = defaults[key]
        text = str(raw).strip()
        if not text:
            return defaults[key]
        if len(text) > MAX_PROMPT_LENGTH:
            raise ValidationError(f"提示词过长（上限 {MAX_PROMPT_LENGTH} 字）。")
        return text

    def _int_in(key: str, low: int, high: int, label: str) -> int:
        raw = payload.get(key, defaults[key])
        try:
            value = int(raw)
        except (TypeError, ValueError) as exc:
            raise ValidationError(f"{label}必须是整数。") from exc
        if isinstance(raw, bool) or value < low or value > high:
            raise ValidationError(f"{label}必须在 {low}~{high} 之间。")
        return value

    return {
        "ollama_url": url,
        "vision_model": model,
        "prompt_vision": _prompt("prompt_vision"),
        "prompt_transcribe": _prompt("prompt_transcribe"),
        "near_expiry_days": _int_in("near_expiry_days", 1, 365, "临期提醒天数"),
        "request_timeout": _int_in("request_timeout", 10, 600, "单张识别超时（秒）"),
    }


def settings_path(storage: Storage) -> Path:
    return Path(storage.root) / "ai_settings.json"


def load_settings(storage: Storage) -> dict:
    """读取 data/ai_settings.json；文件缺失或内容损坏时回退内置默认值。"""
    defaults = default_settings()
    path = settings_path(storage)
    if not path.is_file():
        return defaults
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        merged = dict(defaults)
        if isinstance(raw, dict):
            for key in defaults:
                if key in raw:
                    merged[key] = raw[key]
        return validate_settings(merged, defaults)
    except Exception:
        return defaults


def update_settings(storage: Storage, payload: dict) -> dict:
    """局部更新并原子写入 data/ai_settings.json。"""
    current = load_settings(storage)
    if not isinstance(payload, dict):
        raise ValidationError("AI 设置格式不正确。")
    merged = dict(current)
    for key in current:
        if key in payload:
            merged[key] = payload[key]
    validated = validate_settings(merged)
    _atomic_write_json(settings_path(storage), validated)
    root_key = str(Path(storage.root).resolve())
    with _STATUS_CACHE_LOCK:
        for key in [k for k in _STATUS_CACHE if k[0] == root_key]:
            _STATUS_CACHE.pop(key, None)
    return validated


# =========================================================================== RapidOCR
def get_ocr_engine() -> tuple[Any, str]:
    """延迟加载 RapidOCR（首次约 1~2 秒），返回 (engine, error)。"""
    global _OCR_ENGINE, _OCR_ERROR, _OCR_VERSION
    if _OCR_ENGINE is not None:
        return _OCR_ENGINE, ""
    if _OCR_ERROR:
        return None, _OCR_ERROR
    with _ENGINE_LOCK:
        if _OCR_ENGINE is not None:
            return _OCR_ENGINE, ""
        if _OCR_ERROR:
            return None, _OCR_ERROR
        try:
            from rapidocr_onnxruntime import RapidOCR  # 延迟导入：未安装时不影响其余功能

            _OCR_ENGINE = RapidOCR()
            try:
                _OCR_VERSION = importlib.metadata.version("rapidocr-onnxruntime")
            except Exception:
                _OCR_VERSION = ""
            _OCR_ERROR = ""
        except Exception as exc:  # ImportError / onnxruntime 加载失败等
            _OCR_ERROR = f"{type(exc).__name__}: {exc}"
            _OCR_ENGINE = None
    return _OCR_ENGINE, _OCR_ERROR


def run_ocr(image_bytes: bytes) -> dict:
    """用 RapidOCR 提取图片中的文字行与坐标；推理阶段全局串行。"""
    if not image_bytes:
        raise ValidationError("图片内容为空。")
    engine, error = get_ocr_engine()
    if engine is None:
        raise ServiceError(
            "RapidOCR 未就绪：请确认已安装 rapidocr-onnxruntime 并重新启动服务。" + (f"（{error}）" if error else ""),
            503,
            "ocr_unavailable",
        )
    started = time.perf_counter()
    try:
        with _AI_LOCK:
            result, _elapse = engine(image_bytes)
    except Exception as exc:
        raise ServiceError(f"RapidOCR 识别失败：{exc}", 500, "ocr_failed") from exc
    blocks: list[dict] = []
    for item in result or []:
        try:
            box, text, score = item[0], item[1], item[2]
        except Exception:
            continue
        text = str(text or "").strip()
        if not text:
            continue
        try:
            box_list = [[round(float(pt[0]), 1), round(float(pt[1]), 1)] for pt in box]
        except Exception:
            box_list = []
        try:
            score_val = round(float(score), 4)
        except (TypeError, ValueError):
            score_val = 0.0
        blocks.append({"text": text, "score": score_val, "box": box_list})
    text_all = "\n".join(b["text"] for b in blocks)
    confidence = round(sum(b["score"] for b in blocks) / len(blocks), 4) if blocks else 0.0
    return {
        "text": text_all,
        "lines": [b["text"] for b in blocks],
        "confidence": confidence,
        "blocks": blocks,
        "elapsed_ms": int((time.perf_counter() - started) * 1000),
    }


# =========================================================================== 图像预处理
def prepare_image_for_ollama(raw: bytes, max_side: int = OLLAMA_MAX_IMAGE_SIDE) -> tuple[str, dict]:
    """修正 EXIF 方向、压平透明通道、缩放至最长边 ≤ max_side 的 JPEG，返回 (base64, 尺寸信息)。"""
    if not raw:
        raise ValidationError("图片内容为空。")
    try:
        with Image.open(BytesIO(raw)) as im:
            im = ImageOps.exif_transpose(im)
            orig_w, orig_h = im.size
            if im.mode in ("RGBA", "LA", "P"):
                rgba = im.convert("RGBA")
                bg = Image.new("RGB", rgba.size, (255, 255, 255))
                bg.paste(rgba, mask=rgba.split()[-1])
                im = bg
            elif im.mode != "RGB":
                im = im.convert("RGB")
            im.thumbnail((max_side, max_side), Image.LANCZOS)
            out = BytesIO()
            im.save(out, format="JPEG", quality=85, optimize=True)
            data = out.getvalue()
            info = {
                "orig_width": orig_w,
                "orig_height": orig_h,
                "width": im.size[0],
                "height": im.size[1],
                "max_side": max_side,
                "bytes": len(data),
            }
    except ServiceError:
        raise
    except Exception as exc:
        raise ValidationError(f"图片无法解析，请确认照片文件完整：{exc}") from exc
    return base64.b64encode(data).decode("ascii"), info


# =========================================================================== Ollama HTTP
def is_vision_model(model: dict) -> bool:
    """判断模型是否支持视觉输入。

    优先采用新版 Ollama ``/api/tags`` 返回的 ``capabilities``（含 ``"vision"`` 即多模态）；
    若该字段不存在（旧版 Ollama），再回退到名称 / ``details.family`` 的启发式规则。
    例如 ``qwen3.5:9b`` 名称不含 ``vl``，但 capabilities 含 ``vision``，同样会被正确识别。
    """
    caps = [str(c).strip().lower() for c in (model.get("capabilities") or []) if str(c).strip()]
    if caps:
        return "vision" in caps
    name = str(model.get("name") or "")
    if _VISION_ANYWHERE_PATTERN.search(name) or _VISION_NAME_PATTERN.search(name):
        return True
    families = " ".join(str(x) for x in (model.get("families") or []))
    family = str(model.get("family") or "")
    return bool(_VISION_FAMILY_PATTERN.search(f"{family} {families}"))


def pick_recommended_model(names: list[str]) -> str:
    """按优先级挑选推荐的多模态模型（qwen3-vl → qwen3.5 → qwen2.5vl → llava → …）。

    ``names`` 为空返回 ``""``；有候选但都不匹配已知命名模式时回退到第一个候选（通常是本机
    唯一/首个支持 vision 的模型），避免已安装可用模型却显示“未选择视觉模型”。
    """
    for pattern in _MODEL_PREFERENCE:
        for name in names:
            if pattern.search(name):
                return name
    return names[0] if names else ""


def _model_matches(configured: str, installed: list[str]) -> bool:
    if not configured:
        return False
    if configured in installed:
        return True
    if ":" not in configured and f"{configured}:latest" in installed:
        return True
    return False


def _ollama_unavailable_message(base_url: str) -> str:
    return (
        f"无法连接本机 Ollama 服务（{base_url}）。请先启动 Ollama（开始菜单打开 Ollama，或命令行执行 ollama serve），"
        "并确认已拉取多模态模型；OCR 快速识别不依赖 Ollama，仍可正常使用。"
    )


def fetch_ollama_models(base_url: str, timeout: float = 2.0) -> list[dict]:
    """调用 /api/tags 获取已下载模型列表；不可达时抛出 503 ServiceError。"""
    url = base_url.rstrip("/") + "/api/tags"
    try:
        with httpx.Client(timeout=httpx.Timeout(timeout, connect=min(1.5, timeout)), trust_env=False) as client:
            resp = client.get(url)
    except httpx.TimeoutException as exc:
        raise ServiceError(f"连接本机 Ollama 超时（{base_url}）。", 503, "ollama_unavailable") from exc
    except httpx.HTTPError as exc:
        raise ServiceError(_ollama_unavailable_message(base_url), 503, "ollama_unavailable") from exc
    if resp.status_code != 200:
        raise ServiceError(f"本机 Ollama 返回异常状态（HTTP {resp.status_code}）。", 503, "ollama_error")
    try:
        data = resp.json()
    except ValueError as exc:
        raise ServiceError("本机 Ollama 返回内容无法解析。", 502, "ollama_bad_response") from exc
    models: list[dict] = []
    for item in (data.get("models") if isinstance(data, dict) else None) or []:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or item.get("model") or "").strip()
        if not name:
            continue
        details = item.get("details") if isinstance(item.get("details"), dict) else {}
        raw_caps = item.get("capabilities")
        capabilities = [str(c).strip() for c in raw_caps if str(c).strip()] if isinstance(raw_caps, list) else []
        models.append(
            {
                "name": name,
                "size": int(item.get("size") or 0),
                "modified_at": str(item.get("modified_at") or ""),
                "family": str(details.get("family") or ""),
                "families": list(details.get("families") or []) if isinstance(details.get("families"), list) else [],
                "parameter_size": str(details.get("parameter_size") or ""),
                "quantization_level": str(details.get("quantization_level") or ""),
                # 新版 Ollama（0.5+）返回模型能力，如 ["completion","vision","tools","thinking"]
                "capabilities": capabilities,
            }
        )
    return models


def _do_ollama_chat(settings: dict, model: str, system_prompt: str, user_text: str, image_b64: str | None, num_predict: int) -> str:
    """真正发起 /api/chat 请求（由 ollama_chat 在全局锁内调用，测试可单独替换）。"""
    base_url = settings["ollama_url"].rstrip("/")
    url = base_url + "/api/chat"
    user_msg: dict[str, Any] = {"role": "user", "content": user_text}
    if image_b64:
        user_msg["images"] = [image_b64]
    payload: dict[str, Any] = {
        "model": model,
        "messages": [{"role": "system", "content": system_prompt}, user_msg],
        "stream": False,
        "think": False,
        "options": {"temperature": 0.2, "num_predict": num_predict},
    }
    timeout = httpx.Timeout(float(settings.get("request_timeout") or DEFAULT_REQUEST_TIMEOUT), connect=3.0)
    try:
        with httpx.Client(timeout=timeout, trust_env=False) as client:
            resp = client.post(url, json=payload)
            # 个别旧版 Ollama / 非思考模型不接受 think 参数：去掉后重试一次
            if resp.status_code == 400 and "think" in resp.text.lower():
                payload.pop("think", None)
                resp = client.post(url, json=payload)
    except httpx.TimeoutException as exc:
        raise ServiceError(
            f"本机 Ollama 响应超时（模型 {model}，超过 {int(timeout.read)} 秒）。首次加载模型可能较慢，请稍后重试或在设置中调大超时时间。",
            504,
            "ollama_timeout",
        ) from exc
    except httpx.HTTPError as exc:
        raise ServiceError(_ollama_unavailable_message(base_url), 503, "ollama_unavailable") from exc
    if resp.status_code != 200:
        body = resp.text[:500]
        lower = body.lower()
        if resp.status_code == 404 or "not found" in lower or "try pulling" in lower:
            raise ServiceError(
                f"本机 Ollama 未找到模型 {model}。请在设置中选择已下载的多模态模型，或执行 ollama pull {model}。",
                503,
                "model_not_found",
            )
        if "memory" in lower or "out of memory" in lower:
            raise ServiceError("本机显存/内存不足，模型加载失败。请关闭占用显存的程序，或换用更小的量化模型。", 503, "ollama_oom")
        raise ServiceError(f"本机 Ollama 返回错误（HTTP {resp.status_code}）：{body}", 502, "ollama_error")
    try:
        data = resp.json()
    except ValueError as exc:
        raise ServiceError("本机 Ollama 返回内容不是有效 JSON。", 502, "ollama_bad_response") from exc
    if isinstance(data, dict) and data.get("error"):
        raise ServiceError(f"本机 Ollama 错误：{data['error']}", 502, "ollama_error")
    message = data.get("message") if isinstance(data, dict) else None
    content = ""
    if isinstance(message, dict):
        content = str(message.get("content") or "")
    if not content and isinstance(data, dict):
        content = str(data.get("response") or "")
    return content


def ollama_chat(settings: dict, model: str, system_prompt: str, user_text: str, image_b64: str | None = None, num_predict: int = 320) -> str:
    """串行调用本机 Ollama（模块级锁保证同一时刻只有一个请求在推理）。"""
    with _AI_LOCK:
        return _do_ollama_chat(settings, model, system_prompt, user_text, image_b64, num_predict)


def resolve_vision_model(settings: dict) -> str:
    """当前生效的视觉模型：优先用户配置，其次自动匹配已下载的多模态模型。"""
    configured = str(settings.get("vision_model") or "").strip()
    if configured:
        return configured
    models = fetch_ollama_models(settings["ollama_url"], timeout=3.0)
    names = [m["name"] for m in models]
    vision_names = [m["name"] for m in models if is_vision_model(m)]
    chosen = pick_recommended_model(vision_names)
    if chosen:
        return chosen
    if names:
        raise ServiceError(
            "本机 Ollama 未检测到多模态视觉模型。请执行 ollama pull qwen3-vl:8b（或 qwen2.5vl:7b），或在设置中手动指定模型。",
            503,
            "no_vision_model",
        )
    raise ServiceError("本机 Ollama 尚未下载任何模型。请先执行 ollama pull qwen3-vl:8b。", 503, "no_model")


def clean_model_output(text: str, single_line: bool = False) -> str:
    """清理思考模型输出中的 <think> 段、Markdown 代码围栏、首尾引号与多余空行。"""
    s = str(text or "")
    s = re.sub(r"<think>.*?</think>", "", s, flags=re.S | re.I)
    if re.search(r"</think>", s, flags=re.I):
        s = re.split(r"</think>", s, flags=re.I)[-1]
    if re.search(r"<think>", s, flags=re.I):
        s = re.split(r"<think>", s, flags=re.I)[0]
    s = s.strip()
    s = re.sub(r"^```[A-Za-z0-9_-]*\s*\n?", "", s)
    s = re.sub(r"\n?```\s*$", "", s)
    s = s.strip().strip('"“”').strip()
    if single_line:
        s = re.sub(r"\s*\n+\s*", " ", s)
        s = re.sub(r"[ \t]{2,}", " ", s)
    else:
        s = re.sub(r"[ \t]+\n", "\n", s)
        s = re.sub(r"\n{3,}", "\n\n", s)
    return s.strip()


# =========================================================================== 模式自动推荐
def recommend_mode(raw_text: str) -> dict:
    """根据检查项标准原文关键词打分推荐识别模式；无命中时默认 vision_defect。"""
    text = str(raw_text or "").lower()
    scores: dict[str, int] = {}
    hits: dict[str, list[str]] = {}
    for mode, keywords in MODE_KEYWORDS.items():
        total = 0
        matched: list[str] = []
        for kw in keywords:
            count = text.count(kw.lower())
            if count:
                total += len(kw) * min(count, 3)
                matched.append(kw)
        scores[mode] = total
        hits[mode] = matched
    best_mode = "vision_defect"
    best_score = 0
    for mode in ("ocr_verify", "record_transcribe", "vision_defect"):
        if scores[mode] > best_score:
            best_mode = mode
            best_score = scores[mode]
    if best_score <= 0:
        return {"mode": "vision_defect", "reason": "未命中特定关键词，默认按现场隐患视觉分析处理。", "scores": scores, "hits": hits[best_mode]}
    return {"mode": best_mode, "reason": "命中关键词：" + "、".join(hits[best_mode][:5]), "scores": scores, "hits": hits[best_mode]}


# =========================================================================== 场景 A：日期 / 指标解析与效期比对
_DATE_CHAR_MAP = str.maketrans({"O": "0", "o": "0", "l": "1", "I": "1"})
_YMD_SEP_RE = re.compile(
    r"(?<![0-9])([0-9OolI]{4})\s*[-./．。]\s*([0-9OolI]{1,2})\s*[-./．。]\s*([0-9OolI]{1,2})(?![0-9])"
)
_YMD_CN_RE = re.compile(
    r"(?<![0-9])([0-9OolI]{4})\s*年\s*([0-9OolI]{1,2})\s*月(?:\s*([0-9OolI]{1,2})\s*[日号]?)?"
)
_YMD_COMPACT_RE = re.compile(r"(?<![0-9])(20\d{2})(0[1-9]|1[0-2])(0[1-9]|[12]\d|3[01])(?![0-9])")
_TEMP_RE = re.compile(
    r"(?P<v1>-?\d+(?:\.\d+)?)(?:\s*(?:[~～至—–]|-)\s*(?P<v2>\d+(?:\.\d+)?))?\s*(?P<unit>°\s*[CF]|摄氏度|华氏度)",
    re.I,
)
_HUMIDITY_RH_RE = re.compile(
    r"(?P<v1>\d+(?:\.\d+)?)(?:\s*(?:[~～至—–]|-)\s*(?P<v2>\d+(?:\.\d+)?))?\s*%\s*RH",
    re.I,
)
_PLAIN_PERCENT_RE = re.compile(
    r"(?P<v1>\d+(?:\.\d+)?)(?:\s*(?:[~～至—–]|-)\s*(?P<v2>\d+(?:\.\d+)?))?\s*%"
)


def _digits(value: str) -> int:
    return int(str(value).translate(_DATE_CHAR_MAP))


def _parse_iso_date(value: Any) -> date | None:
    text = str(value or "").strip()
    m = re.match(r"^(\d{4})-(\d{1,2})-(\d{1,2})", text)
    if not m:
        return None
    try:
        return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        return None


def _iter_date_matches(text: str):
    """按 中文年月日 / 分隔符 / 紧凑 8 位 三种写法找出互不重叠的日期候选。"""
    candidates: list[tuple[int, int, int, int, int, str]] = []  # start,end,y,m,d,precision
    for m in _YMD_CN_RE.finditer(text):
        y, mo = _digits(m.group(1)), _digits(m.group(2))
        if m.group(3) is not None:
            d, precision = _digits(m.group(3)), "day"
        else:
            d, precision = 0, "month"
        candidates.append((m.start(), m.end(), y, mo, d, precision))
    for m in _YMD_SEP_RE.finditer(text):
        candidates.append((m.start(), m.end(), _digits(m.group(1)), _digits(m.group(2)), _digits(m.group(3)), "day"))
    for m in _YMD_COMPACT_RE.finditer(text):
        candidates.append((m.start(), m.end(), int(m.group(1)), int(m.group(2)), int(m.group(3)), "day"))
    candidates.sort(key=lambda c: (c[0], -(c[1] - c[0])))
    chosen: list[tuple[int, int, int, int, int, str]] = []
    last_end = -1
    for cand in candidates:
        if cand[0] < last_end:
            continue
        chosen.append(cand)
        last_end = cand[1]
    return chosen


def _classify_date(text: str, start: int, end: int, line_start: int, line_end: int) -> tuple[str, str]:
    """判断日期在文本中的语义：expiry（有效期类）/ other（签发、生产等非效期）/ unknown。"""
    suffix = text[end:min(line_end, end + 10)]
    prefix = text[max(line_start, start - 36):start]
    cut = max(prefix.rfind(ch) for ch in "，,；;。|")
    if cut >= 0:
        prefix = prefix[cut + 1:]
    # 1) “A 至 B / A ~ B”：前一个日期是区间起点，不是到期日
    #    注意连接词后必须紧跟日期数字；“2026-04-01到期”的“到期”不是区间连接词
    if re.match(r"^\s*(?:至|到|~|～|—|–)\s*(?=[0-9OolI])", suffix):
        return "other", "起始"
    # 2) “2026-04-01 到期 / 失效 / 前有效”：日期后紧跟效期词
    if re.match(r"^\s*(?:前)?\s*(?:到期|过期|失效|截止|有效|止)", suffix):
        return "expiry", "到期"
    low_prefix = prefix.lower()
    best: tuple[int, int, str, str] | None = None  # (end_pos, length, kind, keyword)

    def _scan(keywords: list[str], kind: str) -> None:
        nonlocal best
        for kw in keywords:
            idx = low_prefix.rfind(kw.lower())
            if idx < 0:
                continue
            endpos = idx + len(kw)
            if best is None or endpos > best[0] or (endpos == best[0] and len(kw) > best[1]):
                best = (endpos, len(kw), kind, kw)

    _scan(_EXPIRY_KEYWORDS_SORTED, "expiry")
    _scan(_OTHER_KEYWORDS_SORTED, "other")
    if best is not None and best[2] == "expiry":
        return "expiry", best[3]
    # 3) “……至 2026-12-31”：日期前是区间终点连接词（“有效期：A 至 B”里的 B）
    if re.search(r"(?:至|到|~|～|—|–)\s*[：:]?\s*$", prefix):
        return "expiry", "至"
    if best is not None:
        return best[2], best[3]
    # 4) 竖排证件：标签单独一行、日期单独下一行
    line_text = text[line_start:line_end]
    residual = (line_text[:start - line_start] + line_text[end - line_start:]).strip(" \t：:，,。.;；|-—_")
    if not residual and line_start > 0:
        prev_end = line_start - 1
        prev_start = text.rfind("\n", 0, prev_end) + 1
        prev_line = text[prev_start:prev_end].strip().lower()
        if prev_line and len(prev_line) <= 16:
            for kw in _EXPIRY_KEYWORDS_SORTED:
                if kw.lower() in prev_line:
                    return "expiry", kw
            for kw in _OTHER_KEYWORDS_SORTED:
                if len(kw) > 1 and kw.lower() in prev_line:
                    return "other", kw
    return "unknown", ""


def extract_dates(text: str, reference_date: date, near_days: int = DEFAULT_NEAR_EXPIRY_DAYS) -> list[dict]:
    """提取文本中所有日期并标注语义、剩余天数与效期状态。"""
    norm = unicodedata.normalize("NFKC", str(text or ""))
    tokens: list[dict] = []
    for start, end, y, mo, d, precision in _iter_date_matches(norm):
        try:
            if precision == "month":
                if not (1900 <= y <= 2100 and 1 <= mo <= 12):
                    continue
                d = calendar.monthrange(y, mo)[1]
            parsed = date(y, mo, d)
        except ValueError:
            continue
        if not (1900 <= parsed.year <= 2100):
            continue
        line_start = norm.rfind("\n", 0, start) + 1
        line_end = norm.find("\n", end)
        if line_end < 0:
            line_end = len(norm)
        kind, label = _classify_date(norm, start, end, line_start, line_end)
        tokens.append(
            {
                "raw": norm[start:end].strip(),
                "date": parsed.isoformat(),
                "precision": precision,
                "kind": kind,
                "label": label,
                "days_left": None,
                "status": "ignored",
                "compared": False,
            }
        )
    has_labeled_expiry = any(t["kind"] == "expiry" for t in tokens)
    for tok in tokens:
        # 存在明确标注的有效期时只比对有效期；完全没有标注时退而比对全部“未标注”日期供人工参考
        tok["compared"] = (tok["kind"] == "expiry") if has_labeled_expiry else (tok["kind"] == "unknown")
        if not tok["compared"]:
            continue
        days_left = (date.fromisoformat(tok["date"]) - reference_date).days
        tok["days_left"] = days_left
        if days_left < 0:
            tok["status"] = "expired"
        elif days_left <= near_days:
            tok["status"] = "near_expiry"
        else:
            tok["status"] = "valid"
    return tokens


def _fmt_num(value: float) -> str:
    f = float(value)
    if f.is_integer():
        return str(int(f))
    return f"{f:.4f}".rstrip("0").rstrip(".")


def extract_metrics(text: str) -> list[dict]:
    """提取温度（℃ / °F）与湿度（%RH，或“湿度…%”）读数，支持 18~26℃ 形式的范围值。"""
    norm = unicodedata.normalize("NFKC", str(text or ""))
    found: list[tuple[int, dict]] = []
    for m in _TEMP_RE.finditer(norm):
        unit_raw = m.group("unit").lower()
        unit = "℃" if ("c" in unit_raw or "摄氏" in unit_raw) else "℉"
        v1 = float(m.group("v1"))
        v2 = float(m.group("v2")) if m.group("v2") is not None else None
        value = f"{_fmt_num(v1)}~{_fmt_num(v2)}" if v2 is not None else _fmt_num(v1)
        found.append(
            (
                m.start(),
                {
                    "name": "温度",
                    "value": value,
                    "min": v1,
                    "max": v2,
                    "unit": unit,
                    "raw": m.group(0).strip(),
                },
            )
        )
    rh_spans: list[tuple[int, int]] = []
    for m in _HUMIDITY_RH_RE.finditer(norm):
        rh_spans.append((m.start(), m.end()))
        v1 = float(m.group("v1"))
        v2 = float(m.group("v2")) if m.group("v2") is not None else None
        value = f"{_fmt_num(v1)}~{_fmt_num(v2)}" if v2 is not None else _fmt_num(v1)
        found.append(
            (
                m.start(),
                {"name": "湿度", "value": value, "min": v1, "max": v2, "unit": "%RH", "raw": m.group(0).strip()},
            )
        )
    # 未带 RH 的百分数：仅在“湿度 / 相对湿度”附近出现时才视为湿度，避免误把合格率当湿度
    for kw in re.finditer(r"(?:相对)?湿度", norm):
        tail = norm[kw.end():kw.end() + 16]
        m = re.match(r"^[^%\d]{0,8}?" + _PLAIN_PERCENT_RE.pattern, tail)
        if not m:
            continue
        abs_start = kw.end() + m.start()
        abs_end = kw.end() + m.end()
        if any(abs_start < e and abs_end > s for s, e in rh_spans):
            continue
        if any(abs_start == pos for pos, _ in found):
            continue
        v1 = float(m.group("v1"))
        v2 = float(m.group("v2")) if m.group("v2") is not None else None
        value = f"{_fmt_num(v1)}~{_fmt_num(v2)}" if v2 is not None else _fmt_num(v1)
        found.append(
            (
                abs_start,
                {"name": "湿度", "value": value, "min": v1, "max": v2, "unit": "%", "raw": norm[abs_start:abs_end].strip()},
            )
        )
    found.sort(key=lambda pair: pair[0])
    return [item for _, item in found]


def format_metric(metric: dict) -> str:
    return f"{metric['name']} {metric['value']}{metric['unit']}"


def _truncate(text: str, limit: int) -> str:
    text = str(text or "").strip()
    if len(text) <= limit:
        return text
    return text[:limit].rstrip() + "…（已截断）"


def verify_expiry(text: str, reference_date: date, near_days: int = DEFAULT_NEAR_EXPIRY_DAYS) -> dict:
    """对 OCR 文本做效期核验，返回结构化结果与规范备注文本 note。"""
    ref = reference_date
    tokens = extract_dates(text, ref, near_days)
    metrics = extract_metrics(text)
    compared = [t for t in tokens if t["compared"]]
    expired = [t for t in compared if t["status"] == "expired"]
    near = [t for t in compared if t["status"] == "near_expiry"]
    valid = [t for t in compared if t["status"] == "valid"]

    alerts: list[dict] = []
    for tok in sorted(expired, key=lambda t: (t["days_left"], t["date"])):
        marker = f"【AI 核验预警：识别到日期 {tok['date']} 已过期】"
        detail = f"（对照检查日期 {ref.isoformat()}，已过期 {abs(int(tok['days_left']))} 天）"
        alerts.append({"level": "expired", "text": marker, "detail": detail, "date": tok["date"], "days_left": tok["days_left"], "label": tok["label"]})
    for tok in sorted(near, key=lambda t: (t["days_left"], t["date"])):
        marker = f"【临期提醒：{tok['date']} 即将到期】"
        if tok["days_left"] == 0:
            detail = f"（对照检查日期 {ref.isoformat()}，今日到期）"
        else:
            detail = f"（对照检查日期 {ref.isoformat()}，剩余 {int(tok['days_left'])} 天）"
        alerts.append({"level": "near_expiry", "text": marker, "detail": detail, "date": tok["date"], "days_left": tok["days_left"], "label": tok["label"]})

    if expired:
        overall = "expired"
        governing = sorted(expired, key=lambda t: (t["days_left"], t["date"]))[0]
    elif near:
        overall = "near_expiry"
        governing = sorted(near, key=lambda t: (t["days_left"], t["date"]))[0]
    elif valid:
        overall = "valid"
        governing = sorted(valid, key=lambda t: (t["days_left"], t["date"]))[0]
        alerts.append(
            {
                "level": "valid",
                "text": f"【效期核验通过：{governing['date']} 在有效期内】",
                "detail": f"（对照检查日期 {ref.isoformat()}，剩余 {int(governing['days_left'])} 天）",
                "date": governing["date"],
                "days_left": governing["days_left"],
                "label": governing["label"],
            }
        )
    else:
        overall = "unknown"
        governing = None
        alerts.append({"level": "unknown", "text": "【未识别到明确的有效期日期，请人工核对】", "detail": "", "date": "", "days_left": None, "label": ""})

    note_lines: list[str] = []
    for alert in alerts:
        note_lines.append(alert["text"] + alert["detail"])
    if tokens:
        parts = []
        for tok in tokens:
            tag = tok["label"] or ("未标注" if tok["kind"] == "unknown" else "非效期")
            parts.append(f"{tok['date']}（{tag}）")
        note_lines.append("识别日期：" + "；".join(parts))
    if metrics:
        note_lines.append("识别指标：" + "；".join(format_metric(m) for m in metrics))
    cleaned_text = str(text or "").strip()
    if cleaned_text:
        note_lines.append("OCR 原文：")
        note_lines.append(_truncate(cleaned_text, MAX_OCR_VERIFY_TEXT))
    else:
        note_lines.append("OCR 原文：（未识别到文字）")
    note = "\n".join(note_lines).strip()
    return {
        "mode": "ocr_verify",
        "engine": "rapidocr",
        "reference_date": ref.isoformat(),
        "near_expiry_days": near_days,
        "expiry_status": overall,
        "governing_date": governing["date"] if governing else "",
        "days_left": governing["days_left"] if governing else None,
        "alerts": alerts,
        "dates": tokens,
        "metrics": metrics,
        "ocr_text": cleaned_text,
        "note": note,
    }


def build_ocr_verify_analysis(ocr: dict, reference_date: date, near_days: int = DEFAULT_NEAR_EXPIRY_DAYS) -> dict:
    """把 RapidOCR 结果包装为场景 A 的完整分析结果。"""
    result = verify_expiry(str(ocr.get("text") or ""), reference_date, near_days)
    result["confidence"] = ocr.get("confidence", 0.0)
    result["blocks"] = ocr.get("blocks", [])
    result["ocr_elapsed_ms"] = ocr.get("elapsed_ms", 0)
    return result


# =========================================================================== 场景 B / C：视觉模型分析
def _analyze_vision_defect(raw: bytes, settings: dict, raw_text: str, started: float) -> tuple[dict, str]:
    image_b64, img_info = prepare_image_for_ollama(raw, OLLAMA_MAX_IMAGE_SIDE)
    model = resolve_vision_model(settings)
    standard = str(raw_text or "").strip()
    user_text = (
        "【检查标准原文】\n"
        + (standard or "（未提供检查标准原文，请按制造业 6S 与现场质量审核通用要求审视照片。）")
        + "\n\n请对照上述检查标准审视这张现场照片，并按要求给出简洁、规范的审核结论。"
    )
    content = ollama_chat(settings, model, settings["prompt_vision"], user_text, image_b64, num_predict=320)
    note = _truncate(clean_model_output(content, single_line=True), MAX_VISION_TEXT)
    if not note:
        raise ServiceError("视觉模型返回了空内容，请重试或更换多模态模型。", 502, "empty_model_output")
    analysis = {
        "mode": "vision_defect",
        "engine": "ollama",
        "model": model,
        "standard_text": standard,
        "image": img_info,
        "raw_output": str(content or "")[:4000],
        "note": note,
    }
    return analysis, note


def _analyze_transcribe_fast(ocr: dict, started: float) -> tuple[dict, str]:
    text = str(ocr.get("text") or "").strip()
    if text:
        note = _truncate(text, MAX_TRANSCRIBE_TEXT)
    else:
        note = "【AI-OCR 未识别到清晰文字，建议切换为“纸质记录深度识别（视觉大模型）”，或人工录入】"
    analysis = {
        "mode": "record_transcribe",
        "engine": "rapidocr",
        "deep": False,
        "confidence": ocr.get("confidence", 0.0),
        "ocr_text": text,
        "blocks": ocr.get("blocks", []),
        "ocr_elapsed_ms": ocr.get("elapsed_ms", 0),
        "note": note,
    }
    return analysis, note


def _analyze_transcribe_deep(raw: bytes, settings: dict, raw_text: str, started: float) -> tuple[dict, str]:
    image_b64, img_info = prepare_image_for_ollama(raw, OLLAMA_MAX_IMAGE_SIDE)
    model = resolve_vision_model(settings)
    user_text = "请识别并转录这张纸质记录 / 表单照片中的全部内容，按要求整理输出。"
    standard = str(raw_text or "").strip()
    if standard:
        user_text += "\n\n【所属检查项标准，仅作术语参考】\n" + _truncate(standard, 500)
    content = ollama_chat(settings, model, settings["prompt_transcribe"], user_text, image_b64, num_predict=1024)
    note = _truncate(clean_model_output(content, single_line=False), MAX_TRANSCRIBE_TEXT)
    if not note:
        raise ServiceError("视觉模型返回了空内容，请重试或更换多模态模型。", 502, "empty_model_output")
    analysis = {
        "mode": "record_transcribe",
        "engine": "ollama",
        "deep": True,
        "model": model,
        "image": img_info,
        "raw_output": str(content or "")[:4000],
        "note": note,
    }
    return analysis, note


# =========================================================================== 状态检测
def get_status(storage: Storage) -> dict:
    """检测 RapidOCR 与 Ollama 是否就绪，并返回本机已下载模型列表。

    Ollama 探测（成功或失败）结果缓存 15 秒：Ollama 未启动时 localhost 双栈连接超时约 2–4 秒，
    不应在每次页面挂载/打开设置时重复等待；设置保存后按新 URL 自然切换到新的缓存键。
    """
    settings = load_settings(storage)
    engine, ocr_error = get_ocr_engine()
    rapidocr_ready = engine is not None
    cache_key = (str(Path(storage.root).resolve()), settings["ollama_url"])
    now = time.monotonic()
    cached = None
    with _STATUS_CACHE_LOCK:
        hit = _STATUS_CACHE.get(cache_key)
        if hit is not None and now - hit[0] < _STATUS_CACHE_TTL:
            cached = hit
    if cached is not None:
        _, ollama_online, cached_models, ollama_error = cached
        models = [dict(m) for m in cached_models]
    else:
        ollama_online = False
        ollama_error = ""
        models = []
        try:
            models = fetch_ollama_models(settings["ollama_url"], timeout=1.2)
            ollama_online = True
        except ServiceError as exc:
            ollama_error = exc.message
        with _STATUS_CACHE_LOCK:
            _STATUS_CACHE[cache_key] = (time.monotonic(), ollama_online, [dict(m) for m in models], ollama_error)
    for model in models:
        model["vision"] = is_vision_model(model)
    names = [m["name"] for m in models]
    vision_names = [m["name"] for m in models if m["vision"]]
    recommended = pick_recommended_model(vision_names)
    configured = str(settings.get("vision_model") or "").strip()
    if configured:
        current = configured
        installed = _model_matches(configured, names)
    else:
        current = recommended
        installed = bool(current)
    return {
        "rapidocr_ready": rapidocr_ready,
        "rapidocr_version": _OCR_VERSION,
        "rapidocr_error": ocr_error,
        "ollama_online": ollama_online,
        "ollama_url": settings["ollama_url"],
        "ollama_error": ollama_error,
        "models": models,
        "model_names": names,
        "vision_models": vision_names,
        "recommended_model": recommended,
        "current_model": current,
        "model_installed": installed,
        "busy": _AI_LOCK.locked(),
        "image_max_side": OLLAMA_MAX_IMAGE_SIDE,
        "settings": settings,
    }


# =========================================================================== 记录照片识别入口
def _item_standard_text(item: dict | None) -> str:
    if not isinstance(item, dict):
        return ""
    raw = str(item.get("raw_text") or "").strip()
    if raw:
        return raw
    return "\n".join(str(s.get("text") or "") for s in (item.get("sub_items") or []) if isinstance(s, dict))


def _resolve_target(record: dict, target_type: str, photo_id: str, nc_id: str = "", item_no: Any = None) -> tuple[dict, dict, str, dict]:
    """在规范记录中定位待分析的目标（NC 卡片或检查项）及其照片、标准原文。"""
    if target_type == "nc":
        nc_id = str(nc_id or "").strip()
        if not nc_id:
            raise ValidationError("识别 NC 照片时缺少 nc_id。")
        nc = next((n for n in record.get("nc_records", []) if isinstance(n, dict) and n.get("nc_id") == nc_id), None)
        if nc is None:
            raise NotFoundError(f"未找到 NC 卡片：{nc_id}")
        photo_lists = [nc.get("photos_before") or []]
        rect = nc.get("rectification")
        if isinstance(rect, dict):
            photo_lists.append(rect.get("photos_after") or [])
        photo = next((p for lst in photo_lists for p in lst if isinstance(p, dict) and p.get("id") == photo_id), None)
        if photo is None:
            raise NotFoundError(f"NC 卡片 {nc_id} 中未找到照片：{photo_id}")
        item = next((it for it in record.get("checklist_items", []) if it.get("item_no") == nc.get("linked_item_no")), None)
        raw_text = _item_standard_text(item) if item else str(nc.get("description") or "")
        target_info = {
            "type": "nc",
            "nc_id": nc_id,
            "item_no": nc.get("linked_item_no"),
            "sub_id": nc.get("linked_sub_id") or "",
            "label": nc_id,
        }
        return nc, photo, raw_text, target_info

    if target_type == "item":
        try:
            item_no_int = int(item_no)
        except (TypeError, ValueError) as exc:
            raise ValidationError("识别检查项照片时缺少合法的 item_no。") from exc
        item = next((it for it in record.get("checklist_items", []) if isinstance(it, dict) and it.get("item_no") == item_no_int), None)
        if item is None:
            raise NotFoundError(f"未找到检查项：{item_no_int}")
        photo = next((p for p in (item.get("photos") or []) if isinstance(p, dict) and p.get("id") == photo_id), None)
        if photo is None:
            raise NotFoundError(f"检查项 {item_no_int} 中未找到照片：{photo_id}")
        target_info = {"type": "item", "item_no": item_no_int, "label": f"检查项 {item_no_int}"}
        return item, photo, _item_standard_text(item), target_info

    raise ValidationError("target_type 只能是 nc 或 item。")


def _locate_saved_photo(record: dict, target_info: dict, photo_id: str) -> dict | None:
    if target_info["type"] == "nc":
        nc = next((n for n in record.get("nc_records", []) if n.get("nc_id") == target_info.get("nc_id")), None)
        if not nc:
            return None
        lists = [nc.get("photos_before") or [], ((nc.get("rectification") or {}).get("photos_after") or [])]
    else:
        item = next((it for it in record.get("checklist_items", []) if it.get("item_no") == target_info.get("item_no")), None)
        if not item:
            return None
        lists = [item.get("photos") or []]
    for lst in lists:
        for p in lst:
            if isinstance(p, dict) and p.get("id") == photo_id:
                return p
    return None


def analyze_record_photo(storage: Storage, record_id: str, payload: dict) -> dict:
    """对记录中已上传的某张照片运行指定（或自动推荐）识别模式，写入参考字段并保存。

    只修改目标对象的 ai_ocr_note / ai_vision_note 以及照片自身的 ai_modes / ai_updated_at，
    其余人工字段保持原样（最终仍经 normalize_record 规范化）。
    """
    if not isinstance(payload, dict):
        raise ValidationError("请求体格式不正确。")
    started = time.perf_counter()
    record = storage.get_record(record_id)
    target_type = str(payload.get("target_type") or "").strip().lower()
    photo_id = str(payload.get("photo_id") or "").strip()
    requested_mode = str(payload.get("mode") or "auto").strip().lower() or "auto"
    deep = bool(payload.get("deep"))
    if not photo_id:
        raise ValidationError("缺少 photo_id。")
    if requested_mode != "auto" and requested_mode not in AI_MODES:
        raise ValidationError("不支持的识别模式：" + requested_mode + "。可选 ocr_verify / vision_defect / record_transcribe / auto。")
    target, photo, raw_text, target_info = _resolve_target(record, target_type, photo_id, nc_id=str(payload.get("nc_id") or ""), item_no=payload.get("item_no"))
    recommendation = recommend_mode(raw_text)
    mode = recommendation["mode"] if requested_mode == "auto" else requested_mode
    if mode != "record_transcribe":
        deep = False
    raw = storage.read_photo_bytes(photo)
    if raw is None:
        raise NotFoundError(f"照片文件不存在：{photo.get('filename') or photo_id}，可能已被移动或删除。")
    settings = load_settings(storage)

    if mode == "ocr_verify":
        ocr = run_ocr(raw)
        reference = _parse_iso_date(record.get("meta", {}).get("check_date")) or date.today()
        analysis = build_ocr_verify_analysis(ocr, reference, int(settings.get("near_expiry_days") or DEFAULT_NEAR_EXPIRY_DAYS))
    elif mode == "record_transcribe":
        if deep:
            analysis, _note = _analyze_transcribe_deep(raw, settings, raw_text, started)
        else:
            ocr = run_ocr(raw)
            analysis, _note = _analyze_transcribe_fast(ocr, started)
    else:
        analysis, _note = _analyze_vision_defect(raw, settings, raw_text, started)

    field = AI_FIELD_BY_MODE[mode]
    note = str(analysis.get("note") or "").strip()
    modes = [m for m in (photo.get("ai_modes") or []) if isinstance(m, str) and m in AI_MODES]
    if mode not in modes:
        modes.append(mode)
    ai_updated_at = now_iso()

    def _apply_ai_result(latest: dict) -> dict:
        # 推理期间记录可能已被 PC 保存、手机回传或回执导入更新：基于最新磁盘记录只合并 AI 字段
        t_obj, p_obj, _, _ = _resolve_target(
            latest, target_type, photo_id,
            nc_id=str(payload.get("nc_id") or ""), item_no=payload.get("item_no"),
        )
        t_obj[field] = note
        p_modes = [m for m in (p_obj.get("ai_modes") or []) if isinstance(m, str) and m in AI_MODES]
        for m in modes:
            if m not in p_modes:
                p_modes.append(m)
        p_obj["ai_modes"] = p_modes
        p_obj["ai_updated_at"] = ai_updated_at
        return normalize_record(latest)

    saved = storage.mutate_record(record_id, _apply_ai_result)
    elapsed_ms = int((time.perf_counter() - started) * 1000)
    analysis["elapsed_ms"] = elapsed_ms
    saved_photo = _locate_saved_photo(saved, target_info, photo_id) or {}
    return {
        "ok": True,
        "record_id": record_id,
        "mode": mode,
        "mode_label": MODE_LABELS.get(mode, mode),
        "requested_mode": requested_mode,
        "recommended_mode": recommendation["mode"],
        "recommend_reason": recommendation["reason"],
        "deep": deep,
        "field": field,
        "note": note,
        "photo_id": photo_id,
        "photo": saved_photo,
        "target": target_info,
        "analysis": analysis,
        "record": saved,
        "elapsed_ms": elapsed_ms,
    }


# 延迟导入，避免与 services.domain 的模块加载顺序产生循环依赖
from services.domain import normalize_record  # noqa: E402  (placed at bottom intentionally)
