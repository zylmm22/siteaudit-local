# SiteAudit Local 架构与交接文档

> 版本：v0.4.0（第 1 阶段 PC 主控台 + 第 2 阶段手机离线 PWA 与双通道同步 + 第 3 阶段本地离线 AI 图像识别与审核辅助引擎 + 第 4 阶段收官：免安装整改网页、评审闭环与完整归档）  
> 适用对象：后续接手维护的 WorkBuddy + DeepSeek V4.1 Flash 开发者、现场质量管理人员  
> 设计原则：**完全本地离线、零中心服务器、无前端编译打包、模块化清晰、注释完整、向后兼容**  
> 配套文档：`README.md`（快速开始）、`AI_OFFLINE_TEST.md`（第 3 阶段 Ollama 与断网实测）、`MOBILE_OFFLINE_TEST.md`（第 2 阶段手机实测）、`FINAL_E2E_CHECKLIST.md`（第 1~4 阶段全流程联调清单）、`templates/README.md`（Word 模板占位符）

---

## 1. 系统定位与阶段范围

SiteAudit Local 是生产现场过程监督检查与不符合项（NC）整改闭环系统，操作逻辑参考 IATF CARA：

1. 上传 Word / Excel / PDF 检查表，解析为标准模板；
2. 现场逐项检查、拆分核查子问题、打分、拍照、手写签名；
3. 任一子问题标记“不符合”，自动生成 CARA 风格 NC 卡片；
4. 一键导出还原原表排版的 Word / PDF，以及自包含的 JSON / XML 归档包；
5. 新建下期任务时导入上期归档，自动提取未关闭 NC 逐条复查。

### 第 1 阶段已实现

| 能力 | 状态 | 位置 |
|---|---|---|
| FastAPI 本地服务 + 离线静态前端 | 已实现 | `app.py`、`static/` |
| PDF / Word(.docx) / Excel(.xlsx/.xlsm) 检查表解析 | 已实现 | `services/parsers/` |
| PDF 列宽折行还原、按换行/问号拆分子问题 | 已实现 | `services/parsers/common.py` |
| 模板可编辑预览、序号/分值/子问题人工微调 | 已实现 | `static/js/components/template-studio.js` |
| 检查任务编号 `GCJL-YYYY-NNN`、逐项判定、实时汇总总分 | 已实现 | `services/domain.py`、`record-editor.js` |
| NC 自动建卡/编号、空白卡自动撤销、已填卡保留 | 已实现 | `services/domain.py`、`record-editor.js`、`nc-card.js` |
| 现场照片上传、预览、移除 | 已实现 | `services/storage.py`、`nc-card.js` |
| 手写签名板（四类签字角色，可按姓名顺序保存多张签名） | 已实现 | `signature-pad.js`、`presentation.py`、`docx_exporter.py` |
| JSON / XML 自包含归档导入导出（照片 Base64） | 已实现 | `services/archive.py` |
| Word 套打 + 附件《不符合项（NC）及整改闭环追踪表》（第 4 阶段升级为整改前后对比并排图 + 电子签名 + 评审闭环） | 已实现 | `services/docx_exporter.py`、`templates/check_record_template.docx` |
| PDF 导出：优先 Word `独立 Word COM（win32com DispatchEx）`，失败自动回退 ReportLab 内置排版 | 已实现 | `services/pdf_exporter.py` |
| 上期归档提取未关闭 NC、新任务复查面板 | 已实现 | `services/domain.py`、`dashboard.js`、`record-editor.js` |
| 模板与记录的本地增删改查、归档导入覆盖确认 | 已实现 | `app.py`、`services/storage.py` |
| 自动化测试与浏览器端到端走查 | 已通过（pytest 75 项 + 第 2/3/4 阶段 E2E 走查） | `tests/` |

### 第 2 阶段已实现（详见第 15 节）

| 能力 | 状态 | 位置 |
|---|---|---|
| 手机离线 PWA（`/mobile/`）：IndexedDB 实时自动保存、Canvas 压缩拍照（≤1600px / JPEG 0.75）、四类角色多人手写签名 | 已实现 | `static/mobile/` |
| Service Worker 离线应用壳缓存 + manifest + 本地图标 | 已实现 | `static/mobile/sw.js`、`manifest.json`、`icons/` |
| 本地离线 JS 库（JSZip / QRCode / jsQR），无公网 CDN | 已实现 | `static/libs/` |
| HTTP 8000 + 自签名 HTTPS 8443 双端口启动（cryptography 自动生成本地 CA 与 SAN 服务器证书） | 已实现 | `services/server_runner.py`、`services/https_cert.py`、`scripts/run_server.py` |
| PC 记录页“扫码用手机现场检查”二维码弹窗 + CA 下载 + 链接复制 | 已实现 | `record-editor.js`、`mobile-entry.css` |
| 任务下发 / 回传：`GET /api/mobile/task/{id}`、`GET /api/mobile/link/{id}`、`POST /api/mobile/sync_upload`（ZIP 或 JSON+图片表单） | 已实现 | `app.py`、`services/mobile_sync.py` |
| 手机端上期未闭环问题复查专区（已落实/仍未落实 + 说明 + 拍照） | 已实现 | `mobile-template.js`、`mobile-check.js`、`domain.py`（`onsite_review.photos`） |
| 手机端通道 A 局域网回传 + 通道 B 离线导出 `record_id_mobile.zip` | 已实现 | `mobile-sign-finish.js` |
| PC 工作台“导入手机数据包 (.zip)”备用通道 | 已实现 | `dashboard.js`、`api.js` |
| 多人签名同步：`meta.signers[role]` 是唯一事实来源，按签字人保存 `{id, name, image}`（含未手写的待签姓名）；回传带 `signature_manifest` 按 id 三方合并，`signatures` / `signature_images` 仅作旧读取方镜像 | 已实现 | `services/domain.py`、`services/mobile_sync.py`、`services/presentation.py`、`static/js/utils.js`、`static/mobile/mobile-utils.js` |

### 第 3 阶段已实现（详见第 16 节与 `AI_OFFLINE_TEST.md`）

| 能力 | 状态 | 位置 |
|---|---|---|
| 纯离线 AI 引擎：RapidOCR（ONNX Runtime CPU）+ 本机 Ollama 视觉模型，全局串行锁保护 8GB 显存 | 已实现 | `services/ai_service.py` |
| `GET /api/ai/status`：RapidOCR 就绪检测、Ollama 在线检测、`/api/tags` 模型发现与多模态模型自动推荐 | 已实现 | `services/ai_routes.py`、`ai-console.js` |
| 场景 A `ocr_verify`：证件/计量标签/温湿度仪表 OCR → 日期语义解析与指标提取 → 对照 `meta.check_date` 过期红警 / 30 天内临期黄警 | 已实现 | `services/ai_service.py`、`ai-note.js` |
| 场景 B `vision_defect`：现场照片 + 检查项 `raw_text` → 本机 Ollama `/api/chat` → 1~2 句规范审核描述（Prompt 可在设置中微调） | 已实现 | `services/ai_service.py`、`ai-console.js` |
| 场景 C `record_transcribe`：RapidOCR 快速转录；可切换“纸质记录深度识别”由视觉模型整理为键值对/分段文本 | 已实现 | `services/ai_service.py`、`record-editor.js`、`nc-card.js` |
| 根据检查项标准原文自动推荐识别模式（`mode="auto"`，前端同词表镜像） | 已实现 | `services/ai_service.py::recommend_mode`、`static/js/ai-shared.js` |
| AI 设置持久化：Ollama 地址（仅本机回环）、视觉模型、临期天数、超时、两段 Prompt（支持恢复默认） | 已实现 | `services/ai_service.py`、`data/ai_settings.json`、`ai-console.js` |
| 任意检查项（含未判不符合）上传/查看现场照片 + NC 卡片照片识图；每张照片三个快捷识图按钮 | 已实现 | `record-editor.js`、`nc-card.js`、`services/domain.py` |
| 只读浅蓝 AI 参考区 + “覆盖填入描述 / 追加到描述末尾”一键采纳（绝不自动覆盖人工字段） | 已实现 | `ai-note.js`、`nc-card.js`、`record-editor.js` |
| 场景 A 过期预警且检查项尚未不符合时“疑似超期，一键转为不符合并生成 NC”（带入 OCR 记录与照片） | 已实现 | `record-editor.js`、`static/css/ai.css` |
| 一键批量识别全部待分析照片：逐张串行、实时进度“正在分析第 x/y 张”、中断、失败列表与重试 | 已实现 | `record-editor.js`、`ai-console.js`、`services/ai_service.py::_AI_LOCK` |
| 送入 Ollama 前图像预处理：EXIF 方向修正、透明通道压平、最长边 ≤1280px JPEG | 已实现 | `services/ai_service.py::prepare_image_for_ollama` |
| 检查项照片归档（JSON/XML 内嵌 Base64 往返）与手机回传软兼容；照片级 `ai_modes` 跟踪已识别状态 | 已实现 | `services/domain.py`、`archive.py`、`mobile_sync.py` |
| 自动化测试 30 项（含真实 RapidOCR 集成）+ 浏览器端到端走查 | 已通过（合计 63 passed） | `tests/test_ai_service.py`、`AI_OFFLINE_TEST.md` |

### 第 4 阶段（收官）已实现（详见第 17 节与 `FINAL_E2E_CHECKLIST.md`）

| 能力 | 状态 | 位置 |
|---|---|---|
| 免安装单文件整改 HTML 生成器：仅打包 `pending / rejected` NC，内嵌压缩整改前/已有整改后照片 Base64，100% 内联 CSS + 原生 JS、零外部引用 | 已实现 | `services/rectify_export.py`、`templates/rectify_template.html` |
| 仿 IATF CARA 深蓝/浅灰整改端：概览统计、部门/责任人/状态筛选、超期红标、驳回意见高亮、极简整改表单、照片弹窗放大 | 已实现 | `templates/rectify_template.html` |
| Canvas 整改后照片压缩（最长边 1200px、JPEG 0.75、多张预览/删除）、手写电子签名板（保存/清除重写/移除） | 已实现 | `templates/rectify_template.html` |
| `localStorage` 按 `record_id` 隔离自动暂存与恢复；导出 JSON / XML 整改回执（文件名带部门/编号）；手动加载外部回执 | 已实现 | `templates/rectify_template.html`、`services/receipts.py` |
| 多回执智能合并：一次多选 JSON/XML，按 `nc_id` 只更新 `rectification` 四字段，空白/未知条目跳过，不覆盖其他部门与主表数据 | 已实现 | `services/receipts.py`、`services/rectify_routes.py` |
| 回执整改后照片解码校验落盘 `data/images/<record_id>/`；电子签名 data URL 保存在 `rectification.resp_sign` | 已实现 | `services/receipts.py`、`services/storage.py` |
| PC 端 NC 整改评审对比台：左侧 NC 列表、右侧整改前/后并排对比、点击同步放大/还原弹窗、评审意见、接受并关闭/驳回重改/撤回结论 | 已实现 | `static/js/components/rectify-review.js`、`static/css/rectify.css`、`record-editor.js` |
| 驳回重改循环：再次生成分发包只含待评审/被驳回 NC 并带入驳回意见与旧整改内容；全部关闭后一键标记主任务 `closed` | 已实现 | `record-editor.js`、`rectify-review.js`、`rectify_export.py` |
| 上期遗留 NC 快速核对关闭：一键确认落实并关闭、自动记录复核日期与默认复核备注，可更新备注 | 已实现 | `record-editor.js::confirmPrevClosed`、`rectify.css` |
| 最终归档 Word/PDF 升级：《附件：不符合项（NC）及整改闭环追踪表》三列布局，整改前照片（左）/整改后照片（右）并排嵌入，含措施、完成日期、电子签名图片、评审结论/意见/关闭日期 | 已实现 | `scripts/build_word_template.py`、`docx_exporter.py`、`pdf_exporter.py`、`presentation.py` |
| 第 4 阶段自动化测试 12 项 + 单文件整改页/评审台浏览器端到端走查 | 已通过（交付时合计 75 passed） | `tests/test_rectify.py`、`FINAL_E2E_CHECKLIST.md` |
| 修复包 1~5：动态扫码、附件版式、手机密度、NC 卡片精简、智能标题 | 已通过（专项 8 passed；全量 49 passed / 35 skipped，样例 PDF 缺失导致旧用例 skip；浏览器临时环境走查通过） | `tests/test_fixes_phase4_1.py`、第 19 节 |

### 阶段规划

- 第 1~4 阶段均已实现，系统为完整收官状态；`extensions/phase2_pwa/`、`extensions/phase3_ai/`、`extensions/phase4_rectify/` 仅保留设计概览与验收对照，实际代码全部在主程序目录中。
- 后续如扩展第 5 阶段，可在 `app.py::create_app()` 中继续 `include_router` 独立 APIRouter，并沿用同一套 `Storage`、`normalize_record()` 与 `ServiceError` 约定。

---

## 2. 技术栈

| 层 | 选型 | 说明 |
|---|---|---|
| 后端 | Python 3.11+、FastAPI、Uvicorn | 同时提供 `/api/*`、`/static/*`、`/media/*` 和首页 |
| 前端 | 原生 HTML5 + Vue 3.5（本地 `vue.global.prod.js`） | **无 Node.js / Vite / Webpack**，直接双击或经 FastAPI 提供 |
| 样式 | 手写模块化 CSS（7 个文件：`base/dashboard/editor/mobile-entry/ai/rectify/responsive`） | 无 Tailwind CDN、无外网字体，完全离线 |
| 存储 | 本地 JSON 文件 + 本地图片目录 | 无数据库、无中心服务器 |
| 归档 | JSON（内嵌 Base64）、XML（xmltodict + 类型标记） | 双向无损、跨电脑可还原 |
| 解析 | `pdfplumber`、`python-docx`、`openpyxl` | 仅支持文本/表格型文件，扫描图片版需第 3 阶段 OCR |
| 套打 | `docxtpl` + `python-docx` + `Pillow` | 标准 `.docx` 模板，可在 Word 中直接微调 |
| PDF | `独立 Word COM（win32com DispatchEx）`（Windows + Word）→ ReportLab 回退 | 无 Word 也能一键出 PDF |
| 测试 | `pytest`、`httpx`、FastAPI `TestClient`、`pypdf` | `requirements-dev.txt` |
| 本地 AI（第 3 阶段） | `rapidocr-onnxruntime`（ONNX Runtime CPU）、本机 Ollama HTTP（`httpx`，`trust_env=False`）、`Pillow` | 纯本机推理，无云端 API；仅访问回环地址；详见第 16 节 |
| 整改端（第 4 阶段） | 服务端模板注入 + 浏览器原生 HTML5 / Canvas / localStorage / DOMParser | 生成的单个 HTML 自包含，无任何外部 JS/CSS/CDN；详见第 17 节 |
| 网卡探测（修复 1） | 标准库 `socket` + 可选 `psutil`（缺失自动降级） | 仅本地枚举接口/状态/速率，不做外网请求；见第 19 节 |

---

## 3. 目录结构

```text
<项目根目录>/
├── app.py                              # FastAPI 应用工厂：核心 REST 接口、静态挂载、异常处理、挂载 ai_routes / rectify_routes
├── config.py                           # 路径、端口、上传限制（含 MAX_RECEIPT_UPLOAD=40MB）、图片格式白名单、AI_MODES、版本
├── requirements.txt                    # 运行依赖（纯 ASCII 注释，避免 Windows GBK 下 pip 解析失败）
├── requirements-dev.txt                # 测试依赖（pytest / httpx / pypdf）
├── start.bat                           # Windows 11 一键启动（建 .venv、装依赖、开浏览器）
├── start.sh                            # Linux / macOS 开发启动脚本
├── ARCHITECTURE.md                     # 本文档（最终维护手册）
├── README.md                           # 安装、启动、验证与排障说明
├── MOBILE_OFFLINE_TEST.md              # 第 2 阶段手机断网实测详细步骤
├── AI_OFFLINE_TEST.md                  # 第 3 阶段 Windows 11 本地 Ollama 准备与纯断网实测指南
├── FINAL_E2E_CHECKLIST.md              # 第 4 阶段收官：第 1~4 阶段全流程端到端联调测试清单
├── .gitignore
│
├── services/                           # 业务服务层（不依赖 FastAPI，可单独测试）
│   ├── __init__.py
│   ├── errors.py                       # ServiceError / NotFoundError / ConflictError / ParseError / ExportError
│   ├── storage.py                      # 本地 JSON/图片存储、原子写入、ID 校验、图片安全校验
│   ├── domain.py                       # 模板与记录规范化、编号、NC 自动联动、总分、上期提取、手机签名迁移、标题元数据
│   ├── title_rules.py                  # 修复 5：模板名称规范化、标题格式占位符、document_title 生成/旧记录兼容规则
│   ├── presentation.py                 # Word/PDF 共用的展示上下文拼装（表头两行、document_title、照片适配）
│   ├── archive.py                      # JSON/XML 自包含归档导出、导入、上期归档预览
│   ├── docx_exporter.py                # docxtpl 套打、签名图片、NC 照片嵌入
│   ├── pdf_exporter.py                 # 独立 Word COM（win32com DispatchEx） 优先 + ReportLab 回退排版引擎
│   ├── mobile_sync.py                  # 手机 ZIP / JSON+图片表单解析、照片落盘、回传结果
│   ├── network.py                      # 修复 1：动态枚举活跃 IPv4 接口（psutil 可选，缺省回退 UDP 路由 + 主机名），过滤回环/APIPA/禁用网卡，识别并降权虚拟网卡，WLAN/热点优先
│   ├── https_cert.py                   # 本地根 CA + SAN 服务器证书生成/复用/轮换（cryptography）
│   ├── server_runner.py                # HTTP 8000 + HTTPS 8443 双端口启动器
│   ├── ai_service.py                   # 第 3 阶段：RapidOCR、效期/指标解析、Ollama 客户端、设置、全局串行锁、记录照片识别入口
│   ├── ai_routes.py                    # 第 3 阶段：/api/ai/* 路由（status / settings / recommend / analyze）
│   ├── rectify_export.py               # 第 4 阶段：整改任务数据构建、照片压缩内嵌、单文件整改 HTML 渲染（安全 JSON 注入）
│   ├── receipts.py                     # 第 4 阶段：整改回执 JSON/XML 解析、校验、按 nc_id 智能合并、整改后照片落盘
│   ├── rectify_routes.py               # 第 4 阶段：POST /api/export/rectify_html/{id}、POST /api/records/{id}/rectify_receipts
│   └── parsers/
│       ├── __init__.py                 # parse_template_file 统一分发与扩展名校验
│       ├── common.py                   # 列识别、折行还原、子问题拆分、序号缺口提示
│       ├── pdf_parser.py               # pdfplumber 跨页表格解析
│       ├── word_parser.py              # python-docx，按 gridSpan/vMerge 还原网格列
│       ├── excel_parser.py             # openpyxl，展开合并单元格、遍历工作表
│       └── title_extract.py            # 修复 5：从 PDF/Word/Excel 原文档提取标题，失败回退清理后的文件名
│
├── static/                             # 离线前端（可直接由任意静态服务器托管）
│   ├── index.html                      # 单页入口 + 根组件模板（注意：in-DOM 模板不能用自闭合组件标签）
│   ├── favicon.svg
│   ├── vendor/vue.global.prod.js       # Vue 3.5.13 本地生产构建
│   ├── css/
│   │   ├── base.css                    # 变量、重置、侧边栏、按钮、表单、弹窗、Toast、空态
│   │   ├── dashboard.css               # 工作台、模板工作室、模板可编辑预览
│   │   ├── editor.css                  # 记录编辑器、CARA NC 卡片、签名板、灯箱
│   │   ├── mobile-entry.css            # 扫码按钮、二维码弹窗、手机 CA 下载提示
│   │   ├── ai.css                      # 第 3 阶段：侧栏 AI 引擎卡、批量进度、只读参考区、照片识图按钮、超期警示条、设置弹窗
│   │   ├── rectify.css                 # 第 4 阶段：视图切换标签、分发包/回执按钮、导入报告、评审对比台、同步放大弹窗、上期快速关闭
│   │   └── responsive.css              # 1280 / 1100 / 860 / 560 断点
│   ├── libs/                           # 第 2 阶段本地离线 JS 库（无 CDN）
│   │   ├── jszip.min.js                # JSZip 3.10.1：手机端 ZIP 打包
│   │   ├── qrcode.min.js               # qrcodejs 1.0.0：PC 扫码弹窗生成二维码
│   │   └── jsQR.js                     # jsQR 1.4.0：手机端识别二维码图片
│   ├── mobile/                         # 手机离线 PWA（/mobile/）
│   │   ├── index.html                  # 移动端入口（viewport-fit=cover、manifest、本地脚本）
│   │   ├── manifest.json               # standalone / start_url=/mobile/ / 图标
│   │   ├── sw.js                       # Service Worker 预缓存应用壳，离线回退 /mobile/
│   │   ├── mobile.css                  # 单手/竖屏/高对比/大按钮样式
│   │   ├── db.js                       # IndexedDB：tasks/items/ncs/photos 四个仓库
│   │   ├── mobile-utils.js             # 编号、日期、data URL、Canvas 压缩(1600/0.75)、jsQR 识别
│   │   ├── mobile-state.js             # 状态、启动、SW 注册、PC 拉取、照片下载、自动保存
│   │   ├── mobile-check.js             # 检查项评分、NC 卡片、上期复查、压缩照片入库/删除
│   │   ├── mobile-sign-finish.js       # 手写签名板、ZIP 构建、通道 A/B、分享
│   │   ├── mobile-template.js          # 手机端根组件模板
│   │   ├── mobile.js                   # 图标、生命周期、挂载 Vue 实例
│   │   └── icons/                      # 192/512/maskable/apple-touch 图标（由脚本生成）
│   └── js/
│       ├── utils.js                    # 标签映射、日期、照片 URL、NC 编号、标题生成、下载辅助
│       ├── ai-shared.js                # 第 3 阶段：AI 模式定义、推荐算法镜像、照片收集、待分析筛选、备注告警解析、采纳文本工具
│       ├── api.js                      # fetch 封装、错误解析、导出下载、手机链接/ZIP 回传、AI 请求、整改 HTML 下载/多回执上传
│       ├── app.js                      # 根实例：视图切换、Toast、离开未保存确认、组件注册
│       └── components/
│           ├── sa-icon.js              # 内联 SVG 图标组件（含 settings / stop / lock / cpu / zap / package / columns / zoom-in）
│           ├── signature-pad.js        # Canvas 手写签名板（检查记录四个签字角色）
│           ├── ai-note.js              # 第 3 阶段：浅蓝只读 AI 参考区 + 一键采纳按钮
│           ├── ai-console.js           # 第 3 阶段：侧栏「本地 AI 识图」引擎状态卡 + 设置弹窗（组件名 AiEngine）
│           ├── nc-card.js              # 单张 NC 卡片（事实/严重程度/照片+AI 识图/只读参考/一键采纳/责任/整改与电子签名预览/评审）
│           ├── rectify-review.js       # 第 4 阶段：NC 整改评审对比台（列表 + 前后并排 + 同步放大 + 接受/驳回/撤回 + 闭环标记）
│           ├── dashboard.js            # 工作台、统计、新建任务、上期归档、归档导入、手机 ZIP 导入
│           ├── template-studio.js      # 模板库、上传解析、可编辑预览
│           └── record-editor.js        # 检查记录主界面：判定/评分/NC 联动/照片/AI/上期快速关闭/双视图切换/分发包/多回执导入/保存导出
│
├── templates/
│   ├── check_record_template.docx      # docxtpl 套打模板（由 scripts/build_word_template.py 生成，可在 Word 中微调）
│   ├── rectify_template.html           # 第 4 阶段免安装单文件整改端源模板（内联 CSS/原生 JS；含 INITIAL_DATA 占位符，运行时注入数据）
│   └── README.md                       # Word 模板占位符说明与修改指南
│
├── scripts/
│   ├── build_word_template.py          # 重新生成 check_record_template.docx
│   ├── seed_sample_template.py         # 把根目录样例 PDF 解析为内置模板
│   ├── generate_pwa_icons.py           # 生成手机 PWA 图标
│   └── run_server.py                   # HTTP 8000 + HTTPS 8443 启动入口（start.bat 调用）
│
├── data/                               # 运行时数据（可整体备份；默认不随代码仓库提交运行数据）
│   ├── templates/tpl_sample_check_record.json   # 内置样例模板（20 项/42 子问题/100 分）
│   ├── records/                        # 检查记录工作存档 <record_id>.json
│   ├── images/<record_id>/             # 现场照片（PC/手机回传/整改回执的整改后照片均归档于此）
│   ├── exports/<record_id>/            # 导出缓存（docx/pdf 生成文件）
│   ├── certs/                          # 本地 CA（ca.crt/ca-key.pem）与服务器证书（server.crt/server-key.pem）
│   └── ai_settings.json                # 第 3 阶段：本机 AI 设置（Ollama 地址、模型、Prompt、临期天数、超时；缺失时用默认值）
│
├── extensions/                         # 设计说明与验收对照（当前不被 app.py 导入；实际代码均在主程序目录）
│   ├── phase2_pwa/README.md            # 手机离线 PWA 设计说明（已实现，代码在 static/mobile）
│   ├── phase3_ai/README.md             # 本地 OCR / Ollama 视觉接口规范（已实现，代码在 services/ai_*.py 等）
│   └── phase4_rectify/README.md        # 免安装单文件整改页与回执规范（已实现，代码在 services/rectify_*.py、receipts.py 等）
│
└── tests/
    ├── conftest.py                     # 临时 Storage、TestClient、样例数据与照片/签名夹具
    ├── test_parsers.py                 # PDF/Word/Excel 解析与拆题规则、跨页续行合并
    ├── test_domain_archive.py          # 编号、NC 联动、评分、XML 往返、JSON/XML 图片还原
    ├── test_export.py                  # Word 套打结构、PDF 回退引擎
    ├── test_api_workflow.py            # 完整 REST 工作流、导出、导入覆盖、错误码
    ├── test_mobile_sync.py             # 手机入口、任务下发、ZIP/表单回传、签名迁移、上期照片
    ├── test_https_cert.py              # 本地 CA/服务器证书 SAN、签发、复用与 IP 变更轮换
    ├── test_ai_service.py              # 第 3 阶段：模式推荐、效期/指标解析、图像预处理、设置校验、/api/ai/* 全链路、串行锁、真实 RapidOCR
    ├── test_rectify.py                 # 第 4 阶段：单文件整改 HTML 自包含/转义/过滤、回执 JSON/XML 解析、多回执智能合并、评审闭环、对比图 Word/PDF
    └── test_fixes_phase4_1.py          # 修复 1~5 专项回归：网卡排序与链接切换、Word 行高/照片适配/表头、标题规则与旧记录兼容
```

---

## 4. 请求处理与数据流

