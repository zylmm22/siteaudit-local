# SiteAudit Local

**生产现场过程监督检查与整改闭环系统 · 第 1~4 阶段（收官）**

完全本地离线运行、零中心服务器。第 1 阶段打通“检查表模板解析 → 现场逐项检查/拍照/签字 → 不符合项（NC）卡片 → 原表 Word/PDF 导出 → JSON/XML 归档 → 下期遗留 NC 复查”；**第 2 阶段新增手机离线 PWA、局域网 HTTPS 扫码下发、手机断网采集与双通道回传**；**第 3 阶段新增完全断网可用的本地 AI 审核辅助引擎：RapidOCR 证件/计量标签/仪表效期核验、本机 Ollama 视觉模型 6S 隐患描述、纸质/手写记录转录，以及只读参考区、一键采纳、过期一键转不符合与逐张串行批量识别**；**第 4 阶段（收官）新增仿 IATF CARA 免安装单文件整改网页、多部门整改回执智能合并、PC 端整改前后照片对比评审闭环、上期遗留快速核对关闭，以及含整改前后并排对比图与电子签名的最终 Word/PDF 归档**。**修复包**进一步加入动态网卡/协议/自定义端口扫码切换、Word/PDF 附件自适应行高与 5.8×5.0cm 等比照片适配、更紧凑的手机端界面、精简后的 NC 卡片、以及可提取原文档名称并手动编辑最终标题的智能标题规则（`meta.document_title`）。

- 技术栈：Python 3.11+ / FastAPI + Uvicorn；PC 端与手机端均为原生 HTML5 + 本地 Vue 3（**无需 Node.js / Vite / 外网 CDN**）；本地 AI 使用 `rapidocr-onnxruntime` 与本机 Ollama HTTP（纯回环访问，不调用任何云端 API）；整改端为服务端注入数据的 100% 自包含单文件原生 HTML/CSS/JS
- 数据存储：PC `data/` 下 JSON 与图片；手机 IndexedDB + 本地缓存；整改草稿保存在填报电脑浏览器 localStorage；AI 仅在本机推理，照片与记录不出机
- 详细架构与最终维护手册见 [ARCHITECTURE.md](ARCHITECTURE.md)，手机断网实测步骤见 [MOBILE_OFFLINE_TEST.md](MOBILE_OFFLINE_TEST.md)，本地 Ollama 准备与 AI 断网实测步骤见 [AI_OFFLINE_TEST.md](AI_OFFLINE_TEST.md)，第 1~4 阶段全流程联调清单见 [FINAL_E2E_CHECKLIST.md](FINAL_E2E_CHECKLIST.md)

---

## 1. Windows 11 快速开始

### 环境要求

- Windows 11（64 位）
- Python **3.11 或 3.12**（安装时勾选 **Add python.exe to PATH**）
  - 下载：<https://www.python.org/downloads/windows/>
