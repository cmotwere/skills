#!/usr/bin/env python3
"""Self-test: builds a throwaway git repo with planted problems, plus a clean one, and checks the results.

Fake credentials are assembled at runtime so no secret-shaped strings are stored in this skill.
Needs git. Usage: python selftest.py
"""
from __future__ import annotations

import base64
import contextlib
import io
import json
import random
import shutil
import string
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
    lc.run_checks(c)
    return c


RNG = random.Random(42)


def rnd(n: int, chars: str = string.ascii_letters + string.digits) -> str:
    return "".join(RNG.choice(chars) for _ in range(n))


def b64url(obj) -> str:
    return base64.urlsafe_b64encode(json.dumps(obj).encode()).decode().rstrip("=")


HEX = "0123456789abcdef"


def provider_tokens() -> dict:
    """One fake value per provider format, assembled at runtime. Keys are the finding id expected."""
    jwt = lambda role: b64url({"alg": "HS256", "typ": "JWT"}) + "." + b64url({"iss": "supabase", "role": role}) + "." + rnd(43)  # noqa: E731
    return {
        "azure-storage-key": "DefaultEndpointsProtocol=https;AccountName=acme;AccountKey=" + rnd(86) + "==",
        "azure-sas-token": "https://acme.blob.core.windows.net/c/f.csv?sv=2024-11-04&sp=r&se=2027-01-01&sig=" + rnd(43) + "%3D",
        "azure-client-secret": 'CLIENT = "' + rnd(3) + "8Q" + "~" + rnd(34, string.ascii_letters + string.digits + "_.-") + '"',
        "azure-key": 'AZURE_OPENAI_KEY = "' + rnd(32, HEX) + '"',
        "twilio-api-key": "S" + "K" + rnd(32, HEX),
        "twilio-auth-token": 'TWILIO_AUTH_TOKEN = "' + rnd(32, HEX) + '"',
        "sendgrid-key": "S" + "G." + rnd(22) + "." + rnd(43),
        "supabase-secret-key": "sb_" + "secret_" + rnd(32),
        "supabase-access-token": "sb" + "p_" + rnd(40, HEX),
        "supabase-service-role": jwt("service_role"),
        "mailchimp-key": rnd(32, HEX) + "-us" + "21",
        "slack-webhook": "https://hooks.slack.com/" + "services/T0" + rnd(8).upper() + "/B0" + rnd(8).upper() + "/" + rnd(24),
        "discord-webhook": "https://discord.com/api/" + "webhooks/1234567890123456/" + rnd(68),
        "telegram-bot-token": "123456789:" + "AA" + rnd(33),
        "npm-token": "np" + "m_" + rnd(36),
        "huggingface-token": "h" + "f_" + rnd(34),
        "groq-key": "gs" + "k_" + rnd(52),
        "google-oauth-secret": "GOC" + "SPX-" + rnd(28),
        "shopify-token": "shp" + "at_" + rnd(32, HEX),
        "digitalocean-token": "do" + "p_v1_" + rnd(64, HEX),
        "gitlab-token": "gl" + "pat-" + rnd(20),
        "stripe-webhook-secret": "wh" + "sec_" + rnd(32),
    }


def build_providers(root: Path) -> tuple[Path, dict]:
    r = root / "providers"
    r.mkdir()
    git(r, "init", "-q", "-b", "main")
    toks = provider_tokens()
    (r / "keys.py").write_text("".join(f"{k.upper().replace('-', '_')} = '{v}'\n" if "=" not in v[:40] or k.startswith("azure-s")
                                       else v + "\n" for k, v in toks.items()), encoding="utf-8")
    (r / "web.js").write_text(
        f'const supabaseAnon = "{b64url({"alg": "HS256"})}.{b64url({"role": "anon"})}.{rnd(43)}";\n'
        'const maps = "AI' + "za" + rnd(35) + '";\n'
        'const stripeTest = "sk' + "_test_" + rnd(24) + '";\n'
        'const awsDocs = "AK' + 'IAIOSFODNN7' + 'EXAMPLE";\n'
        'const API_TOKEN = "aaaaaaaaaaaa";\nconst PASSWORD = "********";\n', encoding="utf-8")
    (r / "notify.py").write_text("SENDGRID = '" + toks["sendgrid-key"] + "'\n", encoding="utf-8")   # same key twice
    (r / "mail_settings.py").write_text(
        'EMAIL_HOST_PASSWORD = "' + "Gx7#pQ2!" + 'vL9m"\ntoken_type = "bearer_token"\nAUTH_HEADER = "Authorization"\n'
        '__author_email__ = "' + "jane@" + 'acme.io"\nCHALLENGE_PASSWORD = "challengePassword"\n', encoding="utf-8")
    (r / "docs").mkdir()
    (r / "docs" / "setup.md").write_text('Then set password = "' + "Tr0ub4dor" + '&3x"\n', encoding="utf-8")
    (r / "vendored").mkdir()
    (r / "vendored" / "sdk_keys.py").write_text("NPM = '" + "np" + "m_" + rnd(36) + "'\n", encoding="utf-8")
    (r / ".launchcheckignore").write_text("# third-party sample keys\nvendored/ SEC-*\n", encoding="utf-8")
    commit(r, "keys")
    return r, toks


