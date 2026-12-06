#!/usr/bin/env python3
"""Self-test: scans a sample project with planted problems and a clean one, and checks each result.

Usage: python selftest.py
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ASSETS = HERE.parent / "assets"
sys.path.insert(0, str(HERE))
import scan  # noqa: E402


def prepare(name: str, tmp: Path, use_git: bool) -> Path:
    dst = tmp / name
    shutil.copytree(ASSETS / name, dst)
    (dst / "gitignore.txt").rename(dst / ".gitignore")
    if (dst / "env.txt").exists():
        (dst / "env.txt").rename(dst / ".env")
        (dst / "db.sqlite3").write_bytes(b"SQLite format 3\x00")
    if use_git:
        for cmd in (["init", "-q"], ["add", "-A", "-f"],
                    ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "x"]):
            subprocess.run(["git", "-C", str(dst), *cmd], check=True, capture_output=True)
    return dst


def run(project: Path, out: Path):
    sc = scan.Scanner(project)
    sc.check_settings()
    sc.check_code()
    sc.check_repo()
    sc.check_deps()
    counts, findings = scan.write_report(sc, out)
    return counts, findings


def main() -> int:
    use_git = shutil.which("git") is not None
    tmp = Path(tempfile.mkdtemp(prefix="django_secreview_selftest_"))
    results = []
    try:
        vuln = prepare("sample_vulnerable", tmp, use_git)
        counts, findings = run(vuln, tmp / "out_vuln")
        by_id = {}
        for f in findings:
            by_id.setdefault(f.id, []).append(f)

        def has(fid, sev=None, file_part=None):
            return any((sev is None or f.severity == sev) and (file_part is None or file_part in f.file)
                       for f in by_id.get(fid, []))

        checks = [
            ("S01 DEBUG=True in base settings (high)", has("S01", "high", "base.py")),
            ("S01 in local.py is downgraded to low", has("S01", "low", "local.py")),
            ("S02 hard-coded SECRET_KEY", has("S02", "high")),
            ("S03 ALLOWED_HOSTS = ['*']", has("S03")),
            ("S04b CsrfViewMiddleware missing", has("S04b", "high")),
            ("S04a SecurityMiddleware missing", has("S04a")),
            ("S05a SESSION_COOKIE_SECURE = False", has("S05a")),
            ("S07 database password in code", has("S07", "high")),
            ("S08 CORS_ALLOW_ALL_ORIGINS", has("S08")),
            ("S09 password validators empty", has("S09")),
            ("C01 @csrf_exempt", has("C01")),
            ("C02 f-string SQL in cursor.execute", any("f\"SELECT" in f.detail for f in by_id.get("C02", []))),
            ("C02 %-formatted .raw()", any(".raw(" in f.detail for f in by_id.get("C02", []))),
            ("C02 parameterised query is NOT flagged",
             not any("%s\", [order_id]" in f.detail for f in by_id.get("C02", []))),
            ("C02 SQL built in a variable, executed later",
             any("on line" in f.detail and "f-string" in f.detail and "cursor.execute(sql)" in f.detail
                 for f in by_id.get("C02", []))),
            ("C02 SQL extended with += inside an if", any("+=" in f.detail for f in by_id.get("C02", []))),
            ("C02 .format() passed to raw()", any(".format()" in f.detail for f in by_id.get("C02", []))),
            ("C02 only constants interpolated is medium",
             any(f.severity == "medium" and "UPPER_CASE" in f.detail for f in by_id.get("C02", []))),
            ("C02 safe query built with += and params is NOT flagged",
             not any("[order_id, True]" in f.detail for f in by_id.get("C02", []))),
            ("C05 password in a test file is only low", has("C05", "low", "tests.py")),
            ("C03 mark_safe on request data", has("C03", file_part="views.py")),
            ("C03 |safe in template", has("C03", file_part="note.html")),
            ("C04 pickle.loads", any("pickle" in f.detail for f in by_id.get("C04", []))),
            ("C04 shell=True", any("shell=True" in f.detail for f in by_id.get("C04", []))),
            ("C05 API key literal", has("C05", file_part="views.py")),
            ("C06 open redirect (both forms)", len(by_id.get("C06", [])) == 2),
            ("D01 Django 4.1 flagged as unsupported", has("D01", "high")),
            ("D01 unpinned dependency not confused with Django",
             not any("cors" in f.detail.lower() for f in by_id.get("D01", []))),
        ]
        if use_git:
            checks += [
                ("R02 committed .env is critical", has("R02", "critical")),
                ("R01 committed db.sqlite3", has("R01", "high")),
            ]
        report = (tmp / "out_vuln" / "report.md").read_text(encoding="utf-8")
        checks.append(("report.md written with a summary table", "| Critical | High |" in report))
        data = json.loads((tmp / "out_vuln" / "findings.json").read_text(encoding="utf-8"))
        checks.append(("findings.json counts match", data["counts"] == counts))

        clean = prepare("sample_clean", tmp, use_git)
        c_counts, c_findings = run(clean, tmp / "out_clean")
        checks.append(("clean sample has no findings",
                       not c_findings or print("   clean findings:", [f.id for f in c_findings])))

        for name, ok in checks:
            results.append(ok)
            print(f"{'PASS' if ok else 'FAIL'}  {name}")
        if not use_git:
            print("NOTE  git not found: repository checks (R01, R02) were skipped")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    passed = sum(results)
    print(f"\n{passed}/{len(results)} checks passed.")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):  # print UTF-8 even on a cp1252 Windows console
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
