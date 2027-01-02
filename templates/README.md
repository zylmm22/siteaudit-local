# Word 套打模板说明

`check_record_template.docx` 是给 `docxtpl` 使用的 Jinja 风格模板，由 `scripts/build_word_template.py` 生成。**可以直接用 Microsoft Word / WPS 打开修改**（改字体、列宽、行高、文案、Logo 等），无需运行脚本；但请保留 `{{ }}` 与 `{%tr %}` 占位符不被拆散到多个 run 中（Word 编辑时不要只改占位符中间几个字符）。

## 重新生成

```powershell
.\.venv\Scripts\python.exe scripts\build_word_template.py
```

生成内容：A4 横向；顶部检查时间/记录编号/签字/标题；主表列宽 `1.15 / 1.95 / 9.1 / 9.9 / 2.5 / 2.5 cm`，表头跨页重复；表尾合并单元格显示得分；分页后为附件《不符合项（NC）及整改闭环追踪表》（第 4 阶段升级为三列并排对比布局）与《上期遗留未关闭不符合项复查表》。

> 本目录另含第 4 阶段免安装整改端源模板 `rectify_template.html`，见文末说明。

## 占位符速查

### 顶部与主表

| 占位符 | 说明 |
|---|---|
| `{{ check_date_cn }}` | 检查日期中文格式，如 `2026 年 3 月 31 日` |
| `{{ record_id }}` | 记录编号 `GCJL-2026-001` |
| `{%tr for row in signature_rows %}` … `{%tr endfor %}` | 多人签名表行循环；每行两格，行数随四个角色的实际签字人数自动变化 |
| `{{ row[0].caption }}` / `{{ row[0].image }}`（及 `row[1]`） | 单个签字位的角色/姓名说明与手写图片（无图片时为姓名文字） |
| `{{ title }}` | 报告标题：优先 `meta.document_title`（记录页头可就地修改，默认随受检对象与模板规则自动生成），旧记录缺失时按 `title_prefix` + 模板规则回退生成 |
| `{%tr for item in items %}` … `{%tr endfor %}` | 主表数据行循环；**必须独占一行**（当前放在首列，整行会被 docxtpl 移除） |
| `{{ item.item_no }}` | 序号 |
| `{{ item.score }}` | 得分 |
| `{{ item.item_text }}` | 检查项目（按子问题换行，`\n` 会转成 Word 换行） |
| `{{ item.record_text }}` | 检查记录：人工检查记录 + 关联 NC 摘要 |
| `{{ item.resp_dept }}` / `{{ item.resp_person }}` | 责任部门 / 责任人（主表优先取检查项字段，为空时回退关联 NC） |
| `{{ total_display }}` | 如 `8 分（满分 100 分）` |

### 附件：NC 及整改闭环追踪表

`{%tr for nc in ncs %}` … `{%tr endfor %}` 包住 5 行卡片式内容；`{%tr if not ncs %}` 行为空态。第 4 阶段起 NC 表为 **3 列**，网格宽 `3.1 / 12.0 / 12.0 cm`（合计 27.1cm）：

| 行 | 布局 | 内容 / 占位符 |
|---|---|---|
| ① 头部 | 合并 3 列，浅红底，最小行高 1.0cm（`atLeast`） | `{{ nc.header_text }}` 固定两行：`NC 编号 ｜ 严重程度 ｜ 关联` / `责任部门 ｜ 责任人 ｜ 整改期限 ｜ 状态` |
| ② 不符合事实 | 标签列 + 合并后两列 | `{{ nc.description_text }}`：不符合事实 + AI 辅助备注（若有） |
| ③ 整改前后对比照片 | 标签列 + 左单元格 + 右单元格，最小行高 1.1cm 且允许跨页 | 左 `整改前照片\n{% if nc.before_imgs %}{% for img in nc.before_imgs %}{{ img }}　{% endfor %}{% else %}（无现场照片）{% endif %}`；右 `整改后照片\n{% if nc.after_imgs %}{% for img in nc.after_imgs %}{{ img }}　{% endfor %}{% else %}（尚未提交整改后照片）{% endif %}`。`nc.before_imgs` / `nc.after_imgs` 为 `InlineImage` 列表（`docx_exporter.py` 按比例适配到最大 **5.8cm 宽 × 5.0cm 高** 的框内），左前右后并排嵌入同一行 |
| ④ 整改情况 | 标签列 + 合并后两列 | `整改措施：{{ nc.measures or '—' }}`、`整改完成日期：{{ nc.finish_date or '—' }}`、`责任方签字：{{ nc.resp_sign or '—' }}`；`resp_sign` 为电子签名 PNG data URL 时由 `docx_exporter.py` 转为 `InlineImage`（宽 2.8cm），文字确认原样输出 |
| ⑤ 评审结论 | 标签列 + 合并后两列 | `{{ nc.review_line }}`：评审结论（接受关闭/驳回重改/待评审）+ 评审意见 + 关闭日期 |

