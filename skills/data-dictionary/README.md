# data-dictionary

**Document a dataset or database in one command.** Every table and field with its type, keys, allowed
values, ranges and missing rates; relationships, declared or inferred from the data; broken links;
personal data flagged; and an ER diagram that renders on GitHub.

**Best for:** analysts onboarding to a new dataset · developers documenting a Django app · research projects
that need a codebook · handing a database to someone else

![Example data dictionary](../../docs/images/data-dictionary.png)

## Install

```bash
npx skills add cmotwere/skills --skill data-dictionary
```

Or copy this folder into `~/.claude/skills/data-dictionary/` (Claude Code), or zip it and upload it in claude.ai
under Settings → Capabilities → Skills. Needs Python 3.9 or newer; no packages to install.

Check it works on your machine: `python scripts/selftest.py` should print **43/43 checks passed**.

## Ask it

- *"Make a data dictionary for these CSVs."*
- *"Document this SQLite database, with an ER diagram."*
- *"Explain the data model of this Django project."*

## Sources it reads

| Source | What it gets |
|---|---|
| CSV files or a folder of them | each file is a table; links between files are inferred with a match rate |
| SQLite (`.sqlite3`, `.db`) | tables, primary keys, unique indexes, foreign keys, defaults, and the data itself |
| Django `models.py` or project | fields, choices (including `TextChoices`), defaults, `help_text`, foreign keys, `Meta.db_table` |
| Django project **plus** its database | both: definitions from the code, real row counts and missing rates from the data |

## What it finds that's easy to miss

- **Broken links:** orders pointing at a customer who doesn't exist. SQLite doesn't enforce foreign keys by default, so this is common.
- **Personal data**, by category: contact, identity, location, financial, government ID, online identifier and
  special-category data like health. Found from field names *and* values, so a column called `contact` full of phone
  numbers, or card numbers that pass the Luhn check, are caught. Values never reach the output unless you ask.
- **Data-quality problems:** mostly-empty fields, values that don't fit the type, models never migrated.
- **Open questions:** inferred links to confirm, and fields like `flag2` whose names don't explain them.
- **Undocumented fields:** a descriptions file lets you, or Claude as clearly marked drafts, fill in what each field means. Descriptions survive regeneration.

## What you get

`data_dictionary.md`: a one-line summary, contents, an ER diagram that renders on GitHub (solid lines declared,
dotted inferred, optional links shown as optional, broken links counted, personal fields marked), data quality,
personal data, open questions, and every table with its primary key and what references it. Also
`data_dictionary.html`, `data_dictionary.json`, `er_diagram.mmd` and `descriptions_template.json`. See real ones: [examples/data_dictionary.md](examples/data_dictionary.md) ·
[examples/data_dictionary.html](examples/data_dictionary.html).

## What it never does

It reads your files and databases read-only and never changes them. It doesn't connect to production
databases; use an export or a copy.

## Folder layout

```
data-dictionary/
├── SKILL.md        instructions the agent follows
├── README.md       this page
├── scripts/        the code, including selftest.py
├── references/     detailed rules and how-tos the agent reads when needed
├── assets/         sample inputs used by the self-test
└── examples/       real output generated from the samples
```

---

Part of [cmotwere/skills](https://github.com/cmotwere/skills). MIT licensed. Issues and suggestions welcome.
