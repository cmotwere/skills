#!/usr/bin/env python3
"""Check whether a git repository is safe and ready to make public.

Looks for secrets (in current files and, with --history, in past commits), files that should never
be committed, and the things visitors judge a repo by: README, license, .gitignore, setup steps.
Reads files only; never changes the repo. Prints a JSON summary and writes report.md and
findings.json to the output folder.

Usage:
    python launch_check.py REPO_DIR [--out DIR] [--history] [--fail-on critical|high|medium|low]

CI options:
    --diff-base REF        only check files and commits changed since REF (for pull requests)
    --baseline FILE        a findings.json from an earlier run: known findings don't fail the build
    --github-annotations   print findings as GitHub Actions annotations
    --sarif FILE           also write a SARIF file for GitHub code scanning
    --history-limit N      scan only the last N commits of history

Exit codes: 0 = no findings at or above --fail-on, 1 = there are, 2 = usage error.
False alarms: add "launch-check: ignore" to the line, or list paths in a .launchcheckignore file.
"""
from __future__ import annotations

import argparse
import base64
import fnmatch
import hashlib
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

# (id, label, regex). Patterns match well-known credential formats; the first match on a line wins,
# so specific formats come before the generic ones.
SECRET_PATTERNS = [
    ("private-key", "Private key", r"-----BEGIN (RSA |EC |DSA |OPENSSH |PGP |ENCRYPTED )?PRIVATE KEY-----"),
    ("aws-access-key", "AWS access key", r"\b(AKIA|ASIA)[0-9A-Z]{16}\b"),
    ("github-token", "GitHub token", r"\b(ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{36}\b|\bgithub_pat_[A-Za-z0-9_]{40,}\b"),
    ("gitlab-token", "GitLab token", r"\bglpat-[A-Za-z0-9_-]{20,}"),
    ("stripe-live-key", "Stripe live key", r"\b(sk|rk)_live_[A-Za-z0-9]{16,}\b"),
    ("stripe-webhook-secret", "Stripe webhook secret", r"\bwhsec_[A-Za-z0-9]{24,}\b"),
    ("stripe-test-key", "Stripe test-mode key", r"\b(sk|rk)_test_[A-Za-z0-9]{16,}\b"),
    ("anthropic-key", "Anthropic API key", r"\bsk-ant-[A-Za-z0-9_-]{20,}\b"),
    ("mapbox-secret", "Mapbox secret token", r"\bsk\.eyJ[A-Za-z0-9_-]{20,}\.[A-Za-z0-9_-]{20,}"),
    ("openai-key", "OpenAI API key", r"\bsk-(proj-|svcacct-|admin-)?[A-Za-z0-9_-]{32,}\b"),
    ("groq-key", "Groq API key", r"\bgsk_[A-Za-z0-9]{48,}\b"),
    ("huggingface-token", "Hugging Face token", r"\bhf_[A-Za-z0-9]{34,}\b"),
    ("google-oauth-secret", "Google OAuth client secret", r"\bGOCSPX-[A-Za-z0-9_-]{28}\b"),
    ("google-api-key", "Google API key", r"\bAIza[0-9A-Za-z_-]{35}\b"),
    ("azure-storage-key", "Azure Storage account key", r"(?i)\bAccountKey=[A-Za-z0-9+/]{80,}={0,2}"),
    ("azure-sas-token", "Azure SAS token", r"(?i)\bsv=\d{4}-\d\d-\d\d\b.*?[?&]sig=[A-Za-z0-9%+/=]{30,}"),
    ("azure-client-secret", "Azure (Entra ID) client secret",
     r"(?<![A-Za-z0-9_~.-])[A-Za-z0-9_~.]{3}\dQ~[A-Za-z0-9_~.-]{31,34}(?![A-Za-z0-9_~.-])"),
    ("azure-key", "Azure API key", r"""(?i)\b\w*azure\w*(?:key|secret)\w*["']?\s*[:=]\s*["']?[A-Za-z0-9]{32,88}\b"""),
    ("twilio-api-key", "Twilio API key", r"\bSK[0-9a-fA-F]{32}\b"),
    ("twilio-auth-token", "Twilio auth token", r"""(?i)\b\w*twilio\w*token\w*["']?\s*[:=]\s*["']?[0-9a-f]{32}\b"""),
    ("sendgrid-key", "SendGrid API key", r"\bSG\.[A-Za-z0-9_-]{22}\.[A-Za-z0-9_-]{43}\b"),
    ("mailchimp-key", "Mailchimp API key", r"\b[0-9a-f]{32}-us\d{1,2}\b"),
    ("mailgun-key", "Mailgun API key", r"\bkey-[0-9a-f]{32}\b"),
    ("supabase-secret-key", "Supabase secret key", r"\bsb_secret_[A-Za-z0-9_-]{20,}"),
    ("supabase-access-token", "Supabase access token", r"\bsbp_[a-f0-9]{40}\b"),
    ("slack-token", "Slack token", r"\bxox[abposr]-[A-Za-z0-9-]{10,}\b"),
    ("slack-webhook", "Slack webhook URL", r"https://hooks\.slack\.com/services/T[A-Za-z0-9]+/B[A-Za-z0-9]+/[A-Za-z0-9]{20,}"),
    ("discord-webhook", "Discord webhook URL",
     r"https://(?:canary\.|ptb\.)?discord(?:app)?\.com/api/webhooks/\d+/[A-Za-z0-9_-]{30,}"),
    ("telegram-bot-token", "Telegram bot token", r"\b\d{8,10}:AA[A-Za-z0-9_-]{33}\b"),
    ("npm-token", "npm access token", r"\bnpm_[A-Za-z0-9]{36}\b"),
    ("pypi-token", "PyPI token", r"\bpypi-AgEIcHlwaS5vcmc[A-Za-z0-9_-]{50,}"),
    ("shopify-token", "Shopify token", r"\bshp(?:at|ss|ca|pa)_[a-fA-F0-9]{32}\b"),
    ("digitalocean-token", "DigitalOcean token", r"\bdo[por]_v1_[a-f0-9]{64}\b"),
    ("databricks-token", "Databricks token", r"\bdapi[a-f0-9]{32}(?:-\d)?\b"),
    ("square-token", "Square access token", r"\b(?:sq0atp|sq0csp)-[A-Za-z0-9_-]{22,}"),
    ("jwt", "JSON Web Token", r"\beyJ[A-Za-z0-9_-]{8,}\.eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}"),
    ("db-url-password", "Database URL with a password", r"\b(postgres(ql)?|mysql|mariadb|mssql|mongodb(\+srv)?|redis|rediss|amqps?)://[^\s:/@]+:[^\s@/]{3,}@"),
    ("django-secret-key", "Django SECRET_KEY", r"""^\s*SECRET_KEY\s*=\s*["'][^"']{20,}["']"""),
    ("generic-secret", "Hard-coded password or API key",
     r"""(?i)\b\w*(?:api_?key|secret|passw(?:or)?d|token|auth)\w*\s*[:=]\s*["'](?!https?://)[^"'\s]{8,}["']"""),
]
COMPILED = [(sid, label, re.compile(rx, re.M)) for sid, label, rx in SECRET_PATTERNS]
# Patterns that match "a word like password = some value": the value may be a placeholder.
CONTEXT_PATTERNS = {"generic-secret", "django-secret-key", "db-url-password", "azure-key", "twilio-auth-token"}
PLACEHOLDER_VALUES = re.compile(r"(?i)(changeme|change_me|your[_-]|example|placeholder|xxxx|dummy|test|sample|demo|fake|not[-_]?real|redacted|<.+>|\$\{|\{\{?\s*\w+\s*\}|os\.environ|getenv|process\.env)")
# Values documentation uses on purpose (AWS's own AKIAIOSFODNN7EXAMPLE, x-ed out keys), for every pattern.
KNOWN_FAKE = re.compile(r"(?i)(example|dummy|fake|redacted|x{6,}|\*{4,}|0{10,}|1{10,})")
# Generic "name = value" matches: names that describe a credential rather than hold one, and values that are labels.
NOT_A_CREDENTIAL_NAME = re.compile(
    r"(?i)(author|authori[tz]|_(type|types|header|hdr|headers|method|endpoint|url|uri|path|page|pattern|range|name|"
    r"hint|length|len|expiry|expires|expiration|field|param|prefix|id|ids|count|regex|re|format|fmt|file|env|var|"
    r"label|class|kind|mode|style|column|col|timeout|ttl|limit|size|level|role|policy|scheme|location|placeholder|"
    r"timestamp|nonce|signature_method)$|"
    r"(token|password|passwd|secret)_key$|^(server|client)_auth$)")