```text
检查表文件(PDF/Word/Excel)
        │  POST /api/templates/parse
        ▼
services/parsers ──► 统一二维文本行 ──► rows_to_items() ──► 模板草稿(可编辑预览)
        │  POST /api/templates 或 PUT /api/templates/{id}
        ▼
data/templates/<template_id>.json
        │  POST /api/records（复制模板、生成 GCJL 编号、带入上期 NC）
        ▼
data/records/<record_id>.json ◄── PUT /api/records/{id}（normalize_record 统一规范化）
        │                              ├─ 子项 fail 自动补建 NC 卡片
        │                              ├─ 空白 NC 在子项不再 fail 时自动撤销
        │                              ├─ 总分/满分自动重算
        │                              └─ 上期遗留 NC 保留复查结果
        ├── POST /api/records/{id}/photos ──► data/images/<record_id>/
        ├── POST /api/ai/analyze ──► RapidOCR / 本机 Ollama ──► ai_ocr_note / ai_vision_note（只读参考）
        ├── POST /api/export/rectify_html/{id} ──► 整改任务_{id}.html（仅 pending/rejected NC，照片压缩内嵌，单文件自包含）
        │        ▼ 责任部门在断网电脑双击打开 → 填写整改/上传整改后照片/手写签名 → localStorage 暂存 → 导出回执 JSON/XML
        ├── POST /api/records/{id}/rectify_receipts（files 多选）──► receipts.merge_receipts()
        │        └─ 按 nc_id 只更新 rectification 四字段；照片落盘 data/images/<record_id>/；其他 NC/主表/评审结论不动
        ├── PUT  /api/records/{id}（评审台接受/驳回/撤回结论、上期遗留快速关闭）──► normalize_record()
        ├── GET  export/json|xml  ──► 自包含归档（照片/电子签名 Base64）
        ├── GET  export/docx      ──► docxtpl 套打 + 附件《整改闭环追踪表》（前左/后右并排对比）
        └── GET  export/pdf       ──► 独立 Word COM（win32com DispatchEx） 或 ReportLab 回退（同样并排对比 + 签名图片）
```

关键原则：**前端负责即时交互体验，后端 `normalize_record()` 是最终业务真相**。即使绕过前端直接 PUT、导入外部归档或导入整改回执，后端也会强制重算总分、补齐 NC、修正枚举与关闭日期。

---

## 5. 数据结构规范

### 5.1 检查表模板（`data/templates/<template_id>.json`）

```json
{
  "schema_version": "1.0",
  "template_id": "tpl_20261222164500_ab12",
  "name": "工序/部门过程监督检查记录",
  "template_name": "过程监督检查记录",
  "title_template": "",
  "source_filename": "检查表.pdf",
  "source_type": "pdf",
  "default_max_score": 5,
  "items": [
    {
      "item_no": 1,
      "max_score": 5,
      "raw_text": "现场是否有文件指导生产？\n现场执行文件是否完整有效、为受控版本？",
      "sub_items": [
        { "sub_id": "1-1", "text": "现场是否有文件指导生产？" },
        { "sub_id": "1-2", "text": "现场执行文件是否完整有效、为受控版本？" }
      ]
    }
  ],
  "warnings": [],
  "created_at": "2026-12-22T16:45:00+08:00",
  "updated_at": "2026-12-22T16:45:00+08:00"
}
```

模板保存规则（`normalize_template`）：

- `item_no` 正整数且不可重复；`max_score` 为 1~100 的整数，缺省 5；
- 子问题文本去空白、去空行；`sub_id` 与 `raw_text` 在保存时按 `{item_no}-{顺序}` 重排；
- 列表接口额外返回计算字段 `item_count`、`sub_count`、`max_total_score`（不写入文件）。
- **模板标题元数据（修复 5，均为可选新字段，向后兼容）**：
  - `template_name`：模板自身的规范名称，最长 40 字符；过程监督检查类（名称/原标题含“过程监督检查记录、监督检查记录、过程监督、考核办法、工序/部门”等）统一规范为 `过程监督检查记录`；`供方调查表`、`供应商年度评审表` 等其他模板保留从原文档标题/文件名提取并清理后的名称（去书名号、序号、`(1)`/副本后缀及末尾短括号说明，如 `供方调查表（通用）` → `供方调查表`）。旧模板缺少该字段时，由 `normalize_template()` 在保存时、`app.py::_enrich_template()` 在读取接口时按 `name`/`source_filename` 自动推导，不批量改写磁盘上的旧模板文件。
  - `title_template`：可选标题格式模板，支持 `{name}`（受检对象输入）、`{title_prefix}`、`{template}` / `{template_name}` / `{模板名称}`（模板名称）占位符；过程监督检查记录留空（使用内置智能后缀：输入以“工序/部门/车间/科室/班组/中心/分厂/产线/公司”等结尾或含“工序/部门/生产线/车间/班组”时拼 `{输入}过程监督检查记录`，否则拼 `{输入}工序/部门过程监督检查记录`）；自定义模板缺省为 `{name} - {template_name}`（如 `勤宇 - 供方调查表`，输入为空时仅输出模板名）。
  - 解析上传文档（`services/parsers/title_extract.py::extract_document_title`）：PDF 优先元数据 `Title`，否则取前两页前 20 行中的标题候选（跳过表头/序号/日期行）；Word 优先文档属性 `title`，再查段落与首表顶部单元格；Excel 查首个工作表前 8 行、前 6 列顶部单元格；提取失败回退为清理后的文件名（无扩展名）。解析结果 `name=原标题`（回退文件名），`template_name` 按上述规则规范化，`title_template` 自动取默认值。

### 5.2 检查记录（`data/records/<record_id>.json`）

与任务书统一 Schema 一致，并在向后兼容前提下增加少量可选字段：

```json
{
  "schema_version": "1.0",
  "meta": {
    "record_id": "GCJL-2026-001",
    "title_prefix": "精密加工一工序",
    "document_title": "精密加工一工序过程监督检查记录",
    "template_id": "tpl_20261222164500_ab12",
    "template_name": "过程监督检查记录",
    "title_template": "",
    "check_date": "2026-03-31",
    "total_score": 8,
    "max_total_score": 95,
    "status": "draft",
    "prev_record_id": "",
    "signers": {
      "leader": [
        { "id": "sg-a1b2c3d4e5f60708", "name": "李组长", "image": "PNG data URL" },
        { "id": "sg-1122334455667788", "name": "王组长", "image": "" }
      ],
      "auditee": [{ "id": "sg-99aabbccddeeff00", "name": "张工", "image": "" }]
    },
    "signatures": { "leader": "李组长、王组长", "deputy": "", "members": "", "auditee": "张工" },
    "signature_images": { "leader": "PNG data URL" },
    "created_at": "2026-12-22T16:45:00+08:00",
    "updated_at": "2026-12-22T16:46:00+08:00"
  },
  "checklist_items": [
    {
      "item_no": 1,
      "max_score": 5,
      "score": 3,
      "raw_text": "……",
      "sub_items": [
        { "sub_id": "1-1", "text": "……", "status": "pass" },
        { "sub_id": "1-2", "text": "……", "status": "fail" }
      ],
      "record_summary": "现场抽查发现文件为作废版本。",
      "resp_dept": "精密加工一部",
      "resp_person": "张工",
      "photos": [
        {
          "id": "ph_item000001",
          "filename": "设备合格证.jpg",
          "mime": "image/jpeg",
          "path": "images/GCJL-2026-001/ab12cd34ef56ab78.jpg",
          "caption": "",
          "ai_modes": ["ocr_verify"],
          "ai_updated_at": "2026-03-31T10:02:00+08:00"
        }
      ],
      "ai_ocr_note": "【AI 核验预警：识别到日期 2025-12-31 已过期】（对照检查日期 2026-03-31，已过期 90 天）……",
      "ai_vision_note": ""
    }
  ],
  "nc_records": [
    {
      "nc_id": "NC-2026-001-01",
      "linked_item_no": 1,
      "linked_sub_id": "1-2",
      "severity": "严重",
      "description": "现场使用的作业指导书为 A 版……",
      "photos_before": [
        {
          "id": "ph_ab12cd34ef",
          "filename": "现场照片.jpg",
          "mime": "image/jpeg",
          "path": "images/GCJL-2026-001/9e97997e999e41e1.jpg",
          "caption": ""
        }
      ],
      "ai_ocr_note": "",
      "ai_vision_note": "",
      "resp_dept": "精密加工一部",
      "resp_person": "张工",
      "due_date": "2026-04-05",
      "rectification": {
        "measures": "",
        "finish_date": "",
        "photos_after": [],
        "resp_sign": ""
      },
      "review": { "decision": "pending", "comment": "", "close_date": "" }
    }
  ],
  "prev_unclosed_ncs": [
    {
      "nc_id": "NC-2025-012-01",
      "linked_item_no": 1,
      "linked_sub_id": "1-2",
      "severity": "一般",
      "description": "……",
      "photos_before": [],
      "ai_ocr_note": "",
      "ai_vision_note": "",
      "resp_dept": "品质部",
      "resp_person": "王工",
      "due_date": "2026-03-01",
      "rectification": { "measures": "……", "finish_date": "2026-02-20", "photos_after": [], "resp_sign": "王工" },
      "review": { "decision": "rejected", "comment": "需补充校准证书", "close_date": "" },
      "source_record_id": "GCJL-2025-012",
      "onsite_review": { "result": "open", "note": "现场仍有一把旧标签量具", "checked_at": "2026-03-31" }
    }
  ]
}
```

#### 枚举值

| 字段 | 允许值 | 含义 |
|---|---|---|
| `meta.status` | `draft` / `completed` / `closed` | 草稿（现场检查中）/ 已完成（待整改评审）/ 已归档 |
| `sub_items[].status` | `pending` / `pass` / `fail` / `na` | 未检 / 符合 / 不符合 / 不适用 |
| `nc_records[].severity` | `一般` / `严重` / `观察项` | 非法值回退为 `一般` |
| `nc_records[].review.decision` | `pending` / `accepted` / `rejected` | 待评审 / 接受关闭 / 驳回重改 |
| `prev_unclosed_ncs[].onsite_review.result` | `pending` / `closed` / `open` | 待复查 / 已整改关闭 / 仍未关闭 |

#### 字段业务规则

1. **编号**：`GCJL-{检查日期年份}-{三位流水号}`，扫描 `data/records/*.json` 取当年最大流水号 +1；跨年自动从 001 开始。NC 编号 `NC-{年份}-{三位流水号}-{两位序号}`，例如 `NC-2026-001-01`；删除不回收，新增失败子项自动递增。
2. **拆题**：PDF 先按“上一行是否以 `。！？；` 结尾”拼回列宽折行，再按换行与中英文问号 `？?` 切分，问号保留在前一子问题末尾；无问号的陈述句（如第 16 项）也保留为一个子问题。
3. **序号与跨页续行**：原表缺失的序号不擅自重排，解析结果保留原序号并给出 `warnings`（第 1 阶段初版样例曾缺少第 3 项，当时为 19 项/95 分并提示补项）。当前根目录更新后的样例 PDF 已包含第 3 项，共 20 项、42 个子问题、默认满分 100 分；其第 14 项跨页被拆成两行（续行序号为空），`rows_to_items(..., merge_continuations=True)` 会把续行合并回上一项，因此无缺口警告。PDF 解析仍保留“缺失序号提示”与模板预览“添加检查项优先补最小缺失序号”的能力。
4. **评分**：`score` 为整数并钳制在 `[0, max_score]`；`total_score = Σ score`，`max_total_score = Σ max_score`。前端在全部子项判为符合/不适用且当前为 0 分时自动给满分；出现不符合且原为满分时自动降为 0；其余允许人工改分。
5. **NC 自动联动**：
   - 任一子项 `fail` → 若不存在 `(linked_item_no, linked_sub_id)` 对应卡片则新建；若已存在（例如孤立卡片）则复用，不重复建卡；
   - 子项从 `fail` 改为 `pass`/`na`/`pending`：卡片若**完全空白**（描述、照片、AI 备注、责任信息、期限、整改、评审全部为空且评审为 pending）自动删除；只要填过任何内容就保留为“孤立卡片”，由用户确认移除；
   - 移除仍处于 `fail` 的关联卡片时，前端会把该子项重置为 `pending`。
6. **关闭日期**：`review.decision == "accepted"` 且未填关闭日期时，后端自动写入当天 ISO 日期；`pending`/`rejected` 会清空关闭日期。
7. **上期遗留 NC**：新建任务时导入上期 JSON/XML 归档，`extract_unclosed_ncs()` 筛选 `review.decision != "accepted"` 的卡片，复制到 `prev_unclosed_ncs` 并附加 `source_record_id` 与 `onsite_review`；不修改上期原记录。
8. **签名**：`meta.signers[role]` 是规范记录，每个签字人一条 `{id, name, image}`：`id` 由创建方生成并永久稳定，`name` 是该签字人的姓名（可空），`image` 是透明底 PNG data URL 或空串（已录姓名未手写的待签位）。`meta.signatures[role]`（顿号连接的姓名文本）与 `meta.signature_images[role]`（单个字符串或含空位的数组）只是 `normalize_record()` 派生的旧读取方镜像；仅有旧字段的记录/回传会按原下标迁移并以内容确定性生成 id。所有前端只增删改 `meta.signers`，按 id 重签、改名、删除，绝不再用数组下标识别签字人。导出时每个签字人（含待签姓名）各占一格，有图放图，无图只写一次姓名。
9. **照片对象**：本机工作存档只保存 `path: images/<record_id>/<随机名>.<ext>`；导出归档包时临时附加 `data`（Base64），导入时重新落盘并去掉 `data`。支持 JPG / PNG / WEBP / BMP / GIF，单张上限 15MB（由 `config.py` 控制），Pillow 校验真实性并修正 EXIF 方向。第 3 阶段新增可选照片级字段 `ai_modes`（已运行过的识别模式列表，取值同 `AI_MODES`，去重、过滤非法值）与 `ai_updated_at`（最近识别时间）；旧记录/旧归档缺省时自动忽略。归档导入与手机回传重新落盘照片时通过 `copy_photo_ai_meta()` 保留这两个字段。
10. **第 3 阶段 AI 字段（均为可选、向后兼容）**：
   - `checklist_items[].photos`：检查项级现场照片数组（默认 `[]`），允许未判为“不符合”的检查项（如核查设备合格证、计量标签、温湿度仪表）拍照并运行 AI 识图；上传仍走 `POST /api/records/{id}/photos?kind=item`，由前端挂到 `item.photos` 后 PUT 保存。
   - `checklist_items[].ai_ocr_note` / `ai_vision_note`：检查项级只读 AI 参考（默认 `""`）；`ocr_verify` 与 `record_transcribe` 写 `ai_ocr_note`，`vision_defect` 写 `ai_vision_note`；NC 卡片同名字段沿用第 1 阶段约定。
   - **只读参考原则**：AI 只写 `ai_*_note` 与照片的 `ai_modes/ai_updated_at`，绝不自动改动 `description`、`record_summary`、`severity`、`review`、子项 `status` 等人工结论字段。只有审核员点击“覆盖填入描述 / 追加到描述末尾”或“疑似超期，一键转为不符合并生成 NC”时，前端才会修改人工字段并保存。
   - 过期/临期告警以固定标记写入备注文本：`【AI 核验预警：识别到日期 YYYY-MM-DD 已过期】`、`【临期提醒：YYYY-MM-DD 即将到期】`、`【效期核验通过：YYYY-MM-DD 在有效期内】`、`【未识别到明确的有效期日期，请人工核对】`；前端 `SA.aiNoteLevel()` 据此高亮并显示“疑似超期”按钮。
   - 归一化：`normalize_record()` 为每个检查项补齐 `photos/ai_ocr_note/ai_vision_note` 默认值；`_normalize_photo()` 通过 `copy_photo_ai_meta()` 保留合法 `ai_modes` 与 `ai_updated_at`。JSON/XML 归档、Word/PDF 导出无需改变 Schema 版本（仍为 `1.0`）。
11. **第 4 阶段整改闭环字段约定（不改 Schema 版本，复用既有字段）**：
   - `nc_records[].rectification.resp_sign`：字符串。既可以是姓名/确认文字（旧数据、手填），也可以是责任人电子签名 PNG data URL（`data:image/png;base64,...`，来自整改 HTML 的 Canvas 手写签名）。后端 `normalize_record()` 原样保留；`docx_exporter` / `pdf_exporter` 检测到 `data:image/` 前缀时嵌入为签名图片，否则按文字输出；PC 端 NC 卡片显示签名图片预览 + “清除签名”。回执导入会校验该 data URL 必须是图片且 ≤2MB（`decode_data_url`）。
   - `nc_records[].rectification.photos_after`：整改后对比照片数组，结构与现场照片一致 `{id, filename, mime, path, caption}`；回执导入解码 Base64/data URL 后经 `Storage.save_image()` 校验并落盘到 `data/images/<record_id>/`，保留原始 `id/filename/caption`。
   - `nc_records[].review`：`decision`（`pending` 待评审 / `accepted` 接受关闭 / `rejected` 驳回重改）、`comment`（评审意见；驳回时前端强制非空）、`close_date`（`accepted` 自动当天，其他清空）。回执合并**不改** `review`；二次提交后仍保持上次评审结论，由审核员复审更新。
   - `meta.status`：`draft` 草稿 / `completed` 已完成（待整改评审） / `closed` 已归档（全部 NC 接受关闭后，评审台可一键标记）。
   - `prev_unclosed_ncs[].onsite_review`：`{result: pending|closed|open, note, checked_at, photos}`；PC 端【确认落实并关闭】将 `result` 置 `closed`、`checked_at` 置当天，`note` 为空时写入默认复核备注“现场复查确认已落实整改。”。
   - 检查项与 NC 的 AI 字段、照片 `ai_modes/ai_updated_at`、`meta.signature_images` 等均保持第 1~3 阶段约定，第 4 阶段未修改其语义。
12. **标题元数据与旧记录兼容（修复 5）**：
   - 模板 `template_name` / `title_template` 在新建记录时写入 `meta.template_name` / `meta.title_template` / `meta.template_id`；规则定义统一在 `services/title_rules.py`，前端镜像为 `static/js/utils.js`（`SA.buildTitle / SA.documentTitle / SA.composeTitle`）与 `static/mobile/mobile-utils.js`（`M.buildTitle / M.documentTitle`）。
   - `meta.document_title`：报告标题，唯一展示与导出字段。新建时若 `POST /api/records` 传入 `document_title` 则直接采用，否则按 `template_name` + `title_template` + `title_prefix` 自动生成。PC 新建任务弹窗只读预览自动生成的报告标题；进入记录页后，报告标题就是页头大标题，可直接就地修改（`onTitleEdit/onTitleBlur`）。修改「受检对象」时，未手动改过的标题随 `SA.composeTitle()` 自动更新（`onPrefixInput`）；手动改过标题后保留人工标题并显示「标题恢复自动」（`resetTitle`）。不再有单独的“最终报告标题”表单行或“按规则重新生成”按钮。后端 `document_title` 优先保存与旧记录回退逻辑保持不变。
   - 展示统一取 `meta.document_title`：工作台列表（`summarize_record` 返回 `title` 与 `template_name`）、记录编辑页标题、手机端任务标题（`M.documentTitle(meta)`）、手机端本机缓存任务列表、Word/PDF 导出（`presentation.build_document_context().title`）、整改 HTML 标题（`services/rectify_export.py`）均优先使用该字段。
   - **旧记录兼容**：旧记录 JSON 没有 `document_title`（或为空）时，`normalize_record()` 不报错，使用原有规则回退：若 `meta.template_name` 为空（旧记录未保存模板元数据）则按第 1 阶段 `build_title(title_prefix)` 智能后缀生成（如 `品质部过程监督检查记录`），并保留 `template_name=""` 不虚构模板信息；再次保存后即写入推导出的 `document_title`。旧模板文件缺少 `template_name/title_template` 时自动推导后再用于新建记录；旧归档导入、XML/JSON 往返同样适用，Schema 版本仍为 `1.0`。

### 5.3 Schema 字段字典（速查）

**记录顶层**

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `schema_version` | string | 是 | 固定 `"1.0"`（四阶段通用，向后兼容） |
| `meta` | object | 是 | 记录元信息与签字（见下表） |
| `checklist_items` | array | 是 | 检查项，至少 1 项；`normalize_record()` 保证序号唯一、分值 1~100、评分钳制在 `[0,max_score]` |
| `nc_records` | array | 是 | 当前任务不符合项卡片；子项 `fail` 自动补建，空白卡自动撤销 |
| `prev_unclosed_ncs` | array | 是 | 上期遗留未关闭 NC（含 `source_record_id`、`onsite_review`） |

**`meta`**

| 字段 | 类型 | 说明 |
|---|---|---|
| `record_id` | string | `GCJL-YYYY-NNN`，创建后不可修改 |
| `title_prefix` | string | 受检工序/部门/供方等输入名称，用于按规则生成建议标题 |
| `document_title` | string | 修复 5：最终报告标题（可手动编辑）；旧记录缺失时回退原标题规则自动推导 |
| `template_id` | string | 修复 5：创建时使用的模板 ID（可空；旧记录可能缺失） |
| `template_name` | string | 修复 5：模板规范名称（如 `过程监督检查记录` / `供方调查表`）；旧记录默认 `""` |
| `title_template` | string | 修复 5：标题格式模板（可空，过程监督检查记录为空）；旧记录默认 `""` |
| `check_date` | string | 检查日期 `YYYY-MM-DD`；第 3 阶段效期比对基准 |
| `total_score` / `max_total_score` | int | 后端按 `checklist_items` 实时重算 |
| `status` | enum | `draft` / `completed` / `closed` |
| `prev_record_id` | string | 上期归档记录编号，可为空 |
| `signers` | object | 规范签字人记录：`leader/deputy/members/auditee` → `[{id, name, image}]`，可含未手写的待签位；新代码唯一读写此字段 |
| `signatures` | object | 旧读取方镜像：各角色姓名以 `、` 连接；由 `signers` 派生 |
| `signature_images` | object | 旧读取方镜像（可选）：有图片签名时各角色为单个 PNG data URL 或按签字人顺序排列的数组（`""` 为空位）；由 `signers` 派生 |
| `created_at` / `updated_at` | string | 本地时区 ISO 时间戳；`updated_at` 每次保存刷新 |

**`checklist_items[]`**

| 字段 | 类型 | 说明 |
|---|---|---|
| `item_no` | int | 检查项序号（正整数、唯一） |
| `max_score` / `score` | int | 满分（1~100，缺省 5）/ 得分（0~max_score） |
| `raw_text` | string | 子问题以 `\n` 拼接（第 3 阶段推荐模式/视觉标准原文来源） |
| `sub_items[]` | array | `{sub_id, text, status}`；`status ∈ pending/pass/fail/na` |
| `record_summary` | string | 人工检查记录（第 3 阶段“一键采纳”写入此字段） |
| `resp_dept` / `resp_person` | string | 责任部门 / 责任人 |
| `photos[]` | array | 第 3 阶段新增，检查项级照片（结构见下） |
| `ai_ocr_note` / `ai_vision_note` | string | 第 3 阶段新增，只读 AI 参考，不进入正式导出表格，采纳后才写入人工字段 |

**`nc_records[]` / `prev_unclosed_ncs[]`**

| 字段 | 类型 | 说明 |
|---|---|---|
| `nc_id` | string | `NC-{记录号后段}-{两位序号}`；上期遗留带 `source_record_id` |
| `linked_item_no` / `linked_sub_id` | int / string | 关联检查项与子问题 |
| `severity` | enum | `一般` / `严重` / `观察项`（非法值回退 `一般`） |
| `description` | string | 不符合事实描述（人工或“一键采纳”写入） |
| `photos_before[]` | array | 整改前现场照片（结构见下） |
| `ai_ocr_note` / `ai_vision_note` | string | 只读 AI 参考；Word/PDF 附件以“AI-OCR 辅助记录 / AI 视觉辅助记录”展示 |
| `resp_dept` / `resp_person` / `due_date` | string | 责任部门 / 责任人 / 整改期限 `YYYY-MM-DD` |
| `rectification.measures` | string | 整改措施说明（多行文本） |
| `rectification.finish_date` | string | 整改完成日期 `YYYY-MM-DD` |
| `rectification.photos_after[]` | array | 整改后对比照片（回执导入落盘） |
| `rectification.resp_sign` | string | 责任方确认文字或电子签名 PNG data URL |
| `review.decision` | enum | `pending` / `accepted` / `rejected` |
| `review.comment` | string | 评审意见（驳回原因必填由前端保证） |
| `review.close_date` | string | 关闭日期；`accepted` 且空时后端自动写当天，其他清空 |
| `onsite_review`（仅上期遗留） | object | `{result: pending/closed/open, note, checked_at, photos[]}` |

**照片对象（现场 / 整改前后 / 上期复查通用）**

| 字段 | 类型 | 说明 |
|---|---|---|
| `id` | string | `ph_...`；工作存档中照片唯一标识 |
| `filename` / `mime` / `caption` | string | 原始文件名 / MIME / 说明 |
| `path` | string | 本机相对路径 `images/<record_id>/<随机名>.<ext>` |
| `ai_modes[]` / `ai_updated_at` | array / string | 可选；已运行的 AI 模式（`ocr_verify/vision_defect/record_transcribe`）与最近识别时间 |
| `data` | string | 仅归档包/回执内临时携带（Base64 或 data URL）；落盘后移除 |

---

## 6. REST API 接口

PC 主控台默认地址：`http://127.0.0.1:8000`；手机端 HTTPS 地址：`https://<局域网IP>:8443/mobile/`。交互式 OpenAPI 文档：`/api/docs`；OpenAPI JSON：`/api/openapi.json`。第 2 阶段新增接口见第 15.4 节；第 3 阶段新增 `/api/ai/*` 接口见第 16.4 节；第 4 阶段新增整改闭环接口见第 17.4 节，全部接口汇总索引见第 18.1 节。`POST /api/records/{id}/photos` 的 `kind` 现允许 `before | after | item`（`item` 为检查项照片，仅作语义区分，落盘逻辑相同）。

### 6.1 通用约定

- 成功：HTTP 200 + JSON；文件导出为二进制流。
- 业务错误：`{ "detail": "中文错误说明", "code": "error_code" }`，HTTP 400/404/409/413/422/500/503。
- 校验错误：HTTP 422，`detail` 为可读字符串。
- 导出响应带 `Content-Disposition: attachment; filename*=UTF-8''...`；PDF 另带 `X-PDF-Engine: word-com | reportlab-fallback`。
- **局域网访问保护**：回环客户端访问 `/api/*` 免令牌；非回环客户端访问除 `/api/health`、`/api/mobile/ca.crt` 外的 `/api/*` 与 `/media/*` 时，必须通过 `X-SiteAudit-Token` 请求头或 `?token=` 携带访问令牌。令牌优先取 `SITE_AUDIT_TOKEN`，未配置时自动生成并保存在 `data/auth_token.txt`；PC 端手机二维码会附带令牌。带 `Origin` 的浏览器请求还必须来自同源、回环、私有网段或 `.local`，否则返回 403。这是共享令牌保护，不是账号/角色权限系统。

