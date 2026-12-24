# 后续阶段扩展目录

本目录用于第 2~4 阶段模块化迭代，**当前不被 `app.py` 导入**，不会影响第 1 阶段功能。

| 目录 | 阶段 | 内容 |
|---|---|---|
| `phase2_pwa/` | 第 2 阶段（**已实现**） | 设计概览与验收对照；实际代码在 `static/mobile/`、`static/libs/`、`services/mobile_sync.py`、`services/https_cert.py`、`services/server_runner.py` |
| `phase3_ai/` | 第 3 阶段（预留） | 本地 OCR（rapidocr-onnxruntime）与 Ollama 视觉模型辅助描述 |
| `phase4_rectify/` | 第 4 阶段（预留） | 责任部门免安装双击打开的单文件 `rectify.html` 整改填报与回执 |

每个目录内 README 说明目标、接口契约、复用字段与验收要点。完整系统架构见根目录 `ARCHITECTURE.md` 第 11 节。
