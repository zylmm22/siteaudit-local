# -*- coding: utf-8 -*-
"""第 3 阶段：本地离线 AI 辅助路由（/api/ai/*）。

挂载方式（app.py）：
    from services.ai_routes import build_ai_router
    app.include_router(build_ai_router(storage))

接口一览：
    GET  /api/ai/status     RapidOCR / Ollama 就绪状态、已下载模型列表、当前模型
    GET  /api/ai/settings   读取 AI 设置（含默认 Prompt，便于前端“恢复默认”）
    PUT  /api/ai/settings   局部更新 AI 设置（仅允许本机回环 Ollama 地址）
    POST /api/ai/recommend  根据检查项标准原文推荐识别模式
    POST /api/ai/analyze    对记录中某张照片运行识别，写入 ai_ocr_note / ai_vision_note 并保存

所有处理函数均为同步 def，由 FastAPI 放入线程池执行；真正的推理在 ai_service 的全局锁内串行。
"""
from __future__ import annotations

from fastapi import APIRouter, Body

from services import ai_service
from services.errors import ValidationError
from services.storage import Storage


def build_ai_router(storage: Storage) -> APIRouter:
    router = APIRouter(prefix="/api/ai", tags=["本地离线 AI"])

    @router.get("/status")
    def ai_status():
        return ai_service.get_status(storage)

    @router.get("/settings")
    def ai_get_settings():
        return {"settings": ai_service.load_settings(storage), "defaults": ai_service.public_defaults()}

    @router.put("/settings")
    def ai_update_settings(payload: dict = Body(...)):
        settings = ai_service.update_settings(storage, payload)
        return {"ok": True, "settings": settings, "defaults": ai_service.public_defaults()}

    @router.post("/recommend")
    def ai_recommend(payload: dict = Body(...)):
        return ai_service.recommend_mode(str((payload or {}).get("raw_text") or ""))

    @router.post("/analyze")
    def ai_analyze(payload: dict = Body(...)):
        if not isinstance(payload, dict):
            raise ValidationError("请求体格式不正确。")
        record_id = str(payload.get("record_id") or "").strip()
        if not record_id:
            raise ValidationError("缺少 record_id。")
        return ai_service.analyze_record_photo(storage, record_id, payload)

    return router
