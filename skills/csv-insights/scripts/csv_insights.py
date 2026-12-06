#!/usr/bin/env python3
"""Profile a CSV file, find data-quality problems, optionally clean it, and write a report.

Handles UTF-8, UTF-8 with BOM, UTF-16 and Windows-1252 files; comma, semicolon, tab and pipe
delimiters; currency, thousands separators, percentages and (negative) numbers; common date formats.
Never modifies the input file.

Usage:
    python csv_insights.py INPUT.csv [--out DIR] [--clean] [--day-first]

Writes to DIR (default: <input name>_insights/): profile.json, report.html, report.md, and with
--clean also cleaned.csv and cleaning_log.json. Prints a JSON summary.

Besides per-column checks it looks at relationships: correlations between number columns (Pearson
and Spearman), how much a number differs between the groups of a category (eta squared), and monthly
trends. It also lists suggested fixes, marking which ones --clean applies and which need a decision.
"""
from __future__ import annotations

import argparse
import csv
import difflib
import html
import io
import json
import math
import re
import statistics
import sys
from collections import Counter
from datetime import date, datetime, timedelta
from pathlib import Path

MISSING = {"", "na", "n/a", "null", "none", "nan", "-", "--", "?", "#n/a", "missing", "nil"}
TRUE = {"true", "yes", "y", "t"}
FALSE = {"false", "no", "n", "f"}
CURRENCY = "$€£¥₵₦₹"
DATE_FORMATS = ["%Y-%m-%d", "%Y/%m/%d", "%m/%d/%Y", "%d/%m/%Y", "%m-%d-%Y", "%d-%m-%Y", "%d.%m.%Y",
                "%d-%b-%Y", "%d %b %Y", "%b %d, %Y", "%B %d, %Y", "%Y-%m-%dT%H:%M:%S",
                "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%m/%d/%Y %H:%M", "%d/%m/%Y %H:%M", "%m/%d/%y",
                "%d/%m/%y"]
EMAIL_RX = re.compile(r"^[^@\s]+@[^@\s]+\.[a-zA-Z]{2,}$")
ADDITIVE = re.compile(r"(?i)sales|revenue|amount|total|cost|spend|spent|paid|income|expense|profit|visit|qty|quantity|"
                      r"count|units|orders|clicks|impressions|sessions|users|signups|hours|budget")
FIT = 0.95  # share of non-missing values that must parse for a type to be chosen
MAX_EXAMPLES = 5
SAMPLE_ROWS = 50_000  # relationships use at most this many rows


# ---------------------------------------------------------------- reading
def decode(raw: bytes):
    if raw.startswith(b"\xef\xbb\xbf"):
        return raw[3:].decode("utf-8", "replace"), "utf-8-sig"
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return raw.decode("utf-16"), "utf-16"
    try:
        return raw.decode("utf-8"), "utf-8"
    except UnicodeDecodeError:
        return raw.decode("cp1252", "replace"), "cp1252"


def sniff_delimiter(text: str) -> str:
    sample = "\n".join(text.splitlines()[:50])
    try:
        return csv.Sniffer().sniff(sample, delimiters=",;\t|").delimiter
    except csv.Error:
        counts = {d: sample.count(d) for d in ",;\t|"}
        return max(counts, key=counts.get) if any(counts.values()) else ","


def tidy_headers(header):
    out, seen, notes = [], Counter(), []
    for i, h in enumerate(header):
        name = re.sub(r"\s+", " ", (h or "").strip())
        if not name:
            name = f"column_{i + 1}"
            notes.append(f"Column {i + 1} had no header; named it {name}.")
        elif name != h:
            notes.append(f"Header '{h}' had extra spaces; trimmed to '{name}'.")
        seen[name.lower()] += 1
        if seen[name.lower()] > 1:
            new = f"{name}_{seen[name.lower()]}"
            notes.append(f"Header '{name}' appears more than once; renamed the repeat to '{new}'.")
            name = new
        out.append(name)
    return out, notes


# ---------------------------------------------------------------- parsing values
def is_missing(v: str) -> bool:
    return v.strip().lower() in MISSING


NUM_THOUSANDS = re.compile(r"\d{1,3}(,\d{3})+(\.\d+)?")
NUM_EURO = re.compile(r"\d{1,3}(\.\d{3})+(,\d+)?")      # 1.234,50 style
NUM_DEC_COMMA = re.compile(r"\d+,\d{1,2}")               # 12,5 decimal comma
NUM_PLAIN = re.compile(r"\d+(\.\d+)?|\.\d+")


def parse_number(v: str):
    s = v.strip()
    neg = False
    if s.startswith("(") and s.endswith(")"):
        neg, s = True, s[1:-1].strip()
    if "GH" in s:
        s = s.replace("GH₵", "").replace("GHS", "").strip()
    s = s.strip(CURRENCY).strip()
    if s.startswith("-"):
        neg, s = (not neg), s[1:].strip()
    s = s.lstrip(CURRENCY).strip()
    pct = s.endswith("%")
    if pct:
        s = s[:-1].strip()
    if NUM_PLAIN.fullmatch(s):
        x = float(s)
        return (-x if neg else x), pct
    if NUM_THOUSANDS.fullmatch(s):
        s = s.replace(",", "")
    elif NUM_EURO.fullmatch(s):
        s = s.replace(".", "").replace(",", ".")
    elif NUM_DEC_COMMA.fullmatch(s):
        s = s.replace(",", ".")
    if not NUM_PLAIN.fullmatch(s):
        return None
    x = float(s)
    return (-x if neg else x), pct


def parse_date(v: str, fmt: str):
    try:
        return datetime.strptime(v.strip(), fmt)
    except ValueError:
        return None


def choose_date_format(values, day_first: bool):
    """Return (format, ambiguous) for the format that parses the most values."""
    best, best_n, tied = None, 0, []
    for fmt in DATE_FORMATS:
        n = sum(1 for v in values if parse_date(v, fmt))
        if n > best_n:
            best, best_n, tied = fmt, n, [fmt]
        elif n == best_n and n:
            tied.append(fmt)
    if not best:
        return None, False, 0
    ambiguous = False
    pair = {"%m/%d/%Y": "%d/%m/%Y", "%d/%m/%Y": "%m/%d/%Y", "%m-%d-%Y": "%d-%m-%Y",
            "%d-%m-%Y": "%m-%d-%Y", "%m/%d/%y": "%d/%m/%y", "%d/%m/%y": "%m/%d/%y",
            "%m/%d/%Y %H:%M": "%d/%m/%Y %H:%M", "%d/%m/%Y %H:%M": "%m/%d/%Y %H:%M"}
    if best in pair and pair[best] in tied:
        ambiguous = True
        want_day_first = best.startswith("%d")
        if want_day_first != day_first:
            best = pair[best]
    return best, ambiguous, best_n


