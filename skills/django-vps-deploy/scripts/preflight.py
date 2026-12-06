#!/usr/bin/env python3
"""Check whether a Django project is ready to deploy to a VPS, without running it.

Finds manage.py, the settings and WSGI modules, and checks the settings and requirements that a
Gunicorn + Caddy deployment depends on. Prints JSON: detected values, blockers and warnings.

Usage:
    python preflight.py PROJECT_DIR
"""
from __future__ import annotations

import ast
import json
import re
import sys
from pathlib import Path

SKIP = {".git", "venv", ".venv", "env", "node_modules", "__pycache__", "site-packages"}


def read(p: Path) -> str:
    raw = p.read_bytes()
    for enc in ("utf-8", "utf-8-sig", "utf-16", "cp1252"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", "replace")


def find_manage(root: Path):
    hits = [p for p in root.rglob("manage.py")
            if not any(s in SKIP for s in p.relative_to(root).parts)]
    return sorted(hits, key=lambda p: len(p.parts))[0] if hits else None


def settings_module_from_manage(manage: Path):
    m = re.search(r"""DJANGO_SETTINGS_MODULE["']\s*,\s*["']([\w.]+)["']""", read(manage))
    return m.group(1) if m else None


def module_path(base: Path, dotted: str):
    p = base.joinpath(*dotted.split("."))
    if p.with_suffix(".py").exists():
        return p.with_suffix(".py")
    if (p / "__init__.py").exists():
        return p / "__init__.py"
    return None


def top_assigns(text: str):
    out = {}
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return out
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for t in node.targets:
                if isinstance(t, ast.Name):
                    out[t.id] = node.value
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.value:
            out[node.target.id] = node.value
    return out


def rel_to_base(node):
    """Folder name from STATIC_ROOT = BASE_DIR / "x" or os.path.join(BASE_DIR, "x")."""
    parts = []
    while isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
        if isinstance(node.right, ast.Constant) and isinstance(node.right.value, str):
            parts.insert(0, node.right.value)
        else:
            return None
        node = node.left
    if parts and isinstance(node, ast.Name):
        return "/".join(parts)
    if isinstance(node, ast.Call) and getattr(node.func, "attr", "") == "join" and node.args:
        consts = [x.value for x in node.args[1:] if isinstance(x, ast.Constant) and isinstance(x.value, str)]
        if consts and len(consts) == len(node.args) - 1:
            return "/".join(consts)
    return None


def uses_env(node) -> bool:
    if node is None:
        return False
    src = ast.dump(node)
    return "environ" in src or "getenv" in src or "config(" in src or "env(" in src.lower()


def main(argv=None) -> int:
    argv = argv if argv is not None else sys.argv[1:]
    if not argv:
        print(__doc__)
        return 2
    root = Path(argv[0]).resolve()
    blockers, warnings, info = [], [], {}

    manage = find_manage(root)
    if not manage:
        print(json.dumps({"ok": False, "blockers": ["No manage.py found under " + str(root)]}, indent=2))
        return 1
    base = manage.parent
    info["manage_py"] = manage.relative_to(root).as_posix()
    info["django_dir"] = base.relative_to(root).as_posix() or "."

    settings_mod = settings_module_from_manage(manage)
    info["settings_module"] = settings_mod
    settings_file = module_path(base, settings_mod) if settings_mod else None
    if not settings_file:
        blockers.append("Could not locate the settings module named in manage.py.")
        text, a = "", {}
    else:
        info["settings_file"] = settings_file.relative_to(root).as_posix()
        text = read(settings_file)
        a = top_assigns(text)
        # settings packages: also read sibling base/production modules for the checks below
        if settings_file.name == "__init__.py" or settings_file.parent.name == "settings":
            for sib in settings_file.parent.glob("*.py"):
                if sib != settings_file:
                    text += "\n" + read(sib)
                    for k, v in top_assigns(read(sib)).items():
                        a.setdefault(k, v)

    wsgi = a.get("WSGI_APPLICATION")
    if isinstance(wsgi, ast.Constant) and isinstance(wsgi.value, str):
        info["wsgi_module"] = wsgi.value.rsplit(".", 1)[0]  # e.g. mysite.wsgi
    elif settings_mod:
        info["wsgi_module"] = settings_mod.split(".")[0] + ".wsgi"
        warnings.append(f"WSGI_APPLICATION not found; assuming {info['wsgi_module']}.")
    if info.get("wsgi_module") and not module_path(base, info["wsgi_module"]):
        blockers.append(f"WSGI module {info['wsgi_module']} not found next to manage.py.")

    # ---- settings checks
    if text:
        dbg = a.get("DEBUG")
        if isinstance(dbg, ast.Constant) and dbg.value is True:
            blockers.append("DEBUG is hard-coded to True. Read it from the environment so production runs with DEBUG off.")
        sk = a.get("SECRET_KEY")
        if isinstance(sk, ast.Constant):
            blockers.append("SECRET_KEY is written in the code. Read it from DJANGO_SECRET_KEY in the environment.")
        ah = a.get("ALLOWED_HOSTS")
        if isinstance(ah, (ast.List, ast.Tuple)) and not uses_env(ah):
            hosts = [e.value for e in ah.elts if isinstance(e, ast.Constant)]
            if "*" in hosts:
                warnings.append("ALLOWED_HOSTS is ['*']. Read the domain from DJANGO_ALLOWED_HOSTS instead.")
            else:
                blockers.append(f"ALLOWED_HOSTS is fixed to {hosts}; the server's domain must be in it. "
                                "Read it from DJANGO_ALLOWED_HOSTS.")
        if "STATIC_ROOT" not in a:
            blockers.append("STATIC_ROOT is not set, so collectstatic has nowhere to put files for Caddy to serve.")
        else:
            info["static_root_set"] = True
            rel = rel_to_base(a["STATIC_ROOT"])
            if rel:
                info["static_root_rel"] = rel
            else:
                warnings.append("Could not read STATIC_ROOT's folder name; pass --static-dir to generate.py.")
        info["static_url"] = a["STATIC_URL"].value if isinstance(a.get("STATIC_URL"), ast.Constant) else "/static/"
        if "MEDIA_ROOT" in a:
            info["media"] = True
            info["media_url"] = a["MEDIA_URL"].value if isinstance(a.get("MEDIA_URL"), ast.Constant) else "/media/"
            rel = rel_to_base(a["MEDIA_ROOT"])
            if rel:
                info["media_root_rel"] = rel
        if "SECURE_PROXY_SSL_HEADER" not in text:
            warnings.append("SECURE_PROXY_SSL_HEADER is not set. Behind Caddy, Django can't tell requests are HTTPS: "
                            "secure cookies and SECURE_SSL_REDIRECT misbehave.")
        if "CSRF_TRUSTED_ORIGINS" not in text:
            warnings.append("CSRF_TRUSTED_ORIGINS is not set. Forms (including admin login) may fail with "
                            "'CSRF verification failed' over HTTPS. Read it from the environment.")
        db = a.get("DATABASES")
        if db is not None and "sqlite3" in ast.dump(db):
            info["database"] = "sqlite"
            warnings.append("Uses SQLite. Fine for a small site, but the database file must live outside the "
                            "git checkout or be git-ignored, and be writable by the service user.")
        elif db is not None:
            info["database"] = "other"

    # ---- requirements
    reqs = sorted(root.glob("requirements*.txt")) + sorted(base.glob("requirements*.txt"))
    if not reqs:
        blockers.append("No requirements.txt found. Create it with: pip freeze > requirements.txt")
    else:
        req = reqs[0]
        info["requirements"] = req.relative_to(root).as_posix()
        raw = req.read_bytes()
        if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
            blockers.append(f"{info['requirements']} is saved as UTF-16; pip on Linux may fail to read it. Re-save as UTF-8.")
        rtext = read(req).lower()
        if not re.search(r"^\s*gunicorn\b", rtext, re.M):
            warnings.append("gunicorn is not in requirements. Add it (pip install gunicorn && pip freeze > requirements.txt), "
                            "or the deploy steps will install it separately.")
        if not re.search(r"^\s*django\b", rtext, re.M):
            warnings.append("Django is not listed in requirements.")
        if "psycopg" not in rtext and info.get("database") == "other" and "postgres" in ast.dump(a.get("DATABASES", ast.Constant(""))):
            blockers.append("Settings use PostgreSQL but no psycopg package is in requirements.")

    # ---- repo hygiene
    gi = root / ".gitignore"
    gtext = read(gi) if gi.exists() else ""
    for pat, why in (("venv", "virtual environment"), (".env", "environment file with secrets"),
                     ("db.sqlite3", "local database")):
        if pat not in gtext:
            warnings.append(f".gitignore doesn't mention {pat} ({why}); it could end up on the server via git.")

    result = {"ok": not blockers, "project": str(root), "detected": info,
              "blockers": blockers, "warnings": warnings}
    print(json.dumps(result, indent=2))
    return 0 if not blockers else 1


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):  # print UTF-8 even on a cp1252 Windows console
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
