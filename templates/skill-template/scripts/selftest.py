#!/usr/bin/env python3
"""Self-test: runs the tool on the sample in assets/ and checks each planted case.

Pattern to keep: a PASS/FAIL line per check, a final "N/M checks passed." line, exit code 0 only if all pass,
and at least one check that something which looks similar is NOT flagged.

Usage: python selftest.py
"""
from __future__ import annotations

import shutil
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import check  # noqa: E402

SAMPLE = HERE.parent / "assets" / "sample"


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="skill_template_selftest_"))
    results = []

    def ok(name, cond):
        results.append(bool(cond))
        print(f"{'PASS' if cond else 'FAIL'}  {name}")

    try:
        findings = check.scan(SAMPLE)
        ids = [(f["id"], f["file"]) for f in findings]
        ok("FIXME found (medium)", ("T01", "app.py") in ids)
        ok("TODO found (low)", ("T02", "app.py") in ids)
        ok("the word 'todo' in a string is NOT flagged", not any(f["line"] == 7 for f in findings))
        counts = check.write_report(findings, tmp / "out", "sample")
        ok("report.md and findings.json written", (tmp / "out" / "report.md").exists() and counts["medium"] == 1)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    passed = sum(results)
    print(f"\n{passed}/{len(results)} checks passed.")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):  # print UTF-8 even on a cp1252 Windows console
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