# ---------------------------------------------------------------- column profiling
def profile_column(name, indexed, day_first, n_rows):
    """indexed: list of (row_index, value) for the rows being profiled."""
    col = {"name": name}
    values = [v for _, v in indexed]
    missing_idx = [i for i, v in indexed if is_missing(v)]
    placeholders = Counter(v.strip() for v in values if is_missing(v) and v.strip())
    present = [(i, v) for i, v in indexed if not is_missing(v)]
    col["missing"] = len(missing_idx)
    col["missing_pct"] = round(100 * len(missing_idx) / n_rows, 1) if n_rows else 0
    if placeholders:
        col["missing_placeholders"] = dict(placeholders.most_common(5))
    ws = [i for i, v in present if v != v.strip()]
    if ws:
        col["whitespace_issues"] = len(ws)
    if not present:
        col["type"] = "empty"
        return col, {}

    texts = [v.strip() for _, v in present]
    k = len(texts)
    parsed = {}

    # boolean
    low = [t.lower() for t in texts]
    if sum(1 for t in low if t in TRUE | FALSE) >= FIT * k and len(set(low)) <= 4:
        col["type"] = "boolean"
        c = Counter("true" if t in TRUE else "false" for t in low if t in TRUE | FALSE)
        col["counts"] = dict(c)
        parsed = {i: ("true" if v.strip().lower() in TRUE else "false") for i, v in present
                  if v.strip().lower() in TRUE | FALSE}
        return col, parsed

    # numeric (codes with leading zeros, like store 0142 or a ZIP code, stay text so the zeros survive)
    lead0 = [(i, v.strip()) for i, v in present if re.fullmatch(r"0\d+", v.strip())]
    if len(lead0) >= 0.1 * k:
        col["leading_zeros"] = {"count": len(lead0), "example": {"row": lead0[0][0] + 2, "value": lead0[0][1]}}
    nums = [(i, parse_number(v)) for i, v in present]
    ok = [(i, r) for i, r in nums if r is not None]
    if len(ok) >= FIT * k and not col.get("leading_zeros"):
        vals = [r[0] for _, r in ok]
        is_int = all(float(x).is_integer() for x in vals)
        uniq = len(set(vals))
        col["type"] = "integer" if is_int else "decimal"
        if any(r[1] for _, r in ok):
            col["percent"] = True
        raw_has_fmt = any(re.search(r"[,$€£¥₵₦₹()%]|GH", v) for _, v in present)
        if raw_has_fmt:
            col["formatted_numbers"] = True
        col["bad_values"] = [{"row": i + 2, "value": v} for (i, r), (_, v) in zip(nums, present)
                             if r is None][:MAX_EXAMPLES]
        col["bad_count"] = k - len(ok)
        s = sorted(vals)
        col.update(numeric_stats(s))
        if is_int and uniq == k and k == n_rows and re.search(r"(?i)\bid\b|_id$|number|code", name):
            col["likely_key"] = True
        q1, q3 = col["p25"], col["p75"]
        iqr = q3 - q1
        if iqr > 0 and k >= 8:
            lo, hi = q1 - 5 * iqr, q3 + 5 * iqr
            outs = [(i, x) for i, x in ((i, r[0]) for i, r in ok) if x < lo or x > hi]
            if outs:
                ex = []
                for i, x in outs[:MAX_EXAMPLES]:
                    e = {"row": i + 2, "value": x}
                    for d in (10, 100, 1000):   # 98,500 where 985 would be typical: maybe extra zeros
                        if x > hi and q1 <= x / d <= q3 + 1.5 * iqr:
                            e["divided_by"], e["would_be"] = d, round(x / d, 4)
                            break
                    ex.append(e)
                col["outliers"] = {"count": len(outs), "low_fence": round(lo, 4), "high_fence": round(hi, 4),
                                   "examples": ex}
        if uniq == 1 and k >= 5 and not col["missing"]:
            col["constant"] = True
        col["negatives"] = sum(1 for x in vals if x < 0)
        col["zeros"] = sum(1 for x in vals if x == 0)
        col["histogram"] = histogram(vals)
        parsed = {i: r[0] for i, r in ok}
        return col, parsed

    # date
    fmt, ambiguous, n_ok = choose_date_format(texts[:2000], day_first)
    if fmt and n_ok >= FIT * min(k, 2000):
        dates = [(i, parse_date(v, fmt)) for i, v in present]
        def day_month_order_ok(f):   # 03/04/2026-style formats only in the order the file uses
            if "%m" in f and "%d" in f and not f.startswith("%Y"):
                return (f.index("%d") < f.index("%m")) == (fmt.index("%d") < fmt.index("%m") if "%m" in fmt and
                                                            not fmt.startswith("%Y") else day_first)
            return True
        others = [f for f in DATE_FORMATS if f != fmt and day_month_order_ok(f)]
        mixed = []
        for n_, (i, d) in enumerate(dates):   # a value in another, unambiguous format still counts as a date
            if d is None:
                for f in others:
                    d2 = parse_date(present[n_][1], f)
                    if d2:
                        dates[n_] = (i, d2)
                        mixed.append({"row": i + 2, "value": present[n_][1].strip(), "format": f})
                        break
        if mixed:
            col["mixed_formats"] = {"count": len(mixed), "examples": mixed[:MAX_EXAMPLES]}
        good = [(i, d) for i, d in dates if d]
        col["type"] = "date"
        col["date_format"] = fmt
        if ambiguous:
            col["ambiguous_format"] = True
            col["read_as"] = "day/month" if fmt.startswith("%d") else "month/day"
            col["day_first_flag"] = day_first
        ds = sorted(d for _, d in good)
        col["min"], col["max"] = ds[0].date().isoformat(), ds[-1].date().isoformat()
        col["span_days"] = (ds[-1] - ds[0]).days
        today = datetime.now()
        fut = [(i, d) for i, d in good if d > today]
        if fut:
            col["future_dates"] = {"count": len(fut), "examples": [
                {"row": i + 2, "value": d.date().isoformat()} for i, d in fut[:MAX_EXAMPLES]]}
        by_month = Counter(d.strftime("%Y-%m") for _, d in good)
        col["by_month"] = dict(sorted(by_month.items()))
        col["bad_values"] = [{"row": i + 2, "value": v} for (i, d), (_, v) in zip(dates, present)
                             if not d][:MAX_EXAMPLES]
        col["bad_count"] = k - len(good)
        has_time = any(d.time() != datetime.min.time() for _, d in good)
        parsed = {i: (d.isoformat(sep=" ") if has_time else d.date().isoformat()) for i, d in good}
        return col, parsed

    # email
    if sum(1 for t in texts if EMAIL_RX.match(t)) >= 0.8 * k:
        col["type"] = "email"
        col["bad_values"] = [{"row": i + 2, "value": v} for i, v in present
                             if not EMAIL_RX.match(v.strip())][:MAX_EXAMPLES]
        col["bad_count"] = sum(1 for t in texts if not EMAIL_RX.match(t))
        col["unique"] = len(set(t.lower() for t in texts))
        dup = [e for e, c in Counter(t.lower() for t in texts).items() if c > 1]
        if dup:
            col["repeated_values"] = len(dup)
        return col, {}

    # text / category
    c = Counter(texts)
    col["unique"] = len(c)
    col["top"] = [{"value": v, "count": n} for v, n in c.most_common(10)]
    is_cat = len(c) <= max(20, int(0.05 * k)) and len(c) < k
    col["type"] = "category" if is_cat else "text"
    id_like = re.search(r"(?i)\bid\b|_id$|code|number|sku|ref", name)
    if len(c) == k == n_rows and id_like:
        col["likely_key"] = True
    elif id_like and len(c) >= 0.9 * k:
        reps = [(v, n) for v, n in c.most_common() if n > 1]
        if reps:
            col["repeated_ids"] = {"count": len(reps), "examples": [{"value": v, "times": n} for v, n in reps[:MAX_EXAMPLES]]}
    if len(c) >= 0.9 * k:
        col["mostly_unique"] = True
    groups = {}
    for v in c:
        key = re.sub(r"\s+", " ", v.strip().lower())
        groups.setdefault(key, []).append(v)
    variants = {k2: vs for k2, vs in groups.items() if len(vs) > 1}
    if variants:
        col["spelling_variants"] = [
            {"variants": sorted(vs, key=lambda x: -c[x]), "counts": [c[x] for x in sorted(vs, key=lambda x: -c[x])]}
            for vs in list(variants.values())[:10]]
    if len(c) == 1 and k >= 5 and not col["missing"]:
        col["constant"] = True
    if is_cat and 2 <= len(groups) <= 60:   # Kumasi vs Kumasii: close spellings, one much rarer
        totals = {g: sum(c[v] for v in vs) for g, vs in groups.items()}
        names = {g: max(vs, key=lambda x: c[x]) for g, vs in groups.items()}
        typos = []
        for a in totals:
            for b in totals:
                if a < b and min(len(a), len(b)) >= 4 and difflib.SequenceMatcher(None, a, b).ratio() >= 0.85:
                    rare, common = (a, b) if totals[a] < totals[b] else (b, a)
                    if totals[rare] * 3 <= totals[common]:
                        typos.append({"value": names[rare], "count": totals[rare], "looks_like": names[common],
                                      "count_of_that": totals[common]})
        if typos:
            col["possible_typos"] = typos[:10]
    lengths = [len(t) for t in texts]
    col["length"] = {"min": min(lengths), "max": max(lengths)}
    if is_cat:
        canon = {}
        for vs in groups.values():
            winner = max(vs, key=lambda x: c[x])
            for v in vs:
                canon[v] = winner
        parsed = {i: canon[v.strip()] for i, v in present}
    return col, parsed


