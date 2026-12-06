# Data dictionary: sample shop (CSV)

Generated 2026-12-06 from: shop_csv

**3 tables · 18 fields · 2 relationships (2 inferred) · 1 broken link(s) · 3 personal-data field(s) · 0% of fields described**

## Contents

- [customers](#customers)
- [orders](#orders)
- [products](#products)
- [Relationships](#relationships)
- [Data quality](#data-quality)
- [Personal data](#personal-data)
- [Open questions](#open-questions)

| Table | Rows | Fields | Description |
|---|---|---|---|
| [customers](#customers) | 30 | 7 |  |
| [orders](#orders) | 80 | 7 |  |
| [products](#products) | 6 | 4 |  |

## Relationships

```mermaid
erDiagram
    CUSTOMERS {
        integer customer_id PK
        text first_name "PII: identity"
        text last_name "PII: identity"
        text email UK "PII: contact"
        text city
        date signup_date
        text loyalty_tier
    }
    ORDERS {
        integer order_id PK
        integer customer_id FK
        text product_id FK
        integer quantity
        date order_date
        text status
        integer discount_pct
    }
    PRODUCTS {
        text product_id PK
        text name
        text category
        decimal unit_price
    }
    ORDERS }o..|| CUSTOMERS : "customer_id (inferred), 1 broken"
    ORDERS }o..|| PRODUCTS : "product_id (inferred)"
```

Solid lines are declared foreign keys, dotted lines are inferred from the data. Fields marked PII hold personal data.

- `orders.customer_id` → `customers.customer_id` (many-to-one, inferred, 96.6% of values match, 1 value(s) with no match, e.g. 99)
- `orders.product_id` → `products.product_id` (many-to-one, inferred, 100.0% of values match)

## Data quality

- `orders.customer_id`: 1 value(s) point at rows that don't exist in `customers` (e.g. 99).
- `orders.discount_pct`: missing in 67.5% of rows.

## Personal data

Values of these fields are kept out of this document.

| Field | Category | Why it was flagged | Handling |
|---|---|---|---|
| `customers.first_name` | identity | field name | Personal data: limit access and exports. |
| `customers.last_name` | identity | field name | Personal data: limit access and exports. |
| `customers.email` | contact | field name | Personal data: limit who can export it; use for the purpose it was collected for. |

Flagged from field names and value patterns; review the list. Not legal advice.

## Open questions

- Is `orders.customer_id` really a link to `customers.customer_id`? (inferred from names and a 96.6% value match)
- Is `orders.product_id` really a link to `products.product_id`? (inferred from names and a 100.0% value match)

## customers

Source: `customers.csv` · Rows: 30 · Primary key: `customer_id`

Referenced by: `orders.customer_id`

| Field | Type | Key | Nullable | Missing | Description | Details |
|---|---|---|---|---|---|---|
| `customer_id` | integer | PK (inferred) | no | 0.0% |  | Range: 1 to 30 |
| `first_name` 🔒 | text (category) |  | no | 0.0% |  | Personal data: identity; Values hidden: personal data (11 distinct) |
| `last_name` 🔒 | text (category) |  | no | 0.0% |  | Personal data: identity; Values hidden: personal data (8 distinct) |
| `email` 🔒 | text (email) | unique (observed) | no | 0.0% |  | Personal data: contact; Values hidden: personal data (30 distinct) |
| `city` | text (category) |  | no | 0.0% |  | Values: Accra, Cape Coast, Kumasi, Takoradi, Tamale |
| `signup_date` | date |  | no | 0.0% |  | Range: 2025-01-19 to 2025-12-26; Format %Y-%m-%d |
| `loyalty_tier` | text (category) |  | no | 0.0% |  | Values: Bronze, Gold, Silver |

## orders

Source: `orders.csv` · Rows: 80 · Primary key: `order_id`

| Field | Type | Key | Nullable | Missing | Description | Details |
|---|---|---|---|---|---|---|
| `order_id` | integer | PK (inferred) | no | 0.0% |  | Range: 1,001 to 1,080 |
| `customer_id` | integer | FK | no | 0.0% |  | References customers.customer_id (inferred, 96.6% match); Range: 1 to 99 |
| `product_id` | text (category) | FK | no | 0.0% |  | References products.product_id (inferred, 100.0% match); Values: P-100, P-101, P-102, P-103, P-104, P-105 |
| `quantity` | integer |  | no | 0.0% |  | Range: 1 to 10 |
| `order_date` | date |  | no | 0.0% |  | Range: 2026-01-01 to 2026-11-24; Format %Y-%m-%d |
| `status` | text (category) |  | no | 0.0% |  | Values: paid, refunded, shipped |
| `discount_pct` | integer |  | yes | 67.5% |  | Range: 5 to 15 |

## products

Source: `products.csv` · Rows: 6 · Primary key: `product_id`

Referenced by: `orders.product_id`

| Field | Type | Key | Nullable | Missing | Description | Details |
|---|---|---|---|---|---|---|
| `product_id` | text | PK (inferred) | no | 0.0% |  | e.g. P-100, P-101, P-102 |
| `name` | text |  | no | 0.0% |  | e.g. Rice 5kg, Cooking Oil 1L, Sugar 1kg |
| `category` | text (category) |  | no | 0.0% |  | Values: Groceries, Stationery |
| `unit_price` | decimal |  | no | 0.0% |  | Range: 6.50 to 48 |

---
🔒 = personal data; values are hidden unless run with --show-personal. Descriptions marked *(draft)* have not been reviewed.
Types, ranges and missing rates are computed from the data; descriptions come from the source code or the descriptions file.
