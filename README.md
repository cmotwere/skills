# Agent skills by Charles Otwere

Open-source [Agent Skills](https://agentskills.io) (the `SKILL.md` format) for Claude Code,
claude.ai, Codex, Cursor and other agents that support it. Each skill turns a real workflow into
rules that code checks, so the results are predictable and testable, not guessed. Every skill ships
with a self-test and needs only Python 3.9+, with no extra packages.

Install any skill with one command:

```bash
npx skills add cmotwere/skills --skill <skill-name>
```

## Skills

| Skill | What it does |
|---|---|
| [repo-launch-check](skills/repo-launch-check) | Checks a repo is safe and ready to make public: leaked API keys (including in git history), committed `.env` and database files, README, license and `.gitignore`, with a READY / NOT READY verdict. |
| [data-dictionary](skills/data-dictionary) | Documents CSVs, a SQLite database or Django models: every field's type, keys, values and missing rate, relationships and broken links, an ER diagram, and personal-data fields flagged. |
| [csv-insights](skills/csv-insights) | Drop in any CSV: finds duplicates, broken rows, spelling variants, extreme values and bad dates, writes a cleaned copy and an HTML report with charts. |
| [django-security-review](skills/django-security-review) | Scans a Django project for risky settings, SQL injection, XSS, hard-coded secrets and committed `.env` or database files, with a fix for each finding. |
| [django-vps-deploy](skills/django-vps-deploy) | Deploys Django to an Ubuntu VPS with Gunicorn, systemd and Caddy (HTTPS): preflight checks, generated configs, a step-by-step guide and one-command redeploys. |
| [ad-spend-review](skills/ad-spend-review) | Checks Google Ads, Meta and Microsoft Ads campaigns against your own targets from CSV exports and writes a client-ready report. Read-only: it never changes an ad account. |

Every skill folder has `scripts/selftest.py`: run it with `python` (`python3` on macOS and Linux) to
check the skill works on your machine.

---

## repo-launch-check

```bash
npx skills add cmotwere/skills --skill repo-launch-check
```

Ask Claude *"Is this repo safe to make public?"* or *"Check my portfolio repo before I share it."* It reads
only what's tracked in git (what the public will see) and checks:

- **Secrets:** AWS, GitHub, Stripe, OpenAI, Anthropic, Google and Slack keys, private keys, database URLs with
  passwords, Django secret keys and hard-coded passwords. With `--history` it also scans **every past commit**,
  because deleting a key doesn't remove it from history. Values are always masked in the report.
- **Files that shouldn't be there:** `.env`, credentials and key files, databases (including ones deleted
  but still in history), virtualenvs, `node_modules`, logs, files over 10 MB
- **What visitors judge you by:** a missing or broken README (no setup steps, dead image links, placeholder
  text, a clone URL pointing at the wrong repo), no license, no `.gitignore`, UTF-16 requirements files,
  hard-coded paths like `C:\Users\<name>\...`

It ends with a READY / NOT READY verdict and a fix for every finding. It never changes, commits or rewrites anything.

---

## data-dictionary

```bash
npx skills add cmotwere/skills --skill data-dictionary
```

Ask Claude *"Document this database"* or *"Make a data dictionary for these CSVs."* Works with CSV files,
SQLite databases, Django `models.py`, or Django models together with their database.

- Every field: type, key, nullable, allowed values, range, missing rate and examples
- **Relationships:** declared foreign keys, plus links inferred from the data with a match rate
- **Broken links:** e.g. orders pointing at customer 99, who doesn't exist (SQLite doesn't enforce foreign keys by default)
- **Personal data** (names, emails, phones, addresses) flagged, with values kept out of the output
- A **Mermaid ER diagram** that renders on GitHub, plus HTML and JSON versions
- A descriptions file: Claude drafts field descriptions marked *(draft)*, you confirm them, and they're kept when you regenerate

---

## csv-insights

```bash
npx skills add cmotwere/skills --skill csv-insights
```

Ask Claude *"What's wrong with sales_export.csv?"* or *"Clean this file"*. It handles UTF-8, UTF-16 and
Windows-1252 files; comma, semicolon, tab and pipe delimiters; `$1,234.50`, `(45.00)` and `12,5`
style numbers; and dates in any common format.

It finds:
- **Broken rows** (an unquoted comma shifting columns), **exact duplicates** and empty rows
- **Spelling variants** that split one category into several: `Accra` / `accra` / `ACCRA`
- **Extreme values** with row numbers (an extra zero turning 9,850 into 98,500)
- **Invalid and future dates**, numbers stored as text, **repeated IDs**, missing-value placeholders
- Totals, averages, medians, date ranges, top categories and strong correlations

With `--clean` it writes `cleaned.csv` (ISO dates, plain numbers, unified spellings, true/false), sets
broken rows aside to fix by hand, and logs every change. The original file is never touched.

```
Issues to look at
- 1 row(s) have a different number of fields than the header (e.g. row 35)...
- 1 exact duplicate row(s), e.g. row 27 repeats row 26.
- 'City' has the same value written different ways, e.g. 'Accra' (11) / 'accra' (1) / 'ACCRA' (1).
- 'Amount' has 1 extreme value(s) far outside the typical range 65–239.75 (row 12: 98,500).
```

---

## django-security-review

```bash
npx skills add cmotwere/skills --skill django-security-review
```

