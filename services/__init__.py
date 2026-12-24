# -*- coding: utf-8 -*-
"""SiteAudit Local 业务服务层。

各模块职责：
- parsers/    检查表模板解析（PDF / Word / Excel）
- domain.py   记录规范化、编号、NC 自动联动
- storage.py  本地 JSON 文件与图片存储
- archive.py  JSON / XML 自包含归档包导入导出
- docx_exporter.py / pdf_exporter.py  原表样式 Word / PDF 导出
"""
