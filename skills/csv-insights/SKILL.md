---
name: csv-insights
description: Drop in any CSV and get a data-quality check, a cleaned copy and a short insights report. Detects encoding (UTF-8, UTF-16, Windows-1252) and delimiter, types every column (numbers with currency or commas, dates in any common format, booleans, emails, categories), and finds missing values, duplicates, broken rows, spelling variants like Accra/accra/ACCRA, extreme values, invalid or future dates and repeated IDs. Writes cleaned.csv, an HTML report with charts and a JSON profile. Use when asked to analyse, profile, clean, check or summarise a CSV or spreadsheet export, or to find what's wrong with a data file.
---

# CSV insights

This skill **computes, then explains.** Every number in the answer comes from the script's output,
never from estimating. The input file is never modified.

The script is `scripts/csv_insights.py` (Python 3.9+ standard library only, so no pandas needed).
It handles a few hundred thousand rows in seconds. First time on a machine? Run
`python scripts/selftest.py`. It should print 30/30 checks passed.

## 1. Profile the file

```bash
python scripts/csv_insights.py path/to/file.csv --out path/to/file_insights
```

Add `--clean` when the person wants a cleaned copy (or ask whether they do). Add `--day-first` when
dates are day/month (common outside the US: 05/03/2026 = 5 March).

It prints a JSON summary with the top issues, and writes to `--out`:
- `report.html`: the human-readable report with charts. Hand this over.
- `report.md`: the same findings as text.
- `profile.json`: every column's type, statistics, examples with row numbers.
- With `--clean`: `cleaned.csv`, `cleaning_log.json`, and `ragged_rows.csv` if any rows were broken.

Excel files: ask the person to save the sheet as CSV first (File → Save As → CSV UTF-8), or convert it
with a spreadsheet tool if one is available.

## 2. Explain what you found

Lead with **what will affect their analysis**, in this order:
1. **Structural problems**: broken rows (wrong number of fields), duplicates, empty rows. These change counts and totals.
2. **Values that will mislead**: extreme values (show the row numbers), spelling variants that split one
   category into several, invalid or future dates, numbers stored as text, repeated IDs.
3. **Missing data**: which columns, how much, and whether it matters for what they want to do.
4. **Key facts**: date range, totals, averages and medians, the biggest categories.

Rules:
- **Quote figures exactly** from the output, with row numbers where given ("row 12: 98,500").
  The row numbers are the file's line numbers, with the header as row 1, so they match what the person sees in Excel.
- **When the mean and median differ a lot, say why** (usually an outlier) and use the median for "typical".
- **Ambiguous dates**: if the output says dates could be month/day or day/month, ask which, and rerun with
  `--day-first` if needed. Don't guess silently.
- **Don't invent causes.** "98,500 looks like an extra zero" is a hypothesis, so say it as one.
- If the person asked a specific question (e.g. "which city sells most?"), answer it from `profile.json`
  first, then mention only the issues that affect that answer.

## 3. Cleaning: say exactly what changed

If `--clean` ran, report `cleaning_log.json` in plain words: rows removed (and why), values normalised.
What the cleaner does:
- Trims spaces, turns placeholders (`N/A`, `-`, `null`, …) into blanks.
- Removes exact duplicate rows and empty rows. Sets broken rows aside in `ragged_rows.csv` to fix by hand.
- Numbers become plain (`$1,234.50` → `1234.5`, `(45.00)` → `-45`, `12%` → `12`).
- Dates become ISO `YYYY-MM-DD`. Booleans become `true`/`false`.
- In **category** columns only, spelling variants are unified to the most common spelling.
- Values that don't fit their column's type (e.g. `twelve` in a number column) are **kept as they are**
  and listed in the report, so nothing is silently lost.

`cleaned.csv` is UTF-8 with a BOM so Excel opens accented characters correctly.

## 4. Going further

If they want more (a pivot, a chart of one column by another, a filtered subset), compute it with a
short Python script on `cleaned.csv` and show the code's result, not an estimate. `references/types.md`
explains how each type is detected and the outlier rule.

## Don'ts

- Don't overwrite or rename the person's original file.
- Don't print whole rows of personal data (names, emails, phone numbers) in the reply. Refer to row numbers.
- Don't describe a column as clean because the script found no issues. Say what was checked.