### 6.2 系统

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/health` | 健康检查 `{status, app, version, phase}` |
| GET | `/api/system/info` | 版本、Schema、数据目录、Word 模板是否存在、PDF 策略、模板/记录数量 |
| GET | `/` | 主控台单页 `static/index.html` |
| GET | `/static/*` | 离线静态资源 |
| GET | `/media/<record_id>/<file>` | 已上传现场照片 |

### 6.3 检查表模板

| 方法 | 路径 | 请求 | 响应/说明 |
|---|---|---|---|
| GET | `/api/templates` | — | 模板数组（含 `item_count/sub_count/max_total_score`），按更新时间倒序 |
| POST | `/api/templates/parse` | `multipart/form-data`，字段 `file`（.pdf/.docx/.xlsx/.xlsm，≤30MB） | 模板草稿 `{name, source_filename, source_type, default_max_score, items, warnings}`，**不落盘** |
| POST | `/api/templates` | JSON 模板草稿（无 `template_id` 则生成） | 规范化并保存，返回带统计字段的模板 |
| GET | `/api/templates/{template_id}` | — | 单个模板；不存在 404 |
| PUT | `/api/templates/{template_id}` | JSON（items 重新规范化，保留 `created_at`） | 更新后的模板；重复序号/非法分值 422 |
| DELETE | `/api/templates/{template_id}` | — | `{ok: true}`；已建记录不受影响 |

### 6.4 检查记录

| 方法 | 路径 | 请求 | 响应/说明 |
|---|---|---|---|
| GET | `/api/records` | — | `{records: [摘要], total}`，摘要含 `total_score/max_total_score/nc_count/open_nc_count/prev_unclosed_count/sub_counts/item_count/updated_at` |
| GET | `/api/records/next-id?year=2026` | — | `{record_id: "GCJL-2026-001"}`（预览下一个编号） |
| POST | `/api/records` | `{template_id, title_prefix?, check_date?, prev_record_id?, prev_unclosed_ncs?}` | 新建记录；自动生成编号，默认 `status=draft`、各项 0 分未检 |
| GET | `/api/records/{record_id}` | — | 完整规范记录 |
| PUT | `/api/records/{record_id}` | 完整记录 JSON | 规范化保存并返回；`meta.record_id` 不允许修改；自动同步 NC/总分 |
| DELETE | `/api/records/{record_id}` | — | 删除记录 JSON 与 `data/images/<record_id>/`，`{ok: true}` |
| POST | `/api/records/{record_id}/photos?kind=before\|after` | `multipart/form-data`，字段 `file`（图片，≤15MB） | 校验并落盘，返回 `{photo: {...}, kind}`；不直接修改记录，由前端挂到目标 NC 后 PUT 保存 |
| POST | `/api/records/parse-archive` | `multipart/form-data`，字段 `file`（.json/.xml） | 只读解析上期归档：`{record_id, title, check_date, total_score, max_total_score, nc_count, unclosed_count, unclosed_ncs}` |
| POST | `/api/records/import` | `multipart/form-data`：`file`、`overwrite=true\|false` | 导入 JSON/XML 归档并还原图片；记录已存在且未覆盖返回 409 `code=record_exists` |

### 6.5 导出

| 方法 | 路径 | 响应 |
|---|---|---|
| GET | `/api/records/{record_id}/export/json` | 自包含 JSON（`application/json; charset=utf-8`），照片写入 `photo.data` |
| GET | `/api/records/{record_id}/export/xml` | 自包含 XML（`application/xml; charset=utf-8`），类型无损映射 |
| GET | `/api/records/{record_id}/export/docx` | Word 套打 `.docx`（含附件 NC 追踪表、照片、签名） |
| GET | `/api/records/{record_id}/export/pdf?engine=auto\|word\|fallback` | `.pdf`；默认 `auto`：Windows 优先 Word，失败回退；`word` 强制 Word，失败 503；`fallback` 强制 ReportLab |

---

## 7. 归档格式

### 7.1 JSON 归档包

结构与本机记录一致，唯一区别是每张现场照片额外带 `data`（Base64 原始图片字节）：

```json
{
  "id": "ph_ab12cd34ef",
  "filename": "现场照片.jpg",
  "mime": "image/jpeg",
  "path": "images/GCJL-2026-001/9e97997e999e41e1.jpg",
  "caption": "",
  "data": "/9j/4AAQSkZJRgABAQAA..."
}
```

- 导出：`services/archive.py::export_json_bytes(record, storage)` 读取 `data/images/` 中实际文件并内嵌；找不到文件时跳过 `data`（不报错）。
- 导入：`import_archive_bytes()` 先用 `normalize_record()` 校验，再把 `data` 解码为新文件保存到本机 `data/images/<record_id>/`，去掉 `data` 后保存记录。`path` 在本机重新生成，不复用来源路径。

### 7.2 XML 归档包（`siteaudit-typed-v1`）

使用 `xmltodict` 做字段映射，每个节点带 `type="object|array|string|integer|float|boolean|null"`，数组元素统一用 `<item>` 包裹，因此空字符串、空数组、整数、小数、布尔、null、Unicode 均可往返无损：

```xml
<?xml version="1.0" encoding="utf-8"?>
<SiteAuditRecord format="siteaudit-typed-v1">
  <schema_version type="string">1.0</schema_version>
  <meta type="object">
    <record_id type="string">GCJL-2026-001</record_id>
    <total_score type="integer">8</total_score>
    <max_total_score type="integer">95</max_total_score>
    <signatures type="object">
      <leader type="string">李组长</leader>
      <deputy type="string"></deputy>
      ...
    </signatures>
    ...
  </meta>
  <checklist_items type="array">
    <item type="object">
      <item_no type="integer">1</item_no>
      <sub_items type="array">
        <item type="object">
          <sub_id type="string">1-1</sub_id>
          <text type="string">现场是否有文件指导生产？</text>
          <status type="string">pass</status>
        </item>
      </sub_items>
    </item>
  </checklist_items>
  <nc_records type="array">...</nc_records>
  <prev_unclosed_ncs type="array">...</prev_unclosed_ncs>
</SiteAuditRecord>
```

函数区分：

- `record_to_xml(record)` / `xml_to_record(bytes)`：纯结构转换，不读写图片（用于单测与内部流转）。
- `export_xml_bytes(record, storage)`：**生成对外归档包**，先内嵌照片 `data` 再转 XML；HTTP 导出接口使用此函数。
- XML 解析禁用实体扩展（`disable_entities=True`），只接受 `SiteAuditRecord` + `format="siteaudit-typed-v1"`；非法 XML/错误根节点返回 422。

---

## 8. Word 套打模板

文件：`templates/check_record_template.docx`（A4 横向，页边距上下 1.0/0.9cm、左右 1.3cm，主表总宽 27.1cm）。

- 主表列宽：`1.15 / 1.95 / 9.1 / 9.9 / 2.5 / 2.5 cm`，对应原表“序号 / 分值（0-5）/ 检查项目 / 检查记录 / 责任部门 / 责任人”；
- 表头行设置 `tblHeader` 跨页重复；数据行 `cantSplit` 禁止行内断页；表尾合并前三列与后三列显示得分；
- 附件页自动追加《附件：不符合项（NC）及整改闭环追踪表》（第 4 阶段升级）：3 列网格 `3.1 / 12.0 / 12.0 cm`，每张 NC 五行卡片：
  1. 头部（合并三列）：`nc.header_text` 固定两行——第一行 `NC 编号 ｜ 严重程度 ｜ 关联`，第二行 `责任部门 ｜ 责任人 ｜ 整改期限 ｜ 状态`；修复 2 为表头行设置最小行高 1.0cm（`atLeast`）与上下 95 twips 内边距、舒适字号/行距，避免单行挤压或右侧状态被截断；
  2. 不符合事实（标签列 + 合并内容列）：`description_text`（含人工描述与 AI 辅助备注）；
  3. **整改前后对比照片**：标签列 + 左单元格“整改前照片” + 右单元格“整改后照片”，同一行左右并排嵌入 `InlineImage`；无照片时显示占位文字；
  4. 整改情况（合并内容列）：整改措施、整改完成日期、责任方签字（电子签名 data URL 渲染为图片，文字确认显示文字）；
  5. 评审结论（合并内容列）：评审结论（接受关闭/驳回重改/待评审）、评审意见、实际关闭日期；
- 末尾附《上期遗留未关闭不符合项复查表》，无遗留时显示空态行；
- **行高与图片适配（修复 2）**：模板生成脚本 `scripts/build_word_template.py::_normalize_tr_heights()` 与导出器 `services/docx_exporter.py::_normalize_row_heights()` 会把所有 `w:trHeight` 的空/`exact` 规则改为 `atLeast`，只保留最小高度，内容变多时行自动增高，不会裁掉对比照片或表头文字；重新生成的 `templates/check_record_template.docx` 已不含任何 `exact` 行高。NC 各内容行（不符合事实/照片/整改情况/评审结论）最小高度 0.95~1.1cm，并允许跨页；
- 所有占位符可在 Word 中直接微调，详见 `templates/README.md`。修改模板后无需重启服务，下次导出即生效（模板文件被 `render_docx` 每次读取）。

### 导出上下文变量（docxtpl）

| 变量 | 说明 |
|---|---|
| `title` | 报告标题：优先 `meta.document_title`（记录页头可就地修改，默认随受检对象与模板规则自动生成），旧记录缺失时按 `title_prefix` + 模板元数据回退生成 |
| `check_date_cn` | `2026 年 3 月 31 日` |
| `record_id` / `title_prefix_display` / `status_label` / `total_display` | 编号、受检对象、状态中文、`8 分（满分 100 分）` |
| `signature_slots[]` | 按角色、签字人记录顺序展开的签字位（含待签位）：`id/role/role_label/index/name/image`，`index` 仅用于展示顺序 |
| `signature_rows[]` | Word 模板用的两列签名表行；每格包含 `caption/image`，行数随实际签字位数量变化 |
| `items[]` | `item_no, max_score, score, item_text, record_text, resp_dept, resp_person`；`record_text` 自动拼接检查记录与关联 NC 摘要 |
| `ncs[]` | `nc_id, header_text, description_text, review_line, measures, finish_date, resp_sign, before_imgs[], after_imgs[]` 等 |
| `nc_count` / `prev_ncs[]` / `prev_count` / `prev_record_display` | 附件统计与上期遗留复查表数据 |

### 签名与照片嵌入

- `services/presentation.py::signature_slots()` 直接读取 `canonical_signers(meta)`，每个 `meta.signers[role]` 条目输出一格（已签图片或待签姓名），角色没有任何记录时输出一个空白占位格。`docx_exporter.py` / `pdf_exporter.py` 将签字位两两排表：有图时姓名只出现在标签里，无图/待签时标签只写“xx签字：”并在内容处写一次姓名；每张签名以 `InlineImage(width=Cm(2.8))` 渲染。NC 责任方 `rectification.resp_sign` 若为图片 data URL，同样转 PNG 以 `InlineImage(width=Cm(2.8))` 嵌入“责任方签字：”之后；若为文字则原样输出。
- 现场照片通过 `Storage.read_photo_as_png_or_jpeg()` 统一转 JPEG（修正 EXIF 方向、压平透明通道、限制最大边 1800px）。附件对比照片在左右单元格内按比例适配到 **最大宽 5.8cm × 最大高 5.0cm**（`docx_exporter._fit_image_cm`：横图受限宽、竖图受限高，均不拉伸变形、不超出单元格），多张时在同一单元格内自动换行；照片单元格上下内边距 100 twips、左右 110 twips；字节相同的照片可能被 Word 复用为同一 media 文件，不影响显示。

---

## 9. PDF 导出策略

`services/pdf_exporter.py::export_pdf(record, storage, output_dir, engine="auto")` 返回 `(pdf_path, used_engine)`：

1. **Word 引擎（独立 Word COM，`win32com.client.DispatchEx("Word.Application")`）**：仅 `sys.platform == "win32"` 且 `engine in ("auto","word")` 时执行。先 `render_docx()` 生成源 DOCX，再通过独立 Word 实例打开并 `SaveAs(..., FileFormat=17)` 转 PDF（仅退出自己创建的 Word 实例，不影响用户正在编辑的 Word 文档；导出路由为同步 `def` 由线程池执行，不阻塞事件循环）。成功即返回，`used_engine="word-com"`。
2. **回退引擎（ReportLab）**：`engine="auto"` 且 Word 不可用/转换失败，或 `engine="fallback"` 时，直接按同一套列宽、文案、附件结构排版生成 PDF，`used_engine="reportlab-fallback"`。中文优先注册本机 `simsun.ttc` / `simhei.ttf`（Windows 字体目录，WSL 兼容 `/mnt/c/Windows/Fonts`），找不到时退回 ReportLab 内置 `STSong-Light` CID 字体。
3. **强制 Word**：`engine="word"` 在非 Windows 或 Word 失败时返回 503 与中文提示，不静默回退。

前端导出按钮不传 `engine`（即 `auto`）；导出完成 Toast 会提示实际使用的引擎。PDF 响应头 `X-PDF-Engine` 便于排查。第 4 阶段起，回退引擎的附件《整改闭环追踪表》同样采用 3 列 `3.1/12.0/12.0cm`：整改前照片在左单元格、整改后照片在右单元格并排（同侧多图每行最多 2 张嵌套网格，列宽 `5.75cm/5.75cm`），照片经 `_photo_images(...max_w_cm=5.8, max_h_cm=5.0)` 等比缩放（修复 2），行高自动适应内容而非截断；责任方电子签名用 `_signature_inline()` 以 `[责任方签字：| 图片]` 小表嵌入，不再输出 data URL 文本。标题取自 `meta.document_title`。

> 说明：回退引擎是为“未安装 Word 也能出 PDF”提供的兼容排版，视觉与原表高度一致但分页行数可能因字体度量与 Word 略有差异；需要与 Word 版式逐像素一致时请安装 Microsoft Word 并使用 `auto/word`。

---

## 10. 前端架构与维护提示

- **无构建**：`static/index.html` 顺序加载本地 Vue 与业务脚本：`vendor/vue → libs/qrcode → utils.js → ai-shared.js → api.js → sa-icon.js → signature-pad.js → ai-note.js → ai-console.js → nc-card.js → dashboard.js → template-studio.js → rectify-review.js → record-editor.js → app.js`；所有组件用 Options API + 模板字符串，便于 DeepSeek 直接修改。样式加载顺序：`base.css → dashboard.css → editor.css → mobile-entry.css → ai.css → rectify.css → responsive.css`。
- **根模板在 HTML 中（in-DOM template）**：`static/index.html` 里的自定义组件/图标标签必须写完整闭合标签（如 `<sa-icon ...></sa-icon>`），不能写 `<sa-icon .../>`，否则浏览器 HTML 解析器会把后续兄弟节点吞进图标组件。JS 文件里的模板字符串不受此限制。
- **全局工具**：`window.SiteAudit`（`utils.js`）挂载 `API`、`components`、`labels`、`photoUrl`、`todayISO`、`formatDateTime`、`statusLabel`、`sourceLabel`、`severityClass`、`buildTitle`、`ncPrefix`、`nextNcId`、`isUntouchedNc`、`triggerDownload`。`app.js` 把常用展示函数注册为 `globalProperties`，模板可直接调用。第 3 阶段由 `ai-shared.js` 追加：`AI_MODES`（模式定义：key/label/busy/icon/field/title）、`AI_MODE_MAP`、`aiModeLabel/aiModeShort`、`recommendAiMode`（与后端同词表镜像）、`aiNoteLevel/aiNoteLines`（预警标记解析与逐行高亮）、`aiPhotoKey`、`aiCollectPhotos`、`aiPendingPhotos`（待分析照片筛选）、`aiAdoptText`（覆盖/追加/去重）。
- **组件职责**：
  - `Dashboard`：列表/统计/新建任务弹窗/归档导入/上期归档解析；用一次性事件 `new-modal-consumed` 通知根组件清除模板预选参数，避免返回工作台时重复弹窗。
  - `TemplateStudio`：模板库与全屏可编辑预览；`addItem()` 优先补最小缺失序号；保存前做前端校验，后端再次校验。
  - `RecordEditor`：所有检查项、评分、NC 联动、照片、签名、上期复查、导出与删除。实时总分由计算属性 `totalScore/maxTotalScore` 得出，保存后与后端 `meta` 一致。第 3 阶段负责：检查项照片上传/移除、单图与批量 AI 调用（`analyzePhoto/runItemAi/runNcAi/startAiBatch/cancelAiBatch`）、`applyAiResponse`（未修改时整体采用后端规范记录；识别期间若人工又编辑则只合并 AI 字段）、超期一键转不符合（`requestConvertExpiry/convertExpiryToNc`）、检查项参考区采纳（`adoptItemAi`）。第 4 阶段新增：`reviewMode` 双视图切换（`switchMode`，AI 批量进行中禁止切换）、`generateRectifyHtml()`、`onReceiptFiles()/importReceipts(files)`（多选回执上传、`receiptReport` 导入报告、成功后自动进入评审视图）、`onReviewDecided(payload)`（评审台结论变更后自动保存并提示）、`closeRecord()`（全部关闭后标记 `meta.status='closed'`）、`confirmPrevClosed(p)`（上期遗留一键确认落实关闭）、`exportRecord` 提示改为整改闭环追踪表。
  - `NcCard`：直接操作传入的 `nc` 嵌套对象（父子共享同一响应式对象），通过 `dirty` 事件通知父组件标记未保存；通过 `upload/remove-photo/preview/remove` 事件把 I/O 与删除逻辑留给父组件。第 3 阶段新增：`aiBusy`（当前忙碌键，禁用全部识图按钮并显示转圈）、`aiDeep` + `toggle-deep`（当前 NC 卡片的纸质记录深度识别开关；父组件 `RecordEditor.aiDeep` 为映射表，按 `item:<item_no>` / `nc:<nc_id>` 独立记忆，不再全表联动）、`ai-run` 事件把 `(nc_id, photo, mode, deep)` 交给父组件调用后端；内嵌 `ai-note-box` 只读参考区，`adoptAi()` 实现覆盖/追加到 `nc.description`。**修复 4 起**：`NcCard` 仅保留事实/严重程度/整改前照片与 AI/责任信息，原第 4 阶段的整改预览、责任方签名预览与评审折叠区已全部移除，相关操作统一由【整改评审】视图的 `RectifyReview` 承担（见 19.4）。
  - `RectifyReview`（第 4 阶段）：props `record / recordId / busy`；emits `dirty / decided / generate / import-files / close-record`。自行维护 `selectedId`、`compare{open,before,after,zoomed}`；左侧 NC 列表按评审状态着色，右侧并排展示 `photos_before` 与 `rectification.*`；点击任意照片打开同步放大对比弹窗（Esc / 遮罩 / × 关闭）；`accept(nc)` 置 `accepted` 并写当天 `close_date`；`reject(nc)` 要求评审意见非空；`resetDecision(nc)` 撤回为 `pending`；全部接受关闭时显示闭环横幅与【将主任务标记为已闭环】按钮。所有结论变更 emit `decided` 由父组件 `save(true)` 自动保存。
  - `AiEngine`（`ai-console.js`，挂在 `index.html` 侧栏底部）：本机 AI 引擎状态卡与设置弹窗。自行调用 `/api/ai/status`、`/api/ai/settings`；显示 RapidOCR 与 Ollama 视觉模型两枚状态胶囊（悬停看详情），齿轮打开设置弹窗（经 `<teleport to="body">` 挂到页面根部，避免被侧栏布局裁切）；负责 Ollama 地址、视觉模型、超时、临期天数与两段 Prompt。批量识别不再由该组件承载，进度条/中断/重试/收起改由 `RecordEditor` 在「检查项目」标题栏下方直接渲染。
  - `AiNoteBox`：浅蓝只读参考区，展示 `ai_ocr_note` / `ai_vision_note`，逐行高亮 `lvl-expired/lvl-near/lvl-ok/lvl-warn`；只发出 `adopt({field, kind})`，不直接改人工字段。
- **第 3 阶段前端数据流**：点击单图识图 → 若有未保存修改先 `save(true)`（会整体替换 `this.record`，因此之后一律按 `nc_id/item_no/photo_id` 重新定位）→ `POST /api/ai/analyze` → 后端写参考字段并保存 → 返回完整规范记录 → `applyAiResponse` → 参考区/照片状态刷新。批量识别由 `SA.aiPendingPhotos(record)` 生成待分析列表（`photo.ai_modes` 为空的检查项照片 + NC 整改前照片），按列表逐张 `await` 串行请求，每张完成后 `await $nextTick()` 刷新进度；`aiAbort` 在每张开始前检查，`cancelAiBatch()` 仅置位，因此当前在途照片会正常完成并保存；失败项记录 `{key,label,filename,mode,error}`，`startAiBatch(true)` 仅重跑仍处于待分析状态的失败键。
- **未保存保护**：根组件 `beforeunload` 与 `navigate()` 会检查 `$refs.editor.dirty`；`RecordEditor.save()` 会整体替换 `this.record` 为后端规范化结果。
- **第 4 阶段前端数据流**：点击【生成整改分发包】→ 若 `dirty` 先 `save(true)` → `POST /api/export/rectify_html/{id}` 下载 blob → `SA.triggerDownload`。点击【导入整改回执】→ 过滤 `.json/.xml` → 先保存未保存编辑 → `POST /api/records/{id}/rectify_receipts`（FormData 字段 `files` 可重复）→ 用返回的完整规范记录替换 `this.record`、展示 `receiptReport` → 若 `applied_count>0` 自动进入评审视图。评审台结论操作直接修改传入的 `nc.review` → emit `dirty` + `decided` → 父组件 `save(true)` → 后端 `normalize_record()` 自动补关闭日期/清空非 accepted 的关闭日期。**导入回执后必须整体替换 `this.record`（而不是局部改 NC），否则会与后端已落盘的规范化结果不一致。**
- **样式文件**：按 `base.css → dashboard.css → editor.css → mobile-entry.css → ai.css → rectify.css → responsive.css` 顺序加载；设计变量集中在 `base.css` 的 `:root`，全站统一使用：字体 `--font-sans / --font-display / --font-mono`；字号阶梯 `--text-2xs(11) / --text-xs(12) / --text-sm(13) / --text-md(14) / --text-lg(16) / --text-xl(18) / --text-2xl(20) / --text-3xl(24) / --text-4xl(28)`；控件高度 `--control-h(34) / --control-h-sm(30) / --control-h-xs(28) / --control-h-2xs(24)`；语义文字色 `--red-ink / --amber-ink / --green-ink / --blue-ink` 等；圆角 `--radius(8) / --radius-md(6) / --radius-ctrl(4) / --radius-pill`；顶部面板共用高度 `--editor-top-panel-h(177px)`；渐变 `--grad-accent / --grad-brand / --grad-tile / --grad-success / --grad-danger / --surface-accent`。组件 CSS 中不再写任意 px 字号或重复的品牌渐变/语义色，新增界面优先复用 `.btn/.input/.panel/.pill/.icon-btn/.text-btn/.modal` 等基础类；手机端 `static/mobile/mobile.css` 使用同源的 `--m-*` 变量（相同字体栈、强调色蓝与语义色，保留 44px+ 触控尺寸）。第 4 阶段评审台样式集中在 `rectify.css`（类名前缀 `review- / rcm- / rri- / pane- / editor-mode-tab / receipt-report / prev-close-btn`），评审概览与检查记录页的「签字确认」统一为同一白色面板表面（同边框、同阴影、同内边距，并共用 `--editor-top-panel-h: 177px` 最小高度），切换标签时顶部面板颜色与高度完全一致。**交互配色规则**：主题蓝只承担两种职责——①当前视图/弹窗的主动作（实心蓝，每屏一个，无执行条件时置灰禁用）；②被点选的导航、筛选卡、视图标签、评分、严重程度、AI 模式等中性选择（实心蓝，未选中统一中性）。绿/红/琥珀/灰只表达语义结果（符合/不符合/不适用、接受关闭/驳回、状态与告警），未选中的语义按钮同样为中性底；删除等破坏性操作仅悬停变红；禁用态一律中性灰，不保留蓝色。
- **离线要求**：不要引入任何 CDN、Google Fonts、远程图标库；Vue 版本固定在 `static/vendor/vue.global.prod.js`。

---

## 11. 第 2~4 阶段扩展接口（均已实现）

`extensions/` 目录仅保留设计说明与验收对照，当前不被 `app.py` 导入；第 2 阶段接口在 `app.py` 内实现，第 3/4 阶段分别由 `services/ai_routes.py`、`services/rectify_routes.py` 提供 `build_*_router(storage)` 并由 `create_app()` `include_router` 挂载。Schema 中 `ai_ocr_note`、`ai_vision_note`、`rectification`、`review`、`signature_images`、`onsite_review` 均已在第 1~4 阶段实际使用。

### 第 2 阶段：手机端离线 PWA（**已实现**，实际见第 15 节）

- 实际代码：`static/mobile/`（入口、manifest、sw.js、db.js、mobile-*.js、icons）、`static/libs/`（JSZip / QRCode / jsQR 本地库）、`services/mobile_sync.py`、`services/https_cert.py`、`services/network.py`、`services/server_runner.py`；`extensions/phase2_pwa/README.md` 保留设计概览与验收对照。
- 实际接口：`GET /api/mobile/link/{record_id}`、`GET /api/mobile/ca.crt`、`GET /api/mobile/task/{record_id}`、`POST /api/mobile/sync_upload`（ZIP 或 JSON+图片表单）；手机页面 `/mobile/`、`/mobile/sw.js`、`/mobile/manifest.json`。
- 同步策略：手机拉取 PC 记录 → 本机 IndexedDB 自动保存 → 通道 A 局域网回传（整包覆盖更新，保留 PC `created_at`）或通道 B 离线导出 ZIP 后在 PC 工作台手动导入；本机存在未回传修改时自动打开本地版本，手动重新拉取需确认覆盖。

### 第 3 阶段：本地离线 AI（**已实现**，详见第 16 节与 `AI_OFFLINE_TEST.md`）

- 实际代码：`services/ai_service.py`（引擎/设置/串行锁）、`services/ai_routes.py`（路由，由 `app.py::create_app()` 通过 `include_router` 挂载）、`static/js/ai-shared.js`、`static/js/components/ai-note.js`、`static/js/components/ai-console.js`、`static/css/ai.css`；`extensions/phase3_ai/README.md` 保留最初的设计概览与预留协议。
- 实际接口为任务书指定的 `/api/ai/*`：`GET /api/ai/status`、`GET/PUT /api/ai/settings`、`POST /api/ai/recommend`、`POST /api/ai/analyze`（三种模式 `ocr_verify` / `vision_defect` / `record_transcribe`，支持 `mode="auto"` 按检查项原文自动推荐）。
- 约束：Ollama 地址仅允许 `localhost / 127.0.0.1 / [::1]`；`httpx` 关闭系统代理；模型不可用时快速返回中文错误并保持人工可填写；RapidOCR 与 Ollama 推理全部经模块级 `_AI_LOCK` 串行执行；结果只写 `ai_ocr_note` / `ai_vision_note` 只读参考字段。

### 第 4 阶段：免安装单文件整改端与评审闭环（**已实现**，详见第 17 节与 `FINAL_E2E_CHECKLIST.md`）

- 实际代码：`services/rectify_export.py`（任务数据构建 + 单文件 HTML 渲染）、`templates/rectify_template.html`（纯原生 HTML/CSS/JS 源模板）、`services/receipts.py`（回执 JSON/XML 解析与智能合并）、`services/rectify_routes.py`（路由）、`static/js/components/rectify-review.js`、`static/css/rectify.css`；`extensions/phase4_rectify/README.md` 保留设计概览与验收对照。
- 实际接口：`POST /api/export/rectify_html/{record_id}` 生成 `整改任务_{record_id}.html`；`POST /api/records/{record_id}/rectify_receipts`（multipart 字段 `files` 可重复）一次导入多份 JSON/XML 回执并按 `nc_id` 精准合并 `rectification`。评审结论仍通过既有 `PUT /api/records/{id}` 保存（`normalize_record()` 统一规则）。
- 与原预留设计的差异：原计划“独立固定 `rectify.html` + 手动加载任务包”改为**每期任务生成一个自带初始数据的单文件 HTML**（责任部门双击即用，无需先导入任务包），同时保留“手动加载外部 JSON/XML 回执”按钮；回执格式定为 `siteaudit-rectify-v1`（详见 17.2/17.3）。

---

## 12. 测试与质量

```powershell
# 在项目根目录、已安装 requirements-dev.txt 的环境中
python -m pytest -q
```

- `tests/test_parsers.py`：当前样例 PDF 20 项/42 子问题/100 分、第 14 项跨页续行合并、第 2 项折行还原、自造 DOCX/XLSX 解析、非法输入。
- `tests/test_domain_archive.py`：标题生成、模板校验、NC 编号稳定/递增、空白卡撤销/已填卡保留、关闭日期规则、XML 往返无损、JSON/XML 导出照片 Base64 与导入落盘、上期未关闭提取与复查保存。
- `tests/test_export.py`：Word 模板占位符（含《整改闭环追踪表》标题与前后照片循环占位符）、套打 DOCX 的表格行数/列宽/换行/照片/签名/附件内容、PDF 回退排版与文本校验、无 Word 时强制 word 引擎报错。
- `tests/test_api_workflow.py`：TestClient 覆盖解析→保存模板→建任务→判定→上传照片→导出 4 格式→上期归档→下期复查→导入冲突/覆盖→删除的完整流程与错误码。
- `tests/test_mobile_sync.py`：`/mobile` 静态入口、SW/manifest/本地库可达、任务下发、入口链接、ZIP 新建/更新、JSON+图片表单、内嵌 Base64、签名 data URL 迁移、上期复查照片、错误数据包校验。
- `tests/test_https_cert.py`：本地 CA 与服务器证书生成、SAN 覆盖 localhost/127.0.0.1/::1/局域网 IP、签发关系、CA 复用与 IP 变化时仅轮换服务器证书。
- `tests/test_ai_service.py`（30 项）：模式推荐关键词打分；日期解析（`YYYY-MM-DD`/`YYYY.MM.DD`/`YYYY/MM/DD`/`YYYY年MM月DD日`/紧凑 8 位/仅年月、发证日期等非效期排除、区间起止、`到期` 后缀、OCR `O→0` 与全角、非法日期）；过期/临期 30 天边界/有效/未知判定与固定告警标记；温湿度提取（`℃`/`°F`/`%RH`/范围/负温度/普通 `%` 防误判/全角）；图像预处理（3200×1800→1280×720、小图不放大、透明 PNG 压平、坏图拒绝）；设置仅允许回环地址、局部更新与损坏回退；`/api/ai/status` 模型发现与推荐、离线状态；`/api/ai/analyze` 三模式全链路（模拟 OCR 与 `_do_ollama_chat`，验证只写参考字段、不覆盖人工描述、视觉/深度转录 Prompt 与模型来自设置、图片为 ≤1280px JPEG、`<think>`/代码围栏清理、导出展示上下文含 AI 视觉记录）；Ollama 不可达 503/504 且不改记录；参数错误 422/404；全局锁并发串行（最大并发=1）；领域归一化与照片 `ai_modes` 过滤；检查项照片 JSON 归档往返；手机回传检查项照片软兼容；**真实 RapidOCR 读取生成标签图片并触发过期判定**。

- `tests/test_rectify.py`（12 项，第 4 阶段）：整改前/已有整改后照片压缩为 ≤1200px JPEG data URL；单文件 HTML 100% 自包含（无 `link`/`script src`/外部图片/`http(s)`/`fetch`/`XHR`）、仅打包 `pending/rejected` NC（排除 `accepted`）、驳回意见与已有整改内容带入、`</script>` 注入转义与 U+2028/2029 转义；无待整改 NC 返回 409 `no_open_nc`；回执 JSON/XML 解析与往返一致、格式/日期/空记录错误；按 `nc_id` 精准合并且空白条目跳过（不覆盖其他部门已有整改数据）、未知 NC 跳过、主表检查项/评分/状态/评审结论均不被改动、整改后照片解码校验落盘；JSON+XML 多文件一次合并、二次提交更新、部分文件失败不影响有效文件、全部失败 422 `receipt_import_failed`、损坏 Base64/伪造图片/非法签名拒绝；REST API 生成 HTML（中文附件名）、多选回执上传、评审关闭后重新分发过滤与归档提取不再出现；Word 三列对比表（整改前/后图片位于同一行相邻单元格、责任方电子签名嵌入为图片、接受关闭/驳回重改/关闭日期文案）与 PDF 回退同结构且不泄漏 data URL 文本。

第 4 阶段交付时全量 `python -m pytest -q` 为 **75 passed**（第 1 阶段 33 项 + 第 3 阶段 30 项 + 第 4 阶段 12 项；第 2 阶段相关测试并入前述统计）。修复包完成后的当前复验：当项目根目录样例 PDF 被移走时，全量 `pytest -q` 为 **49 passed, 35 skipped**（依赖样例 PDF 的旧用例由 conftest 自动 skip，其余全部通过）；专项 `tests/test_fixes_phase4_1.py` 8 项全通过。开发期还使用浏览器对真实界面做了完整走查：

1. 第 1 阶段：解析预览→模板库→新建任务→判定/自动建卡/空白卡撤销→照片→手写签名→保存→四种导出下载→上期遗留复查→移动端布局；
2. 第 2 阶段：PC 二维码弹窗→手机 HTTPS 拉取任务并显示“已离线就绪”→上期复查拍照→不符合建卡→两张 3000×2000/2000×2600 大图被 Canvas 压缩为最长边 1600 的 JPEG 存入 IndexedDB→手写签名→断网刷新数据完整保留→离线继续操作自动保存→离线导出 ZIP→恢复网络通道 A 回传→PC 导出带签名/照片的 Word/PDF→PC 工作台手动导入 ZIP→手机用本地 jsQR 识别 PC 二维码截图重新拉取任务。全程无页面异常、无控制台错误。
3. 第 3 阶段（独立临时数据目录 + 仅监听 127.0.0.1 的 Ollama 协议桩，不触碰真实 `data/`）：AI 栏初始 RapidOCR 绿 / Ollama 红→在“AI 设置”把地址改为回环桩端口并保存→两灯全绿、下拉框列出模型并自动推荐 `qwen3-vl:8b`→对生成的中文《特种作业操作证》照片点击【读证件/测效期】，**真实 RapidOCR** 识别出 `有效期至：2025-12-31`、排除发证日期、给出过期 90 天红色预警与温湿度→检查项【追加到描述末尾】→点击【疑似超期，一键转为不符合并生成 NC】→子项转不符合、扣分、新 NC 带入 OCR 记录与照片并持久化→NC 参考区【覆盖填入描述】→NC 照片【AI 看图写隐患】→人工描述保持不变→【追加到描述末尾】→批量识别 3 张：观察到“正在分析第 2/3 张 · 检查项 3 · AI 看图写隐患”、进度 33%→100%、全部成功（真实 OCR 转录工作令 + 桩模型视觉描述）→刷新页面状态/备注/照片识别标记全部保留→开启“纸质记录深度识别”再次转录得到键值对→保存并核对后端 JSON（人工字段仅在被采纳/一键转不符合时改变）→把地址改为未监听端口制造失败：批量失败列表与【重试失败（1）】出现，恢复地址后重试成功→再批量 5 张并在第 4 张时点击【中断】：当前张完成保存，剩余 1 张保持待分析，汇总“已中断：完成 4/5 张”。全程无控制台错误。
   - 真实 Ollama 模型推理未在开发环境执行（当时本机 Ollama 未运行、未拉取模型），视觉/深度转录的模型效果与耗时按 `AI_OFFLINE_TEST.md` 在目标笔记本确认。
4. 第 4 阶段（独立临时数据目录 `data_uitest_p4` + 临时端口 8011，不触碰真实 `data/`，走查后临时文件已清理）：
   - **免安装整改 HTML**（浏览器直接打开生成文件）：无 `script[src]`/`link`/外部资源；2 张待整改 NC 与整改前照片正确渲染；填写整改措施（完成日期默认当天）→ 以文件选择上传 2 张整改后照片，确认 Canvas 压缩（约 54KB/张 JPEG data URL）、预览/计数更新 → PointerEvent 手写签名并保存（PNG data URL 约 14KB，预览显示）→ 责任部门筛选（责任人下拉联动只显示张工）、状态筛选（已填）→ 刷新后 localStorage 恢复措施/日期/2 张照片/签名并显示草稿提示 → 拦截下载导出 JSON（`整改回执_GCJL-2026-001_品质部.json`，仅含已修改的 NC-01，含 2 图 + 签名）与 XML（`SiteAuditRectifyReceipt format="siteaudit-rectify-v1"`，DOMParser 无错误，123KB）→ 清空暂存刷新后通过【手动加载外部 JSON/XML】加载 XML 回执，恢复措施/2 图/签名并提示合并 1 项。无控制台错误。
   - **PC 端整改闭环**：记录页显示 v0.4.0、顶部新增【生成整改分发包】【导入整改回执】、视图标签“检查记录 / 整改评审 2 待闭环”；评审台初始显示待整改卡片与空回执占位；一次多选导入品质部 XML（来自整改页导出）+ 生产部 JSON（含空白 NC-01 条目）→ 导入报告显示合并 2 张（品质部 XML 合并 NC-01；生产部 JSON 合并 NC-02 并跳过空白 1 项）→ 两 NC 状态变“待评审”，人工描述与主表分数保持；NC-01 对比区显示整改前 1 张、整改措施、完成日期、整改后 2 张、PNG 电子签名图片；NC-02 显示整改后 1 张、文字签名；点击整改前照片打开“整改前后同步对比”弹窗，两侧图片同时显示，“同步放大”切换 `zoomed` 后按钮变“还原大小” → 空评审意见点【驳回重改】被阻止；填写驳回意见后驳回成功并自动保存，列表/统计/驳回横幅同步；【接受并关闭】NC-01 后自动记录关闭日期并保存，进度 50%；点击【生成整改分发包】下载 `整改任务_GCJL-2026-001.html`，内嵌数据仅含被驳回的 NC-02，带驳回意见、旧措施、旧整改后照片与签名；再次导入生产部 v2 JSON 回执 → NC-02 措施/2 张新照片/签名更新，评审台仍显示上轮驳回意见待复审；更新评审意见并接受 → 进度 100%，出现“全部 NC 已接受关闭”横幅与【将主任务标记为已闭环】→ 点击后记录状态变 `closed`（已归档），横幅变“主任务已闭环归档”，后端记录 `meta.status=closed`、两 NC 均 accepted 且有关闭日期、总分仍为 5。
   - **上期遗留快速关闭**：打开带 1 条上期遗留 NC 的记录 → 点击【确认落实并关闭】→ 复查结果自动 `closed`、复核日期当天、空备注自动写入默认文案并保存，按钮变为“已确认关闭（可更新复核备注）”。
   - 全程浏览器控制台无错误；真实手机断网、真实 Ollama 模型与正式 Word 人工排版审阅未在开发环境执行，按 `FINAL_E2E_CHECKLIST.md` 现场确认。

该 E2E 脚本属于临时验证工具，不随项目交付；真实手机上的系统 CA 安装、相机硬件唤起与 Windows 防火墙放行仍需按 `MOBILE_OFFLINE_TEST.md` 人工确认。

---

## 13. 后续维护指南（给 WorkBuddy + DeepSeek）

### 常见修改入口

| 需求 | 优先修改位置 |
|---|---|
| 新增/调整检查表列识别关键字 | `services/parsers/common.py::detect_header_field` |
| 调整拆题/折行规则 | `services/parsers/common.py::unwrap_pdf_lines` / `split_questions` |
| 改编号规则（GCJL / NC） | `services/storage.py::next_record_id`、`services/domain.py::nc_prefix/_next_nc_id`、`static/js/utils.js::nextNcId`（三处保持一致） |
| 改评分/NC 联动规则 | `services/domain.py::normalize_record` 与 `record-editor.js::setSubStatus/autoScore/isUntouchedNc`（前端即时体验 + 后端兜底需同步） |
| 改原表版式/占位符 | `scripts/build_word_template.py` 修改后重新运行；或直接用 Word 改 `templates/check_record_template.docx`；同步 `services/presentation.py` 的上下文键名 |
| 改 PDF 回退版式 | `services/pdf_exporter.py` 的样式/表格宽度/内容组装 |
| 改前端界面/配色 | `static/css/base.css` 变量与对应组件 CSS；组件模板在 `static/js/components/*.js`；AI 界面在 `static/css/ai.css`、`ai-console.js`、`ai-note.js` |
| 改 AI 识别模式推荐关键词 | `services/ai_service.py::MODE_KEYWORDS` 与 `static/js/ai-shared.js::MODE_KEYWORDS`（两处保持一致） |
| 改效期解析规则 / 告警文案 | `services/ai_service.py::_classify_date`、`verify_expiry`、`_EXPIRY_KEYWORDS`、`_OTHER_KEYWORDS`；前端告警识别在 `ai-shared.js::aiNoteLevel`（依赖固定标记 `【AI 核验预警`、`【临期提醒`） |
| 改视觉/转录 Prompt 或默认参数 | `services/ai_service.py::DEFAULT_VISION_PROMPT`、`DEFAULT_TRANSCRIBE_PROMPT`、`default_settings()`；用户可在“AI 设置”覆盖（`data/ai_settings.json`） |
| 改 Ollama 调用协议/参数 | `services/ai_service.py::_do_ollama_chat`（`/api/chat`、`think:false` 回退、`options.temperature/num_predict`）、`prepare_image_for_ollama`（1280px） |
| 改批量识别/中断/重试逻辑 | `static/js/components/record-editor.js::startAiBatch/cancelAiBatch/applyAiResponse`、`ai-shared.js::aiPendingPhotos` |
| 新增 API | `app.py`（或按阶段拆分 APIRouter 后 `include_router`），业务放 `services/`；第 3 阶段示例：`services/ai_routes.py::build_ai_router(storage)`；第 4 阶段示例：`services/rectify_routes.py::build_rectify_router(storage)` |
| 改整改页面字段/文案/样式/交互 | `templates/rectify_template.html`（内联 CSS + 原生 JS，直接改即可；必须保留唯一的 `/*__INITIAL_DATA__*/null` 占位符）；字段映射同步 `services/rectify_export.py::build_rectify_task` 与 `services/receipts.py` 的 `siteaudit-rectify-v1` 格式 |
| 改整改 HTML 内嵌照片尺寸/质量 | `services/rectify_export.py::EMBED_IMAGE_MAX_SIDE`（默认 1200）、`EMBED_IMAGE_QUALITY`（默认 78）；整改端上传压缩在 `rectify_template.html` 的 `MAX_SIDE=1200`、`JPEG_QUALITY=0.75` |
| 改回执格式 / 合并规则 | `services/receipts.py::parse_receipt_bytes`、`merge_receipts`；`templates/rectify_template.html` 的 `buildReceipt/buildXml/parseJsonReceipt/parseXmlReceipt` 需同步；空白条目跳过、只更新 `rectification` 的安全规则不可随意去掉 |
| 改评审台交互/布局/同步放大 | `static/js/components/rectify-review.js`、`static/css/rectify.css`；结论变更后自动保存由 `record-editor.js::onReviewDecided` 调用 `save(true)` |
| 改上期遗留快速关闭默认备注 | `static/js/components/record-editor.js::confirmPrevClosed`（默认“现场复查确认已落实整改。”） |
| 微调 Word 对比图版式 | 修改 `scripts/build_word_template.py` 的附件 3 列区段后运行 `.\.venv\Scripts\python.exe scripts\build_word_template.py`；或直接用 Word 改 `templates/check_record_template.docx`（确保行高不是“固定值”）；同步 `services/docx_exporter.py::_photos_to_inline` / `_fit_image_cm` 的 5.8×5.0cm 适配框与 `services/pdf_exporter.py` 的 `_nc_photo_cell`；勿重新引入 `w:trHeight w:hRule="exact"`（`_normalize_row_heights` 会兜底转为 `atLeast`） |
| 改电子签名处理 | 整改端 Canvas 生成 PNG data URL 存入 `rectification.resp_sign`；Word 在 `docx_exporter.py` 的 `_signature_value` 转 `InlineImage`；PDF 在 `_signature_inline` 生成 `[标签|图片]` 小表；PC 评审对比台在 `rectify-review.js` / `rectify.css` 展示签名图片与整改内容（检查记录视图的 NC 卡片已不再包含整改/评审区） |
| 改网卡优先级/虚拟网卡关键字 | `services/network.py::VIRTUAL_KEYWORDS`、`WIRELESS_KEYWORDS`、`ETHERNET_KEYWORDS`、`rank_interfaces`；接口/协议/端口候选由 `app.py::mobile_link` 生成，PC 弹窗切换逻辑在 `record-editor.js`（`mobileChoices / activeMobileChoice / applyMobileChoice / activeMobileWarning`） |
| 改手机扫码链接端口/协议 | 端口来源为启动器写入的 `app.state.http_port/https_port/https_enabled`，并以当前请求 `request.url.scheme/port` 校正实际监听值（支持 `uvicorn --port <自定义>`）；查询参数 `?ip=&scheme=http|https&protocol=&port=` 可覆盖选择，非法 IP/端口自动回退推荐项 |
| 改标题规则/新模板名称 | 后端唯一规则 `services/title_rules.py`（`normalize_template_name / default_title_template / compose_document_title`）；前端镜像 `static/js/utils.js`、`static/mobile/mobile-utils.js`；原文档标题提取 `services/parsers/title_extract.py`；模板/记录字段归一化在 `services/domain.py`；模板工作室编辑栏在 `template-studio.js`，新建任务最终标题输入在 `dashboard.js`，编辑页标题输入在 `record-editor.js` |

### 容易踩的坑

1. **前后端规则要同步**：前端 `autoScore`/`isUntouchedNc`/NC 编号生成是体验优化，后端 `normalize_record` 才是最终结果；修改规则时两边一起改并补测试。
2. **`this.record` 被整体替换**：`RecordEditor.save()`、`load()` 会用后端返回替换 `this.record`；上传照片前会先保存以刷新引用，再按 `nc_id` 重新查找目标卡片，避免持有旧对象。
3. **in-DOM 模板不能自闭合**：见第 10 节。
4. **签字人身份是 `meta.signers[role][].id`，不是下标**：姓名、手写图、待签状态都在同一条 `{id, name, image}` 里，改名/调序不会换人；删除已录姓名的签名只清空 `image` 留作待签位，未命名签名清除才删除条目。`meta.signatures` / `meta.signature_images` 是派生的旧镜像，仅用于旧客户端和兼容断言，新代码不要写入它们（前端通过 `syncLegacySignatures` 同步镜像）。回传优先走新协议：任务下发 `meta.signature_manifest`（按 id 的姓名与图片指纹），合并时按 id 三方合并；PC 已改过的位不被离线旧包覆盖，手机新增 id 直接追加，不撞 PC 新增的位。只有缺清单的旧回传才走 `signature_baseline` 下标兼容路径。
5. **Word 表格标签**：`{%tr for ... %}` / `{%tr endfor %}` 必须独占一行；附件追踪表的内容行内还有 `{% for img in ... %}` 内联循环，编辑模板时不要误删。
6. **PDF 引擎**：Linux/WSL 环境 `独立 Word COM（win32com DispatchEx）` 不可用，自动走 ReportLab；Windows 上若 Word 未激活或 COM 被占用会回退 ReportLab，可在响应头确认。需要稳定 Word 版式请确保已安装并激活 Word。
7. **文件写入**：所有 JSON 用 UTF-8、`ensure_ascii=False`、原子替换（`storage._atomic_write_json`）；不要用系统默认编码写中文内容。
8. **数据备份**：停止服务后直接复制整个 `data/` 目录即可；`data/exports/` 只是缓存，可不备份。
9. **依赖升级**：升级后在 Windows 上删除 `.venv` 重新运行 `start.bat`；当前版本已在 Python 3.12 + FastAPI 0.168 / docxtpl 0.20 / ReportLab 5.1 / rapidocr-onnxruntime 1.4.4（onnxruntime 1.32、opencv-python 5.1、numpy 2.5）/ httpx 0.29 环境验证。`requirements*.txt` 保持纯 ASCII 注释，避免 Windows GBK 代码页下 pip 解析失败。
10. **AI 调用前先保存**：`RecordEditor.save()` 会整体替换 `this.record`；单图识别与上传照片前都会先 `save(true)`，之后必须按 `nc_id / item_no / photo_id` 重新查找对象，不能沿用旧引用。批量识别期间若用户又编辑了页面，`applyAiResponse()` 只把 AI 参考字段与照片识别标记合并到内存对象，避免覆盖未保存的人工输入。
11. **AI 全局串行锁**：`services/ai_service.py::_AI_LOCK` 同时包住 RapidOCR 推理与 Ollama HTTP 调用；`ollama_chat()` 内部加锁、`_do_ollama_chat()` 才是真正发请求的函数（测试替换后者仍会经过锁）。不要绕过 `ollama_chat()` 直接并发调用 `_do_ollama_chat()`，否则 8GB 显存可能溢出。
12. **AI 只写参考字段**：`analyze_record_photo()` 只改目标对象 `ai_ocr_note`/`ai_vision_note` 与照片 `ai_modes`/`ai_updated_at`，然后 `normalize_record()` 保存；不要在后端自动写 `description`/`record_summary`。前端采纳按钮是唯一写入人工字段的入口（且覆盖非空文本前会确认）。
13. **整改模板占位符只能出现一次**：`templates/rectify_template.html` 中 `/*__INITIAL_DATA__*/null` 必须只出现在底部 `const INITIAL_DATA = ...` 赋值处（连注释里也不能重复写，否则 `render_rectify_html` 的首次替换会注入到注释里导致页面拿到 `null`）。初始 JSON 经 `json_for_inline_script()` 转义 `< > &` 与 U+2028/2029，禁止直接把 `json.dumps` 结果拼进 `<script>`。
14. **整改回执合并只动 `rectification`**：`receipts.merge_receipts()` 对非空白条目替换该 `nc_id` 的 `measures/finish_date/photos_after/resp_sign` 四字段并保存整改后照片，空白条目与未知 `nc_id` 跳过；不得改成整条记录覆盖、不得清空未在回执中出现的 NC、不得改 `checklist_items`/`meta.total_score`/`review`。前端导入成功后必须用返回的 `record` 整体替换 `this.record`。回执中的 `resp_sign` 若为 data URL 必须校验为图片；整改后照片必须经 Pillow 校验再 `storage.save_image()` 落盘。
15. **前端评审台与检查视图共享同一 `record`**：`RectifyReview` 直接修改传入的 `nc.review` 并 emit `dirty/decided`，父组件 `onReviewDecided` 负责 `save(true)`；`record` 被替换后计算属性 `selected` 按 `nc_id` 自动重新定位。不要把评审结论改成组件本地副本，否则与保存/导入回执不同步。
16. **改动第 4 阶段后重跑回归**：至少执行 `pytest tests/test_rectify.py tests/test_export.py tests/test_api_workflow.py`，并在浏览器中验证一次“生成 HTML → 打开填报 → 导出回执 → 导入 → 评审 → 导出 Word/PDF”。改 `build_word_template.py` 后必须重新生成 `.docx`，否则 `render_docx` 仍读取旧模板。

---

## 14. 已知限制

- 扫描图片版 PDF、纯图片 Word/Excel 无文本层时无法解析（需第 3 阶段 OCR）；旧版 `.doc` / `.xls` 需先另存为 `.docx` / `.xlsx`。
- 样例 PDF 曾在第 1 阶段初版缺少序号 3（当时解析为 19 项/95 分）；当前更新后的样例已为 20 项/42 子问题/100 分，并覆盖了跨页续行合并；解析器仍保留缺口提示与补项能力。
- 服务默认绑定 `0.0.0.0`（HTTP 8000 + HTTPS 8443）以允许手机局域网访问。系统使用共享局域网令牌与本地 Origin 校验，但不是账号登录或角色权限系统；拿到令牌的局域网设备可访问记录与媒体。请勿暴露到公网，不需要手机访问时设置 `SITE_AUDIT_HOST=127.0.0.1`。
- 自签名 HTTPS 需在手机安装并信任本地 CA 后 Service Worker 才可用；仅点过浏览器证书警告时页面可打开、IndexedDB 可保存，但 SW 未就绪（顶部会出现单行离线缓存未就绪提示条，可关闭），断网后可能无法重新打开页面。详见 `MOBILE_OFFLINE_TEST.md`。
- 手机相机输入依赖 `<input type="file" accept="image/*" capture="environment">`；极少数输出 HEIC/特殊编码的机型浏览器无法在 Canvas 解码，需改用 JPG/PNG 或浏览器拍照。未使用 `getUserMedia`。
- 手机端无云端账号/多人协作：同一手机清除站点数据或卸载浏览器会丢失未回传的 IndexedDB 数据，请及时回传或导出 ZIP。
- `prev_unclosed_ncs` 中来自上期归档的照片在“新任务预览阶段”不复制文件；手机端复查新拍照片随任务回传并归档到当前记录 `data/images/<record_id>/`，Word/PDF 复查表以“附现场照片 N 张”文字标注（不嵌入上期复查照片）。
- 回退 PDF 引擎的换行/分页与 Word 存在细微差异（中文标点换行等），对版式有严格逐页要求时请使用 Word 引擎导出。
- 删除 NC 卡片中的照片只从记录移除引用，文件仍留在 `data/images/<record_id>/` 直至整条记录删除，避免误删；手机端删除照片会同时删除 IndexedDB 中 Blob。
- 手机端与 PC 一样只读写 `meta.signers`（`{id, name, image}`，含已录姓名未签的待签位），`meta.signatures` / `meta.signature_images` 由 `M.syncLegacySignatures()` 派生为旧镜像；旧缓存或旧任务没有 `meta.signers` 时由 `M.ensureSigners()` 就地迁移。回传合并按签字人 id，原姓名不会再因手写签名而被清空。
- **第 3 阶段 AI 相关限制**：
  - Ollama 与模型需用户在本机另行安装/拉取（见 `AI_OFFLINE_TEST.md`）；未启动 Ollama 时视觉隐患、纸质记录深度识别不可用，但 RapidOCR 证件核验与快速转录仍可用；所有 AI 失败都只提示错误，不阻塞人工检查、保存与导出。
  - 多模态模型识别优先使用 Ollama `/api/tags` 的 `capabilities`（含 `vision`），旧版 Ollama 无此字段时回退到名称/`details.family` 启发式；若仍有个别自定义模型未被标记，可在“AI 设置”手动填写模型名称。
  - 本项目默认 Ollama 地址为 `http://localhost:11500`；若本机 Ollama 使用官方默认端口 11434，请在“AI 设置”中修改地址（仅允许回环主机）。修改 `services/ai_service.py`、路由或前端后必须**重启后端进程**并刷新浏览器（Ctrl+F5）；若页面显示“Not Found / 状态未知”，先用 `GET /api/health` 确认运行中的后端版本与磁盘 `config.py::APP_VERSION` 一致。
  - 效期解析为规则引擎：已覆盖常见日期写法、区间起止、发证/生产/检定等非效期标签；对严重倾斜、反光、模糊或非常规版式仍可能漏识别/误判，参考区始终保留 OCR 原文，最终以审核员核对原件为准。
  - 送入 Ollama 的图片统一缩放为最长边 ≤1280px JPEG，极小字迹可能因此变糊；如需核对细小文字请查看原图或使用 RapidOCR 原文。
  - AI 结果仅作参考：检查项级 `ai_ocr_note`/`ai_vision_note` 保存在记录 JSON 与 JSON/XML 归档中，不直接进入 Word/PDF 正式表格；点击“采纳”写入检查记录（`record_summary`）或转为 NC 后，才随正式导出展示。NC 卡片级 AI 备注仍按第 1 阶段约定在 Word/PDF 附件追踪表以“AI-OCR 辅助记录 / AI 视觉辅助记录”展示。
  - 批量识别为逐张串行，照片多时总耗时线性累加；首张视觉请求可能因模型冷加载耗时 10~60 秒。
  - 手机端不展示/编辑检查项照片与 AI 参考区；手机回传时 PC 端已有的检查项照片引用会保留，手机端新产生的检查项照片若既无内嵌数据也无 ZIP 图片则被忽略，不会导致整包回传失败。照片 `ai_modes` 若在手机端往返中丢失，该照片会重新显示为“待分析”，重新识别即可。
