#!/usr/bin/env python3
"""Self-test: builds a throwaway git repo with planted problems, plus a clean one, and checks the results.

Fake credentials are assembled at runtime so no secret-shaped strings are stored in this skill.
Needs git. Usage: python selftest.py
"""
from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import launch_check as lc  # noqa: E402


def git(repo, *args):
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)


def commit(repo, msg):
    git(repo, "add", "-A", "-f")
    git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", msg)


def build_messy(root: Path) -> Path:
    r = root / "messy"
    r.mkdir()
    git(r, "init", "-q", "-b", "main")
    git(r, "remote", "add", "origin", "https://github.com/someone/demo-app.git")
    gh_token = "ghp" + "_" + "a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6q7R8"   # fake, 36 chars after prefix
    (r / "deploy.py").write_text(f'TOKEN = "{gh_token}"\n', encoding="utf-8")
    (r / "db.sqlite3").write_bytes(b"SQLite format 3\x00fake")
    commit(r, "first")
    (r / "deploy.py").write_text('import os\nTOKEN = os.environ["DEPLOY_TOKEN"]\n', encoding="utf-8")
    (r / "db.sqlite3").unlink()
    commit(r, "remove token and db")

    aws = "AK" + "IA" + "Q3WZ7K2M9P4R8T1V"
    (r / "config.py").write_text(
        f'AWS_KEY = "{aws}"\nAPI_KEY = "your-api-key-here"\nREGION = "us-east-1"\n'
        'DB_URL = "postgres://admin:' + 'S3cretPass' + '@db.internal:5432/app"\n', encoding="utf-8")
    (r / "app").mkdir()
    (r / "app" / "settings.py").write_text(
        'SECRET_KEY = "django-insecure-' + "q7%m2!r9w@5t#8" + "b4n6$p1z3v0" + '"\nDEBUG = True\n', encoding="utf-8")  # launch-check: ignore (test fixture)
    (r / "app" / "prod_settings.py").write_text(
        'SECRET_KEY = "' + "k3#9vQ!t2Lp8@zR5wN7" + "mX1cB6dF0gH4jK" + '"\n', encoding="utf-8")
    (r / "manage.py").write_text("# django\n", encoding="utf-8")
    (r / ".env").write_text("DB_PASSWORD=" + "hunter2hunter2" + "\n", encoding="utf-8")
    (r / "venv" / "lib").mkdir(parents=True)
    (r / "venv" / "lib" / "site.py").write_text("# venv file\n", encoding="utf-8")
    (r / "run_server.bat").write_text('cd /d "C:\\Users\\jane\\Projects\\demo"\npython manage.py runserver\n', encoding="utf-8")
    (r / "requirements.txt").write_bytes("Django==5.2.8\n".encode("utf-16"))
    (r / "README.md").write_text(
        "```markdown\n# Demo App\n\nA small demo.\n\n## Setup\n\n```bash\n"
        "git clone https://github.com/someoneelse/demo-app.git\n```\n\n"
        "> Add screenshots here\n\n![screenshot](docs/screen.png)\n\n```\n", encoding="utf-8")
    (r / "tests").mkdir()
    (r / "tests" / "test_login.py").write_text('client.login(username="alice", password="' + "pass12345" + '")\n', encoding="utf-8")
    (r / "data.bin").write_bytes(b"\x00" * 11_000_000)
    commit(r, "app")
    return r


def build_clean(root: Path) -> Path:
    r = root / "clean"
    r.mkdir()
    git(r, "init", "-q", "-b", "main")
    git(r, "remote", "add", "origin", "https://github.com/someone/clean-app.git")
    (r / "app.py").write_text('import os\nAPI_KEY = os.environ.get("API_KEY", "")\nprint("hello")\n', encoding="utf-8")
    (r / "requirements.txt").write_text("requests==2.32.3\n", encoding="utf-8")
    (r / ".gitignore").write_text("venv/\n__pycache__/\n.env\n", encoding="utf-8")
    (r / "LICENSE").write_text("MIT License\n", encoding="utf-8")
    (r / "docs").mkdir()
    (r / "docs" / "screen.png").write_bytes(b"\x89PNG fake")
    (r / "README.md").write_text(
        "# Clean App\n\nA tiny example app that prints a greeting. It shows how a small Python project "
        "can be laid out with a README, a license, a gitignore and a pinned requirements file so that "
        "anyone can clone it and run it in under a minute.\n\n![screenshot](docs/screen.png)\n\n"
        "## Setup\n\n```bash\ngit clone https://github.com/someone/clean-app.git\ncd clean-app\n"
        "pip install -r requirements.txt\npython app.py\n```\n\n## License\n\nMIT\n", encoding="utf-8")
    commit(r, "init")
    return r


