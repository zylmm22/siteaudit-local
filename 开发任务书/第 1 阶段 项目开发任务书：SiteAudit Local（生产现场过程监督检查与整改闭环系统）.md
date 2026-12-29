# 项目开发任务书：SiteAudit Local（生产现场过程监督检查与整改闭环系统）

## 0. 项目背景与整体定位
我需要搭建一套**完全本地离线运行、零中心服务器**的生产现场检查与不符合项（NC）闭环管理软件，操作逻辑参考 **IATF CARA**（结构化卡片 + JSON/XML 数据包流转）。

- **运行硬件环境**：Windows 11 笔记本（i9-13900H / 48GB RAM / NVIDIA RTX 4060 8GB）+ 个人智能手机（现场断网采集）+ 责任部门办公电脑（浏览器双击打开免安装 HTML）。
- **核心痛点**：
  1. 现场检查表模板来源多样（Word / Excel / PDF），需要解析为标准结构。
  2. 现场存在断网环境，需手机离线打分、拆分核查子问题、拍照、电子签字。
  3. 需要严格还原原表格排版导出 Word / PDF，并支持类似 IATF CARA 的 XML/JSON 传递、免安装 HTML 整改填报、评审关闭及上期遗留 NC 复查。
- **开发协作约定（重要）**：
  - 本项目将由你（Claude）完成 **0 到 1 的核心骨架与第 1 阶段功能**，后续会交由 **WorkBuddy + DeepSeek V4.1 Flash** 进行本地日常小修小改。
  - 因此请务必保持**架构极简、无需前端编译打包、模块化清晰、注释完整**，并在项目根目录生成 `ARCHITECTURE.md`。

---

## 1. 技术选型与工程规范

请严格采用以下轻量、高稳定性的技术栈（避免重型依赖和复杂前端构建工具）：

- **后端框架**：Python 3.11+ / `FastAPI` + `Uvicorn`（同时作为 PC 主控台接口与静态页面服务）
- **前端界面**：原生 HTML5 + **Vue 3（单页静态引入，无需 Node.js / Vite / Webpack 编译）** + Tailwind CSS（本地静态引入或轻量 CSS，确保完全离线可用）
- **数据存储与交换**：本地文件夹存储 `JSON` 归档包 + 支持与 `XML`（`xmltodict` / `dicttoxml`）双向无损导入导出
- **文档解析与导出**：
  - 模板解析：`python-docx`（Word）、`openpyxl`（Excel）、`pdfplumber`（PDF）
  - 报告套打导出：`docxtpl`（基于标准 `.docx` 模板填充变量、表格循环与电子签名图片）+ `docx2pdf`（转 PDF，并做好本机无 Word 时的兼容提示）
- **后续阶段预留模块接口**（本阶段先预留目录与接口规范，暂不强耦合实现）：
  - 第 2 阶段：手机端离线 PWA（`manifest.json` + `sw.js` + `IndexedDB` 本地存图与表单）
  - 第 3 阶段：本地离线 AI 引擎（`rapidocr-onnxruntime` 证件/标签/温湿度/手写 OCR + 本地 `Ollama` `http://localhost:11434` 视觉模型辅助描述 6S 隐患）
  - 第 4 阶段：仿 IATF CARA 风格的**完全独立单文件 `rectify.html`**（责任部门免安装双击打开填报整改并导出回执）

---

## 2. 核心数据结构规范（JSON / XML 统一 Schema）

系统所有任务流转、归档与导出均基于以下统一 Schema（导出 XML 时按字段映射转换，图片在独立导出包中以相对路径或 Base64 封装）：

```json
{
  "schema_version": "1.0",
  "meta": {
    "record_id": "GCJL-2026-001",
    "title_prefix": "精密加工一工序",
    "check_date": "2026-03-31",
    "total_score": 0,
    "max_total_score": 100,
    "status": "draft",
    "prev_record_id": "",
    "signatures": {
      "leader": "",
      "deputy": "",
      "members": "",
      "auditee": ""
    }
  },
  "checklist_items": [
    {
      "item_no": 1,
      "max_score": 5,
      "score": 5,
      "raw_text": "现场是否有文件指导生产？\n现场执行文件是否完整有效、为受控版本？\n员工实际操作是否与现场指导文件一致？",
      "sub_items": [
        { "sub_id": "1-1", "text": "现场是否有文件指导生产？", "status": "pass" },
        { "sub_id": "1-2", "text": "现场执行文件是否完整有效、为受控版本？", "status": "pass" },
        { "sub_id": "1-3", "text": "员工实际操作是否与现场指导文件一致？", "status": "pass" }
      ],
      "record_summary": "",
      "resp_dept": "",
      "resp_person": ""
    }
  ],
  "nc_records": [
    {
      "nc_id": "NC-2026-001-01",
      "linked_item_no": 1,
      "linked_sub_id": "1-2",
      "severity": "一般",
      "description": "",
      "photos_before": [],
      "ai_ocr_note": "",
      "ai_vision_note": "",
      "resp_dept": "",
      "resp_person": "",
      "due_date": "",
      "rectification": {
        "measures": "",
        "finish_date": "",
        "photos_after": [],
        "resp_sign": ""
      },
      "review": {
        "decision": "pending",
        "comment": "",
        "close_date": ""
      }
    }
  ],
  "prev_unclosed_ncs": []
}
```

