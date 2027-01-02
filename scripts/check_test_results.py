# -*- coding: utf-8 -*-
"""CI 质量门禁：解析 pytest JUnit XML，防止核心用例数量下降或静默 skip 增加。

用法：
    python scripts/check_test_results.py pytest-results.xml --min-passed 93 --max-skipped 50
"""
from __future__ import annotations

import argparse
import sys
import xml.etree.ElementTree as ET
from pathlib import Path


def read_counts(xml_path: Path) -> dict[str, int]:
    root = ET.parse(xml_path).getroot()
    suites = [root] if root.tag == "testsuite" else list(root.findall("testsuite"))
    if not suites:
        raise ValueError("JUnit XML 中没有 testsuite 节点")
    counts = {"tests": 0, "failures": 0, "errors": 0, "skipped": 0}
    for suite in suites:
        for key in counts:
            counts[key] += int(suite.attrib.get(key, 0) or 0)
    counts["passed"] = counts["tests"] - counts["failures"] - counts["errors"] - counts["skipped"]
    return counts


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="校验 pytest 结果的通过/跳过数量基线")
    parser.add_argument("junit_xml", type=Path)
    parser.add_argument("--min-passed", type=int, default=93)
    parser.add_argument("--max-skipped", type=int, default=50)
    args = parser.parse_args(argv)
    if not args.junit_xml.is_file():
        print(f"[FAIL] 找不到 pytest 结果文件：{args.junit_xml}")
        return 2
    counts = read_counts(args.junit_xml)
    print(
        f"pytest summary: tests={counts['tests']} passed={counts['passed']} "
        f"failed={counts['failures']} errors={counts['errors']} skipped={counts['skipped']}"
    )
    ok = True
    if counts["failures"] or counts["errors"]:
        print("[FAIL] 存在失败或错误用例")
        ok = False
    if counts["passed"] < args.min_passed:
        print(f"[FAIL] 通过用例数 {counts['passed']} 低于基线 {args.min_passed}（是否有用例被误删或新增 skip？）")
        ok = False
    if counts["skipped"] > args.max_skipped:
        print(f"[FAIL] 跳过用例数 {counts['skipped']} 超过基线 {args.max_skipped}（是否缺少样例夹具？）")
        ok = False
    if ok:
        print(f"[OK] 通过数 >= {args.min_passed} 且跳过数 <= {args.max_skipped}")
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
