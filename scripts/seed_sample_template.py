# -*- coding: utf-8 -*-
"""把项目根目录的样例检查表 PDF 解析并保存为内置可复用模板。

用法：python scripts/seed_sample_template.py
可选参数：python scripts/seed_sample_template.py "某检查表.pdf"
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config import DATA_DIR  # noqa: E402
from services.domain import normalize_template  # noqa: E402
from services.parsers import parse_template_file  # noqa: E402
from services.storage import Storage  # noqa: E402


def main() -> None:
    if len(sys.argv) > 1:
        pdf = Path(sys.argv[1])
    else:
        candidates = sorted(ROOT.glob("*.pdf"))
        if not candidates:
            print("未找到样例 PDF，请将路径作为参数传入。")
            sys.exit(1)
        pdf = candidates[0]
    result = parse_template_file(pdf.name, pdf.read_bytes())
    result["name"] = "工序/部门过程监督检查记录（样例）"
    template = normalize_template(result, "tpl_sample_check_record")
    storage = Storage(DATA_DIR)
    saved = storage.save_template(template)
    print(f"已写入内置模板：{DATA_DIR / 'templates' / (saved['template_id'] + '.json')}")
    print(f"检查项 {len(saved['items'])} 个，子问题 {sum(len(i['sub_items']) for i in saved['items'])} 个，满分 {sum(i['max_score'] for i in saved['items'])} 分。")
    for warning in saved.get("warnings", []):
        print("提示：", warning)


if __name__ == "__main__":
    main()
