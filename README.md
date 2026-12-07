# Agent skills: code decides, AI explains

[![Self-tests](https://github.com/cmotwere/skills/actions/workflows/selftests.yml/badge.svg)](https://github.com/cmotwere/skills/actions/workflows/selftests.yml)
![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-3776ab)
![No dependencies](https://img.shields.io/badge/dependencies-none-2ea44f)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue)](LICENSE)

Seven open-source [Agent Skills](https://agentskills.io) for Claude Code, claude.ai, Codex, Cursor and other
agents that support the `SKILL.md` format. Each one handles a real job: cleaning up generic writing, checking
data, securing and deploying Django apps, making repos safe to publish, and reviewing ad spend.

**The rule behind all of them:** a script does the checking and the agent explains the results. The same
input always gives the same findings, every number comes from your data, and every skill proves it works
with its own self-test.

## Pick a skill

| Skill | Best for | Ask it | You get |
|---|---|---|---|
| [**writing-cleaner**](skills/writing-cleaner) | Anyone editing a post, email, cover letter or README | *"Make this sound less like AI."* | A 0-100 score from 60+ generic-writing patterns, every one highlighted, a rewrite and a before/after check |
| [**repo-launch-check**](skills/repo-launch-check) | Anyone about to make a repo public or share it with recruiters | *"Is this repo safe to make public?"* | READY / NOT READY verdict: 39 kinds of leaked keys (incl. git history), committed `.env` and databases, README and license gaps; runs in CI |
| [**csv-insights**](skills/csv-insights) | Analysts handed a messy export | *"What's wrong with this CSV?"* | Data-quality report with charts, suggested fixes, correlations and trends, a cleaned copy and a log of every change |
| [**data-dictionary**](skills/data-dictionary) | Documenting a dataset, database or Django app | *"Document this database."* | Field-by-field dictionary, ER diagram, broken links, data-quality notes, personal data found by name and value |
| [**django-security-review**](skills/django-security-review) | Django developers before deploy or release | *"Review my Django project's security."* | Verdict and prioritised findings with file, line, fix and OWASP area: settings, SQL injection, SSRF, secrets |
| [**django-vps-deploy**](skills/django-vps-deploy) | Moving from `runserver` to your own server | *"Deploy this app to my VPS."* | systemd or Docker, Caddy or Nginx, a filled-in guide, one-command redeploys, several apps per server |
| [**ad-spend-review**](skills/ad-spend-review) | Freelance marketers and small agencies | *"Review last week's ad spend."* | Client-ready report across Google, Meta/Instagram, TikTok, LinkedIn, Amazon and more: cost vs target, tracking breaks, weak placements, hidden winners |

## See what they produce

<table>
<tr>
<td width="50%"><a href="skills/writing-cleaner"><img src="docs/images/writing-cleaner.png" alt="writing-cleaner report"></a><br><b>writing-cleaner</b>: a generic post scored 20/100, every pattern highlighted; its rewrite scores 100</td>
<td width="50%"><a href="skills/django-security-review"><img src="docs/images/django-security-review.png" alt="django-security-review report"></a><br><b>django-security-review</b>: a verdict and the findings to fix first</td>
</tr>
<tr>
<td width="50%"><a href="skills/csv-insights"><img src="docs/images/csv-insights.png" alt="csv-insights report"></a><br><b>csv-insights</b>: duplicates, spelling variants and an extra-zero outlier, found in a messy sales file</td>
<td width="50%"><a href="skills/ad-spend-review"><img src="docs/images/ad-spend-review.png" alt="ad-spend-review report"></a><br><b>ad-spend-review</b>: a client-ready weekly report with next steps</td>
</tr>
<tr>
<td><a href="skills/repo-launch-check"><img src="docs/images/repo-launch-check.png" alt="repo-launch-check report"></a><br><b>repo-launch-check</b>: a GitHub token found in history, and a committed <code>.env</code></td>
<td><a href="skills/data-dictionary"><img src="docs/images/data-dictionary.png" alt="data-dictionary output"></a><br><b>data-dictionary</b>: tables, relationships and an orphaned customer ID</td>
</tr>
</table>

Every skill folder has an `examples/` folder with real output generated from its sample data, so you can
open a report before installing anything.

## Install

**One command** (installs into Claude Code, Codex, Cursor and 20+ other agents):

```bash
npx skills add cmotwere/skills --skill csv-insights
```

Swap `csv-insights` for any skill name above.

**Claude Code, manually:** copy a skill folder into `~/.claude/skills/` (all projects) or your project's
`.claude/skills/`.

**claude.ai:** zip a skill folder and upload it under Settings → Capabilities → Skills.

Then just ask in plain words, e.g. *"check this CSV"*. The agent loads the skill when it's relevant.

**Requirements:** Python 3.9 or newer. Nothing to `pip install`. `git` is used by the repo checks when available.

## Why you can trust them

- **Tested, not guessed.** 300 automated checks across the seven skills, run on Python 3.9 and 3.13 (and Windows)
  on every push. Run any skill's own test with `python scripts/selftest.py`.
- **Read-only by default.** No skill changes your files, accounts or servers without asking. The deploy skill
  never connects to your server, and the ad review never logs into an ad account.
- **Private by design.** Secret values are masked in reports, and personal data (names, emails, phones) is
  kept out of data dictionaries unless you ask for it.
- **Honest about limits.** Each skill's `SKILL.md` tells the agent what the checks don't cover and to say so.

## Repository layout

```
skills/<skill-name>/
├── SKILL.md       what the agent reads: when to use the skill and how
├── README.md      what people read: what it does, examples, install
├── scripts/       the code, plus selftest.py
├── references/    detailed rules the agent reads only when needed
├── assets/        sample inputs for the self-test
└── examples/      real output generated from the samples
```

Want to add or improve a skill? See [CONTRIBUTING.md](CONTRIBUTING.md) and the
[skill template](templates/skill-template).

## About

Built by [Charles Otwere](https://charlesotwere.com), full-stack Django developer and M.S. Computer
Information Systems & Business Analytics student at West Texas A&M University, after a decade in
marketing, sales and product development. These skills turn checks I used to do by hand into code.

## License

MIT. See [LICENSE](LICENSE).