LABEL_VALUE = re.compile(r"^([A-Z][a-z]+(-[A-Z][a-z]+)*|\d+(\.\d+)+|[a-z]+([_-][a-z]+)+)$|%[(sd]|\{\w*\}|\\\\")
# Default severity is critical; these differ.
SEVERITY = {"generic-secret": "high", "jwt": "high", "google-api-key": "high", "stripe-test-key": "low",
            "azure-key": "high", "twilio-auth-token": "high"}  # fmt: skip
NOTES = {
    "google-api-key": " If it's a Firebase or Maps key used in a web page it's meant to be visible, but it must be "
                      "restricted to your domains and APIs in Google Cloud Console; otherwise anyone can bill your account.",
    "stripe-test-key": " Test-mode keys can't move real money, but they expose your test data and should still be "
                       "kept out of the repo.",
    "jwt": " A token like this can let anyone act as the user or service it was issued to until it expires.",
}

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
    fingerprint: str = ""


class Checker:
    def __init__(self, root: Path, history: bool, diff_base: str = "", history_limit: int = 0):
        self.root = root.resolve()
        self.history = history
        self.diff_base = diff_base
        self.history_limit = history_limit
        self.findings: list[Finding] = []
        self.ignored: list[Finding] = []
        self.is_git = (self.root / ".git").exists()
        self.files = self._list_files()
        self.stats = {"files": len(self.files), "git": self.is_git}
        self.ignore_rules = self._load_ignore()
        if diff_base:
            changed = self._changed_files(diff_base)
            self.files = [f for f in self.files if f.as_posix() in changed]
            self.stats.update({"diff_base": diff_base, "changed_files": len(self.files)})

    def _changed_files(self, ref: str) -> set:
        try:
            out = self.git("diff", "--name-only", "--diff-filter=d", f"{ref}...HEAD")
        except (OSError, subprocess.SubprocessError) as e:
            raise SystemExit(json.dumps({"ok": False, "error": f"--diff-base {ref}: can't compare with it ({e})."}))
        return {line.strip() for line in out.splitlines() if line.strip()}

    def _load_ignore(self) -> list[tuple[str, list[str]]]:
        """.launchcheckignore: one rule per line: a path glob, then optionally finding ids (SEC-*, FILE-env-file)."""
        p = self.root / ".launchcheckignore"
        rules = []
        if p.is_file():
            for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
                line = line.split("#", 1)[0].strip()
                if line:
                    glob, *ids = line.split()
                    rules.append((glob.rstrip("/") + ("/*" if glob.endswith("/") else ""), ids))
        return rules

    def is_ignored(self, f: Finding) -> bool:
        for glob, ids in self.ignore_rules:
            if (fnmatch.fnmatch(f.file, glob) or fnmatch.fnmatch(f.file.rstrip("/"), glob.rstrip("/*"))) and (
                    not ids or any(fnmatch.fnmatch(f.id, i) for i in ids)):
                return True
        return False

    def add(self, *a, **kw):
        f = Finding(*a, **kw)
        if not f.fingerprint:
            f.fingerprint = hashlib.sha256(f"{f.id}|{f.file}".encode()).hexdigest()[:16]
        (self.ignored if self.is_ignored(f) else self.findings).append(f)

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
    @staticmethod
    def jwt_role(token: str):
        """The 'role' claim of a JWT's payload (Supabase puts anon or service_role there), or None."""
        try:
            part = token.split(".")[1]
            payload = json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4)).decode("utf-8", "replace"))
            return payload.get("role") if isinstance(payload, dict) else None
        except (ValueError, IndexError, UnicodeDecodeError):
            return None

    def scan_text_for_secrets(self, text: str):
        hits = []
        for i, line in enumerate(text.splitlines(), 1):
            if "launch-check: ignore" in line or len(line) > 5000:
                continue
            for sid, label, rx in COMPILED:
                m = rx.search(line)
                if not m:
                    continue
                val = m.group(0)
                if KNOWN_FAKE.search(val):
                    break
                if sid in CONTEXT_PATTERNS:
                    if PLACEHOLDER_VALUES.search(val):
                        continue
                    quoted = re.findall(r"""["']([^"']+)["']\s*$""", val)
                    if quoted and len(set(quoted[-1])) <= 3:   # "aaaaaaaa", "--------"
                        continue
                    if sid == "generic-secret":
                        name = re.match(r"\W*(\w+)", val).group(1).strip("_")
                        value = quoted[-1] if quoted else ""
                        norm = lambda s: re.sub(r"[-_]", "", s.lower())  # noqa: E731
                        if NOT_A_CREDENTIAL_NAME.search(name) or LABEL_VALUE.search(value) or norm(value) in norm(name):
                            continue
                if sid == "jwt":
                    role = self.jwt_role(val)
                    if role in ("anon", "authenticated"):   # Supabase anon key: public by design
                        break
                    if role == "service_role":
                        sid, label = "supabase-service-role", "Supabase service_role key"
                hits.append((i, sid, label, val))
                break
        return hits

    @staticmethod
    def mask(s: str):
        s = s.strip()
        return (s[:6] + "…" + s[-2:]) if len(s) > 12 else s[:3] + "…"

    @staticmethod
    def value_hash(val: str) -> str:
        return hashlib.sha256(val.encode("utf-8", "replace")).hexdigest()[:16]

    @staticmethod
    def is_test_path(path: str) -> bool:
        parts = Path(path).parts
        name = parts[-1] if parts else ""
        return name.startswith("test") or name.endswith(("_test.py", ".test.js", ".spec.js", ".test.ts", ".spec.ts")) \
            or any(p in ("tests", "test", "__tests__", "spec", "fixtures") for p in parts[:-1])

    @staticmethod
    def severity_for(sid, val, path=""):
        note = NOTES.get(sid, "")
        if sid in ("generic-secret", "jwt") and path and Checker.is_test_path(path):
            return "low", " It's in a test file, where this is usually a fake fixture; make sure it isn't real."
        if sid == "generic-secret" and path.lower().endswith((".md", ".rst", ".txt")):
            return "low", " It's in documentation, where this is often an example; make sure it isn't real."
        if sid == "django-secret-key" and "django-insecure-" in val:
            return "medium", (" It's Django's default development key: low risk if it was never used in "
                              "production, but generate a new one for any deployment.")
        return SEVERITY.get(sid, "critical"), note

    def check_secrets(self):
        scanned, first = 0, {}
        for rel in self.files:
            if not self.scannable(rel):
                continue
            text = self.read_text(rel)
            if text is None:
                continue
            scanned += 1
            for line, sid, label, val in self.scan_text_for_secrets(text):
                key = (sid, val)
                if key in first:   # the same credential pasted into several files: one finding
                    first[key].extra.setdefault("also_in", []).append(f"{rel.as_posix()}:{line}")
                    continue
                sev, note = self.severity_for(sid, val, rel.as_posix())
                before = len(self.findings)
                self.add("SEC-" + sid, sev, f"{label} in the code", rel.as_posix(), line,
                         f"Looks like a real credential ({self.mask(val)}).{note}",
                         "Move it to an environment variable or a git-ignored config file, then revoke "
                         "and replace it: anyone who has seen the repo may have it.",
                         {"value_hash": self.value_hash(val)},
                         hashlib.sha256(f"SEC-{sid}|{rel.as_posix()}|{self.value_hash(val)}".encode()).hexdigest()[:16])
                if len(self.findings) > before:
                    first[key] = self.findings[-1]
        for f in first.values():
            if f.extra.get("also_in"):
                f.detail += f" The same value is also in {len(f.extra['also_in'])} other place(s): " + \
                            ", ".join(f.extra["also_in"][:5]) + "."
        self.stats["files_scanned_for_secrets"] = scanned

    def check_history(self):
        if not self.is_git:
            return
        current = {f.extra.get("value_hash"): f for f in self.findings if f.id.startswith("SEC-")}
        ignored_now = {f.extra.get("value_hash") for f in self.ignored if f.id.startswith("SEC-")}
        args = ["git", "-C", str(self.root), "log", "--reverse", "-p", "--no-color", "--format=COMMIT %h %ad",
                "--date=short", "-U0"]
        args += [f"{self.diff_base}..HEAD"] if self.diff_base else ["--all"]
        if self.history_limit:
            args.insert(4, f"-n{self.history_limit}")
        try:
            proc = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
                                    encoding="utf-8", errors="replace")
        except OSError:
            return
        commit, fname, n_commits = "", "", 0
        found = {}   # value -> {sid, label, file, added, removed}
        for line in proc.stdout:
            if line.startswith("COMMIT "):
                commit = line[7:].strip()
                n_commits += 1
            elif line.startswith("+++ "):
                fname = line[6:].strip() if line.startswith("+++ b/") else fname
            elif line.startswith("+") and not line.startswith("+++"):
                for _, sid, label, val in self.scan_text_for_secrets(line[1:]):
                    rec = found.setdefault(val, {"sid": sid, "label": label, "file": fname, "added": commit,
                                                 "removed": ""})
                    rec["removed"] = ""   # added (again) after a removal
            elif line.startswith("-") and not line.startswith("---") and found:
                for val, rec in found.items():
                    if not rec["removed"] and val in line:
                        rec["removed"] = commit
        proc.wait()
        self.stats["commits_scanned"] = n_commits
        for val, rec in found.items():
            vh = self.value_hash(val)
            if vh in ignored_now:   # still in the current files, where the person marked it as a false alarm
                continue
            if vh in current:   # still in the current files: say since when, don't report twice
                cur = current[vh]
                cur.detail += f" It has been in the git history since commit {rec['added']}."
                continue
            sev, note = self.severity_for(rec["sid"], val, rec["file"])
            gone = f", removed in {rec['removed']}" if rec["removed"] else ""
            self.add("HIST-" + rec["sid"], sev, f"{rec['label']} in git history (not in current files)", rec["file"], 0,
                     f"Added in commit {rec['added']}{gone}: {self.mask(val)}. Deleting it later doesn't remove it "
                     "from history, so anyone who clones the repo can still find it." + note,
                     "Revoke and replace the credential. Rewriting history (git filter-repo) is optional "
                     "once the credential is dead, and breaks existing clones.",
                     {"value_hash": vh, "added_in": rec["added"], "removed_in": rec["removed"]},
                     hashlib.sha256(f"HIST-{rec['sid']}|{rec['file']}|{vh}".encode()).hexdigest()[:16])
        # sensitive files that were committed in the past and later deleted
        try:
            rng = [f"{self.diff_base}..HEAD"] if self.diff_base else ["--all"]
            lim = [f"-n{self.history_limit}"] if self.history_limit else []
            log = self.git("log", *lim, *rng, "--diff-filter=A", "--name-only", "--format=COMMIT %h", check=False)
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


