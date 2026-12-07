#!/usr/bin/env python3
"""Static security review of a Django project.

Reads the project's files and never runs or imports them. Prints a JSON summary and writes
findings.json and report.md to the output folder.

Usage:
    python scan.py PROJECT_DIR [--out OUT_DIR] [--fail-on critical|high|medium|low] [--sarif FILE]

Writes report.md, report.html and findings.json. Every finding has a severity, a category, an OWASP
Top 10 (2021) mapping and a confidence (certain, likely, or needs review).
"""
from __future__ import annotations

import argparse
import ast
import html
import json
import re
import subprocess
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path

SEVERITIES = ["critical", "high", "medium", "low"]
SKIP_DIRS = {
    ".git", "venv", ".venv", "env", ".env", "node_modules", "__pycache__", "site-packages",
    "staticfiles", "static_root", "dist", "build", ".tox", ".mypy_cache", ".pytest_cache",
}
# Settings files whose name says they are for development or tests: findings there are downgraded.
DEV_HINTS = {"dev", "develop", "development", "local", "test", "tests", "testing", "ci"}
OLDEST_SUPPORTED_DJANGO = (5, 2)  # check https://www.djangoproject.com/download/#supported-versions
# End of security support for the supported series (from djangoproject.com, December 2026).
SUPPORT_ENDS = {(5, 2): "April 2028", (6, 0): "April 2027", (6, 1): "December 2027"}
NEWEST_KNOWN_DJANGO = (6, 1)

# id prefix or id -> (category, OWASP Top 10 2021, confidence)
RULE_META = {
    "S01": ("Configuration", "A05 Security Misconfiguration", "certain"),
    "S02": ("Secrets", "A02 Cryptographic Failures", "certain"),
    "S03": ("Configuration", "A05 Security Misconfiguration", "certain"),
    "S04": ("Configuration", "A05 Security Misconfiguration", "certain"),
    "S05": ("Transport security", "A02 Cryptographic Failures", "certain"),
    "S06": ("Transport security", "A02 Cryptographic Failures", "certain"),
    "S07": ("Secrets", "A07 Identification and Authentication Failures", "certain"),
    "S08": ("Access control", "A01 Broken Access Control", "certain"),
    "S09": ("Authentication", "A07 Identification and Authentication Failures", "certain"),
    "S10": ("Authentication", "A02 Cryptographic Failures", "certain"),
    "S11": ("Configuration", "A05 Security Misconfiguration", "certain"),
    "S12": ("Access control", "A01 Broken Access Control", "certain"),
    "S13": ("Access control", "A01 Broken Access Control", "certain"),
    "S14": ("Configuration", "A08 Software and Data Integrity Failures", "certain"),
    "S15": ("Configuration", "A05 Security Misconfiguration", "certain"),
    "S16": ("Configuration", "A05 Security Misconfiguration", "certain"),
    "S00": ("Configuration", "A05 Security Misconfiguration", "certain"),
    "U01": ("Configuration", "A05 Security Misconfiguration", "certain"),
    "C01": ("Access control", "A01 Broken Access Control", "needs review"),
    "C02": ("Injection", "A03 Injection", "likely"),
    "C03": ("Injection", "A03 Injection", "needs review"),
    "C04": ("Injection", "A08 Software and Data Integrity Failures", "needs review"),
    "C05": ("Secrets", "A07 Identification and Authentication Failures", "likely"),
    "C06": ("Access control", "A01 Broken Access Control", "likely"),
    "C07": ("Access control", "A01 Broken Access Control", "likely"),
    "C08": ("Access control", "A01 Broken Access Control", "needs review"),
    "C09": ("Access control", "A01 Broken Access Control", "needs review"),
    "C10": ("Transport security", "A02 Cryptographic Failures", "likely"),
    "C11": ("Authentication", "A02 Cryptographic Failures", "needs review"),
    "C12": ("Injection", "A10 Server-Side Request Forgery", "likely"),
    "C13": ("Injection", "A01 Broken Access Control", "likely"),
    "C14": ("Injection", "A03 Injection", "likely"),
    "C15": ("Authentication", "A07 Identification and Authentication Failures", "likely"),
    "C16": ("Injection", "A05 Security Misconfiguration", "needs review"),
    "R01": ("Repository", "A05 Security Misconfiguration", "certain"),
    "R02": ("Secrets", "A05 Security Misconfiguration", "certain"),
    "R03": ("Repository", "A05 Security Misconfiguration", "certain"),
    "R04": ("Repository", "A05 Security Misconfiguration", "certain"),
    "D01": ("Dependencies", "A06 Vulnerable and Outdated Components", "certain"),
    "D02": ("Dependencies", "A06 Vulnerable and Outdated Components", "certain"),
    "D03": ("Dependencies", "A06 Vulnerable and Outdated Components", "certain"),
}
PROVIDER_KEY = re.compile(r"AKIA[0-9A-Z]{16}|sk_live_[0-9a-zA-Z]{10,}|sk-ant-[0-9a-zA-Z_-]{10,}|ghp_[0-9a-zA-Z]{30,}|"
                          r"github_pat_[0-9A-Za-z_]{30,}|xox[abposr]-[0-9A-Za-z-]{10,}|SG\.[\w-]{22}\.[\w-]{43}|"
                          r"AIza[0-9A-Za-z_-]{35}|sk-(?:proj-)?[A-Za-z0-9_-]{32,}")
WEAK_HASHERS = re.compile(r"MD5|SHA1|Unsalted|Crypt", re.I)

REQUIRED_MIDDLEWARE = {
    "django.middleware.security.SecurityMiddleware": ("medium", "S04a"),
    "django.middleware.csrf.CsrfViewMiddleware": ("high", "S04b"),
    "django.middleware.clickjacking.XFrameOptionsMiddleware": ("medium", "S04c"),
}


@dataclass
class Finding:
    id: str
    severity: str
    title: str
    file: str
    line: int
    detail: str
    fix: str
    notes: list = field(default_factory=list)
    category: str = ""
    owasp: str = ""
    confidence: str = ""


# ---------- SQL tracing (AST) ----------
SQL_SINKS = {"execute", "executemany", "raw", "extra", "RawSQL"}
SQL_WORDS = re.compile(r"(?i)\b(select|insert|update|delete|where|from|order\s+by|values|join|limit)\b")


