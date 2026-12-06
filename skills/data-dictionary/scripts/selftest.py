#!/usr/bin/env python3
"""Self-test: documents the bundled CSVs, a SQLite copy of them, and the sample Django models,
and checks types, keys, relationships, broken links, personal-data handling and descriptions.

Usage: python selftest.py
"""
from __future__ import annotations

import csv
import json
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ASSETS = HERE.parent / "assets"


def run(*args):
    p = subprocess.run([sys.executable, str(HERE / "data_dictionary.py"), *map(str, args)],
                       capture_output=True, text=True, encoding="utf-8")
    try:
        return json.loads(p.stdout)
    except json.JSONDecodeError:
        return {"ok": False, "raw": p.stdout + p.stderr}


def build_sqlite(path: Path):
    con = sqlite3.connect(path)
    con.executescript("""
    CREATE TABLE customers(customer_id INTEGER PRIMARY KEY, first_name TEXT NOT NULL, last_name TEXT NOT NULL,
        email TEXT UNIQUE, city TEXT, signup_date TEXT, loyalty_tier TEXT DEFAULT 'Bronze');
    CREATE TABLE products(product_id TEXT PRIMARY KEY, name TEXT NOT NULL, category TEXT, unit_price REAL);
    CREATE TABLE orders(order_id INTEGER PRIMARY KEY, customer_id INTEGER REFERENCES customers(customer_id),
        product_id TEXT REFERENCES products(product_id), quantity INTEGER NOT NULL, order_date TEXT, status TEXT,
        discount_pct REAL);
    """)
    for t in ("customers", "products", "orders"):
        with (ASSETS / "shop_csv" / f"{t}.csv").open(newline="", encoding="utf-8") as f:
            rows = list(csv.reader(f))
        con.executemany(f"INSERT INTO {t} VALUES ({','.join('?' * len(rows[0]))})",
                        [[x or None for x in r] for r in rows[1:]])
    con.commit()
    con.close()


