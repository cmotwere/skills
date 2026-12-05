# csv-insights

**What's wrong with this CSV?** Finds the problems that quietly break an analysis (broken rows, duplicates,
spelling variants, extreme values, bad dates), writes a cleaned copy, and produces an HTML report with charts.

**Best for:** analysts and students handed a messy export · small businesses checking sales or inventory
files · anyone about to load a CSV into a dashboard or database

![Example report](../../docs/images/csv-insights.png)

## Install

```bash
npx skills add cmotwere/skills --skill csv-insights
```

Or copy this folder into `~/.claude/skills/csv-insights/` (Claude Code), or zip it and upload it in claude.ai
under Settings → Capabilities → Skills. Needs Python 3.9 or newer; no packages to install.

Check it works on your machine: `python scripts/selftest.py` should print **30/30 checks passed**.

## Ask it

- *"What's wrong with sales_export.csv?"*
- *"Clean this file and tell me what you changed."*
- *"Summarise this dataset: totals, date range, top categories."*

## What it handles

UTF-8, UTF-16 and Windows-1252 files; comma, semicolon, tab and pipe delimiters; `$1,234.50`, `(45.00)`,
`12%` and `12,5` style numbers; dates in any common format, with a check for month/day vs day/month.
About 200,000 rows takes roughly 5 seconds.

## What it finds

- **Broken rows** (an unquoted comma shifting columns), **exact duplicates**, empty rows
- **Spelling variants** that split one category: `Accra` / `accra` / `ACCRA`
- **Extreme values** with row numbers (an extra zero turning 9,850 into 98,500)
- **Invalid and future dates**, numbers stored as text, **repeated IDs**, missing-value placeholders (`N/A`, `-`, `null`)
- Totals, averages, medians, date ranges, top categories and strong correlations

## What you get

`report.html`, `report.md` and `profile.json`. With `--clean`: `cleaned.csv` (ISO dates, plain numbers,
unified spellings, true/false), `cleaning_log.json`, and `ragged_rows.csv` with broken rows set aside to fix
by hand. See real ones in [examples/](examples/): [report.html](examples/report.html) ·
[report.md](examples/report.md) · [cleaned.csv](examples/cleaned.csv).

## What it never does

It never modifies or overwrites the original file, and it never estimates figures: every number comes from the data.

## Folder layout

```
csv-insights/
├── SKILL.md        instructions the agent follows
├── README.md       this page
├── scripts/        the code, including selftest.py
├── references/     detailed rules and how-tos the agent reads when needed
├── assets/         sample inputs used by the self-test
└── examples/       real output generated from the samples
```

---

Part of [cmotwere/skills](https://github.com/cmotwere/skills). MIT licensed. Issues and suggestions welcome.
