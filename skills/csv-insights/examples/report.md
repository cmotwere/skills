# CSV insights: sample_sales_messy.csv

40 rows × 9 columns · cp1252 · comma-separated · 90.0% of cells filled

## Issues

- 1 row(s) have a different number of fields than the header (e.g. row 35), often an unquoted comma inside a value. They are left out of the statistics and, when cleaning, written to ragged_rows.csv to fix by hand.
- 1 exact duplicate row(s), e.g. row 27 repeats row 26.
- 'Notes' is missing in 85.0% of rows.
- 'Order ID' looks like an ID but 1 value(s) repeat (e.g. 'ORD-1025' appears 2 times).
- 'Order Date' is mostly dates, but 1 value(s) aren't (row 24: '2026-13-45').
- 'Order Date' has 1 date(s) in the future (e.g. row 18: 2099-03-14).
- 'City' has the same value written different ways, e.g. 'Accra' (11) / 'accra' (1) / 'ACCRA' (1).
- 'Amount' is mostly numbers, but 1 value(s) aren't (row 22: 'twelve').
- 'Amount' has 1 extreme value(s) far outside the typical range 65–239.75 (row 12: 98,500). Row 12 would be typical with fewer zeros (98.50): possibly a typo.
- 'Email' is mostly valid email addresses, but 1 value(s) aren't (row 20: 'not-an-email').
- The file is saved as Windows-1252, not UTF-8. Accented characters may break in other tools; the cleaned file is UTF-8.
- 'Quantity' is missing in 5.0% of rows (2).
- 1 completely empty row(s).
- Header 'City ' had extra spaces; trimmed to 'City'.
- 'City' has 1 value(s) with leading or trailing spaces.
- 'Quantity' uses 'N/A', '-' for missing values; treated as blank.
- 'Amount' has 1 negative value(s): refunds or reversals, or sign errors?
- 'Amount' stores numbers as formatted text (currency, commas or brackets); the cleaned file has plain numbers.

## Suggested fixes

| Column | Problem | What to do | |
|---|---|---|---|
| whole file | 1 exact duplicate row(s) | Removed, keeping the first copy. | Done |
| whole file | 1 row(s) with the wrong number of fields | Open ragged_rows.csv, put quotes around values that contain the delimiter (or remove it), then paste the rows back. | Needs a decision |
| City | 1 value(s) written in different cases or spacing | Unified to the most common spelling. | Done |
| Order ID | 1 ID(s) used more than once | Decide whether they're the same record entered twice or two records that need new IDs. | Needs a decision |
| Order Date | 1 value(s) that aren't dates | Kept as they are and listed in profile.json; correct them at the source. | Needs a decision |
| Order Date | 1 date(s) in the future | Check for typos in the year; fine if they're planned dates. | Needs a decision |
| Amount | 1 value(s) that aren't numbers | Kept as they are and listed in profile.json; correct them at the source. | Needs a decision |
| Amount | row 12: 98,500 is far outside the usual range | Check it against the source. It would be 98.50 with 3 fewer zero(s), which is typical for this column. Not changed automatically. | Needs a decision |
| Email | 1 value(s) that aren't valid email addresses | Kept as they are and listed in profile.json; correct them at the source. | Needs a decision |
| Notes | missing in 85.0% of rows | Find out why it's empty. If it's optional, leave it; if it's broken, don't use it in totals. | Needs a decision |
| whole file | 1 empty row(s) | Removed. | Done |
| Quantity | 2 missing value(s) | Leave them blank (the default) rather than 0. If a filler is needed, the median is 11; say so wherever the numbers are used. | Needs a decision |
| Order Date | dates not in YYYY-MM-DD | Converted to ISO dates (YYYY-MM-DD). | Done |
| City | 1 value(s) with extra spaces | Trimmed. | Done |
| Quantity | placeholders like 'N/A', '-' | Turned into blanks. | Done |
| Amount | numbers stored with currency signs, commas or brackets | Converted to plain numbers. | Done |
| Paid | yes/no values written different ways | Set to true/false. | Done |

## Key facts

- 'Order Date' runs from 2026-01-22 to 2099-03-14.
- 'City': 7 distinct values; most common is 'Accra' (28%).
- 'Product': 5 distinct values; most common is 'Tomato Paste' (35%).
- 'Quantity': total 394, average 10.37, median 11, range 1 to 19.
- 'Amount': total 105,419.75, average 2,703.07, median 144, range -45 to 98,500.
- 'Notes': 1 distinct values; most common is 'rush' (100%).

## Relationships

_Associations in this file, not proof of cause._

- Quantity & Amount: moderate, r = 0.393 (rank r = 0.523, 36 rows)

**By month**

- 'Quantity' by month of 'Order Date': highest total in 2026-06; 2026-01 19 → 2099-03 4 (partial months marked in the chart).
- 'Amount' by month of 'Order Date': highest total in 2026-06; 2026-01 257 → 2099-03 88 (partial months marked in the chart).

## Cleaning applied

- rows set aside in ragged_rows.csv: 1
- empty rows removed: 1
- duplicate rows removed: 1
- dates converted to ISO (YYYY-MM-DD): 38
- numbers normalised: 38
- booleans set to true/false: 39
- spaces trimmed: 1
- spelling variants unified: 2
- missing placeholders blanked: 2
- rows written to cleaned.csv: 39