- **第 4 阶段整改闭环相关限制**：
  - 单文件整改 HTML 的暂存依赖浏览器 `localStorage`（按 `record_id` 隔离，键 `siteaudit_rectify_v1::<record_id>`），仅保存在当前电脑/浏览器用户配置中；清除站点数据、换电脑或换浏览器不会同步草稿，请及时导出回执。每张 NC 整改后照片上限 12 张（单张 Canvas 压缩后约 50~300KB），浏览器暂存配额通常 5MB 左右，照片过多时页面会提示“本地暂存空间不足”，需导出回执或删除部分照片。
  - 整改后照片压缩为最长边 ≤1200px、JPEG 0.75，适合常规对比展示；需要辨认极小文字/铭牌时请在 PC 端另行保留原图。回执单文件上传上限 `MAX_RECEIPT_UPLOAD = 40MB`（`config.py`），单张整改后照片仍受 15MB 与 JPG/PNG/WEBP/BMP/GIF 白名单限制。
  - 回执合并以 `nc_id` 为唯一匹配键、以“非空白条目整体替换四字段”为语义：同一 NC 后导入的回执覆盖先导入的整改数据（二次提交/驳回重改即依赖此行为）；`nc_id` 不存在于当前记录的条目会被忽略并计入导入报告，不会写入 `prev_unclosed_ncs`。回执不会修改 `review`，被驳回 NC 收到新回执后仍显示“驳回重改”，需审核员在评审台复审。
  - 整改 HTML 导出范围默认“本次已填写 / 修改的 NC（推荐）”（基于本机暂存中的 `touched` 标记）；如需导出分发包内全部已有整改内容或全部 NC，请在底部“导出范围”切换为“全部已填写”或“全部 NC”。未修改的预填卡片默认不随本次回执导出，避免多部门共用一份 HTML 时互相覆盖。
  - 评审台照片对比依赖本机 `/media` 照片路径；仅复制记录 JSON 而不带 `data/images/<record_id>/` 目录会导致照片无法显示，备份/迁移请复制整个 `data/` 或使用自包含 JSON/XML 归档包。
  - 最终 Word 对比表在照片很多或长描述时会使附件页跨页增多；同一行多张照片在 Word 单元格内自动换行，在 PDF 回退引擎中每侧每行最多 2 张。`独立 Word COM（win32com DispatchEx）` 需要本机安装并激活 Microsoft Word，COM 不可用时自动回退 ReportLab 引擎（版式略有差异）。正式发文前建议用 Word 打开检查分页。
  - 评审结论变更、撤回结论、主任务标记 `closed` 均由 PC 前端直接修改记录并保存，后端只做 `normalize_record()` 规则校验；无并发多人同时编辑同一记录的锁机制，请勿在两个浏览器窗口同时编辑同一任务。