def main_quiet(*argv) -> tuple[int, dict]:
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = lc.main([str(a) for a in argv])
    text = buf.getvalue()
    try:
        summary = json.loads(text[:text.rindex("}") + 1])
    except ValueError:
        summary = {}
    return code, {**summary, "_raw": text}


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

        check("history says when a removed token was removed",
              any("removed in" in f.detail for f in ids.get("HIST-github-token", [])))
        check("current secret says how long it has been in history",
              any("in the git history since commit" in f.detail for f in ids.get("SEC-aws-access-key", [])))

        # --- provider formats and false-positive handling
        prov, toks = build_providers(tmp)
        pc = run(prov)
        pids = {f.id for f in pc.findings}
        missing = [k for k in toks if "SEC-" + k not in pids]
        check(f"{len(toks)} provider formats found (Azure, Twilio, SendGrid, Supabase, ...)",
              not missing or print("   missing:", missing))
        check("Supabase anon key is NOT flagged (public by design)",
              not any(f.file == "web.js" and f.line == 1 for f in pc.findings))
        check("AWS documentation example key is NOT flagged", not any(f.file == "web.js" and f.line == 4 for f in pc.findings))
        check("low-variety and masked values are NOT flagged", not any(f.file == "web.js" and f.line in (5, 6) for f in pc.findings))
        check("Google API key is high, with the restriction note",
              any(f.id == "SEC-google-api-key" and f.severity == "high" and "restricted" in f.detail for f in pc.findings))
        check("Stripe test key is only low", any(f.id == "SEC-stripe-test-key" and f.severity == "low" for f in pc.findings))
        check("password in documentation is only low",
              any(f.id == "SEC-generic-secret" and f.file == "docs/setup.md" and f.severity == "low" for f in pc.findings))
        mail = [f for f in pc.findings if f.file == "mail_settings.py"]
        check("real hard-coded password is high", any(f.line == 1 and f.severity == "high" for f in mail))
        check("names that describe a credential (token_type, AUTH_HEADER, author) are NOT flagged",
              [f.line for f in mail] == [1] or print("   flagged lines:", [f.line for f in mail]))
        sg = [f for f in pc.findings if f.id == "SEC-sendgrid-key"]
        check("same key in two files is one finding listing both", len(sg) == 1 and "notify.py" in sg[0].detail)
        check(".launchcheckignore skips vendored keys",
              not any(f.file.startswith("vendored/") for f in pc.findings) and len(pc.ignored) == 1)

        # --- CI options
        o1 = tmp / "ci1"
        code1, s1 = main_quiet(messy := tmp / "messy", "--history", "--out", o1, "--fail-on", "high")
        check("--fail-on high exits 1 when there are high findings", code1 == 1)
        code2, s2 = main_quiet(messy, "--history", "--out", tmp / "ci2", "--fail-on", "high",
                               "--baseline", o1 / "findings.json")
        check("--baseline: known findings don't fail the build", code2 == 0 and s2.get("new_findings") == 0)
        (messy / "billing.py").write_text("KEY = '" + "sk" + "_live_" + rnd(24) + "'\n", encoding="utf-8")
        commit(messy, "billing")
        code3, s3 = main_quiet(messy, "--history", "--out", tmp / "ci3", "--fail-on", "high",
                               "--baseline", o1 / "findings.json", "--github-annotations", "--sarif", tmp / "ci3" / "r.sarif")
        check("--baseline: a new secret still fails the build", code3 == 1 and s3.get("new_findings") == 1)
        check("--github-annotations prints ::error lines",
              "::error file=billing.py,line=1,title=CRITICAL" in s3["_raw"])
        sarif = json.loads((tmp / "ci3" / "r.sarif").read_text(encoding="utf-8"))
        check("--sarif writes valid SARIF 2.1.0", sarif["version"] == "2.1.0" and len(sarif["runs"][0]["results"]) > 10)
        code4, s4 = main_quiet(messy, "--out", tmp / "ci4", "--diff-base", "HEAD~1", "--fail-on", "high")
        diff = json.loads((tmp / "ci4" / "findings.json").read_text(encoding="utf-8"))["findings"]
        check("--diff-base checks only the changed file and its commits",
              code4 == 1 and {f["file"] for f in diff} == {"billing.py"})
        code5, _ = main_quiet(tmp / "no-such-folder")
        check("missing folder exits 2", code5 == 2)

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
