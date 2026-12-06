# CSV insights: sample_store_visits.csv

208 rows × 11 columns · utf-8 · comma-separated · 100.0% of cells filled

## Issues

- 'region': 'Ashantii' (1) looks like a typo of 'Ashanti' (52).
- 'visitors' has 1 extreme value(s) far outside the typical range 218.75–341 (row 122: 3,450). Row 122 would be typical with fewer zeros (345): possibly a typo.
- 'visit_date' mixes date formats: 2 value(s) differ from the rest (row 35: '05 Feb 2026'). They are read correctly and the cleaned file uses one format.
- 'store_code' has codes with leading zeros (row 2: 0142); kept as text so the zeros aren't lost.
- 'country' has the same value in every row.
- 'sales_incl_vat' is always about 1.2 × 'sales': one is calculated from the other.

## Suggested fixes

| Column | Problem | What to do | |
|---|---|---|---|
| region | 'Ashantii' (1) looks like a typo of 'Ashanti' (52) | If it's the same, replace 'Ashantii' with 'Ashanti'. Not changed automatically. | Needs a decision |
| visitors | row 122: 3,450 is far outside the usual range | Check it against the source. It would be 345 with 1 fewer zero(s), which is typical for this column. Not changed automatically. | Needs a decision |
| store_code | codes with leading zeros (row 2: 0142) | Kept as text so the zeros survive. In Excel, import this column as Text, or the zeros disappear. | Done |
| visit_date | dates not in YYYY-MM-DD, including 2 in a second format | Converted to ISO dates (YYYY-MM-DD). | Done |
| country | the same value in every row | Delete the column if it adds nothing; keep it if other files you combine with this one differ. | Needs a decision |
| sales / sales_incl_vat | 'sales_incl_vat' is always about 1.2 × 'sales' | One is calculated from the other. Don't add or average both as separate measures. | Needs a decision |
| promo | yes/no values written different ways | Set to true/false. | Done |

## Key facts

- 'visit_id' is unique in every row: likely the record ID.
- 'visit_date' runs from 2026-01-06 to 2026-07-04.
- 'store_code': 8 distinct values; most common is '0142' (12%).
- 'region': 5 distinct values; most common is 'Ashanti' (25%).
- 'country': 1 distinct values; most common is 'Ghana' (100%).
- 'ad_spend': total 6,509.40, average 31.30, median 30.08, range 13.49 to 56.97.
- 'visitors': total 61,756, average 296.90, median 280, range 123 to 3,450.
- 'basket_size': total 8,121.01, average 39.04, median 37.64, range 10.45 to 68.03.
- 'sales': total 730,157.06, average 3,510.37, median 3,204.36, range 590.36 to 9,197.69.
- 'sales_incl_vat': total 876,188.50, average 4,212.44, median 3,845.24, range 708.43 to 11,037.23.

## Relationships

_Associations in this file, not proof of cause._

- sales & sales_incl_vat: strong, r = 1.0 (rank r = 1.0, 208 rows); sales_incl_vat ≈ 1.2 × sales
- ad_spend & visitors: strong, r = 0.933 (rank r = 0.936, 207 rows)
- basket_size & sales: strong, r = 0.914 (rank r = 0.933, 208 rows)
- visitors & sales: strong, r = 0.893 (rank r = 0.905, 207 rows)
- ad_spend & sales: strong, r = 0.824 (rank r = 0.854, 208 rows)
- visitors & basket_size: strong, r = 0.698 (rank r = 0.72, 207 rows)
- ad_spend & basket_size: moderate, r = 0.644 (rank r = 0.683, 208 rows)

**Average sales by store_code** (η² = 0.829)

| group | rows | average | median | total |
|---|---|---|---|---|
| 0157 | 26 | 6,005.07 | 6,036.14 | 156,131.85 |
| 0142 | 26 | 6,004.31 | 6,037.14 | 156,112.19 |
| 0203 | 26 | 4,009.62 | 3,821.07 | 104,250 |
| 0218 | 26 | 3,992.71 | 3,833.57 | 103,810.56 |
| 0311 | 26 | 2,708.59 | 2,674.52 | 70,423.26 |
| 0305 | 26 | 2,616.45 | 2,610.45 | 68,027.72 |
| 0409 | 26 | 1,500.90 | 1,468.97 | 39,023.49 |
| 0412 | 26 | 1,245.31 | 1,209.20 | 32,377.99 |

**Average sales by region** (η² = 0.829)

| group | rows | average | median | total |
|---|---|---|---|---|
| Greater Accra | 51 | 6,023.60 | 6,113.68 | 307,203.72 |
| Ashanti | 52 | 4,001.16 | 3,821.07 | 208,060.56 |
| Western | 52 | 2,662.52 | 2,641.95 | 138,450.98 |
| Northern | 52 | 1,373.11 | 1,323.81 | 71,401.48 |

**Average basket_size by store_code** (η² = 0.809)

| group | rows | average | median | total |
|---|---|---|---|---|
| 0157 | 26 | 56.52 | 57.81 | 1,469.52 |
| 0142 | 26 | 55.49 | 55.74 | 1,442.82 |
| 0218 | 26 | 41.88 | 40.09 | 1,088.85 |
| 0203 | 26 | 41.31 | 41.54 | 1,073.97 |
| 0311 | 26 | 35.53 | 34.73 | 923.75 |
| 0305 | 26 | 34.14 | 34.02 | 887.65 |
| 0409 | 26 | 25.12 | 26.60 | 653.08 |
| 0412 | 26 | 22.36 | 20.69 | 581.37 |

**Average basket_size by region** (η² = 0.803)

| group | rows | average | median | total |
|---|---|---|---|---|
| Greater Accra | 51 | 55.94 | 56.19 | 2,852.92 |
| Ashanti | 52 | 41.59 | 40.48 | 2,162.82 |
| Western | 52 | 34.83 | 34.19 | 1,811.40 |
| Northern | 52 | 23.74 | 22.96 | 1,234.45 |

**By month**

- 'ad_spend' by month of 'visit_date': highest total in 2026-06; 2026-01 872.84 → 2026-07 256.69 (partial months marked in the chart).
- 'visitors' by month of 'visit_date': highest total in 2026-05; 2026-01 8,040 → 2026-07 2,234 (partial months marked in the chart).
- 'basket_size' by month of 'visit_date': highest average in 2026-06; 2026-01 40.93 → 2026-07 37.01.

## Cleaning applied

- booleans set to true/false: 208
- numbers normalised: 10
- dates converted to ISO (YYYY-MM-DD): 2
- rows written to cleaned.csv: 208