SARIF_LEVEL = {"critical": "error", "high": "error", "medium": "warning", "low": "note"}


def apply_baseline(c: Checker, path: str) -> int:
    """Mark findings that were already in an earlier findings.json. Returns how many were known."""
    try:
        old = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise SystemExit(json.dumps({"ok": False, "error": f"--baseline {path}: can't read it ({e})."}))
    known = {f.get("fingerprint") for f in old.get("findings", [])} | {f.get("fingerprint") for f in old.get("baseline", [])}
    n = 0
    for f in c.findings:
        if f.fingerprint in known:
            f.extra["baseline"] = True
            n += 1
    return n


def write_sarif(c: Checker, fs: list, path: Path):
    rules = {}
    results = []
    for f in fs:
        rules.setdefault(f.id, {"id": f.id, "name": f.id, "shortDescription": {"text": f.title},
                                "help": {"text": f.fix},
                                "properties": {"security-severity": {"critical": "9.5", "high": "8.0", "medium": "5.0",
                                                                     "low": "2.0"}[f.severity]}})
        loc = {"physicalLocation": {"artifactLocation": {"uri": f.file.rstrip("/") or "."}}}
        if f.line:
            loc["physicalLocation"]["region"] = {"startLine": f.line}
        results.append({"ruleId": f.id, "level": SARIF_LEVEL[f.severity], "message": {"text": f"{f.detail} Fix: {f.fix}"},
                        "locations": [loc], "partialFingerprints": {"launchCheck/v1": f.fingerprint},
                        **({"baselineState": "unchanged"} if f.extra.get("baseline") else {})})
    sarif = {"$schema": "https://json.schemastore.org/sarif-2.1.0.json", "version": "2.1.0",
             "runs": [{"tool": {"driver": {"name": "repo-launch-check",
                                           "informationUri": "https://github.com/cmotwere/skills",
                                           "rules": list(rules.values())}}, "results": results}]}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(sarif, indent=2), encoding="utf-8")


