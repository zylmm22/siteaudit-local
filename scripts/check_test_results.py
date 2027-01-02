# -*- coding: utf-8 -*-
"""CI quality gate: parse pytest JUnit XML and guard pass/skip baselines.

All runtime output is ASCII so Windows runners with cp1252 consoles cannot hit
UnicodeEncodeError while printing Chinese status text. stdout/stderr are also
reconfigured to UTF-8 with replacement as a defensive fallback for paths.

Usage:
    python scripts/check_test_results.py pytest-results.xml --min-passed 147 --max-skipped 2
"""
from __future__ import annotations

import argparse
import sys
import xml.etree.ElementTree as ET
from pathlib import Path


def _configure_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


def read_counts(xml_path: Path) -> dict[str, int]:
    root = ET.parse(xml_path).getroot()
    suites = [root] if root.tag == "testsuite" else list(root.findall("testsuite"))
    if not suites:
        raise ValueError("JUnit XML contains no testsuite node")
    counts = {"tests": 0, "failures": 0, "errors": 0, "skipped": 0}
    for suite in suites:
        for key in counts:
            counts[key] += int(suite.attrib.get(key, 0) or 0)
    counts["passed"] = counts["tests"] - counts["failures"] - counts["errors"] - counts["skipped"]
    return counts


def main(argv: list[str] | None = None) -> int:
    _configure_stdio()
    parser = argparse.ArgumentParser(description="Check pytest pass/skip baseline from JUnit XML")
    parser.add_argument("junit_xml", type=Path)
    parser.add_argument("--min-passed", type=int, default=147)
    parser.add_argument("--max-skipped", type=int, default=2)
    args = parser.parse_args(argv)
    if not args.junit_xml.is_file():
        print(f"[FAIL] pytest result file not found: {args.junit_xml}")
        return 2
    counts = read_counts(args.junit_xml)
    print(
        f"pytest summary: tests={counts['tests']} passed={counts['passed']} "
        f"failed={counts['failures']} errors={counts['errors']} skipped={counts['skipped']}"
    )
    ok = True
    if counts["failures"] or counts["errors"]:
        print("[FAIL] failing or errored test cases detected")
        ok = False
    if counts["passed"] < args.min_passed:
        print(
            f"[FAIL] passed={counts['passed']} is below baseline {args.min_passed} "
            "(tests removed or newly skipped?)"
        )
        ok = False
    if counts["skipped"] > args.max_skipped:
        print(
            f"[FAIL] skipped={counts['skipped']} exceeds baseline {args.max_skipped} "
            "(missing sample fixtures?)"
        )
        ok = False
    if ok:
        print(f"[OK] passed >= {args.min_passed} and skipped <= {args.max_skipped}")
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
