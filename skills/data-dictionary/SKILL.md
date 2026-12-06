---
name: data-dictionary
description: Write a data dictionary for CSV files, a SQLite database or a Django project's models, or Django models together with their database. Documents every table and field (type, keys, nullability, allowed values, ranges, missing-data rates, examples), finds relationships (declared foreign keys, plus links inferred from the data with match rates), flags broken links such as orders pointing at customers that don't exist, finds personal data from field names and values (emails, phones, IP addresses, card numbers, national IDs, health fields) with a category for each and hides their values, and draws a Mermaid ER diagram with declared and inferred links. Adds data-quality notes and open questions. Outputs Markdown, HTML and JSON, with a descriptions file to fill in and merge. Use when asked to document a dataset or database, explain what the fields mean, make a data dictionary or ER diagram, or onboard someone to a data model.
---

# Data dictionary

This skill **computes the facts and leaves the meaning to people.** Types, keys, ranges, missing rates
and relationships come from the data and the code. Descriptions come from the source (Django
`help_text`, `verbose_name`, docstrings), from the person, or from drafts you write that are clearly
marked as drafts. Sources are never modified.

Script: `scripts/data_dictionary.py` (Python 3.9+ standard library only). First time on a machine? Run
`python scripts/selftest.py`, which should print 43/43 checks passed.

## 1. Generate

```bash
python scripts/data_dictionary.py SOURCE [SOURCE ...] --out path/to/dictionary --title "Sales data dictionary"
```

| Source | What it reads |
|---|---|
| `orders.csv` or a folder of CSVs | each file becomes a table; links between files are inferred |
| `app.sqlite3` / `.db` / `.sqlite` | tables, columns, primary keys, unique indexes, foreign keys, defaults, data (first 100,000 rows per table) |
| a Django project folder or `models.py` | models, fields, choices, defaults, `help_text`, foreign keys, `Meta.db_table` |
| Django project **and** its SQLite file | both: model definitions plus real row counts, missing rates and observed values |

Options: `--descriptions file.json` merges written descriptions; `--show-personal` shows real values for
personal-data fields (default: hidden); `--day-first` for day/month dates; `--diagram keys` draws only key
fields (automatic for big schemas), `--diagram none` skips the diagram.

Outputs in `--out`: `data_dictionary.md` (renders on GitHub, including the ER diagram),
`data_dictionary.html` (shareable page), `data_dictionary.json`, `er_diagram.mmd` and
`descriptions_template.json`. The Markdown opens with a one-line summary and has Data quality, Personal
data and Open questions sections before the tables.

## 2. Report what matters

From the JSON summary, tell the person:
- **Tables and size**, one line.
- **Relationships**, and especially **`broken_links`**: values that point at rows that don't exist
  (e.g. an order for customer 99). These are real data-integrity problems; SQLite doesn't enforce foreign
  keys by default, so they're common. Give the examples.
- **Inferred links** are guesses from names and matching values. Say so, with the match rate, and ask
  the person to confirm them.
- **Personal-data fields** found, by category (`personal_data_fields`), and that their values were kept out
  of the output. Flag special-category and government-ID fields first: they carry the most risk.
- **`data_quality`**: mostly-empty fields, values that don't match the type, models without tables.
- How many fields still have **no description** (`documented_pct`), and the **open questions**: inferred links
  to confirm and fields whose names don't explain them. Ask the person about those rather than guessing.

## 3. Descriptions: draft, then confirm

Offer to draft descriptions for fields that have none. Base each draft only on evidence: the field and
table names, the type, allowed values, ranges and examples. Write them into a copy of
`descriptions_template.json` as `{"text": "...", "draft": true}`, then rerun with `--descriptions`. Drafts
appear marked *(draft)*. When the person confirms or edits one, change it to a plain string (or set
`"draft": false`) and rerun.

Good draft: `status` with values paid/shipped/refunded becomes "Where the order is in fulfilment: paid, shipped
or refunded." Don't invent business rules the data doesn't show ("refunds are processed within 30 days").
When the meaning is unclear (`flag2`, `code`), leave it blank and list it as a question for the person.

## 4. Keeping it current

The dictionary is a snapshot. Suggest committing the `.md` next to the code or data and rerunning the
same command after schema changes; the descriptions file carries the human-written parts forward.

## Don'ts

- Don't paste personal data into the reply or the dictionary. Use `--show-personal` only when the person asks
  and the output stays private.
- Don't present inferred relationships or drafted descriptions as facts.
- Don't connect to production databases. Use an export or a copy of the SQLite file.

`references/details.md` explains detection rules, the JSON format and PostgreSQL/MySQL workarounds.