def build_django_db(path: Path):
    con = sqlite3.connect(path)
    con.executescript("""
    CREATE TABLE django_migrations(id INTEGER PRIMARY KEY, app TEXT, name TEXT);
    CREATE TABLE shop_customer(id INTEGER PRIMARY KEY, user_id INTEGER, first_name TEXT, last_name TEXT,
        email TEXT UNIQUE, city TEXT, loyalty_tier TEXT, created_at TEXT);
    CREATE TABLE shop_product(id INTEGER PRIMARY KEY, sku TEXT UNIQUE, name TEXT, unit_price REAL, is_active INTEGER);
    CREATE TABLE shop_orders(id INTEGER PRIMARY KEY, customer_id INTEGER REFERENCES shop_customer(id),
        product_id INTEGER REFERENCES shop_product(id), quantity INTEGER, status TEXT, discount_pct REAL, ordered_at TEXT);
    INSERT INTO shop_customer VALUES (1,NULL,'Ama','Mensah','ama@example.com','Accra','GLD','2026-01-02 10:00:00');
    INSERT INTO shop_customer VALUES (2,NULL,'Kofi','Owusu','kofi@example.com','','BRZ','2026-02-03 10:00:00');
    INSERT INTO shop_product VALUES (1,'SKU-1','Rice',48.0,1);
    INSERT INTO shop_orders VALUES (1,1,1,2,'paid',NULL,'2026-03-01 09:00:00');
    INSERT INTO shop_orders VALUES (2,2,1,1,'shipped',10,'2026-03-02 09:00:00');
    INSERT INTO shop_orders VALUES (3,7,1,1,'paid',NULL,'2026-03-03 09:00:00');
    """)
    con.commit()
    con.close()


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="data_dictionary_selftest_"))
    results = []

    def check(name, ok):
        results.append(bool(ok))
        print(f"{'PASS' if ok else 'FAIL'}  {name}")

    try:
        # ---- CSV folder
        s = run(ASSETS / "shop_csv", "--out", tmp / "csv")
        doc = json.loads((tmp / "csv" / "data_dictionary.json").read_text(encoding="utf-8"))
        tables = {t["name"]: t for t in doc["tables"]}
        cols = {t: {c["name"]: c for c in tables[t]["columns"]} for t in tables}
        check("CSV: three tables documented", set(tables) == {"customers", "orders", "products"})
        check("CSV: orders.customer_id -> customers inferred",
              any(r["from_column"] == "customer_id" and r["to_table"] == "customers" and r["kind"] == "inferred"
                  for r in doc["relationships"]))
        check("CSV: orphan customer 99 reported", any(r.get("orphans") == 1 and "99" in r.get("orphan_examples", [])
                                                     for r in doc["relationships"]))
        check("CSV: orders.product_id -> products at 100%",
              any(r["from_column"] == "product_id" and r.get("match_pct") == 100.0 for r in doc["relationships"]))
        check("CSV: unit_price NOT marked unique", not cols["products"]["unit_price"].get("key"))
        check("CSV: names and email flagged personal", all(cols["customers"][c]["personal"]
                                                           for c in ("first_name", "last_name", "email")))
        md = (tmp / "csv" / "data_dictionary.md").read_text(encoding="utf-8")
        check("CSV: personal values hidden", "Values hidden" in md and "Ama" not in md and "Kofi" not in md)
        check("CSV: allowed values listed for categories", cols["orders"]["status"].get("allowed_values") ==
              ["paid", "refunded", "shipped"])
        check("CSV: date range for order_date", cols["orders"]["order_date"]["type"] == "date"
              and cols["orders"]["order_date"]["range"][0].startswith("2026"))
        check("markdown has a Mermaid ER diagram", "```mermaid" in md and "erDiagram" in md and "}o--||" in md)
        check("HTML and descriptions template written",
              (tmp / "csv" / "data_dictionary.html").exists() and (tmp / "csv" / "descriptions_template.json").exists())

        # ---- descriptions merge
        tpl = json.loads((tmp / "csv" / "descriptions_template.json").read_text(encoding="utf-8"))
        tpl["tables"]["orders"]["description"] = "One row per order line."
        tpl["tables"]["orders"]["columns"]["status"] = {"text": "Fulfilment state", "draft": True}
        (tmp / "desc.json").write_text(json.dumps(tpl), encoding="utf-8")
        s2 = run(ASSETS / "shop_csv", "--out", tmp / "csv2", "--descriptions", tmp / "desc.json")
        md2 = (tmp / "csv2" / "data_dictionary.md").read_text(encoding="utf-8")
        check("descriptions merged, draft marked", s2.get("descriptions_applied") == 2
              and "One row per order line." in md2 and "Fulfilment state *(draft)*" in md2)
        s3 = run(ASSETS / "shop_csv", "--out", tmp / "csv3", "--show-personal")
        check("--show-personal reveals values", "Ama" in (tmp / "csv3" / "data_dictionary.md").read_text(encoding="utf-8")
              or "Kofi" in (tmp / "csv3" / "data_dictionary.md").read_text(encoding="utf-8"))

        # ---- SQLite
        build_sqlite(tmp / "shop.sqlite3")
        sq = run(tmp / "shop.sqlite3", "--out", tmp / "sq")
        sdoc = json.loads((tmp / "sq" / "data_dictionary.json").read_text(encoding="utf-8"))
        scols = {t["name"]: {c["name"]: c for c in t["columns"]} for t in sdoc["tables"]}
        check("SQLite: declared foreign keys read", sum(1 for r in sdoc["relationships"] if r["kind"] == "declared") == 2)
        check("SQLite: declared key with orphan value flagged", any("customer_id" in b for b in sq.get("broken_links", [])))
        check("SQLite: primary key and default read", scols["customers"]["customer_id"].get("key") == "PK"
              and scols["customers"]["loyalty_tier"].get("default") == "'Bronze'")

        # ---- Django models alone
        dj = run(ASSETS / "django_shop", "--out", tmp / "dj")
        ddoc = json.loads((tmp / "dj" / "data_dictionary.json").read_text(encoding="utf-8"))
        dt = {t["name"]: {c["name"]: c for c in t["columns"]} for t in ddoc["tables"]}
        check("Django: three models, Meta.db_table respected", set(dt) == {"shop_customer", "shop_product", "shop_orders"})
        check("Django: implicit id primary key added", dt["shop_product"]["id"].get("key") == "PK")
        check("Django: ForeignKey becomes customer_id -> shop_customer.id",
              dt["shop_orders"]["customer_id"].get("references") == "shop_customer.id")
        check("Django: AUTH_USER_MODEL resolves to auth_user",
              dt["shop_customer"]["user_id"].get("references") == "auth_user.id")
        check("Django: TextChoices values and default", dt["shop_orders"]["status"].get("allowed_values", [None])[0] == "paid (Paid)"
              and dt["shop_orders"]["status"].get("default") == "paid")
        check("Django: list choices with labels", "GLD (Gold)" in dt["shop_customer"]["loyalty_tier"].get("allowed_values", []))
        check("Django: help_text and verbose_name used as descriptions",
              dt["shop_customer"]["city"].get("description") == "City used for delivery zones"
              and dt["shop_product"]["sku"].get("description") == "Stock keeping unit")
        check("Django: product 'name' is not treated as personal", not dt["shop_product"]["name"].get("personal"))
        check("Django: docstring becomes table description",
              any(t.get("description") == "One purchase of one product." for t in ddoc["tables"]))

        # ---- Django + database
        build_django_db(tmp / "dj.sqlite3")
        both = run(ASSETS / "django_shop", tmp / "dj.sqlite3", "--out", tmp / "both")
        bdoc = json.loads((tmp / "both" / "data_dictionary.json").read_text(encoding="utf-8"))
        bt = {t["name"]: t for t in bdoc["tables"]}
        bc = {c["name"]: c for c in bt["shop_customer"]["columns"]}
        check("combined: row counts from the database", bt["shop_orders"].get("row_count") == 3)
        check("combined: missing rate measured for model fields", bc["city"].get("missing_pct") == 50.0)
        check("combined: Django internal tables left out", "django_migrations" not in bt)
        check("combined: orphan order customer 7 found", any("customer_id" in b for b in both.get("broken_links", [])))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    passed = sum(results)
    print(f"\n{passed}/{len(results)} checks passed.")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):  # print UTF-8 even on a cp1252 Windows console
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
