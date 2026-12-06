#!/usr/bin/env python3
"""Profile a CSV file, find data-quality problems, optionally clean it, and write a report.

Handles UTF-8, UTF-8 with BOM, UTF-16 and Windows-1252 files; comma, semicolon, tab and pipe
delimiters; currency, thousands separators, percentages and (negative) numbers; common date formats.
Never modifies the input file.

Usage:
    python csv_insights.py INPUT.csv [--out DIR] [--clean] [--day-first]

Writes to DIR (default: <input name>_insights/): profile.json, report.html, report.md, and with
--clean also cleaned.csv and cleaning_log.json. Prints a JSON summary.
"""
from __future__ import annotations

import argparse
import csv
import html
import io
import json
import math
import re
import statistics
import sys
from collections import Counter
from datetime import date, datetime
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
FIT = 0.95  # share of non-missing values that must parse for a type to be chosen
MAX_EXAMPLES = 5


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


def parse_number(v: str):
    s = v.strip()
    neg = False
    if s.startswith("(") and s.endswith(")"):
        neg, s = True, s[1:-1].strip()
    s = s.replace("GH₵", "").replace("GHS", "").strip()
    s = s.strip(CURRENCY).strip()
    if s.startswith("-"):
        neg, s = (not neg), s[1:].strip()
    s = s.lstrip(CURRENCY).strip()
    pct = s.endswith("%")
    if pct:
        s = s[:-1].strip()
    if re.fullmatch(r"\d{1,3}(,\d{3})+(\.\d+)?", s):
        s = s.replace(",", "")
    elif re.fullmatch(r"\d{1,3}(\.\d{3})+(,\d+)?", s):  # 1.234,50 style
        s = s.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"\d+,\d{1,2}", s):  # 12,5 decimal comma
        s = s.replace(",", ".")
    if not re.fullmatch(r"\d+(\.\d+)?|\.\d+", s):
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

    # numeric
    nums = [(i, parse_number(v)) for i, v in present]
    ok = [(i, r) for i, r in nums if r is not None]
    if len(ok) >= FIT * k:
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
                col["outliers"] = {"count": len(outs), "low_fence": round(lo, 4), "high_fence": round(hi, 4),
                                   "examples": [{"row": i + 2, "value": x} for i, x in outs[:MAX_EXAMPLES]]}
        col["negatives"] = sum(1 for x in vals if x < 0)
        col["zeros"] = sum(1 for x in vals if x == 0)
        col["histogram"] = histogram(vals)
        parsed = {i: r[0] for i, r in ok}
        return col, parsed

    # date
    fmt, ambiguous, n_ok = choose_date_format(texts[:2000], day_first)
    if fmt and n_ok >= FIT * min(k, 2000):
        dates = [(i, parse_date(v, fmt)) for i, v in present]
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

    # correlations between numeric columns
    corr = []
    num_idx = [j for j, c in enumerate(columns) if c.get("type") in ("integer", "decimal")]
    for a_i in range(len(num_idx)):
        for b_i in range(a_i + 1, len(num_idx)):
            a, b = num_idx[a_i], num_idx[b_i]
            common = [i for i in parsed[a] if i in parsed[b]]
            r = pearson([parsed[a][i] for i in common], [parsed[b][i] for i in common])
            if r is not None and abs(r) >= 0.7:
                corr.append({"a": header[a], "b": header[b], "r": round(r, 3), "n": len(common)})

    prof = {
        "file": path.name, "encoding": encoding, "delimiter": {",": "comma", ";": "semicolon",
                                                                "\t": "tab", "|": "pipe"}[delim],
        "rows": n, "rows_in_file": len(norm), "columns": width, "header_notes": header_notes,
        "ragged_rows": {"count": len(ragged), "examples": ragged[:MAX_EXAMPLES]},
        "empty_rows": len(empty_rows),
        "duplicate_rows": {"count": len(dups), "examples": dups[:MAX_EXAMPLES]},
        "correlations": corr, "column_profiles": columns,
    }
    prof["insights"] = insights(prof)
    return prof, header, norm, parsed, empty_rows, dups, ragged_idx, rows[1:]


def fmt_num(x):
    if isinstance(x, float) and x.is_integer():
        x = int(x)
    return f"{x:,}" if isinstance(x, int) else f"{x:,.2f}"


def insights(p):
    out = []  # (priority, sentence) - lower priority number = more important

    def add(pri, s):
        out.append((pri, s))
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
            add(2, f"'{nm}' has {o['count']} extreme value(s) far outside the typical range "
                   f"{fmt_num(c['p25'])}–{fmt_num(c['p75'])} ({ex}). Check for typos or extra zeros.")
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
    for r in p["correlations"]:
        add(3, f"'{r['a']}' and '{r['b']}' move together strongly (r = {r['r']}, {r['n']} rows).")
    out.sort(key=lambda x: x[0])
    return [{"priority": pri, "text": s} for pri, s in out]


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
        bw = max(1, int((width - 190) * c / m))
        parts.append(f'<text x="0" y="{y + 12}" font-size="11" fill="#374151">{html.escape(str(lab)[:24])}</text>'
                     f'<rect x="150" y="{y + 2}" width="{bw}" height="{bar_h - 5}" rx="2" fill="{color}"/>'
                     f'<text x="{155 + bw}" y="{y + 12}" font-size="11" fill="#6b7280">{c:,}</text>')
    parts.append("</svg>")
    return "".join(parts)


