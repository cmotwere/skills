#!/usr/bin/env python3
"""Self-test: profiles and cleans the bundled messy sales file and checks each planted problem is found.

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
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    passed = sum(results)
    print(f"\n{passed}/{len(results)} checks passed.")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):  # print UTF-8 even on a cp1252 Windows console
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