### 上期遗留复查表

`{%tr for p in prev_ncs %}` … `{%tr endfor %}`；`{%tr if not prev_ncs %}` 行为空态。

| 占位符 | 说明 |
|---|---|
| `{{ prev_record_display }}` / `{{ prev_count }}` | 上期记录编号（或“未关联”）/ 遗留项数 |
| `{{ p.nc_id }}` | 原 NC 编号 |
| `{{ p.resp_text }}` | 原责任部门 / 责任人 |
| `{{ p.description_text }}` | 问题描述 + 原整改期限 |
| `{{ p.measures_text }}` | 上期整改措施 + 完成日期 |
| `{{ p.orig_review_text }}` | 上期评审结论与意见 |
| `{{ p.onsite_text }}` | 本次现场复查结果与说明 |

## 注意事项

- 表格行循环标签 `{%tr ... %}` 必须放在整行内（当前在行首单元格），不要改成普通段落标签 `{%p %}`。
- 若要增删列：同步修改 `scripts/build_word_template.py` 的列宽与 `services/presentation.py` 的字段；总宽建议保持 27.1cm（A4 横向 29.7cm − 左右各 1.3cm）。
- 占位符变量名变化时，同步修改 `services/docx_exporter.py` / `services/presentation.py`。
- 图片尺寸可在 `docx_exporter.py` 调整：多人签名 2.8cm、NC 责任方电子签名 2.8cm、整改前后对比照片适配框 5.8×5.0cm（`_photos_to_inline` 的 `max_w_cm/max_h_cm`，由 `_fit_image_cm` 等比缩放，横图满宽、竖图满高，不拉伸）。PDF 回退引擎对应尺寸/结构在 `services/pdf_exporter.py::_nc_photo_cell` 与 `_signature_inline`。
- **行高不要设为“固定值”**：模板生成脚本与导出器都会把 `w:trHeight` 的 `exact`/空规则改为 `atLeast`，确保对比照片与两行 NC 表头不会被裁切；如果直接用 Word 修改 `.docx`，请把行高设为“最小值”或“自动”，并保留 NC 表头两行文案与照片单元格边距。修改生成脚本后必须重新运行它以刷新 `templates/check_record_template.docx`。
- 修改 `scripts/build_word_template.py` 后必须重新运行脚本生成 `.docx`；若直接用 Word 修改 `.docx`，注意不要破坏合并单元格（gridSpan）与三列网格。修改后无需重启服务，下次点击“导出 Word”即使用新模板。
- 第 4 阶段模板含 `{% if nc.before_imgs %}` / `{% for img in ... %}` 内联标签；编辑时请保留在同一 run 内，避免被 Word 拆分导致 docxtpl 解析失败。

---

## 免安装整改端源模板 `rectify_template.html`

- 由 `services/rectify_export.py::render_rectify_html()` 读取，替换唯一的 `/*__INITIAL_DATA__*/null` 占位符后输出 `整改任务_{record_id}.html`；生成结果是 100% 自包含单文件（一个内联 `<style>` + 一个内联 `<script>`，零外部引用），可直接发给责任部门断网双击打开。
- **占位符只能出现一次**：`/*__INITIAL_DATA__*/null` 仅可出现在底部 `const INITIAL_DATA = ...` 赋值处，注释里也不要重复写，否则注入会落到注释里。
- 字段对应：`DATA = {record_id,title_prefix,title,check_date,status,generated_at,ncs:[{nc_id,linked_item_no,linked_sub_id,severity,description,resp_dept,resp_person,due_date,photos_before[],rectification:{measures,finish_date,photos_after[],resp_sign},review:{decision,comment,close_date}}]}`。
- 常用微调位置（均在文件内搜索即可）：
  - 配色/布局：顶部 `:root` 变量与 `.topbar / .overview-card / .nc-card / .action-bar` 样式；
  - 照片压缩参数：`MAX_SIDE = 1200`、`JPEG_QUALITY = 0.75`、`MAX_PHOTOS = 12`；
  - 暂存键：`STORAGE_KEY = 'siteaudit_rectify_v1::' + record_id`；
  - 回执导出：`buildReceipt(scope)`、`buildXml(receipt)`、`receiptFileName()`、`downloadText()`；
  - 手动加载回执：`parseJsonReceipt()`、`parseXmlReceipt()`、`loadExternalFile()`；
  - 手写签名：`bindCard()` 中 `signCanvas` 的 Pointer Events 与 `sign-save/sign-clear/remove-sign` 处理。
- 改动字段/回执结构时，必须同步修改 `services/rectify_export.py`（任务数据）与 `services/receipts.py`（回执解析/合并）并补充 `tests/test_rectify.py`；`templates/README.md` 与 `ARCHITECTURE.md` 第 17 节需同步更新。
