# -*- coding: utf-8 -*-
"""第 4 阶段：免安装整改分发包与整改回执路由。

挂载方式（app.py）：
    from services.rectify_routes import build_rectify_router
    app.include_router(build_rectify_router(storage))

接口：
    POST /api/export/rectify_html/{record_id}
        生成 100% 自包含的 整改任务_{record_id}.html（仅 pending / rejected 的 NC），
        响应为 text/html 附件下载。
    POST /api/records/{record_id}/rectify_receipts
        multipart/form-data，字段 files 可重复（支持一次多选多份 .json / .xml 回执），
        按 nc_id 智能合并 rectification 字段与整改后照片，返回逐份结果与更新后的完整记录。
"""
from __future__ import annotations

from fastapi import APIRouter, File, UploadFile
from fastapi.responses import Response
from starlette.concurrency import run_in_threadpool

from config import MAX_RECEIPT_UPLOAD
from services.errors import ServiceError, ValidationError
from services.receipts import merge_receipts
from services.rectify_export import rectify_html_filename, render_rectify_html
from services.storage import Storage, content_disposition


def build_rectify_router(storage: Storage) -> APIRouter:
    router = APIRouter(tags=["整改闭环（第 4 阶段）"])

    @router.post("/api/export/rectify_html/{record_id}")
    def export_rectify_html(record_id: str):
        record = storage.get_record(record_id)
        html = render_rectify_html(record, storage)
        filename = rectify_html_filename(record_id)
        return Response(
            content=html.encode("utf-8"),
            media_type="text/html; charset=utf-8",
            headers={
                "Content-Disposition": content_disposition(filename, f"rectify_task_{record_id}.html"),
                "Cache-Control": "no-store",
                "X-SiteAudit-Format": "rectify-html",
            },
        )

    @router.post("/api/records/{record_id}/rectify_receipts")
    async def import_rectify_receipts(record_id: str, files: list[UploadFile] = File(...)):
        storage.get_record(record_id)  # 校验记录存在
        if not files:
            raise ValidationError("请至少选择一份整改回执文件（.json / .xml）。")
        if len(files) > 50:
            raise ServiceError("单次导入的整改回执数量过多（上限 50 份）。", 413, "too_many_files")
        payload: list[tuple[str, bytes]] = []
        total = 0
        for upload in files:
            filename = upload.filename or "receipt.json"
            chunks: list[bytes] = []
            size = 0
            while True:
                chunk = await upload.read(1024 * 1024)
                if not chunk:
                    break
                size += len(chunk)
                if size > MAX_RECEIPT_UPLOAD:
                    raise ServiceError(
                        f"整改回执 {filename} 过大，单个文件上限为 {MAX_RECEIPT_UPLOAD // 1024 // 1024}MB。",
                        413,
                        "file_too_large",
                    )
                chunks.append(chunk)
            total += size
            if total > MAX_RECEIPT_UPLOAD * 2:
                raise ServiceError(
                    f"单次导入的整改回执总大小过大，上限为 {MAX_RECEIPT_UPLOAD * 2 // 1024 // 1024}MB。",
                    413,
                    "files_too_large",
                )
            payload.append((filename, b"".join(chunks)))
        return await run_in_threadpool(merge_receipts, storage, record_id, payload)

    return router