class SqlTracer(ast.NodeVisitor):
    """Finds SQL text built from dynamic values that reaches execute()/raw()/extra()/RawSQL(),
    directly or through variables assigned earlier in the same function (or module)."""

    def __init__(self, lines):
        self.lines = lines
        self.hits = []  # (sink_line, built_line, how, severity, snippet)
        self.scopes = [{}]

    # --- classify an expression: None = safe/unknown, else (line, how, constants_only)
    def dynamic(self, node):
        if isinstance(node, ast.JoinedStr):
            vals = [v.value for v in node.values if isinstance(v, ast.FormattedValue)]
            if vals:
                return (node.lineno, "an f-string", all(self.is_const_name(v) for v in vals))
            return None
        if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Mod)):
            left_str = self.stringy(node.left)
            if isinstance(node.op, ast.Mod) and left_str and not self.is_literal(node.right):
                return (node.lineno, "%-formatting", self.consts_only(node.right))
            if isinstance(node.op, ast.Add) and (left_str or self.stringy(node.right)):
                parts = [node.left, node.right]
                if any(self.dynamic(x) or (not self.is_literal(x)) for x in parts):
                    inner = [self.dynamic(x) for x in parts]
                    consts = all((d is None and (self.is_literal(x) or self.is_const_name(x))) or (d and d[2])
                                 for x, d in zip(parts, inner))
                    return (node.lineno, "string concatenation (+)", consts)
            return None
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "format" \
                and self.stringy(node.func.value):
            args = list(node.args) + [k.value for k in node.keywords]
            if args and not all(self.is_literal(a) for a in args):
                return (node.lineno, ".format()", all(self.is_literal(a) or self.is_const_name(a) for a in args))
            return None
        if isinstance(node, ast.Name):
            return self.lookup(node.id)
        return None

    def stringy(self, node):
        return (isinstance(node, ast.Constant) and isinstance(node.value, str)) or isinstance(node, ast.JoinedStr) \
            or (isinstance(node, ast.Name) and self.lookup(node.id) is not None) \
            or (isinstance(node, ast.BinOp) and self.dynamic(node) is not None)

    @staticmethod
    def is_literal(node):
        return isinstance(node, ast.Constant) or (isinstance(node, (ast.Tuple, ast.List)) and
                                                  all(isinstance(e, ast.Constant) for e in node.elts))

    @staticmethod
    def is_const_name(node):
        return isinstance(node, ast.Name) and node.id.isupper() and len(node.id) > 1

    def consts_only(self, node):
        if isinstance(node, (ast.Tuple, ast.List)):
            return all(self.is_literal(e) or self.is_const_name(e) for e in node.elts)
        return self.is_const_name(node)

    def lookup(self, name):
        if name.startswith("__"):
            return None
        for scope in reversed(self.scopes):
            if name in scope:
                return scope[name]
        return None

    # --- scopes and assignments
    def visit_FunctionDef(self, node):
        self.scopes.append({"__start__": node.lineno})
        self.generic_visit(node)
        self.scopes.pop()

    visit_AsyncFunctionDef = visit_FunctionDef

    def visit_Assign(self, node):
        self.generic_visit(node)
        d = self.dynamic(node.value)
        for t in node.targets:
            if isinstance(t, ast.Name):
                if d:
                    self.scopes[-1][t.id] = d
                else:
                    self.scopes[-1].pop(t.id, None)

    def visit_AnnAssign(self, node):
        self.generic_visit(node)
        if isinstance(node.target, ast.Name) and node.value is not None:
            d = self.dynamic(node.value)
            if d:
                self.scopes[-1][node.target.id] = d
            else:
                self.scopes[-1].pop(node.target.id, None)

    def visit_AugAssign(self, node):
        self.generic_visit(node)
        if isinstance(node.target, ast.Name) and isinstance(node.op, ast.Add):
            prev = self.lookup(node.target.id)
            d = self.dynamic(node.value)
            if d or (prev and not self.is_literal(node.value)):
                consts = (d[2] if d else self.is_literal(node.value) or self.is_const_name(node.value)) and (prev[2] if prev else True)
                self.scopes[-1][node.target.id] = (node.lineno, "string concatenation (+=)", consts)
            elif prev is None and isinstance(node.value, ast.Name) and not self.is_const_name(node.value):
                pass

    # --- sinks
    def visit_Call(self, node):
        self.generic_visit(node)
        f = node.func
        name = f.attr if isinstance(f, ast.Attribute) else (f.id if isinstance(f, ast.Name) else "")
        if name not in SQL_SINKS:
            return
        cands = []
        if name == "extra":
            for k in node.keywords:
                if k.arg in ("where", "select", "tables") and isinstance(k.value, (ast.List, ast.Tuple, ast.Dict)):
                    cands += list(k.value.values if isinstance(k.value, ast.Dict) else k.value.elts)
        else:
            if node.args:
                cands.append(node.args[0])
            cands += [k.value for k in node.keywords if k.arg in ("sql", "raw_query", "query")]
        for c in cands:
            d = self.dynamic(c)
            if not d:
                continue
            built_line, how, consts = d
            # skip things that clearly aren't SQL (e.g. a shell execute) unless the text looks like SQL
            start = next((sc["__start__"] for sc in reversed(self.scopes) if "__start__" in sc), 1)
            src = " ".join(self.lines[max(0, start - 1): node.end_lineno or node.lineno])
            if name in ("execute", "executemany") and not SQL_WORDS.search(src) and isinstance(c, ast.Name):
                continue
            self.hits.append((node.lineno, built_line, how, "medium" if consts else "high",
                              self.lines[node.lineno - 1].strip()[:140], name))


