# -*- coding: utf-8 -*-
"""SiteAudit Local 全局配置。

所有路径均相对于项目根目录解析，便于整个文件夹拷贝到其他 Windows 电脑后直接运行。
测试或高级用户可通过环境变量 SITE_AUDIT_DATA_DIR 指向独立的数据目录。
"""
from __future__ import annotations

import os
from pathlib import Path

APP_NAME = "SiteAudit Local"
APP_NAME_CN = "生产现场过程监督检查与整改闭环系统"
APP_VERSION = "0.4.0"
SCHEMA_VERSION = "1.0"
PHASE = "第 4 阶段（收官）：免安装整改网页、评审闭环与完整归档"

# 第 3 阶段：AI 识别模式（与 services/ai_service.py、static/js/ai-shared.js 保持一致）
AI_MODES = ("ocr_verify", "vision_defect", "record_transcribe")

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"
MOBILE_DIR = STATIC_DIR / "mobile"
WORD_TEMPLATE_PATH = BASE_DIR / "templates" / "check_record_template.docx"

# 数据目录：模板 / 记录 / 图片 / 导出缓存 / HTTPS 证书
DATA_DIR = Path(os.environ.get("SITE_AUDIT_DATA_DIR", str(BASE_DIR / "data"))).resolve()
CERT_DIR = DATA_DIR / "certs"

# 服务监听配置：默认绑定 0.0.0.0 以便手机通过局域网访问；仅本机使用可设 SITE_AUDIT_HOST=127.0.0.1
HOST = os.environ.get("SITE_AUDIT_HOST", "0.0.0.0")
HTTP_PORT = int(os.environ.get("SITE_AUDIT_PORT", "8000"))
PORT = HTTP_PORT  # 向后兼容第 1 阶段变量名
HTTPS_PORT = int(os.environ.get("SITE_AUDIT_HTTPS_PORT", "8443"))
HTTPS_ENABLED = os.environ.get("SITE_AUDIT_HTTPS", "1").strip().lower() not in ("0", "false", "off", "no")

# 上传大小限制（字节）
MAX_TEMPLATE_UPLOAD = 30 * 1024 * 1024
MAX_ARCHIVE_UPLOAD = 80 * 1024 * 1024
MAX_PHOTO_UPLOAD = 15 * 1024 * 1024
MAX_MOBILE_UPLOAD = 160 * 1024 * 1024
# 第 4 阶段：单个整改回执文件上限（含多张 Base64 压缩整改后照片）
MAX_RECEIPT_UPLOAD = 40 * 1024 * 1024

# 图片类型：Pillow 实际识别的格式 -> (扩展名, MIME)
ALLOWED_IMAGE_FORMATS = {
    "JPEG": ("jpg", "image/jpeg"),
    "PNG": ("png", "image/png"),
    "WEBP": ("webp", "image/webp"),
    "BMP": ("bmp", "image/bmp"),
    "GIF": ("gif", "image/gif"),
}
