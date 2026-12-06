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

A field is flagged, with a **category**, in this order (the first match wins):

| Category | From the field name | From the values (80%+ of a sample) |
|---|---|---|
| special category | health, medical, diagnosis, disability, religion, ethnicity, race, sexual orientation, biometric, criminal, pregnancy, genetic, allergies, medication | |
| government ID | ssn, passport, national_id, tax_id, TIN, driver's licence, NHS number, voter ID, Ghana Card | US SSN pattern `123-45-6789` |
| financial | IBAN, account number, routing number, sort code, card number, CVV, salary, wage, income | card numbers (13–19 digits passing the Luhn check), IBANs |
| contact | email, phone, mobile, tel, fax, WhatsApp | email addresses, phone numbers (7–15 digits, with `+`, a leading 0 or separators) |
| identity | first/last/full/middle name, surname, date of birth, gender, sex, nationality, photo, signature; `name`/`username` in a table about people | |
| location | address, street, postcode, ZIP; latitude/longitude only in tables about people | |
| online identifier | IP address, device ID, MAC address, cookie ID, user agent, session ID; Django `GenericIPAddressField` | IPv4 and IPv6 addresses |

Not flagged: names that describe a personal field without holding it (`email_verified`, `phone_type`,
`address_count`, `is_mobile`), yes/no columns, and coordinates of stores or depots. Values are checked
only when the name didn't already decide, so a column called `contact` full of phone numbers is caught.

Flagged fields show only a count of distinct values (no examples, allowed values or ranges) unless
`--show-personal` is used. The "Personal data" section lists each field with its category, why it was
flagged and a one-line handling note. This is a heuristic, not legal advice: review the list.

## ER diagram

- Solid lines are declared foreign keys; dotted lines are inferred from the data.
- A nullable foreign key is drawn as "zero or one" on the parent side (`}o--o|`), a required one as
  exactly one (`}o--||`).
- The label says how many values are broken, if any.
- Fields are tagged PK, FK and UK (combined when both apply) and personal fields carry a `PII: category`
  comment.
- `--diagram auto` (default) draws every field for up to 10 tables and 120 fields, otherwise only key
  fields; `full`, `keys` and `none` force a choice. Up to 25 fields per table are drawn; the rest are summed
  up in a final row. The diagram is also saved alone as `er_diagram.mmd`, for mermaid.live or other tools.

## Sections of data_dictionary.md

A one-line summary (tables, fields, relationships, broken links, personal-data fields, % described),
contents with working links, the table list, Relationships (diagram and list), **Data quality** (broken
links, fields mostly empty, values that don't match the type, models without a table), **Personal data**,
**Open questions** (inferred links to confirm, fields whose names don't explain them, like `flag2`), then
one section per table with its primary key, what references it, and every field.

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
- The ER diagram shows up to 25 fields per table; big schemas get a key-fields-only diagram.
- The HTML page draws the diagram with Mermaid from a CDN, so it needs an internet connection; the Markdown
  version renders on GitHub without one.