---

## 15. 第 2 阶段实现：手机离线 PWA 与双通道同步

### 15.1 端口、HTTPS 与证书

| 项目 | 说明 |
|---|---|
| 默认启动 | `python app.py` / `python scripts/run_server.py` / `start.bat`：HTTP `0.0.0.0:8000` + HTTPS `0.0.0.0:8443` |
| 单端口开发 | `uvicorn app:app --host 0.0.0.0 --port 8000`（不启动 HTTPS，`/api/mobile/link` 返回 `https_enabled=false`） |
| 关闭 HTTPS | `--no-https` 或环境变量 `SITE_AUDIT_HTTPS=0` |
| 端口配置 | `SITE_AUDIT_PORT`（默认 8000）、`SITE_AUDIT_HTTPS_PORT`（默认 8443）、`--http-port`、`--https-port` |
| 证书目录 | `data/certs/`：`ca.crt`、`ca-key.pem`、`server.crt`、`server-key.pem` |
| CA | `CN=SiteAudit Local Root CA`，RSA 2048，10 年有效；手机/电脑安装信任一次即可 |
| 服务器证书 | 由本地 CA 签发，365 天有效；SAN 包含 `localhost`、主机名、`127.0.0.1`、`::1`、`get_lan_ips()` 探测到的全部局域网 IPv4，以及手动 HTTPS 填写的 IP / 域名；IP 变化或临近过期（<7 天）时自动重签，CA 不变。`ensure_cert()` 用进程内可重入锁 + 同目录临时文件原子替换，避免重签瞬间读到半截 PEM；`server.crt/server-key.pem` 变化后由 `server_runner` 的证书监视线程热重启 HTTPS 监听（HTTP 主控台不中断），因此换 Wi-Fi / 热点后无需重启程序，手机端也能拿到包含新 IP 的证书 |
| 局域网探测 | `services/network.py`（修复 1）：优先用 `psutil.net_if_addrs()/net_if_stats()` 动态枚举所有非回环 IPv4 接口及名称/启用状态/速率（依赖缺失时自动降级为 UDP 路由出口 + 主机名解析）；过滤 `127.0.0.0/8`、`169.254.0.0/16`、组播/未指定地址、已断开/禁用网卡并去重；按“物理活跃 WLAN/移动热点 > 物理有线/其他 > 虚拟网卡”排序，同组内默认路由 > `192.168 > 10 > 172.16-31 > 其他` > 速率高优先；VMware/VirtualBox/WSL/Hyper-V/Docker/Oray(蒲公英)/向日葵/Tailscale/ZeroTier/TAP/TUN/深信服/虚拟网关/蓝牙等关键字命中的接口标记 `is_virtual=true` 并排在最后，仍保留为手动可选项。**不访问外网、不发送任何数据** |
| 手机入口主机偏好 | 异地组网（蒲公英等）场景：`data/mobile_host.txt`（一行虚拟 IP）或环境变量 `SITE_AUDIT_MOBILE_HOST`（环境变量优先）**仅当该 IP 仍在当前实时探测到的网卡列表中时**才优先置顶；换网络后遗留的失效 IP 不再被注入候选，而是写入 `ignored_override` 并在弹窗提示“已忽略过期的固定地址”，二维码自动改用当前网络最优地址。`ensure_cert()` 会把当前 IP 与手动 HTTPS 主机自动写入服务器证书 SAN（CA 不变） |
| 手动创建链接 | `GET /api/mobile/link/{id}?host=<IP或主机名>&scheme=https\|http&port=<1-65535>`：`host` 可为 IPv4、主机名或直接粘贴的完整 `http(s)://` 地址（自动解析协议/端口/主机，路径统一重建为当前任务）；由 `_normalize_manual_host()` 严格校验（拒绝非法 IP、`0.0.0.0`、组播/广播、IPv6、非 http(s) 协议、非法端口），错误返回 422 及中文原因。手动候选作为 `choices[0]`（`is_manual=true`、`key="manual|host|scheme|port"`）置顶选中，不修改自动探测列表与 `recommended_key`，也不写入 `mobile_host.txt`（仅本次生效）；HTTPS 手动 IP/域名实时加入证书 SAN。链接接口响应带 `Cache-Control: no-store`、`ignored_override`、`is_manual`、`cert_warning`、`detected_at`，每个 choice 附带各自的 `ca_url / ca_http_url` |
| CA 下载 | `GET /api/mobile/ca.crt`（HTTP 或 HTTPS 均可访问，PC 二维码弹窗提供 HTTP 下载链接便于手机安装） |
| 双端口实现 | `services/server_runner.py`：同一 FastAPI app 实例，HTTP 用主线程 `uvicorn.Server.run()`，HTTPS 用守护线程；启动前设置 `app.state.https_enabled/http_port/https_port/cert_dir/https_reload_event` 供链接接口使用。另有 `siteaudit-cert-watch` 守护线程：每 2 秒（或被 `https_reload_event` 立即唤醒）调用 `ensure_cert()`，发现 `server.crt/server-key.pem` 快照变化即停止旧 HTTPS Server（join 等待端口释放）、用新证书重建监听（最多重试 4 次）；HTTP 主控台、REST 状态与数据目录不受影响 |

> 手机浏览器仅在受信任的 HTTPS 下注册 Service Worker。安装本地 CA 并信任后，Chrome/Android 与 Safari/iOS 才会完成离线静态资源缓存（旧版顶部“已离线就绪”胶囊已在修复 3 中精简掉，改为紧凑顶栏与可关闭的未就绪提示条）。开发期 Chromium 自动化通过启动参数 `--ignore-certificate-errors --unsafely-treat-insecure-origin-as-secure=https://127.0.0.1:8443` 模拟已信任环境。

### 15.2 手机端 PWA 结构与缓存

- 入口：`GET /mobile` → 307 重定向到 `/mobile/`（保证 SW 作用域 `/mobile/` 覆盖离线导航）；`GET /mobile/sw.js` 带 `Service-Worker-Allowed: /mobile/`；`GET /mobile/manifest.json`。
- `static/mobile/sw.js`：当前 `CACHE_NAME = siteaudit-mobile-v0.4.1`（修复 3 升级，旧手机重新联网打开一次即自动切换新缓存）；安装时预缓存 `/mobile/`、manifest、Vue、JSZip、QRCode、jsQR、`mobile.css`、6 个移动端 JS、图标；`skipWaiting()` + `clients.claim()`；导航请求在线优先并刷新 `/mobile/` 缓存，失败回退缓存应用壳；静态资源缓存优先；`/api/*` 与 `/media/*` 不拦截、不缓存（任务同步始终走网络，离线数据由 IndexedDB 负责）。
- `static/mobile/manifest.json`：`name=SiteAudit Local 现场检查`、`short_name=SiteAudit`、`start_url=/mobile/`、`scope=/mobile/`、`display=standalone`、`theme_color=#14252d`、192/512/maskable 图标。
- 页面结构（`mobile-template.js` + `mobile.css`）：
  - 顶部紧凑单行顶栏（修复 3，原 sticky 深色状态条已合并替换）：记录编号/盖章标记、进度（已完整判定的大项数/总项数）与实时得分/满分胶囊、右侧“连网”按钮；离线缓存未就绪时另显示可关闭的单行提示条（`.m-sw-tip`，关闭状态存 `sessionStorage`）。
  - 未加载任务欢迎页：连网获取按钮、本机已缓存任务列表、离线提示。
  - 已加载任务：当前任务卡、上期未闭环问题复查专区（默认展开）、检查项目列表、现场签字确认区、底部常驻“完成 / 回传”栏。
  - 检查项卡片：大项序号/状态/得分、0–5 分值点选（`max_score > 10` 用数字输入）、一键“全选符合”、子问题大号三态按钮（符合绿/不符合红/不适用灰）、不符合子项下方精简 NC 卡片（描述、严重程度、压缩拍照、责任部门/人、整改截止日期、快捷期限 3/7/15 天）、大项 `record_summary` 自动汇总。
  - 弹层：连接 PC（链接/编号输入、拍照/相册识别二维码、缓存任务列表、扫码说明）、完成与回传（通道 A/B、分享）、全屏签名板、照片灯箱、Toast。
- 手机端照片：`<input type="file" accept="image/*" capture="environment" multiple>` 唤起系统相机；`mobile-utils.js::compressImage()` 用 `createImageBitmap`（回退 `Image`）解码 → Canvas 缩放至最长边 ≤1600px → `toBlob('image/jpeg', 0.75)` → Blob 存 IndexedDB，缩略图用 `URL.createObjectURL` 回显；不使用 `getUserMedia`。
- 手写签名：全屏 Canvas 指针绘制（pointer events + `touch-action:none`），输出透明底 PNG `toDataURL('image/png')` 写入 `meta.signers[role]` 中对应签字人 `id` 的 `image`（`M.applySignerImage`）。每类角色可继续追加签名（先补已录姓名的待签位，再新建未命名签字位并生成新 id）、单独重签或清除某一位（`M.clearSignerImage`，有姓名的保留为待签位）；界面只显示已签缩略图与姓名。
- 二维码：PC 用 `static/libs/qrcode.min.js` 渲染；手机端用 `static/libs/jsQR.js` 识别拍照/相册中的二维码图片并自动拉取任务。

### 15.3 手机端 IndexedDB 结构（`static/mobile/db.js`）

数据库：`siteaudit_mobile`，版本 `1`，对象仓库：

| 仓库 | keyPath | 值结构 | 索引/说明 |
|---|---|---|---|
| `tasks` | `record_id` | `{record_id, meta, prev_unclosed_ncs, cached_at, updated_at, dirty, synced_at, source_origin}` | `meta.signers[role]` 存 `[{id, name, image}]`，并保留 `meta.signature_manifest` 用于回传三方合并；旧字段为派生镜像；`prev_unclosed_ncs[].onsite_review.photos` 置空（照片在 photos 仓库） |
| `items` | `id`（`<record_id>::<item_no 补零5位>`） | 检查项对象 + `record_id, order` | 索引 `record_id`；按 `order` 排序恢复 |
| `ncs` | `id`（`<record_id>::<nc_id>`） | NC 对象（`photos_before/photos_after` 置空）+ `record_id, order` | 索引 `record_id`；照片元数据从 `photos` 重建 |
| `photos` | `id`（`<record_id>::<nc_id>::<kind>::<photo_id>`） | `{record_id, nc_id, kind, photo_id, filename, mime, caption, blob, created_at}` | 索引 `record_id`；`kind = before | after | prev`（prev 为上期复查照片）；`blob` 为压缩后的 JPEG Blob |

- `saveRecord(record, flags)`：一个读写事务内 put `tasks`，按 `IDBKeyRange.bound(recordId+'::', recordId+'::￿')` 清除旧 `items/ncs` 后重新写入；不触碰 `photos`。
- `loadRecord(recordId)`：读取 task + 该记录全部 items/ncs/photos，按 `order` 排序，重建 `nc.photos_before`、`nc.rectification.photos_after`、`prev.onsite_review.photos`，照片对象 `{id, filename, mime, path:'images/'+filename, caption}`。
- 照片操作：`putPhoto` / `deletePhoto` / `deletePhotosForNc` / `getPhotoRows`；删除 NC 或照片时同步删除照片仓库 Blob。
- 自动保存：状态/分数/判定/照片/签名立即 `touchAndSave(true)`；文字输入 150ms 防抖；`visibilitychange(hidden)`、`pagehide` 时强制落盘；`persistNow` 同时更新 `meta.total_score/max_total_score/updated_at`，并保留 `dirty/synced_at/source_origin`。顶部显示“保存中…/已自动保存”。
- 任务拉取 `adoptServerRecord`：先把 PC 任务 JSON 中已有照片（`/media/...`）下载为 Blob（失败则丢弃该照片引用），再删除该记录旧 IndexedDB 数据并写入新数据，`dirty=false`、`synced_at=''`、`source_origin=PC origin`。本机存在 `dirty=true` 的同任务时，自动扫码打开会保留本地版本并提示，手动重新拉取需确认覆盖。

