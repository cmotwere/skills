#!/usr/bin/env python3
"""Check whether a git repository is safe and ready to make public.

Looks for secrets (in current files and, with --history, in past commits), files that should never
be committed, and the things visitors judge a repo by: README, license, .gitignore, setup steps.
Reads files only; never changes the repo. Prints a JSON summary and writes report.md and
findings.json to the output folder.

Usage:
    python launch_check.py REPO_DIR [--out DIR] [--history] [--fail-on critical|high|medium|low]
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path

SEVERITIES = ["critical", "high", "medium", "low"]
TEXT_EXT = {".py", ".js", ".ts", ".jsx", ".tsx", ".json", ".yml", ".yaml", ".toml", ".ini", ".cfg", ".conf",
            ".env", ".sh", ".bat", ".ps1", ".md", ".txt", ".html", ".css", ".sql", ".rb", ".php", ".java",
            ".go", ".cs", ".xml", ".properties", ".r", ".ipynb", ".tf", ".dockerfile", ""}
MAX_TEXT_BYTES = 2_000_000
LARGE_FILE_BYTES = 10_000_000
SKIP_SCAN_DIRS = {".git", "node_modules", "venv", ".venv", "env", "__pycache__", "site-packages", "dist", "build"}

# (id, label, regex). Patterns match well-known credential formats.
SECRET_PATTERNS = [
    ("aws-access-key", "AWS access key", r"\b(AKIA|ASIA)[0-9A-Z]{16}\b"),
    ("github-token", "GitHub token", r"\b(ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{36}\b|\bgithub_pat_[A-Za-z0-9_]{40,}\b"),
    ("stripe-live-key", "Stripe live key", r"\b(sk|rk)_live_[A-Za-z0-9]{16,}\b"),
    ("anthropic-key", "Anthropic API key", r"\bsk-ant-[A-Za-z0-9_-]{20,}\b"),
    ("openai-key", "OpenAI API key", r"\bsk-(proj-)?[A-Za-z0-9_-]{32,}\b"),
    ("google-api-key", "Google API key", r"\bAIza[0-9A-Za-z_-]{35}\b"),
    ("slack-token", "Slack token", r"\bxox[abposr]-[A-Za-z0-9-]{10,}\b"),
    ("private-key", "Private key", r"-----BEGIN (RSA |EC |DSA |OPENSSH |PGP |ENCRYPTED )?PRIVATE KEY-----"),
    ("db-url-password", "Database URL with a password", r"\b(postgres(ql)?|mysql|mongodb(\+srv)?|redis|amqp)://[^\s:/@]+:[^\s@/]{3,}@"),
    ("django-secret-key", "Django SECRET_KEY", r"""^\s*SECRET_KEY\s*=\s*["'][^"']{20,}["']"""),
    ("generic-secret", "Hard-coded password or API key",
     r"""(?i)\b\w*(?:api_?key|secret|passw(?:or)?d|token|auth)\w*\s*[:=]\s*["'](?!https?://)[^"'\s]{8,}["']"""),
]
PLACEHOLDER_VALUES = re.compile(r"(?i)(changeme|change_me|your[_-]|example|placeholder|xxxx|dummy|test|sample|demo|fake|not[-_]?real|redacted|<.+>|\$\{|\{\{?\s*\w+\s*\}|os\.environ|getenv|process\.env)")

NEVER_COMMIT = [
    # (id, severity, label, matcher(path) -> bool, fix)
    ("env-file", "critical", ".env file",
     lambda p: (p.name == ".env" or (p.name.startswith(".env.") and not p.name.endswith((".example", ".sample", ".template", ".dist")))),
     "Environment files hold passwords and keys. Rotate every value in it, then stop tracking it."),
    ("key-file", "critical", "private key or certificate file",
     lambda p: p.suffix in (".pem", ".key", ".p12", ".pfx", ".keystore", ".jks") or p.name in ("id_rsa", "id_ed25519", "id_ecdsa", "id_dsa"),
     "Private keys grant access. Revoke and replace the key, then stop tracking it."),
    ("credentials-file", "critical", "credentials file",
     lambda p: p.name in ("credentials.json", "service-account.json", "client_secret.json", ".npmrc", ".pypirc", ".netrc", ".htpasswd")
     or re.match(r"(?i)client_secret.*\.json$", p.name) is not None,
     "Credential files usually contain tokens. Revoke them, then stop tracking the file."),
    ("database-file", "high", "database file",
     lambda p: p.suffix in (".sqlite3", ".sqlite", ".db", ".mdb", ".accdb") or p.name.endswith((".sql.gz", ".dump")),
     "Databases can hold user accounts, password hashes and personal data. Load demo data from a fixture or seed script instead."),
    ("virtualenv", "medium", "virtual environment folder",
     lambda p: p.parts[0] in ("venv", ".venv", "env", "virtualenv") if p.parts else False,
     "Virtual environments are machine-specific. Others recreate them from requirements.txt."),
    ("node-modules", "medium", "node_modules folder",
     lambda p: "node_modules" in p.parts,
     "Dependencies are reinstalled with npm install; they don't belong in the repo."),
    ("compiled", "low", "compiled or cache files",
     lambda p: p.suffix in (".pyc", ".pyo", ".class", ".o") or "__pycache__" in p.parts or ".pytest_cache" in p.parts,
     "Generated files change on every run and clutter diffs."),
    ("os-junk", "low", "OS or editor files",
     lambda p: p.name in (".DS_Store", "Thumbs.db", "desktop.ini") or p.suffix in (".swp", ".swo"),
     "System files add noise. Add them to a global gitignore."),
    ("log-file", "low", "log files",
     lambda p: p.suffix == ".log",
     "Logs can contain request data and stack traces with paths or user details."),
]

LOCAL_PATH_RX = re.compile(r"""(?i)(?<![\w/])([a-z]:\\(?:users|documents and settings)\\[^\\\s"'<>]+|/users/[a-z][\w.-]+/|/home/[a-z][\w.-]+/)""")
PLACEHOLDER_TEXT = re.compile(r"(?i)(add screenshots? (of|here)|lorem ipsum|your[-_ ]username|your[-_ ]repo|TODO: ?write|insert (description|screenshot)|coming soon\.{0,3}$)")


@dataclass
class Finding:
    id: str
    severity: str
    title: str
    file: str
    line: int
    detail: str
    fix: str
    extra: dict = field(default_factory=dict)


class Checker:
    def __init__(self, root: Path, history: bool):
        self.root = root.resolve()
        self.history = history
        self.findings: list[Finding] = []
        self.is_git = (self.root / ".git").exists()
        self.files = self._list_files()
        self.stats = {"files": len(self.files), "git": self.is_git}

    def add(self, *a, **kw):
        self.findings.append(Finding(*a, **kw))

    def git(self, *args, check=True):
        return subprocess.run(["git", "-C", str(self.root), *args], capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=300, check=check).stdout

    def _list_files(self):
        if self.is_git:
            try:
                return [Path(f) for f in self.git("ls-files", "-z").split("\0") if f]
            except (OSError, subprocess.SubprocessError):
                self.is_git = False
        out = []
        for p in self.root.rglob("*"):
            rel = p.relative_to(self.root)
            if p.is_file() and not any(part in (".git",) for part in rel.parts):
                out.append(rel)
        return out

    def read_text(self, rel: Path):
        p = self.root / rel
        try:
            if p.stat().st_size > MAX_TEXT_BYTES:
                return None
            raw = p.read_bytes()
        except OSError:
            return None
        if b"\x00" in raw[:4096] and not raw.startswith((b"\xff\xfe", b"\xfe\xff")):
            return None
        for enc in ("utf-8", "utf-16", "cp1252"):
            try:
                return raw.decode(enc)
            except UnicodeDecodeError:
                continue
        return None

    def scannable(self, rel: Path):
        if any(part in SKIP_SCAN_DIRS for part in rel.parts[:-1]):
            return False
        suf = rel.suffix.lower()
        return suf in TEXT_EXT or rel.name.lower() in ("dockerfile", "makefile", "procfile") or rel.name.startswith(".env")

    # ------------------------------------------------------------ secrets
    def scan_text_for_secrets(self, text: str):
        hits = []
        for i, line in enumerate(text.splitlines(), 1):
            if "launch-check: ignore" in line or len(line) > 5000:
                continue
            for sid, label, rx in SECRET_PATTERNS:
                m = re.search(rx, line, re.M)
                if not m:
                    continue
                if sid in ("generic-secret", "django-secret-key", "db-url-password") and PLACEHOLDER_VALUES.search(m.group(0)):
                    continue
                hits.append((i, sid, label, m.group(0)))
                break
        return hits

    @staticmethod
    def mask(s: str):
        s = s.strip()
        return (s[:6] + "…" + s[-2:]) if len(s) > 12 else s[:3] + "…"

    @staticmethod
    def is_test_path(path: str) -> bool:
        parts = Path(path).parts
        name = parts[-1] if parts else ""
        return name.startswith("test") or name.endswith(("_test.py", ".test.js", ".spec.js", ".test.ts", ".spec.ts")) \
            or any(p in ("tests", "test", "__tests__", "spec", "fixtures") for p in parts[:-1])

    @staticmethod
    def severity_for(sid, val, path=""):
        if sid == "generic-secret" and path and Checker.is_test_path(path):
            return "low", " It's in a test file, where this is usually a fake fixture; make sure it isn't real."
        if sid == "django-secret-key" and "django-insecure-" in val:
            return "medium", (" It's Django's default development key: low risk if it was never used in "
                              "production, but generate a new one for any deployment.")
        return ("high" if sid == "generic-secret" else "critical"), ""

    def check_secrets(self):
        scanned = 0
        for rel in self.files:
            if not self.scannable(rel):
                continue
            text = self.read_text(rel)
            if text is None:
                continue
            scanned += 1
            for line, sid, label, val in self.scan_text_for_secrets(text):
                sev, note = self.severity_for(sid, val, rel.as_posix())
                self.add("SEC-" + sid, sev, f"{label} in the code", rel.as_posix(), line,
                         f"Looks like a real credential ({self.mask(val)}).{note}",
                         "Move it to an environment variable or a git-ignored config file, then revoke "
                         "and replace it: anyone who has seen the repo may have it.")
        self.stats["files_scanned_for_secrets"] = scanned

    def check_history(self):
        if not self.is_git:
            return
        current = {(f.file, f.id) for f in self.findings}
        try:
            proc = subprocess.Popen(["git", "-C", str(self.root), "log", "--all", "-p", "--no-color",
                                     "--format=COMMIT %h %ad", "--date=short", "-U0"],
                                    stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
                                    encoding="utf-8", errors="replace")
        except OSError:
            return
        commit, fname, seen, n_commits = "", "", set(), 0
        for line in proc.stdout:
            if line.startswith("COMMIT "):
                commit = line[7:].strip()
                n_commits += 1
            elif line.startswith("+++ b/"):
                fname = line[6:].strip()
            elif line.startswith("+") and not line.startswith("+++"):
                for _, sid, label, val in self.scan_text_for_secrets(line[1:]):
                    key = (fname, sid, val)
                    if key in seen or (fname, "SEC-" + sid) in current:
                        continue
                    seen.add(key)
                    sev, note = self.severity_for(sid, val, fname)
                    self.add("HIST-" + sid, sev,
                             f"{label} in git history (removed from current files)", fname, 0,
                             f"Added in commit {commit}: {self.mask(val)}. Deleting it later doesn't remove it "
                             "from history, so anyone who clones the repo can still find it." + note,
                             "Revoke and replace the credential. Rewriting history (git filter-repo) is optional "
                             "once the credential is dead, and breaks existing clones.")
        proc.wait()
        self.stats["commits_scanned"] = n_commits
        # sensitive files that were committed in the past and later deleted
        try:
            log = self.git("log", "--all", "--diff-filter=A", "--name-only", "--format=COMMIT %h", check=False)
        except (OSError, subprocess.SubprocessError):
            log = ""
        tracked = {p.as_posix() for p in self.files}
        commit, reported = "", set()
        for line in log.splitlines():
            if line.startswith("COMMIT "):
                commit = line[7:].strip()
                continue
            if not line.strip() or line in tracked:
                continue
            rel = Path(line)
            for fid, sev, label, match, fix in NEVER_COMMIT:
                if fid not in ("env-file", "key-file", "credentials-file", "database-file"):
                    continue
                try:
                    hit = match(rel)
                except (IndexError, TypeError):
                    hit = False
                if hit and line not in reported:
                    reported.add(line)
                    self.add("HIST-FILE-" + fid, "high" if sev == "critical" else "medium",
                             f"{label.capitalize()} still in git history", line, 0,
                             f"Added in commit {commit} and later deleted, but every clone still contains it. {fix}",
                             "If it held secrets, revoke them. If it held personal data or password hashes, consider "
                             "rewriting history with git filter-repo (this breaks existing clones), or accept the risk for demo data.")
                    break

    # ------------------------------------------------------------ files
    def check_files(self):
        grouped = {}
        for rel in self.files:
            for fid, sev, label, match, fix in NEVER_COMMIT:
                try:
                    hit = match(rel)
                except (IndexError, TypeError):
                    hit = False
                if hit:
                    grouped.setdefault((fid, sev, label, fix), []).append(rel.as_posix())
                    break
            try:
                size = (self.root / rel).stat().st_size
            except OSError:
                continue
            if size > LARGE_FILE_BYTES:
                self.add("FILE-large", "medium", "Large file", rel.as_posix(), 0,
                         f"{size / 1_000_000:.1f} MB. Large files slow every clone; GitHub rejects files over 100 MB.",
                         "Remove it from the repo and store it elsewhere (a release asset, cloud storage or Git LFS).")
        for (fid, sev, label, fix), paths in grouped.items():
            first = paths[0]
            folder = first.split("/")[0] + "/" if fid in ("virtualenv", "node-modules") else first
            self.add("FILE-" + fid, sev, f"{label.capitalize()} committed", folder, 0,
                     f"{len(paths)} file(s)" + (f", e.g. {', '.join(paths[:3])}" if len(paths) > 1 else "") + ". " + fix,
                     f"git rm -r --cached \"{folder}\" and add it to .gitignore.",
                     {"count": len(paths), "examples": paths[:5]})

    # ------------------------------------------------------------ hygiene
    def detect_stack(self):
        names = {p.name for p in self.files}
        exts = {p.suffix for p in self.files}
        stack = []
        if ".py" in exts or "requirements.txt" in names or "pyproject.toml" in names:
            stack.append("python")
        if "package.json" in names:
            stack.append("node")
        if "manage.py" in names:
            stack.append("django")
        return stack

    def check_readme(self):
        readmes = [p for p in self.files if p.parent == Path(".") and p.stem.lower() == "readme"]
        if not readmes:
            self.add("DOC-no-readme", "high", "No README", "README.md", 0,
                     "Visitors and recruiters see the README first. Without one, the repo looks unfinished.",
                     "Add README.md with: what it does, a screenshot, how to install and run it, and the license.")
            return
        rel = readmes[0]
        text = self.read_text(rel) or ""
        body = text.strip()
        words = len(re.findall(r"\w+", body))
        if words < 40:
            self.add("DOC-thin-readme", "medium", "README is very short", rel.as_posix(), 0,
                     f"Only {words} words.", "Explain what the project does, why, and how to run it.")
        first = body.splitlines()[0].strip() if body else ""
        if first.startswith("```"):
            self.add("DOC-readme-fenced", "high", "README is wrapped in a code block", rel.as_posix(), 1,
                     "It starts with ``` so GitHub shows it as raw text instead of formatted headings.",
                     "Delete the opening ``` line and the matching closing ``` at the end.")
        if not re.search(r"(?im)^#{1,3}\s*.*(install|setup|getting started|quick ?start|usage|run(ning)?|how to)", text):
            self.add("DOC-no-setup", "medium", "README has no setup or usage section", rel.as_posix(), 0,
                     "People can't try the project without knowing how to install and run it.",
                     "Add a 'Setup' section with the exact commands, from clone to running.")
        for i, line in enumerate(text.splitlines(), 1):
            if PLACEHOLDER_TEXT.search(line):
                self.add("DOC-placeholder", "low", "Placeholder text left in README", rel.as_posix(), i,
                         f"Line: {line.strip()[:100]}", "Replace it with the real content or remove it.")
        # local links and images
        tracked = {p.as_posix() for p in self.files}
        for i, line in enumerate(text.splitlines(), 1):
            for m in re.finditer(r"!?\[[^\]]*\]\(([^)\s]+)\)", line):
                target = m.group(1).split("#")[0]
                if not target or re.match(r"(?i)^(https?:|mailto:|#)", target):
                    continue
                norm = Path(target.lstrip("./")).as_posix() if not target.startswith("/") else target.lstrip("/")
                if norm not in tracked and not any(t.startswith(norm.rstrip("/") + "/") for t in tracked):
                    self.add("DOC-broken-link", "medium", "README links to a missing file", rel.as_posix(), i,
                             f"'{target}' isn't in the repo, so the link or image is broken.",
                             "Fix the path, or commit the file it points to.")
                elif re.search(r"[{}\s]", target):
                    self.add("DOC-odd-filename", "low", "README links to a file with spaces or braces", rel.as_posix(), i,
                             f"'{target}' may not render on GitHub.", "Rename the file to something simple like screenshot.png.")
        # clone URL pointing at a different user
        if self.is_git:
            try:
                remote = self.git("remote", "get-url", "origin", check=False).strip()
            except (OSError, subprocess.SubprocessError):
                remote = ""
            m = re.search(r"github\.com[:/]([^/]+)/([^/.\s]+)", remote)
            if m:
                owner, repo = m.group(1), m.group(2)
                for i, line in enumerate(text.splitlines(), 1):
                    for cm in re.finditer(r"git clone\s+https://github\.com/([^/\s]+)/([^/\s.]+)", line):
                        if cm.group(1).lower() != owner.lower() or cm.group(2).lower() != repo.lower():
                            self.add("DOC-wrong-clone", "medium", "Clone command points at a different repo",
                                     rel.as_posix(), i, f"README says {cm.group(1)}/{cm.group(2)}, but this repo is {owner}/{repo}.",
                                     f"Use: git clone https://github.com/{owner}/{repo}.git")

    def check_basics(self):
        names = {p.as_posix() for p in self.files}
        top = {p.name.lower() for p in self.files if p.parent == Path(".")}
        if not any(n.startswith(("license", "licence", "copying")) for n in top):
            self.add("DOC-no-license", "medium", "No license", "LICENSE", 0,
                     "Without a license, nobody may legally use, copy or modify the code, even if it's public.",
                     "Add a LICENSE file. MIT is the common choice for portfolio projects (GitHub: Add file > Create new file > LICENSE > Choose a license template).")
        stack = self.detect_stack()
        self.stats["stack"] = stack
        gi_text = (self.read_text(Path(".gitignore")) or "") if ".gitignore" in names else None
        if gi_text is None:
            self.add("GIT-no-gitignore", "medium", "No .gitignore", ".gitignore", 0,
                     "Without one, secrets, databases and dependency folders get committed by accident.",
                     "Add a .gitignore for your stack (GitHub keeps templates at github.com/github/gitignore).")
        else:
            want = []
            if "python" in stack:
                want += [("venv", "venv/"), ("__pycache__", "__pycache__/"), (".env", ".env")]
            if "django" in stack:
                want += [("sqlite3", "db.sqlite3")]
            if "node" in stack:
                want += [("node_modules", "node_modules/"), (".env", ".env")]
            missing = sorted({w for k, w in want if k not in gi_text})
            if missing:
                self.add("GIT-gitignore-gaps", "low", ".gitignore is missing common entries", ".gitignore", 0,
                         "Not ignored: " + ", ".join(missing), "Add these lines to .gitignore: " + "  ".join(missing))
        if "python" in stack and not any(n in top for n in ("requirements.txt", "pyproject.toml", "setup.py", "pipfile", "environment.yml")):
            reqs = [p for p in self.files if p.name == "requirements.txt"]
            if not reqs:
                self.add("DEP-no-requirements", "medium", "No requirements file", "requirements.txt", 0,
                         "Others can't install the dependencies.", "Run: pip freeze > requirements.txt (in your activated venv).")
        for p in self.files:
            if p.name.startswith("requirements") and p.suffix == ".txt":
                try:
                    head = (self.root / p).read_bytes()[:2]
                except OSError:
                    continue
                if head in (b"\xff\xfe", b"\xfe\xff"):
                    self.add("DEP-utf16", "medium", "requirements file saved as UTF-16", p.as_posix(), 0,
                             "pip on Linux and many tools can't read it (Windows PowerShell 5 'pip freeze >' does this).",
                             "Re-save as UTF-8: in Git Bash run pip freeze > requirements.txt, or 'Save with encoding' in VS Code.")

    def check_local_paths(self):
        found = {}
        for rel in self.files:
            if not self.scannable(rel) or rel.suffix == ".ipynb":
                continue
            text = self.read_text(rel)
            if not text:
                continue
            for i, line in enumerate(text.splitlines(), 1):
                m = LOCAL_PATH_RX.search(line)
                if m and "launch-check: ignore" not in line:
                    found.setdefault(rel.as_posix(), (i, m.group(1)))
        for f, (i, path) in list(found.items())[:15]:
            self.add("PATH-local", "medium", "Hard-coded path from your computer", f, i,
                     f"'{path[:60]}' only exists on your machine, and reveals your username.",
                     "Use a relative path, or read it from an environment variable.")
        if len(found) > 15:
            self.add("PATH-local-more", "low", "More hard-coded local paths", ".", 0,
                     f"{len(found) - 15} more file(s) contain local paths.", "Search the repo for C:\\Users or /home/.")


def write_report(c: Checker, out: Path):
    order = {s: i for i, s in enumerate(SEVERITIES)}
    fs = sorted(c.findings, key=lambda f: (order[f.severity], f.id, f.file, f.line))
    counts = {s: sum(1 for f in fs if f.severity == s) for s in SEVERITIES}
    ready = counts["critical"] == 0 and counts["high"] == 0
    verdict = ("READY: no critical or high issues found." if ready else
               f"NOT READY: fix {counts['critical']} critical and {counts['high']} high issue(s) first.")
    out.mkdir(parents=True, exist_ok=True)
    (out / "findings.json").write_text(json.dumps({"repo": str(c.root), "ready": ready, "counts": counts,
                                                   "stats": c.stats, "findings": [asdict(f) for f in fs]},
                                                  indent=2), encoding="utf-8")
    md = [f"# Repo launch check: {c.root.name}", "", f"**{verdict}**", "",
          "| Critical | High | Medium | Low |", "|---|---|---|---|",
          f"| {counts['critical']} | {counts['high']} | {counts['medium']} | {counts['low']} |", "",
          f"Scanned {c.stats.get('files', 0)} tracked files"
          + (f" and {c.stats['commits_scanned']} commits of history" if "commits_scanned" in c.stats else
             " (history not scanned: run with --history)") + ".", ""]
    for sev in SEVERITIES:
        g = [f for f in fs if f.severity == sev]
        if not g:
            continue
        md += [f"## {sev.capitalize()} ({len(g)})", ""]
        for f in g:
            loc = f"`{f.file}`" + (f" line {f.line}" if f.line else "")
            md += [f"### {f.title}", loc, "", f.detail, "", f"**Fix:** {f.fix}", ""]
    md += ["---", "Automated checks only. A clean result means none of these known problems were found, "
           "not that the repo is guaranteed safe."]
    (out / "report.md").write_text("\n".join(md), encoding="utf-8")
    return counts, ready, fs, verdict


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Check a repo is safe and ready to make public")
    ap.add_argument("repo")
    ap.add_argument("--out", default="launch-check")
    ap.add_argument("--history", action="store_true", help="also scan every past commit for secrets")
    ap.add_argument("--fail-on", choices=SEVERITIES, default=None)
    a = ap.parse_args(argv)
    root = Path(a.repo)
    if not root.is_dir():
        print(json.dumps({"ok": False, "error": f"not a folder: {root}"}))
        return 2
    c = Checker(root, a.history)
    c.check_secrets()
    if a.history:
        c.check_history()
    c.check_files()
    c.check_readme()
    c.check_basics()
    c.check_local_paths()
    counts, ready, fs, verdict = write_report(c, Path(a.out))
    print(json.dumps({"ok": True, "ready": ready, "verdict": verdict, "counts": counts, "stats": c.stats,
                      "report": str(Path(a.out) / "report.md"),
                      "top": [f"{f.severity.upper()} {f.title} ({f.file}{':' + str(f.line) if f.line else ''})"
                              for f in fs[:10]]}, indent=2))
    if a.fail_on and any(SEVERITIES.index(f.severity) <= SEVERITIES.index(a.fail_on) for f in fs):
        return 1
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):  # print UTF-8 even on a cp1252 Windows console
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
