# 第 3 阶段：本地离线 AI 辅助（已实现）

> 状态：**已实现并验收**（v0.3.0）。本目录保留最初的设计概览；实际代码不在 `extensions/` 下，而是按阶段直接集成到主程序，详见根目录 `ARCHITECTURE.md` 第 16 节与 `AI_OFFLINE_TEST.md`。

## 实际代码位置

| 模块 | 位置 |
|---|---|
| AI 引擎（RapidOCR、效期/指标解析、Ollama 客户端、设置、全局串行锁、记录照片识别入口） | `services/ai_service.py` |
| REST 路由 `/api/ai/*` | `services/ai_routes.py`（`app.py::create_app()` 通过 `include_router(build_ai_router(storage))` 挂载） |
| 前端 AI 公共工具（模式定义、推荐镜像、待分析照片收集、告警解析） | `static/js/ai-shared.js` |
| 顶部状态/设置栏与批量进度 | `static/js/components/ai-console.js` |
| 只读 AI 参考区与一键采纳 | `static/js/components/ai-note.js` |
| 检查项/NC 照片识图、过期一键转不符合、批量中断重试 | `static/js/components/record-editor.js`、`nc-card.js` |
| 样式 | `static/css/ai.css` |
| 自动化测试（30 项，含真实 RapidOCR） | `tests/test_ai_service.py` |
| Ollama 安装、模型拉取、三张照片断网实测指南 | `AI_OFFLINE_TEST.md` |

## 实际接口（任务书指定）

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/ai/status` | RapidOCR 就绪、Ollama 在线、`/api/tags` 模型列表、推荐/当前模型、当前设置、忙状态 |
| GET | `/api/ai/settings` | 读取 AI 设置与默认 Prompt |
| PUT | `/api/ai/settings` | 局部更新设置（仅允许本机回环 Ollama 地址） |
| POST | `/api/ai/recommend` | 根据检查项标准原文推荐模式（`ocr_verify` / `vision_defect` / `record_transcribe`） |
| POST | `/api/ai/analyze` | 对记录中某张照片运行指定或自动推荐模式，写入 `ai_ocr_note` / `ai_vision_note` 只读参考字段并保存，返回完整规范记录 |

最初预留的 `/api/phase3/ocr`、`/api/phase3/vision-describe`、`/api/phase3/apply-note` 已由上述更完整的 `/api/ai/*` 取代；一键采纳在前端完成（修改人工字段后走既有 `PUT /api/records/{id}`）。

## 设计原则（已落实）

- **纯离线**：RapidOCR 本地 ONNX 推理；视觉分析仅访问 `localhost / 127.0.0.1 / [::1]` 上的本机 Ollama，`httpx trust_env=False` 不走系统代理；设置页拒绝非回环地址。
- **8GB 显存保护**：后端 `_AI_LOCK` 全局串行 + 前端批量逐张串行；图片送入 Ollama 前缩放至最长边 ≤1280px JPEG；单张超时与不可用快速失败。
- **AI 只产生建议**：只写 `ai_ocr_note` / `ai_vision_note` 与照片 `ai_modes/ai_updated_at`，绝不自动覆盖 `description`、`record_summary`、`severity`、`review` 等人工结论字段；审核员点击“覆盖填入描述 / 追加到描述末尾”或“疑似超期，一键转为不符合并生成 NC”后才写入人工字段。
- **向后兼容**：`schema_version` 仍为 `1.0`；第 1、2 阶段功能与测试全部保持通过（合计 63 passed）。