### 15.4 第 2 阶段新增 REST API

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/mobile` | 307 重定向到 `/mobile/?<query>` |
| GET | `/mobile/` | 手机离线 PWA 入口 HTML |
| GET | `/mobile/sw.js` | Service Worker（`Service-Worker-Allowed: /mobile/`，`no-cache`） |
| GET | `/mobile/manifest.json` | PWA manifest |
| GET | `/api/mobile/link/{record_id}` | 校验记录存在；动态返回可用网卡、当前实际协议/端口与所有候选组合。可选查询参数 `ip`、`scheme`（或 `protocol`，`http`/`https`）、`port`。返回保留旧字段 `record_id, lan_ip, lan_ips, lan_ok, https_enabled, https_port, http_port, https_url, http_url, url, mobile_path, ca_url, ca_http_url, warning`，并新增 `interfaces[{ip,name,kind,is_virtual,is_up,is_default_route,speed_mbps,label}]`、`protocols[{scheme,port,label,recommended}]`、`choices[{key:'ip|scheme|port',ip,iface_name,iface_label,kind,is_virtual,scheme,port,url,label,recommended}]`、`selected_key`、`recommended_key`、`selected_iface`、`scheme`、`port`。HTTPS 端口来自 `app.state.https_port`（若当前请求走 HTTPS 则以实际请求端口为准），HTTP 端口来自 `app.state.http_port` 或当前请求端口（支持自定义端口/单端口 uvicorn）；`url` 默认推荐“最优网卡 + HTTPS（启用时）/HTTP + 实际端口”，非法 `ip`/不可用 `scheme` 自动回退；未探测到局域网 IP 时回退 `127.0.0.1` 并给出 `warning`；选中虚拟网卡或未启用 HTTPS 亦返回对应中文 `warning`。`data/mobile_host.txt` / `SITE_AUDIT_MOBILE_HOST` 仍可指定优先主机（手动指定项以 `kind=manual` 置顶） |
| GET | `/api/mobile/ca.crt` | 返回本地根 CA PEM（`application/x-x509-ca-cert`）；未生成时按需调用 `ensure_cert()` |
| GET | `/api/mobile/task/{record_id}` | 下发完整规范记录 JSON（`Cache-Control: no-store`），含 `prev_unclosed_ncs` |
| POST | `/api/mobile/sync_upload` | 接收 `multipart/form-data`：① `file` 为 `.zip`（`record.json` + `images/*`）；② `file` 为 `.json` 可配 `images` 文件；③ `record` 字段（JSON 字符串）+ `images` 文件。返回 `{ok:true, action:"created"|"updated", record_id, summary}`。失败：缺照片/坏 ZIP/缺 record.json/非法 JSON → 422；ZIP 上传上限 160MB，解压总量上限 480MB、文件数上限 1500 |

- 手机端照片落盘：`services/mobile_sync.py::_save_record_with_photos()` 先 `normalize_record(copy)` 校验，再按 `data` 内嵌 Base64 或 `photo.path/filename` 的 basename 在 ZIP/表单中查找图片；`Storage.save_image()` 校验真实图片、按随机名保存到 `data/images/<record_id>/`，重写 `path` 并保留原 `id/filename/caption`；缺失任一张引用照片直接 422，不静默丢图。更新已有记录时保留原 `created_at`。
- 多人签名同步：`normalize_record()` 以 `meta.signers` 为准并派生旧镜像；旧版写在 `meta.signatures[role]` 的 PNG data URL、姓名文本和 `signature_images` 空位会按签字人配对迁移，id 由角色/位置/姓名/图片确定性生成。下发时 `with_signature_baseline()` / `build_offline_task()` 附带 `meta.signature_manifest`（每角色 `[{id, name, fp}]`）与旧 `meta.signature_baseline`。回传带清单时 `_merge_signers_by_id()` 按 id 合并：手机未改的位保留 PC 当前值；PC 已改过的位不被手机的陈旧重签/清除/删除覆盖；PC 未改的位接受手机重签或清除（有姓名则留待签位）；手机新增 id 追加，PC 新建条目保留。旧协议回传仍走下标兼容路径，并把“客户端带回 `signature_images` 对象却缺少基线中曾有图的角色键”识别为该角色签名已清空。
- 上期复查照片：`onsite_review` 新增可选 `photos: [photo...]`；`normalize_prev_ncs`、JSON/XML 归档导出/导入、手机同步落盘、Word/PDF 复查表文字（“附现场照片 N 张”）均已支持。
- 跨源：应用对 `GET/POST/OPTIONS` 开放 `CORSMiddleware(allow_origins=["*"], allow_credentials=False)`，方便手机从不同局域网地址/端口回传；无 Cookie 凭证。

### 15.5 手机 ZIP 数据包格式

```text
GCJL-2026-001_mobile.zip
├── record.json          # 完整 Schema 记录；meta.signers[role] = [{id, name, image}]（规范数据），并刷新 meta.signatures / meta.signature_images 旧镜像；
│                        # nc.photos_before[].path / rectification.photos_after[].path /
│                        # prev_unclosed_ncs[].onsite_review.photos[].path = "images/<filename>.jpg"
└── images/
    ├── GCJL-2026-001_NC-2026-001-01_before_<stamp><rand>.jpg
    ├── ...
    └── GCJL-2026-001_NC-2025-012-01_prev_<stamp><rand>.jpg
```

- 通道 B：`mobile-sign-finish.js::buildZipBlob()` 用 JSZip 将 `record.json` 与 IndexedDB `photos` 仓库中**被当前记录引用**的 Blob 打包（`DEFLATE`，level 6），触发浏览器下载 `<record_id>_mobile.zip`；支持 `navigator.share` 时额外显示“分享 / 发送数据包”。
- 通道 A：同一 ZIP Blob 以 `FormData(file=...)` POST 到 `${source_origin}/api/mobile/sync_upload`；成功后手机端 `persistNow({dirty:false, synced_at:now})`，状态变为“已回传 PC”，并刷新本机缓存任务列表。
- PC 备用通道：工作台“导入手机数据包”选择 `.zip`，调用同一 `/api/mobile/sync_upload`，成功后自动打开记录。

### 15.6 PC 端新增入口

- 记录编辑页操作栏：`扫码用手机现场检查`（橙色高亮按钮）→ 若未保存先 `save(true)` → `GET /api/mobile/link/{id}` → 弹窗展示二维码、HTTPS/HTTP 链接、复制、CA 下载（HTTP 备用）、连接步骤与提示；`QRCode` 库在 `mobileLinkBusy=false` 并完成 `$nextTick` 后渲染（避免 ref 尚未出现）。**修复 1**：弹窗新增下拉框（`#mobileChoice`），列出后端 `choices`（每张可用网卡 × HTTPS/HTTP 及实际端口，含虚拟网卡提示），切换后立即更新当前链接、CA 下载链接、选中网卡/协议/端口说明并重绘二维码；前端 `activeMobileWarning` 会在选中物理网卡时去掉后端的虚拟网卡警告，并在选中虚拟网卡时提示“手机可能无法访问”。**修复 1 增强（自动跟随网络 + 手动创建）**：`SA.API.getMobileLink(recordId, params)` 追加时间戳参数并 `cache:'no-store'`；弹窗打开后 `startMobileWatch()` 每 3 秒、窗口 `focus` / `visibilitychange` 可见、`online` 事件及“重新检测”按钮触发 `refreshMobileLink()` 静默拉取最新探测结果，`applyMobileData()` 保留用户仍可用的下拉选择，原选中 IP 消失时自动切回最新推荐地址、提示“网络环境已变化…已自动切换”，仅当 `activeMobileUrl` 变化时重绘二维码（`jsQR` 实测解码内容与链接一致）；关闭/切记录/卸载时 `stopMobileWatch()` 清理定时器与监听。“手动创建链接 / 指定 IP”（`.qr-manual-panel`）可填电脑 IP/主机名、协议、端口或粘贴完整地址，校验后请求 `?host=&scheme=&port=`，成功进入 `mobileMode='manual'` 并暂停自动轮询，显示“手动指定地址生效中”、警告条与“恢复自动检测 / 重新检测”入口；手动模式不会写入任何配置，关闭重开仍自动探测。顶部 `.qr-net-card` 显示当前地址、`更新于 HH:mm:ss`、轮询错误与 `ignored_override` 提示。
- 工作台操作栏：`导入手机数据包`（隐藏 `input[type=file][accept=".zip"]`）→ `SA.API.uploadMobileZip(file)` → Toast 提示 created/updated 并打开记录。
- PC 端 `signature_images` 已由后端迁移，导出 Word/PDF 自动嵌入手机手写签名；`record_summary` 直接展示手机端写入的大项汇总，附件 NC 卡片继续展示详细描述与照片。

### 15.7 手机端开发/维护注意

1. `static/mobile/*.js` 顺序加载：`db.js → mobile-utils.js → mobile-state.js → mobile-check.js → mobile-sign-finish.js → mobile-template.js → mobile.js`；`sw.js` 的 `PRECACHE` 必须同步新增文件并升级 `CACHE_NAME`。
2. `M.options` 由多个文件分片 `Object.assign` 组装；新增方法放在对应职责文件，不要重复定义同名方法。
3. 手机端模板为 JS 模板字符串（运行时编译器），可用自闭合 `<m-icon/>`；PC 根 `static/index.html` 仍是 in-DOM 模板，不能用自闭合组件标签。
4. 照片删除/NC 取消必须同时处理 IndexedDB `photos` 仓库与 `photoUrls` ObjectURL，避免内存泄漏与 ZIP 夹带孤儿图片。
5. 手机端子项从“不符合”改回其它状态且 NC 已填写时会确认并删除卡片及照片（与 PC 的“孤立卡片保留”策略不同，手机端保持界面简洁；后端仍兼容孤立卡片）。
6. 自签名 HTTPS 在真实手机上必须信任 CA；测试时若仅用 Playwright `ignore_https_errors`，Service Worker 不会注册，需要额外启动参数 `--ignore-certificate-errors --unsafely-treat-insecure-origin-as-secure=https://127.0.0.1:8443`（仅测试环境）。
7. 新增/修改静态资源后，旧手机缓存可能仍使用旧 `CACHE_NAME`；升级版本时修改 `sw.js` 的 `CACHE_NAME`，手机重新联网打开后自动更新。

---

## 16. 第 3 阶段实现：本地离线 AI 图像识别与审核辅助引擎

### 16.1 模块结构与数据流

```text
PC 浏览器（record-editor.js / nc-card.js / ai-console.js / ai-note.js）
   │  GET  /api/ai/status      → ai_service.get_status()      → RapidOCR 延迟加载 + Ollama GET /api/tags
   │  GET/PUT /api/ai/settings → ai_service.load/update_settings() → data/ai_settings.json
   │  POST /api/ai/analyze     → ai_service.analyze_record_photo()
   ▼
services/ai_routes.py（APIRouter，前缀 /api/ai，同步 def 由 FastAPI 线程池执行）
   ▼
services/ai_service.py
   ├─ _resolve_target()          定位 NC / 检查项及其照片、检查标准原文
   ├─ recommend_mode(raw_text)   mode="auto" 时按关键词打分推荐模式
   ├─ ocr_verify        → run_ocr() RapidOCR ──► verify_expiry()/extract_metrics() ──► ai_ocr_note
   ├─ record_transcribe → deep=False: run_ocr() ──► ai_ocr_note
   │                      deep=True : prepare_image_for_ollama() → ollama_chat() ──► ai_ocr_note
   └─ vision_defect     → prepare_image_for_ollama() → ollama_chat() ──► ai_vision_note
   ▼
target[field] = note; photo.ai_modes += mode; photo.ai_updated_at = now
normalize_record(record) → storage.save_record() → 返回 {record, analysis, note, ...}
```

- `services/ai_service.py` 不依赖 FastAPI，可独立测试；`services/ai_routes.py::build_ai_router(storage)` 仅做参数透传与校验；`app.py::create_app()` 在手机端路由之后 `app.include_router(build_ai_router(storage))`。
- RapidOCR 引擎在模块级变量 `_OCR_ENGINE` 延迟初始化（`_ENGINE_LOCK` 保护，首次约 1~2 秒），导入失败/未安装时缓存错误字符串，`/api/ai/status` 返回 `rapidocr_ready=false` 与 `rapidocr_error`，其余功能不受影响。
- 推理串行：模块级 `threading.Lock` `_AI_LOCK` 同时包住 RapidOCR 推理与 Ollama HTTP 请求（`ollama_chat()` 加锁后调用 `_do_ollama_chat()`）；状态接口的 `busy` 字段反映锁占用情况。前端批量循环亦逐张 `await`，形成双保险。

### 16.2 三种识别模式

| 模式 | 写入字段 | 引擎 | 说明 |
|---|---|---|---|
| `ocr_verify` 证件/计量标签/温湿度仪表核验 | `ai_ocr_note` | RapidOCR | 提取全部文字行（保留 `blocks[{text,score,box}]` 与平均置信度）→ 日期解析 + 指标提取 → 与记录 `meta.check_date`（缺失时取当天）比对 → 生成固定标记告警与备注 |
| `vision_defect` 现场隐患/6S 视觉描述 | `ai_vision_note` | 本机 Ollama 视觉模型 | 系统 Prompt = 设置中的 `prompt_vision`（默认：制造业质量过程监督审核员 / 仅陈述可见事实 / 1~2 句规范书面语 / 无 Markdown 与寒暄）；用户消息含“【检查标准原文】+ 检查项 `raw_text`”与缩放后的图片 Base64；`/api/chat` `stream=false`、`temperature=0.2`、`num_predict=320`、`think=false`（若 Ollama 返回 400 且提及 think 则去掉该字段重试一次）；输出清理 `<think>`、代码围栏、首尾引号并压成单段，上限 600 字 |
| `record_transcribe` 纸质/手写记录转录 | `ai_ocr_note` | RapidOCR 或 Ollama | `deep=false`：RapidOCR 分行文本（上限 6000 字；无文字时给出建议深度识别的提示）；`deep=true`（界面“纸质记录深度识别”开关）：系统 Prompt = `prompt_transcribe`（默认：转录员 / 字段：内容逐行 / 表格行内用；分隔 / 模糊标【模糊】/ 只输出结果），`num_predict=1024`，保留换行与键值对 |

**场景 A 规则引擎细节（`services/ai_service.py`）**

1. **日期候选**：先 `unicodedata.normalize("NFKC")`（全角数字/符号转半角）；依次匹配中文 `YYYY年M月D日`（可省略日，仅年月取当月最后一天）、分隔符 `YYYY-M-D` / `YYYY.M.D` / `YYYY/M/D`（年份/月/日中的 `O/o/l/I` 容忍为 `0/0/1/1`）、紧凑 8 位 `YYYYMMDD`；按起始位置排序并去重叠；`date()` 校验非法日期直接丢弃。
2. **语义分类**（`_classify_date`，按优先级）：
   - 日期后紧跟区间连接词+数字（`至/到/~ /～/—/–` 后接日期数字）→ `other`（区间起始日）；注意 `2026-04-01到期` 的“到期”不视为区间连接词；
   - 日期后紧跟 `到期/过期/失效/截止/有效/止`（可带“前”）→ `expiry`；
   - 日期前最近的关键词为效期词（`_EXPIRY_KEYWORDS`：有效期至/有效期/有效日期/失效日期/到期日/截止日期/保质期/下次检定日期/下次校准日期/复检日期…及 `valid until / use by / expiry` 等英文）→ `expiry`；
   - 否则若日期前是区间终点连接词（前缀以 `至/到/~/～/—/–` 结尾，如“有效期自 A 至 B”的 B）→ `expiry`；
   - 最近关键词为非效期词（`_OTHER_KEYWORDS`：发证日期/签发日期/生产日期/制造日期/出厂日期/检定日期/校准日期/检验日期/出生日期/生效日期/批号/批次/自/从…）→ `other`，**不参与过期比对**；
   - 标签单独一行、日期在下一行（竖排证件）时回看上一行短标签；
   - 其余 → `unknown`。
3. **比对集合**：存在明确 `expiry` 日期时只比对它们；完全没有效期标签时才退而比对全部 `unknown` 日期（备注中标注“未标注”并提示人工核对）；`other` 永不参与。
4. **判定**（`days_left = 日期 - 检查日期`）：`< 0` → `expired`；`0 ≤ days_left ≤ near_expiry_days`（默认 30）→ `near_expiry`；否则 `valid`。总体状态取最严重：任一过期 → `expired`；否则任一无临期 → `near_expiry`；否则有有效 → `valid`；否则 `unknown`。多个过期/临期日期分别输出告警；有效时以最早到期日为代表输出通过标记。
5. **备注文本结构**：
   ```text
   【AI 核验预警：识别到日期 2025-12-31 已过期】（对照检查日期 2026-03-31，已过期 90 天）
   识别日期：2021-01-05（发证日期）；2025-12-31（有效期至）
   识别指标：温度 23.5℃；湿度 45%RH
   OCR 原文：
   ……（上限 1200 字）
   ```
   临期标记为 `【临期提醒：2026-04-10 即将到期】（对照检查日期 2026-03-31，剩余 10 天）`；通过为 `【效期核验通过：{date} 在有效期内】`；未知为 `【未识别到明确的有效期日期，请人工核对】`。
6. **指标提取**（`extract_metrics`）：在 NFKC 文本上匹配温度（`℃`→`°C`、`°F`、摄氏度/华氏度，支持 `18~26℃`、`-5℃`）与湿度（`%RH`，或“湿度/相对湿度”附近 16 字内的普通 `%`，避免把合格率 `98%` 当湿度）；输出 `{name, value, min, max, unit, raw}`，按出现位置排序。

**模式自动推荐（`recommend_mode`，前端 `SA.recommendAiMode` 镜像同一词表）**

- `record_transcribe` 词表：手写、纸质、记录表/单/本、记录、台账、点检表、交接记录/班、工作令、检验记录、自检/专检记录、原始记录、填写、签名、表单、笔录、温湿度记录……
- `ocr_verify` 词表：上岗证、资格证、证件、证书、有效期、计量、校准、检定、合格证、标签、批号、保质期、生产日期、温湿度计、温度计、湿度计、温湿度、仪表、读数、限值、工艺限值、参数、原材料、压力表、电子秤、卡尺……
- `vision_defect` 词表：6S、整理/整顿/清扫/清洁/素养、安全、散落、码放、摆放、定置、混批/混料/混放、防护、穿戴、劳保、工装、台面、工位、标识、不合格品、隔离、堆放、通道、杂物、油污、隐患、整洁、角落、夹缝……
- 打分：对命中关键词累加 `len(keyword) × min(出现次数, 3)`，取最高分；`ocr_verify → record_transcribe → vision_defect` 顺序打破平局；无命中默认 `vision_defect`。示例：第 4 项上岗证 → `ocr_verify`；第 14 项 6S 台面/散落/码放/混批 → `vision_defect`；第 2/5/19 项工作令/检验记录/交接记录 → `record_transcribe`。同一检查项可能适合多种模式（如第 4 项既可拍上岗证也可拍防护穿戴、第 13 项既可拍温湿度计也可拍纸质记录），自动推荐只是批量默认值，单图三个按钮始终可手动指定。

### 16.3 显存保护与纯离线约束

- **串行**：后端 `_AI_LOCK`（全局） + 前端批量 `for … await` 逐张请求；绝不并发调用 Ollama。
- **图像缩放**：`prepare_image_for_ollama(raw, 1280)`：`ImageOps.exif_transpose` 修正方向 → 透明通道铺白转 RGB → `thumbnail((1280,1280), LANCZOS)`（小图不放大）→ JPEG quality 85 → Base64。返回值附 `orig_width/orig_height/width/height/max_side/bytes`。
- **超时**：`/api/tags` 状态探测 1.8 秒（连接 1.5 秒）；`/api/chat` 读取超时取设置 `request_timeout`（默认 120 秒，10~600），连接超时 3 秒。超时/连接失败/模型不存在/显存不足/空输出均转换为中文 `ServiceError`（503/504/502 等），不修改记录。
- **仅本机**：`normalize_ollama_url()` 只接受 `http://` 或 `https://` 且主机为 `localhost / 127.0.0.1 / ::1`，拒绝 userinfo、路径、查询串；缺省端口补 11500。`httpx.Client(..., trust_env=False)` 不读取系统代理环境变量，避免 `HTTP_PROXY` 把照片带出本机。环境变量 `SITE_AUDIT_OLLAMA_URL` / `SITE_AUDIT_VISION_MODEL` 仅作为首次默认值（地址同样校验）。
- **降级**：Ollama 不可用时 `ocr_verify` 与快速 `record_transcribe` 照常工作；视觉类按钮提示具体错误，人工填写/保存/导出不受影响。
- **模型发现**：`GET /api/ai/status` 调用 `/api/tags` 返回 `models[{name,size,modified_at,family,families,parameter_size,quantization_level,capabilities,vision}]`；`is_vision_model()` **优先读取新版 Ollama 返回的 `capabilities` 列表（含 `"vision"` 即多模态）**，仅在旧版无该字段时回退到名称/family 启发式（因此 `qwen3.5:9b` 这类名称不含 `vl` 的视觉模型也能被正确识别，而 `bge-m3`、纯文本 `qwen2.5:7b` 不会被误标）。`pick_recommended_model()` 优先级 `qwen3-vl → qwen3.5 → qwen2.5vl → qwen2-vl → llava → minicpm-v → gemma3 → moondream → llama3.2-vision → internvl → 其他 vision/pixtral/llama4…`，均不匹配时回退到首个 vision 候选。未显式配置模型时 `current_model = recommended_model`；显式配置但未下载时 `model_installed=false`，前端黄色提示。

### 16.4 第 3 阶段新增 REST API

| 方法 | 路径 | 请求 | 响应 / 说明 |
|---|---|---|---|
| GET | `/api/ai/status` | — | `{rapidocr_ready, rapidocr_version, rapidocr_error, ollama_online, ollama_url, ollama_error, models[], model_names[], vision_models[], recommended_model, current_model, model_installed, busy, image_max_side:1280, settings{...}}`。Ollama 离线时 `ollama_online=false`、`models=[]`、`ollama_error` 为中文原因；不抛错 |
| GET | `/api/ai/settings` | — | `{settings{ollama_url, vision_model, prompt_vision, prompt_transcribe, near_expiry_days, request_timeout}, defaults{...}}`；`defaults` 供前端“恢复默认” |
| PUT | `/api/ai/settings` | JSON，可只传部分字段 | 校验并原子写入 `data/ai_settings.json`，返回 `{ok:true, settings, defaults}`。非法值/非回环 Ollama 地址/超长 Prompt/天数或超时越界 → 422 |
| POST | `/api/ai/recommend` | `{raw_text}` | `{mode, reason, scores, hits}`，供调试或外部调用（前端批量使用镜像算法） |
| POST | `/api/ai/analyze` | `{record_id, target_type:"nc"\|"item", nc_id?, item_no?, photo_id, mode:"auto"\|"ocr_verify"\|"vision_defect"\|"record_transcribe", deep?:bool}` | 对记录中已上传照片运行识别，写入目标 `ai_ocr_note`/`ai_vision_note` 与照片 `ai_modes/ai_updated_at`，经 `normalize_record()` 保存。返回 `{ok:true, record_id, mode, mode_label, requested_mode, recommended_mode, recommend_reason, deep, field, note, photo_id, photo, target{type,nc_id?,item_no?,sub_id?,label}, analysis{...}, record(完整规范记录), elapsed_ms}` |

- `analysis` 随模式不同：`ocr_verify` 含 `reference_date, near_expiry_days, expiry_status(expired|near_expiry|valid|unknown), governing_date, days_left, alerts[{level,text,detail,date,days_left,label}], dates[{raw,date,precision,kind,label,days_left,status,compared}], metrics[], ocr_text, confidence, blocks, ocr_elapsed_ms, note`；`vision_defect` 含 `engine:"ollama", model, standard_text, image{...}, raw_output, note`；`record_transcribe` 快速含 `engine:"rapidocr", deep:false, confidence, ocr_text, blocks, note`，深度含 `engine:"ollama", deep:true, model, image, raw_output, note`。
- 错误码：记录/NC/检查项/照片不存在或磁盘文件丢失 → 404；`target_type`/`mode`/缺 `photo_id` 等 → 422；RapidOCR 未就绪 → 503 `ocr_unavailable`；Ollama 不可达 → 503 `ollama_unavailable`；超时 → 504 `ollama_timeout`；模型不存在 → 503 `model_not_found`；显存不足 → 503 `ollama_oom`；空输出/异常响应 → 502。
- `POST /api/records/{id}/photos` 的 `kind` 扩展为 `before | after | item`；照片仍由既有接口落盘，前端将返回的 `photo` 挂到 `checklist_items[].photos` 或 `nc.photos_before` 后 `PUT /api/records/{id}`。

### 16.5 设置项与默认值（`data/ai_settings.json`）

| 字段 | 默认 | 说明 |
|---|---|---|
| `ollama_url` | `http://localhost:11500`（可被 `SITE_AUDIT_OLLAMA_URL` 覆盖初值） | 仅回环地址；缺省端口补 11500 |
| `vision_model` | `""`（自动推荐） | 可被 `SITE_AUDIT_VISION_MODEL` 覆盖初值；名称允许 `A-Za-z0-9_.:/-`，≤120 字符 |
| `prompt_vision` | `DEFAULT_VISION_PROMPT`（约 320 字） | 视觉隐患系统提示词；空白回退默认，≤6000 字 |
| `prompt_transcribe` | `DEFAULT_TRANSCRIBE_PROMPT`（约 190 字） | 纸质记录深度识别系统提示词；空白回退默认，≤6000 字 |
| `near_expiry_days` | `30` | 临期提醒阈值，1~365 |
| `request_timeout` | `120` | Ollama 单张读取超时秒数，10~600 |

- 读取：文件不存在或 JSON 损坏/字段非法 → 整体回退默认值；保存：与当前设置合并后整体校验，`_atomic_write_json` 原子写入。文件已在 `.gitignore` 中忽略。

### 16.6 PC 前端交互（`ai.css` / `ai-shared.js` / `ai-note.js` / `ai-console.js` / `record-editor.js` / `nc-card.js`）

1. **侧栏 AI 引擎卡（`AiEngine`）**：引擎状态与设置属于“这台电脑”的能力，放在全局左侧栏底部、本地离线卡片上方，不占用检查记录页面。卡片显示「本地 AI 识图 · 离线推理 · 照片不出机」、两枚状态胶囊（`OCR 就绪/未就绪/检测中/未知`、`视觉已连接/未连接/模型未下载/未选视觉模型/检测中`，绿/黄/红/灰）与齿轮【本地 AI 设置】。页面加载时自动检测一次；打开设置时静默刷新。
2. **AI 设置弹窗**：Ollama 地址、视觉模型（带 `datalist` 已下载模型提示）、临期提醒天数、单张识别超时、两段可编辑 Prompt（各带“恢复默认”）、隐私说明与状态告警条（Ollama 未连接 / 模型未下载）、取消/保存并重新检测。
3. **检查项照片区**：每个检查项（无论未检/符合/不符合/不适用）展开后都有“现场照片与 AI 识图”：标题右侧“纸质记录深度识别”开关与【添加现场照片】；照片以卡片列出缩略图、文件名、“待分析 / 已识别 · 证件核验/视觉隐患/记录转录”状态与三个快捷按钮【读证件/测效期】【AI 看图写隐患】【纸质记录转文字】。上传使用 `POST /photos?kind=item`，自动保存。
4. **NC 卡片照片区**：整改前照片同样以卡片列出并带三个识图按钮与深度识别开关（每个检查项与每张 NC 卡片各自独立记忆深度识别开关，互不影响）；缩略图点击预览灯箱、右上角删除；整改后照片仍为原紧凑网格（不参与 AI 识图）。NC 卡片的只读参考区与一键采纳同样适用。
5. **忙碌状态**：`aiBusy` 为当前请求键 `SA.aiPhotoKey(targetType, ownerKey, photoId, mode)`；对应按钮显示转圈与“核验中…/分析中…/转录中…”，所有识图按钮、采纳按钮禁用，顶部批量按钮禁用。
6. **只读参考区（`AiNoteBox`）**：浅蓝底、蓝色“AI 参考 · 只读”徽标与“仅供参考，不会自动改写人工描述”。OCR/转录备注逐行渲染：`【AI 核验预警` 行红底红字、`【临期提醒` 行黄底、`【效期核验通过` 绿字、`【未识别到` 琥珀字；视觉备注单独一块。每块下方【覆盖填入描述】【追加到描述末尾】。检查项采纳目标是 `record_summary`（多行压成一行空格分隔，适配单行输入框）；NC 采纳目标是 `description`（保留换行）。覆盖非空且不同的现有文本前 `window.confirm` 确认；追加自动去重；采纳后 `markDirty` 并 Toast，由审核员保存。
7. **疑似超期一键转不符合**：检查项 `ai_ocr_note` 含过期标记且大项尚无“不符合”子项时，在参考区上方显示红色警示条“疑似证件 / 计量标签已超期”+【疑似超期，一键转为不符合并生成 NC】。单子项直接执行；多子项先展开子问题选择列表。执行时先保存未保存编辑，再重定位对象：子项置 `fail`、`autoScore`（原满分为 0）、`ensureNc`（复用已有或新建 NC）、把检查项 `ai_ocr_note`（及已有 `ai_vision_note`）复制到 NC、把检查项照片深拷贝带入 `nc.photos_before`（保留 `ai_modes`），保存并滚动到新 NC；不自动写入 `description`，由参考区一键采纳或人工补充。若检查项已是不符合，仅参考区红色展示，不再显示转换按钮。
8. **批量识别（`RecordEditor.startAiBatch`）**：待分析 = `SA.aiPendingPhotos(record)`（检查项 `photos` + NC `photos_before` 中 `ai_modes` 为空的照片；推荐模式按所属检查项原文计算，NC 取其关联检查项原文）。「检查项目」标题栏只在 `aiPendingCount > 0` 且当前没有批量任务时显示【AI 识别照片（N）】；开始后标题栏下方出现 `.ai-batch-inline` 进度面板，由 `RecordEditor` 直接用 `aiBatch` 状态 `{running,total,done,ok,failed[],current{index,total,label,filename,mode},aborted,finished}` 渲染进度条、`正在分析第 x/y 张 · {NC/检查项} · {模式}`、百分比、红色【中断】按钮；每张成功 `applyAiResponse` + `ok++`，失败记录到 `failed` 并继续下一张；结束显示汇总（全部成功/含失败/已中断），失败时出现【重试失败（N）】仅重跑仍在待分析集合中的失败键；完成后可点 × 收起结果。中断后顶部批量按钮按剩余待分析数量重新可用。离开页面时 `_isUnmounted` 置位，在途照片完成后停止后续请求。
9. **响应式**：检查项目标题栏与工具栏允许换行；560px 以下照片识图按钮均分换行、警示按钮全宽；侧栏在 860px 以下为抽屉式，AI 引擎卡随侧栏展开可见。

### 16.7 数据、归档与导出

- 检查项新增 `photos / ai_ocr_note / ai_vision_note`，照片可选 `ai_modes / ai_updated_at`；均为向后兼容可选字段，`schema_version` 仍为 `1.0`。旧记录读取时由 `normalize_record()` 自动补默认值，下次保存写回。
- `services/archive.py`：JSON/XML 导出时 `_embed_record_photos()` 同时内嵌 `checklist_items[].photos[].data`；导入时 `_materialize_photo_list()` 落盘检查项照片并经 `copy_photo_ai_meta()` 保留 `ai_modes/ai_updated_at`（NC、整改后、上期复查照片同样保留 AI 标记）。
- `services/mobile_sync.py`：`_sync_item_photos_soft()` 处理手机回传中的检查项照片——有内嵌 Base64 或 ZIP/表单图片则重新落盘；无图片但本机已存在该文件则保留原引用；两者皆无则丢弃该孤立引用，不阻塞整包回传；同样保留 AI 标记。
- 导出：NC 级 `ai_ocr_note/ai_vision_note` 继续由 `presentation.build_document_context()` 拼入附件追踪表“AI-OCR 辅助记录 / AI 视觉辅助记录”（Word/PDF 共用）；检查项级 AI 参考不直接进入 Word/PDF 正式表格，采纳写入 `record_summary` 或转为 NC 后才随正式内容导出。AI 参考文本随记录 JSON 工作存档与 JSON/XML 归档完整保留。

### 16.8 环境准备、实测与已知验证边界

- 完整的 Windows 11 Ollama 安装、RTX 4060 8GB 模型拉取命令（`ollama pull qwen3-vl:8b` / `ollama pull qwen2.5vl:7b` / 轻量 `qwen2.5vl:3b`）、环境变量、三张照片断网实测步骤、批量中断重试与排障表见根目录 **`AI_OFFLINE_TEST.md`**。
- 自动化测试：`tests/test_ai_service.py` 30 项，全离线、不依赖真实 Ollama；其中真实 RapidOCR 测试在未安装引擎或缺少字体时自动 `skip`。
- 浏览器走查：使用临时数据目录与仅监听 `127.0.0.1` 的 Ollama 协议桩完成全部前端交互验证（真实 RapidOCR + 桩视觉响应）；真实 `qwen3-vl:8b` / `qwen2.5vl:7b` 推理效果需在目标笔记本拉取模型后确认。

---

## 17. 第 4 阶段（收官）实现：免安装整改网页、评审闭环与完整归档

### 17.1 模块结构与端到端数据流

```text
PC 主控台（record-editor.js / rectify-review.js）
   │ ① POST /api/export/rectify_html/{record_id}
   ▼
services/rectify_routes.py → services/rectify_export.py
   ├─ build_rectify_task(record, storage)：仅取 review.decision != accepted 的 NC
   │    ├─ photos_before → compress_photo_data_url() → data:image/jpeg;base64（≤1200px，Q78）
   │    ├─ rectification（驳回重改时已有的 measures/finish_date/photos_after/resp_sign 一并带入）
   │    └─ review（含上轮驳回意见 comment）
   ├─ 读取 templates/rectify_template.html
   └─ 替换唯一占位符 /*__INITIAL_DATA__*/null ← json_for_inline_script(task)（转义 < > & U+2028/2029）
   ▼
整改任务_{record_id}.html（单文件、内联 CSS + 原生 JS、零外部请求）
   │ ② 责任部门在断网电脑双击打开 Edge/Chrome
   │    概览 / 筛选 / NC 卡片 / 填写措施+完成日期 / Canvas 压缩上传整改后照片 / 手写签名
   │    localStorage 暂存（键 siteaudit_rectify_v1::<record_id>）
   │    导出整改回执 JSON 或 XML（siteaudit-rectify-v1），或手动加载外部回执
   ▼
PC 主控台【导入整改回执】→ POST /api/records/{record_id}/rectify_receipts（files 可多份）
   ▼
services/rectify_routes.py → services/receipts.py
   ├─ parse_receipt_bytes()：JSON / XML → {record_id, exported_at, exported_by, scope, rectifications[]}
   ├─ 校验归属记录、日期格式、签名 data URL、整改后照片 Base64 + Pillow 真实性/白名单/大小
   ├─ 按 nc_id 精准合并：仅更新 nc_records[].rectification 的 measures/finish_date/photos_after/resp_sign
   │    ├─ 空白条目跳过（不覆盖其他部门/已有整改数据）
   │    └─ 未知 nc_id 跳过并计入报告
   ├─ Storage.save_image() 落盘整改后照片 → data/images/<record_id>/
   └─ normalize_record(work) → storage.save_record() → 返回完整记录 + 逐份导入报告
   ▼
PC 端【整改评审】对比台（rectify-review.js）
   ├─ 并排展示整改前（photos_before + description）与整改后（rectification.*）
   ├─ 点击照片 → 同步放大对比弹窗（两侧同时放大/还原）
   ├─ 接受并关闭 / 驳回重改 / 撤回结论 → emit decided → 父组件 save(true) → PUT /api/records/{id}
   ├─ 全部 accepted → 【将主任务标记为已闭环】→ meta.status = "closed"
   └─ 重新生成分发包 → 仅 pending/rejected NC（驳回项带意见与旧整改内容）
   ▼
最终归档：GET /api/records/{id}/export/docx|pdf → 原表 + 《附件：不符合项（NC）及整改闭环追踪表》
   （每张 NC：整改前照片左 / 整改后照片右并排 + 措施/完成日期/签名图片 + 评审结论/意见/关闭日期）
```

### 17.2 单文件整改 HTML 生成器与源模板

**生成器 `services/rectify_export.py`**

| 符号 | 说明 |
|---|---|
| `RECTIFY_TEMPLATE_PATH` | `templates/rectify_template.html`（源模板，UTF-8） |
| `INITIAL_DATA_TOKEN` | `/*__INITIAL_DATA__*/null`，模板内必须且只能出现一次 |
| `TASK_FORMAT` | `siteaudit-rectify-task-v1`（嵌入数据块格式标识） |
| `EMBED_IMAGE_MAX_SIDE = 1200` / `EMBED_IMAGE_QUALITY = 78` | 内嵌照片压缩参数（JPEG） |
| `compress_photo_data_url(raw)` | Pillow 打开 → `exif_transpose` → 透明通道铺白转 RGB → `thumbnail((1200,1200), LANCZOS)` → JPEG Q78 → `data:image/jpeg;base64,...`；坏图返回 `None` |
| `build_rectify_task(record, storage)` | 组装嵌入数据：`format/generated_at/record_id/title_prefix/title/check_date/status/total_score/max_total_score/nc_count/rejected_count/ncs[]`；每个 NC 含 `nc_id/linked_item_no/linked_sub_id/severity/description/resp_dept/resp_person/due_date/photos_before[]/rectification{measures,finish_date,photos_after[],resp_sign}/review{decision,comment,close_date}`；缺失/损坏的本地照片文件跳过 |
| `json_for_inline_script(data)` | `json.dumps(ensure_ascii=False, separators=(",",":"))` 后把 `<` `>` `&` 分别转义为 `\u003c` `\u003e` `\u0026`，U+2028/U+2029 转义为 `\u2028` `\u2029`，防止描述中的 `</script>` 逃逸 |
| `render_rectify_html(record, storage)` | 无待整改 NC（全 accepted 或没有 NC）抛 `ServiceError(409, "no_open_nc")`；模板缺失抛 `ExportError`；返回完整 HTML 字符串 |
| `rectify_html_filename(record_id)` | `整改任务_{record_id}.html` |

**源模板 `templates/rectify_template.html`（仿 IATF CARA 深蓝/浅灰极简整改端）**

- **纯净单文件约束**：一个 `<style>` + 一个内联 `<script>`；无 `<link>`、无 `<script src>`、无外部字体/图片/CDN、无 `fetch/XHR/WebSocket`；所有图标用文字/符号或内联样式，所有照片/签名以 data URL 运行时赋值。自动测试会校验生成结果（去掉脚本后静态标记中不得出现 `<img src=`，全文不得出现 `http(s)://`）。
- **顶部概览卡**：深蓝渐变顶栏（品牌标识、报告编号、单文件离线徽标）；白色概览卡显示标题、受检工序/部门、检查日期、分发包生成时间、4 个统计卡（待整改 NC 总数 / 已填报 / 未填报 / 被驳回待重改）与整改进度条（已填报 / 总数）。
- **过滤条**：责任部门下拉（从 NC 去重生成）、责任人下拉（随部门联动刷新）、填报状态下拉（未填 / 已填 / 被驳回）、重置筛选、`显示 x / y 项`。状态计算：`rejected`（`review.decision === "rejected"`）优先；否则有整改内容（措施非空 / 照片 / 签名）→ `filled`；否则 `unfilled`。
- **NC 卡片**：头部 `NC 编号 + 严重程度胶囊 + 关联检查项 第 N 项·子项 X`，右侧整改截止胶囊（`due_date < 今天` 加 `.overdue` 红色并显示“已超期 N 天”）、评审状态胶囊（被驳回红色“上轮评审驳回 · 需重改”/待整改蓝色）；被驳回卡片下方红色横幅显示上轮评审驳回意见；主体左右两栏（窄屏自动上下堆叠）：
  - 左“问题描述与现场证据”：描述框、责任部门/责任人、整改前照片网格（点击打开 `#photoModal` 放大预览，显示文件名）。
  - 右“极简整改填报”：`整改措施说明` 文本域；`整改完成日期` 日期选择（初始显示已有 `finish_date`，否则默认当天 `todayISO()`）；`上传整改后对比照片`（隐藏 `<input type=file accept="image/*" multiple>`，原生 Canvas 压缩：`createImageBitmap`（回退 `Image`）→ 等比缩放至最长边 ≤1200px → 白底 → `toDataURL('image/jpeg', 0.75)`；每张 NC 最多 12 张；缩略图带 × 删除与点击放大；显示文件名）；`责任人电子签名`：`<canvas width=600 height=180>` Pointer Events 手写（黑色圆头线条，`touch-action:none`），【保存签名】→ `canvas.toDataURL('image/png')` 写入 `rectification.resp_sign` 并显示绿色预览；【清除画板重写】清空画布；已保存时提供【移除签名】；已有文字确认信息时显示“已有确认信息：…”。
  - 首次输入内容（措施/照片/签名）且日期为空时自动把日期写为输入框当前值（默认当天）；`touched` 标记用于导出范围。
