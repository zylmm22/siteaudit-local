# SiteAudit Local 架构与扩展开发指南

本文档面向开发者，说明 `SiteAudit Local v1.1.0` 的系统架构、模块划分、核心数据模型、API 路由分组、安全并发设计、扩展开发方式及质量检查工具链。

---

## 技术栈

* **后端**：FastAPI + Uvicorn（Python 3.11+）
* **数据库**：SQLite（`data/siteaudit.db`），启用 WAL 模式、线程局部连接池与自动 Schema 迁移
* **前端**：Vue 3（Options API）+ 原生 CSS（`static/js/app.js`、`static/js/offline.js`、`static/css/style.css`、`templates/index.html`、`templates/offline.html`），**运行期无需构建工具**
* **文档导出**：`python-docx` + LibreOffice（可选，用于 `.docx` 无损转 `.pdf`）
* **离线 AI / OCR**：`rapidocr-onnxruntime` + 本地 Ollama（`qwen2.5vl:7b` / `qwen3.5:9b`）
* **插件机制**：基于 `extensions/base.py` 与 `extensions/registry.py` 提供的 `AuditExtension` 协议
* **质量与工程工具链**：`pyproject.toml`（Ruff / Pytest / Coverage）、`package.json` + `eslint.config.mjs`（仅开发期前端 JS 检查）、`.github/workflows`（CI）

---

## 目录结构

```text
siteaudit-local/
├── app.py                        # FastAPI 应用入口、中间件（CSRF / 限流）与路由注册
├── config.py                     # 全局配置（路径、AI 参数、上传与限流策略）
├── start.bat / start.sh          # Windows / macOS / Linux 一键启动脚本
├── requirements.txt              # 运行依赖声明
├── requirements.lock.txt         # 精确锁定的运行依赖版本
├── requirements-dev.txt          # 测试与开发依赖（pytest / ruff 等）
├── pyproject.toml                # Ruff、Pytest 与 Coverage 配置
├── package.json                  # 开发期可选 ESLint 脚本（非运行依赖）
├── eslint.config.mjs             # 前端 JS ESLint 规则配置
├── .github/
│   └── workflows/                # GitHub Actions 自动化 CI 检查工作流
├── services/                     # 业务逻辑与基础设施服务层
│   ├── db.py                     # 数据库连接管理、WAL 配置、Schema 迁移与事务封装
│   ├── ai_service.py             # 本地 AI（Ollama）与 RapidOCR 集成（线程安全懒加载）
│   ├── export_service.py         # Word (.docx) / LibreOffice PDF 导出服务
│   └── offline_html_service.py   # 独立单文件远程离线任务 HTML 生成与回传解析
├── extensions/                   # 插件扩展框架
│   ├── base.py                   # AuditExtension 抽象基类与 HookContext 定义
│   └── registry.py               # 扩展注册中心
├── templates/                    # HTML 模板（index.html / offline.html）
├── static/                       # 前端静态资源（Vue 3 业务代码、样式、PWA 脚本）
├── tests/                        # 自动化测试套件（pytest）
├── scripts/                      # 辅助工具与维护脚本
└── data/                         # 运行期本地数据目录（Git 忽略，含 siteaudit.db 与 uploads/）
```

---

## 核心数据模型

核心持久化数据存放在 `data/siteaudit.db`：

| 数据表          | 用途说明                                                     |
| :-------------- | :----------------------------------------------------------- |
| `audits`        | 检查单主表（工程纪要编号、智能标题、区域/设备、整体状态流转、时间戳） |
| `audit_items`   | 检查单下的问题条目明细（问题分类、严重程度、描述、整改要求、单条状态等） |
| `rectify_logs`  | 整改与复查过程流水记录                                       |
| `attachments`   | 问题图片、整改对比图等附件元数据（对应 `data/uploads/` 下按校验规则存储的文件） |
| `audit_history` | 操作审计轨迹日志                                             |
| `sync_inbox`    | 手机离线端局域网推送或离线数据包导入的待审收件箱             |

---

## API 路由分组

后端接口统一挂载于 `app.py`，按业务域划分为以下路由组：

* `/api/audits`：检查单列表、详情、创建、编辑、归档与状态流转
* `/api/items`：问题条目的增删改查与排序
* `/api/rectify`：整改反馈提交、复查闭环与历史记录查询
* `/api/export`：Word（`.docx`）与 PDF 归档文件生成与下载
* `/api/ai`：本地 OCR 识图、多模态图片分析、问题润色与整改建议生成
* `/api/offline`：手机 PWA 离线数据包导入、局域网收件箱同步、远程单文件离线任务 HTML 生成与回传
* `/api/extensions`：已注册扩展元信息查询与扩展能力调度
* `/api/health`：服务健康状态与本地组件可用性检查

---

## 扩展开发指南

系统通过 `extensions/base.py` 与 `extensions/registry.py` 提供非侵入式扩展机制，便于在不改动核心业务的前提下增加自定义导出格式或工作流钩子。

### 1. 编写自定义扩展

继承 `AuditExtension` 并实现需要的钩子方法：

```python
from extensions.base import AuditExtension, HookContext


class CustomAuditExtension(AuditExtension):
    name = "custom-audit-ext"
    version = "1.0.0"

    def on_after_audit_create(self, ctx: HookContext) -> None:
        # 在创建检查单后执行自定义逻辑
        pass
```

### 2. 注册扩展

在应用初始化阶段（如 `app.py`）将扩展实例注册到注册中心：

```python
from extensions.registry import registry

registry.register(CustomAuditExtension())
```

---

## 安全与并发机制

* **CSRF 防护**：所有写操作接口均经过 HMAC-SHA256 签名校验。
* **请求限流**：基于客户端 IP 对高开销接口（AI 推理、报告导出、离线同步等）实施速率限制。
* **文件上传与路径防护**：限制单文件大小，校验上传图片的文件头魔数（Magic Bytes），并对所有文件访问执行路径穿越（Path Traversal）校验。
* **SQLite 并发控制**：开启 `WAL` 日志模式与线程局部连接池，写事务统一使用 `BEGIN IMMEDIATE` 避免锁竞争。
* **模型懒加载锁**：AI / OCR 组件使用 `threading.Lock` 保证多线程并发请求下的安全初始化。

---

## 测试、代码规范与 CI

### 1. 安装开发依赖

```bash
pip install -r requirements-dev.txt
```

### 2. 运行测试与覆盖率统计

测试范围与覆盖率配置定义在 `pyproject.toml`（`source = ["app", "config", "services", "extensions"]`）：

```bash
pytest tests/ -v --cov=app --cov=config --cov=services --cov=extensions
```

### 3. 代码风格检查

* **Python（Ruff，配置见 `pyproject.toml`）**：
  ```bash
  ruff check .
  ```
* **前端 JS（ESLint，配置见 `eslint.config.mjs`，仅开发期需要 Node.js）**：
  ```bash
  npm install
  npm run lint:js
  ```

### 4. 持续集成（CI）

仓库已在 `.github/workflows/` 下配置自动化 CI 工作流，推送或提交 PR 时自动执行测试与代码规范检查。
