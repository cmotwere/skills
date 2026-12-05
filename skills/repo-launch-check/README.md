# repo-launch-check

**Is this repo safe to make public?** Finds leaked secrets (including in git history), files that should
never be committed, and the README, license and setup problems visitors judge you by. Ends with a
READY / NOT READY verdict and a fix for every finding.

**Best for:** students and job seekers polishing portfolio repos · anyone open-sourcing a private project ·
teams adding a pre-publish check to CI

![Example report](../../docs/images/repo-launch-check.png)

## Install

```bash
npx skills add cmotwere/skills --skill repo-launch-check
```

Or copy this folder into `~/.claude/skills/repo-launch-check/` (Claude Code), or zip it and upload it in claude.ai
under Settings → Capabilities → Skills. Needs Python 3.9 or newer (git recommended); no packages to install.

Check it works on your machine: `python scripts/selftest.py` should print **24/24 checks passed**.

## Ask it

- *"Is this repo safe to make public?"*
- *"Check my portfolio repo before I send it to recruiters."*
- *"Did I ever commit an API key to this repo?"*

## What it checks

| Area | Examples |
|---|---|
| **Secrets** | AWS, GitHub, Stripe, OpenAI, Anthropic, Google and Slack keys, private keys, database URLs with passwords, Django secret keys, hard-coded passwords. Values are always masked. |
| **Git history** (`--history`) | secrets added and later deleted, `.env` files and databases removed but still in every clone |
| **Files** | `.env`, credential and key files, databases, virtualenvs, `node_modules`, logs, files over 10 MB |
| **README** | missing, wrapped in a code block, no setup steps, dead links or images, placeholder text, a clone URL pointing at the wrong repo |
| **Basics** | license, `.gitignore` (and gaps for your stack), requirements file, UTF-16 encoding, hard-coded paths like `C:\Users\<name>\...` |

Credentials in test files and Django's default `django-insecure-` key are reported at lower severity, and
any line can be excluded with a `launch-check: ignore` comment.

## What you get

`report.md` and `findings.json`: verdict, counts by severity, and every finding with file, line and fix.
See a real one: [examples/sample_report.md](examples/sample_report.md) (a planted-problem demo repo).

For CI: `--fail-on high` exits with code 1 when anything high or critical is found.

## What it never does

It never changes files, commits, pushes or rewrites history. It reads and reports.

## Folder layout

```
repo-launch-check/
├── SKILL.md        instructions the agent follows
├── README.md       this page
├── scripts/        the code, including selftest.py
├── references/     detailed rules and how-tos the agent reads when needed
└── examples/       real output generated from the samples
```

---

Part of [cmotwere/skills](https://github.com/cmotwere/skills). MIT licensed. Issues and suggestions welcome.