def github_annotations(fs: list) -> list[str]:
    level = {"critical": "error", "high": "error", "medium": "warning", "low": "notice"}
    esc = lambda s: s.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")  # noqa: E731
    out = []
    for f in fs:
        if f.extra.get("baseline"):
            continue
        where = f"file={esc(f.file.rstrip('/') or '.')}" + (f",line={f.line}" if f.line else "")
        out.append(f"::{level[f.severity]} {where},title={esc(f.severity.upper() + ': ' + f.title)}::{esc(f.detail + ' Fix: ' + f.fix)}")
    return out


def write_report(c: Checker, out: Path):
    order = {s: i for i, s in enumerate(SEVERITIES)}
    fs = sorted(c.findings, key=lambda f: (order[f.severity], f.id, f.file, f.line))
    new = [f for f in fs if not f.extra.get("baseline")]
    counts = {s: sum(1 for f in fs if f.severity == s) for s in SEVERITIES}
    new_counts = {s: sum(1 for f in new if f.severity == s) for s in SEVERITIES}
    ready = counts["critical"] == 0 and counts["high"] == 0
    verdict = ("READY: no critical or high issues found." if ready else
               f"NOT READY: fix {counts['critical']} critical and {counts['high']} high issue(s) first.")
    if len(new) < len(fs):
        verdict += f" ({len(fs) - len(new)} finding(s) were already in the baseline.)"
    out.mkdir(parents=True, exist_ok=True)
    (out / "findings.json").write_text(json.dumps({"repo": str(c.root), "ready": ready, "counts": counts,
                                                   "new_counts": new_counts, "stats": c.stats,
                                                   "findings": [asdict(f) for f in fs],
                                                   "ignored": [asdict(f) for f in c.ignored]},
                                                  indent=2), encoding="utf-8")
    scope = (f"Checked {c.stats.get('changed_files', 0)} file(s) changed since `{c.diff_base}`" if c.diff_base else
             f"Scanned {c.stats.get('files', 0)} tracked files")
    md = [f"# Repo launch check: {c.root.name}", "", f"**{verdict}**", "",
          "| Critical | High | Medium | Low |", "|---|---|---|---|",
          f"| {counts['critical']} | {counts['high']} | {counts['medium']} | {counts['low']} |", "",
          scope + (f" and {c.stats['commits_scanned']} commits of history" if "commits_scanned" in c.stats else
                   " (history not scanned: run with --history)") + "."
          + (f" {len(c.ignored)} finding(s) skipped by `.launchcheckignore`." if c.ignored else ""), ""]
    if c.diff_base:
        md += ["README, license and .gitignore checks are skipped when only changes are checked.", ""]
    for sev in SEVERITIES:
        g = [f for f in fs if f.severity == sev]
        if not g:
            continue
        md += [f"## {sev.capitalize()} ({len(g)})", ""]
        for f in g:
            loc = f"`{f.file}`" + (f" line {f.line}" if f.line else "")
            known = " *(already in baseline)*" if f.extra.get("baseline") else ""
            md += [f"### {f.title}{known}", loc, "", f.detail, "", f"**Fix:** {f.fix}", ""]
    md += ["---", "Automated checks only. A clean result means none of these known problems were found, "
           "not that the repo is guaranteed safe. A false alarm? Add `launch-check: ignore` to the line, or the "
           "path to `.launchcheckignore`."]
    (out / "report.md").write_text("\n".join(md), encoding="utf-8")
    return counts, ready, fs, verdict