def numeric_stats(s):
    n = len(s)

    def q(p):
        if n == 1:
            return s[0]
        pos = p * (n - 1)
        lo = math.floor(pos)
        hi = min(lo + 1, n - 1)
        return s[lo] + (s[hi] - s[lo]) * (pos - lo)
    return {
        "count": n, "min": s[0], "max": s[-1], "sum": round(sum(s), 4),
        "mean": round(statistics.fmean(s), 4), "median": q(0.5),
        "std": round(statistics.pstdev(s), 4) if n > 1 else 0.0,
        "p25": round(q(0.25), 4), "p75": round(q(0.75), 4),
    }


def histogram(vals, bins=12):
    lo, hi = min(vals), max(vals)
    if lo == hi:
        return {"edges": [lo, hi], "counts": [len(vals)]}
    w = (hi - lo) / bins
    counts = [0] * bins
    for x in vals:
        counts[min(int((x - lo) / w), bins - 1)] += 1
    return {"edges": [round(lo + i * w, 4) for i in range(bins + 1)], "counts": counts}


def pearson(xs, ys):
    n = len(xs)
    if n < 10:
        return None
    mx, my = statistics.fmean(xs), statistics.fmean(ys)
    sx = math.sqrt(sum((x - mx) ** 2 for x in xs))
    sy = math.sqrt(sum((y - my) ** 2 for y in ys))
    if sx == 0 or sy == 0:
        return None
    return sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / (sx * sy)


def ranks(xs):
    order = sorted(range(len(xs)), key=lambda i: xs[i])
    r = [0.0] * len(xs)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and xs[order[j + 1]] == xs[order[i]]:
            j += 1
        for k in range(i, j + 1):
            r[order[k]] = (i + j) / 2 + 1
        i = j + 1
    return r


def usable_number(c) -> bool:
    return c.get("type") in ("integer", "decimal") and not c.get("likely_key") and not c.get("constant")


def relationships(header, columns, parsed):
    """Correlations between number columns, number-by-category differences, and monthly trends."""
    num = [j for j, c in enumerate(columns) if usable_number(c)]
    matrix = {"columns": [header[j] for j in num], "pearson": [], "spearman": [],
              "note": "Rows with an extreme value in either column are left out of that pair."}

    def typical(j):   # values inside the column's outlier fences
        o = columns[j].get("outliers") or {}
        lo_f, hi_f = o.get("low_fence", -math.inf), o.get("high_fence", math.inf)
        return {i: v for i, v in parsed[j].items() if lo_f <= v <= hi_f}
    clean_vals = {j: typical(j) for j in num}
    full_vals = clean_vals   # trends add up every row, so they never use the sample
    n_rows = max((len(v) for v in clean_vals.values()), default=0)
    if n_rows > SAMPLE_ROWS:   # correlations are stable long before this; keeps big files fast
        step = math.ceil(n_rows / SAMPLE_ROWS)
        keep_rows = set(sorted({i for v in clean_vals.values() for i in v})[::step])
        clean_vals = {j: {i: x for i, x in v.items() if i in keep_rows} for j, v in clean_vals.items()}
        matrix["note"] += f" Computed on every {step}th row ({len(keep_rows):,} rows)."
    pairs = []
    for a in num:
        prow, srow = [], []
        for b in num:
            if a == b:
                prow.append(1.0)
                srow.append(1.0)
                continue
            common = [i for i in clean_vals[a] if i in clean_vals[b]]
            xs, ys = [clean_vals[a][i] for i in common], [clean_vals[b][i] for i in common]
            r = pearson(xs, ys)
            rs = pearson(ranks(xs), ranks(ys)) if r is not None else None
            prow.append(None if r is None else round(r, 3))
            srow.append(None if rs is None else round(rs, 3))
            if a < b and r is not None and max(abs(r), abs(rs or 0)) >= 0.5:
                best = r if abs(r) >= abs(rs or 0) else rs
                pair = {"a": header[a], "b": header[b], "r": round(r, 3), "spearman": round(rs, 3) if rs is not None else None,
                        "n": len(common), "strength": "strong" if abs(best) >= 0.7 else "moderate",
                        "direction": "together" if best > 0 else "opposite"}
                ratios = [y / x for x, y in zip(xs, ys) if x]
                if abs(r) >= 0.98 and ratios and statistics.fmean(ratios) and \
                        statistics.pstdev(ratios) <= 0.01 * abs(statistics.fmean(ratios)):
                    pair["derived"] = round(statistics.fmean(ratios), 4)   # b is always about k × a
                pairs.append(pair)
        matrix["pearson"].append(prow)
        matrix["spearman"].append(srow)
    pairs.sort(key=lambda p: -max(abs(p["r"]), abs(p["spearman"] or 0)))
    # a column calculated from another (sales incl. VAT = 1.2 × sales) would repeat every finding: keep one
    derived = {p["b"] for p in pairs if p.get("derived")}
    pairs = [p for p in pairs if p.get("derived") or (p["a"] not in derived and p["b"] not in derived)]

    groups = []
    cats = [j for j, c in enumerate(columns) if c.get("type") in ("category", "boolean") and 2 <= len(
        c.get("top") or c.get("counts") or []) <= 20]
    for cj in cats:
        for nj in num:
            fence = columns[nj].get("outliers") or {}
            lo_f, hi_f = fence.get("low_fence", -math.inf), fence.get("high_fence", math.inf)
            buckets = {}
            for i, v in parsed[nj].items():   # extreme values are left out so one typo can't make a group look different
                if i in parsed[cj] and lo_f <= v <= hi_f:
                    buckets.setdefault(parsed[cj][i], []).append(v)
            buckets = {g: vs for g, vs in buckets.items() if len(vs) >= 5}
            allv = [v for vs in buckets.values() for v in vs]
            if len(buckets) < 2 or len(allv) < 30:
                continue
            m = statistics.fmean(allv)
            ss_t = sum((v - m) ** 2 for v in allv)
            if not ss_t:
                continue
            ss_b = sum(len(vs) * (statistics.fmean(vs) - m) ** 2 for vs in buckets.values())
            eta = ss_b / ss_t
            if eta >= 0.14:
                rows = sorted(({"group": g, "n": len(vs), "mean": round(statistics.fmean(vs), 4),
                                "median": statistics.median(vs), "sum": round(sum(vs), 4)} for g, vs in buckets.items()),
                              key=lambda r: -r["mean"])
                groups.append({"category": header[cj], "number": header[nj], "eta_squared": round(eta, 3), "groups": rows})
    groups = [g for g in groups if g["number"] not in derived]
    groups.sort(key=lambda g: -g["eta_squared"])

    trends = []
    dates = [j for j, c in enumerate(columns) if c.get("type") == "date"]
    if dates:
        dj = dates[0]
        dmin, dmax = columns[dj]["min"], columns[dj]["max"]
        for nj in [j for j in num if header[j] not in derived][:6]:
            by = {}
            for i, v in full_vals[nj].items():
                if i in parsed[dj]:
                    by.setdefault(str(parsed[dj][i])[:7], []).append(v)
            if len(by) >= 3:
                months = sorted(by)
                rows = [{"month": mo, "sum": round(sum(by[mo]), 4), "mean": round(statistics.fmean(by[mo]), 4),
                         "n": len(by[mo])} for mo in months]
                # the data starts or ends part-way through these months, so their totals aren't comparable
                if dmin[8:] != "01":
                    rows[0]["partial"] = True
                if months[-1] == dmax[:7] and (date.fromisoformat(dmax) + timedelta(days=1)).month == date.fromisoformat(dmax).month:
                    rows[-1]["partial"] = True
                measure = "total" if ADDITIVE.search(header[nj]) else "average"   # summing prices or sizes means nothing
                key = "sum" if measure == "total" else "mean"
                peak = max((r for r in rows if not r.get("partial")) or rows, key=lambda r: r[key])
                trends.append({"date": header[dj], "number": header[nj], "measure": measure, "months": rows,
                               "peak": peak["month"]})
    return {"pairs": pairs[:20], "matrix": matrix, "groups": groups[:10], "trends": trends}


