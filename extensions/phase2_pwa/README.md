# 第 2 阶段：手机端离线 PWA（已实现）

> 状态：**已实现并通过自动化离线走查**。实际运行代码位于 `static/mobile/`、`static/libs/`、`services/mobile_sync.py`、`services/https_cert.py`、`services/server_runner.py`；本文件保留设计概览与验收对照，详细实现说明见根目录 `ARCHITECTURE.md` 第 15 节，人工实测步骤见 `MOBILE_OFFLINE_TEST.md`。

## 已落地文件

```text
static/mobile/
├── index.html            # /mobile/ 入口（本地 Vue、JSZip、jsQR，无公网 CDN）
├── manifest.json         # standalone，start_url/scope=/mobile/，192/512/maskable 图标
├── sw.js                 # 预缓存移动端全部静态资源；导航离线回退 /mobile/
├── mobile.css            # 单手竖屏高对比大按钮样式
├── db.js                 # IndexedDB：tasks / items / ncs / photos（Blob）
├── mobile-utils.js       # 编号/日期/Canvas 压缩（≤1600px, JPEG 0.75）/jsQR
├── mobile-state.js       # 启动、SW、PC 拉取、已有照片下载、自动保存
├── mobile-check.js       # 评分、NC 自动卡片、上期复查、压缩照片入库/删除
├── mobile-sign-finish.js # 手写签名、JSZip 打包、通道 A 回传、通道 B 导出、分享
├── mobile-template.js    # 手机端根组件模板
├── mobile.js             # 图标组件、生命周期、挂载
└── icons/                # 由 scripts/generate_pwa_icons.py 生成

static/libs/
├── jszip.min.js          # JSZip 3.10.1（本地）
├── qrcode.min.js         # qrcodejs 1.0.0（PC 二维码弹窗本地）
└── jsQR.js               # jsQR 1.4.0（手机识别二维码图片本地）

services/
├── mobile_sync.py        # ZIP / JSON+图片表单解析、照片落盘、规范化更新
├── network.py            # 局域网 IPv4 探测
├── https_cert.py         # cryptography 生成/复用本地 CA 与 SAN 服务器证书
└── server_runner.py      # HTTP 8000 + HTTPS 8443 双端口
```

## 已实现接口

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/mobile/` | 手机离线 PWA 页面（`/mobile` 307 重定向） |
| GET | `/mobile/sw.js` | Service Worker（`Service-Worker-Allowed: /mobile/`） |
| GET | `/mobile/manifest.json` | PWA 清单 |
| GET | `/api/mobile/link/{record_id}` | 局域网 IP、HTTPS/HTTP 入口链接、CA 下载链接、提示 |
| GET | `/api/mobile/ca.crt` | 下载本地根 CA 证书（手机安装信任用） |
| GET | `/api/mobile/task/{record_id}` | 下发完整任务 JSON（含 `prev_unclosed_ncs`） |
| POST | `/api/mobile/sync_upload` | 接收 `.zip` 或 `record` JSON + `images` 表单，解压更新 `data/`；返回 `{ok, action, record_id, summary}` |

## 关键实现对照

| 任务书要求 | 实现 |
|---|---|
| IndexedDB 实时保存任务/检查项/NC/照片 | `tasks/items/ncs/photos` 四仓库；判定/分数/照片/签名立即写，文字输入 150ms 防抖；`visibilitychange/pagehide` 强制落盘 |
| 照片必须 `capture="environment"`，严禁 `getUserMedia` | 所有拍照输入均为 `<input type="file" accept="image/*" capture="environment" multiple>`；未调用 `getUserMedia` |
| 前端 Canvas 压缩 ≤1600px / JPEG 0.75 | `mobile-utils.js::compressImage`；自动化实测 3000×2000→1600×1067、2000×2600→1231×1600 JPEG |
| 本地 JS 库，无 CDN | `static/libs/jszip.min.js`、`qrcode.min.js`、`jsQR.js`，页面全部本地加载 |
| 自签名 HTTPS 8443 + HTTP 8000 | `scripts/run_server.py` / `app.py`；`cryptography` 生成本地 CA（10 年）与 SAN 服务器证书（365 天）；IP 变化只重签服务器证书 |
| PC 记录页扫码入口 + 二维码弹窗 | `record-editor.js` 操作栏“扫码用手机现场检查”；自动探测局域网 IP、HTTPS 链接、CA 下载、连接说明 |
| PC 任务列表导入手机 ZIP | `dashboard.js` “导入手机数据包”，走 `/api/mobile/sync_upload` |
| 顶部常驻状态条 | 任务编号、离线就绪/未缓存状态灯、进度、实时得分 |
| 上期遗留 NC 复查专区 | 列表顶部橙色卡片；已落实整改/仍未落实 + 说明 + 连续拍照；`onsite_review.photos` 随回传保存 |
| 大项打分 + 子项大按钮 + 自动 NC 卡片 | 0–5 点选、全选符合；符合/不符合/不适用；不符合行标红并生成 NC 卡片（描述、严重程度、多张照片、责任部门/人、截止日期、快捷期限）；大项 `record_summary` 自动汇总 |
| 四方手写签名透明 PNG Base64 存 `meta.signatures` | 全屏 Canvas；透明底 PNG data URL 存 `meta.signatures[role]`；PC 回传时迁移至 `meta.signature_images` 供 Word/PDF 嵌入 |
| 通道 A 局域网回传 / 通道 B 离线 ZIP | 同一 JSZip 包：POST `/api/mobile/sync_upload` 或下载 `<record_id>_mobile.zip`；支持 Web Share 时额外提供分享 |
| 断网可开 | Service Worker 预缓存应用壳；自动化验证 HTTPS 注册成功、飞行模式刷新后任务/照片/签名/复查记录完整保留 |

## 验收提醒

- 真实手机必须安装并信任 `siteaudit-local-ca.crt` 后才会出现“已离线就绪”（Chrome/Safari 要求 HTTPS 受信任才允许 Service Worker）；步骤见 `MOBILE_OFFLINE_TEST.md`。
- 开发期自动化在 Chromium 中通过证书忽略参数完成全流程验证；Windows 真机防火墙放行、手机系统 CA 安装与相机硬件唤起需现场人工确认。