def run_checks(c: Checker):
    c.check_secrets()
    if c.history:
        c.check_history()
    c.check_files()
    if not c.diff_base:   # repo-wide hygiene isn't about a pull request's changes
        c.check_readme()
        c.check_basics()
    c.check_local_paths()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Check a repo is safe and ready to make public")
    ap.add_argument("repo")
    ap.add_argument("--out", default="launch-check")
    ap.add_argument("--history", action="store_true", help="also scan every past commit for secrets")
    ap.add_argument("--history-limit", type=int, default=0, help="with --history: only the last N commits")
    ap.add_argument("--fail-on", choices=SEVERITIES, default=None,
                    help="exit 1 if there is a new finding of this severity or worse")
    ap.add_argument("--diff-base", default="", help="only check files and commits changed since this git ref")
    ap.add_argument("--baseline", default="", help="findings.json from an earlier run; known findings don't fail")
    ap.add_argument("--github-annotations", action="store_true", help="print GitHub Actions annotations")
    ap.add_argument("--sarif", default="", help="also write SARIF to this file (GitHub code scanning)")
    a = ap.parse_args(argv)
    root = Path(a.repo)
    if not root.is_dir():
        print(json.dumps({"ok": False, "error": f"not a folder: {root}"}))
        return 2
    try:
        c = Checker(root, a.history or bool(a.diff_base), a.diff_base, a.history_limit)
        run_checks(c)
        known = apply_baseline(c, a.baseline) if a.baseline else 0
    except SystemExit as e:
        print(e.code if isinstance(e.code, str) else json.dumps({"ok": False, "error": str(e.code)}))
        return 2
    counts, ready, fs, verdict = write_report(c, Path(a.out))
    if a.sarif:
        write_sarif(c, fs, Path(a.sarif))
    new = [f for f in fs if not f.extra.get("baseline")]
    print(json.dumps({"ok": True, "ready": ready, "verdict": verdict, "counts": counts, "stats": c.stats,
                      "new_findings": len(new), "baseline_findings": known, "ignored": len(c.ignored),
                      "report": str(Path(a.out) / "report.md"),
                      "top": [f"{f.severity.upper()} {f.title} ({f.file}{':' + str(f.line) if f.line else ''})"
                              for f in fs[:10]]}, indent=2))
    notes = github_annotations(fs) if a.github_annotations else []
    if notes:
        print("\n".join(notes))
    if a.fail_on and any(SEVERITIES.index(f.severity) <= SEVERITIES.index(a.fail_on) for f in new):
        return 1
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):  # print UTF-8 even on a cp1252 Windows console
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
