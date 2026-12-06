#!/usr/bin/env python3
"""Self-test: runs preflight and generate on the bundled sample project and checks the output.

Usage: python selftest.py
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SAMPLE = HERE.parent / "assets" / "sample_project"


def run(*args):
    p = subprocess.run([sys.executable, *map(str, args)], capture_output=True, text=True, encoding="utf-8")
    try:
        return p.returncode, json.loads(p.stdout)
    except json.JSONDecodeError:
        return p.returncode, {"raw": p.stdout + p.stderr}


def working_bash():
    """A bash that actually runs. On Windows, 'bash' can be the WSL launcher in System32, which fails when no
    Linux distribution is installed, so Git for Windows' bash is preferred there."""
    candidates = []
    if sys.platform == "win32" and shutil.which("git"):
        git_root = Path(shutil.which("git")).resolve().parent.parent
        candidates += [git_root / "bin" / "bash.exe", git_root / "usr" / "bin" / "bash.exe"]
    if shutil.which("bash"):
        candidates.append(Path(shutil.which("bash")))
    for c in candidates:
        if not c.exists() or (sys.platform == "win32" and "system32" in str(c).lower()):
            continue
        try:
            if subprocess.run([str(c), "-c", "exit 0"], capture_output=True, timeout=30).returncode == 0:
                return str(c)
        except (OSError, subprocess.SubprocessError):
            continue
    return None


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="django_vps_selftest_"))
    results = []

    def check(name, ok):
        results.append(bool(ok))
        print(f"{'PASS' if ok else 'FAIL'}  {name}")

    try:
        proj = tmp / "site"
        shutil.copytree(SAMPLE, proj)
        (proj / "gitignore.txt").rename(proj / ".gitignore")

        code, pf = run(HERE / "preflight.py", proj)
        det = pf.get("detected", {})
        check("preflight passes on the sample", code == 0 and pf.get("ok"))
        check("detects settings module mysite.settings", det.get("settings_module") == "mysite.settings")
        check("detects WSGI module mysite.wsgi", det.get("wsgi_module") == "mysite.wsgi")
        check("reads STATIC_ROOT folder (staticfiles)", det.get("static_root_rel") == "staticfiles")
        check("reads MEDIA_ROOT folder (media)", det.get("media_root_rel") == "media")

        bad = tmp / "bad"
        shutil.copytree(proj, bad)
        st = bad / "mysite" / "settings.py"
        text = st.read_text(encoding="utf-8")
        text = re.sub(r"^DEBUG = .*$", "DEBUG = True", text, flags=re.M)
        text = re.sub(r"^STATIC_ROOT = .*$", "", text, flags=re.M)
        text = re.sub(r"^ALLOWED_HOSTS = .*$", "ALLOWED_HOSTS = []", text, flags=re.M)
        st.write_text(text, encoding="utf-8")
        (bad / "requirements.txt").write_text("Django==5.2.8\n", encoding="utf-16")
        code, pfb = run(HERE / "preflight.py", bad)
        blk = " ".join(pfb.get("blockers", []))
        check("preflight blocks DEBUG=True", "DEBUG" in blk)
        check("preflight blocks missing STATIC_ROOT", "STATIC_ROOT" in blk)
        check("preflight blocks fixed ALLOWED_HOSTS", "ALLOWED_HOSTS" in blk)
        check("preflight blocks UTF-16 requirements", "UTF-16" in blk)
        code, gb = run(HERE / "generate.py", bad, "--name", "bad-site", "--domain", "example.com",
                       "--repo", "https://example.com/r.git", "--user", "deploy")
        check("generate refuses a project with blockers", code == 1 and not gb.get("ok"))
        code, gr = run(HERE / "generate.py", proj, "--name", "x-site", "--domain", "example.com",
                       "--repo", "https://example.com/r.git", "--user", "root")
        check("generate refuses to run the app as root", code == 1)

        code, g = run(HERE / "generate.py", proj, "--name", "sample-site", "--domain",
                      "example.com,www.example.com", "--repo", "https://github.com/someone/sample-site.git",
                      "--user", "deploy", "--port", "8011")
        check("generate succeeds on the sample", code == 0 and g.get("ok"))
        out = proj / "deploy"
        expected = {"sample-site.service", "Caddyfile.sample-site", "env.example", "redeploy.sh",
                    "settings_snippet.py", "DEPLOY.md"}
        check("all six files written", expected <= {p.name for p in out.iterdir()})

        unit = (out / "sample-site.service").read_text(encoding="utf-8")
        check("unit binds Gunicorn to 127.0.0.1:8011",
              "--bind 127.0.0.1:8011" in unit and "mysite.wsgi:application" in unit)
        check("unit runs as the deploy user and loads the env file",
              "User=deploy" in unit and "EnvironmentFile=/var/www/sample-site/.env" in unit)
        check("unit has Unit, Service and Install sections",
              all(s in unit for s in ("[Unit]", "[Service]", "[Install]")))

        caddy = (out / "Caddyfile.sample-site").read_text(encoding="utf-8")
        check("Caddy block lists both domains", "example.com, www.example.com {" in caddy)
        check("Caddy block proxies to the same port", "reverse_proxy 127.0.0.1:8011" in caddy)
        check("Caddy serves static and media from the checkout",
              "/var/www/sample-site/app/staticfiles" in caddy and "/var/www/sample-site/app/media" in caddy)
        check("Caddy braces are balanced", caddy.count("{") == caddy.count("}"))

        env = (out / "env.example").read_text(encoding="utf-8")
        check("env.example has a placeholder, not a real secret", "CHANGE_ME_SECRET" in env)
        check("env.example sets hosts and CSRF origins",
              "DJANGO_ALLOWED_HOSTS=example.com,www.example.com" in env
              and "https://example.com,https://www.example.com" in env)

        sh = (out / "redeploy.sh").read_text(encoding="utf-8")
        check("redeploy.sh has a health check and fails loudly", "set -euo pipefail" in sh and "http_code" in sh)
        bash = working_bash()
        if bash:   # the script goes in on stdin, so a Windows path never reaches bash
            r = subprocess.run([bash, "-n"], input=sh.encode("utf-8"), capture_output=True)
            check("redeploy.sh passes bash syntax check", r.returncode == 0 or print("   ", r.stderr.decode(errors="replace")))
        else:
            print("SKIP  redeploy.sh bash syntax check (no working bash on this machine)")

        docs = (out / "DEPLOY.md").read_text(encoding="utf-8")
        all_text = unit + caddy + env + sh + docs
        check("no unfilled placeholders", not re.search(r"\{\w+\}|\{\{|\}\}", all_text.replace("%{http_code}", "")))
        check("DEPLOY.md backs up the Caddyfile and validates before reload",
              "Caddyfile.bak" in docs and "caddy validate" in docs)
        check("DEPLOY.md checks the port is free first", "ss -ltn" in docs)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    passed = sum(results)
    print(f"\n{passed}/{len(results)} checks passed.")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):  # print UTF-8 even on a cp1252 Windows console
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