Ask Claude *"Review my Django project's security"* or *"Is this repo safe to make public?"*. It reads
the code without running it and checks:

- **Settings:** `DEBUG`, `SECRET_KEY`, `ALLOWED_HOSTS`, CSRF/security middleware, secure cookies,
  HTTPS settings, database passwords, CORS, password validators
- **Code:** SQL injection (it parses the code and follows a query built with f-strings, `+` or `%` through
  variables to where it runs), `@csrf_exempt`, `mark_safe` and `|safe`, `eval`/`pickle`/`shell=True`,
  hard-coded API keys, open redirects
- **Repository:** committed `.env` files, databases and virtualenvs
- **Dependencies:** Django versions past their support period, UTF-16 requirements files

Every finding has a severity, a file and line, and a fix. Settings files named for development
(`local.py`, `dev.py`) and credentials in test files are downgraded automatically. Use `--fail-on high`
to gate a CI pipeline.

It complements Django's `manage.py check --deploy` rather than replacing it: that command checks the
settings of a running app, while this scan works without running anything and also covers code,
repository and dependency problems. Run both when you can.

---

## django-vps-deploy

```bash
npx skills add cmotwere/skills --skill django-vps-deploy
```

Ask Claude *"Deploy this Django app to my VPS"*. It checks the project is ready (DEBUG, secret key,
allowed hosts, static files, CSRF and proxy settings, requirements), asks for your domain, repo, user
and port, then generates a `deploy/` folder:

| File | Purpose |
|---|---|
| `NAME.service` | systemd unit running Gunicorn on `127.0.0.1:PORT` |
| `Caddyfile.NAME` | Caddy site block: automatic HTTPS, static and media files, reverse proxy |
| `env.example` | the environment variables the app reads (no real secrets) |
| `redeploy.sh` | pull, install, migrate, collectstatic, restart, health check |
| `DEPLOY.md` | first-deploy commands with every value filled in, plus troubleshooting |

Built for shared servers: it checks the port, domain and service name are free, and backs up and
validates the Caddyfile before reloading so other sites stay up. It never connects to your server;
you run every command yourself.

---

## ad-spend-review

```bash
npx skills add cmotwere/skills --skill ad-spend-review
```

Checks your Google Ads, Meta and Microsoft Ads campaigns against your own targets and writes a
client-ready report, from the CSV exports you can already download.
**No API access, no ad account logins, and it never changes anything in your accounts.**

### What it checks

- **Cost per lead or sale against target** for every campaign, with thresholds tied to each
  campaign's own target, so the same rules work for a $5 lead and a $500 lead.
- **Return on ad spend** against target, for e-commerce.
- **Overspending** beyond the daily budget.
- **Broken conversion tracking**: a sudden conversion drop is flagged as a tracking problem first,
  so you don't cut a campaign that's actually working.
- **Creative fatigue** on Meta: people seeing the same ad too often while clicks fall.
- **Hidden winners**: campaigns beating target but held back by budget.
- **Awareness campaigns**, judged on reach cost and frequency rather than conversions.

Industry presets: lead generation, local services, e-commerce, B2B / high-ticket and SaaS free
trials. The scripts need only Python 3.9+, with no extra packages.

### Try it in 30 seconds

```bash
python skills/ad-spend-review/scripts/selftest.py
```

It reviews a bundled sample dental practice with planted problems and shows each one being found
(9/9 checks).

### Example

Ask Claude: *"Review last week's ad spend for Bright Smile Dental. The exports are in
clients/bright-smile/exports."* It imports the files, runs the checks, and writes a report like
this (excerpt from the bundled sample):

```
Summary
- Spend: $3,861.18 (▲ 9% vs previous period)
- Conversions: 75.6 (▼ 27%, worse)
- Cost per conversion: $51.07 (▲ 50%, worse)

Critical (3)
- Meta - Retargeting: Conversions dropped 100% (22.0 -> 0.0) vs the previous 7 days.
  A drop this sharp is often a tracking break, not a real performance change.
  Next step: Check tracking/pixel setup before assuming this is a real performance change.
- Performance Max - New Patients: Spent $943.76 against a $700.00 budget (35% over).
  Next step: Confirm the daily budget cap is set correctly on the platform.
- Search - Dental Implants: CPA is $211.74, 76% above target ($120.00).
  Next step: Review targeting and search terms/placements for this campaign.

Opportunities (2)
- Search - Emergency Dentist: Beating target (CPA $39.83) while using 98% of budget:
  likely held back by budget.
```

The same report is also written as a client-ready HTML page with your agency's name on it.

### Other ways to install

- **Claude Code (manual):** copy [`skills/ad-spend-review/`](skills/ad-spend-review) to
  `~/.claude/skills/ad-spend-review/` (or your project's `.claude/skills/`), then ask Claude to
  "review my ad spend".
- **claude.ai:** zip the `skills/ad-spend-review` folder and upload it under
  Settings → Capabilities → Skills.

Then follow its `SKILL.md`: set up a client, drop the exports into its `exports/` folder, and run
the review. `references/exporting.md` shows exactly which reports to download from each platform.

---

## About

Built by [Charles Otwere](https://charlesotwere.com), full-stack Django developer and M.S.
Computer Information Systems & Business Analytics student at West Texas A&M University, with a
decade in marketing, sales and product development before software.

## License

MIT. See [LICENSE](LICENSE).
