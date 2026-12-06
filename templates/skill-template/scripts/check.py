#!/usr/bin/env python3
"""Example tool for the skill template: finds TODO/FIXME/HACK comments in a folder.

Replace the rules with your own. Keep the shape: read only, print a JSON summary, write report.md and
findings.json, give every finding a severity, a location and a fix.

Usage:
    python check.py FOLDER [--out DIR]
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

SEVERITIES = ["critical", "high", "medium", "low"]
SKIP_DIRS = {".git", "venv", ".venv", "node_modules", "__pycache__"}
RULES = [
    # (id, severity, regex, title, fix)
    ("T01", "medium", re.compile(r"#\s*(FIXME|HACK)\b"), "FIXME or HACK left in code", "Fix it, or open an issue and link it."),
    ("T02", "low", re.compile(r"#\s*TODO\b"), "TODO left in code", "Do it, or track it in an issue."),
]


def scan(root: Path):
    findings = []
    for p in sorted(root.rglob("*.py")):
        if any(part in SKIP_DIRS for part in p.relative_to(root).parts):
            continue
        for i, line in enumerate(p.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            for rid, sev, rx, title, fix in RULES:
                if rx.search(line):
                    findings.append({"id": rid, "severity": sev, "title": title,
                                     "file": p.relative_to(root).as_posix(), "line": i,
                                     "detail": line.strip()[:120], "fix": fix})
                    break
    return findings


def write_report(findings, out: Path, name: str):
    out.mkdir(parents=True, exist_ok=True)
    counts = {s: sum(1 for f in findings if f["severity"] == s) for s in SEVERITIES}
    (out / "findings.json").write_text(json.dumps({"counts": counts, "findings": findings}, indent=2), encoding="utf-8")
    md = [f"# Report: {name}", "", "| " + " | ".join(s.capitalize() for s in SEVERITIES) + " |",
          "|---|---|---|---|", "| " + " | ".join(str(counts[s]) for s in SEVERITIES) + " |", ""]
    for f in findings:
        md += [f"## {f['id']}: {f['title']}", f"`{f['file']}` line {f['line']}", "", f["detail"], "",
               f"**Fix:** {f['fix']}", ""]
    if not findings:
        md.append("No findings.")
    (out / "report.md").write_text("\n".join(md), encoding="utf-8")
    return counts


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Find TODO/FIXME/HACK comments")
    ap.add_argument("folder")
    ap.add_argument("--out", default="report")
    a = ap.parse_args(argv)
    root = Path(a.folder)
    if not root.is_dir():
        print(json.dumps({"ok": False, "error": f"not a folder: {root}"}))
        return 2
    findings = scan(root)
    counts = write_report(findings, Path(a.out), root.name)
    print(json.dumps({"ok": True, "counts": counts, "report": str(Path(a.out) / "report.md")}, indent=2))
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):  # print UTF-8 even on a cp1252 Windows console
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