class Scanner:
    def __init__(self, root: Path):
        self.root = root.resolve()
        self.findings: list[Finding] = []
        self.files_scanned = 0
        self.tracked = self._git_tracked()

    # ---------- helpers ----------
    def rel(self, p: Path) -> str:
        return p.resolve().relative_to(self.root).as_posix()

    def add(self, fid, sev, title, path, line, detail, fix, downgrade=False, committed_secret=False, confidence=None):
        notes = []
        if downgrade and sev in ("critical", "high", "medium"):
            notes.append("Found in a settings file named for development or tests; lower risk if it is never used in production.")
            sev = "low"
        elif committed_secret and self.tracked is not None and path in self.tracked:
            # a real credential committed to git is exposed to everyone who has ever cloned the repo
            notes.append("This file is committed to git, so the value is in the history: rotate it, removing it isn't enough.")
            sev = "critical"
        cat, owasp, conf = RULE_META.get(fid, RULE_META.get(fid[:3], ("Other", "", "needs review")))
        self.findings.append(Finding(fid, sev, title, path, line, detail, fix, notes, cat, owasp, confidence or conf))

    def _git_tracked(self):
        if not (self.root / ".git").exists():
            return None
        try:
            out = subprocess.run(["git", "-C", str(self.root), "ls-files"], capture_output=True,
                                 text=True, timeout=30, check=True, encoding="utf-8").stdout
            return set(out.splitlines())
        except (OSError, subprocess.SubprocessError):
            return None

    def iter_files(self, suffixes):
        for p in self.root.rglob("*"):
            if any(part in SKIP_DIRS for part in p.relative_to(self.root).parts[:-1]):
                continue
            if p.is_file() and p.suffix in suffixes:
                yield p

    @staticmethod
    def read(p: Path) -> str:
        raw = p.read_bytes()
        for enc in ("utf-8", "utf-8-sig", "utf-16", "cp1252"):
            try:
                return raw.decode(enc)
            except UnicodeDecodeError:
                continue
        return raw.decode("utf-8", "replace")

    # ---------- settings ----------
    def settings_files(self):
        found = []
        for p in self.iter_files({".py"}):
            if "migrations" in p.parts:
                continue
            name = p.name.lower()
            text = self.read(p)
            if name == "settings.py" or (p.parent.name == "settings" and name != "__init__.py") \
                    or ("INSTALLED_APPS" in text and "MIDDLEWARE" in text):
                found.append((p, text))
        return found

    def check_settings(self):
        files = self.settings_files()
        if not files:
            self.add("S00", "low", "No Django settings file found", ".", 0,
                     "Could not find settings.py or a settings package, so settings checks were skipped.",
                     "Run the scan on the folder that contains manage.py.")
            return
        all_text = "\n".join(text for _, text in files)
        for path, text in files:
            rel = self.rel(path)
            dev = bool(set(re.split(r"[_\-.]", path.stem.lower())) & DEV_HINTS)
            try:
                tree = ast.parse(text)
            except SyntaxError as e:
                self.add("S00", "low", "Settings file could not be parsed", rel, e.lineno or 0,
                         str(e), "Fix the syntax error, then scan again.")
                continue
            assigns = {}
            for node in tree.body:
                if isinstance(node, ast.Assign):
                    for t in node.targets:
                        if isinstance(t, ast.Name):
                            assigns[t.id] = node
                elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
                    assigns[node.target.id] = node
            self._settings_checks(rel, assigns, dev, text, all_text)

    @staticmethod
    def env_default(node):
        """The literal default of os.environ.get('X', d), os.getenv('X', d), config('X', default=d),
        env('X', default=d) or env.str/bool('X', default=d), looking through .lower(), .split(), str() and so on."""
        while isinstance(node, ast.Call):
            f = node.func
            name = f.attr if isinstance(f, ast.Attribute) else (f.id if isinstance(f, ast.Name) else "")
            src = ast.unparse(f) if hasattr(ast, "unparse") else name
            if name in ("get", "getenv") and ("environ" in src or name == "getenv") and len(node.args) >= 2:
                return node.args[1] if isinstance(node.args[1], ast.Constant) else None
            if name in ("config", "env", "str", "bool", "get_env", "getenv") or src.startswith("env."):
                d = next((k.value for k in node.keywords if k.arg == "default"), None)
                if d is not None:
                    return d if isinstance(d, ast.Constant) else None
            if isinstance(f, ast.Attribute):   # os.environ.get(...).lower() / .split(",")
                node = f.value
            elif node.args:                    # str(...), bool(...), int(...)
                node = node.args[0]
            else:
                return None
        return None

    def debug_on_by_default(self, v):
        if isinstance(v, ast.Compare) and len(v.ops) == 1:
            d = self.env_default(v.left)
            if d is None or not isinstance(d.value, (str, bool, int)):
                return False
            dv = str(d.value).lower()
            comp = v.comparators[0]
            if isinstance(v.ops[0], ast.Eq) and isinstance(comp, ast.Constant):
                return dv == str(comp.value).lower()
            if isinstance(v.ops[0], ast.In) and isinstance(comp, (ast.Tuple, ast.List, ast.Set)):
                return any(isinstance(e, ast.Constant) and dv == str(e.value).lower() for e in comp.elts)
            return False
        d = self.env_default(v) if isinstance(v, ast.Call) else None
        return d is not None and (d.value is True or str(d.value).lower() in ("true", "1", "yes", "on"))

    def _settings_checks(self, rel, a, dev, text, all_text=""):
        def val(name):
            n = a.get(name)
            return (n.value, n.lineno) if n is not None else (None, 0)

        v, ln = val("DEBUG")
        if isinstance(v, ast.Constant) and v.value is True:
            self.add("S01", "high", "DEBUG is hard-coded to True", rel, ln,
                     "With DEBUG on, any error page shows settings, file paths and code to visitors.",
                     "DEBUG = os.environ.get('DJANGO_DEBUG', '') == '1'  # off unless set", downgrade=dev)
        elif v is not None and self.debug_on_by_default(v):
            self.add("S01", "medium", "DEBUG is on unless an environment variable turns it off", rel, ln,
                     "If the variable is missing on the server (a new host, a typo), the site runs with DEBUG on and "
                     "error pages show settings and code.",
                     "DEBUG = os.environ.get('DJANGO_DEBUG', '') == '1'  # off unless explicitly set", downgrade=dev)

        v, ln = val("SECRET_KEY")
        if isinstance(v, ast.Constant) and isinstance(v.value, str) and v.value:
            insecure = v.value.startswith("django-insecure-")
            self.add("S02", "high", "SECRET_KEY is written in the code", rel, ln,
                     ("It is the default development key from startproject. " if insecure else "")
                     + "Anyone with the code can forge sessions, password reset links and signed data.",
                     "SECRET_KEY = os.environ['DJANGO_SECRET_KEY']  # then generate a new key; "
                     "the old one is in your git history", downgrade=dev, committed_secret=not insecure)
        elif v is not None:
            d = self.env_default(v)
            if d is not None and isinstance(d.value, str) and len(d.value) >= 10:
                self.add("S02", "high", "SECRET_KEY falls back to a key written in the code", rel, ln,
                         "If the environment variable is ever missing, the site silently uses a key anyone with the code "
                         "knows, and can then forge sessions and password reset links.",
                         "SECRET_KEY = os.environ['DJANGO_SECRET_KEY']  # fail loudly instead of falling back",
                         downgrade=dev)

        v, ln = val("ALLOWED_HOSTS")
        star = isinstance(v, (ast.List, ast.Tuple)) and any(isinstance(e, ast.Constant) and e.value == "*" for e in v.elts)
        d = self.env_default(v) if isinstance(v, ast.Call) else None
        if star or (d is not None and isinstance(d.value, str) and "*" in d.value.split(",")):
            self.add("S03", "medium", "ALLOWED_HOSTS accepts any host" + ("" if star else " unless a variable is set"),
                     rel, ln, "'*' disables Host header validation, which enables cache poisoning and "
                     "password-reset link attacks.",
                     "ALLOWED_HOSTS = os.environ.get('DJANGO_ALLOWED_HOSTS', '').split(',')", downgrade=dev)

        v, ln = val("PASSWORD_HASHERS")
        if isinstance(v, (ast.List, ast.Tuple)) and v.elts and isinstance(v.elts[0], ast.Constant) \
                and WEAK_HASHERS.search(str(v.elts[0].value)):
            self.add("S10", "high", "Passwords are hashed with a weak algorithm", rel, ln,
                     f"The first entry of PASSWORD_HASHERS ({v.elts[0].value.rsplit('.', 1)[-1]}) is used for every new "
                     "password; it can be cracked quickly if the database leaks.",
                     "Remove PASSWORD_HASHERS to use Django's default (PBKDF2), or put Argon2PasswordHasher first.",
                     downgrade=dev)

        for name, fid, title, why in (
                ("SESSION_COOKIE_HTTPONLY", "S11", "Session cookie readable by JavaScript",
                 "Any XSS bug can then steal users' sessions."),
                ("SECURE_CONTENT_TYPE_NOSNIFF", "S16", "X-Content-Type-Options header turned off",
                 "Browsers may treat uploaded files as scripts.")):
            v, ln = val(name)
            if isinstance(v, ast.Constant) and v.value is False:
                self.add(fid, "medium" if fid == "S11" else "low", title, rel, ln, f"{name} = False. {why}",
                         f"Delete the {name} line (the default is safe).", downgrade=dev)
        for name in ("SESSION_COOKIE_SAMESITE", "CSRF_COOKIE_SAMESITE"):
            v, ln = val(name)
            if isinstance(v, ast.Constant) and (v.value is None or str(v.value).lower() == "none"):
                self.add("S16", "low", f"{name} is None", rel, ln,
                         "Cookies are sent with requests from other sites, weakening CSRF protection.",
                         f"{name} = 'Lax'  # Django's default", downgrade=dev)

        v, ln = val("CSRF_TRUSTED_ORIGINS")
        if isinstance(v, (ast.List, ast.Tuple)):
            bad = [e.value for e in v.elts if isinstance(e, ast.Constant) and isinstance(e.value, str) and (
                (e.value.startswith("http://") and not re.match(r"http://(localhost|127\.0\.0\.1)", e.value))
                or re.fullmatch(r"https?://\*", e.value))]
            if bad:
                self.add("S12", "medium", "CSRF_TRUSTED_ORIGINS trusts plain HTTP or any site", rel, ln,
                         f"Trusted: {', '.join(bad[:3])}. Forms posted from these origins skip the CSRF origin check.",
                         "List only your own HTTPS origins, e.g. CSRF_TRUSTED_ORIGINS = ['https://shop.example.com']",
                         downgrade=dev)

        v, ln = val("SESSION_SERIALIZER")
        if isinstance(v, ast.Constant) and "pickle" in str(v.value).lower():
            self.add("S14", "high", "Sessions are stored with pickle", rel, ln,
                     "If the secret key leaks, an attacker can craft a session that runs code on the server.",
                     "Delete SESSION_SERIALIZER to use the default JSONSerializer.", downgrade=dev)

        apps, ln_apps = val("INSTALLED_APPS")
        app_names = {e.value for e in apps.elts if isinstance(e, ast.Constant)} if isinstance(apps, (ast.List, ast.Tuple)) else set()
        if not dev and "debug_toolbar" in app_names:
            self.add("S15", "low", "django-debug-toolbar is in the main INSTALLED_APPS", rel, ln_apps,
                     "It shows SQL, settings and request data. It only appears for INTERNAL_IPS with DEBUG on, but it "
                     "belongs in development settings.",
                     "Add it in your development settings file only.")
        if not dev and "rest_framework" in app_names:
            rf = re.search(r"REST_FRAMEWORK\s*=\s*\{(.*?)\n\}", all_text, re.S)
            body = rf.group(1) if rf else ""
            if "DEFAULT_PERMISSION_CLASSES" not in body or "AllowAny" in re.search(
                    r"DEFAULT_PERMISSION_CLASSES[^\]\)]*", body).group(0):
                self.add("S13", "medium", "API views are public unless each one says otherwise", rel, ln_apps,
                         "Django REST framework's default permission is AllowAny, and REST_FRAMEWORK doesn't change it, "
                         "so any view that forgets permission_classes is open to everyone.",
                         "REST_FRAMEWORK = {'DEFAULT_PERMISSION_CLASSES': ['rest_framework.permissions.IsAuthenticated']}"
                         "  # then open up public views one by one")

        v, ln = val("MIDDLEWARE")
        if isinstance(v, (ast.List, ast.Tuple)):
            present = {e.value for e in v.elts if isinstance(e, ast.Constant)}
            for mw, (sev, fid) in REQUIRED_MIDDLEWARE.items():
                if mw not in present:
                    self.add(fid, sev, f"{mw.rsplit('.', 1)[1]} is missing from MIDDLEWARE", rel, ln,
                             f"{mw} is not enabled.", f"Add '{mw}' back to MIDDLEWARE "
                             "(see the default order in a new startproject).", downgrade=dev)

        if not dev and ("INSTALLED_APPS" in a or "MIDDLEWARE" in a):
            for name, fid in (("SESSION_COOKIE_SECURE", "S05a"), ("CSRF_COOKIE_SECURE", "S05b")):
                v, ln = val(name)
                explicit_false = isinstance(v, ast.Constant) and v.value is False
                if explicit_false or name not in text:
                    self.add(fid, "medium", f"{name} is not set", rel, 0,
                             "Cookies may be sent over plain HTTP, where they can be intercepted.",
                             f"{name} = not DEBUG  # True in production behind HTTPS")
            if "SECURE_SSL_REDIRECT" not in text and "SECURE_HSTS_SECONDS" not in text:
                self.add("S06", "low", "No HTTPS enforcement settings", rel, 0,
                         "Neither SECURE_SSL_REDIRECT nor SECURE_HSTS_SECONDS is set. Fine if your web "
                         "server (Caddy, Nginx) already redirects to HTTPS.",
                         "SECURE_SSL_REDIRECT = not DEBUG\nSECURE_HSTS_SECONDS = 0 if DEBUG else 3600  "
                         "# raise once HTTPS is stable")

        v, ln = val("DATABASES")
        if isinstance(v, ast.Dict):
            for node in ast.walk(v):
                if isinstance(node, ast.Dict):
                    for k, val_node in zip(node.keys, node.values):
                        if isinstance(k, ast.Constant) and k.value == "PASSWORD" and \
                                isinstance(val_node, ast.Constant) and isinstance(val_node.value, str) \
                                and val_node.value:
                            self.add("S07", "high", "Database password is written in the code", rel,
                                     val_node.lineno, "The database password is a literal string.",
                                     "'PASSWORD': os.environ['DB_PASSWORD']", downgrade=dev, committed_secret=True)

        cred, _ = val("CORS_ALLOW_CREDENTIALS")
        with_cookies = isinstance(cred, ast.Constant) and cred.value is True
        for name in ("CORS_ALLOW_ALL_ORIGINS", "CORS_ORIGIN_ALLOW_ALL"):
            v, ln = val(name)
            if isinstance(v, ast.Constant) and v.value is True:
                self.add("S08", "high" if with_cookies else "medium",
                         f"{name} is True" + (" with CORS_ALLOW_CREDENTIALS" if with_cookies else ""), rel, ln,
                         "Any website can call your API from a visitor's browser"
                         + (", with the visitor's cookies, so it can act as them." if with_cookies else "."),
                         "CORS_ALLOWED_ORIGINS = ['https://your-frontend.example']", downgrade=dev)

        v, ln = val("AUTH_PASSWORD_VALIDATORS")
        if isinstance(v, (ast.List, ast.Tuple)) and not v.elts:
            self.add("S09", "low", "Password validation is turned off", rel, ln,
                     "AUTH_PASSWORD_VALIDATORS is empty, so users can choose passwords like '123'.",
                     "Restore the four default validators from a new startproject.", downgrade=dev)

    # ---------- code ----------
    CODE_RULES = [
        ("C01", "medium", "View is exempt from CSRF protection",
         re.compile(r"@csrf_exempt\b"),
         "Forms posting to this view are not protected against cross-site request forgery.",
         "Remove @csrf_exempt. For a JSON API, use token authentication instead."),
        ("C02", "high", "SQL built from a string (possible SQL injection)",
         re.compile(r"""(\.raw|\.extra|\.execute|RawSQL)\(\s*(f["']|["'][^"']*["']\s*(%|\+|\.format\())"""),
         "Values are put into the SQL text directly instead of being passed as parameters.",
         "cursor.execute('SELECT ... WHERE id = %s', [user_id])  # pass values as params"),
        ("C03", "medium", "Auto-escaping is bypassed",
         re.compile(r"mark_safe\(\s*(?![\"'])|\|\s*safe\b|\{%\s*autoescape\s+off\s*%\}"),
         "Content is marked safe, so any user input in it can run as script (XSS).",
         "Escape user content with format_html(), or keep auto-escaping on."),
        ("C04", "high", "Dangerous function call",
         re.compile(r"(?<![\w.])(eval|exec)\(|pickle\.loads?\(|yaml\.load\((?![^)]*SafeLoader)|shell\s*=\s*True|"
                    r"marshal\.loads?\(|jsonpickle\.decode\(|dill\.loads?\("),
         "This can run arbitrary code if any part of the input comes from a user.",
         "Use ast.literal_eval, json, yaml.safe_load, or subprocess with a list of arguments."),
        ("C05", "high", "Secret or API key in the code",
         re.compile(r"AKIA[0-9A-Z]{16}|sk_live_[0-9a-zA-Z]{10,}|sk-ant-[0-9a-zA-Z_-]{10,}|ghp_[0-9a-zA-Z]{30,}|"
                    r"""\b(?i:\w*(?:api_?key|secret|passw(?:or)?d|token)\w*)\s*=\s*["'](?!https?://)[^"'\s]{6,}["']"""),
         "A credential appears as a literal value.",
         "Move it to an environment variable, then revoke and replace the exposed one."),
        ("C06", "medium", "Redirect target taken from the request (open redirect)",
         re.compile(r"(redirect|HttpResponseRedirect)\(\s*request\.(GET|POST|query_params)"),
         "Attackers can send users to any site through your domain.",
         "Check the URL with url_has_allowed_host_and_scheme() before redirecting."),
        ("C07", "high", "Model saved straight from request data (mass assignment)",
         re.compile(r"\.(create|update|update_or_create|get_or_create)\(\s*\*\*\s*request\.(POST|GET|data|query_params)"),
         "Users can set any field, including ones like is_staff, owner or price.",
         "Validate with a form or serializer that lists the allowed fields, then save its cleaned data."),
        ("C08", "medium", "Query filtered on any field the user chooses",
         re.compile(r"\.(filter|exclude|get)\(\s*\*\*\s*request\.(GET|POST|data|query_params)"),
         "Users can filter on fields they shouldn't see (password__startswith=...) and learn values one character at a time.",
         "Allow-list the filter fields, e.g. with django-filter's FilterSet and explicit fields."),
        ("C09", "medium", "Form or serializer accepts every model field",
         re.compile(r"""^\s*fields\s*=\s*["']__all__["']"""),
         "Every field, including ones added to the model later, can be set by whoever submits it.",
         "List the fields explicitly: fields = ['name', 'email']"),
        ("C10", "medium", "TLS certificate checking turned off",
         re.compile(r"verify\s*=\s*False|ssl\._create_unverified_context|CERT_NONE"),
         "Anyone on the network path can impersonate the server and read or change the data.",
         "Remove verify=False. For an internal certificate, pass verify='/path/to/ca.pem'."),
        ("C11", "medium", "Predictable random numbers used for a secret",
         re.compile(r"(?i)(token|passw|otp|secret|nonce|salt|reset|verif|pin\b|code\b).*\brandom\.(random|randint|choice|"
                    r"choices|randrange|getrandbits|sample)\(|\brandom\.(random|randint|choice|choices|randrange|getrandbits|"
                    r"sample)\(.*(token|passw|otp|secret|nonce|salt|reset|verif)"),
         "The random module is predictable; codes and tokens made with it can be guessed.",
         "Use the secrets module: secrets.token_urlsafe(32) or secrets.randbelow(10**6)."),
        ("C12", "high", "Server fetches a URL taken from the request (SSRF)",
         re.compile(r"(requests|httpx)\.(get|post|put|patch|delete|head|request)\(\s*request\.(GET|POST|data|query_params)|"
                    r"urlopen\(\s*request\."),
         "Users can make your server call internal addresses, such as cloud metadata services or admin panels.",
         "Only fetch URLs from an allow-list of hosts, and block private IP ranges."),
        ("C13", "high", "File path taken from the request (path traversal)",
         re.compile(r"open\(\s*(os\.path\.join\([^)]*)?request\.(GET|POST|data|query_params)|"
                    r"os\.path\.join\([^)]*request\.(GET|POST|data|query_params)|FileResponse\(\s*open\([^)]*request\."),
         "A name like ../../.env can read any file the app can read.",
         "Look the file up by ID in the database, or use django.utils._os.safe_join() and check the result."),
        ("C14", "medium", "Request data written straight into the response (XSS)",
         re.compile(r"HttpResponse\(\s*(f[\"'][^\"']*\{\s*request\.|request\.(GET|POST)|[\"'][^\"']*[\"']\s*(%|\+)\s*request\.)"),
         "HttpResponse doesn't escape anything, so a link with a script in it runs in the visitor's browser.",
         "Render a template (auto-escaped), or use django.utils.html.escape() / format_html()."),
        ("C15", "high", "JWT signature not checked",
         re.compile(r"verify_signature[\"']?\s*:\s*False|jwt\.decode\([^)]*verify\s*=\s*False|"
                    r"algorithms\s*=\s*\[\s*[\"']none[\"']"),
         "Anyone can make a token that says they are any user.",
         "jwt.decode(token, key, algorithms=['HS256'])  # always verify, with an explicit algorithm"),
        ("C16", "low", "XML parsed with a parser that isn't hardened",
         re.compile(r"(?<!defused)(xml\.dom\.minidom\.parse(String)?|xml\.sax\.parse(String)?|lxml\.etree\.(parse|fromstring|XML))\("),
         "If the XML comes from users, crafted documents can read local files or exhaust memory.",
         "Use defusedxml (defusedxml.ElementTree.fromstring) for any XML you didn't write."),
    ]

    def check_code(self):
        for p in self.iter_files({".py", ".html", ".txt"}):
            if p.suffix == ".txt" and "templates" not in p.parts:
                continue
            rel = self.rel(p)
            is_settings = p.name == "settings.py" or p.parent.name == "settings"
            is_test = p.name.startswith("test") or p.name.endswith("_test.py") or "tests" in p.parts \
                or "migrations" in p.parts
            if p.name == "urls.py":
                self.check_urls(p, rel)
            self.files_scanned += 1
            text = self.read(p)
            lines = text.splitlines()
            traced = False
            if p.suffix == ".py":
                try:
                    tree = ast.parse(text)
                except (SyntaxError, ValueError):
                    tree = None
                if tree is not None:
                    traced = True
                    tr = SqlTracer(lines)
                    tr.visit(tree)
                    for sink_line, built_line, how, sev, snippet, sink in tr.hits:
                        if "nosec" in lines[sink_line - 1]:
                            continue
                        where = (f"The SQL is built with {how}" +
                                 (f" on line {built_line}" if built_line != sink_line else "") +
                                 f" and passed to {sink}().")
                        if sev == "medium":
                            where += (" Only UPPER_CASE constants are inserted, so it's safe if those never come "
                                      "from user input or the database.")
                        self.add("C02", "low" if is_test else sev, "SQL built from a string (possible SQL injection)"
                                 + (" (test or migration)" if is_test else ""), rel, sink_line,
                                 where + f"  Line: {snippet}",
                                 "cursor.execute('SELECT ... WHERE id = %s', [user_id])  # pass values as params")
            for i, line in enumerate(lines, 1):
                stripped = line.strip()
                if stripped.startswith("#") or "nosec" in line:
                    continue
                for fid, sev, title, rx, detail, fix in self.CODE_RULES:
                    if p.suffix == ".html" and fid not in ("C03",):
                        continue
                    if fid == "C02" and traced:
                        continue  # handled by SqlTracer
                    if fid == "C05" and (is_settings and "SECRET_KEY" in line):
                        continue  # covered by S02
                    if fid == "C05" and re.search(r"(?i)(password|token)\s*=\s*[\"'](changeme|password|xxx+|your[_-]|example|test)", line):
                        continue
                    if fid == "C09" and p.name == "admin.py":
                        continue   # the admin is staff-only
                    if fid == "C16" and "defusedxml" in text:
                        continue
                    if rx.search(line):
                        if is_test:
                            self.add(fid, "low", title + " (test or migration)", rel, i,
                                     detail + " It's in a test or migration file, where this is usually deliberate; make "
                                     f"sure it can't reach production data.  Line: {stripped[:140]}", fix)
                            continue
                        if fid == "C05":
                            provider = PROVIDER_KEY.search(line)
                            self.add(fid, sev, title if not provider else "Live API key in the code", rel, i,
                                     detail + (" It has the format of a real provider key." if provider else "")
                                     + f"  Line: {self.mask_line(stripped)[:140]}", fix,
                                     committed_secret=bool(provider), confidence="certain" if provider else None)
                            continue
                        self.add(fid, sev, title, rel, i, detail + f"  Line: {stripped[:140]}", fix)

    @staticmethod
    def mask_line(line: str) -> str:
        """Hide the middle of quoted values so a report never repeats a whole secret."""
        return re.sub(r"""(["'])([^"']{8,})\1""", lambda m: m.group(1) + m.group(2)[:4] + "…" + m.group(2)[-2:] + m.group(1), line)

    def check_urls(self, p: Path, rel: str):
        for i, line in enumerate(self.read(p).splitlines(), 1):
            if re.search(r"""path\(\s*["']admin/["']\s*,\s*admin\.site\.urls""", line):
                self.add("U01", "low", "Admin is at the default /admin/ address", rel, i,
                         "Bots try /admin/ on every site. A different address cuts the noise and password guessing; it "
                         "isn't real protection on its own, so keep strong passwords and consider 2FA for staff.",
                         "path(os.environ.get('DJANGO_ADMIN_URL', 'admin/'), admin.site.urls)")

    # ---------- repository ----------
    def check_repo(self):
        def tracked_or_present(pattern_fn):
            if self.tracked is not None:
                return sorted(f for f in self.tracked if pattern_fn(f))
            return []

        gi = self.root / ".gitignore"
        if not gi.exists():
            self.add("R04", "low", "No .gitignore", ".gitignore", 0,
                     "Without one, databases, .env files and virtual environments are easy to commit by accident.",
                     "Add a .gitignore with: .env, db.sqlite3, venv/, __pycache__/, *.pyc")
        if self.tracked is None:
            return
        for f in tracked_or_present(lambda f: Path(f).name == ".env" or Path(f).name.startswith(".env.")
                                    and not f.endswith((".example", ".sample", ".template"))):
            self.add("R02", "critical", ".env file is committed", f, 0,
                     "Environment files usually hold passwords and keys, and anyone with the repo can read them.",
                     f"git rm --cached {f}, add it to .gitignore, then rotate every secret it contained.")
        for f in tracked_or_present(lambda f: f.endswith((".sqlite3", ".sqlite", ".db"))):
            self.add("R01", "high", "Database file is committed", f, 0,
                     "It can contain user accounts, password hashes and personal data.",
                     f"git rm --cached {f} and add *.sqlite3 to .gitignore. Load demo data from a fixture instead.")
        venv = tracked_or_present(lambda f: f.split("/")[0] in ("venv", ".venv", "env"))
        if venv:
            self.add("R03", "low", "Virtual environment is committed", venv[0].split("/")[0] + "/", 0,
                     f"{len(venv)} files from a virtual environment are in the repo.",
                     f"git rm -r --cached {venv[0].split('/')[0]} and add it to .gitignore.")

    # ---------- dependencies ----------
    def check_deps(self):
        files = [p for p in self.iter_files({".txt", ".toml", ""}) if p.name.startswith("requirements") and p.suffix == ".txt"
                 or p.name in ("pyproject.toml", "Pipfile")]
        for p in files:
            rel = self.rel(p)
            raw = p.read_bytes()
            if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
                self.add("D02", "low", "requirements file is saved as UTF-16", rel, 0,
                         "Some tools and hosting platforms cannot read it.",
                         "Re-save it as UTF-8 (pip freeze > requirements.txt in Git Bash or PowerShell 7).")
            for i, line in enumerate(self.read(p).splitlines(), 1):
                if p.suffix == ".txt":
                    m = re.match(r"\s*django\s*(\[[^\]]*\])?\s*(==|>=|~=|<=|<|>)?\s*([\d.]+)?", line, re.I)
                    if not m or re.match(r"\s*django[-_]", line, re.I):
                        continue
                    op, ver = m.group(2), m.group(3)
                else:   # pyproject.toml ("django>=5.2,<6") or Pipfile / Poetry (django = "^5.2")
                    m = re.search(r"""(?i)["']?\bdjango\b["']?\s*(?:=\s*["']|["']?\s*)\s*(==|>=|~=|<=|<|>|\^|~)?\s*([\d.]+)""", line)
                    if not m or re.search(r"(?i)django[-_]", line):
                        continue
                    op, ver = m.group(1), m.group(2)
                    op = {"^": "~=", "~": "~="}.get(op, op)
                if not ver:
                    self.add("D01", "low", "Django version is not pinned", rel, i,
                             "Installs may pick up a different version than you tested.",
                             "Pin it, e.g. Django==5.2.*")
                    continue
                parts = tuple(int(x) for x in ver.split(".")[:2] if x.isdigit())
                if len(parts) < 2:
                    continue
                if op in ("==", "~=", "<=", "<", None) and parts < OLDEST_SUPPORTED_DJANGO:
                    self.add("D01", "high", f"Django {ver} no longer gets security fixes", rel, i,
                             "Releases before 5.2 are past their support period (as of December 2026). "
                             "Confirm at https://www.djangoproject.com/download/#supported-versions",
                             "Upgrade to a supported release (5.2 LTS, 6.0 or 6.1) and run your tests.")
                elif op in (">=", ">") and parts < OLDEST_SUPPORTED_DJANGO:
                    self.add("D01", "low", f"Django {op}{ver} allows unsupported versions", rel, i,
                             "The lower bound lets an install pick a release that no longer gets security fixes.",
                             "Raise the lower bound, e.g. Django>=5.2,<6.2")
                elif op in ("==", "~=") and parts in SUPPORT_ENDS and parts < NEWEST_KNOWN_DJANGO and parts != (5, 2):
                    self.add("D03", "low", f"Django {parts[0]}.{parts[1]} security support ends {SUPPORT_ENDS[parts]}", rel, i,
                             "Still supported, but plan the upgrade before support ends.",
                             "Upgrade to 6.1 (or 5.2 LTS for longer support) before then.")


