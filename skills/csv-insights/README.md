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

Check it works on your machine: `python scripts/selftest.py` should print **48/48 checks passed**.

## Ask it

- *"What's wrong with sales_export.csv?"*
- *"Clean this file and tell me what you changed."*
- *"Summarise this dataset: totals, date range, top categories."*
- *"What moves together in this file? Do sales differ by region?"*

## What it handles

UTF-8, UTF-16 and Windows-1252 files; comma, semicolon, tab and pipe delimiters; `$1,234.50`, `(45.00)`,
`12%` and `12,5` style numbers; dates in any common format, with a check for month/day vs day/month.
A 200,000-row file takes about 15 seconds; relationships use a sample of up to 50,000 rows on bigger files (monthly totals always use every row).

## What it finds

- **Broken rows** (an unquoted comma shifting columns), **exact duplicates**, empty rows
- **Spelling variants** that split one category (`Accra` / `accra` / `ACCRA`) and **likely typos** (`Ashantii` vs `Ashanti`)
- **Extreme values** with row numbers, and a hint when extra zeros would explain one (98,500 where 98.50 is typical)
- **Invalid, future and mixed-format dates**, numbers stored as text, **repeated IDs**, missing-value placeholders (`N/A`, `-`, `null`)
- **Codes with leading zeros** (`0142`) kept as text, **constant columns**, and **calculated columns** (`sales_incl_vat` ≈ 1.2 × `sales`)
- Totals, averages, medians, date ranges, top categories

## Relationships

- **Correlations** between every pair of number columns (Pearson and rank), shown as a heatmap
- **Numbers that differ between groups**: average sales by region, with η² so you know how big the difference is
- **Monthly trends** with partial months marked: totals for things you add up, averages for things you don't

Always labelled as associations, not causes; extreme values are left out so one typo can't fake a pattern.

## Suggested fixes

Every problem comes with what to do, marked **Done by --clean** or **Needs a decision**, so you can see what
was fixed automatically and what's yours to choose.

## What you get

`report.html`, `report.md` and `profile.json`. With `--clean`: `cleaned.csv` (ISO dates, plain numbers,
unified spellings, true/false), `cleaning_log.json`, and `ragged_rows.csv` with broken rows set aside to fix
by hand. See real ones in [examples/](examples/):
- a messy sales export: [report.html](examples/report.html) · [report.md](examples/report.md) · [cleaned.csv](examples/cleaned.csv)
- store visits, with relationships: [store_visits_report.html](examples/store_visits_report.html) · [.md](examples/store_visits_report.md)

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
