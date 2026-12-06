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

**Extra-zero hint**: for a high extreme value, if dividing by 10, 100 or 1000 lands inside the typical
range, the report says so ("would be 345 with 1 fewer zero"). It's a hint to check, never a change.

**Possible typos**: in category columns, two values whose spelling is at least 85% similar (and 4+
letters long) where one appears at most a third as often (`Ashantii` 1 vs `Ashanti` 52). Never changed
automatically: `Austria` and `Australia` are similar too.

**Mixed date formats**: values that don't fit the column's main format but do fit another unambiguous one
(`05 Feb 2026` among `2026-02-05`) are read as dates and converted when cleaning. A value that only fits the
opposite day/month order (`25/03/2026` in a month-first column) stays a bad value.

**Codes with leading zeros**: if 10%+ of a column's values look like `0142`, it's typed as text, not a
number, so store codes, ZIP codes and phone numbers keep their zeros in the cleaned file.

**Constant columns**: the same value in every row (with nothing missing).

**Correlations**: Pearson r and Spearman rank r between every pair of number columns (IDs and constant
columns left out), over 10+ shared rows, with rows that are extreme in either column left out. Pairs are
reported from 0.5 (moderate) and 0.7 (strong), using whichever of the two is larger. The rank version
catches relationships that are consistent but not a straight line. Correlation isn't causation.

**Calculated columns**: when r ≥ 0.98 and the ratio between two columns hardly varies (within 1%), one is
reported as about k × the other (`sales_incl_vat` ≈ 1.2 × `sales`). Its other correlations aren't repeated.

**Differences between groups**: for each category with 2–20 groups and each number column, η² (eta squared)
is the share of the number's variation explained by the group. Shown from 0.14 (conventionally a large
effect), with groups of 5+ rows and 30+ rows overall, extreme values left out.

**Monthly trends**: for the first date column, each number column per calendar month: a **total** for
columns whose name suggests something you add up (sales, amount, cost, spend, visitors, quantity, orders…)
and an **average** otherwise (prices, sizes, rates). Months the data only partly covers are marked partial
and aren't picked as the peak.

**Completeness**: the share of cells (rows × columns, after setting aside broken and empty rows) that aren't
missing.

**Broken (ragged) rows**: rows with more or fewer fields than the header, usually an unquoted comma
inside a value. They are excluded from all column statistics, so they can't skew types or totals.