- **暂存**：每次输入/照片/签名/日期变化写入 `localStorage["siteaudit_rectify_v1::" + record_id]`：`{version:1, record_id, updated_at, rects:{nc_id:{measures,finish_date,photos_after,resp_sign}}, touched:{nc_id:bool}}`；文本输入 260ms 防抖，照片/签名/日期立即写入；`pagehide`/`visibilitychange(hidden)` 强制 flush；配额不足捕获异常并提示立即导出或删除照片；页面加载时若草稿与初始内容不同则恢复并显示蓝色提示条；【还原初始内容】确认后清除暂存并刷新。
- **导出回执**：底部 sticky 操作栏含“导出范围”下拉（`filled` 本次已填写/修改的 NC（默认，按 `touched`）/ `nonempty` 全部已有整改内容的 NC / `all` 全部 NC）、【手动加载外部 JSON/XML】、【还原初始内容】、【导出整改回执 (.json)】、【导出整改回执 (.xml)】。导出前若所选范围无条目则警告不下载。回执 `exported_by`：导出条目所属责任部门去重后唯一则取该部门、多个为“多部门”、无为空；文件名 `整改回执_{record_id}[_{exported_by}].{json|xml}`（非法文件名字符替换为 `_`）。导出不自动清除 localStorage 暂存。
- **手动加载外部回执**：文件选择 `.json/.xml`（按扩展名或首字符 `<` 识别），浏览器内用 `JSON.parse` / `DOMParser` 解析；校验 `format`（若有）与 `record_id` 与当前分发包一致；对每个已知 `nc_id` 且非空白的条目用回执四字段替换本地草稿并标记 `touched`，空白/未知条目跳过并提示；随后重建卡片、刷新统计与筛选并写入暂存。
- **无障碍与离线**：按钮均为 `type=button`；照片弹窗支持 Esc/遮罩/×；签名 Canvas 带 `aria-label`；不加载任何网络资源；页面可直接 `file://` 双击打开（`localStorage` 对 file 来源可用，建议固定保存路径与浏览器使用）。

### 17.3 整改回执格式（`siteaudit-rectify-v1`）与智能合并

**JSON 回执**

```json
{
  "format": "siteaudit-rectify-v1",
  "schema_version": "1.0",
  "record_id": "GCJL-2026-001",
  "exported_at": "2026-04-02T10:00:00+08:00",
  "exported_by": "品质部",
  "scope": "filled",
  "rectifications": [
    {
      "nc_id": "NC-2026-001-01",
      "resp_dept": "品质部",
      "resp_person": "张工",
      "measures": "已收回旧版作业指导书，重新发放受控 B 版并完成培训。",
      "finish_date": "2026-04-02",
      "photos_after": [
        {
          "id": "ph_after_xxx",
          "filename": "整改后_受控B版.jpg",
          "mime": "image/jpeg",
          "caption": "",
          "data": "data:image/jpeg;base64,..."
        }
      ],
      "resp_sign": "data:image/png;base64,..."
    }
  ]
}
```

- `data` 也兼容纯 Base64 字符串；`resp_sign` 也兼容文字确认信息。`resp_dept/resp_person/scope` 为辅助信息，后端合并以 `nc_id` 为准。

**XML 回执**（根节点 `SiteAuditRectifyReceipt`，属性 `format="siteaudit-rectify-v1"`）

```xml
<?xml version="1.0" encoding="utf-8"?>
<SiteAuditRectifyReceipt format="siteaudit-rectify-v1">
  <record_id>GCJL-2026-001</record_id>
  <exported_at>2026-04-02T10:00:00+08:00</exported_at>
  <exported_by>品质部</exported_by>
  <scope>filled</scope>
  <rectifications>
    <rectification>
      <nc_id>NC-2026-001-01</nc_id>
      <measures>已收回旧版作业指导书……</measures>
      <finish_date>2026-04-02</finish_date>
      <resp_sign>data:image/png;base64,...</resp_sign>
      <photos_after>
        <photo>
          <id>ph_after_xxx</id><filename>整改后_受控B版.jpg</filename><mime>image/jpeg</mime><caption></caption>
          <data>data:image/jpeg;base64,...</data>
        </photo>
      </photos_after>
    </rectification>
  </rectifications>
</SiteAuditRectifyReceipt>
```

**解析与合并（`services/receipts.py`）**

| 函数 | 说明 |
|---|---|
| `parse_receipt_bytes(data, filename)` | 按扩展名/首字节识别 JSON/XML；`xmltodict.parse(disable_entities=True)` 防实体扩展；校验 `format`（若存在必须等于 `siteaudit-rectify-v1`）、`record_id` 非空、`rectifications` 为列表；每条必须有 `nc_id`，`finish_date` 必须 `YYYY-MM-DD` 且为合法日期；归一化为 `{nc_id, measures, finish_date, photos_after[{id,filename,mime,caption,data}], resp_sign}`；格式不符抛 `ParseError(422)` |
| `_entry_has_content(entry)` | `measures` 非空 / `finish_date` 非空 / `photos_after` 非空 / `resp_sign` 非空；全空视为空白条目 |
| `_decode_photo_payload` / `_validate_photo_bytes` | data URL 或纯 Base64（去除空白）→ Base64 严格解码 → 单张 ≤15MB → Pillow `verify()` 且格式在白名单（JPG/PNG/WEBP/BMP/GIF） |
| `_validate_signature` | `resp_sign` 以 `data:` 开头时必须为 `data:image/...` 且 `decode_data_url` 校验通过（≤2MB）；纯文字允许 |
| `merge_receipts(storage, record_id, files)` | 见下方规则；返回 `{ok, record_id, applied_count, applied_nc_ids, files:[{filename, ok, record_id, exported_by, exported_at, applied_nc_ids[], skipped_empty[], skipped_unknown[], error, code}], record}` |

**合并规则（不可破坏的安全约束）**

1. **归属校验**：回执 `record_id` 必须等于 URL 路径中的记录编号，否则该文件失败（`回执属于记录 X，与当前记录 Y 不一致，已跳过。`）。
2. **局部更新**：只在 `work = deepcopy(record)` 上按 `nc_id` 找到当前 `nc_records` 中的目标，更新 `rectification = {measures, finish_date, photos_after(新落盘照片), resp_sign}`；不修改任何其他 NC、`checklist_items`、`meta` 分数/状态/标题、`prev_unclosed_ncs`、`review`。
3. **空白跳过**：多部门共用同一份 HTML 时，A 部门回执里未填写/未修改的 B 部门卡片（空白条目）直接跳过，主控台 B 部门已有整改数据保持原样。
4. **未知跳过**：回执中不存在于当前记录的 `nc_id` 记入 `skipped_unknown`，不影响其他条目。
5. **先校验后落盘**：一份回执的所有条目先完成归属/日期/签名/照片校验，全部通过后才写入工作副本与保存照片；单份文件失败不会污染记录，也不影响同批次其他有效回执。
6. **多文件合并**：一次请求可含多份 JSON/XML，按上传顺序依次应用到同一工作副本；同一 NC 后到的回执覆盖先到的整改四字段（二次提交/驳回重改语义）。全部文件均失败时抛 `ValidationError(422, code="receipt_import_failed")`，错误信息汇总各文件原因；至少一份有效则 200，返回逐份报告。
7. **保存**：有任意条目被合并时 `normalize_record(work)` 后原子保存（刷新 `meta.updated_at`）；全部条目均被跳过时保存原记录不变。
8. **照片存储**：`Storage.save_image(record_id, raw, filename, photo_id, caption)` 校验真实格式后写入 `data/images/<record_id>/<随机名>.<ext>`（沿用既有图片目录约定），返回带新 `path` 的照片对象；文件名保留回执中的 `filename`。

### 17.4 第 4 阶段新增 REST API

| 方法 | 路径 | 请求 | 响应 / 说明 |
|---|---|---|---|
| POST | `/api/export/rectify_html/{record_id}` | 无请求体 | 200 `text/html; charset=utf-8`，`Content-Disposition: attachment; filename="rectify_task_{id}.html"; filename*=UTF-8''整改任务_{id}.html`，`X-SiteAudit-Format: rectify-html`，`Cache-Control: no-store`。仅包含 `pending/rejected` NC 并内嵌压缩照片；记录不存在 404；无待整改 NC 409 `{detail, code:"no_open_nc"}`；模板缺失 500 `rectify_template_missing` / `rectify_template_invalid` |
| POST | `/api/records/{record_id}/rectify_receipts` | `multipart/form-data`，字段名 `files`（可重复，可一次多选多份 `.json`/`.xml`），单个文件 ≤ `MAX_RECEIPT_UPLOAD`（40MB） | 200 `{ok:true, record_id, applied_count, applied_nc_ids[], files[逐份报告], record:完整规范记录}`；记录不存在 404；单文件过大 413 `file_too_large`；全部回执无效/格式错误/归属不符 422 `receipt_import_failed`；未传文件 422 |

> 评审结论、主表状态等继续通过既有 `PUT /api/records/{record_id}` 保存，无需额外接口；`normalize_record()` 自动处理 `accepted` 关闭日期与 `rejected/pending` 清空关闭日期。

### 17.5 PC 端整改评审对比台与闭环流程

- **入口**：记录页标题下新增视图切换标签“检查记录 / 整改评审（N 待闭环 / 已闭环）”；顶部操作栏新增橙色【生成整改分发包】与蓝色【导入整改回执】。切到“整改评审”时检查编辑区（AI 栏、得分条、检查项、NC 侧栏）隐藏，改为 `RectifyReview`；AI 批量识别进行中禁止切换。切回“检查记录”不丢未保存编辑。
- **导入报告条**：`receiptReport` 显示在标签下方，蓝/黄配色，逐份列出文件名、合并 NC 列表、跳过空白/未知数量或失败原因，可关闭。导入成功后自动保存、刷新整条记录并进入评审视图。
- **评审台结构**（`static/js/components/rectify-review.js` + `static/css/rectify.css`）：
  - 顶部深蓝摘要卡：标题、说明、4 个统计（NC 总数 / 已接受关闭 / 待整改·待评审 / 驳回重改）、【生成整改分发包】【导入整改回执】。
  - 闭环进度条（已接受关闭 / 总数，百分比）；全部接受关闭时显示绿色横幅与【将主任务标记为已闭环】（已 closed 时显示蓝色“主任务已闭环归档”横幅，不再显示按钮）。
  - 左侧 sticky NC 列表：编号、严重程度、描述两行截断、责任部门/责任人、状态（`pending` 有整改内容→待评审，否则待整改；`rejected` 驳回重改；`accepted` 已接受关闭）；默认选中首个被驳回项，否则首个待处理项。
  - 右侧详情：头部编号/严重程度/状态/关联项/部门/责任人/期限（未关闭且过期标红并计算超期天数）；被驳回时显示红色“上轮评审驳回意见”横幅。
  - **并排对比**：`.review-compare-grid` 两列（≤980px 单列）。左“整改前 · 检查现场证据”：问题描述 + 整改前照片网格；右“整改后 · 责任部门回执”：无整改内容时显示占位引导；有内容时显示整改措施、整改完成日期、责任人电子签名（`data:image/` → `<img>` 预览；文字 → 文本）、整改后照片网格。每张照片按钮带“对比放大”提示。
  - **同步放大弹窗**：`openCompareByBefore(i)` 取第 i 张整改前照片与第 i 张（或首张）整改后照片；`openCompareByAfter(j)` 反之。弹窗两栏 `整改前 | VS | 整改后`；`compare.zoomed` 切换 `.rcm-body.zoomed`，两侧图片宽度同步放大到 175%（窄屏 190%）并可在各自容器滚动查看，再次点击/【还原大小】还原；Esc/遮罩/× 关闭。
  - **审核员操作区**：评审意见文本域绑定 `selected.review.comment`（输入 emit dirty）；【接受并关闭】置 `accepted` 并写 `close_date = SA.todayISO()`（已接受时按钮禁用）；【驳回重改】校验评审意见非空，置 `rejected`、`close_date=''`；【撤回结论，重置为待评审】仅非 pending 时显示，置 `pending` 清关闭日期。每次结论变更 emit `dirty` + `decided`，父组件 `onReviewDecided` 立即 `save(true)` 并 Toast 提示（接受/驳回/重置）。
  - **闭环**：`closeRecord()` 检查 `reviewAllClosed`（存在 NC 且全部 accepted），保存后置 `meta.status='closed'` 再保存，Toast“主任务已标记为已闭环（已归档）”。
- **再次分发**：`generateRectifyHtml()` 后端仅打包 `pending/rejected`；被驳回卡片在 HTML 中显示上轮意见、保留上次措施/完成日期/整改后照片/签名供修改或删除重传。
- **PC 端 NC 卡片兼容**：检查记录视图展开“整改与评审”可见回执回填的措施、日期、照片；`resp_sign` 为图片 data URL 时显示签名预览与【清除签名】，不再把 Base64 显示在文本框。

### 17.6 跨周期上期遗留闭环联动

- 新建下期任务导入上期归档（JSON/XML）逻辑沿用第 1 阶段：`parse_archive_preview()` 提取未接受关闭 NC，`create_record_from_template(..., prev_unclosed_ncs=...)` 写入 `prev_unclosed_ncs`，面板显示原 NC 编号/责任部门/原期限/问题描述/上期整改措施/上期评审意见。
- 第 4 阶段在每条上期遗留 NC 的“本次现场复查”区新增：
  - 复核备注输入框（`onsite_review.note`，placeholder “复核备注：现场复查确认情况（选填）”）；
  - 快捷按钮【确认落实并关闭】→ `confirmPrevClosed(p)`：`result='closed'`、`checked_at=今天`、备注为空时写入“现场复查确认已落实整改。”、`markDirty()` + `save(true)` 自动保存并 Toast；按钮变为“已确认关闭（可更新复核备注）”，下方显示“复核日期：YYYY-MM-DD”；
  - 仍保留下拉（待复查/已整改关闭/仍未关闭）与备注输入，选择非 pending 时 `onOnsiteChange` 自动补 `checked_at`。
- 上期原记录文件不被修改；导出 Word/PDF 时《上期遗留未关闭不符合项复查表》展示本次复查结果与备注；下期归档导出/再导入时 `prev_unclosed_ncs` 随记录保留。

### 17.7 最终归档 Word / PDF 升级细节

- **生成模板**：`scripts/build_word_template.py` 重新生成 `templates/check_record_template.docx`。主表、顶部签字区、表尾得分、上期复查表保持第 1 阶段版式不变；仅附件页标题改为《附件：不符合项（NC）及整改闭环追踪表》，NC 表由 2 列改为 3 列 `[3.1, 12.0, 12.0] cm`。修复 2 起，模板生成时 `_normalize_tr_heights()` 保证所有行高只使用 `atLeast`（清除 `exact` 固定行高），NC 表头最小行高 1.0cm，照片行最小高度 1.1cm 且 `cantSplit=False` 允许跨页，表头/标签/照片单元格增加上下内边距。
- **Word 附件每个 NC 5 行**：
  1. 头部行（跨 3 列）：`{{ nc.header_text }}`，输出为两行（`NC id ｜ 严重程度 ｜ 关联` / `责任部门 ｜ 责任人 ｜ 整改期限 ｜ 状态`），字号 9pt、行距舒适，右侧状态不截断；
  2. `不符合事实` 行：标签列 + 跨后两列 `{{ nc.description_text }}`；
  3. `整改前后对比照片` 行：标签列 + 左单元格 `整改前照片\n{% if nc.before_imgs %}{% for img in nc.before_imgs %}{{ img }}　{% endfor %}{% else %}（无现场照片）{% endif %}` + 右单元格 `整改后照片\n{% if nc.after_imgs %}{% for img in nc.after_imgs %}{{ img }}　{% endfor %}{% else %}（尚未提交整改后照片）{% endif %}`（左右底色 `FBF8F6` / `F6FAF8`，行允许跨页）；
  4. `整改情况` 行：标签列 + 跨后两列三行文本 `整改措施：{{ nc.measures or '—' }}` / `整改完成日期：{{ nc.finish_date or '—' }}` / `责任方签字：{{ nc.resp_sign or '—' }}`；
  5. `评审结论` 行：标签列 + 跨后两列 `{{ nc.review_line }}`（评审结论 + 评审意见 + 关闭日期）。
- **docx_exporter.py**：`before_imgs/after_imgs` 由 `_photos_to_inline(..., max_w_cm=5.8, max_h_cm=5.0)` 生成 `InlineImage`；内部 `_fit_image_cm(w,h,max_w,max_h)` 按原始宽高比等比缩放到框内（如 1600×600 横图 → 5.8×2.175cm；800×1600 竖图 → 2.5×5.0cm），不拉伸、不超框。渲染完成后 `_normalize_row_heights(tpl.docx)` 再次把所有 `w:trHeight` 的 `exact`/空规则改为 `atLeast` 后保存，即使使用者手工改模板时误设固定行高也不会裁切内容。`resp_sign` 为图片 data URL 时 `_signature_value(..., 2.8)` 转 PNG `InlineImage`，否则保留文字；仍保持主表与签字区逻辑不变。
- **pdf_exporter.py 回退引擎**：同一 3 列 `Table`，`_nc_photo_cell()` 在左右单元格各生成“标题 + 图片”（同侧多图用 `[5.75cm, 5.75cm]` 2 列嵌套网格），图片按 `max_w_cm=5.8, max_h_cm=5.0` 等比适配；`_signature_inline(..., label_style=styles["nc_body"])` 在责任方签字处嵌入电子签名小表；评审结论行同文案。ReportLab 表格行随内容自动增高。Word 引擎（`独立 Word COM（win32com DispatchEx）`）直接复用新 DOCX，自动获得同样版式。
- **`presentation.py`**：`ncs[]` 上下文继续提供 `header_text / description_text / review_line / measures / finish_date / resp_sign / before_photos / after_photos`；`after_photos` 取 `nc.photos_after` 或 `rectification.photos_after`，无需新字段。`header_text` 拆为上述两行；文档标题取 `meta.document_title`（旧记录缺失时按模板规则回退），`title_prefix_display` 回退显示模板名或“工序 / 部门”。

### 17.8 验证与交接

- 自动化：第 4 阶段交付时 `tests/test_rectify.py` 12 项 + 既有 63 项 = **75 passed**；后续修复包新增 `tests/test_fixes_phase4_1.py` 8 项（网络/链接、行高/照片/表头/PDF、标题规则/旧记录兼容），详见第 19 节。
- 浏览器端到端（临时数据目录与临时端口，已清理）：见第 12 节第 4 条与 `FINAL_E2E_CHECKLIST.md` 末尾“本次交付已验证记录”。
- 现场需人工确认：另一台真正断网电脑双击 HTML、真实微信/邮件传输、多部门同时填报后合并、真实打印/扫描照片质量、Microsoft Word 人工打开检查分页；完整步骤见 `FINAL_E2E_CHECKLIST.md`。

---

## 18. 启动、备份、迁移与打包速查（最终维护手册附录）

### 18.1 完整 API 列表（按模块汇总）

| 模块 | 方法 | 路径 | 说明 | 详见 |
|---|---|---|---|---|
| 系统 | GET | `/api/health` | 健康检查（版本 0.4.0、阶段） | 6.2 |
| 系统 | GET | `/api/system/info` | 版本、数据目录、Word 模板、端口、局域网 IP | 6.2 |
| 系统 | GET | `/` | PC 主控台单页 | 6.2 |
| 系统 | GET | `/static/*` | 离线静态资源 | 6.2 |
| 系统 | GET | `/media/<record_id>/<file>` | 现场/整改后照片静态访问 | 6.2 |
| 模板 | GET | `/api/templates` | 模板列表（含统计，旧模板自动补齐 `template_name/title_template` 展示字段） | 6.3 |
| 模板 | POST | `/api/templates/parse` | 上传 PDF/Word/Excel 解析为草稿（不落盘） | 6.3 |
| 模板 | POST | `/api/templates` | 新建/保存模板 | 6.3 |
| 模板 | GET | `/api/templates/{template_id}` | 获取模板 | 6.3 |
| 模板 | PUT | `/api/templates/{template_id}` | 更新模板 | 6.3 |
| 模板 | DELETE | `/api/templates/{template_id}` | 删除模板 | 6.3 |
| 记录 | GET | `/api/records` | 记录摘要列表 | 6.4 |
| 记录 | GET | `/api/records/next-id?year=` | 预览下一编号 | 6.4 |
| 记录 | POST | `/api/records` | 新建任务（可带上期遗留 NC） | 6.4 |
| 记录 | POST | `/api/records/import` | 导入 JSON/XML 归档（overwrite） | 6.4 |
| 记录 | POST | `/api/records/parse-archive` | 只读解析上期归档预览未关闭 NC | 6.4 |
| 记录 | GET | `/api/records/{record_id}` | 获取完整规范记录 | 6.4 |
| 记录 | PUT | `/api/records/{record_id}` | 规范化保存完整记录（判定/评分/评审/上期复查） | 6.4 |
| 记录 | DELETE | `/api/records/{record_id}` | 删除记录及图片目录 | 6.4 |
| 记录 | POST | `/api/records/{record_id}/photos?kind=before\|after\|item` | 上传现场照片，返回 photo 元数据 | 6.4 |
| 导出 | GET | `/api/records/{record_id}/export/json` | 自包含 JSON 归档（含照片/签名 Base64） | 6.5 |
| 导出 | GET | `/api/records/{record_id}/export/xml` | 自包含 XML 归档（`siteaudit-typed-v1`） | 6.5 |
| 导出 | GET | `/api/records/{record_id}/export/docx` | Word 套打 + 整改闭环追踪表 | 6.5 / 17.7 |
| 导出 | GET | `/api/records/{record_id}/export/pdf?engine=auto\|word\|fallback` | PDF（Word 优先/回退引擎） | 6.5 / 9 |
| 手机 | GET | `/mobile`、`/mobile/`、`/mobile/sw.js`、`/mobile/manifest.json` | 手机 PWA 入口与离线资源 | 15.4 |
| 手机 | GET | `/api/mobile/link/{record_id}` | 动态网卡/协议/端口候选与手机入口链接；支持 `?ip=&scheme=&port=` 选择 | 15.4、19.1 |
| 手机 | GET | `/api/mobile/ca.crt` | 本地根 CA 证书 | 15.4 |
| 手机 | GET | `/api/mobile/task/{record_id}` | 下发完整任务 | 15.4 |
| 手机 | POST | `/api/mobile/sync_upload` | 手机 ZIP/JSON+图片回传 | 15.4 |
| AI | GET | `/api/ai/status` | RapidOCR/Ollama 状态、模型列表、当前设置 | 16.4 |
| AI | GET | `/api/ai/settings` | 读取 AI 设置与默认 Prompt | 16.4 |
| AI | PUT | `/api/ai/settings` | 更新 AI 设置（仅回环 Ollama 地址） | 16.4 |
| AI | POST | `/api/ai/recommend` | 按标准原文推荐识别模式 | 16.4 |
| AI | POST | `/api/ai/analyze` | 对记录照片运行 `ocr_verify/vision_defect/record_transcribe/auto` | 16.4 |
| 整改 | POST | `/api/export/rectify_html/{record_id}` | 生成免安装单文件整改 HTML（仅 pending/rejected） | 17.4 |
| 整改 | POST | `/api/records/{record_id}/rectify_receipts` | 多选 JSON/XML 回执智能合并 | 17.4 |
| 文档 | GET | `/api/docs`、`/api/openapi.json` | 交互式 OpenAPI 文档 / JSON | 6 |

### 18.2 启动方式与环境变量

| 方式 | 命令 | 说明 |
|---|---|---|
| 一键启动（推荐） | 双击 `start.bat` | 建 `.venv`（若无）、`pip install -q -r requirements.txt`、缺模板/图标时生成、运行 `scripts/run_server.py`（HTTP 8000 + HTTPS 8443、自动开浏览器） |
| 双端口启动 | `.\.venv\Scripts\python.exe scripts\run_server.py` | 可加 `--http-port` / `--https-port` / `--no-https` / `--no-browser` |
| 仅单端口 HTTP（开发） | `.\.venv\Scripts\python.exe -m uvicorn app:app --host 0.0.0.0 --port 8000` | 不启动 HTTPS；手机链接返回 `https_enabled=false` |
| 直接运行 app.py | `.\.venv\Scripts\python.exe app.py` | 等价双端口启动 |
| 运行测试 | `.\.venv\Scripts\python.exe -m pytest -q` | 需先 `pip install -r requirements-dev.txt`；含修复包回归 `tests/test_fixes_phase4_1.py`。旧测试中依赖项目根目录样例 PDF 的用例在样例被移走时会自动 skip（并非失败） |
| 重建 Word 模板 | `.\.venv\Scripts\python.exe scripts\build_word_template.py` | 修改模板生成脚本后必须执行 |

| 环境变量 | 默认 | 说明 |
|---|---|---|
| `SITE_AUDIT_DATA_DIR` | `<项目>/data` | 独立数据目录（联调/多套数据隔离） |
| `SITE_AUDIT_HOST` | `0.0.0.0` | 仅本机使用可设 `127.0.0.1` |
| `SITE_AUDIT_PORT` / `SITE_AUDIT_HTTPS_PORT` | `8000` / `8443` | 监听端口 |
| `SITE_AUDIT_HTTPS` | `1` | `0/false/off/no` 关闭 HTTPS |
| `SITE_AUDIT_OLLAMA_URL` | `http://localhost:11500` | 仅作为 AI 设置初值（仅允许回环） |
| `SITE_AUDIT_VISION_MODEL` | 空（自动推荐） | 仅作为 AI 设置初值 |
| `SITE_AUDIT_MOBILE_HOST` | 空 | 异地组网时强制手机入口主机 IP |

### 18.3 备份、迁移与打包

