# 第 4 阶段（收官）：免安装单文件整改网页与评审闭环（已实现）

> 状态：**已实现并验收**（v0.4.0）。本目录保留最初的设计概览；实际代码已按阶段直接集成到主程序，详见根目录 `ARCHITECTURE.md` 第 17 节与 `FINAL_E2E_CHECKLIST.md`。

## 实际代码位置

| 模块 | 位置 |
|---|---|
| 单文件整改 HTML 生成器（仅 `pending/rejected` NC、照片压缩内嵌、安全 JSON 注入） | `services/rectify_export.py` |
| 免安装整改端源模板（仿 IATF CARA 深蓝/浅灰；内联 CSS + 原生 JS；Canvas 压缩/签名、localStorage、回执导出/加载） | `templates/rectify_template.html` |
| 整改回执 `siteaudit-rectify-v1` JSON/XML 解析、校验与按 `nc_id` 智能合并 | `services/receipts.py` |
| REST 路由 | `services/rectify_routes.py`（`app.py::create_app()` 通过 `include_router(build_rectify_router(storage))` 挂载） |
| PC 端整改评审对比台（前后并排、同步放大、接受/驳回/撤回、任务闭环） | `static/js/components/rectify-review.js`、`static/css/rectify.css` |
| 记录页集成：双视图标签、生成分发包、多回执导入、上期遗留快速关闭 | `static/js/components/record-editor.js`、`static/js/api.js`、`static/js/components/nc-card.js` |
| 最终归档升级：三列对比表、前左/后右并排照片、电子签名图片 | `scripts/build_word_template.py`、`templates/check_record_template.docx`、`services/docx_exporter.py`、`services/pdf_exporter.py` |
| 自动化测试（12 项） | `tests/test_rectify.py` |
| 全流程联调清单 | `FINAL_E2E_CHECKLIST.md` |

## 实际接口

| 方法 | 路径 | 说明 |
|---|---|---|
| POST | `/api/export/rectify_html/{record_id}` | 生成并下载 `整改任务_{record_id}.html`；无待整改 NC 返回 409 `no_open_nc` |
| POST | `/api/records/{record_id}/rectify_receipts` | multipart 字段 `files` 可重复（一次多选多份 `.json`/`.xml`），返回逐份导入报告与更新后的完整规范记录 |

评审结论、主任务 `closed` 与上期遗留复查仍通过既有 `PUT /api/records/{record_id}` 保存，由 `normalize_record()` 统一规范化。

## 与原预留方案的差异

- 原预留为固定 `rectify.html` + 手动加载任务包 JSON；实际实现为**每次生成一个自带初始数据的单文件 HTML**（责任部门双击即用，无需先导入任务包），同时保留“手动加载外部 JSON/XML”按钮以兼容纯数据流转。
- 回执格式统一为 `siteaudit-rectify-v1`（JSON 对象 / XML 根节点 `SiteAuditRectifyReceipt`），详见 `ARCHITECTURE.md` 第 17.3 节。
- 责任人电子签名（Canvas PNG data URL）保存在既有字段 `rectification.resp_sign`（字符串），无需改变 Schema 版本；Word/PDF 检测到图片 data URL 时嵌入为签名图片，否则按文字输出。

## 验收要点（已落实）

- 单个 HTML 文件拷到无 Python、无 Node、无网络的办公电脑，Edge/Chrome 双击即可填报；生成结果零外部引用、零网络请求。
- 填报过程自动暂存 `localStorage`（键 `siteaudit_rectify_v1::<record_id>`），误关可恢复；支持整改措施、完成日期（默认今天）、多张整改后照片（Canvas ≤1200px / JPEG 0.75 / 预览删除）、手写电子签名（保存/清除重写/移除）、按部门/责任人/状态筛选、导出 JSON/XML 回执（文件名带部门/编号）、手动加载外部回执。
- 多部门/多次回执按 `nc_id` 精准更新 `rectification` 四字段，空白与未知条目跳过，不覆盖其他部门数据、主表评分或评审结论。
- PC 评审对比台并排展示整改前后证据与回执，支持同步放大、接受并关闭（自动当天关闭日期）、驳回重改（必须填写意见）、撤回结论；全部关闭后一键标记任务 `closed`；再次生成分发包只含 `pending/rejected` 并带入驳回意见与旧整改内容。
- 上期遗留 NC 可【确认落实并关闭】自动记录复核日期与默认复核备注。
- 最终 Word/PDF 归档保留原表版式，附件《不符合项（NC）及整改闭环追踪表》中整改前照片在左、整改后照片在右并排嵌入，含整改措施、完成日期、责任方电子签名图片、评审结论/意见/关闭日期。