- 浏览器：Microsoft Edge（系统自带）或 Chrome；手机端使用系统相机 + Chrome / Edge / Safari
- 可选：Microsoft Word（已安装并激活时 PDF 直接由 Word 套打转换；没有 Word 也会自动使用内置排版引擎）
- 可选（第 3 阶段 AI）：本机安装 [Ollama for Windows](https://ollama.com/download/windows) 并拉取一个多模态模型（RTX 4060 8GB 推荐 `ollama pull qwen3-vl:8b`，备选 `ollama pull qwen2.5vl:7b` / 轻量 `ollama pull qwen2.5vl:3b`）。不安装 Ollama 时 RapidOCR 证件核验与快速转录仍可用，其余功能不受影响；详见 [AI_OFFLINE_TEST.md](AI_OFFLINE_TEST.md)
- 首次安装依赖需要联网；安装完成后日常使用可完全断网

### 一键启动（推荐）

1. 确认已安装 Python：PowerShell 输入 `py -3 --version`。
2. 双击项目根目录的 **`start.bat`**。脚本会自动创建 `.venv`、安装依赖（首次约 1–3 分钟）、生成 Word 模板与 PWA 图标，然后启动：
   - **PC 主控台（HTTP）**：<http://127.0.0.1:8000>，浏览器自动打开；
   - **手机离线 PWA（HTTPS）**：`https://<本机局域网IP>:8443/mobile/`，首次自动在 `data/certs/` 生成 SiteAudit 本地根 CA 与服务器证书。
3. 首次启动 Windows 防火墙弹窗时，勾选 **专用网络** 并允许访问（手机需要通过局域网连接 8000/8443 端口）。
4. 保持黑色命令行窗口开启；按 `Ctrl+C` 停止。再次启动仍双击 `start.bat`。

> 首次运行需要联网安装依赖。若现场电脑长期断网，可先在联网电脑执行 `pip download -r requirements.txt -d wheels`，把 `wheels` 文件夹拷贝过去，再用 `.venv\Scripts\python.exe -m pip install --no-index --find-links wheels -r requirements.txt` 离线安装。

### 手动启动（排查问题时）

```powershell
cd D:\小工具\检查
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe app.py
```

等价于 `scripts\run_server.py`，默认同时启动 HTTP 8000 与 HTTPS 8443。常用参数：

```powershell
# 只启动 HTTP（不需要手机离线 PWA 时）
.\.venv\Scripts\python.exe scripts\run_server.py --no-https
# 修改端口
.\.venv\Scripts\python.exe scripts\run_server.py --http-port 8000 --https-port 8443
# 不自动打开浏览器
.\.venv\Scripts\python.exe scripts\run_server.py --no-browser
# 仅本机访问（禁用局域网）
set SITE_AUDIT_HOST=127.0.0.1
```

环境变量：`SITE_AUDIT_PORT`（HTTP，默认 8000）、`SITE_AUDIT_HTTPS_PORT`（默认 8443）、`SITE_AUDIT_HTTPS=0` 关闭 HTTPS、`SITE_AUDIT_HOST`、`SITE_AUDIT_DATA_DIR`；AI 首次默认值可用 `SITE_AUDIT_OLLAMA_URL`（仅允许回环地址）、`SITE_AUDIT_VISION_MODEL` 覆盖，日常修改请在 PC 端“AI 设置”中进行。接口文档：<http://127.0.0.1:8000/api/docs>（AI 接口见 `/api/ai/status`、`/api/ai/settings`、`/api/ai/analyze`）。

### 运行自动化测试（可选）

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest -q
```

覆盖第 1~4 阶段及修复包：第 1 阶段的解析/编号/NC 联动/XML/Word/PDF/API 测试，第 2 阶段的手机任务下发、ZIP/表单回传、签名迁移、上期复查照片、自签名证书与 HTTPS 测试，第 3 阶段的 AI 模式推荐、效期/温湿度解析、图像预处理、AI 设置与 `/api/ai/*` 全链路、并发串行锁、真实 RapidOCR 集成测试（`tests/test_ai_service.py`，全部离线，不需要真实 Ollama 服务），第 4 阶段的单文件整改 HTML 自包含/转义/过滤、回执 JSON/XML 解析与多回执智能合并、评审闭环、对比图 Word/PDF 归档测试（`tests/test_rectify.py`），以及修复包专项回归 `tests/test_fixes_phase4_1.py`（8 项：动态网卡/链接切换、Word 行高与照片适配、标题规则与旧记录兼容）。若项目根目录的样例 PDF 被移走，依赖该样例的旧解析用例会自动 skip（并非失败），其余测试可独立运行。

---

## 2. 手机离线 PWA：首次准备（只需一次）

> 手机浏览器只对受信任的 HTTPS 页面启用 Service Worker（离线缓存）。自签名证书需要先在手机上信任一次，之后页面资源才能被缓存供断网使用。

1. **连接同一网络**：让手机连接 PC 所在的 Wi-Fi，或打开笔记本的“移动热点”让手机连接（PC 与手机必须在同一局域网，不能使用访客隔离热点）。
2. **下载并信任本地 CA 证书**（推荐先做，再扫码）：
   - 在 PC 主控台打开任一检查记录 → 点击 **扫码用手机现场检查** → 点击弹窗中的 **下载本地 CA 证书（手机安装用）**（或手机浏览器访问 `http://<PC局域网IP>:8000/api/mobile/ca.crt`）。
   - **Android（Chrome / Edge）**：下载 `siteaudit-local-ca.crt` → 设置 → 安全 / 加密与凭据 → 安装证书 → CA 证书 → 选择刚下载的文件。不同品牌路径略有差异，可在设置中搜索“CA 证书”。
   - **iPhone（Safari）**：Safari 打开上述链接 → 允许下载描述文件 → 设置 → 已下载描述文件 → 安装 → 设置 → 通用 → 关于本机 → 证书信任设置 → 对 **SiteAudit Local Root CA** 开启完全信任。
   - 仅临时体验也可在首次打开 HTTPS 时选择“高级 → 继续前往”；但未信任证书时浏览器会阻止 Service Worker，顶部会显示“未缓存/离线页面缓存未就绪”，断网后可能无法重新打开页面（IndexedDB 中的数据仍在）。
3. **扫码打开**：用手机系统相机扫描 PC 弹窗中的二维码，浏览器会打开 `https://<PC局域网IP>:8443/mobile/?task=GCJL-2026-001`，自动拉取当前任务并缓存到手机。
4. 观察手机顶部紧凑栏：显示任务编号、检查进度与得分；点击右上角 **连网** 确认任务已拉取并写入本机，页面资源与任务缓存成功后即可开始断网实测。

> 若更换 Wi-Fi 或热点导致 PC 局域网 IP 变化：**扫码弹窗每 3 秒自动重新探测当前网络**，旧 IP 消失后会自动切换为当前最优地址并重绘二维码（窗口重新获得焦点或点击“重新检测”时立即刷新）；运行中的 HTTPS 服务也会自动热加载覆盖新 IP 的服务器证书，无需重启程序。CA 证书不变（无需在手机重新安装），旧二维码对应的旧 IP 会失效，重新扫描弹窗里更新后的二维码即可。
>
> 需要临时使用某个特定地址时，点击弹窗中的 **手动创建链接 / 指定 IP**，填写电脑 IP / 主机名、协议与端口（或直接粘贴完整地址）后点击“生成二维码”，链接与二维码立即按所填地址生成；手动地址仅本次生效，不会写死保存。极少见的情况下，旧版本遗留的 `data/mobile_host.txt` / `SITE_AUDIT_MOBILE_HOST` 若指向当前已不存在的 IP，会被自动忽略并在弹窗提示，不会再把二维码锁死在失效地址上。

### 异地使用（蒲公英等异地组网）

电脑在公司、手机在家时，可让两端登录同一蒲公英异地组网账号并保持在线。蒲公英会给电脑分配一个虚拟 IP（如 `172.16.0.202`）：

1. 确认蒲公英虚拟网卡已连接；打开 PC 记录页的 **扫码用手机现场检查**，在“切换检测到的网络地址”下拉框中选择该虚拟网卡对应的 IP（标有“虚拟网卡”），链接与二维码即时更新；也可以点击 **手动创建链接 / 指定 IP** 输入该虚拟 IP 与 HTTPS 端口（8443）实时生成二维码。
2. 如需长期固定优先使用该地址，可在项目根目录的 `data/mobile_host.txt` 写入该虚拟 IP（仅一行，如 `172.16.0.202`），或设置环境变量 `SITE_AUDIT_MOBILE_HOST=172.16.0.202` 后重启服务。**该地址只有在当前网络里真实在线时才会被优先使用**；蒲公英断开后遗留的旧 IP 会被自动忽略，二维码恢复按当前网络自动探测，无需手动清理配置。
3. 手机打开蒲公英 App 连接同一组网，然后扫描 PC 弹窗中最新的二维码，或直接访问 `https://172.16.0.202:8443/mobile/?task=GCJL-2026-001`；
4. 若手机尚未信任证书，用手机浏览器访问 `http://172.16.0.202:8000/api/mobile/ca.crt` 下载 CA 并安装/信任；
5. 如仍无法访问，在手机浏览器先打开 `http://172.16.0.202:8000/api/health` 判断网络是否通；若不通请检查蒲公英两端是否在线、是否在同一组网，并在 Windows 防火墙放行 Python 或 TCP 8000/8443（专用/公用网络）。

---

## 3. 手机断网实测验证步骤（详细版）

完整图文式步骤见 [MOBILE_OFFLINE_TEST.md](MOBILE_OFFLINE_TEST.md)，核心流程：

1. **PC 启动**：双击 `start.bat`，确认命令行打印 PC 地址、HTTPS 8443、手机入口与 CA 路径；防火墙允许专用网络。
2. **PC 新建/打开任务**：例如内置模板“工序/部门过程监督检查记录（样例）”（20 项 / 42 子问题 / 100 分），新建 `GCJL-2026-001`；如需验证上期复查，可在新建时导入上期归档提取未关闭 NC。
3. **PC 生成二维码**：记录页点击 **扫码用手机现场检查**，弹窗会自动检测当前网络并生成二维码与 `https://<当前局域网IP>:8443/mobile/?task=...` 链接（每 3 秒自动刷新，切换 Wi-Fi / 热点后无需重启）；也可在下拉框中切换检测到的网卡与 HTTPS/HTTP 协议端口，或点击“手动创建链接 / 指定 IP”自行填写 IP、协议、端口生成二维码，链接与二维码均即时刷新；如提示未检测到局域网 IP，请先连接 Wi-Fi / 开热点。
4. **手机扫码缓存**：手机相机扫码打开；若首次使用先安装并信任 CA；确认顶部紧凑栏显示任务编号、`0 / 20 项`、`0 / 100`，且没有“离线缓存未就绪”提示条（或点击“连网”拉取一次任务）。
5. **开启飞行模式**：手机打开飞行模式（保持 Wi-Fi 也可关闭；关键是断开与 PC 的网络），刷新页面，确认任务仍能打开并继续检查。
6. **断网检查**：
   - 在上期未闭环问题复查区选择“已落实整改 / 仍未落实”、填写说明并拍照；
   - 展开检查项，点选子项“符合 / 不符合 / 不适用”；点“不符合”后下方自动弹出精简 NC 卡片，填写描述（可用输入法语音转文字）、严重程度、责任部门、责任人、整改截止日期（或点“3 天后 / 7 天后 / 15 天后”），用相机连续拍照；
   - 观察顶部进度与得分实时变化；每个操作后自动保存到 IndexedDB（页面显示“已自动保存”）。
7. **断网签字**：在列表底部“现场签字确认”依次点击组长/副组长/成员/被检查人，全屏手写签名并“确认保存”，页面显示签名缩略图。
8. **再次断网刷新验证**：保持飞行模式刷新页面，确认检查内容、照片缩略图、签名、上期复查记录全部仍在。
9. **通道 B（纯离线导出）**：点击底部 **完成 / 回传** → **导出 GCJL-2026-001_mobile.zip**，得到 `record.json + images/*.jpg`（压缩后的 JPEG）。可通过微信/数据线传回 PC；PC 工作台点击 **导入手机数据包** 选择该 ZIP。
10. **通道 A（恢复网络回传）**：关闭飞行模式并连回同一 Wi-Fi/热点 → 手机“完成 / 回传” → **回传到 PC**，提示“已成功回传 PC”。
11. **PC 验证**：工作台刷新该记录，确认 NC 描述、严重程度、前后照片、责任信息、上期复查结果、组长/被检查人签名图片、总分均已同步；点击 **导出 Word / PDF**，检查文档包含电子签名图片、压缩后的现场照片、附件 NC 追踪表与上期复查表。

---

## 4. 第 1 阶段功能验证（模板解析 / PC 检查 / 导出）

项目 `data/templates/` 已内置当前样例 PDF 解析好的模板 **《工序/部门过程监督检查记录（样例）》**（20 项 / 42 个子问题 / 满分 100 分），可直接开箱体验；也可按下面步骤重新上传解析：

1. **上传并解析检查表**：左侧 **检查表模板** → **上传检查表** → 选择根目录的 `《生产过程监督检查考核办法》表单(1).pdf`。弹出可编辑预览：20 个检查项、42 个子问题、满分 100 分；PDF 自动还原列宽折行，第 14 项跨页续行已合并回同一项。可修改序号/分值/子问题文本，或增删检查项后保存为模板。也支持 `.docx`、`.xlsx/.xlsm`。
2. **新建任务**：模板卡片 **新建任务**（或工作台 **新建检查任务**）→ 填受检工序如 `精密加工一工序`、检查日期 `2026-04-12`；可选导入上期 JSON/XML 提取未关闭 NC → 创建后生成 `GCJL-年份-流水号`。
3. **逐项判定与 NC 卡片**：子项标“不符合”即生成 `NC-年份-流水号-序号` 卡片并标红；空白卡片在取消不符合时自动撤销，已填写卡片保留；总分实时汇总；可上传现场照片、填写责任信息、手写四个角色签名、填写整改与评审结论。
4. **导出**：顶部 **导出 Word / 导出 PDF / 更多导出（JSON/XML）**。Word 还原 A4 横向原表并在末尾追加《附件：不符合项（NC）及整改闭环追踪表》（每张 NC 整改前照片在左、整改后照片在右并排嵌入，含措施、完成日期、责任方电子签名图片、评审结论/意见/关闭日期）与上期复查表；PDF 优先 Word，失败自动使用内置排版引擎（同样并排对比）。
5. **归档与下期复查**：工作台 **导入归档** 支持 JSON/XML 还原（冲突可覆盖）；新建下期任务导入上期归档可逐条复查；复查确认落实后可在上期遗留面板点击【确认落实并关闭】一键记录复核日期与备注。

### 第 4 阶段（收官）整改闭环快速上手

1. **生成免安装整改分发包**：记录页顶部点击 **【生成整改分发包】**，下载单个 `整改任务_GCJL-YYYY-NNN.html`（只包含待评审 / 被驳回的 NC 与压缩后的整改前照片；被驳回项带驳回意见与旧整改内容）。把**这一个 HTML 文件**通过微信/邮件/U 盘发给责任部门。
2. **责任部门断网填报**：对方在任意装有 Edge / Chrome 的办公电脑双击打开（无需 Python、无需网络、无需任何配套文件）：顶部查看概览与进度，可按责任部门/责任人/填报状态筛选；填写整改措施与完成日期，上传多张整改后对比照片（原生 Canvas 自动压缩至最长边 1200px、JPEG 0.75），在签名板手写责任人电子签名并保存。所有进度自动暂存到浏览器 localStorage，误关页面可恢复。
3. **导出回执**：页面底部点击 **【导出整改回执 (.json)】** 或 **【导出整改回执 (.xml)】**（默认只导出本次填写/修改的 NC，文件名自动带部门与编号，如 `整改回执_GCJL-2026-001_品质部.json`）；也支持【手动加载外部 JSON/XML】。
4. **PC 导入多份回执**：记录页顶部点击 **【导入整改回执】**，一次多选品质部、生产部等回执（JSON/XML 混合）。系统按 `nc_id` 只更新对应 NC 的整改措施/完成日期/整改后照片/责任人签名，空白卡片与其他部门已有整改数据不会被覆盖，主表评分与评审结论不受影响；页面显示逐份导入报告并自动进入评审台。
5. **照片对比评审**：切到 **【整改评审】** 标签，左侧选 NC，右侧并排查看“整改前 · 检查现场证据”与“整改后 · 责任部门回执”；点击任意照片打开同步放大对比弹窗。填写评审意见后点击 **【接受并关闭】**（自动记录当天关闭日期）或 **【驳回重改】**（必须填写驳回意见）。被驳回项再次点击【生成整改分发包】会重新打包发回重改。
6. **闭环归档**：全部 NC 接受关闭后，评审台出现【将主任务标记为已闭环】按钮，点击后任务状态变为 `closed`（已归档）；随后【导出 Word】/【导出 PDF】即得到带整改前后并排对比图、电子签名与完整评审信息的最终归档文件。

> 全流程详细联调步骤与验收表见 [FINAL_E2E_CHECKLIST.md](FINAL_E2E_CHECKLIST.md)；回执格式与合并规则见 [ARCHITECTURE.md](ARCHITECTURE.md) 第 17 节。

---

## 5. 数据存放与备份

| 路径 | 内容 |
|---|---|
| `data/templates/*.json` | 可复用检查表模板（含内置样例模板） |
| `data/records/<record_id>.json` | PC 检查记录工作存档（照片存相对路径；手机签名迁移到 `meta.signature_images`） |
| `data/images/<record_id>/` | PC 现场照片、手机回传压缩 JPEG、整改回执导入的整改后照片均归档于此 |
| `data/exports/<record_id>/` | Word/PDF 导出缓存，可随时清理 |
| `data/certs/` | 自动生成的本地根 CA（`ca.crt` / `ca-key.pem`）与服务器证书（`server.crt` / `server-key.pem`），请勿外泄私钥 |
| `data/ai_settings.json` | 第 3 阶段本机 AI 设置（Ollama 地址、视觉模型、临期天数、超时、两段 Prompt）；不存在时使用内置默认值 |
| `templates/check_record_template.docx` | Word 套打模板（含整改闭环追踪表三列并排对比布局），可在 Word 中直接修改占位符；由 `scripts/build_word_template.py` 生成 |
| `templates/rectify_template.html` | 第 4 阶段免安装单文件整改端源模板（内联 CSS + 原生 JS）；生成 `整改任务_{id}.html` 时注入数据 |
| 手机浏览器 IndexedDB `siteaudit_mobile` | 手机本机任务、检查项、NC、压缩照片 Blob 与签名；卸载浏览器/清除站点数据会丢失，回传前勿清理 |

**备份**：停止服务后复制整个 `data/` 目录即可。**迁移**：拷贝整个项目文件夹（不含 `.venv`）到新电脑，重新双击 `start.bat`，再把 `data/` 放回（换电脑/换 IP 后首次启动会自动重签服务器证书，手机可能需要重新扫码并信任一次新 CA 或重新下载 CA）。

---

## 6. 常见问题

| 现象 | 处理 |
|---|---|
| 双击 `start.bat` 提示未找到 Python 3.11+ | 安装 Python 3.11/3.12 并勾选 Add to PATH |
| 首次启动安装依赖失败 | 检查网络，或使用 `pip download` 离线安装；可配置 pip 镜像 |
| 8000 / 8443 端口被占用 | 关闭占用程序，或用 `--http-port` / `--https-port` 或环境变量修改端口后重新启动 |
| 手机扫码打不开页面 | 确认手机与 PC 同一 Wi-Fi/热点（非访客网络）；Windows 防火墙允许 Python 专用网络；PC 命令行仍运行；确认二维码中的 IP 是当前局域网 IP |
| 手机页面顶部出现“未缓存 / 离线缓存未就绪”提示条 | 手机尚未信任自签名 HTTPS 证书：按第 2 节下载并安装 CA 证书，重启浏览器后重新扫码；HTTPS 被信任后 Service Worker 才能缓存离线资源。提示条可点右侧 `×` 关闭（本会话不再提示） |
| 手机是 HTTP 地址或证书不受信任但能检查 | Service Worker 未生效，数据仍通过 IndexedDB 实时保存，但断网后不要关闭/刷新页面；请改用 HTTPS 并信任 CA |
| 手机无法连接 PC 回传 | 确认手机已关闭飞行模式、连回同一 Wi-Fi/热点、PC 服务未停止；或改用通道 B 导出 ZIP 后到 PC 工作台“导入手机数据包” |
| 手机拍照后没有缩略图 | 确认系统相机输出 JPG/PNG 等浏览器可解码格式；HEIC 等特殊格式可能无法在 Canvas 压缩，请改用系统相机标准照片或浏览器拍照 |
| PC 导出 PDF 提示使用了内置排版引擎 | 本机未安装/未激活 Word 或 COM 调用失败；功能不受影响 |
| 上传 PDF 提示未识别到表格 | 仅支持带表格线、可选中文字的 PDF；旧版 `.doc/.xls` 请另存为新格式 |
| AI 栏显示 `Ollama 未连接` 或未检测到视觉模型 | 启动本机 Ollama（开始菜单 Ollama 或 `ollama serve`），执行 `ollama pull qwen3-vl:8b`（或 `qwen2.5vl:7b`），在“AI 设置”确认地址为 `http://localhost:11500` 后点击刷新；详见 [AI_OFFLINE_TEST.md](AI_OFFLINE_TEST.md) |
| `RapidOCR 未就绪` | 依赖未安装到当前 `.venv`：`.\.venv\Scripts\python.exe -m pip install -r requirements.txt` 后重启服务；查看 `/api/ai/status` 的 `rapidocr_error` |
| AI 视觉识别超时或显存不足 | 首次加载模型较慢可预热 `ollama run qwen3-vl:8b` 并调大“单张识别超时”；关闭其他占显存的程序，或改用更小的 `qwen2.5vl:3b`；批量识别本身为逐张串行 |
| 生成的整改 HTML 在同事电脑打不开 / 样式缺失 | 确认发送的是完整的单个 `整改任务_xxx.html`（不要只发部分或用聊天软件预览模式打开）；用 Edge/Chrome 双击本地文件打开；文件本身不依赖任何外部资源，断网可用 |
| 整改页面填写内容刷新后丢失 | 进度保存在当前电脑当前浏览器的 `localStorage`（按报告编号隔离）；换电脑、换浏览器、清除站点数据或无痕窗口关闭后不会保留，请及时导出回执。页面提示暂存空间不足时请删除部分整改后照片或立即导出 |
| 导入回执提示部分文件失败 / 跳过空白 | 查看页面顶部“整改回执导入报告”：空白 NC 条目、未知 `nc_id` 会跳过；归属报告不一致、格式错误、照片损坏的文件不会写入，其余有效回执已合并；修正文件后可单独重新导入 |
| 导入回执后其他部门整改数据会不会被覆盖 | 不会：回执只按 `nc_id` 更新非空白条目的 `rectification`，不会改动其他 NC、主表评分/判定或评审结论；同一 NC 后导入的回执会替换其整改四字段（用于驳回重改二次提交） |
| 驳回后如何重新发给责任部门 | 在评审台填写评审意见并点【驳回重改】，再点击顶部【生成整改分发包】；新 HTML 只包含待评审/被驳回 NC，并带上轮驳回意见与上次整改内容供修改 |
| 全部关闭后如何归档 | 评审台出现【将主任务标记为已闭环】，点击后任务状态为 `closed`（已归档），再导出 Word/PDF 即包含整改前后并排对比图与完整评审信息 |
| 想重置全部数据 | 停止服务后清空 `data/records/`、`data/images/`、`data/exports/`；如需保留模板请勿删除 `data/templates/`；`data/certs/` 可删除，下次启动自动重建（手机需重新信任新 CA） |
| 想重置全部数据 | 停止服务后清空 `data/records/`、`data/images/`、`data/exports/`；如需保留模板请勿删除 `data/templates/`；`data/certs/` 可删除，下次启动自动重建（手机需重新信任新 CA） |

---

## 7. 阶段进展与后续规划

- 第 1 阶段已完成：模板解析、PC 检查/NC 联动、Word/PDF 导出、JSON/XML 归档。
- 第 2 阶段已完成：实际代码在 `static/mobile/`、`static/libs/`、`services/mobile_sync.py`、`services/https_cert.py`、`services/server_runner.py`；`extensions/phase2_pwa/README.md` 保留设计说明与验收对照。
- 第 3 阶段已完成：实际代码在 `services/ai_service.py`、`services/ai_routes.py`、`static/js/ai-shared.js`、`static/js/components/ai-note.js`、`ai-console.js`、`static/css/ai.css`、`tests/test_ai_service.py`；架构说明见 `ARCHITECTURE.md` 第 16 节，Windows 11 本地 Ollama 安装、模型拉取与三张照片纯断网实测步骤见 `AI_OFFLINE_TEST.md`。
- 第 4 阶段（收官）已完成：实际代码在 `services/rectify_export.py`、`services/receipts.py`、`services/rectify_routes.py`、`templates/rectify_template.html`、`static/js/components/rectify-review.js`、`static/css/rectify.css`、`tests/test_rectify.py`；架构说明见 `ARCHITECTURE.md` 第 17 节，全流程联调清单见 `FINAL_E2E_CHECKLIST.md`。
- 至此第 1~4 阶段全部完成，系统进入完整收官状态；`extensions/` 下各阶段 README 保留设计概览与验收对照。
