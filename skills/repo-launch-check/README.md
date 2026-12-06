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

Check it works on your machine: `python scripts/selftest.py` should print **44/44 checks passed**.

## Ask it

- *"Is this repo safe to make public?"*
- *"Check my portfolio repo before I send it to recruiters."*
- *"Did I ever commit an API key to this repo?"*

## What it checks

| Area | Examples |
|---|---|
| **Secrets** | 39 formats: AWS, Azure (storage keys, SAS tokens, Entra client secrets), GitHub, GitLab, Stripe, OpenAI, Anthropic, Groq, Hugging Face, Google, Twilio, SendGrid, Mailchimp, Mailgun, Supabase, Slack and Discord webhooks, Telegram, npm, PyPI, Shopify, DigitalOcean, Databricks, JWTs, private keys, database URLs, Django keys, hard-coded passwords. Values are always masked. |
| **Git history** (`--history`) | secrets added and later deleted (with the commits that added and removed them), `.env` files and databases removed but still in every clone |
| **Files** | `.env`, credential and key files, databases, virtualenvs, `node_modules`, logs, files over 10 MB |
| **README** | missing, wrapped in a code block, no setup steps, dead links or images, placeholder text, a clone URL pointing at the wrong repo |
| **Basics** | license, `.gitignore` (and gaps for your stack), requirements file, UTF-16 encoding, hard-coded paths like `C:\Users\<name>\...` |

**Few false alarms:** Supabase anon keys, documentation examples, masked values and names like
`token_type = "bearer"` aren't reported; passwords in tests and docs, Stripe test keys and Django's default
`django-insecure-` key are reported as low. Anything else can be excluded with a `launch-check: ignore`
comment or a `.launchcheckignore` file.

## What you get

`report.md` and `findings.json`: verdict, counts by severity, and every finding with file, line and fix.
See a real one: [examples/sample_report.md](examples/sample_report.md) (a planted-problem demo repo).

## In CI

Copy [assets/launch-check.yml](assets/launch-check.yml) to `.github/workflows/`: pull requests get annotations
on just what they change, and main gets a full check with history.

| option | |
|---|---|
| `--fail-on high` | exit 1 on any new critical or high finding |
| `--diff-base origin/main` | only files and commits changed since that ref |
| `--baseline findings.json` | accept existing findings; fail only on new ones |
| `--github-annotations` | show findings on the pull request |
| `--sarif results.sarif` | upload to GitHub code scanning |

## What it never does

It never changes files, commits, pushes or rewrites history. It reads and reports.

## Folder layout

```
repo-launch-check/
├── SKILL.md        instructions the agent follows
├── README.md       this page
├── scripts/        the code, including selftest.py
├── references/     detailed rules and how-tos the agent reads when needed
├── assets/         a ready-made GitHub Actions workflow
└── examples/       real output generated from the samples
```

---

Part of [cmotwere/skills](https://github.com/cmotwere/skills). MIT licensed. Issues and suggestions welcome.
