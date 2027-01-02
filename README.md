# SiteAudit Local · 离线生产现场检查与整改闭环系统

![Version](https://img.shields.io/badge/Version-v1.1.0-0ea5e9?style=flat-square) ![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?style=flat-square&logo=python&logoColor=white) ![Platform](https://img.shields.io/badge/Platform-Windows%2011%20%7C%20macOS%20%7C%20Linux-4b5563?style=flat-square) ![Backend](https://img.shields.io/badge/Backend-FastAPI%20%2B%20Uvicorn-009688?style=flat-square&logo=fastapi&logoColor=white) ![Frontend](https://img.shields.io/badge/Frontend-Vue%203%20(No%20Build)-4FC08D?style=flat-square&logo=vue.js&logoColor=white) ![Offline AI](https://img.shields.io/badge/Offline%20AI-RapidOCR%20%2B%20Ollama-111827?style=flat-square) ![License](https://img.shields.io/badge/License-MIT-green?style=flat-square)

**纯本地运行、无需外网依赖的生产现场安全/质量/工艺巡检、问题整改与归档系统。** 面向内网涉密车间、无信号地下厂房、移动施工现场与跨区域离线协同场景设计。

[核心特性](#-核心特性) · [业务工作流](#-业务工作流) · [快速开始](#-快速开始) · [手机离线与远程任务](#-手机离线巡检与双通道同步) · [本地 AI](#-本地-ai-识图与文本润色可选) · [架构与安全](#-架构安全与扩展机制) · [开发与测试](#-开发测试与代码规范)

---

## 🌟 核心特性

| 能力维度                         | 说明                                                         |
| :------------------------------- | :----------------------------------------------------------- |
| **🔒 纯本地零外网依赖**           | 基于 **FastAPI + SQLite (WAL 模式) + Vue 3**，**运行时无需 Node.js 编译打包**，数据、照片与数据库全部落盘至本地 `data/` 目录，天然适配保密与内网环境。 |
| **📱 手机离线巡检 + 双通道回传**  | 提供独立离线 PWA 巡检端（`/offline`），支持 **Service Worker 离线缓存**、**IndexedDB 草稿持久化**、现场拍照与连号记录；支持局域网扫码直连同步与离线数据包（`GCJL-xxxx_offline_return.json`）导入。 |
| **📩 远程离线任务 HTML**          | 支持在桌面端导出独立单文件 HTML 任务包，通过微信/邮件/U盘发给外部/异地检查人员；对方在浏览器离线填写整改照片并回传 JSON，无需登录任何后台。 |
| **🤖 本地 AI 识图与润色（可选）** | 集成 **RapidOCR** 离线文字识别与本地 **Ollama** 多模态大模型（如 `qwen2.5vl:7b`、`qwen3.5:9b`），自动提取设备铭牌/巡检文字、生成问题描述与整改建议并润色专业术语。 |
| **🔄 单文件整改闭环工作流**       | 一份检查记录贯穿 **发现问题 ➔ 分派整改 ➔ 整改留痕 ➔ 复查闭环** 全生命周期，状态自动流转并留存完整审计轨迹（`rectify_logs` / `audit_history`）。 |
| **📄 智能标题与 Word / PDF 归档** | 自动规范化生成工程纪要编号（如 `GCJL-20260408-001`）与多维标题，一键导出双栏高保真 `.docx` 报告；本机安装 LibreOffice 后可直出 `.pdf`。 |
| **🧩 模块化与插件扩展**           | 服务层与数据层清晰解耦（`services/`），内置 `AuditExtension` 钩子协议（`extensions/`），支持按需扩展导出与工作流钩子，并配有完整的测试套件与 CI 检查。 |

---

## 🔄 业务工作流

```mermaid
flowchart LR
    A([现场巡检发起]) --> B{作业模式}
    B -->|桌面直录| C[桌面工作台录入问题与图片]
    B -->|手机无网巡检| D[手机 /offline PWA 离线采集]
    B -->|远程协同| E[导出单文件离线任务 HTML 发出]

    D -->|局域网直连| F[一键批量同步至桌面端]
    D -->|完全无网导出| G[生成 offline_return.json 导入桌面端]
    E -->|对方离线填报回传| G

    C --> H[问题清单与整改跟踪]
    F --> H
    G --> H

    H --> I{可选：本地 AI 辅助}
    I -->|RapidOCR / Ollama| J[铭牌识别 / 描述润色 / 建议生成]
    J --> H

    H --> K[整改留痕与复查闭环]
    K --> L([高保真 Word / PDF 归档])
```

---

## 🚀 快速开始

### 环境要求

* **操作系统**：Windows 11、macOS 或主流 Linux 发行版
* **Python**：`3.11+`（需支持 `venv`）
* **PDF 导出（可选）**：本机安装 [LibreOffice](https://www.libreoffice.org/) 后自动启用 `.docx` 转 `.pdf`
* **AI 能力（可选）**：[Ollama](https://ollama.com/) 与/或 `rapidocr-onnxruntime`

### 方式一：一键启动（推荐）

#### Windows（`start.bat`）

```bat
git clone https://github.com/zylmm22/siteaudit-local.git
cd siteaudit-local
start.bat
```

#### macOS / Linux（`start.sh`）

```bash
git clone https://github.com/zylmm22/siteaudit-local.git
cd siteaudit-local
chmod +x start.sh
./start.sh
```

两个脚本会自动完成：检测 Python 环境 ➔ 创建/激活 `.venv` 虚拟环境 ➔ 自动安装依赖（如缺失）➔ 初始化 `data/` 与 `data/uploads/` ➔ 检测端口占用并自动打开浏览器访问应用。

`start.sh` 支持通过环境变量自定义启动参数：

| 环境变量    | 默认值      | 说明                                               |
| :---------- | :---------- | :------------------------------------------------- |
| `HOST`      | `127.0.0.1` | 监听地址；如需局域网手机扫码直连，可设为 `0.0.0.0` |
| `PORT`      | `8000`      | 服务监听端口                                       |
| `AUTO_OPEN` | `1`         | 设为 `0` 可禁用启动后自动打开浏览器                |

示例（允许同局域网手机访问）：

```bash
HOST=0.0.0.0 PORT=8000 ./start.sh
```

### 方式二：手动安装与启动

```bash
# 1. 创建并激活虚拟环境
python -m venv .venv
# Windows PowerShell: .\.venv\Scripts\Activate.ps1
# macOS / Linux:      source .venv/bin/activate

# 2. 安装运行依赖（生产/复现环境可使用 requirements.lock.txt）
pip install -r requirements.txt
# 或精确锁定版本：pip install -r requirements.lock.txt

# 3. 启动服务（仅本机访问）
python -m uvicorn app:app --host 127.0.0.1 --port 8000

# 如需手机同一局域网扫码直连：
python -m uvicorn app:app --host 0.0.0.0 --port 8000
```

> **⚠️ 网络与安全提示**：本系统定位为单机或可信内网使用。仅在本机办公时建议绑定 `127.0.0.1`；仅在需要手机局域网直连时绑定 `0.0.0.0`，请勿将服务直接暴露在公网环境中。

---

## 📱 手机离线巡检与双通道同步

针对无网络、弱信号现场，系统提供独立 PWA 离线巡检端与远程任务包机制：

1. **连接与离线安装**：确保手机与电脑处于同一局域网（或电脑开启热点），在桌面端点击 **「手机离线采集」** 扫描二维码进入 `/offline` 页面，即可将其添加到手机主屏幕离线运行。
2. **现场零网络采集**：基于 **IndexedDB** 本地持久化草稿，支持连拍压缩、单条或多条暂存，断网、切换后台或刷新页面均不丢失数据。
3. **双通道回传桌面端**：
   * **通道 A · 局域网扫码直连**：回到有局域网覆盖区域后，在 `/offline` 一键推送至桌面端待收件箱（`sync_inbox`），审核后合并入库。
   * **通道 B · 离线数据包导入**：在完全无局域网环境下导出 `GCJL-xxxx_offline_return.json`（含编码图片与结构化记录），通过数据线/微信/U盘传回电脑后导入桌面工作台。
4. **远程离线任务 HTML**：桌面端可针对待检查或待整改记录生成**独立单文件 HTML 任务包**；异地/外协人员无需安装软件或登录系统，在手机或电脑浏览器中直接离线查看并回传照片与整改结果，导出 JSON 后即可回填主库。

详细测试与操作验证清单可参阅 [MOBILE_OFFLINE_TEST.md](./MOBILE_OFFLINE_TEST.md)。

---

## 🤖 本地 AI 识图与文本润色（可选）

系统未配置任何 AI 模型时仍可完整使用所有检查、整改与导出功能。如需启用本地智能辅助：

1. **安装本地 OCR（轻量纯 CPU 识图）**：

   ```bash
   pip install rapidocr-onnxruntime
   ```

2. **部署本地 Ollama 多模态大模型（可选）**：

   ```bash
   ollama pull qwen2.5vl:7b
   # 或按本机显存选择其他视觉/文本模型，如 qwen3.5:9b
   ```

3. **常用环境变量配置**（按需设置）：

   * `AI_BASE_URL`：Ollama 服务地址（默认 `http://127.0.0.1:11434`）
   * `AI_VL_MODEL`：视觉识别模型名称（如 `qwen2.5vl:7b`）
   * `AI_TEXT_MODEL`：文本润色与建议模型名称（如 `qwen3.5:9b`）
   * `AI_TIMEOUT`：单次推理超时时间（秒）
   * `AI_REQUEST_RETRIES`：推理失败重试次数

详细离线 AI 测试方法请参阅 [AI_OFFLINE_TEST.md](./AI_OFFLINE_TEST.md)。

---

## 🏗️ 架构、安全与扩展机制

### 目录结构

```text
siteaudit-local/
├── app.py                      # FastAPI 主入口、路由注册与中间件配置
├── config.py                   # 路径、限流、上传限制及 AI/运行时配置
├── start.bat / start.sh        # Windows / macOS / Linux 一键启动脚本
├── services/                   # 核心业务与基础设施服务层
│   ├── db.py                   # SQLite 连接池 (WAL)、Schema 迁移与事务封装
│   ├── ai_service.py           # RapidOCR / Ollama 线程安全集成
│   ├── export_service.py       # 高保真 Word (.docx) 与 LibreOffice PDF 导出
│   └── offline_html_service.py # 独立单文件远程离线任务 HTML 生成与解析
├── extensions/                 # 插件化扩展框架
│   ├── base.py                 # AuditExtension 协议与 HookContext 定义
│   └── registry.py             # 扩展注册中心
├── templates/                  # 前端页面模板（index.html / offline.html）
├── static/                     # 静态资源（Vue 3 逻辑、样式、PWA sw.js 与离线脚本）
├── scripts/                    # 辅助工具与维护脚本
├── tests/                      # Pytest 自动化测试套件
├── data/                       # 运行期本地数据（Git 忽略，含 siteaudit.db 与 uploads/）
├── pyproject.toml              # Ruff、Pytest 与 Coverage 配置
├── package.json                # 开发期可选 ESLint 脚本（非运行依赖）
└── eslint.config.mjs           # 前端 JS ESLint 规则配置
```

### 安全与可靠性设计

* **写接口 CSRF 防护**：基于 HMAC-SHA256 签名校验写操作请求。
* **请求限流与资源保护**：按客户端 IP 对高开销接口（AI 推理、导出、同步等）进行速率限制。
* **上传安全校验**：限制单文件体积，校验图片文件头魔数（Magic Bytes），并对所有路径访问实施路径穿越（Path Traversal）拦截。
* **SQLite 并发安全**：启用 `WAL` 模式、线程局部连接池，写事务统一使用 `BEGIN IMMEDIATE`；AI/OCR 模型采用带 `threading.Lock` 的线程安全懒加载。

### 扩展钩子与 API

* 可通过继承 `extensions/base.py` 中的 `AuditExtension` 并在 `app.py` 注册，在不侵入核心逻辑的情况下扩展自定义导出格式、巡检前/后处理钩子等能力。
* 后端提供按域划分的 REST API：`/api/audits`、`/api/items`、`/api/rectify`、`/api/export`、`/api/ai`、`/api/offline`、`/api/extensions` 及健康检查 `/api/health`。

更完整的模块设计、数据表结构与钩子示例请阅读 [ARCHITECTURE.md](./ARCHITECTURE.md)。

---

## 🛠️ 开发、测试与代码规范

> **💡 说明**：日常使用系统**不需要**安装 Node.js 或任何前端构建工具。仅在参与二次开发、运行前端静态代码检查时才需使用 `package.json` 中的 ESLint。

### 1. 安装开发依赖

```bash
pip install -r requirements-dev.txt
```

### 2. 运行测试与覆盖率统计

```bash
pytest tests/ -v --cov=app --cov=config --cov=services --cov=extensions
```

### 3. 代码风格与静态检查

* **Python（Ruff，规则与行宽见 `pyproject.toml`）**：

  ```bash
  ruff check .
  ```

* **前端 JavaScript（ESLint，需 Node.js 开发环境）**：

  ```bash
  npm install
  npm run lint:js
  # 自动修复可修复项：
  npm run lint:js:fix
  ```

仓库已配置 `.github/workflows` CI 工作流，提交代码时会自动执行相关质量检查。

---

## ❓ 常见问题与运维排障

### 1. 启动提示 8000 端口已被占用怎么办？

可先关闭占用 8000 端口的残留进程，或改用其他端口启动：

* macOS / Linux：`PORT=8080 ./start.sh`
* 手动启动：`python -m uvicorn app:app --host 127.0.0.1 --port 8080`

### 2. 手机无法扫码打开离线端 / 无法直连同步？

* 确认电脑与手机处于**同一局域网**（避免手机使用蜂窝流量或公司访客隔离 Wi-Fi）。
* 确认启动服务时监听地址为 `0.0.0.0` 而非 `127.0.0.1`。
* 检查 Windows Defender 防火墙或本机防火墙是否放行了对应端口（默认 `8000`）。

### 3. 手机离线页面无法调起相机或上传异常？

部分移动端浏览器在非 HTTPS 的局域网 HTTP 地址下会限制直接调用实时相机 API，可通过系统文件选择器选择拍照/相册图片，或通过导出 `GCJL-xxxx_offline_return.json` 文件回传。

### 4. AI 识图或润色失败 / 响应超时？

* 检查本机 Ollama 服务是否正常运行（默认 `http://127.0.0.1:11434`），以及 `AI_VL_MODEL` / `AI_TEXT_MODEL` 是否与已拉取模型名一致。
* 在 CPU 或显存较紧的机器上初次加载大模型耗时较长，可适当调大 `AI_TIMEOUT`。

### 5. 如何备份或整机迁移历史业务数据？

所有持久化业务数据均存储在 `data/siteaudit.db` 与 `data/uploads/`。迁移或备份时，只需先停止服务，再完整打包复制 `data/` 目录即可。

---

## 📚 相关文档

* [ARCHITECTURE.md](./ARCHITECTURE.md) — 系统架构、数据库表结构、API 路由、安全并发设计与扩展开发指南
* [MOBILE_OFFLINE_TEST.md](./MOBILE_OFFLINE_TEST.md) — 手机离线巡检与双通道回传测试指引
* [AI_OFFLINE_TEST.md](./AI_OFFLINE_TEST.md) — 离线 OCR 与本地 Ollama AI 测试指引
* [FINAL_E2E_CHECKLIST.md](./FINAL_E2E_CHECKLIST.md) — 端到端全流程验收清单
* [项目审查报告.md](./项目审查报告.md) — 代码审查与质量改进记录

---

## 📄 开源协议

本项目基于 MIT License 开源。