FIX_ORDER = {"critical": 0, "high": 1, "medium": 2, "low": 3}


def group_findings(findings):
    """One group per check id and severity, so a pattern repeated in ten views is one item with ten places."""
    groups = {}
    for f in findings:
        g = groups.setdefault((f.severity, f.id, f.title), {"id": f.id, "severity": f.severity, "title": f.title,
                                                            "category": f.category, "owasp": f.owasp,
                                                            "confidence": f.confidence, "fix": f.fix, "items": []})
        g["items"].append(f)
    conf = {"certain": 0, "likely": 1, "needs review": 2}
    return sorted(groups.values(), key=lambda g: (FIX_ORDER[g["severity"]], conf.get(g["confidence"], 3),
                                                  -len(g["items"]), g["id"]))


def verdict(counts):
    if counts["critical"] or counts["high"]:
        return (f"NOT READY for production: fix {counts['critical']} critical and {counts['high']} high "
                f"finding(s) first.")
    if counts["medium"]:
        return f"No critical or high findings. {counts['medium']} medium finding(s) worth fixing before launch."
    return "No critical, high or medium findings from these checks."


def write_report(sc: Scanner, out: Path):
    order = {s: i for i, s in enumerate(SEVERITIES)}
    findings = sorted(sc.findings, key=lambda f: (order[f.severity], f.file, f.line))
    counts = {s: sum(1 for f in findings if f.severity == s) for s in SEVERITIES}
    groups = group_findings(findings)
    cats = {}
    for f in findings:
        cats.setdefault(f.category, {s: 0 for s in SEVERITIES})[f.severity] += 1
    owasp = {}
    for f in findings:
        if f.owasp:
            owasp.setdefault(f.owasp, set()).add(f.id)
    v = verdict(counts)
    fix_first = [f"{g['severity'].upper()} {g['id']} {g['title']}" + (f" ×{len(g['items'])}" if len(g["items"]) > 1 else "")
                 + f" ({', '.join(sorted({i.file for i in g['items']})[:3])})" for g in groups if g["severity"] in ("critical", "high")][:10]
    out.mkdir(parents=True, exist_ok=True)
    (out / "findings.json").write_text(json.dumps(
        {"project": str(sc.root), "verdict": v, "counts": counts, "by_category": cats,
         "owasp_top10_2021": {k: sorted(v_) for k, v_ in sorted(owasp.items())},
         "findings": [asdict(f) for f in findings]}, indent=2), encoding="utf-8")

    lines = ["# Django security review", "", f"Project: `{sc.root.name}` · {sc.files_scanned} files read · "
             f"git checks {'ran' if sc.tracked is not None else 'skipped (not a git repo)'}", "",
             f"**{v}**", "",
             "| Critical | High | Medium | Low |", "|---|---|---|---|",
             f"| {counts['critical']} | {counts['high']} | {counts['medium']} | {counts['low']} |", ""]
    if not findings:
        lines += ["No issues found by the automated checks. This does not prove the project is secure: "
                  "it covers common configuration and code mistakes only.", ""]
    if fix_first:
        lines += ["## Fix these first", ""] + [f"{n}. {x}" for n, x in enumerate(fix_first, 1)] + [""]
    if cats:
        lines += ["## By category", "", "| Category | Critical | High | Medium | Low |", "|---|---|---|---|---|"]
        lines += [f"| {c} | " + " | ".join(str(cats[c][s] or "") for s in SEVERITIES) + " |"
                  for c in sorted(cats, key=lambda c: tuple(-cats[c][s] for s in SEVERITIES))]
        lines += ["", "OWASP Top 10 (2021) areas with findings: " + "; ".join(
            f"{k} ({', '.join(sorted(v_))})" for k, v_ in sorted(owasp.items())) + ".", ""]
    lines += ["Confidence: **certain** = read from a setting or file; **likely** = a strong code pattern; "
              "**needs review** = a pattern that is sometimes intended. Open the line before calling it a bug.", ""]
    for sev in SEVERITIES:
        gs = [g for g in groups if g["severity"] == sev]
        if not gs:
            continue
        lines += [f"## {sev.capitalize()} ({sum(len(g['items']) for g in gs)})", ""]
        for g in gs:
            n = len(g["items"])
            lines += [f"### {g['id']}: {g['title']}" + (f" ({n} places)" if n > 1 else ""),
                      f"*{g['category']} · {g['owasp']} · confidence: {g['confidence']}*", ""]
            for f in g["items"]:
                loc = f"`{f.file}`" + (f" line {f.line}" if f.line else "")
                lines += [f"- {loc}: {f.detail}" if n > 1 else f"{loc}", ""] if n > 1 else [loc, "", f.detail, ""]
                for note in f.notes:
                    lines += [f"  _Note: {note}_" if n > 1 else f"_Note: {note}_", ""]
            lines += ["**Fix:**", "```", g["fix"], "```", ""]
    lines += ["---", "Automated checks only: review authentication, permissions on each view and business logic "
              "separately, and run `pip-audit` for known vulnerabilities in your dependencies."]
    (out / "report.md").write_text("\n".join(lines), encoding="utf-8")
    write_html(sc, out, v, counts, groups, cats, owasp, fix_first)
    return counts, findings