def suggestions(p):
    """Concrete fixes, each marked auto (--clean does it) or not (needs the person's decision)."""
    s = []

    def add(pri, column, issue, fix, auto):
        s.append({"priority": pri, "column": column, "issue": issue, "fix": fix, "auto": auto})
    if p["ragged_rows"]["count"]:
        add(1, "", f"{p['ragged_rows']['count']} row(s) with the wrong number of fields",
            "Open ragged_rows.csv, put quotes around values that contain the delimiter (or remove it), then paste "
            "the rows back.", False)
    if p["duplicate_rows"]["count"]:
        add(1, "", f"{p['duplicate_rows']['count']} exact duplicate row(s)", "Removed, keeping the first copy.", True)
    if p["empty_rows"]:
        add(3, "", f"{p['empty_rows']} empty row(s)", "Removed.", True)
    for c in p["column_profiles"]:
        nm, ty = c["name"], c.get("type")
        if ty == "empty":
            add(2, nm, "completely empty", "Delete the column, unless it should have been filled in.", False)
            continue
        if c.get("constant"):
            add(4, nm, "the same value in every row", "Delete the column if it adds nothing; keep it if other files "
                "you combine with this one differ.", False)
        if c["missing_pct"] >= 50:
            add(2, nm, f"missing in {c['missing_pct']}% of rows",
                "Find out why it's empty. If it's optional, leave it; if it's broken, don't use it in totals.", False)
        elif c["missing"] and ty in ("integer", "decimal"):
            add(3, nm, f"{c['missing']} missing value(s)",
                f"Leave them blank (the default) rather than 0. If a filler is needed, the median is "
                f"{fmt_num(c['median'])}; say so wherever the numbers are used.", False)
        if c.get("missing_placeholders"):
            add(4, nm, "placeholders like " + ", ".join(f"'{k}'" for k in c["missing_placeholders"]),
                "Turned into blanks.", True)
        if c.get("whitespace_issues"):
            add(4, nm, f"{c['whitespace_issues']} value(s) with extra spaces", "Trimmed.", True)
        if c.get("formatted_numbers"):
            add(4, nm, "numbers stored with currency signs, commas or brackets", "Converted to plain numbers.", True)
        if ty == "date" and (c.get("date_format") not in ("%Y-%m-%d",) or c.get("mixed_formats")):
            extra = f", including {c['mixed_formats']['count']} in a second format" if c.get("mixed_formats") else ""
            add(4, nm, "dates not in YYYY-MM-DD" + extra, "Converted to ISO dates (YYYY-MM-DD).", True)
        if c.get("ambiguous_format"):
            add(2, nm, f"dates could be month/day or day/month (read as {c['read_as']})",
                "Confirm which. If they're day/month, run again with --day-first.", False)
        if ty == "boolean":
            add(5, nm, "yes/no values written different ways", "Set to true/false.", True)
        if c.get("spelling_variants"):
            add(2, nm, f"{len(c['spelling_variants'])} value(s) written in different cases or spacing",
                "Unified to the most common spelling." if ty == "category" else
                "Not changed (free-text column); unify by hand if they mean the same thing.", ty == "category")
        for ty_ in c.get("possible_typos", [])[:3]:
            add(2, nm, f"'{ty_['value']}' ({ty_['count']}) looks like a typo of '{ty_['looks_like']}' ({ty_['count_of_that']})",
                f"If it's the same, replace '{ty_['value']}' with '{ty_['looks_like']}'. Not changed automatically.", False)
        if c.get("bad_count"):
            what = {"integer": "numbers", "decimal": "numbers", "date": "dates", "email": "valid email addresses"}.get(ty, ty)
            add(2, nm, f"{c['bad_count']} value(s) that aren't {what}",
                "Kept as they are and listed in profile.json; correct them at the source.", False)
        for o in (c.get("outliers") or {}).get("examples", [])[:3]:
            hint = (f" It would be {fmt_num(o['would_be'])} with {len(str(o['divided_by'])) - 1} fewer zero(s), "
                    "which is typical for this column." if o.get("divided_by") else "")
            add(2, nm, f"row {o['row']}: {fmt_num(o['value'])} is far outside the usual range",
                "Check it against the source." + hint + " Not changed automatically.", False)
        if c.get("future_dates"):
            add(2, nm, f"{c['future_dates']['count']} date(s) in the future",
                "Check for typos in the year; fine if they're planned dates.", False)
        if c.get("repeated_ids"):
            add(2, nm, f"{c['repeated_ids']['count']} ID(s) used more than once",
                "Decide whether they're the same record entered twice or two records that need new IDs.", False)
        if c.get("leading_zeros"):
            add(3, nm, f"codes with leading zeros (row {c['leading_zeros']['example']['row']}: "
                f"{c['leading_zeros']['example']['value']})",
                "Kept as text so the zeros survive. In Excel, import this column as Text, or the zeros disappear.", True)
    for r in p.get("correlations", []):
        if r.get("derived"):
            add(4, f"{r['a']} / {r['b']}", f"'{r['b']}' is always about {r['derived']:g} × '{r['a']}'",
                "One is calculated from the other. Don't add or average both as separate measures.", False)
    s.sort(key=lambda x: (x["priority"], not x["auto"]))
    return s


# ---------------------------------------------------------------- main analysis
def analyse(path: Path, day_first: bool):
    raw = path.read_bytes()
    text, encoding = decode(raw)
    delim = sniff_delimiter(text)
    rows = list(csv.reader(io.StringIO(text), delimiter=delim))
    if not rows:
        raise SystemExit(json.dumps({"ok": False, "error": "The file is empty."}))
    header, header_notes = tidy_headers(rows[0])
    body = rows[1:]
    width = len(header)
    ragged = [{"row": i + 2, "fields": len(r)} for i, r in enumerate(body) if len(r) != width and any(c.strip() for c in r)]
    norm = [(r + [""] * width)[:width] for r in body]
    empty_rows = [i for i, r in enumerate(norm) if all(is_missing(c) for c in r)]
    keyed = [tuple(c.strip() for c in r) for r in norm]
    first_seen, dups = {}, []
    for i, k in enumerate(keyed):
        if i in empty_rows:
            continue
        if k in first_seen:
            dups.append({"row": i + 2, "same_as_row": first_seen[k] + 2})
        else:
            first_seen[k] = i
    ragged_idx = {e["row"] - 2 for e in ragged}
    keep = [i for i in range(len(norm)) if i not in ragged_idx and i not in set(empty_rows)]
    n = len(keep)

    columns, parsed = [], []
    for j, name in enumerate(header):
        col, p = profile_column(name, [(i, norm[i][j]) for i in keep], day_first, n)
        columns.append(col)
        parsed.append(p)

    rel = relationships(header, columns, parsed)
    prof = {
        "file": path.name, "encoding": encoding, "delimiter": {",": "comma", ";": "semicolon",
                                                                "\t": "tab", "|": "pipe"}[delim],
        "rows": n, "rows_in_file": len(norm), "columns": width, "header_notes": header_notes,
        "ragged_rows": {"count": len(ragged), "examples": ragged[:MAX_EXAMPLES]},
        "empty_rows": len(empty_rows),
        "duplicate_rows": {"count": len(dups), "examples": dups[:MAX_EXAMPLES]},
        "correlations": rel["pairs"], "correlation_matrix": rel["matrix"], "group_differences": rel["groups"],
        "trends": rel["trends"], "column_profiles": columns,
    }
    cells = n * width
    prof["completeness_pct"] = round(100 * (1 - sum(c["missing"] for c in columns) / cells), 1) if cells else 0
    prof["suggestions"] = suggestions(prof)
    prof["insights"] = insights(prof)
    return prof, header, norm, parsed, empty_rows, dups, ragged_idx, rows[1:]