def svg_hist(hist, width=420, height=90, color="#059669"):
    counts = hist["counts"]
    m = max(counts) or 1
    bw = width / len(counts)
    parts = [f'<svg width="{width}" height="{height + 16}" role="img" xmlns="http://www.w3.org/2000/svg">']
    for k, c in enumerate(counts):
        bh = int(height * c / m)
        parts.append(f'<rect x="{k * bw + 1:.1f}" y="{height - bh}" width="{bw - 2:.1f}" height="{bh}" fill="{color}"><title>{c}</title></rect>')
    parts.append(f'<text x="0" y="{height + 13}" font-size="10" fill="#6b7280">{fmt_num(hist["edges"][0])}</text>'
                 f'<text x="{width}" y="{height + 13}" font-size="10" fill="#6b7280" text-anchor="end">{fmt_num(hist["edges"][-1])}</text></svg>')
    return "".join(parts)


def write_reports(prof, out: Path, log=None):
    e = html.escape
    cols = prof["column_profiles"]
    css = ("body{font-family:system-ui,Segoe UI,Arial,sans-serif;max-width:980px;margin:32px auto;padding:0 16px;color:#111827}"
           "h1{font-size:26px;margin-bottom:4px}h2{font-size:19px;margin-top:32px;border-bottom:1px solid #e5e7eb;padding-bottom:6px}"
           ".meta{color:#6b7280}.cards{display:flex;gap:12px;flex-wrap:wrap;margin:16px 0}"
           ".card{border:1px solid #e5e7eb;border-radius:8px;padding:10px 14px;min-width:120px}.card b{display:block;font-size:22px}"
           "li{margin:4px 0}.p1{color:#b91c1c}.p2{color:#b45309}table{border-collapse:collapse;width:100%;font-size:13px}"
           "td,th{border-bottom:1px solid #f3f4f6;padding:6px;text-align:left;vertical-align:top}"
           ".col{border:1px solid #e5e7eb;border-radius:8px;padding:12px 16px;margin:14px 0}.tag{background:#eef2ff;color:#3730a3;"
           "border-radius:10px;padding:1px 8px;font-size:12px;margin-left:6px}")
    issues = [i for i in prof["insights"] if i["priority"] <= 4]
    facts = [i for i in prof["insights"] if i["priority"] == 5]
    h = [f"<!doctype html><html><head><meta charset='utf-8'><title>CSV insights: {e(prof['file'])}</title>"
         f"<style>{css}</style></head><body>",
         f"<h1>CSV insights: {e(prof['file'])}</h1>",
         f"<div class='meta'>{prof['encoding']} · {prof['delimiter']}-separated</div>",
         "<div class='cards'>"
         f"<div class='card'><b>{prof['rows']:,}</b>rows</div><div class='card'><b>{prof['columns']}</b>columns</div>"
         f"<div class='card'><b>{prof['duplicate_rows']['count']}</b>duplicate rows</div>"
         f"<div class='card'><b>{len(issues)}</b>issues found</div></div>",
         "<h2>Issues to look at</h2><ul>"]
    h += [f"<li class='p{i['priority']}'>{e(i['text'])}</li>" for i in issues] or ["<li>No data-quality issues found.</li>"]
    h += ["</ul><h2>Key facts</h2><ul>"] + [f"<li>{e(i['text'])}</li>" for i in facts] + ["</ul>"]
    if log:
        h += ["<h2>Cleaning applied</h2><ul>"] + [f"<li>{e(k)}: {v:,}</li>" for k, v in log.items()] + ["</ul>"]
    miss = [(c["name"], c["missing"]) for c in cols if c["missing"]]
    if miss:
        h += ["<h2>Missing values by column</h2>", svg_bars([m[0] for m in miss], [m[1] for m in miss], color="#dc2626")]
    h += ["<h2>Columns</h2>"]
    for c in cols:
        h.append(f"<div class='col'><b>{e(c['name'])}</b><span class='tag'>{e(c.get('type', ''))}</span>"
                 f"<div class='meta'>missing {c['missing']} ({c['missing_pct']}%)</div>")
        if c.get("type") in ("integer", "decimal"):
            h.append("<table><tr>" + "".join(f"<th>{k}</th>" for k in ("min", "p25", "median", "mean", "p75", "max", "sum"))
                     + "</tr><tr>" + "".join(f"<td>{fmt_num(c[k])}</td>" for k in ("min", "p25", "median", "mean", "p75", "max", "sum"))
                     + "</tr></table>")
            h.append(svg_hist(c["histogram"]))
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
          f"{prof['rows']:,} rows × {prof['columns']} columns · {prof['encoding']} · {prof['delimiter']}-separated", "",
          "## Issues", ""] + ([f"- {i['text']}" for i in issues] or ["- None found."]) + \
         ["", "## Key facts", ""] + [f"- {i['text']}" for i in facts]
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
        "issues": [i["text"] for i in prof["insights"] if i["priority"] <= 4][:12],
        "cleaning": log,
    }, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):  # print UTF-8 even on a cp1252 Windows console
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