def write_html(sc, out, v, counts, groups, cats, owasp, fix_first):
    e = html.escape
    colors = {"critical": "#991b1b", "high": "#c2410c", "medium": "#a16207", "low": "#4b5563"}
    css = ("body{font-family:system-ui,Segoe UI,Arial,sans-serif;max-width:980px;margin:32px auto;padding:0 16px;"
           "color:#111827;line-height:1.5}h1{font-size:26px;margin-bottom:4px}h2{font-size:19px;margin-top:32px;"
           "border-bottom:1px solid #e5e7eb;padding-bottom:6px}.meta{color:#6b7280;font-size:13px}"
           ".cards{display:flex;gap:10px;margin:16px 0}.card{border:1px solid #e5e7eb;border-radius:8px;padding:8px 16px;"
           "min-width:90px}.card b{display:block;font-size:22px}.verdict{font-weight:600;padding:10px 14px;border-radius:8px;"
           "background:#f9fafb}table{border-collapse:collapse;width:100%;font-size:13px}td,th{border-bottom:1px solid #f3f4f6;"
           "padding:6px;text-align:left}.f{border:1px solid #e5e7eb;border-radius:8px;padding:10px 14px;margin:12px 0;"
           "break-inside:avoid}.tag{font-size:12px;border-radius:10px;padding:1px 8px;color:#fff;margin-right:6px}"
           ".chip{font-size:12px;background:#f3f4f6;border-radius:10px;padding:1px 8px;margin-right:4px}"
           "pre{background:#f9fafb;padding:8px;border-radius:6px;white-space:pre-wrap;font-size:12px}code{font-size:12px}"
           "@media print{body{margin:0;max-width:none}}")
    h = [f"<!doctype html><html><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
         f"<title>Django security review: {e(sc.root.name)}</title><style>{css}</style></head><body>",
         f"<h1>Django security review</h1><div class='meta'>{e(sc.root.name)} · {sc.files_scanned} files read · "
         f"git checks {'ran' if sc.tracked is not None else 'skipped'}</div>",
         "<div class='cards'>" + "".join(f"<div class='card' style='color:{colors[s]}'><b>{counts[s]}</b>{s}</div>"
                                         for s in SEVERITIES) + "</div>",
         f"<div class='verdict'>{e(v)}</div>"]
    if fix_first:
        h += ["<h2>Fix these first</h2><ol>"] + [f"<li>{e(x)}</li>" for x in fix_first] + ["</ol>"]
    if cats:
        h.append("<h2>By category</h2><table><tr><th>Category</th>" + "".join(f"<th>{s}</th>" for s in SEVERITIES) + "</tr>")
        for c in sorted(cats, key=lambda c: tuple(-cats[c][s] for s in SEVERITIES)):
            h.append(f"<tr><td>{e(c)}</td>" + "".join(f"<td>{cats[c][s] or ''}</td>" for s in SEVERITIES) + "</tr>")
        h.append("</table><p class='meta'>OWASP Top 10 (2021): " + e("; ".join(
            f"{k} ({', '.join(sorted(v_))})" for k, v_ in sorted(owasp.items()))) + "</p>")
    h.append("<h2>Findings</h2>")
    for g in groups:
        h.append(f"<div class='f'><span class='tag' style='background:{colors[g['severity']]}'>{g['severity']}</span>"
                 f"<b>{e(g['id'])}: {e(g['title'])}</b>" + (f" ({len(g['items'])} places)" if len(g["items"]) > 1 else "")
                 + f"<div><span class='chip'>{e(g['category'])}</span><span class='chip'>{e(g['owasp'])}</span>"
                 f"<span class='chip'>confidence: {e(g['confidence'])}</span></div><ul>")
        for f in g["items"]:
            h.append(f"<li><code>{e(f.file)}{':' + str(f.line) if f.line else ''}</code> {e(f.detail)}"
                     + "".join(f"<br><i class='meta'>{e(n)}</i>" for n in f.notes) + "</li>")
        h.append(f"</ul><b>Fix</b><pre>{e(g['fix'])}</pre></div>")
    h.append("<p class='meta'>Automated checks only: review authentication, permissions on each view and business logic "
             "separately, and run pip-audit for known vulnerabilities in your dependencies.</p></body></html>")
    (out / "report.html").write_text("".join(h), encoding="utf-8")


