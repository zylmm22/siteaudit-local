 # 🏭 SiteAudit Local

  **零中心服务器 · 全离线闭环 · 本地 AI 赋能的生产现场过程监督检查与整改闭环系统。**

  ![Python](https://img.shields.io/badge/Python-3.11%20%7C%203.12-3776AB?logo=python&logoColor=white)
  ![FastAPI](https://img.shields.io/badge/Backend-FastAPI%20%2B%20Uvicorn-009688?logo=fastapi&logoColor=white)
  ![Frontend](https://img.shields.io/badge/Frontend-Vue%203%20%28No%20Node.js%29-4FC08D?logo=vuedotjs&logoColor=white)
  ![Offline](https://img.shields.io/badge/Mode-100%25%20Offline--First-orange)
  ![Local AI](https://img.shields.io/badge/Local%20AI-RapidOCR%20%2B%20Ollama-blueviolet)
  ![Platform](https://img.shields.io/badge/OS-Windows%2011-0078D6?logo=windows11&logoColor=white)

  [核心特性](#-核心特性) • [业务闭环](#-全流程业务闭环) • [快速开始](#-快速开始windows-11) • [手机离线采集](#-手机离线-pwa-指南) • [数据目录](#-数据存放与备份) • [常见问题](#-常见问题-faq)

  </div>

  ---

  **SiteAudit Local** 是一款专为制造现场、质量审核（如过程监督检查、6S 巡检、IATF 体系审核）打造的纯本地化工具。无需部署云端服务器，也无需 Node.js 编译环境，双击即可运行，打通从 **模板解析 → 手机断网采集 → 本地 AI 辅助 → 单文件整改分发 → 对比评审归档** 的完整闭环。

  > [!TIP]
  > 💡 **建议补充项目截图**：在仓库新建 `docs/images/` 目录并放入 PC 主控台、手机端 PWA、AI 识别及 Word 归档对比截图后，可在此处取消注释展示效果。
  > <!-- ![PC主控台与对比评审](docs/images/showcase.png) -->

  ---

  ## ✨ 核心特性

  - **🔒 纯本地零外网依赖**
    - 后端基于 Python + FastAPI；PC 端与手机端采用原生 HTML5 + 本地 Vue 3（**无需 Node.js / Vite / 外网 CDN**）。
    - 照片、签名与业务记录 100% 留存本地 `data/` 目录与终端浏览器，不向任何云端发送数据。
  - **📱 手机端离线 PWA + 双通道回传**
    - 内置本地根 CA 自动签发局域网 HTTPS 证书，支持每 3 秒自动探测网卡切换二维码，兼容**蒲公英等异地组网**。
    - 手机扫码缓存后可开启**飞行模式**进行现场检查、连续拍照、语音输入 NC 与手写签名（IndexedDB 自动持久化）；支持恢复网络直传或纯离线导出 ZIP 回传。
    - **远程离线任务文件**：在 PC 端「用手机现场检查 → 离线任务文件」可导出单个自包含 HTML，通过微信发给不在电脑身边的检查员；对方手机浏览器打开即可离线检查，导出 `GCJL-xxxx_offline_return.json` 发回后，在 PC 工作台「导入手机数据包」一键合并。
  - **🤖 完全断网的本地 AI 识图**
    - **RapidOCR**：开箱即用的证件/计量标签/仪表效期与温湿度解析，支持过期一键转不符合（NC）。
    - **本机 Ollama 视觉模型**：支持 `qwen3-vl:8b` / `qwen2.5vl:7b` 等纯回环推理，提供 6S 隐患描述、纸质/手写记录转录、只读参考区一键采纳与逐张串行批量识别。
    - **引擎状态与设置**收在左侧栏「本地 AI 识图」卡片；单张识图在各检查项/NC 卡片的照片区，批量识别按钮只在有照片待分析时出现在「检查项目」标题栏，不占用检查记录页面头部。
  - **🔁 仿 IATF CARA 免安装单文件整改闭环**
    - 一键生成 **100% 自包含的单文件 HTML 整改包**，通过微信/邮件发给责任部门，对方双击即可断网填报、压缩上传整改后照片与手写签名。
    - 支持多部门回执（JSON/XML）智能合并（不覆盖其他部门及主表评分）、PC 端整改前后照片同步放大对比评审（通过/驳回重改）。
  - **📄 智能标题与高保真 Word / PDF 归档**
    - 支持解析 `.pdf` / `.docx` / `.xlsx` 检查表（自动处理跨页续行合并）；支持提取原文档名称并按模板规则自动生成报告标题；记录页头的标题可直接修改，修改受检对象名称时自动跟随，自定义后可一键恢复自动。
    - 导出 A4 横向原表与《NC 及整改闭环追踪表》（自适应行高、5.8×5.0cm 等比嵌入整改前后并排对比图及电子签名）；优先调用本机 Word 套打转 PDF，无 Word 时自动启用内置排版引擎。

  ---

  ## 🔄 全流程业务闭环

  ```mermaid
  flowchart LR
      A[📄 检查表模板解析<br/>PDF / Word / Excel] --> B[📋 新建检查任务<br/>可继承上期未关闭 NC]
      B --> C{现场检查采集}
      C -->|PC 端| D[逐项判定 / 拍照 / 签名]
      C -->|手机端 PWA| E[扫码缓存 → 断网采集<br/>在线回传或 ZIP 导入]
      D & E --> F[🤖 本地 AI 辅助<br/>OCR 效期核验 / 6S 描述]
      F --> G[📦 生成单文件整改 HTML<br/>仅含待评审/驳回 NC]
      G --> H[🛠️ 责任部门离线填报<br/>整改措施 + 对比图 + 签名]
      H --> I[📥 多部门回执智能合并<br/>JSON / XML 混合导入]
      I --> J{PC 端照片对比评审}
      J -->|驳回重改| G
      J -->|全部关闭| K[🏁 任务闭环归档<br/>导出含对比图 Word / PDF]
  ```

  ---

  ## 🚀 快速开始（Windows 11）

  ### 1. 环境准备

  - **操作系统**：Windows 11（64 位）
  - **Python**：**3.11 或 3.12**（[官方下载](https://www.python.org/downloads/windows/)，安装时务必勾选 **Add python.exe to PATH**）
  - **浏览器**：Microsoft Edge 或 Chrome（手机端使用系统相机 + Chrome / Edge / Safari）
  - **可选组件**：
    - **Microsoft Word**：已激活时 PDF 直接通过 Word 套打转换；未安装会自动回退至内置排版引擎。
    - **本地 AI（Ollama）**：安装 [Ollama for Windows](https://ollama.com/download/windows) 并拉取视觉模型（RTX 4060 8GB 推荐 `ollama pull qwen3-vl:8b`，备选 `qwen2.5vl:7b` 或轻量 `qwen2.5vl:3b`）。*不安装 Ollama 时，RapidOCR 核验与系统核心功能仍完全可用。*

  ### 2. 一键启动（推荐）

  1. 确认 Python 环境可用：在 PowerShell 中执行 `py -3 --version`。
  2. 双击项目根目录的 **`start.bat`**。脚本将自动创建 `.venv`、安装依赖（首次联网约 1–3 分钟）、生成 Word 模板与 PWA 图标并启动服务：
     - **PC 主控台（HTTP）**：<http://127.0.0.1:8000>（自动打开浏览器）
     - **手机离线 PWA（HTTPS）**：`https://<本机局域网IP>:8443/mobile/`（首次自动在 `data/certs/` 生成本地根 CA 与服务器证书）
  3. 首次弹出 Windows 防火墙提示时，请勾选 **专用网络** 并允许访问。
  4. 保持命令行窗口运行，按 `Ctrl+C` 停止服务。

  > [!NOTE]
  > **完全断网机器部署**：先在联网电脑执行 `pip download -r requirements.txt -d wheels`，将 `wheels` 文件夹拷贝至目标机器后执行：
  > ```powershell
  > .\.venv\Scripts\python.exe -m pip install --no-index --find-links wheels -r requirements.txt
  > ```

  ### 3. 手动启动与进阶参数

  <details>
  <summary>点击展开：手动虚拟环境安装、CLI 启动参数、环境变量与自动化测试</summary>

  #### 手动启动

  ```powershell
  cd SiteAudit-Local   # 进入项目根目录
  py -3 -m venv .venv
  .\.venv\Scripts\python.exe -m pip install -r requirements.txt
  .\.venv\Scripts\python.exe app.py
  ```

  `app.py` 等价于 `scripts\run_server.py`，常用运行参数：

  ```powershell
  # 仅启动 HTTP（不使用手机离线 PWA 时）
  .\.venv\Scripts\python.exe scripts\run_server.py --no-https
  
  # 自定义端口
  .\.venv\Scripts\python.exe scripts\run_server.py --http-port 8000 --https-port 8443
  
  # 不自动打开浏览器
  .\.venv\Scripts\python.exe scripts\run_server.py --no-browser
  
  # 仅限本机回环访问（禁用局域网）
  set SITE_AUDIT_HOST=127.0.0.1
  ```

  #### 环境变量与接口文档

  - **通用配置**：`SITE_AUDIT_PORT`（默认 `8000`）、`SITE_AUDIT_HTTPS_PORT`（默认 `8443`）、`SITE_AUDIT_HTTPS=0`（关闭 HTTPS）、`SITE_AUDIT_HOST`、`SITE_AUDIT_DATA_DIR`、`SITE_AUDIT_MOBILE_HOST`、`SITE_AUDIT_TOKEN`
  - **局域网访问令牌**：非回环设备访问记录、媒体与写接口时必须携带令牌；未设置 `SITE_AUDIT_TOKEN` 时首次启动自动生成到 `data/auth_token.txt`，PC 端生成的手机二维码会自动附带令牌。该令牌只保护局域网访问，不是账号或角色权限系统，请勿把服务暴露到公网。
  - **AI 默认值**：`SITE_AUDIT_OLLAMA_URL`（仅允许回环地址）、`SITE_AUDIT_VISION_MODEL`（日常推荐直接在 PC 端“AI 设置”中调整）
  - **API 文档**：<http://127.0.0.1:8000/api/docs>（AI 相关接口：`/api/ai/status`、`/api/ai/settings`、`/api/ai/analyze`）

  #### 运行自动化测试与质量门禁

  ```powershell
  # 运行时仍不需要 Node；以下仅开发/测试使用
  .\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
  .\.venv\Scripts\python.exe -m ruff check app.py config.py services scripts tests
  .\.venv\Scripts\python.exe -m pytest -q --junitxml=pytest-results.xml
  .\.venv\Scripts\python.exe scripts\check_test_results.py pytest-results.xml --min-passed 97 --max-skipped 50

  # 前端 lint / 语法检查 / 纯 JS 回归（ESLint 为 devDependency，不影响离线运行）
  npm ci
  npm run verify
  ```

  - `requirements.txt` 已精确锁定直接依赖，`requirements.lock.txt` 锁定完整传递环境；`npm ci` 使用 `package-lock.json`。
  - CI 配置见 `.github/workflows/ci.yml`：Ruff、pytest、通过/跳过基线门禁、ESLint、JS 语法检查与 Node 回归。
  - 覆盖 P0/P1/P2 回归测试、离线 Mock、真实 RapidOCR 集成测试、整改闭环与导出。若根目录样例 PDF 缺失，依赖样例的旧解析用例会自动 skip；`check_test_results.py` 会防止通过数下降或 skip 静默增加。

  > 共享前端核心规则位于 `static/js/audit-core.js`（PC / 手机 PWA / 离线单文件共用），`record-editor.js` 的 AI 与手机联动逻辑拆分为 `record-editor-ai.js` / `record-editor-mobile.js` 两个方法混入。

  </details>

  ---

  ## 📱 手机离线 PWA 指南

  > [!IMPORTANT]
  > 手机浏览器仅对**受信任的 HTTPS** 启用 Service Worker 离线缓存。首次使用需在手机安装并信任一次本地 CA 证书，之后即可完全断网打开页面并采集数据。

  1. **同一局域网**：确保手机与 PC 连接同一 Wi-Fi 或笔记本移动热点（请勿开启 AP/访客隔离）。
  2. **安装并信任 CA 证书**（仅需一次）：在 PC 任务页点击 **扫码用手机现场检查** → **下载本地 CA 证书**（或手机访问 `http://<PC局域网IP>:8000/api/mobile/ca.crt`）。
  3. **扫码缓存与断网作业**：用系统相机扫码进入 `https://<PC局域网IP>:8443/mobile/?task=...`，确认顶部紧凑栏显示任务进度且无未缓存提示后，即可开启飞行模式进行现场检查、连续拍照、语音转文字与全屏签字。
  4. **双通道回传**：恢复网络点击 **回传到 PC**；或纯离线导出 `GCJL-xxxx_mobile.zip`，传回 PC 后点击 **导入手机数据包**。
  5. **不在电脑身边的检查员（离线任务文件）**：PC 任务页点击 **扫码用手机现场检查** → 切换到 **离线任务文件** → **导出离线检查任务 (.html)**，把生成的 `GCJL-xxxx_离线检查任务.html` 通过微信发给检查员。对方无需联网、无需扫码或安装证书，用手机浏览器打开后即可判定、打分、填写 NC、拍照与手写签名；完成后点击 **完成 / 导出** 生成 `GCJL-xxxx_offline_return.json` 发回，PC 工作台点击 **导入手机数据包** 选择该 JSON 即可合并到原记录（新增照片自动压缩内嵌，整改评审等 PC 数据不会被覆盖）。
  6. **多位审核员不在同一热点**：在扫码弹窗展开「审核员不在同一 Wi-Fi？生成 Wi-Fi 连接二维码」，填写或使用自动识别的当前 Wi-Fi 名称与密码生成 Wi-Fi 二维码；审核员用手机系统相机先扫它加入同一 Wi-Fi / 热点，再扫任务二维码即可（微信扫一扫可能不支持自动连 Wi-Fi）。若审核员远在异地，请直接使用第 5 步的离线任务文件。服务必须通过 `start.bat` 或 `uvicorn app:app --host 0.0.0.0` 启动，仅监听 `127.0.0.1` 时手机无法连接。

  <details>
  <summary>点击展开：Android / iOS 证书信任步骤、动态 IP 切换与异地组网（蒲公英）配置</summary>

  #### 1. 手机端信任 CA 证书路径

  - **Android（Chrome / Edge）**：下载 `siteaudit-local-ca.crt` → 系统设置 → 安全 / 加密与凭据 → 安装证书 → **CA 证书** → 选中文件安装（不同品牌可在设置内搜索“CA 证书”）。
  - **iPhone（Safari）**：使用 Safari 打开 CA 下载链接 → 允许下载描述文件 → 设置 → 已下载描述文件 → 安装 → 设置 → 通用 → 关于本机 → **证书信任设置** → 开启对 **SiteAudit Local Root CA** 的完全信任。

  #### 2. 局域网 IP 变化与自定义链接

  - **自动热更新**：更换 Wi-Fi 后，PC 扫码弹窗每 3 秒自动重新探测网络并更新二维码，运行中的 HTTPS 服务也会自动热加载新 IP 证书（CA 证书不变，手机无需重新安装）。
  - **手动指定地址**：点击弹窗中的 **手动创建链接 / 指定 IP**，支持临时指定 IP / 主机名、协议与端口生成二维码（仅本次生效，不写死配置）；若旧版 `data/mobile_host.txt` 或 `SITE_AUDIT_MOBILE_HOST` 指向已失效的 IP，系统会自动忽略。

  #### 3. 异地使用（蒲公英等异地组网）

  当电脑在公司、手机在外地时，可让两端登录同一蒲公英组网账号：
  1. 打开 PC 扫码弹窗，在“切换检测到的网络地址”下拉框中选择标有“虚拟网卡”的虚拟 IP（如 `172.16.0.202`），或写入 `data/mobile_host.txt`（仅在线时生效，断开后自动回退）。
  2. 手机连接蒲公英后扫码或访问 `https://<虚拟IP>:8443/mobile/?task=...`；若未装 CA 请先访问 `http://<虚拟IP>:8000/api/mobile/ca.crt`。
  3. 连通性排查：手机先访问 `http://<虚拟IP>:8000/api/health`，若不通请检查 Windows 防火墙是否放行 Python 的 TCP `8000`/`8443`（专用/公用网络）。

  </details>

  ---

  ## 🛠️ 功能模块与使用概览

  ### 1. 模板解析与 PC 现场检查
  项目 `data/templates/` 已内置 **《工序/部门过程监督检查记录（样例）》**（20 项 / 42 子问题 / 100 分），开箱即用；也支持上传自己的 `.pdf`（带表格线且文字可选）、`.docx`、`.xlsx/.xlsm` 进行可视化校验后保存为模板。
  - 新建任务生成 `GCJL-年份-流水号`，可导入上期归档提取未关闭 NC 进行复查并一键【确认落实并关闭】。
  - 子项判定“不符合”自动联动生成 `NC-年份-流水号-序号` 卡片并实时扣分计算。

  ### 2. 免安装单文件整改闭环（仿 IATF CARA）
  1. **分发**：在 PC 记录页点击 **【生成整改分发包】**，导出单个 `整改任务_GCJL-YYYY-NNN.html`（仅打包待评审及被驳回 NC，附带压缩后的整改前照片与驳回意见）。
  2. **填报**：责任部门双击 HTML 文件在 Edge/Chrome 离线打开，按部门/状态筛选，填写措施、上传多张整改后照片（Canvas 自动压缩至最长边 1200px）并手写电子签名（`localStorage` 实时暂存），完成后导出 `.json` 或 `.xml` 回执。
  3. **智能合并**：PC 端点击 **【导入整改回执】** 一次多选不同部门的回执，系统按 `nc_id` 精确更新整改四字段，不覆盖空白条目、其他部门数据或主表评分。
  4. **对比评审与归档**：切至 **【整改评审】** 并排比对整改前后照片（支持点击同步放大），点击【接受并关闭】或【驳回重改】。全部关闭后可标记主任务为 `closed` 并导出最终带对比图的 Word / PDF。

  ---

  ## 📁 数据存放与备份

  | 路径                                   | 用途说明                                                     |
  | :------------------------------------- | :----------------------------------------------------------- |
  | `data/templates/*.json`                | 可复用检查表模板（含内置样例模板）                           |
  | `data/records/<record_id>.json`        | 检查记录主存档（图片存相对路径；`meta.signers[role]` 按签字人保存 `{id, name, image}`，`meta.signatures` / `meta.signature_images` 为兼容旧读取方自动派生的镜像） |
  | `data/images/<record_id>/`             | PC 现场照片、手机回传 JPEG 及整改后照片统一归档目录          |
  | `data/exports/<record_id>/`            | Word / PDF 导出缓存（可随时清理）                            |
  | `data/certs/`                          | 本地根 CA 与服务器证书（**请勿外泄私钥**）                   |
  | `data/auth_token.txt`                  | 自动生成的局域网共享访问令牌（**请勿外泄**；可用 `SITE_AUDIT_TOKEN` 覆盖） |
  | `data/ai_settings.json`                | 本地 AI 设置（Ollama 地址、视觉模型、临期天数、超时与 Prompt） |
  | `templates/check_record_template.docx` | Word 套打模板（可自定义占位符，由 `scripts/build_word_template.py` 生成） |
  | `templates/rectify_template.html`      | 单文件整改 HTML 源模板（内联 CSS + 原生 JS）                 |
  | 手机 IndexedDB `siteaudit_mobile`      | 手机本地暂存的任务、照片 Blob 与签名（回传前请勿清除站点数据） |

  > **备份与迁移**：停止服务后直接备份整个 `data/` 目录即可。迁移至新电脑时拷贝项目文件夹（不含 `.venv`），重新运行 `start.bat` 并还原 `data/`（首次启动会自动重签新 IP 的服务器证书）。

  ---

  ## ❓ 常见问题 (FAQ)

  <details>
  <summary>💻 部署、端口与文档导出问题</summary>

  | 现象                                     | 处理方法                                                     |
  | :--------------------------------------- | :----------------------------------------------------------- |
  | 双击 `start.bat` 提示未找到 Python 3.11+ | 安装 Python 3.11 / 3.12 并确保安装时勾选了 `Add python.exe to PATH`。 |
  | 首次安装依赖失败                         | 检查网络连接或配置 pip 国内镜像；内网电脑请使用前文的 `wheels` 离线安装方案。 |
  | `8000` / `8443` 端口被占用               | 关闭占用进程，或通过 `--http-port` / `--https-port` 参数及环境变量修改端口。 |
  | 导出 PDF 提示“使用了内置排版引擎”        | 本机未安装/未激活 Microsoft Word 或 COM 调用异常，系统已自动降级排版，不影响正常导出。 |
  | 上传 PDF 提示未识别到表格                | 仅支持带实体表格线、可选中文字的 PDF；旧版 `.doc` / `.xls` 请先另存为 `.docx` / `.xlsx`。 |
  | 想重置全部测试数据                       | 停止服务后清空 `data/records/`、`data/images/`、`data/exports/`；保留模板请勿删 `data/templates/`。删除 `data/certs/` 后下次启动会自动重建 CA（手机需重新信任）。 |

  </details>

  <details>
  <summary>📱 手机离线 PWA 与回传问题</summary>

  | 现象                               | 处理方法                                                     |
  | :--------------------------------- | :----------------------------------------------------------- |
  | 手机扫码打不开页面                 | 确认手机与 PC 在同一非隔离 Wi-Fi/热点；检查 Windows 防火墙已放行专用网络；确认 PC 命令行仍在运行且二维码 IP 有效。 |
  | 顶部提示“未缓存 / 离线缓存未就绪”  | 手机尚未信任自签名 HTTPS 证书。按上文下载并安装/信任 CA 证书后，重启浏览器重新扫码即可启用 Service Worker。 |
  | 未信任证书或用 HTTP 打开能检查吗？ | IndexedDB 仍会实时保存数据，但离线后**切勿刷新或关闭页面**；建议尽快改用 HTTPS 并信任 CA。 |
  | 无法连回 PC 在线回传               | 确认已关闭飞行模式并连回同一网络；或直接使用“通道 B”导出 ZIP，传到 PC 后在工作台导入。 |
  | 拍照后无缩略图                     | 部分设备 HEIC 格式无法通过 Canvas 压缩解码，请在系统相机设置中切换为标准 JPG 兼容性格式，或直接使用浏览器拍照。 |

  </details>

  <details>
  <summary>🤖 本地 AI（RapidOCR / Ollama）问题</summary>

  | 现象                                   | 处理方法                                                     |
  | :------------------------------------- | :----------------------------------------------------------- |
  | AI 栏提示 `Ollama 未连接` 或无视觉模型 | 启动本机 Ollama（`ollama serve`），执行 `ollama pull qwen3-vl:8b`（或 `qwen2.5vl:7b`），并在“AI 设置”中核对地址（如 `http://localhost:11500`）后刷新。 |
  | 提示 `RapidOCR 未就绪`                 | 依赖未正确安装进 `.venv`，运行 `.\.venv\Scripts\python.exe -m pip install -r requirements.txt` 后重启，可查看 `/api/ai/status` 中的 `rapidocr_error`。 |
  | 视觉识别超时或显存不足                 | 首次加载模型较慢，可先执行 `ollama run qwen3-vl:8b` 预热并在设置中调大“单张识别超时”；显存紧张请关闭其他 GPU 程序或切换 `qwen2.5vl:3b`（批量识别本身采用逐张串行保护显存）。 |

  </details>

  <details>
  <summary>🔁 单文件整改 HTML 与回执合并问题</summary>

  | 现象                               | 处理方法                                                     |
  | :--------------------------------- | :----------------------------------------------------------- |
  | 同事电脑打不开整改 HTML 或样式丢失 | 确认发送的是完整的单个 `整改任务_xxx.html`，且**不要使用微信/钉钉内置预览模式**，需另存为本地文件后用 Edge/Chrome 双击打开。 |
  | 整改填报刷新后丢失                 | 草稿保存在当前电脑当前浏览器的 `localStorage`（按报告编号隔离），换浏览器、无痕模式或清理缓存会丢失，请及时导出回执；若提示暂存空间不足请删减部分照片后导出。 |
  | 导入回执提示部分跳过或失败         | 查看顶部的“整改回执导入报告”：空白条目或未知 `nc_id` 会自动跳过；报告编号不匹配、格式损坏的文件会被拦截，其余有效文件正常合并。 |
  | 导入后其他部门整改数据会被覆盖吗？ | 不会。系统仅按 `nc_id` 更新非空白条目的 `rectification` 四字段（用于接收回执或驳回重改后的二次提交），不影响其他 NC 与评审结论。 |

  </details>

  ---

  ## 📚 详细文档与项目历程

  ### 专项指南与维护手册
  - 📖 **[架构设计与最终维护手册](ARCHITECTURE.md)**：系统总体设计、AI 接口（第 16 节）、回执格式与合并规则（第 17 节）
  - 📱 **[手机端断网实测指南](MOBILE_OFFLINE_TEST.md)**：完整的飞行模式采集、签名与双通道回传验证流程
  - 🤖 **[本地 AI 断网实测指南](AI_OFFLINE_TEST.md)**：Windows 11 Ollama 安装、模型拉取与纯断网三图实测步骤
  - ✅ **[全流程联调验收清单](FINAL_E2E_CHECKLIST.md)**：第 1~4 阶段端到端联调检查表

  ### 阶段演进记录
  | 阶段         | 核心交付内容                                                 | 主要实现模块                                                 |
  | :----------- | :----------------------------------------------------------- | :----------------------------------------------------------- |
  | **Phase 1**  | 检查表模板解析、PC 现场检查/NC 联动、Word/PDF 导出、JSON/XML 归档与上期复查 | 核心服务与基础前端                                           |
  | **Phase 2**  | 手机离线 PWA、局域网 HTTPS 证书签发、断网 IndexedDB 采集与双通道回传 | `static/mobile/`、`services/mobile_sync.py`、`services/https_cert.py` |
  | **Phase 3**  | 完全断网本地 AI（RapidOCR 效期核验 + Ollama 视觉模型隐患描述/手写转录） | `services/ai_service.py`、`services/ai_routes.py`、`static/js/ai-shared.js` |
  | **Phase 4**  | 仿 IATF CARA 单文件整改 HTML、多部门回执智能合并、照片对比评审与闭环归档 | `services/rectify_export.py`、`services/receipts.py`、`templates/rectify_template.html` |
  | **Fix Pack** | 动态网卡/端口扫码切换、Word 自适应行高与 5.8×5.0cm 等比配图、智能标题编辑（`meta.document_title`） | `tests/test_fixes_phase4_1.py` 等专项回归优化                |