def run(repo: Path, history=True):
    c = lc.Checker(repo, history)
    c.check_secrets()
    if history:
        c.check_history()
    c.check_files()
    c.check_readme()
    c.check_basics()
    c.check_local_paths()
    return c


def main() -> int:
    if not shutil.which("git"):
        print("git is required for this self-test.")
        return 1
    tmp = Path(tempfile.mkdtemp(prefix="launch_check_selftest_"))
    results = []

    def check(name, ok):
        results.append(bool(ok))
        print(f"{'PASS' if ok else 'FAIL'}  {name}")

    try:
        c = run(build_messy(tmp))
        ids = {}
        for f in c.findings:
            ids.setdefault(f.id, []).append(f)

        def has(fid, sev=None, file_part=None):
            return any((sev is None or f.severity == sev) and (file_part is None or file_part in f.file)
                       for f in ids.get(fid, []))

        check("AWS key in current code (critical)", has("SEC-aws-access-key", "critical", "config.py"))
        check("database URL with password (critical)", has("SEC-db-url-password", "critical"))
        check("placeholder API key is NOT flagged",
              not any("config.py" in f.file and f.line == 2 for f in c.findings if f.id.startswith("SEC-")))
        check("real-looking SECRET_KEY is critical", has("SEC-django-secret-key", "critical", "prod_settings.py"))
        check("django-insecure dev key is only medium", has("SEC-django-secret-key", "medium", "app/settings.py"))
        check("GitHub token found in history only", has("HIST-github-token", "critical", "deploy.py")
              and not has("SEC-github-token"))
        check("deleted database still in history", has("HIST-FILE-database-file", file_part="db.sqlite3"))
        check("committed .env is critical", has("FILE-env-file", "critical"))
        check("committed venv folder", has("FILE-virtualenv", file_part="venv/"))
        check("large file over 10 MB", has("FILE-large", file_part="data.bin"))
        check("README wrapped in a code block", has("DOC-readme-fenced", "high"))
        check("clone URL points at another repo", has("DOC-wrong-clone"))
        check("broken README image link", has("DOC-broken-link", file_part="README.md"))
        check("placeholder text in README", has("DOC-placeholder"))
        check("no license", has("DOC-no-license"))
        check("no .gitignore", has("GIT-no-gitignore"))
        check("UTF-16 requirements file", has("DEP-utf16"))
        check("password in a test file is only low", has("SEC-generic-secret", "low", "tests/test_login.py"))
        check("hard-coded C:\\Users path", has("PATH-local", file_part="run_server.bat"))
        check("secret values are masked in the report",
              not any("Q3WZ7K2M9P4R8T1V" in f.detail or "S3cretPass" in f.detail for f in c.findings))
        out = tmp / "out"
        counts, ready, _, verdict = lc.write_report(c, out)
        check("verdict is NOT READY", not ready and verdict.startswith("NOT READY"))
        check("report.md and findings.json written",
              (out / "report.md").exists() and (out / "findings.json").exists())

        clean = run(build_clean(tmp))
        check("clean repo has no findings", not clean.findings or print("   clean findings:",
                                                                        [f.id for f in clean.findings]))
        _, ready2, _, _ = lc.write_report(clean, tmp / "out2")
        check("clean repo verdict is READY", ready2)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    passed = sum(results)
    print(f"\n{passed}/{len(results)} checks passed.")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):  # print UTF-8 even on a cp1252 Windows console
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