def fmt_num(x):
    if isinstance(x, float) and x.is_integer():
        x = int(x)
    return f"{x:,}" if isinstance(x, int) else f"{x:,.2f}"


def insights(p):
    out = []  # (priority, sentence, kind) - lower priority number = more important

    def add(pri, s, kind="quality"):
        out.append((pri, s, kind))
    if p["encoding"] == "cp1252":
        add(3, "The file is saved as Windows-1252, not UTF-8. Accented characters may break in other tools; "
               "the cleaned file is UTF-8.")
    if p["ragged_rows"]["count"]:
        ex = ", ".join(str(e["row"]) for e in p["ragged_rows"]["examples"])
        add(1, f"{p['ragged_rows']['count']} row(s) have a different number of fields than the header "
               f"(e.g. row {ex}), often an unquoted comma inside a value. They are left out of the "
               "statistics and, when cleaning, written to ragged_rows.csv to fix by hand.")
    if p["duplicate_rows"]["count"]:
        ex = p["duplicate_rows"]["examples"][0]
        add(1, f"{p['duplicate_rows']['count']} exact duplicate row(s), e.g. row {ex['row']} repeats row {ex['same_as_row']}.")
    if p["empty_rows"]:
        add(4, f"{p['empty_rows']} completely empty row(s).")
    for note in p["header_notes"]:
        add(4, note)
    for c in p["column_profiles"]:
        nm = c["name"]
        if c.get("type") == "empty":
            add(2, f"'{nm}' is completely empty.")
            continue
        if c["missing_pct"] >= 50:
            add(1, f"'{nm}' is missing in {c['missing_pct']}% of rows.")
        elif c["missing_pct"] >= 5:
            add(3, f"'{nm}' is missing in {c['missing_pct']}% of rows ({c['missing']}).")
        if c.get("missing_placeholders"):
            ph = ", ".join(f"'{k}'" for k in c["missing_placeholders"])
            add(4, f"'{nm}' uses {ph} for missing values; treated as blank.")
        if c.get("bad_count"):
            ex = c["bad_values"][0] if c.get("bad_values") else None
            what = {"integer": "numbers", "decimal": "numbers", "date": "dates", "email": "valid email addresses"}.get(c["type"], c["type"])
            add(2, f"'{nm}' is mostly {what}, but {c['bad_count']} value(s) aren't"
                   + (f" (row {ex['row']}: '{ex['value']}')." if ex else "."))
        if c.get("outliers"):
            o = c["outliers"]
            ex = ", ".join(f"row {e['row']}: {fmt_num(e['value'])}" for e in o["examples"][:3])
            zeros = [e for e in o["examples"] if e.get("divided_by")]
            add(2, f"'{nm}' has {o['count']} extreme value(s) far outside the typical range "
                   f"{fmt_num(c['p25'])}–{fmt_num(c['p75'])} ({ex})."
                   + (f" Row {zeros[0]['row']} would be typical with fewer zeros ({fmt_num(zeros[0]['would_be'])}): "
                      "possibly a typo." if zeros else " Check for typos or extra zeros."))
        if c.get("possible_typos"):
            ty = c["possible_typos"][0]
            add(2, f"'{nm}': '{ty['value']}' ({ty['count']}) looks like a typo of '{ty['looks_like']}' "
                   f"({ty['count_of_that']})" + (f", plus {len(c['possible_typos']) - 1} more." if len(c["possible_typos"]) > 1 else "."))
        if c.get("mixed_formats"):
            mf = c["mixed_formats"]
            add(3, f"'{nm}' mixes date formats: {mf['count']} value(s) differ from the rest "
                   f"(row {mf['examples'][0]['row']}: '{mf['examples'][0]['value']}'). They are read correctly and the "
                   "cleaned file uses one format.")
        if c.get("leading_zeros"):
            lz = c["leading_zeros"]["example"]
            add(4, f"'{nm}' has codes with leading zeros (row {lz['row']}: {lz['value']}); kept as text so the zeros "
                   "aren't lost.")
        if c.get("constant"):
            add(4, f"'{nm}' has the same value in every row.")
        if c.get("spelling_variants"):
            v = c["spelling_variants"][0]
            add(2, f"'{nm}' has the same value written different ways, e.g. "
                   + " / ".join(f"'{x}' ({n})" for x, n in zip(v["variants"], v["counts"]))
                   + (f", plus {len(c['spelling_variants']) - 1} more group(s)." if len(c["spelling_variants"]) > 1 else "."))
        if c.get("repeated_ids"):
            r0 = c["repeated_ids"]["examples"][0]
            add(2, f"'{nm}' looks like an ID but {c['repeated_ids']['count']} value(s) repeat "
                   f"(e.g. '{r0['value']}' appears {r0['times']} times).")
        if c.get("negatives") and c.get("negatives") < 0.2 * c.get("count", 0):
            add(4, f"'{nm}' has {c['negatives']} negative value(s): refunds or reversals, or sign errors?")
        if c.get("whitespace_issues"):
            add(4, f"'{nm}' has {c['whitespace_issues']} value(s) with leading or trailing spaces.")
        if c.get("future_dates"):
            fd = c["future_dates"]
            add(2, f"'{nm}' has {fd['count']} date(s) in the future (e.g. row {fd['examples'][0]['row']}: {fd['examples'][0]['value']}).")
        if c.get("ambiguous_format"):
            add(2, f"'{nm}' dates could be month/day or day/month; read as {c['read_as']}"
                   + (" because --day-first was given." if c.get("day_first_flag")
                      else ". If they are day/month, run again with --day-first."))
        if c.get("type") == "date":
            add(5, f"'{nm}' runs from {c['min']} to {c['max']}.")
        if c.get("likely_key"):
            add(5, f"'{nm}' is unique in every row: likely the record ID.")
        if c.get("formatted_numbers"):
            add(4, f"'{nm}' stores numbers as formatted text (currency, commas or brackets); "
                   "the cleaned file has plain numbers.")
        if c.get("type") in ("integer", "decimal") and c.get("count"):
            add(5, f"'{nm}': total {fmt_num(c['sum'])}, average {fmt_num(c['mean'])}, "
                   f"median {fmt_num(c['median'])}, range {fmt_num(c['min'])} to {fmt_num(c['max'])}.")
        if c.get("type") == "category" and c.get("top"):
            t = c["top"][0]
            share = round(100 * t["count"] / max(1, p["rows"] - c["missing"]))
            add(5, f"'{nm}': {c['unique']} distinct values; most common is '{t['value']}' ({share}%).")
    for r in p["correlations"][:6]:
        if r.get("derived"):
            add(4, f"'{r['b']}' is always about {r['derived']:g} × '{r['a']}': one is calculated from the other.")
            continue
        move = "rise together" if r["direction"] == "together" else "move in opposite directions"
        add(5,
            f"'{r['a']}' and '{r['b']}' {move} ({r['strength']}: r = {r['r']}, rank r = {r['spearman']}, {r['n']} rows). "
            "That's an association, not proof that one causes the other.", "relationship")
    seen_numbers = set()
    for g in p.get("group_differences", []):
        if g["number"] in seen_numbers or len(seen_numbers) >= 3:
            continue
        seen_numbers.add(g["number"])
        hi, lo = g["groups"][0], g["groups"][-1]
        add(5, f"'{g['number']}' differs clearly by '{g['category']}' (η² = {g['eta_squared']}): highest '{hi['group']}' "
               f"averages {fmt_num(hi['mean'])} (n={hi['n']}), lowest '{lo['group']}' {fmt_num(lo['mean'])} (n={lo['n']}).",
            "relationship")
    for tr in p.get("trends", [])[:3]:
        first, last = tr["months"][0], tr["months"][-1]
        key = "sum" if tr["measure"] == "total" else "mean"
        add(5, f"'{tr['number']}' by month of '{tr['date']}': highest {tr['measure']} in {tr['peak']}; "
               f"{first['month']} {fmt_num(first[key])} → {last['month']} {fmt_num(last[key])}"
               + (" (partial months marked in the chart)." if key == "sum" and (first.get("partial") or last.get("partial"))
                  else "."), "relationship")
    out.sort(key=lambda x: x[0])
    return [{"priority": pri, "text": s, "kind": kind} for pri, s, kind in out]


