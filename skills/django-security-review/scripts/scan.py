#!/usr/bin/env python3
"""Static security review of a Django project.

Reads the project's files and never runs or imports them. Prints a JSON summary and writes
findings.json and report.md to the output folder.

Usage:
    python scan.py PROJECT_DIR [--out OUT_DIR] [--fail-on critical|high|medium|low]
"""
from __future__ import annotations

import argparse
import ast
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
DEV_HINTS = ("dev", "local", "test", "ci")
OLDEST_SUPPORTED_DJANGO = (5, 2)  # check https://www.djangoproject.com/download/#supported-versions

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

    def add(self, fid, sev, title, path, line, detail, fix, downgrade=False):
        notes = []
        if downgrade and sev in ("critical", "high", "medium"):
            notes.append("Found in a settings file named for development or tests; lower risk if it is never used in production.")
            sev = "low"
        self.findings.append(Finding(fid, sev, title, path, line, detail, fix, notes))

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
        for path, text in files:
            rel = self.rel(path)
            dev = any(h in path.stem.lower() for h in DEV_HINTS)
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
            self._settings_checks(rel, assigns, dev, text)

    def _settings_checks(self, rel, a, dev, text):
        def val(name):
            n = a.get(name)
            return (n.value, n.lineno) if n is not None else (None, 0)

        v, ln = val("DEBUG")
        if isinstance(v, ast.Constant) and v.value is True:
            self.add("S01", "high", "DEBUG is hard-coded to True", rel, ln,
                     "With DEBUG on, any error page shows settings, file paths and code to visitors.",
                     "DEBUG = os.environ.get('DJANGO_DEBUG', '') == '1'  # off unless set", downgrade=dev)

        v, ln = val("SECRET_KEY")
        if isinstance(v, ast.Constant) and isinstance(v.value, str) and v.value:
            insecure = v.value.startswith("django-insecure-")
            self.add("S02", "high", "SECRET_KEY is written in the code", rel, ln,
                     ("It is the default development key from startproject. " if insecure else "")
                     + "Anyone with the code can forge sessions, password reset links and signed data.",
                     "SECRET_KEY = os.environ['DJANGO_SECRET_KEY']  # then generate a new key; "
                     "the old one is in your git history", downgrade=dev)

        v, ln = val("ALLOWED_HOSTS")
        if isinstance(v, (ast.List, ast.Tuple)) and any(
                isinstance(e, ast.Constant) and e.value == "*" for e in v.elts):
            self.add("S03", "medium", "ALLOWED_HOSTS accepts any host", rel, ln,
                     "'*' disables Host header validation, which enables cache poisoning and "
                     "password-reset link attacks.",
                     "ALLOWED_HOSTS = os.environ.get('DJANGO_ALLOWED_HOSTS', '').split(',')", downgrade=dev)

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
                                     "'PASSWORD': os.environ['DB_PASSWORD']", downgrade=dev)

        for name in ("CORS_ALLOW_ALL_ORIGINS", "CORS_ORIGIN_ALLOW_ALL"):
            v, ln = val(name)
            if isinstance(v, ast.Constant) and v.value is True:
                self.add("S08", "medium", f"{name} is True", rel, ln,
                         "Any website can call your API from a visitor's browser.",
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
         re.compile(r"(?<![\w.])(eval|exec)\(|pickle\.loads?\(|yaml\.load\((?![^)]*SafeLoader)|shell\s*=\s*True"),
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
    ]

    def check_code(self):
        for p in self.iter_files({".py", ".html", ".txt"}):
            if p.suffix == ".txt" and "templates" not in p.parts:
                continue
            rel = self.rel(p)
            is_settings = p.name == "settings.py" or p.parent.name == "settings"
            is_test = p.name.startswith("test") or p.name.endswith("_test.py") or "tests" in p.parts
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
                        self.add("C02", sev, "SQL built from a string (possible SQL injection)", rel, sink_line,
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
                    if rx.search(line):
                        if fid == "C05" and is_test:
                            self.add(fid, "low", title + " (test file)", rel, i,
                                     detail + " In a test file this is usually a fake fixture; make sure it isn't a "
                                     f"real credential.  Line: {stripped[:140]}", fix)
                            continue
                        self.add(fid, sev, title, rel, i, detail + f"  Line: {stripped[:140]}", fix)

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
        reqs = [p for p in self.iter_files({".txt"}) if p.name.startswith("requirements")]
        for p in reqs:
            rel = self.rel(p)
            raw = p.read_bytes()
            if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
                self.add("D02", "low", "requirements file is saved as UTF-16", rel, 0,
                         "Some tools and hosting platforms cannot read it.",
                         "Re-save it as UTF-8 (pip freeze > requirements.txt in Git Bash or PowerShell 7).")
            for i, line in enumerate(self.read(p).splitlines(), 1):
                m = re.match(r"\s*django\s*(==|>=|~=|<=|<|>)?\s*([\d.]+)?", line, re.I)
                if not m or re.match(r"\s*django[-_]", line, re.I):
                    continue
                op, ver = m.group(1), m.group(2)
                if not ver:
                    self.add("D01", "low", "Django version is not pinned", rel, i,
                             "Installs may pick up a different version than you tested.",
                             "Pin it, e.g. Django==5.2.*")
                    continue
                parts = tuple(int(x) for x in ver.split(".")[:2] if x.isdigit())
                if op in ("==", "~=", "<=", "<") and parts and parts < OLDEST_SUPPORTED_DJANGO:
                    self.add("D01", "high", f"Django {ver} may no longer get security fixes", rel, i,
                             "Versions older than 5.2 are past their support period as of late 2026. "
                             "Confirm at https://www.djangoproject.com/download/#supported-versions",
                             "Upgrade to a supported release (5.2 LTS or newer) and run your tests.")


def write_report(sc: Scanner, out: Path):
    order = {s: i for i, s in enumerate(SEVERITIES)}
    findings = sorted(sc.findings, key=lambda f: (order[f.severity], f.file, f.line))
    counts = {s: sum(1 for f in findings if f.severity == s) for s in SEVERITIES}
    out.mkdir(parents=True, exist_ok=True)
    (out / "findings.json").write_text(json.dumps(
        {"project": str(sc.root), "counts": counts, "findings": [asdict(f) for f in findings]},
        indent=2), encoding="utf-8")
    lines = ["# Django security review", "", f"Project: `{sc.root.name}`", "",
             "| Critical | High | Medium | Low |", "|---|---|---|---|",
             f"| {counts['critical']} | {counts['high']} | {counts['medium']} | {counts['low']} |", ""]
    if not findings:
        lines += ["No issues found by the automated checks. This does not prove the project is secure: "
                  "it covers common configuration and code mistakes only."]
    for sev in SEVERITIES:
        group = [f for f in findings if f.severity == sev]
        if not group:
            continue
        lines += [f"## {sev.capitalize()} ({len(group)})", ""]
        for f in group:
            loc = f"`{f.file}`" + (f" line {f.line}" if f.line else "")
            lines += [f"### {f.id}: {f.title}", f"{loc}", "", f.detail, ""]
            for n in f.notes:
                lines += [f"_Note: {n}_", ""]
            lines += ["**Fix:**", "```", f.fix, "```", ""]
    lines += ["---", "Automated checks only: review authentication, permissions and business logic separately."]
    (out / "report.md").write_text("\n".join(lines), encoding="utf-8")
    return counts, findings


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("project")
    ap.add_argument("--out", default="security-review", help="output folder (default: ./security-review)")
    ap.add_argument("--fail-on", choices=SEVERITIES, default=None,
                    help="exit with code 1 if any finding is this severe or worse (for CI)")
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
    print(json.dumps({
        "ok": True, "counts": counts, "files_scanned": sc.files_scanned,
        "git_checks": sc.tracked is not None,
        "report": str(out / "report.md"), "findings_json": str(out / "findings.json"),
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
