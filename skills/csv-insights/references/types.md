# How columns are typed

A column gets a type when at least **95%** of its non-missing values fit it. Values that don't fit are
counted as `bad_count` and listed with row numbers in `bad_values` (up to 5).

Checked in this order:

| Type | Fits when the value is… |
|---|---|
| boolean | true/false, yes/no, y/n, t/f (any case), with at most 4 distinct spellings |
| integer / decimal | a number, optionally with currency (`$ € £ ¥ ₵ ₦ ₹`, `GH₵`, `GHS`), thousands separators (`1,234` or `1.234,50`), decimal comma (`12,5`), `%`, a leading minus or brackets for negatives `(45.00)` |
| date | parses with one format throughout: ISO (`2026-03-05`), US (`03/05/2026`), day-first (`05/03/2026`), dotted (`05.03.2026`), `05-Mar-2026`, `Mar 5, 2026`, with or without time |
| email | 80% or more look like `name@domain.tld` |
| category | text with few distinct values: at most 20, or 5% of rows if larger |
| text | anything else |

**Missing values**: blank, `NA`, `N/A`, `null`, `None`, `NaN`, `-`, `--`, `?`, `#N/A`, `missing`, `nil`
(any case).

**Dates, month or day first**: if both `%m/%d/%Y` and `%d/%m/%Y` parse every value (all days ≤ 12),
the column is flagged as ambiguous and read month-first unless `--day-first` is given.

**Extreme values**: a number is flagged when it is more than 5 × the interquartile range beyond the
25th or 75th percentile (needs 8+ values). That's deliberately strict, so it catches typos like an
extra zero rather than ordinary large values.

**Spelling variants**: values that are identical after lower-casing and collapsing spaces
(`Accra`, `accra`, ` ACCRA `). In category columns the cleaner keeps the most common spelling.

**Repeated IDs**: a column whose name looks like an ID (`id`, `…_id`, `code`, `number`, `sku`, `ref`)
with 90%+ unique values, where some values repeat.

**Correlations**: Pearson r between every pair of numeric columns, reported when |r| ≥ 0.7 over 10+
shared rows. Correlation isn't causation; a pair like price and total is expected.

**Broken (ragged) rows**: rows with more or fewer fields than the header, usually an unquoted comma
inside a value. They are excluded from all column statistics, so they can't skew types or totals.
