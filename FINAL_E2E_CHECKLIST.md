# SiteAudit Local — 端到端验收清单（v1.1.0）

本文档用于在版本发布、环境迁移或重要变更后，对系统功能、安全并发机制与工程质量进行全流程验收。

---

## 一、环境启动与健康检查

- [ ] **Windows 一键启动**：运行 `start.bat` 能自动初始化 `.venv`、`data/` 与 `data/uploads/` 并拉起服务与浏览器。
- [ ] **macOS / Linux 一键启动**：运行 `./start.sh`（以及 `HOST=0.0.0.0 PORT=8000 ./start.sh`）能正常启动并支持端口占用检测。
- [ ] **健康检查接口**：`GET /api/health` 返回 `200 OK`，SQLite（WAL 模式）及扩展注册中心状态正常。

---

## 二、桌面端核心闭环流程

- [ ] **新建与智能标题**：创建检查单，自动生成规范化编号（如 `GCJL-YYYYMMDD-NNN`）与标题。
- [ ] **问题录入与附件**：录入多条问题记录，上传 JPG/PNG 图片，确认文件落盘至 `data/uploads/` 且页面缩略图展示正常。
- [ ] **整改与复查闭环**：提交整改说明与整改后对比图片，验证 `rectify_logs`、`audit_history` 状态流转与闭环标记正确。
- [ ] **Word / PDF 归档导出**：一键导出 `.docx` 报告，双栏排版与图片清晰无错位；本机安装 LibreOffice 时能无损导出 `.pdf`。

---

## 三、手机离线巡检与远程协同

- [ ] **PWA 离线采集**：手机扫码打开 `/offline`，断网后录入问题与照片并刷新页面，确认 **IndexedDB** 草稿不丢失。
- [ ] **通道 A（局域网直连）**：恢复局域网连接后一键推送至桌面端 `sync_inbox`，审核导入生成正式检查单。
- [ ] **通道 B（离线 JSON 导入）**：导出 `GCJL-xxxx_offline_return.json` 并从桌面端导入，确认图文数据完整入库。
- [ ] **远程离线任务 HTML**：桌面端生成单文件离线任务 HTML，在另一浏览器离线填报并导出回传 JSON，再导入桌面端验证回填成功。

---

## 四、本地 AI 辅助能力（可选）

- [ ] **AI 可用性验证**：在启用 RapidOCR / Ollama 时，图片识图、问题描述生成与文本润色响应正常。
- [ ] **无 AI 优雅降级**：未安装/未启动 AI 组件时，所有检查、整改、离线同步与导出功能均不受影响。

---

## 五、安全、校验与并发边界检查

- [ ] **CSRF 防护**：无有效 HMAC-SHA256 CSRF 签名或伪造来源的写请求被正确拦截。
- [ ] **上传安全校验**：超大文件、非图片扩展名或伪造文件头（Magic Bytes 不匹配）的文件被拒绝上传。
- [ ] **路径穿越防护**：包含 `../` 等非法路径参数的文件读取/下载请求被拦截。
- [ ] **限流与并发**：连续高频调用 `/api/ai` 或导出接口时限流生效；多标签页并发写入不出现 `database is locked` 异常。
- [ ] **扩展注册中心**：`GET /api/extensions` 正常返回已注册的 `AuditExtension` 信息。

---

## 六、自动化测试与代码质量验收

- [ ] **测试与覆盖率通过**：
  ```bash
  pytest tests/ -v --cov=app --cov=config --cov=services --cov=extensions
  ```
- [ ] **Python 代码规范通过（Ruff）**：
  ```bash
  ruff check .
  ```
- [ ] **前端 JS 代码规范通过（ESLint，如配置 Node.js 开发环境）**：
  ```bash
  npm run lint:js
  ```
- [ ] **CI 检查全绿**：GitHub Actions（`.github/workflows/`）最新一次工作流运行全部通过。