def write_sarif(findings, path: Path):
    level = {"critical": "error", "high": "error", "medium": "warning", "low": "note"}
    score = {"critical": "9.5", "high": "8.0", "medium": "5.0", "low": "2.0"}
    rules, results = {}, []
    for f in findings:
        rules.setdefault(f.id, {"id": f.id, "name": f.id, "shortDescription": {"text": f.title}, "help": {"text": f.fix},
                                "properties": {"security-severity": score[f.severity], "tags": [f.category, f.owasp]}})
        loc = {"physicalLocation": {"artifactLocation": {"uri": f.file.rstrip("/") or "."}}}
        if f.line:
            loc["physicalLocation"]["region"] = {"startLine": f.line}
        results.append({"ruleId": f.id, "level": level[f.severity], "message": {"text": f"{f.detail} Fix: {f.fix}"},
                        "locations": [loc]})
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"$schema": "https://json.schemastore.org/sarif-2.1.0.json", "version": "2.1.0",
                                "runs": [{"tool": {"driver": {"name": "django-security-review",
                                                              "informationUri": "https://github.com/cmotwere/skills",
                                                              "rules": list(rules.values())}},
                                          "results": results}]}, indent=2), encoding="utf-8")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("project")
    ap.add_argument("--out", default="security-review", help="output folder (default: ./security-review)")
    ap.add_argument("--fail-on", choices=SEVERITIES, default=None,
                    help="exit with code 1 if any finding is this severe or worse (for CI)")
    ap.add_argument("--sarif", default="", help="also write SARIF to this file (GitHub code scanning)")
    args = ap.parse_args(argv)
    root = Path(args.project)
    if not root.is_dir():
        print(json.dumps({"ok": False, "error": f"not a folder: {root}"}))
        return 2
    sc = Scanner(root)
    sc.check_settings()
    sc.check_code()
    sc.check_repo()
    sc.check_deps()
    out = Path(args.out)
    counts, findings = write_report(sc, out)
    if args.sarif:
        write_sarif(findings, Path(args.sarif))
    groups = group_findings(findings)
    print(json.dumps({
        "ok": True, "verdict": verdict(counts), "counts": counts, "files_scanned": sc.files_scanned,
        "git_checks": sc.tracked is not None,
        "report": str(out / "report.md"), "report_html": str(out / "report.html"), "findings_json": str(out / "findings.json"),
        "fix_first": [f"{g['severity'].upper()} {g['id']} {g['title']}" + (f" x{len(g['items'])}" if len(g["items"]) > 1 else "")
                      for g in groups if g["severity"] in ("critical", "high")][:10],
        "needs_review": sum(1 for f in findings if f.confidence == "needs review"),
        "top": [f"{f.severity.upper()} {f.id} {f.title} ({f.file}{':' + str(f.line) if f.line else ''})"
                for f in findings[:8]],
    }, indent=2))
    if args.fail_on:
        limit = SEVERITIES.index(args.fail_on)
        if any(SEVERITIES.index(f.severity) <= limit for f in findings):
            return 1
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):  # print UTF-8 even on a cp1252 Windows console
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