- **备份**：停止服务后复制整个 `data/` 目录（`templates/` 模板、`records/` 记录、`images/` 照片、`ai_settings.json` 为需要保留的内容；`exports/` 导出缓存、`certs/` 可重建）。若只备份业务数据，至少保留 `data/templates/`、`data/records/`、`data/images/`、`data/ai_settings.json`。
- **迁移到新电脑**：拷贝整个项目文件夹（可排除 `.venv`、`__pycache__`、`.pytest_cache`、`data/exports/`、`data/certs/`），新电脑安装 Python 3.11/3.12 后运行 `start.bat` 自动重建 `.venv`；把 `data/` 放回即可。换电脑/换 IP 后首次启动自动重签服务器证书，手机需重新信任 CA；如换到另一台电脑，浏览器 `localStorage` 中的整改草稿不会迁移，请提前导出回执。
- **打包分发**：
  - 程序本体：源码目录压缩即可（不含 `.venv`、`data/records`、`data/images`、`data/certs`、`data/exports`、`data/ai_settings.json` 等本机数据/密钥）；
  - 单次整改任务：只需分发 `整改任务_{record_id}.html` 单个文件；
  - 整改回执：`整改回执_{record_id}[_部门].json` 或 `.xml` 单个文件；
  - 最终归档：`{record_id}_检查记录.docx`、`{record_id}_检查记录.pdf`、`{record_id}.json`、`{record_id}.xml`（自包含）。
- **离线安装依赖**：在联网电脑执行 `.\.venv\Scripts\python.exe -m pip download -r requirements.txt -d wheels`（可加 `-r requirements-dev.txt` 包含测试依赖），拷贝 `wheels` 到目标机后执行 `.\.venv\Scripts\python.exe -m pip install --no-index --find-links wheels -r requirements.txt`。Ollama 模型由 `ollama pull` 在联网时拉取一次，之后可断网使用。
- **版本升级后**：删除 `.venv` 重新运行 `start.bat`；若修改了 `scripts/build_word_template.py` 或 `templates/check_record_template.docx` 损坏，重新执行 `scripts\build_word_template.py`；清浏览器缓存（PC 前端静态资源无 hash，升级后建议 Ctrl+F5）。
- **常见小修改定位**：见第 13 节表格（Word 模板/AI 提示词/整改页面字段/回执格式/评审逻辑均有对应入口）；改完后运行 `pytest -q` 并至少走查 `FINAL_E2E_CHECKLIST.md` 的阶段 D~G。

---

## 19. 第 4 阶段修复包（修复 1~5：动态扫码、附件版式、手机端密度、NC 卡片精简、智能标题）

> 本节记录在四阶段功能之上追加的 5 项修复，Schema 仍为 `1.0`、`APP_VERSION` 仍为 `0.4.0`；所有新字段均为可选，旧模板/旧记录/旧归档保持可读可导出。

### 19.1 修复 1：动态网络检测与手机扫码链接切换

- **动态网卡探测**（`services/network.py`）：
  - 使用 `psutil.net_if_addrs()` / `net_if_stats()`（`requirements.txt` 新增 `psutil>=5.9.0,<8.0.0`；未安装时自动降级为 UDP 路由出口 + 主机名解析）读取本机全部 IPv4 接口名称、启用状态与速率；
  - `rank_interfaces()` 过滤回环 `127.0.0.0/8`、链路本地 `169.254.0.0/16`、组播/未指定地址、`is_up=false` 的断开/禁用网卡并去重；
  - 优先级排序键：`(是否虚拟, 是否非活跃, 类型[wireless=0, ethernet=1, other=2, virtual=4], 非默认路由, 私有网段[192.168>10>172.16-31>公网], -速率, IP)`；活跃 WLAN / 移动热点优先于有线与其他；虚拟网卡（VMware、VirtualBox、WSL/vEthernet、Hyper-V、Docker、Oray/蒲公英、向日葵、Tailscale、ZeroTier、TAP/TUN/VPN、深信服/虚拟网关、蓝牙、虚拟 Wi-Fi Direct 等）一律排最后且标注 `is_virtual=true`、`label` 带“（虚拟网卡）”，但保留在候选中允许手动选择；全程不访问外网。
- **实际监听端口与协议**（`app.py::mobile_link`）：
  - 协议/端口不再硬编码：HTTPS 可用性与端口取 `app.state.https_enabled/https_port`，HTTP 端口取 `app.state.http_port`，并用当前请求 `request.url.scheme/port` 校正（因此 `uvicorn --port 8010` 单端口、`--https-port 9453` 等自定义端口均生成正确链接）；
  - 同时提供 HTTPS（可用时推荐）与 HTTP 候选；旧字段 `url / https_url / http_url / ca_url / ca_http_url / lan_ip / lan_ips / https_enabled / https_port / http_port / warning` 保持兼容；
  - 新增查询参数 `?ip=<网卡IP>&scheme=https|http&protocol=...&port=<1-65535>`（非法 IP 或未启用的 HTTPS 自动回退），用于直接获取指定组合的链接/二维码（保留旧调用兼容）；`data/mobile_host.txt` / `SITE_AUDIT_MOBILE_HOST` 只有在指定 IP 仍在线时才置顶，过期固定地址写入 `ignored_override` 并被忽略；
  - 新增手动创建参数 `?host=<IP/主机名/完整URL>&scheme=&port=`（与 `ip` 分离，不破坏旧 `ip` 非法回退语义），手动候选置顶选中但不污染自动探测列表与推荐项；详见 15.x 手机入口表格；
  - 响应新增 `interfaces / protocols / choices / selected_key / recommended_key / selected_iface / scheme / port / is_manual / ignored_override / cert_warning / detected_at`，每个 `choice.key = "ip|scheme|port"`（手动为 `manual|host|scheme|port`）并带各自 `ca_url / ca_http_url`。选中虚拟网卡提示“手机可能无法访问”，手动地址提示确认可达性，未启用 HTTPS 提示仅可用 HTTP（手动 HTTPS 自动降级 HTTP），未检测到局域网回退 `127.0.0.1` 并提示；响应头 `Cache-Control: no-store` 防浏览器缓存旧 IP；每次响应前在 HTTPS 可用时调用 `ensure_cert()` 并 set `https_reload_event`。
- **运行中证书热更新**（`services/https_cert.py`、`services/server_runner.py`）：
  - `ensure_cert(cert_dir, extra_ips=None, extra_dns=None)` 支持额外 IP 与手动主机名进入 SAN；全程 `_CERT_LOCK` 可重入锁保护，证书/密钥用同目录临时文件 + `os.replace` 原子写入；
  - `run_dual_server()` 启动 `siteaudit-cert-watch` 守护线程，等待 `https_reload_event`（或 2 秒超时）→ `ensure_cert()` → 比较 `server.crt + server-key.pem` 字节快照；变化则停旧 HTTPS Server、join、用新证书重建监听并重试，打印“[证书] 检测到局域网地址变化…”。原来的 HTTPS 线程变量改为 `https_state` 快照字典，退出时统一停止。
- **PC 端交互**（`record-editor.js`、`mobile-entry.css`）：
  - 顶部 `.qr-net-card` 状态卡：绿/橙/红状态点 + “自动检测当前网络 / 手动指定地址生效中” + 当前 `IP · 协议 :端口` 徽标 + “检测中…” + `更新于 HH:mm:ss` + “重新检测”按钮；下方 `#mobileChoice` 下拉框列出全部自动探测 `choices`（如 `WLAN · 10.x.x.x → HTTPS :8443（推荐）`、`vEthernet (WSL) · 172.x.x.x（虚拟网卡）→ HTTP :8000`）；切换时前端即时更新 `activeMobileUrl / activeMobileCaUrl`、当前选中网卡/协议/端口说明、CA 下载链接（HTTPS 时显示）与警告文案，`$nextTick` 后重绘二维码，无需重新请求后端；
  - 自动跟随：`openMobileLink()` 成功后 `startMobileWatch()` 注册 3 秒 `setInterval`（仅弹窗打开、自动模式且页面可见时轮询）、`window.focus` / `visibilitychange`、`online` 立即刷新；`refreshMobileLink()` 带 `_mobileRefreshInFlight` 防重入与 `mobilePollError` 提示，`applyMobileData()` 保留仍存在的选中键、失效则回退到后端 `selected_key` 并生成切换提示，仅 URL 变化时重绘二维码；`stopMobileWatch()` 在关闭弹窗、切换记录、`beforeUnmount` 时清理定时器与三类事件监听；
  - 手动创建：`.qr-manual-toggle` 展开 `.qr-manual-panel`，预填当前地址/协议/端口；`applyManualMobile()` 前端先做非空与端口整数校验，再调用 `getMobileLink(rid,{host,scheme,port})`（完整 URL 由 URL 解析出 scheme/host/port）；成功后 `mobileMode='manual'` 暂停轮询、`mobileLink` 替换为手动响应、二维码立即重绘，失败在 `.qr-manual-err` 内联显示（不关闭弹窗、不清空已生成二维码）；`redetectMobile()`/“恢复自动检测”调用 `restoreAutoMobile()` 重新拉取纯自动探测结果；手动地址不持久化；
  - 打开弹窗时默认选中后端 `selected_key`（最优网卡 + 推荐协议），切换不会修改服务配置；`activeMobileWarning` 按结构化字段生成：虚拟网卡、手动地址可达性、回环地址、未启用 HTTPS、`cert_warning`，不会把手动模式警告残留到自动模式。

### 19.2 修复 2：Word / PDF 附件行高与对比照片适配

- **模板生成**（`scripts/build_word_template.py`）：`_normalize_tr_heights(doc)` 在保存前遍历所有 `w:trHeight`，空规则或 `exact` 统一改为 `atLeast`；已重新生成 `templates/check_record_template.docx`（当前不含任何 `w:hRule="exact"`）。NC 表头行最小高度 1.0cm、上下边距 95 twips、行距舒适；标签合并行最小高度 0.95cm、上下边距 85 twips；照片行最小高度 1.1cm、`cantSplit=False` 允许跨页、照片单元格上下 100 twips / 左右 110 twips。
- **Word 导出**（`services/docx_exporter.py`）：新增 `_fit_image_cm(w,h,max_w,max_h)` 与 `_photos_to_inline(..., max_w_cm=5.8, max_h_cm=5.0)`，对比照片按原始宽高比等比缩放至最大 5.8cm 宽 × 5.0cm 高（横图满宽、竖图满高），不再强制固定宽度导致超高或裁切；渲染后 `_normalize_row_heights(tpl.docx)` 再次把 `exact`/空规则改为 `atLeast` 并保存，作为用户手工改模板误设固定行高的兜底。
- **表头文案**（`services/presentation.py`）：`header_text` 固定两行——`NC 编号 ｜ 严重程度 ｜ 关联` / `责任部门 ｜ 责任人 ｜ 整改期限 ｜ 状态`，避免单行过长被右侧截断或挤压；导出 Word/PDF 均使用 `meta.document_title` 作为文档标题。
- **PDF 回退引擎**（`services/pdf_exporter.py`）：`_nc_photo_cell` 使用同一 5.8×5.0cm 适配框，同侧多图嵌套网格列宽 `5.75cm/5.75cm`；表格行高随内容自动增长。Word 引擎复用修复后的 DOCX，自动生效。

### 19.3 修复 3：手机端（`/mobile`）界面密度优化

- **顶栏**（`static/mobile/mobile-template.js` + `mobile.css`）：合并原多行品牌/状态栏为单行紧凑顶栏 `.m-topbar.compact`（高约 46px），仅保留 `● 记录编号/盖章状态 | 进度 done/items | 得分 total/max | 连网按钮`；移除了旧 `.m-brand/.m-statusbar` 大块头部。
- **HTTPS / Service Worker 警告**：改为单行 `.m-sw-tip`（超长省略），右侧新增关闭按钮 `×`，`dismissSwTip()` 将关闭状态写入 `sessionStorage['siteaudit_mobile_sw_tip_dismissed']`，本会话不再打扰；仅在 SW 未就绪/非安全上下文时显示。
- **任务摘要卡**：`.m-task-card.compact` 不再粘性固定，随页面滚动滚走；压缩内边距与字号，仅显示最终标题（`M.documentTitle(meta)`，旧任务回退 `title_prefix`）、未保存小徽标与单行元信息。
- **底部栏**：固定底栏 `.m-bottom-bar.compact` 高约 46px，单行状态点 + `.m-bottom-label`（`保存中… / 已存本地 · 待回传 / 已回传 PC / 已存本地`）+ 紧凑“完成 / 回传”按钮（高 36px）；保留安全区 `env(safe-area-inset-bottom)`，Toast 底部偏移相应调整为 `calc(62px + safe-area)`。
- **列表密度**：主区边距 8/10px；检查项卡间距 8px、头部最小高 52px（原更高）、序号徽标 34px、标题 15px；评分按钮 34px 高、判定按钮最小高 42px；子项与 NC 区同步收紧。实测 390×844 视口首屏可完整显示 2 个检查项（第 1 项 240px、第 2 项 262px，第 3 项顶部已可见），顶栏/底栏均 46px。
- **缓存升级**：`static/mobile/sw.js` 的 `CACHE_NAME` 由 `siteaudit-mobile-v0.2.0` 升级为 `siteaudit-mobile-v0.4.1`；手机重新联网打开一次即替换旧静态缓存。
- 兼容说明：手机端数据模型、IndexedDB 结构、任务同步、签名与回传协议未改动；旧的缓存任务列表没有 `document_title` 时自动显示 `meta.title_prefix`。

### 19.4 修复 4：检查记录视图 NC 卡片精简

- `static/js/components/nc-card.js` 现仅负责**事实录入/展示**：NC 编号与状态、孤立卡片提示（保留移除按钮）、严重程度、不符合事实描述、整改前现场照片（含相机/相册上传、3 个 AI 识图按钮、AI 参考区与一键采纳）、责任部门/责任人/整改期限。
- 已**完全移除**卡片内“整改与评审”折叠区（`showDetails`、`hasDetailsContent`、`.nc-details`、`.nc-expand`、`respSignIsImage`、`clearRespSign`、决策变更方法等），不再显示整改措施/完成日期/整改后照片/责任方签名预览/评审按钮。
- 整改回执导入、整改前后照片对比、电子签名查看、接受关闭/驳回重改/撤回及主任务归档全部只在【整改评审】视图（`rectify-review.js`）操作；保存、NC 自动联动、回执合并、导出等后端逻辑不变。

### 19.5 修复 5：模板标题名称与最终报告标题

- **规则模块**（新增 `services/title_rules.py`，前端镜像 `static/js/utils.js`、`static/mobile/mobile-utils.js`）：
  - `normalize_template_name()`：过程监督检查类模板规范为 `过程监督检查记录`；自定义模板保留原文档/文件名清理后的名称（≤40 字符）；
  - `default_title_template()`：过程监督类返回空串（走内置智能后缀），其他返回 `"{name} - {template_name}"`；
  - `compose_document_title(prefix, template_name, title_template)` / `build_title`：支持 `{name}/{title_prefix}`、`{template}/{template_name}/{模板名称}`；过程监督类输入以组织后缀结尾或含“工序/部门/生产线/车间/班组”等时拼 `{输入}过程监督检查记录`，否则拼 `{输入}工序/部门过程监督检查记录`；自定义模板默认 `{输入} - {模板名称}`；完全无模板信息时与第 1 阶段旧逻辑一致。
  - `services/domain.py::build_title` 委托该模块；`normalize_template()` 写入 `template_name` / `title_template`；`normalize_record()` 写入/补齐 `meta.template_id/template_name/title_template/document_title`，缺少 `document_title` 时自动推导；`create_record_from_template(..., document_title=None)`、`POST /api/records` 的 `document_title` 字段优先采用传入的最终标题；`summarize_record()` 返回 `title = document_title or 回退` 与 `template_name`。旧模板缺少字段时创建记录也会自动推导，不要求迁移磁盘数据。
- **原文档标题提取**（新增 `services/parsers/title_extract.py`，接入 `services/parsers/__init__.py`）：PDF 取元数据 Title 或前两页标题候选行；Word 取 core title、段落或首表顶部单元格；Excel 取首表前 8×6 顶部单元格；均经 `clean_title_text()` 清理书名号、序号、副本/(1) 后缀与末尾短括号说明，失败时回退清理后的文件名（去扩展名）。解析结果新增 `name`（原标题）、`template_name`、`title_template`。
- **模板工作室**（`template-studio.js`）：解析上传文件后自动填入 `template_name/title_template`；编辑栏新增“模板文档名称（template_name）”和“标题格式（可选，支持 `{name}`/`{template}`）”输入，保存时随模板写入；旧模板打开编辑时按规则推导默认值。
- **新建任务弹窗**（`dashboard.js`、`dashboard.css`）：选择模板/输入受检对象后实时计算 `suggestedTitle`，以只读 `.new-title-preview` 预览「报告标题」；不再提供重复的标题输入框与“重新生成”按钮；提交 `POST /api/records` 时 `document_title = suggestedTitle`。
- **记录编辑页**（`record-editor.js`）：报告标题就是页头大标题（`.editor-title-input`，绑定 `record.meta.document_title`），可直接就地修改；默认随「受检对象」`title_prefix` 输入按 `SA.composeTitle()` 自动更新，手动改过标题后 `titleManual=true` 并显示「标题恢复自动」；加载旧记录时若已存的自定义标题与规则结果不同则保留为手动标题。原「检查信息与签字」元信息卡已移除：受检对象、检查日期、记录状态、报告标题全部并入页头就地编辑，签字独立为始终可见的「签字确认」面板。
- **统一展示**：工作台列表、记录编辑页、手机端当前任务与缓存任务列表（`M.documentTitle(meta)`）、Word/PDF 导出（`presentation.py`）、整改分发包 HTML（`rectify_export.py`）标题均优先读取 `meta.document_title`，旧记录自动回退。
- **向后兼容**：所有新字段可选；旧模板加载/新建记录自动推导；旧记录无 `document_title/template_name` 时回退第 1 阶段标题逻辑，`template_name` 保持空串，不虚构模板信息；旧 JSON/XML 归档导入、手机回传、回执合并无需修改；Schema 版本仍为 `1.0`。

### 19.6 涉及文件清单与验证

| 类别 | 文件 |
|---|---|
| 后端 | `app.py`、`services/network.py`、`services/title_rules.py`（新）、`services/parsers/title_extract.py`（新）、`services/parsers/__init__.py`、`services/domain.py`、`services/presentation.py`、`services/docx_exporter.py`、`services/pdf_exporter.py`、`scripts/build_word_template.py`、`templates/check_record_template.docx`（重新生成）、`requirements.txt`（`psutil`） |
| PC 前端 | `static/js/utils.js`、`static/js/components/record-editor.js`、`static/js/components/nc-card.js`、`static/js/components/dashboard.js`、`static/js/components/template-studio.js`、`static/css/dashboard.css`、`static/css/mobile-entry.css` |
| 手机端 | `static/mobile/mobile-template.js`、`static/mobile/mobile-state.js`、`static/mobile/mobile-utils.js`、`static/mobile/mobile.css`、`static/mobile/sw.js`（`CACHE_NAME=v0.4.1`） |
| 文档/测试 | `tests/test_fixes_phase4_1.py`（新，8 项）、`ARCHITECTURE.md`、`templates/README.md`、`README.md` |

- **自动化复验**：`tests/test_fixes_phase4_1.py` 8 passed；`tests/test_ai_service.py` 29 passed / 2 skipped（因项目根目录样例 PDF 被移走，相关旧用例自动 skip）；全量 `pytest -q` 为 **49 passed, 35 skipped**，0 failed。旧测试中依赖样例 PDF 的用例同理 skip，不代表功能失败。
- **浏览器端到端复验**（临时数据目录与临时端口 8012/8452，真实 `data/` 未触碰，临时文件已清理）：
  - 新建任务：过程监督模板 + `精密加工一工序` → `精密加工一工序过程监督检查记录`；切到 `供方调查表` → `精密加工一工序 - 供方调查表`；改前缀为 `勤宇` → `勤宇 - 供方调查表`；人工改为 `勤宇供方调查表（2026年度复审）` 后再改前缀仍保留人工标题；保存后工作台列表、编辑页主标题、手机端任务标题一致显示人工标题；
  - 检查记录视图 NC 卡片无 `.nc-expand` / `.nc-details` 或整改评审控件，仅有事实/照片/AI/责任信息；【整改评审】标签与对比台正常；
  - 手机扫码弹窗列出真实探测网卡（WLAN 第一、虚拟 vEthernet/WSL 标注虚拟并靠后）与 HTTPS/HTTP 组合；切换到 HTTP 后链接、说明与二维码即时更新；
  - 手机 390×844 视口：顶栏 46px、底栏 46px、任务卡 61px、列表头部 47px，第 1/2 检查项完整可见，评分按钮 34px、判定按钮 42px，无控制台错误。
- **现场需人工确认**：真实手机安装 CA/扫码、不同 Windows 网卡命名下的首选结果、MS Word 打开新模板检查分页与表头显示效果；以及手机端旧 PWA 联网刷新后提示条关闭行为（本地 localhost 为安全上下文不会触发 SW 警告条，代码与样式已就位但未在视觉上触发）。

### 19.7 修复 1 增强：自动跟随当前网络 + 手动创建链接二维码（2026-12-23）

- **现场问题定位**：旧版 `data/mobile_host.txt` 中遗留的固定地址（如早已断开的异地组网 IP）被无条件置顶为默认候选，换 Wi-Fi / 热点后二维码仍指向不可达 IP；同时运行中的 HTTPS 证书只在启动时按当时网卡 SAN 生成，IP 变化后手机虽能扫出新链接却会遇到证书域名不匹配；弹窗打开后不会自动跟随网络变化，也不支持手动输入地址/端口生成二维码。
- **本次改动文件**：
  - 后端：`app.py`（`_normalize_manual_host()`；`mobile_link()` 过期固定地址忽略、`host/scheme/port` 手动创建、每 choice CA 地址、证书刷新触发、`no-store` 响应、新增 `is_manual / ignored_override / cert_warning / detected_at`；`create_app()` 初始化 `app.state.cert_dir / https_reload_event`）；
  - 证书与启动器：`services/https_cert.py`（`_CERT_LOCK`、`_atomic_write_bytes()`、`extra_dns`）；`services/server_runner.py`（`https_state`、`_launch_https()`、`_reload_https_if_needed()`、`siteaudit-cert-watch` 线程与退出清理）；
  - 前端：`static/js/api.js`（`getMobileLink(recordId, params)` 时间戳 + `cache:'no-store'`）；`static/js/components/record-editor.js`（状态卡、3 秒轮询/focus/online、`applyMobileData()`、手动面板与校验、恢复自动、`redetectMobile()`、清理监听）；`static/css/mobile-entry.css`（`.qr-net-card` 系列与手动面板样式）；
  - 文档/测试：`tests/test_fixes_phase4_1.py` 新增 2 项、`tests/test_https_cert.py` 新增 1 项、`README.md`、`ARCHITECTURE.md`。
- **自动化复验**：`python3 -m pytest -q` 全量 **51 passed, 36 skipped, 0 failed**（Windows 专属用例在 Linux 校验环境自动跳过；此前子集 `test_fixes_phase4_1.py + test_https_cert.py + test_mobile_sync.py` 为 13 passed / 5 skipped）。新增用例覆盖：过期 `mobile_host.txt` 被忽略且不再进入候选/默认链接、连续两次调用随网卡列表变化返回新 IP、手动 IP/HTTP/自定义端口、粘贴完整 URL 解析、手动主机名 HTTPS 写入 SAN DNS、手动 HTTPS IP 写入 SAN IP、非法主机/端口 422、HTTPS 关闭时手动 HTTPS 降级 HTTP、`extra_dns` 轮换复用 CA。
- **浏览器端到端复验**（Linux Playwright Chromium headless，临时数据目录/临时端口，真实 `data/` 未触碰）：种入旧 `mobile_host.txt=172.16.0.202` 后打开记录页“扫码用手机现场检查”，弹窗自动显示当前 WLAN `192.168.78.197` 并提示已忽略过期地址；用 `jsQR` 解码页面实际二维码，内容与展示的 HTTPS 链接完全一致；运行中把模拟网卡切换为新 WLAN `10.20.30.40`，约 **2.5~3.8 秒**内（3 秒轮询周期）链接、状态徽标、下拉选中项自动更新并重绘二维码（重新解码一致），提示“原地址 … 已不可用，已自动切换到 …”；手动关闭该提示后跨过自动轮询不会被重新弹出，同时运行中的 HTTPS 服务热重载证书、实际握手拿到的证书 SAN 已换成新 IP 且 `/api/health` 正常；下拉切到以太网 HTTP、手动填 `192.168.50.88 / HTTP / 8123` 均即时生成匹配的二维码；非法主机内联报错且不清空当前二维码；手动模式下点顶部“重新检测”恢复自动；关闭重开仍自动检测当前网络；经接口手动指定 HTTPS `192.168.77.66` 后运行中证书 SAN 立即包含该 IP。全程无页面异常，控制台仅有一次故意输入非法地址触发的 422 资源日志。
- **仍需真机确认**：Windows 实机切换 Wi-Fi / 热点后真实手机扫码连通性与系统对本地 CA 的信任状态；本机 `data/mobile_host.txt` 历史值不会被自动改写，如不再需要可手动清空。

### 19.8 通用检查表结构识别：分层元数据 + 统一计分单元（2026-01-02）

- **两类来源结构统一到一个模型**：
  - 供方调查表（Excel）：`技术部分/质量部分` 大部类 → `A./B./C./D.` 分类 → 每个问题独立评分；分类内序号 1、2、3 重复。
  - 过程监督检查记录（Word/PDF）：每个“大项”一行、一行内 1~5 个检查问题共享该行分值（`分值（0-5）`）。
  - 统一规则：**每个带独立评分的行 = 一个评分项 item（max_score）**；同一行拆出的多个问句是该评分项共享分值的 `sub_items`。分类标题不占评分项、不参与计分，只作为可选元数据挂在评分项上：`section`（大部类）、`category`（分类）、`group_path`（层级路径）、`source_no` / `source_label`（原表题号，如 `A1`）。
- **解析流程（`services/parsers/common.py`）**：
  1. `find_layout()`：优先标准表头（序号/分值/检查项目…）；失败则走 `_infer_survey_mapping()` 识别“分类标题 + 评分 + 简单描述/审核证据”这类无标准题目表头的调查表，自动推断题目列与序号列。
  2. `infer_default_max_score()`：从表头及顶部说明识别 `0-4`、`满分5分`、`每项4分`、`5分制` 等默认满分；Excel 同时读取字体加粗/填充/大字号作为分类标题的辅助信号。
  3. `detect_row_heading()`：分类标题识别——强文本信号（`…部分/篇/章`、`A.…`、`一、…`）优先，样式信号只用于无编号短标题；表头/说明/问句不会被误判为分类。
  4. `rows_to_items()`：先分类、再评分项、最后续行合并；分层模式下分类内重复序号统一重排为全表 1..N（保留 `source_no/source_label`），扁平标准表保持原有编号与缺号提示，完全兼容旧模板。多个工作表/Word 表格序号冲突时 `renumber_items_if_needed()` 统一重排。
- **数据贯穿**：`normalize_template()`、`normalize_record()`、`create_record_from_template()` 原样保留上述可选字段（旧模板/旧记录缺失则不输出）；`presentation.py` 的导出上下文同步提供。模板编辑器（`template-studio.js`）与检查记录页（`record-editor.js`）按 `section/category` 变化插入分组标题条，并在检查项标题显示“原题号”；手机 PWA 与离线任务页在检查项副标题显示分类路径。模板编辑器保存时完整回传元数据。
- **回归测试**：`tests/test_structured_templates.py` 覆盖图 1 型 Excel（6 个独立评分项、A1/A2/B1/B2/A1/A2 原题号、技术部分/质量部分分组、默认 4 分）、图 2 型 Word（3 个评分项、分值 5/5/10、子问题 3/2/2）、模板保存与记录创建/再保存的元数据往返。