# ---------------------------------------------------------------- cleaning
def clean(prof, header, norm, parsed, empty_rows, dups, ragged_idx, original_rows, out_csv: Path):
    log = Counter()
    drop = set(empty_rows) | {d["row"] - 2 for d in dups} | set(ragged_idx)
    if ragged_idx:
        with (out_csv.parent / "ragged_rows.csv").open("w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f)
            w.writerow(["file_row"] + header)
            for i in sorted(ragged_idx):
                w.writerow([i + 2] + original_rows[i])
        log["rows set aside in ragged_rows.csv"] = len(ragged_idx)
    log["empty rows removed"] = len(empty_rows)
    log["duplicate rows removed"] = len(dups)
    types = [c.get("type") for c in prof["column_profiles"]]
    with out_csv.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(header)
        for i, r in enumerate(norm):
            if i in drop:
                continue
            row = []
            for j, v in enumerate(r):
                if is_missing(v):
                    if v.strip():
                        log["missing placeholders blanked"] += 1
                    row.append("")
                    continue
                new = v.strip()
                if new != v:
                    log["spaces trimmed"] += 1
                if i in parsed[j]:
                    pv = parsed[j][i]
                    if types[j] in ("integer", "decimal"):
                        s = str(int(pv)) if float(pv).is_integer() else repr(round(pv, 10))
                        if s != new:
                            log["numbers normalised"] += 1
                        new = s
                    elif pv != new:
                        key = {"date": "dates converted to ISO (YYYY-MM-DD)", "boolean": "booleans set to true/false",
                               "category": "spelling variants unified"}.get(types[j], "values normalised")
                        log[key] += 1
                        new = pv
                row.append(new)
            w.writerow(row)
    log_d = {k: v for k, v in log.items() if v}
    log_d["rows written to cleaned.csv"] = len(norm) - len(drop)
    return log_d


# ---------------------------------------------------------------- reports
def svg_bars(labels, counts, width=420, bar_h=16, color="#2563eb"):
    if not counts:
        return ""
    m = max(counts) or 1
    h = bar_h * len(counts) + 4
    parts = [f'<svg width="{width}" height="{h}" role="img" xmlns="http://www.w3.org/2000/svg">']
    for k, (lab, c) in enumerate(zip(labels, counts)):
        y = k * bar_h + 2
        bw = max(1, int((width - 215) * c / m))
        parts.append(f'<text x="0" y="{y + 12}" font-size="11" fill="#374151">{html.escape(str(lab)[:24])}</text>'
                     f'<rect x="150" y="{y + 2}" width="{bw}" height="{bar_h - 5}" rx="2" fill="{color}"/>'
                     f'<text x="{155 + bw}" y="{y + 12}" font-size="11" fill="#6b7280">{c:,}</text>')
    parts.append("</svg>")
    return "".join(parts)


def svg_hist(hist, width=420, height=90, color="#059669", median=None):
    counts = hist["counts"]
    m = max(counts) or 1
    bw = width / len(counts)
    parts = [f'<svg width="{width}" height="{height + 16}" role="img" xmlns="http://www.w3.org/2000/svg">']
    for k, c in enumerate(counts):
        bh = int(height * c / m)
        parts.append(f'<rect x="{k * bw + 1:.1f}" y="{height - bh}" width="{bw - 2:.1f}" height="{bh}" fill="{color}"><title>{c}</title></rect>')
    lo, hi = hist["edges"][0], hist["edges"][-1]
    if median is not None and hi > lo:
        x = (median - lo) / (hi - lo) * width
        parts.append(f'<line x1="{x:.1f}" x2="{x:.1f}" y1="0" y2="{height}" stroke="#111827" stroke-dasharray="3 3">'
                     f'<title>median {fmt_num(median)}</title></line>')
    parts.append(f'<text x="0" y="{height + 13}" font-size="10" fill="#6b7280">{fmt_num(lo)}</text>'
                 f'<text x="{width}" y="{height + 13}" font-size="10" fill="#6b7280" text-anchor="end">{fmt_num(hi)}</text></svg>')
    return "".join(parts)


def svg_heatmap(matrix):
    cols, vals = matrix["columns"], matrix["pearson"]
    n = len(cols)
    if n < 2:
        return ""
    cell, left, top = 58, 130, 96
    w, h = left + cell * n + 70, top + cell * n + 4
    e = html.escape
    parts = [f'<svg width="{w}" height="{h}" role="img" xmlns="http://www.w3.org/2000/svg" font-size="11">']
    for j, name in enumerate(cols):
        x = left + j * cell + cell / 2
        parts.append(f'<text transform="translate({x:.0f},{top - 6}) rotate(-35)" fill="#374151">{e(name[:16])}</text>')
    for i, name in enumerate(cols):
        y = top + i * cell
        parts.append(f'<text x="{left - 6}" y="{y + cell / 2 + 4:.0f}" text-anchor="end" fill="#374151">{e(name[:18])}</text>')
        for j in range(n):
            r = vals[i][j]
            x = left + j * cell
            if r is None:
                fill, label = "#f3f4f6", "–"
            else:
                rgb = (37, 99, 235) if r >= 0 else (220, 38, 38)
                a = 0.08 + 0.85 * abs(r)
                fill = f"rgba({rgb[0]},{rgb[1]},{rgb[2]},{a:.2f})"
                label = f"{r:.2f}"
            ink = "#fff" if r is not None and abs(r) >= 0.6 else "#111827"
            parts.append(f'<rect x="{x}" y="{y}" width="{cell - 2}" height="{cell - 2}" rx="3" fill="{fill}">'
                         f'<title>{e(cols[i])} vs {e(cols[j])}: {label}</title></rect>'
                         f'<text x="{x + cell / 2 - 1:.0f}" y="{y + cell / 2 + 4:.0f}" text-anchor="middle" fill="{ink}">{label}</text>')
    parts.append("</svg>")
    return "".join(parts)


def svg_line(months, width=640, height=170, color="#7c3aed", key="sum"):
    vals = [m[key] for m in months]
    if len(vals) < 2:
        return ""
    lo, hi = min(0, min(vals)), max(vals) or 1
    pl, pr, pt, pb = 60, 34, 10, 26
    iw, ih = width - pl - pr, height - pt - pb
    pts = [(pl + iw * k / (len(vals) - 1), pt + ih - ih * (v - lo) / ((hi - lo) or 1)) for k, v in enumerate(vals)]
    e = html.escape
    parts = [f'<svg viewBox="0 0 {width} {height}" style="width:100%;max-width:{width}px;height:auto" role="img" '
             f'xmlns="http://www.w3.org/2000/svg" font-size="10">',
             f'<line x1="{pl}" x2="{width - pr}" y1="{pt + ih}" y2="{pt + ih}" stroke="#e5e7eb"/>',
             f'<text x="{pl - 6}" y="{pt + 8}" text-anchor="end" fill="#6b7280">{fmt_num(hi)}</text>',
             f'<text x="{pl - 6}" y="{pt + ih}" text-anchor="end" fill="#6b7280">{fmt_num(lo)}</text>',
             ]
    for k in range(len(pts) - 1):   # dashed into or out of a partial month
        dashed = key == "sum" and (months[k].get("partial") or months[k + 1].get("partial"))
        dash = ' stroke-dasharray="4 4" opacity="0.6"' if dashed else ""
        parts.append(f'<line x1="{pts[k][0]:.1f}" y1="{pts[k][1]:.1f}" x2="{pts[k + 1][0]:.1f}" y2="{pts[k + 1][1]:.1f}" '
                     f'stroke="{color}" stroke-width="2"{dash}/>')
    step = max(1, len(months) // 8)
    for k, ((x, y), m) in enumerate(zip(pts, months)):
        partial = key == "sum" and m.get("partial")
        parts.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="3" fill="{"#fff" if partial else color}" stroke="{color}">'
                     f'<title>{e(m["month"])}{" (partial month)" if partial else ""}: {fmt_num(m[key])} '
                     f'({m["n"]} rows)</title></circle>')
        if k % step == 0 or k == len(months) - 1:
            parts.append(f'<text x="{x:.1f}" y="{height - 8}" text-anchor="middle" fill="#6b7280">{e(m["month"])}</text>')
    parts.append("</svg>")
    return "".join(parts)


COLUMN_FLAGS = [("likely_key", "ID"), ("outliers", "extreme values"), ("spelling_variants", "spelling variants"),
                ("possible_typos", "possible typos"), ("mixed_formats", "mixed date formats"), ("bad_count", "bad values"),
                ("future_dates", "future dates"), ("repeated_ids", "repeated IDs"), ("leading_zeros", "leading zeros"),
                ("constant", "constant"), ("ambiguous_format", "ambiguous dates"), ("formatted_numbers", "formatted numbers"),
                ("whitespace_issues", "extra spaces")]


def column_notes(c):
    return ", ".join(label for key, label in COLUMN_FLAGS if c.get(key))


def write_reports(prof, out: Path, log=None):
    e = html.escape
    cols = prof["column_profiles"]
    css = ("body{font-family:system-ui,-apple-system,Segoe UI,Arial,sans-serif;max-width:1000px;margin:32px auto;padding:0 16px;"
           "color:#111827;line-height:1.5}h1{font-size:26px;margin-bottom:4px}"
           "h2{font-size:19px;margin-top:34px;border-bottom:1px solid #e5e7eb;padding-bottom:6px}h3{font-size:15px;margin:18px 0 6px}"
           ".meta{color:#6b7280}.cards{display:flex;gap:12px;flex-wrap:wrap;margin:16px 0}"
           ".card{border:1px solid #e5e7eb;border-radius:8px;padding:10px 14px;min-width:120px}.card b{display:block;font-size:22px}"
           "li{margin:4px 0}.p1{color:#b91c1c}.p2{color:#b45309}table{border-collapse:collapse;width:100%;font-size:13px}"
           "td,th{border-bottom:1px solid #f3f4f6;padding:6px;text-align:left;vertical-align:top}th{color:#6b7280;font-weight:600}"
           ".col{border:1px solid #e5e7eb;border-radius:8px;padding:12px 16px;margin:14px 0;break-inside:avoid}"
           ".tag{background:#eef2ff;color:#3730a3;border-radius:10px;padding:1px 8px;font-size:12px;margin-left:6px;white-space:nowrap}"
           ".auto{background:#ecfdf5;color:#047857}.manual{background:#fff7ed;color:#c2410c}"
           ".note{background:#f9fafb;border-left:3px solid #d1d5db;padding:6px 10px;color:#4b5563;font-size:13px}"
           ".grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(440px,1fr));gap:16px}.grid>div{min-width:0;overflow-x:auto}"
           "@media print{body{margin:0;max-width:none}.col,.grid>div{break-inside:avoid}}")
    issues = [i for i in prof["insights"] if i["priority"] <= 4]
    facts = [i for i in prof["insights"] if i["priority"] == 5 and i.get("kind") != "relationship"]
    sugg = prof.get("suggestions", [])
    h = [f"<!doctype html><html><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
         f"<title>CSV insights: {e(prof['file'])}</title><style>{css}</style></head><body>",
         f"<h1>CSV insights: {e(prof['file'])}</h1>",
         f"<div class='meta'>{prof['encoding']} · {prof['delimiter']}-separated · {prof['rows_in_file']:,} rows in the file</div>",
         "<div class='cards'>"
         f"<div class='card'><b>{prof['rows']:,}</b>rows analysed</div><div class='card'><b>{prof['columns']}</b>columns</div>"
         f"<div class='card'><b>{prof.get('completeness_pct', 0)}%</b>cells filled</div>"
         f"<div class='card'><b>{prof['duplicate_rows']['count']}</b>duplicate rows</div>"
         f"<div class='card'><b>{len(issues)}</b>issues found</div></div>",
         "<h2>Issues to look at</h2><ul>"]
    h += [f"<li class='p{i['priority']}'>{e(i['text'])}</li>" for i in issues] or ["<li>No data-quality issues found.</li>"]
    h.append("</ul>")
    if sugg:
        done = "Done" if log else "Done by --clean"
        h += ["<h2>Suggested fixes</h2><table><tr><th>Column</th><th>Problem</th><th>What to do</th><th></th></tr>"]
        h += [f"<tr><td>{e(s['column'] or 'whole file')}</td><td>{e(s['issue'])}</td><td>{e(s['fix'])}</td>"
              f"<td><span class='tag {'auto' if s['auto'] else 'manual'}'>{done if s['auto'] else 'Needs a decision'}</span></td></tr>"
              for s in sugg]
        h.append("</table>")
    h += ["<h2>Key facts</h2><ul>"] + [f"<li>{e(i['text'])}</li>" for i in facts] + ["</ul>"]
    if log:
        h += ["<h2>Cleaning applied</h2><ul>"] + [f"<li>{e(k)}: {v:,}</li>" for k, v in log.items()] + ["</ul>"]

    mx, pairs, groups, trends = prof.get("correlation_matrix", {}), prof.get("correlations", []), \
        prof.get("group_differences", []), prof.get("trends", [])
    if len(mx.get("columns", [])) >= 2 or groups or trends:
        h.append("<h2>Relationships</h2>")
        h.append("<p class='note'>These show which columns move together or differ between groups. They are associations "
                 "in this file, not proof of cause, and small groups can mislead.</p>")
        if len(mx.get("columns", [])) >= 2:
            h += ["<h3>Correlation between number columns</h3>",
                  "<div class='meta'>Pearson r: 1 = rise together perfectly, −1 = opposite, 0 = no straight-line link. "
                  "ID and constant columns are left out.</div>", svg_heatmap(mx)]
            if pairs:
                h.append("<ul>" + "".join(
                    f"<li><b>{e(r['a'])}</b> and <b>{e(r['b'])}</b>: {r['strength']}, "
                    f"{'rise together' if r['direction'] == 'together' else 'opposite directions'} "
                    f"(r = {r['r']}, rank r = {r['spearman']}, {r['n']} rows)"
                    + (f". <b>{e(r['b'])}</b> is always about {r['derived']:g} × {e(r['a'])}" if r.get("derived") else "")
                    + "</li>" for r in pairs[:8]) + "</ul>")
        if groups:
            h.append("<h3>Numbers that differ between groups</h3><div class='meta'>η² (eta squared) is the share of the "
                     "variation explained by the group; shown from 0.14 (a large difference). Extreme values are left out.</div><div class='grid'>")
            for g in groups[:4]:
                rows = g["groups"][:12]
                h.append(f"<div><b>Average {e(g['number'])} by {e(g['category'])}</b> "
                         f"<span class='tag'>η² {g['eta_squared']}</span>"
                         + svg_bars([f"{r['group']} (n={r['n']})" for r in rows], [round(r["mean"], 2) for r in rows],
                                    color="#0891b2") + "</div>")
            h.append("</div>")
        if trends:
            h.append("<h3>By month</h3><div class='grid'>")
            for tr in trends[:4]:
                h.append(f"<div><b>{tr['measure'].capitalize()} {e(tr['number'])} per month</b> "
                         f"<span class='meta'>({e(tr['date'])})</span>"
                         + svg_line(tr["months"], key="sum" if tr["measure"] == "total" else "mean") + "</div>")
            h.append("</div><div class='meta'>Hollow points and dashed lines are months the data only partly covers; "
                     "extreme values are left out.</div>")

    miss = [(c["name"], c["missing"]) for c in cols if c["missing"]]
    if miss:
        h += ["<h2>Missing values by column</h2>", svg_bars([m[0] for m in miss], [m[1] for m in miss], color="#dc2626")]
    h += ["<h2>Columns at a glance</h2><table><tr><th>Column</th><th>Type</th><th>Missing</th><th>Distinct</th><th>Notes</th></tr>"]
    for c in cols:
        distinct = c.get("unique", len(set(c.get("counts", {}))) if c.get("counts") else "")
        h.append(f"<tr><td>{e(c['name'])}</td><td>{e(c.get('type', ''))}</td><td>{c['missing_pct']}%</td>"
                 f"<td>{distinct if distinct != '' else '–'}</td><td>{e(column_notes(c))}</td></tr>")
    h.append("</table><h2>Column details</h2>")
    for c in cols:
        h.append(f"<div class='col'><b>{e(c['name'])}</b><span class='tag'>{e(c.get('type', ''))}</span>"
                 f"<div class='meta'>missing {c['missing']} ({c['missing_pct']}%)</div>")
        if c.get("type") in ("integer", "decimal"):
            h.append("<table><tr>" + "".join(f"<th>{k}</th>" for k in ("min", "p25", "median", "mean", "p75", "max", "sum"))
                     + "</tr><tr>" + "".join(f"<td>{fmt_num(c[k])}</td>" for k in ("min", "p25", "median", "mean", "p75", "max", "sum"))
                     + "</tr></table>")
            h.append(svg_hist(c["histogram"], median=c.get("median")))
        elif c.get("type") == "date":
            h.append(f"<div>{e(c['min'])} to {e(c['max'])} ({c['span_days']:,} days), format {e(c['date_format'])}</div>")
            bm = list(c["by_month"].items())[-24:]
            h.append(svg_bars([k for k, _ in bm], [v for _, v in bm], color="#7c3aed"))
        elif c.get("top") and not c.get("mostly_unique"):
            h.append(f"<div class='meta'>{c['unique']:,} distinct values</div>")
            h.append(svg_bars([t["value"] for t in c["top"]], [t["count"] for t in c["top"]]))
        elif c.get("type") == "boolean":
            h.append(svg_bars(list(c["counts"]), list(c["counts"].values())))
        h.append("</div>")
    h.append("<p class='meta'>Generated by the csv-insights skill. Figures are computed from the file; "
             "nothing was estimated.</p></body></html>")
    (out / "report.html").write_text("".join(h), encoding="utf-8")

    md = [f"# CSV insights: {prof['file']}", "",
          f"{prof['rows']:,} rows × {prof['columns']} columns · {prof['encoding']} · {prof['delimiter']}-separated · "
          f"{prof.get('completeness_pct', 0)}% of cells filled", "",
          "## Issues", ""] + ([f"- {i['text']}" for i in issues] or ["- None found."])
    if sugg:
        md += ["", "## Suggested fixes", "", "| Column | Problem | What to do | |", "|---|---|---|---|"]
        md += [f"| {s['column'] or 'whole file'} | {s['issue']} | {s['fix']} | "
               f"{('Done' if log else 'Done by --clean') if s['auto'] else 'Needs a decision'} |".replace("\n", " ")
               for s in sugg]
    md += ["", "## Key facts", ""] + [f"- {i['text']}" for i in facts]
    trend_lines = [i["text"] for i in prof["insights"] if i.get("kind") == "relationship" and "by month" in i["text"]]
    if pairs or groups:
        md += ["", "## Relationships", "", "_Associations in this file, not proof of cause._", ""]
        md += [f"- {r['a']} & {r['b']}: {r['strength']}, r = {r['r']} (rank r = {r['spearman']}, {r['n']} rows)"
               + (f"; {r['b']} ≈ {r['derived']:g} × {r['a']}" if r.get("derived") else "") for r in pairs[:8]]
        for g in groups[:4]:
            md += ["", f"**Average {g['number']} by {g['category']}** (η² = {g['eta_squared']})", "",
                   "| group | rows | average | median | total |", "|---|---|---|---|---|"]
            md += [f"| {r['group']} | {r['n']} | {fmt_num(r['mean'])} | {fmt_num(r['median'])} | {fmt_num(r['sum'])} |"
                   for r in g["groups"][:12]]
    if trend_lines:
        md += ["", "**By month**", ""] + [f"- {x}" for x in trend_lines]
    if log:
        md += ["", "## Cleaning applied", ""] + [f"- {k}: {v:,}" for k, v in log.items()]
    (out / "report.md").write_text("\n".join(md) + "\n", encoding="utf-8")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Profile and clean a CSV file")
    ap.add_argument("input")
    ap.add_argument("--out", default=None)
    ap.add_argument("--clean", action="store_true", help="also write cleaned.csv and cleaning_log.json")
    ap.add_argument("--day-first", action="store_true", help="read ambiguous dates as day/month")
    a = ap.parse_args(argv)
    path = Path(a.input)
    if not path.is_file():
        print(json.dumps({"ok": False, "error": f"file not found: {path}"}))
        return 2
    out = Path(a.out) if a.out else path.with_name(path.stem + "_insights")
    out.mkdir(parents=True, exist_ok=True)
    prof, header, norm, parsed, empty_rows, dups, ragged_idx, original = analyse(path, a.day_first)
    log = None
    if a.clean:
        log = clean(prof, header, norm, parsed, empty_rows, dups, ragged_idx, original, out / "cleaned.csv")
        (out / "cleaning_log.json").write_text(json.dumps(log, indent=2), encoding="utf-8")
    (out / "profile.json").write_text(json.dumps(prof, indent=2, default=str), encoding="utf-8")
    write_reports(prof, out, log)
    print(json.dumps({
        "ok": True, "rows": prof["rows"], "columns": prof["columns"], "encoding": prof["encoding"],
        "delimiter": prof["delimiter"], "out": str(out),
        "completeness_pct": prof["completeness_pct"],
        "issues": [i["text"] for i in prof["insights"] if i["priority"] <= 4][:12],
        "needs_a_decision": [f"{s['column'] or 'file'}: {s['issue']}" for s in prof["suggestions"] if not s["auto"]][:10],
        "relationships": [i["text"] for i in prof["insights"] if i.get("kind") == "relationship"
                          or "calculated from" in i["text"]][:8],
        "cleaning": log,
    }, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):  # print UTF-8 even on a cp1252 Windows console
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
