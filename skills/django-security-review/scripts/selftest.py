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
            ("S07 database password in code (critical once committed to git)",
             has("S07", "critical" if use_git else "high")),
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
            # modern patterns (shop/settings/production.py, orders/api.py)
            ("S02 SECRET_KEY falling back to a literal", any("falls back" in f.title for f in by_id.get("S02", []))),
            ("S01 DEBUG on unless a variable turns it off (medium)", has("S01", "medium", "production.py")),
            ("S03 ALLOWED_HOSTS defaulting to '*'", has("S03", "medium", "production.py")),
            ("S10 MD5 password hasher", has("S10", "high")),
            ("S08 CORS allow-all with credentials is high", has("S08", "high", "production.py")),
            ("S11 session cookie readable by JavaScript", has("S11")),
            ("S12 CSRF_TRUSTED_ORIGINS over plain HTTP", has("S12")),
            ("S13 DRF without default permission classes", has("S13")),
            ("S15 debug toolbar in production apps", has("S15", "low")),
            ("C05 provider-format key is critical once committed",
             any(f.title == "Live API key in the code" and f.severity == ("critical" if use_git else "high")
                 for f in by_id.get("C05", []))),
            ("C05 key masked in the report", not any("AKIAIOSFODNN7EXAMPLE" in f.detail for f in by_id.get("C05", []))),
            ("C07 create(**request.POST) mass assignment", has("C07", "high")),
            ("C08 filter(**request.GET)", has("C08", "medium")),
            ("C09 fields = '__all__' in a serializer", has("C09", file_part="serializers.py")),
            ("C10 verify=False", has("C10")),
            ("C11 random used for a reset token", has("C11")),
            ("C12 SSRF", has("C12", "high")),
            ("C13 path traversal", has("C13", "high")),
            ("C14 request data in HttpResponse", has("C14")),
            ("C15 JWT signature not verified", has("C15", "high")),
            ("U01 admin at /admin/ is low", has("U01", "low")),
            ("every finding has a category, OWASP area and confidence",
             all(f.category and f.owasp and f.confidence for f in findings)),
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
        checks.append(("report has a verdict, fix-first list and categories",
                       "NOT READY for production" in report and "## Fix these first" in report
                       and "## By category" in report and "A03 Injection" in report))
        checks.append(("repeated findings grouped into one item", "C02: SQL built from a string (possible SQL injection) (5 places)"
                       in report))
        checks.append(("report.html written", "Fix these first" in (tmp / "out_vuln" / "report.html").read_text(encoding="utf-8")))
        sarif_path = tmp / "out_vuln" / "r.sarif"
        scan.write_sarif(findings, sarif_path)
        checks.append(("SARIF 2.1.0 written", json.loads(sarif_path.read_text(encoding="utf-8"))["version"] == "2.1.0"))
        # dependency files beyond requirements.txt
        deps = tmp / "deps"
        deps.mkdir()
        (deps / "pyproject.toml").write_text('[project]\ndependencies = ["django>=4.2,<6", "requests"]\n', encoding="utf-8")
        (deps / "Pipfile").write_text('[packages]\ndjango = "==6.0.3"\n', encoding="utf-8")
        dsc = scan.Scanner(deps)
        dsc.check_deps()
        checks.append(("pyproject: Django>=4.2 allows unsupported versions (low)",
                       any(f.id == "D01" and f.severity == "low" and f.file == "pyproject.toml" for f in dsc.findings)))
        checks.append(("Pipfile: Django 6.0 support end noted",
                       any(f.id == "D03" and "April 2027" in f.title for f in dsc.findings)))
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
