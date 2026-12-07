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
                    "settings_snippet.py", "DEPLOY.md", "server-check.sh"}
        check("all seven files written", expected <= {p.name for p in out.iterdir()})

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
        chk = (out / "server-check.sh").read_text(encoding="utf-8")
        check("server-check.sh checks port, service, domain, folder and the other web server",
              all(x in chk for x in ('ss -ltn', 'list-unit-files "$NAME.service"', "/etc/caddy/Caddyfile",
                                     "sites-enabled", '[ -d "$APP_ROOT" ]', "systemctl is-active --quiet nginx")))
        check("DEPLOY.md runs server-check first and registers the app last",
              docs.index("server-check.sh") < docs.index("git clone") and "/var/www/APPS.tsv" in docs
              and "raw.githubusercontent.com/someone/sample-site/main/deploy/server-check.sh" in docs)
        check("systemd unit isolates the app (NoNewPrivileges, PrivateTmp)",
              "NoNewPrivileges=true" in unit and "PrivateTmp=true" in unit and "MemoryMax" not in unit)
        if bash:
            r = subprocess.run([bash, "-n"], input=chk.encode("utf-8"), capture_output=True)
            check("server-check.sh passes bash syntax check", r.returncode == 0 or print("   ", r.stderr.decode(errors="replace")))

        # ---- Nginx instead of Caddy, with a memory limit
        code, gn = run(HERE / "generate.py", proj, "--name", "nginx-site", "--domain", "example.org,www.example.org",
                       "--repo", "https://github.com/someone/x.git", "--user", "deploy", "--port", "8021",
                       "--proxy", "nginx", "--memory", "512M", "--out", proj / "deploy-nginx")
        ng = (proj / "deploy-nginx" / "nginx.nginx-site.conf").read_text(encoding="utf-8")
        ndocs = (proj / "deploy-nginx" / "DEPLOY.md").read_text(encoding="utf-8")
        check("nginx: server block with both names, proxying to the port",
              code == 0 and "server_name example.org www.example.org;" in ng and "proxy_pass http://127.0.0.1:8021;" in ng)
        check("nginx: forwards the protocol so Django sees HTTPS", "X-Forwarded-Proto $scheme" in ng)
        check("nginx: static served by alias with a trailing slash",
              "alias /var/www/nginx-site/app/staticfiles/;" in ng and "location /static/ {" in ng)
        check("nginx: braces balanced, every directive ends with ;",
              ng.count("{") == ng.count("}") and all(l.strip().endswith((";", "{", "}")) for l in ng.splitlines()
                                                      if l.strip() and not l.strip().startswith("#")))
        check("nginx DEPLOY.md: sites-enabled link, nginx -t before reload, certbot for HTTPS",
              "sites-enabled/nginx-site" in ndocs and ndocs.index("nginx -t") < ndocs.index("reload nginx")
              and "certbot --nginx -d example.org -d www.example.org" in ndocs and "Caddyfile" not in ndocs)
        check("memory limit in the unit", "MemoryMax=512M" in
              (proj / "deploy-nginx" / "nginx-site.service").read_text(encoding="utf-8"))

        # ---- Docker
        code, gd = run(HERE / "generate.py", proj, "--name", "docker-site", "--domain", "example.net",
                       "--repo", "https://github.com/someone/x.git", "--user", "deploy", "--port", "8031",
                       "--runtime", "docker", "--memory", "1G", "--out", proj / "deploy-docker")
        dd = proj / "deploy-docker"
        names = {p.name for p in dd.iterdir()} if dd.exists() else set()
        check("docker: Dockerfile, compose.yaml, entrypoint and dockerignore written, no systemd unit",
              code == 0 and {"Dockerfile", "compose.yaml", "docker-entrypoint.sh", "Dockerfile.dockerignore"} <= names
              and not any(n.endswith(".service") for n in names))
        df = (dd / "Dockerfile").read_text(encoding="utf-8")
        check("docker: image runs as an unprivileged user, Gunicorn on 8000",
              "USER app" in df and '"--bind", "0.0.0.0:8000"' in df and "mysite.wsgi:application" in df)
        comp = (dd / "compose.yaml").read_text(encoding="utf-8")
        check("docker: port published on 127.0.0.1 only", '"127.0.0.1:8031:8000"' in comp)
        check("docker: static, media and the SQLite folder mounted from the host",
              "/var/www/docker-site/static:/app/staticfiles" in comp and "/var/www/docker-site/media:/app/media" in comp
              and "/var/www/docker-site/data:/data" in comp)
        check("docker: build context is the repo root, env file and memory limit set",
              "context: ..\n" in comp and "dockerfile: deploy-docker/Dockerfile" in comp
              and "env_file: /var/www/docker-site/.env" in comp and "mem_limit: 1g" in comp)
        check("docker: .env, .git and the database kept out of the image",
              all(x in (dd / "Dockerfile.dockerignore").read_text(encoding="utf-8").split() for x in (".env", ".git", "db.sqlite3")))
        ep = (dd / "docker-entrypoint.sh").read_text(encoding="utf-8")
        check("docker: entrypoint migrates, collects static, then hands over to Gunicorn",
              ep.index("migrate") < ep.index("collectstatic") < ep.index('exec "$@"'))
        dsh = (dd / "redeploy.sh").read_text(encoding="utf-8")
        check("docker: redeploy rebuilds with its own project name and checks health",
              '-p "docker-site" up -d --build' in dsh and "http_code" in dsh)
        caddy_d = (dd / "Caddyfile.docker-site").read_text(encoding="utf-8")
        check("docker: Caddy serves static from the host folder", "root * /var/www/docker-site/static" in caddy_d)
        snip = (dd / "settings_snippet.py").read_text(encoding="utf-8")
        check("docker: SQLite moved to the mounted folder", "DJANGO_SQLITE_PATH" in snip
              and "DJANGO_SQLITE_PATH=/data/db.sqlite3" in (dd / "env.example").read_text(encoding="utf-8"))
        if bash:
            r1 = subprocess.run([bash, "-n"], input=dsh.encode("utf-8"), capture_output=True)
            r2 = subprocess.run([bash, "-n"], input=ep.encode("utf-8"), capture_output=True)
            check("docker: redeploy.sh and entrypoint pass a syntax check", r1.returncode == 0 and r2.returncode == 0)

        # ---- several apps on one server
        proj2 = tmp / "site2"
        shutil.copytree(proj, proj2)
        cfg = {"defaults": {"user": "deploy", "proxy": "caddy", "memory": "512M"},
               "apps": [{"project": "site", "name": "shop-web", "domain": "shop.example.com",
                         "repo": "https://github.com/someone/shop.git", "port": 8001, "out": "site/deploy-multi"},
                        {"project": "site2", "name": "blog-web", "domain": "blog.example.com",
                         "repo": "https://github.com/someone/blog.git", "port": 8002, "runtime": "docker",
                         "out": "site2/deploy-multi"}]}
        (tmp / "apps.json").write_text(json.dumps(cfg), encoding="utf-8")
        code, gm = run(HERE / "generate.py", "--config", tmp / "apps.json")
        server_md = (tmp / "SERVER.md").read_text(encoding="utf-8") if (tmp / "SERVER.md").exists() else ""
        check("several apps: both generated, SERVER.md lists them by port",
              code == 0 and set(gm.get("apps", {})) == {"shop-web", "blog-web"}
              and server_md.index("shop-web") < server_md.index("blog-web") and "| 8002 | docker |" in server_md)
        check("several apps: one command to update each, memory limits explained",
              "deploy-multi/redeploy.sh   # blog-web" in server_md and "shop-web 512M" in server_md)
        cfg["apps"][1]["port"] = 8001
        cfg["apps"][1]["domain"] = "shop.example.com"
        (tmp / "apps.json").write_text(json.dumps(cfg), encoding="utf-8")
        code, gx = run(HERE / "generate.py", "--config", tmp / "apps.json")
        errs = " ".join(gx.get("errors", []))
        check("several apps: clashing port and domain refused", code == 1 and "same port" in errs and "shop.example.com" in errs)
        cfg["apps"][1].update(port=8002, domain="blog.example.com", proxy="nginx")
        (tmp / "apps.json").write_text(json.dumps(cfg), encoding="utf-8")
        code, gy = run(HERE / "generate.py", "--config", tmp / "apps.json")
        check("several apps: mixing Caddy and Nginx on one server refused",
              code == 1 and "same --proxy" in " ".join(gy.get("errors", [])))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    passed = sum(results)
    print(f"\n{passed}/{len(results)} checks passed.")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):  # print UTF-8 even on a cp1252 Windows console
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