### 字段业务规则说明：
1. `record_id`：默认按 `GCJL-{年份}-{三位流水号}` 自动递增生成。
2. `sub_items.status` 枚举值：`pending`（未检）、`pass`（符合）、`fail`（不符合）、`na`（不适用）。
3. 只要某大项下的任一 `sub_item` 选为 `fail`，前端自动将该大项标红并触发创建/关联一条 `nc_records` 卡片。
4. `nc_records.review.decision` 枚举值：`pending`（待评审）、`accepted`（接受关闭，自动记录 `close_date`）、`rejected`（驳回重改）。
5. `prev_unclosed_ncs`：新建任务时若导入上期归档 JSON，自动筛选上期 `review.decision != "accepted"` 的 NC 项填入此处，方便对应第 17 项“前期质量问题整改落实情况”在现场逐条核对。

---

## 3. 第 1 阶段（0 -> 1）开发任务要求

**请先集中精力完成第 1 阶段（PC 主控台骨架 + 模板解析 + 数据编辑 + 原表 Word/PDF 导出），暂不写第 2~4 阶段的复杂实现（但目录与路由要留好扩展口）。**

### 本阶段必须交付的 5 项内容：

1. **清晰的工程目录结构 + 一键启动脚本**
   - 包含 `app.py`（FastAPI 入口）、`services/`（模板解析、XML/JSON 转换、Word/PDF 导出）、`static/`（前端页面及静态 JS/CSS，确保无外网也能打开）、`templates/`（Word 套打模板）、`data/`（本地检查存档与图片目录）、`requirements.txt`、`start.bat`（Win11 双击启动）。
2. **多格式检查表上传与智能拆解（Word / Excel / PDF）**
   - 上传检查表文件后，自动识别表格列（序号、分值、检查项目等）。
   - 核心规则：自动将同一大项内按换行符/问号分隔的多个问题拆解成 `sub_items`（如我随本提示词上传的《工序/部门过程监督检查记录》格式）。
   - PC 页面提供**可编辑预览界面**：导入后支持人工微调序号、分值（默认 0-5）、拆分后的子问题文本，确认后保存为可复用的检查表模板 JSON。
3. **PC 端检查任务编排与 CARA 风格 NC 卡片视图**
   - 支持新建检查任务（自动生成 `GCJL-YYYY-XXX` 编号，支持可选导入“上期归档 JSON”提取未关闭 NC）。
   - 界面支持：逐项展开 `sub_items` 勾选符合/不符合、填写大项得分（0-5 分，自动汇总 `total_score`）、标记不符合时右侧/下方实时生成仿 IATF CARA 样式的 NC 卡片（支持本地上传测试照片、填写描述、责任部门、责任人、整改期限）。
   - 支持本地保存、一键导出/导入 `.json` 和 `.xml` 文件包。
4. **严格还原原表的 Word / PDF 导出**
   - 根据我上传的《工序/部门过程监督检查记录》样式，设计并生成对应的 `templates/check_record_template.docx`（或指导我如何微调其中的 `{{ }}` 占位符）。
   - 使用 `docxtpl` 将元数据、各检查项得分、检查记录、责任部门/人、总得分及签名图片完美填入表格；并在文档末尾自动追加一页**《附件：不符合项（NC）及现场照片追踪表》**。
   - 支持导出 `.docx` 和一键转换为 `.pdf`。
5. **交接文档 `ARCHITECTURE.md`**
   - 在根目录生成 `ARCHITECTURE.md`，详细记录文件结构、API 接口列表、JSON Schema 说明、后续第 2~4 阶段扩展接口预留位置，以便后续交由 WorkBuddy 进行模块化迭代。

---

## 4. 请你先确认并开始行动
请先阅读我同时上传的《工序/部门过程监督检查记录》样本文件：
1. 列出你规划的完整项目目录树；
2. 给出第 1 阶段所有核心代码文件（如支持直接写文件请直接创建，若为对话输出请按文件清晰分段给出完整代码，不要省略关键逻辑）；
3. 告诉我如何在 Windows 11 上安装依赖并验证第 1 阶段跑通（从上传我的 PDF/Word 检查表 -> 填几条测试打分和不符合 -> 导出还原排版的 Word/PDF 和 XML/JSON）。