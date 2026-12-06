#!/usr/bin/env python3
"""Self-test: profiles and cleans the two bundled files and checks each planted problem is found.

sample_sales_messy.csv: broken rows, duplicates, encoding, spelling variants, outliers, bad values.
sample_store_visits.csv: correlations, group differences, trends, a typo, mixed date formats,
codes with leading zeros, a constant column and a calculated column.

Usage: python selftest.py
"""
from __future__ import annotations

import csv
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SAMPLE = HERE.parent / "assets" / "sample_sales_messy.csv"
VISITS = HERE.parent / "assets" / "sample_store_visits.csv"   # relationships, typos, mixed formats, codes


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="csv_insights_selftest_"))
    results = []

    def check(name, ok):
        results.append(bool(ok))
        print(f"{'PASS' if ok else 'FAIL'}  {name}")

    try:
        out = tmp / "out"
        p = subprocess.run([sys.executable, str(HERE / "csv_insights.py"), str(SAMPLE), "--out", str(out), "--clean"],
                           capture_output=True, text=True, encoding="utf-8")
        summary = json.loads(p.stdout)
        prof = json.loads((out / "profile.json").read_text(encoding="utf-8"))
        cols = {c["name"]: c for c in prof["column_profiles"]}
        text = " ".join(i["text"] for i in prof["insights"])

        check("reads the Windows-1252 encoding", prof["encoding"] == "cp1252")
        check("detects comma delimiter and 9 columns", prof["delimiter"] == "comma" and prof["columns"] == 9)
        check("trims the 'City ' header", "City" in cols)
        check("finds the ragged row (unquoted comma) at row 35",
              prof["ragged_rows"]["count"] == 1 and prof["ragged_rows"]["examples"][0]["row"] == 35)
        check("finds the duplicate row", prof["duplicate_rows"]["count"] == 1)
        check("finds the empty row", prof["empty_rows"] == 1)
        check("Order Date typed as date, month/day", cols["Order Date"]["type"] == "date"
              and cols["Order Date"]["date_format"] == "%m/%d/%Y")
        check("flags the invalid date 2026-13-45", any(b["value"] == "2026-13-45" for b in cols["Order Date"]["bad_values"]))
        check("flags the future date", cols["Order Date"].get("future_dates", {}).get("count") == 1)
        check("finds Accra / accra / ACCRA", any({"Accra", "accra", "ACCRA"} <= set(v["variants"])
                                                 for v in cols["City"].get("spelling_variants", [])))
        check("City has a whitespace issue", cols["City"].get("whitespace_issues") == 1)
        check("Amount parsed as numbers despite $ and commas", cols["Amount"]["type"] == "decimal")
        check("(45.00) read as -45", cols["Amount"]["negatives"] == 1 and cols["Amount"]["min"] == -45)
        check("98,500 flagged as the only extreme value",
              cols["Amount"].get("outliers", {}).get("count") == 1
              and cols["Amount"]["outliers"]["examples"][0]["value"] == 98500)
        check("'twelve' flagged as a bad number", any(b["value"] == "twelve" for b in cols["Amount"]["bad_values"]))
        check("N/A and - treated as missing", cols["Quantity"].get("missing_placeholders") == {"N/A": 1, "-": 1})
        check("Paid typed as boolean", cols["Paid"]["type"] == "boolean")
        check("Email typed, one bad address", cols["Email"]["type"] == "email" and cols["Email"]["bad_count"] == 1)
        check("repeated Order ID flagged", cols["Order ID"].get("repeated_ids", {}).get("count") == 1)
        check("insights mention the outlier and the duplicate", "98,500" in text and "duplicate" in text)

        rows = list(csv.reader((out / "cleaned.csv").open(encoding="utf-8-sig")))
        hdr, body = rows[0], rows[1:]
        idx = {h: i for i, h in enumerate(hdr)}
        check("cleaned.csv drops ragged, empty and duplicate rows (39 left)", len(body) == 39)
        check("cleaned dates are ISO", all(r[idx["Order Date"]] in ("2026-13-45",) or
                                           (len(r[idx["Order Date"]]) == 10 and r[idx["Order Date"]][4] == "-") for r in body))
        check("cleaned amounts are plain numbers", all(r[idx["Amount"]] in ("twelve", "") or
                                                       r[idx["Amount"]].lstrip("-").replace(".", "", 1).isdigit() for r in body))
        check("cleaned City has no lower/upper-case variants",
              not ({"accra", "ACCRA", " Accra"} & {r[idx["City"]] for r in body}))
        check("cleaned booleans are true/false", {r[idx["Paid"]] for r in body} <= {"true", "false"})
        check("accented text survives (Café)", any("Café" in r[idx["Product"]] for r in body))
        check("ragged row set aside in ragged_rows.csv", (out / "ragged_rows.csv").exists())
        html = (out / "report.html").read_text(encoding="utf-8")
        check("report.html written with charts", "<svg" in html and "Issues to look at" in html)
        check("input file left untouched", SAMPLE.read_bytes()[:8] == b"Order ID")
        check("summary JSON reports cleaning", summary.get("cleaning", {}).get("duplicate rows removed") == 1)
        check("98,500 gets the extra-zeros hint", cols["Amount"]["outliers"]["examples"][0].get("divided_by") == 1000)
        check("a mostly-empty flag column isn't called constant", not cols["Notes"].get("constant"))
        sugg = prof["suggestions"]
        check("suggested fixes say which are automatic", any(s["auto"] for s in sugg) and any(not s["auto"] for s in sugg))

        # ---- second sample: relationships and cleaning suggestions
        out2 = tmp / "out2"
        p2 = subprocess.run([sys.executable, str(HERE / "csv_insights.py"), str(VISITS), "--out", str(out2), "--clean"],
                            capture_output=True, text=True, encoding="utf-8")
        s2 = json.loads(p2.stdout)
        v = json.loads((out2 / "profile.json").read_text(encoding="utf-8"))
        vc = {c["name"]: c for c in v["column_profiles"]}
        typo = vc["region"].get("possible_typos", [{}])[0]
        check("visits: 'Ashantii' flagged as a likely typo of 'Ashanti'",
              typo.get("value") == "Ashantii" and typo.get("looks_like") == "Ashanti")
        check("visits: mixed date formats read (2 values)", vc["visit_date"].get("mixed_formats", {}).get("count") == 2
              and not vc["visit_date"].get("bad_count"))
        check("visits: store codes with leading zeros stay text", vc["store_code"]["type"] in ("category", "text")
              and vc["store_code"].get("leading_zeros"))
        check("visits: constant 'country' column flagged", vc["country"].get("constant"))
        check("visits: 3,450 visitors gets the extra-zero hint",
              vc["visitors"]["outliers"]["examples"][0].get("would_be") == 345)
        pairs = {(r["a"], r["b"]): r for r in v["correlations"]}
        check("visits: sales_incl_vat found to be 1.2 × sales", pairs.get(("sales", "sales_incl_vat"), {}).get("derived") == 1.2)
        check("visits: the calculated column isn't reported twice",
              not any("sales_incl_vat" in (r["a"], r["b"]) and not r.get("derived") for r in v["correlations"]))
        check("visits: ad_spend ~ visitors is strong once the outlier is left out",
              pairs.get(("ad_spend", "visitors"), {}).get("r", 0) > 0.9)
        g = [x for x in v["group_differences"] if x["number"] == "basket_size" and x["category"] == "region"]
        check("visits: basket size differs by region (eta squared >= 0.5)", g and g[0]["eta_squared"] >= 0.5)
        check("visits: monthly trend for sales", any(tr["number"] == "sales" and len(tr["months"]) >= 6 for tr in v["trends"]))
        crow = list(csv.reader((out2 / "cleaned.csv").open(encoding="utf-8-sig")))
        ch = {h: i for i, h in enumerate(crow[0])}
        check("visits: cleaning keeps leading zeros and converts the odd dates",
              crow[1][ch["store_code"]] == "0142" and all(len(r[ch["visit_date"]]) == 10 for r in crow[1:]))
        check("visits: the typo is NOT changed automatically", any(r[ch["region"]] == "Ashantii" for r in crow[1:]))
        html2 = (out2 / "report.html").read_text(encoding="utf-8")
        check("visits: report has fixes, relationships, heatmap and trend chart",
              all(x in html2 for x in ("Suggested fixes", "Relationships", "Correlation between", "per month")))
        tr = [x for x in v["trends"] if x["number"] == "sales"][0]
        check("visits: the last, partly covered month is marked partial", tr["months"][-1].get("partial")
              and not tr["months"][1].get("partial"))
        check("visits: summary lists what needs a decision", any("Ashantii" in x for x in s2.get("needs_a_decision", [])))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    passed = sum(results)
    print(f"\n{passed}/{len(results)} checks passed.")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):  # print UTF-8 even on a cp1252 Windows console
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
