# Details

## How types are detected

CSV and SQLite columns are typed from their values with the same rules as the csv-insights skill: a
type is chosen when 95% of non-missing values fit (integer, decimal, date, boolean, email, category,
text). SQLite's declared type is shown separately as `declared_type`. Django fields use their field
class (`CharField` becomes text, `ForeignKey` becomes a reference, and so on).

## Keys

- **PK**: declared primary key (SQLite, Django; Django adds an implicit `id` when none is declared).
- **PK (inferred)**: in a CSV, an ID-like column that is unique and never blank.
- **unique**: a declared unique index or `unique=True`.
- **unique (observed)**: an ID-like column (`…id`, `code`, `sku`, `email`, `ref`, `number`, `uuid`, `slug`) whose values
  happen to be unique in this data. Other columns are never marked unique from data alone, since small
  tables are often unique by chance.
- **FK**: the field references another table.

## Relationships

- **Declared**: SQLite `REFERENCES` clauses and Django `ForeignKey` / `OneToOneField` / `ManyToManyField`.
- **Inferred** (CSV and SQLite without declared keys): column A.x is linked to B.y when B.y is a key,
  the names match (`customer_id` ↔ `customers.customer_id`, or `customer_id` ↔ `customers.id`), and at
  least 90% of A.x's distinct values exist in B.y. The match rate is reported.
- **Broken links**: for any relationship where both sides have data, values with no match are counted
  and up to 5 examples listed.

## Personal data

Fields are flagged when the name suggests it (email, phone, first/last/full name, address, postcode,
date of birth, national ID, passport, salary, card, IBAN, IP address), when values are emails, or when
a `name`/`username` column sits in a table about people (employees, customers, users, students,
patients, members, tenants, …). Flagged fields show only a distinct count unless `--show-personal`
is used. This is a heuristic: review the list.

## descriptions.json

```json
{
  "tables": {
    "orders": {
      "description": "One row per order line.",
      "columns": {
        "status": "Where the order is in fulfilment",
        "discount_pct": {"text": "Discount applied, in percent", "draft": true}
      }
    }
  }
}
```

Entries for tables or columns that no longer exist are ignored, so the file survives schema changes.

## PostgreSQL or MySQL

The script reads SQLite directly. For other databases, either export the tables to CSV
(`\copy table TO 'table.csv' CSV HEADER` in psql), or document the Django models together with
a local SQLite copy of the data. Declared foreign keys are only read from SQLite and Django; for CSV
exports, links are inferred.

## Limits

- SQLite tables are profiled from their first 100,000 rows (row counts are exact).
- Django models are read statically: fields created dynamically, abstract-model inheritance and
  third-party custom field classes are listed by class name without deeper detail.
- The ER diagram shows the first 25 columns of each table.
