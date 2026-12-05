# Data dictionary: sample shop (CSV)

Generated 2026-12-05 from: shop_csv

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
        text first_name
        text last_name
        text email UK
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
    ORDERS }o--|| CUSTOMERS : "customer_id (inferred)"
    ORDERS }o--|| PRODUCTS : "product_id (inferred)"
```

- `orders.customer_id` → `customers.customer_id` (many-to-one, inferred, 96.6% of values match, 1 value(s) with no match, e.g. 99)
- `orders.product_id` → `products.product_id` (many-to-one, inferred, 100.0% of values match)

## customers

Source: `customers.csv` · Rows: 30

| Field | Type | Key | Nullable | Missing | Description | Details |
|---|---|---|---|---|---|---|
| `customer_id` | integer | PK (inferred) | no | 0.0% |  | Range: 1 to 30 |
| `first_name` 🔒 | text (category) |  | no | 0.0% |  | Values hidden: likely personal data (11 distinct) |
| `last_name` 🔒 | text (category) |  | no | 0.0% |  | Values hidden: likely personal data (8 distinct) |
| `email` 🔒 | text (email) | unique (observed) | no | 0.0% |  |  |
| `city` | text (category) |  | no | 0.0% |  | Values: Accra, Cape Coast, Kumasi, Takoradi, Tamale |
| `signup_date` | date |  | no | 0.0% |  | Range: 2025-01-19 to 2025-12-26; Format %Y-%m-%d |
| `loyalty_tier` | text (category) |  | no | 0.0% |  | Values: Bronze, Gold, Silver |

## orders

Source: `orders.csv` · Rows: 80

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

Source: `products.csv` · Rows: 6

| Field | Type | Key | Nullable | Missing | Description | Details |
|---|---|---|---|---|---|---|
| `product_id` | text | PK (inferred) | no | 0.0% |  | e.g. P-100, P-101, P-102 |
| `name` | text |  | no | 0.0% |  | e.g. Rice 5kg, Cooking Oil 1L, Sugar 1kg |
| `category` | text (category) |  | no | 0.0% |  | Values: Groceries, Stationery |
| `unit_price` | decimal |  | no | 0.0% |  | Range: 6.50 to 48 |

---
🔒 = likely personal data; values are hidden unless run with --show-personal. Descriptions marked *(draft)* have not been reviewed.
Types, ranges and missing rates are computed from the data; descriptions come from the source code or the descriptions file.
