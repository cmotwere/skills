# CSV insights: sample_sales_messy.csv

40 rows × 9 columns · cp1252 · comma-separated

## Issues

- 1 row(s) have a different number of fields than the header (e.g. row 35), often an unquoted comma inside a value. They are left out of the statistics and, when cleaning, written to ragged_rows.csv to fix by hand.
- 1 exact duplicate row(s), e.g. row 27 repeats row 26.
- 'Notes' is missing in 85.0% of rows.
- 'Order ID' looks like an ID but 1 value(s) repeat (e.g. 'ORD-1025' appears 2 times).
- 'Order Date' is mostly dates, but 1 value(s) aren't (row 24: '2026-13-45').
- 'Order Date' has 1 date(s) in the future (e.g. row 18: 2099-03-14).
- 'City' has the same value written different ways, e.g. 'Accra' (11) / 'accra' (1) / 'ACCRA' (1).
- 'Amount' is mostly numbers, but 1 value(s) aren't (row 22: 'twelve').
- 'Amount' has 1 extreme value(s) far outside the typical range 65–239.75 (row 12: 98,500). Check for typos or extra zeros.
- 'Email' is mostly valid email addresses, but 1 value(s) aren't (row 20: 'not-an-email').
- The file is saved as Windows-1252, not UTF-8. Accented characters may break in other tools; the cleaned file is UTF-8.
- 'Quantity' is missing in 5.0% of rows (2).
- 1 completely empty row(s).
- Header 'City ' had extra spaces; trimmed to 'City'.
- 'City' has 1 value(s) with leading or trailing spaces.
- 'Quantity' uses 'N/A', '-' for missing values; treated as blank.
- 'Amount' has 1 negative value(s): refunds or reversals, or sign errors?
- 'Amount' stores numbers as formatted text (currency, commas or brackets); the cleaned file has plain numbers.

## Key facts

- 'Order Date' runs from 2026-01-22 to 2099-03-14.
- 'City': 7 distinct values; most common is 'Accra' (28%).
- 'Product': 5 distinct values; most common is 'Tomato Paste' (35%).
- 'Quantity': total 394, average 10.37, median 11, range 1 to 19.
- 'Amount': total 105,419.75, average 2,703.07, median 144, range -45 to 98,500.
- 'Notes': 1 distinct values; most common is 'rush' (100%).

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
