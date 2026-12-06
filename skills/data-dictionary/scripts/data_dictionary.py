#!/usr/bin/env python3
"""Write a data dictionary for CSV files, a SQLite database or a Django project's models.

For each table and field: type, nullability, keys, allowed values, ranges, missing-data rates,
examples (masked for personal data) and relationships, declared or inferred from the data. Writes
data_dictionary.md (with a Mermaid ER diagram), data_dictionary.html, data_dictionary.json and a
descriptions template to fill in, plus er_diagram.mmd. Reads sources only; never modifies them.

Personal data is found from field names (by category: contact, identity, location, financial,
government ID, online identifier, special category) and from values (emails, phone numbers, IP
addresses, card numbers that pass the Luhn check, US SSNs, IBANs). Its values never reach the output
unless --show-personal is given.

Usage:
    python data_dictionary.py SOURCE [SOURCE ...] [--out DIR] [--title TEXT]
                              [--descriptions descriptions.json] [--show-personal] [--day-first]
                              [--diagram auto|full|keys|none]

SOURCE can be: a .csv file, a folder of .csv files, a .sqlite/.sqlite3/.db file, a Django project
folder, or a models.py file. Give a Django project and its SQLite database together to get data
statistics for each model field.
"""
from __future__ import annotations

import argparse
import ast
import html
import json
import re
import sqlite3
import sys
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import profiler as pf  # noqa: E402

SAMPLE_ROWS = 100_000
# Personal data by field name: (category, pattern). Checked in this order, so the most sensitive category wins.
PII_NAME_RULES = [(cat, re.compile(r"(?i)(^|_)(" + rx + r")($|_)")) for cat, rx in [
    ("special category", r"health|medical|diagnos\w*|disabilit\w*|religio\w*|ethnic\w*|race|sexual\w*|"
                         r"sexual_orientation|biometric\w*|fingerprint|criminal\w*|conviction\w*|pregnan\w*|genetic\w*|"
                         r"blood_type|allerg\w*|medication\w*"),
    ("government ID", r"ssn|social_security\w*|passport\w*|national_id\w*|nin|tin|tax_id|tax_number|"
                      r"driver_?s?_licen[cs]e\w*|licen[cs]e_number|id_number|nhs_number|voter_id|ghana_card\w*"),
    ("financial", r"iban|account_number|acct_no|routing_number|sort_code|card_number|card_no|credit_card\w*|cc_number|"
                  r"cvv|cvc|salary|wage|wages|income|bank_account\w*"),
    ("contact", r"e?mail|email_address|phone|phone_number|mobile|mobile_number|tel|telephone|fax|whatsapp"),
    ("identity", r"first_?name|last_?name|surname|full_?name|middle_name|maiden_name|given_name|family_name|"
                 r"dob|date_of_birth|birth_?date|birthday|gender|sex|nationality|photo|avatar|signature"),
    ("location", r"address|street|address_line_?\d?|postcode|post_code|postal_code|zip|zip_code|zipcode|"
                 r"latitude|longitude|lat|lng|home_address"),
    ("online identifier", r"ip|ip_?addr|ip_?address|device_id|mac_address|cookie_id|user_agent|session_id|"
                          r"advertising_id"),
]]
# Names that describe a personal field without holding it: email_verified, phone_type, address_count, is_mobile.
NOT_PII_NAME = re.compile(r"(?i)(_(verified|type|types|count|status|opt_?in|consent|confirmed|at|on|flag|valid|enabled|"
                          r"sent|bounced|domain|format|provider|country|kind|changed|updated|hash|hashed|set)$)|"
                          r"^(is|has|num|n|can|allow|send)_")
PEOPLE_TABLE_RX = re.compile(r"(?i)(employee|customer|user|person|people|member|student|patient|staff|contact|"
                             r"client|applicant|candidate|tenant|resident|guest|author|account|profile|donor)")
PII_HANDLING = {
    "special category": "Sensitive under most privacy laws (e.g. GDPR Art. 9): restrict access tightly and keep only with a clear legal basis.",
    "government ID": "High risk if leaked: restrict access, consider masking or tokenising.",
    "financial": "Restrict access; card numbers must not be stored in plain text (PCI DSS).",
    "contact": "Personal data: limit who can export it; use for the purpose it was collected for.",
    "identity": "Personal data: limit access and exports.",
    "location": "Personal data when tied to a person; consider keeping only the area (city, region).",
    "online identifier": "Personal data under GDPR and similar laws.",
}
COORD_RX = re.compile(r"(?i)(^|_)(latitude|longitude|lat|lng)($|_)")
PHONE_RX = re.compile(r"^\+?[\d\s().-]{7,22}$")
IPV4_RX = re.compile(r"^(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})$")
IPV6_RX = re.compile(r"^[0-9a-fA-F]{0,4}(:[0-9a-fA-F]{0,4}){2,7}$")
SSN_RX = re.compile(r"^\d{3}-\d{2}-\d{4}$")
IBAN_RX = re.compile(r"^[A-Z]{2}\d{2}[A-Z0-9]{11,30}$")
TYPE_LABEL = {"integer": "integer", "decimal": "decimal", "date": "date", "boolean": "boolean",
              "email": "text (email)", "category": "text (category)", "text": "text", "empty": "empty"}
DJANGO_TYPES = {
    "AutoField": "integer", "BigAutoField": "integer", "SmallAutoField": "integer", "IntegerField": "integer",
    "BigIntegerField": "integer", "SmallIntegerField": "integer", "PositiveIntegerField": "integer",
    "PositiveSmallIntegerField": "integer", "PositiveBigIntegerField": "integer", "FloatField": "decimal",
    "DecimalField": "decimal", "CharField": "text", "TextField": "text", "SlugField": "text", "EmailField": "text (email)",
    "URLField": "text (url)", "UUIDField": "uuid", "BooleanField": "boolean", "NullBooleanField": "boolean",
    "DateField": "date", "DateTimeField": "datetime", "TimeField": "time", "DurationField": "duration",
    "JSONField": "json", "FileField": "file path", "ImageField": "file path", "BinaryField": "binary",
    "GenericIPAddressField": "text (ip address)", "ForeignKey": "reference", "OneToOneField": "reference",
    "ManyToManyField": "many-to-many",
}


# ------------------------------------------------------------------ personal data
def personal_from_name(name: str, table: str = "", observed_type: str = ""):
    """(category, reason) if the field name suggests personal data, else None."""
    if observed_type == "boolean" or NOT_PII_NAME.search(name):
        return None
    for cat, rx in PII_NAME_RULES:
        if rx.search(name):
            if cat == "location" and COORD_RX.search(name) and not PEOPLE_TABLE_RX.search(table):
                continue   # a store's or a depot's coordinates aren't about a person
            return cat, "field name"
    if name.lower() in ("name", "display_name", "username", "user_name", "nickname") and PEOPLE_TABLE_RX.search(table):
        return "identity", "name field in a table about people"
    return None


def luhn_ok(digits: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(digits)):
        d = int(ch)
        if i % 2:
            d = d * 2 - 9 if d > 4 else d * 2
        total += d
    return total % 10 == 0


def personal_from_values(values):
    """(category, reason) if at least 80% of a sample of values look like emails, phone numbers, IP addresses,
    payment card numbers, US social security numbers or IBANs."""
    sample = [str(v).strip() for v in list(values)[:500] if str(v).strip()]
    if len(sample) < 3:
        return None

    def share(test):
        return sum(1 for v in sample if test(v)) / len(sample)

    def phone(v):
        digits = re.sub(r"\D", "", v)
        return bool(PHONE_RX.match(v)) and 7 <= len(digits) <= 15 and (v.startswith(("+", "0", "(")) or re.search(r"[\s.-]", v)) \
            and not re.match(r"^\d{4}-\d{2}-\d{2}$", v)

    def ip(v):
        m = IPV4_RX.match(v)
        return bool(m and all(int(x) <= 255 for x in m.groups())) or (":" in v and bool(IPV6_RX.match(v)) and v.count(":") >= 2)

    def card(v):
        d = re.sub(r"[\s-]", "", v)
        return d.isdigit() and 13 <= len(d) <= 19 and luhn_ok(d)
    checks = [("contact", "values look like email addresses", lambda v: bool(pf.EMAIL_RX.match(v))),
              ("government ID", "values look like US social security numbers", lambda v: bool(SSN_RX.match(v))),
              ("financial", "values look like payment card numbers (pass the Luhn check)", card),
              ("financial", "values look like IBANs", lambda v: bool(IBAN_RX.match(v.replace(" ", "").upper()))),
              ("online identifier", "values look like IP addresses", ip),
              ("contact", "values look like phone numbers", phone)]
    for cat, reason, test in checks:
        s = share(test)
        if s >= 0.8:
            return cat, f"{reason} ({round(100 * s)}% of a sample)"
    return None


def mark_personal(col: dict, table: str, values=None, observed_type: str = ""):
    hit = personal_from_name(col["name"], table, observed_type)
    if not hit and observed_type == "email":
        hit = ("contact", "values are email addresses")
    if not hit and values and observed_type not in ("boolean", "date", "decimal"):
        hit = personal_from_values(values)
    col["personal"] = bool(hit)
    if hit:
        col["personal_category"], col["personal_reason"] = hit
    return col


def hide_personal(col: dict):
    """Keep personal values out of every output: only the count of distinct values stays."""
    if not col.get("personal"):
        return col
    shown = [k for k in ("examples", "allowed_values", "observed_values", "range") if col.get(k)]
    for k in shown:
        col.pop(k, None)
    if shown or col.get("distinct") is not None:
        col["notes"] = f"Values hidden: personal data ({col.get('distinct', '?')} distinct)"
    return col


def is_personal(name: str, ptype: str = "", table: str = "") -> bool:   # kept for callers of the old helper
    return bool(personal_from_name(name, table, ptype) or ptype == "email")


def column_from_profile(prof: dict, show_personal: bool, table: str = "", values=None) -> dict:
    t = prof.get("type", "empty")
    col = {"name": prof["name"], "type": TYPE_LABEL.get(t, t), "missing_pct": prof.get("missing_pct", 0),
           "nullable": prof.get("missing", 0) > 0}
    if t in ("integer", "decimal"):
        col["range"] = [prof.get("min"), prof.get("max")]
        if prof.get("percent"):
            col["format"] = "percent"
    if t == "date":
        col["range"] = [prof.get("min"), prof.get("max")]
        col["format"] = prof.get("date_format")
    if prof.get("top"):
        vals = [x["value"] for x in prof["top"]]
        if t == "category" and prof.get("unique", 99) <= 15:
            col["allowed_values"] = sorted(vals)
        col["examples"] = vals[:3]
    if t == "boolean":
        col["allowed_values"] = ["true", "false"]
    if "unique" in prof:
        col["distinct"] = prof["unique"]
    if prof.get("likely_key"):
        col["key"] = "PK (inferred)"
    mark_personal(col, table, values, t)
    if not show_personal:
        hide_personal(col)
    if prof.get("bad_count"):
        col["notes"] = ((col.get("notes", "") + "; ") if col.get("notes") else "") + \
            f"{prof['bad_count']} value(s) don't match the type"
    if prof.get("missing_pct", 0) >= 50 and t != "empty":
        col["quality"] = f"missing in {prof['missing_pct']}% of rows"
    if prof.get("bad_count"):
        col.setdefault("quality", f"{prof['bad_count']} value(s) don't match the type")
    return col


# ------------------------------------------------------------------ CSV
def load_csv(path: Path, show_personal: bool, day_first: bool):
    try:
        prof, header, norm, parsed, *_ = pf.analyse(path, day_first)
    except SystemExit:
        return None, {}
    cols, values = [], {}
    for j, cp in enumerate(prof["column_profiles"]):
        raw = {norm[i][j].strip() for i in range(len(norm)) if not pf.is_missing(norm[i][j])}
        cols.append(column_from_profile(cp, show_personal, path.stem, raw))
        values[cp["name"]] = {normalise_key(v) for v in raw} if cp.get("type") in ("integer", "decimal") else raw
    table = {"name": path.stem, "source": path.name, "kind": "csv", "row_count": prof["rows"], "columns": cols,
             "encoding": prof["encoding"], "delimiter": prof["delimiter"]}
    return table, values


def normalise_key(v):
    r = pf.parse_number(str(v))
    if r is not None and float(r[0]).is_integer():
        return str(int(r[0]))
    return str(v).strip()


# ------------------------------------------------------------------ SQLite
def load_sqlite(path: Path, show_personal: bool, day_first: bool):
    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    con.text_factory = lambda b: b.decode("utf-8", "replace")
    tables, values_by_table, rels = [], {}, []
    names = [r[0] for r in con.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
    for t in names:
        q = t.replace('"', '""')
        info = con.execute(f'PRAGMA table_info("{q}")').fetchall()  # cid, name, type, notnull, default, pk
        fks = con.execute(f'PRAGMA foreign_key_list("{q}")').fetchall()  # id, seq, table, from, to, ...
        uniq = set()
        for idx in con.execute(f'PRAGMA index_list("{q}")').fetchall():
            if idx[2]:
                cols = con.execute(f'PRAGMA index_info("{idx[1].replace(chr(34), chr(34) * 2)}")').fetchall()
                if len(cols) == 1:
                    uniq.add(cols[0][2])
        n = con.execute(f'SELECT COUNT(*) FROM "{q}"').fetchone()[0]
        rows = con.execute(f'SELECT * FROM "{q}" LIMIT {SAMPLE_ROWS}').fetchall()
        fk_map = {f[3]: (f[2], f[4]) for f in fks}
        cols, vals = [], {}
        for ci, c in enumerate(info):
            name = c[1]
            raw = [("" if r[ci] is None else str(r[ci])) for r in rows]
            prof, _ = pf.profile_column(name, list(enumerate(raw)), day_first, len(raw))
            col = column_from_profile(prof, show_personal, t, {v for v in raw if v != ""})
            col["declared_type"] = c[2] or ""
            col["nullable"] = not c[3] and not c[5]
            if c[4] is not None:
                col["default"] = str(c[4])
            if c[5]:
                col["key"] = "PK"
            elif name in uniq:
                col["key"] = "unique"
            if name in fk_map:
                to_t, to_c = fk_map[name]
                col["references"] = f"{to_t}.{to_c or 'id'}"
                rels.append({"from_table": t, "from_column": name, "to_table": to_t, "to_column": to_c or "id",
                             "kind": "declared"})
            cols.append(col)
            vals[name] = {normalise_key(v) for v in raw if v != ""}
        tables.append({"name": t, "source": path.name, "kind": "sqlite", "row_count": n,
                       "sampled_rows": min(n, SAMPLE_ROWS), "columns": cols})
        values_by_table[t] = vals
    con.close()
    return tables, values_by_table, rels


# ------------------------------------------------------------------ Django
def kw(call: ast.Call, name: str):
    for k in call.keywords:
        if k.arg == name:
            return k.value
    return None


def literal(node):
    try:
        return ast.literal_eval(node)
    except (ValueError, TypeError, SyntaxError, MemoryError, RecursionError):
        if isinstance(node, ast.Attribute):
            return node.attr
        if isinstance(node, ast.Name):
            return node.id
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in ("_", "gettext_lazy", "gettext") and node.args:
            return literal(node.args[0])
        return None


def load_django(path: Path):
    files = [path] if path.is_file() else [p for p in path.rglob("models.py")
                                           if not any(s in ("venv", ".venv", "site-packages", "node_modules") for s in p.parts)]
    files += [p for p in ([] if path.is_file() else path.rglob("models/*.py")) if p.name != "__init__.py"]
    tables, rels, by_class = [], [], {}
    for f in files:
        try:
            tree = ast.parse(f.read_text(encoding="utf-8", errors="replace"))
        except SyntaxError:
            continue
        app = f.parent.name if f.name == "models.py" else f.parent.parent.name
        consts = {}
        for node in tree.body:
            if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
                v = literal(node.value)
                if v is not None:
                    consts[node.targets[0].id] = v
        for node in tree.body:
            if not isinstance(node, ast.ClassDef):
                continue
            bases = [ast.unparse(b) for b in node.bases]
            if not any(b.endswith("Model") or b.endswith("models.Model") for b in bases):
                continue
            abstract, db_table, verbose, class_consts = False, None, None, dict(consts)
            for item in node.body:
                if isinstance(item, ast.ClassDef) and item.name == "Meta":
                    for m in item.body:
                        if isinstance(m, ast.Assign) and isinstance(m.targets[0], ast.Name):
                            if m.targets[0].id == "abstract":
                                abstract = literal(m.value) is True
                            elif m.targets[0].id == "db_table":
                                db_table = literal(m.value)
                            elif m.targets[0].id == "verbose_name":
                                verbose = literal(m.value)
                elif isinstance(item, ast.ClassDef) and any("Choices" in ast.unparse(bb) for bb in item.bases):
                    members, values_by_member = [], {}
                    for m in item.body:
                        if isinstance(m, ast.Assign) and isinstance(m.targets[0], ast.Name):
                            v = literal(m.value)
                            if isinstance(v, tuple) and len(v) >= 2:
                                members.append((v[0], v[1]))
                                values_by_member[f"{item.name}.{m.targets[0].id}"] = v[0]
                            elif v is not None:
                                label = m.targets[0].id.replace("_", " ").title()
                                members.append((v, label))
                                values_by_member[f"{item.name}.{m.targets[0].id}"] = v
                    class_consts[f"{item.name}.choices"] = members
                    class_consts.update({k: ("__member__", val) for k, val in values_by_member.items()})
                elif isinstance(item, ast.Assign) and len(item.targets) == 1 and isinstance(item.targets[0], ast.Name):
                    v = literal(item.value)
                    if v is not None and not isinstance(item.value, ast.Call):
                        class_consts[item.targets[0].id] = v
            if abstract:
                continue
            table_name = db_table or f"{app}_{node.name.lower()}"
            cols, has_pk = [], False
            for item in node.body:
                if not (isinstance(item, ast.Assign) and len(item.targets) == 1 and isinstance(item.targets[0], ast.Name)
                        and isinstance(item.value, ast.Call)):
                    continue
                call = item.value
                ftype = call.func.attr if isinstance(call.func, ast.Attribute) else getattr(call.func, "id", "")
                if not ftype.endswith("Field") and ftype not in ("ForeignKey", "OneToOneField", "ManyToManyField"):
                    continue
                fname = item.targets[0].id
                col = {"name": fname, "type": DJANGO_TYPES.get(ftype, ftype), "declared_type": ftype,
                       "nullable": literal(kw(call, "null")) is True}
                mark_personal(col, node.name, None, "boolean" if ftype in ("BooleanField", "NullBooleanField") else "")
                if ftype == "GenericIPAddressField" and not col["personal"]:
                    col.update(personal=True, personal_category="online identifier", personal_reason="IP address field")
                if literal(kw(call, "primary_key")) is True or ftype.endswith("AutoField"):
                    col["key"], has_pk = "PK", True
                elif literal(kw(call, "unique")) is True:
                    col["key"] = "unique"
                if ftype == "EmailField" and not col["personal"]:
                    col.update(personal=True, personal_category="contact", personal_reason="EmailField")
                ml = literal(kw(call, "max_length"))
                if ml:
                    col["max_length"] = ml
                for k in ("max_digits", "decimal_places"):
                    v = literal(kw(call, k))
                    if v is not None:
                        col[k] = v
                d = kw(call, "default")
                if d is not None:
                    src_d = ast.unparse(d)
                    member = class_consts.get(src_d)
                    if isinstance(member, tuple) and member[:1] == ("__member__",):
                        col["default"] = str(member[1])
                    elif isinstance(d, ast.Constant):
                        col["default"] = str(d.value)
                    else:
                        col["default"] = src_d
                ch = kw(call, "choices")
                if ch is not None:
                    cv = class_consts.get(ast.unparse(ch)) if isinstance(ch, ast.Attribute) else literal(ch)
                    if isinstance(cv, str):
                        cv = class_consts.get(cv)
                    if isinstance(cv, (list, tuple)):
                        try:
                            col["allowed_values"] = [f"{a} ({b})" if b and str(b) != str(a) else str(a) for a, b in cv]
                        except (TypeError, ValueError):
                            pass
                    elif isinstance(ch, ast.Attribute) and ch.attr == "choices":
                        col["allowed_values_from"] = ast.unparse(ch.value)
                ht = literal(kw(call, "help_text"))
                vn = literal(kw(call, "verbose_name")) or (literal(call.args[0]) if call.args and ftype not in
                                                           ("ForeignKey", "OneToOneField", "ManyToManyField") else None)
                if isinstance(ht, str) and ht:
                    col["description"] = ht
                elif isinstance(vn, str) and vn:
                    col["description"] = vn[0].upper() + vn[1:]
                if literal(kw(call, "blank")) is True:
                    col["blank_allowed"] = True
                if ftype in ("ForeignKey", "OneToOneField", "ManyToManyField"):
                    target = literal(call.args[0]) if call.args else literal(kw(call, "to"))
                    target = str(target or "")
                    od = kw(call, "on_delete")
                    col["target_model"] = target
                    if od is not None:
                        col["on_delete"] = ast.unparse(od).replace("models.", "")
                    if ftype != "ManyToManyField":
                        col["name"] = fname + "_id"
                        col["field"] = fname
                        if ftype == "OneToOneField":
                            col["key"] = "unique"
                cols.append(col)
            if not has_pk:
                cols.insert(0, {"name": "id", "type": "integer", "declared_type": "BigAutoField (implicit)",
                                "nullable": False, "key": "PK", "personal": False,
                                "description": "Primary key added automatically by Django"})
            t = {"name": table_name, "model": f"{app}.{node.name}", "source": f.relative_to(path).as_posix() if path.is_dir() else f.name,
                 "kind": "django", "columns": cols}
            ds = ast.get_docstring(node)
            if ds:
                t["description"] = ds.strip().splitlines()[0]
            elif verbose:
                t["description"] = str(verbose)
            tables.append(t)
            by_class[node.name] = table_name
            by_class[f"{app}.{node.name}"] = table_name
    # resolve FK targets now that every model is known
    for t in tables:
        for c in t["columns"]:
            tgt = c.get("target_model")
            if not tgt:
                continue
            if tgt in ("self",):
                tgt_table = t["name"]
            elif tgt in ("User", "auth.User", "settings.AUTH_USER_MODEL", "AUTH_USER_MODEL", "get_user_model()"):
                tgt_table = "auth_user"
            else:
                tgt_table = by_class.get(tgt) or by_class.get(tgt.split(".")[-1]) or tgt.lower().replace(".", "_")
            if c["declared_type"] == "ManyToManyField":
                rels.append({"from_table": t["name"], "from_column": c["name"], "to_table": tgt_table, "to_column": "id",
                             "kind": "declared", "cardinality": "many-to-many"})
                c["references"] = f"{tgt_table} (many-to-many)"
            else:
                c["references"] = f"{tgt_table}.id"
                rels.append({"from_table": t["name"], "from_column": c["name"], "to_table": tgt_table, "to_column": "id",
                             "kind": "declared", "cardinality": "one-to-one" if c["declared_type"] == "OneToOneField" else "many-to-one"})
    return tables, rels


# ------------------------------------------------------------------ inference
def singular(s: str) -> str:
    s = s.lower()
    if s.endswith("ies"):
        return s[:-3] + "y"
    if s.endswith("ses") or s.endswith("xes"):
        return s[:-2]
    if s.endswith("s") and not s.endswith("ss"):
        return s[:-1]
    return s


def check_declared(declared, values):
    """For declared links where both sides have data, measure how many values have a match."""
    for r in declared:
        src = values.get(r["from_table"], {}).get(r["from_column"])
        tgt = values.get(r["to_table"], {}).get(r["to_column"])
        if src and tgt:
            hit = sum(1 for x in src if x in tgt)
            r["match_pct"] = round(100 * hit / len(src), 1)
            if hit < len(src):
                r["orphans"] = len(src) - hit
                r["orphan_examples"] = sorted(x for x in src if x not in tgt)[:5]


def infer_relationships(tables, values, declared):
    have = {(r["from_table"], r["from_column"]) for r in declared}
    keys = {}
    for t in tables:
        n = t.get("row_count") or 0
        for c in t["columns"]:
            v = values.get(t["name"], {}).get(c["name"])
            id_like = re.search(r"(?i)(^|_)(id|code|sku|key|ref|number|no|email|uuid|slug)$", c["name"])
            if v and n and id_like and len(v) == min(n, t.get("sampled_rows", n)) and c.get("missing_pct", 0) == 0:
                keys.setdefault(t["name"], []).append(c["name"])
                if not c.get("key"):
                    c["key"] = "unique (observed)"
    out = []
    for t in tables:
        for c in t["columns"]:
            if (t["name"], c["name"]) in have:
                continue
            src = values.get(t["name"], {}).get(c["name"])
            if not src:
                continue
            for t2 in tables:
                if t2 is t:
                    continue
                for k in keys.get(t2["name"], []):
                    nm, kn, tn = c["name"].lower(), k.lower(), singular(t2["name"])
                    name_match = (nm == kn and kn != "id") or nm in (f"{tn}_{kn}", f"{tn}{kn}", f"{tn}_id") and kn in ("id", f"{tn}_id")
                    if not name_match and not (nm.endswith("_id") and nm == kn):
                        continue
                    if c.get("key") == "PK" or (c.get("key") and nm == kn and t["name"] < t2["name"] and kn in [x.lower() for x in keys.get(t["name"], [])]):
                        continue
                    target = values[t2["name"]][k]
                    hit = sum(1 for x in src if x in target)
                    pct = round(100 * hit / len(src), 1)
                    if pct >= 90:
                        rel = {"from_table": t["name"], "from_column": c["name"], "to_table": t2["name"], "to_column": k,
                               "kind": "inferred", "match_pct": pct, "cardinality": "many-to-one"}
                        if pct < 100:
                            rel["orphans"] = len(src) - hit
                            rel["orphan_examples"] = sorted(x for x in src if x not in target)[:5]
                        out.append(rel)
                        c["references"] = f"{t2['name']}.{k} (inferred, {pct}% match)"
    return out


# ------------------------------------------------------------------ merge Django + SQLite
def merge_django_data(dj_tables, sq_tables, show_personal=False):
    by = {t["name"]: t for t in sq_tables}
    used = set()
    for t in dj_tables:
        st = by.get(t["name"])
        if not st:
            t["data"] = "no matching table in the database"
            continue
        used.add(st["name"])
        t["row_count"] = st["row_count"]
        scol = {c["name"]: c for c in st["columns"]}
        for c in t["columns"]:
            s = scol.get(c["name"])
            if not s:
                c["notes"] = "column not found in database (migration not applied?)"
                continue
            for k in ("missing_pct", "range", "distinct"):
                if k in s:
                    c[k] = s[k]
            if s.get("personal") and not c.get("personal"):   # the data shows what the name didn't (phones in 'contact')
                c.update(personal=True, personal_category=s.get("personal_category"),
                         personal_reason=s.get("personal_reason"))
            if s.get("quality"):
                c["quality"] = s["quality"]
            if c.get("personal") and not show_personal:
                if s.get("distinct") is not None or s.get("examples"):
                    c["notes"] = f"Values hidden: personal data ({s.get('distinct', '?')} distinct)"
                continue
            if "examples" in s:
                c["examples"] = s["examples"]
            if "allowed_values" not in c and "allowed_values" in s:
                c["observed_values"] = s["allowed_values"]
    return [t for t in sq_tables if t["name"] not in used]


# ------------------------------------------------------------------ descriptions
def apply_descriptions(tables, path: Path | None):
    if not path or not path.exists():
        return 0
    data = json.loads(path.read_text(encoding="utf-8"))
    n = 0
    for t in tables:
        td = data.get("tables", {}).get(t["name"]) or {}
        for target, d in [(t, td.get("description"))] + [(c, (td.get("columns") or {}).get(c["name"])) for c in t["columns"]]:
            if not d:
                continue
            if isinstance(d, dict):
                text, draft = d.get("text", ""), bool(d.get("draft"))
            else:
                text, draft = str(d), False
            if text:
                target["description"] = text
                target["description_draft"] = draft
                n += 1
    return n


def template(tables):
    return {"_help": "Fill in descriptions, then rerun with --descriptions this_file.json. "
                     "A value can be text, or {\"text\": \"...\", \"draft\": true} to mark it as not yet reviewed.",
            "tables": {t["name"]: {"description": t.get("description", ""),
                                   "columns": {c["name"]: c.get("description", "") for c in t["columns"]}}
                       for t in tables}}


# ------------------------------------------------------------------ output
def gh_anchor(s: str) -> str:
    """The anchor GitHub gives a heading: lower case, spaces to hyphens, punctuation other than - and _ dropped."""
    return re.sub(r"[^\w\- ]", "", s.lower()).replace(" ", "-")


def m_ident(s):
    return re.sub(r"\W", "_", s).upper() or "T"


def diagram_mode(tables, mode):
    if mode != "auto":
        return mode
    return "full" if len(tables) <= 10 and sum(len(t["columns"]) for t in tables) <= 120 else "keys"


def mermaid(tables, rels, mode="full"):
    """Mermaid ER diagram. Solid lines are declared links, dotted lines inferred ones; a nullable foreign key is
    drawn as optional (zero or one parent). Personal-data fields carry a "PII" comment."""
    def ty(c):
        return re.sub(r"\W+", "_", (c.get("type") or "text").split(" ")[0]) or "text"
    lines = ["erDiagram"]
    fk_cols = {(r["from_table"], r["from_column"]) for r in rels}
    for t in tables:
        lines.append(f"    {m_ident(t['name'])} {{")
        shown = 0
        for c in t["columns"]:
            key = c.get("key") or ""
            tags = []
            if key.startswith("PK"):
                tags.append("PK")
            if (t["name"], c["name"]) in fk_cols:
                tags.append("FK")
            if key.startswith("unique") and "PK" not in tags:
                tags.append("UK")
            if mode == "keys" and not tags:
                continue
            if shown >= 25:
                continue
            shown += 1
            comment = f' "PII: {c.get("personal_category", "personal")}"' if c.get("personal") else ""
            lines.append(f"        {ty(c)} {re.sub(r'[^A-Za-z0-9_]', '_', c['name'])}"
                         f"{' ' + ', '.join(tags) if tags else ''}{comment}")
        hidden = len(t["columns"]) - shown
        if hidden:
            lines.append(f'        etc more_fields "{hidden} more, listed in the table"')   # a name can't start with a digit
        lines.append("    }")
    names = {t["name"] for t in tables}
    cols = {(t["name"], c["name"]): c for t in tables for c in t["columns"]}
    for r in rels:
        if r["to_table"] not in names:
            continue
        line = ".." if r["kind"] == "inferred" else "--"
        nullable = (cols.get((r["from_table"], r["from_column"])) or {}).get("nullable")
        parent = "o|" if nullable else "||"
        card = {"one-to-one": f"|o{line}{parent}", "many-to-many": f"}}o{line}o{{"}.get(
            r.get("cardinality"), f"}}o{line}{parent}")
        label = r["from_column"] + (" (inferred)" if r["kind"] == "inferred" else "") + \
            (f", {r['orphans']} broken" if r.get("orphans") else "")
        lines.append(f'    {m_ident(r["from_table"])} {card} {m_ident(r["to_table"])} : "{label}"')
    return "\n".join(lines)


def col_rows(c):
    det = []
    if c.get("references"):
        det.append(f"References {c['references']}")
    if c.get("allowed_values"):
        det.append("Values: " + ", ".join(map(str, c["allowed_values"][:15])))
    elif c.get("observed_values"):
        det.append("Seen: " + ", ".join(map(str, c["observed_values"][:15])))
    if c.get("range") and c["range"][0] is not None:
        det.append(f"Range: {pf.fmt_num(c['range'][0]) if isinstance(c['range'][0], (int, float)) else c['range'][0]} to "
                   f"{pf.fmt_num(c['range'][1]) if isinstance(c['range'][1], (int, float)) else c['range'][1]}")
    if c.get("max_length"):
        det.append(f"Max length {c['max_length']}")
    if c.get("max_digits"):
        det.append(f"{c['max_digits']} digits, {c.get('decimal_places', 0)} decimals")
    if c.get("default") is not None:
        det.append(f"Default {c['default']}")
    if c.get("on_delete"):
        det.append(f"On delete: {c['on_delete']}")
    if c.get("format") and c.get("type") == "date":
        det.append(f"Format {c['format']}")
    if c.get("examples") and not c.get("allowed_values") and not c.get("observed_values"):
        det.append("e.g. " + ", ".join(map(str, c["examples"])))
    if c.get("personal"):
        det.append(f"Personal data: {c.get('personal_category', '')}")
    if c.get("notes"):
        det.append(c["notes"])
    return det


CRYPTIC = re.compile(r"(?i)^(flag|code|type|misc|data|value|val|tmp|temp|field|col|ref|extra|other|info|stat|amt|qty_?\d|"
                     r"x|y|z|f\d*|c\d*)\d*$|\d$")


def summarise(doc):
    """Counts and lists shared by the Markdown and HTML outputs and the JSON summary."""
    tables, rels = doc["tables"], doc["relationships"]
    fields = [(t, c) for t in tables for c in t["columns"]]
    described = sum(1 for _, c in fields if c.get("description") and not c.get("description_draft"))
    drafts = sum(1 for _, c in fields if c.get("description") and c.get("description_draft"))
    incoming = {}
    for r in rels:
        incoming.setdefault(r["to_table"], []).append(f"{r['from_table']}.{r['from_column']}")
    quality = []
    for r in rels:
        if r.get("orphans"):
            quality.append(f"`{r['from_table']}.{r['from_column']}`: {r['orphans']} value(s) point at rows that don't exist in "
                           f"`{r['to_table']}` (e.g. {', '.join(map(str, r.get('orphan_examples', [])[:3]))}).")
    for t, c in fields:
        if c.get("quality"):
            quality.append(f"`{t['name']}.{c['name']}`: {c['quality']}.")
        if c.get("notes", "").startswith("column not found"):
            quality.append(f"`{t['name']}.{c['name']}`: in the models but not in the database (migration not applied?).")
    for t in tables:
        if t.get("data") == "no matching table in the database":
            quality.append(f"`{t['name']}`: model has no table in the database (migration not applied?).")
    inferred = [r for r in rels if r["kind"] == "inferred"]
    questions = [f"{t['name']}.{c['name']}" for t, c in fields if not c.get("description") and CRYPTIC.search(c["name"])
                 and not (c.get("key") or "").startswith("PK")]
    return {"tables": len(tables), "fields": len(fields), "relationships": len(rels), "inferred": len(inferred),
            "broken": sum(1 for r in rels if r.get("orphans")),
            "personal": [(t["name"], c) for t, c in fields if c.get("personal")],
            "described": described, "drafts": drafts,
            "documented_pct": round(100 * described / len(fields)) if fields else 0,
            "incoming": incoming, "quality": quality, "questions": questions, "inferred_rels": inferred}


def write_outputs(doc, out: Path, diagram="auto"):
    out.mkdir(parents=True, exist_ok=True)
    s = summarise(doc)
    mode = diagram_mode(doc["tables"], diagram)
    er = mermaid(doc["tables"], doc["relationships"], mode) if doc["relationships"] and mode != "none" else ""
    doc["summary"] = {k: v for k, v in s.items() if k in ("tables", "fields", "relationships", "inferred", "broken",
                                                            "described", "drafts", "documented_pct")}
    (out / "data_dictionary.json").write_text(json.dumps(doc, indent=2, default=str), encoding="utf-8")
    if er:
        (out / "er_diagram.mmd").write_text(er + "\n", encoding="utf-8")

    glance = (f"{s['tables']} tables · {s['fields']} fields · {s['relationships']} relationships"
              + (f" ({s['inferred']} inferred)" if s["inferred"] else "")
              + f" · {s['broken']} broken link(s) · {len(s['personal'])} personal-data field(s) · "
              f"{s['documented_pct']}% of fields described" + (f" (+{s['drafts']} drafts)" if s["drafts"] else ""))
    md = [f"# {doc['title']}", "", f"Generated {doc['generated']} from: {', '.join(doc['sources'])}", "",
          f"**{glance}**", "", "## Contents", ""]
    md += [f"- [{t['name']}](#{gh_anchor(t['name'])})" + (f": {desc_md(t)}" if t.get("description") else "")
           for t in doc["tables"]]
    for title in (["Relationships"] if doc["relationships"] else []) + (["Data quality"] if s["quality"] else []) + \
            (["Personal data"] if s["personal"] else []) + (["Open questions"] if s["questions"] or s["inferred"] else []):
        md.append(f"- [{title}](#{gh_anchor(title)})")
    md += ["", "| Table | Rows | Fields | Description |", "|---|---|---|---|"]
    for t in doc["tables"]:
        rc = f"{t['row_count']:,}" if isinstance(t.get("row_count"), int) else "–"
        md.append(f"| [{t['name']}](#{gh_anchor(t['name'])}) | {rc} | {len(t['columns'])} | {desc_md(t)} |")
    if doc["relationships"]:
        md += ["", "## Relationships", ""]
        if er:
            md += ["```mermaid", er, "```", "",
                   "Solid lines are declared foreign keys, dotted lines are inferred from the data. "
                   + ("Only key fields are drawn; see each table for the rest. " if mode == "keys" else "")
                   + "Fields marked PII hold personal data.", ""]
        for r in doc["relationships"]:
            md.append(f"- `{r['from_table']}.{r['from_column']}` → `{r['to_table']}.{r['to_column']}` "
                      f"({r.get('cardinality', 'many-to-one')}, {r['kind']}"
                      + (f", {r['match_pct']}% of values match" if "match_pct" in r else "")
                      + (f", {r['orphans']} value(s) with no match, e.g. {', '.join(map(str, r.get('orphan_examples', [])[:3]))}" if r.get("orphans") else "") + ")")
    if s["quality"]:
        md += ["", "## Data quality", ""] + [f"- {q}" for q in s["quality"]]
    if s["personal"]:
        md += ["", "## Personal data", "",
               "Values of these fields are kept out of this document" + (" (shown, because it was run with --show-personal)."
                                                                         if doc.get("show_personal") else "."), "",
               "| Field | Category | Why it was flagged | Handling |", "|---|---|---|---|"]
        md += [f"| `{tn}.{c['name']}` | {c.get('personal_category', '')} | {c.get('personal_reason', '')} | "
               f"{PII_HANDLING.get(c.get('personal_category', ''), '')} |" for tn, c in s["personal"]]
        md += ["", "Flagged from field names and value patterns; review the list. Not legal advice."]
    if s["questions"] or s["inferred_rels"]:
        md += ["", "## Open questions", ""]
        md += [f"- Is `{r['from_table']}.{r['from_column']}` really a link to `{r['to_table']}.{r['to_column']}`? "
               f"(inferred from names and a {r['match_pct']}% value match)" for r in s["inferred_rels"]]
        md += [f"- What does `{q}` mean? The name doesn't say." for q in s["questions"]]
    for t in doc["tables"]:
        md += ["", f"## {t['name']}", ""]
        meta = [f"Source: `{t['source']}`"]
        if t.get("model"):
            meta.append(f"Model: `{t['model']}`")
        if isinstance(t.get("row_count"), int):
            meta.append(f"Rows: {t['row_count']:,}" + (f" (profiled {t['sampled_rows']:,})" if t.get("sampled_rows", t["row_count"]) < t["row_count"] else ""))
        pk = [c["name"] for c in t["columns"] if (c.get("key") or "").startswith("PK")]
        if pk:
            meta.append("Primary key: " + ", ".join(f"`{x}`" for x in pk))
        md += [" · ".join(meta), ""]
        if s["incoming"].get(t["name"]):
            md += ["Referenced by: " + ", ".join(f"`{x}`" for x in s["incoming"][t["name"]]), ""]
        if t.get("description"):
            md += [desc_md(t), ""]
        md += ["| Field | Type | Key | Nullable | Missing | Description | Details |", "|---|---|---|---|---|---|---|"]
        for c in t["columns"]:
            if c.get("references") and not c.get("key"):
                c["key"] = "FK"
            miss = f"{c['missing_pct']}%" if "missing_pct" in c else "–"
            flag = " 🔒" if c.get("personal") else ""
            md.append(f"| `{c['name']}`{flag} | {c.get('type', '')} | {c.get('key', '')} | {'yes' if c.get('nullable') else 'no'} | "
                      f"{miss} | {desc_md(c)} | {'; '.join(col_rows(c)).replace('|', '/')} |")
    md += ["", "---", "🔒 = personal data; values are hidden unless run with --show-personal. Descriptions marked *(draft)* have not been reviewed.",
           "Types, ranges and missing rates are computed from the data; descriptions come from the source code "
           "or the descriptions file."]
    (out / "data_dictionary.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    write_html(doc, out, s, er, mode)
    (out / "descriptions_template.json").write_text(json.dumps(template(doc["tables"]), indent=2), encoding="utf-8")
    return s


def desc_md(o):
    d = o.get("description") or ""
    return (d + " *(draft)*") if d and o.get("description_draft") else d


def write_html(doc, out: Path, s, er, mode):
    e = html.escape
    css = ("body{font-family:system-ui,Segoe UI,Arial,sans-serif;max-width:1100px;margin:32px auto;padding:0 16px;color:#111827;"
           "line-height:1.5}h1{font-size:26px;margin-bottom:4px}"
           "h2{font-size:19px;margin-top:36px;border-bottom:1px solid #e5e7eb;padding-bottom:6px}"
           ".meta{color:#6b7280;font-size:13px}table{border-collapse:collapse;width:100%;font-size:13px;margin:8px 0}"
           "th{background:#f9fafb;text-align:left}td,th{border:1px solid #e5e7eb;padding:6px 8px;vertical-align:top}"
           "code{background:#f3f4f6;padding:1px 4px;border-radius:4px}.draft{color:#b45309;font-style:italic}"
           ".pii{color:#b91c1c}.key{font-weight:600}.cards{display:flex;gap:10px;flex-wrap:wrap;margin:16px 0}"
           ".card{border:1px solid #e5e7eb;border-radius:8px;padding:8px 14px;min-width:110px}.card b{display:block;font-size:20px}"
           ".warn{color:#b45309}.bad{color:#b91c1c}.er{overflow-x:auto;border:1px solid #e5e7eb;border-radius:8px;padding:8px}"
           "@media print{.er{break-inside:avoid}table{break-inside:auto}tr{break-inside:avoid}}")
    h = [f"<!doctype html><html><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
         f"<title>{e(doc['title'])}</title><style>{css}</style></head><body>",
         f"<h1>{e(doc['title'])}</h1><div class='meta'>Generated {e(doc['generated'])} from {e(', '.join(doc['sources']))}</div>",
         "<div class='cards'>"
         f"<div class='card'><b>{s['tables']}</b>tables</div><div class='card'><b>{s['fields']}</b>fields</div>"
         f"<div class='card'><b>{s['relationships']}</b>relationships</div>"
         f"<div class='card{' bad' if s['broken'] else ''}'><b>{s['broken']}</b>broken links</div>"
         f"<div class='card'><b>{len(s['personal'])}</b>personal-data fields</div>"
         f"<div class='card'><b>{s['documented_pct']}%</b>described</div></div>",
         "<table><tr><th>Table</th><th>Rows</th><th>Fields</th><th>Description</th></tr>"]
    for t in doc["tables"]:
        rc = f"{t['row_count']:,}" if isinstance(t.get("row_count"), int) else "–"
        h.append(f"<tr><td><a href='#t-{e(t['name'])}'>{e(t['name'])}</a></td><td>{rc}</td><td>{len(t['columns'])}</td>"
                 f"<td>{desc_html(t)}</td></tr>")
    h.append("</table>")
    if doc["relationships"]:
        h.append("<h2>Relationships</h2>")
        if er:
            h.append("<div class='er'><pre class='mermaid'>" + e(er) + "</pre></div><div class='meta'>Solid lines: declared "
                     "foreign keys. Dotted: inferred from the data."
                     + (" Only key fields are drawn." if mode == "keys" else "") + " The diagram needs an internet connection "
                     "to draw; the same source is in er_diagram.mmd.</div>")
        h.append("<ul>")
        for r in doc["relationships"]:
            h.append(f"<li><code>{e(r['from_table'])}.{e(r['from_column'])}</code> → <code>{e(r['to_table'])}.{e(r['to_column'])}</code> "
                     f"<span class='meta'>{e(r.get('cardinality', 'many-to-one'))}, {e(r['kind'])}"
                     + (f", {r['match_pct']}% match" if "match_pct" in r else "") + "</span>"
                     + (f" <span class='bad'>{r['orphans']} broken (e.g. {e(', '.join(map(str, r.get('orphan_examples', [])[:3])))})</span>"
                        if r.get("orphans") else "") + "</li>")
        h.append("</ul>")
        if er:
            h.append("<script type='module'>import mermaid from 'https://cdn.jsdelivr.net/npm/mermaid@11/dist/mermaid.esm.min.mjs';"
                     "mermaid.initialize({startOnLoad:true,er:{useMaxWidth:false}});</script>")
    code_md = re.compile(r"`([^`]+)`")
    if s["quality"]:
        as_code = lambda q: code_md.sub(lambda m: "<code>" + m.group(1) + "</code>", e(q))  # noqa: E731
        h += ["<h2>Data quality</h2><ul>"] + ["<li>" + as_code(q) + "</li>" for q in s["quality"]] + ["</ul>"]
    if s["personal"]:
        h.append("<h2>Personal data</h2><table><tr><th>Field</th><th>Category</th><th>Why it was flagged</th><th>Handling</th></tr>")
        h += [f"<tr><td><code>{e(tn)}.{e(c['name'])}</code></td><td>{e(c.get('personal_category', ''))}</td>"
              f"<td>{e(c.get('personal_reason', ''))}</td><td>{e(PII_HANDLING.get(c.get('personal_category', ''), ''))}</td></tr>"
              for tn, c in s["personal"]]
        h.append("</table><div class='meta'>Flagged from field names and value patterns; review the list. Not legal advice.</div>")
    if s["questions"] or s["inferred_rels"]:
        h.append("<h2>Open questions</h2><ul>")
        h += [f"<li>Is <code>{e(r['from_table'])}.{e(r['from_column'])}</code> really a link to <code>{e(r['to_table'])}."
              f"{e(r['to_column'])}</code>? <span class='meta'>(inferred, {r['match_pct']}% match)</span></li>" for r in s["inferred_rels"]]
        h += [f"<li>What does <code>{e(q)}</code> mean?</li>" for q in s["questions"]]
        h.append("</ul>")
    for t in doc["tables"]:
        pk = [c["name"] for c in t["columns"] if (c.get("key") or "").startswith("PK")]
        h.append(f"<h2 id='t-{e(t['name'])}'>{e(t['name'])}</h2><div class='meta'>Source <code>{e(t['source'])}</code>"
                 + (f" · model <code>{e(t['model'])}</code>" if t.get("model") else "")
                 + (f" · {t['row_count']:,} rows" if isinstance(t.get("row_count"), int) else "")
                 + (f" · primary key <code>{e(', '.join(pk))}</code>" if pk else "") + "</div>")
        if s["incoming"].get(t["name"]):
            h.append("<div class='meta'>Referenced by " + ", ".join(f"<code>{e(x)}</code>" for x in s["incoming"][t["name"]]) + "</div>")
        if t.get("description"):
            h.append(f"<p>{desc_html(t)}</p>")
        h.append("<table><tr><th>Field</th><th>Type</th><th>Key</th><th>Nullable</th><th>Missing</th><th>Description</th><th>Details</th></tr>")
        for c in t["columns"]:
            lock = ' <span class="pii" title="personal data">🔒</span>' if c.get("personal") else ""
            h.append(f"<tr><td><code>{e(c['name'])}</code>{lock}</td>"
                     f"<td>{e(str(c.get('type', '')))}</td><td class='key'>{e(str(c.get('key', '')))}</td>"
                     f"<td>{'yes' if c.get('nullable') else 'no'}</td><td>{e(str(c['missing_pct']) + '%') if 'missing_pct' in c else '–'}</td>"
                     f"<td>{desc_html(c)}</td><td>{e('; '.join(col_rows(c)))}</td></tr>")
        h.append("</table>")
    h.append("<p class='meta'>🔒 personal data (values hidden). <span class='draft'>Italic</span> descriptions are drafts. "
             "Generated by the data-dictionary skill.</p></body></html>")
    (out / "data_dictionary.html").write_text("".join(h), encoding="utf-8")


def desc_html(o):
    d = o.get("description") or ""
    return f"<span class='draft'>{html.escape(d)} (draft)</span>" if d and o.get("description_draft") else html.escape(d)


# ------------------------------------------------------------------ main
def classify(p: Path):
    if p.is_file():
        if p.suffix.lower() == ".csv":
            return "csv"
        if p.suffix.lower() in (".sqlite", ".sqlite3", ".db"):
            return "sqlite"
        if p.name.endswith(".py"):
            return "django"
    elif p.is_dir():
        if any(p.rglob("models.py")) or (p / "manage.py").exists():
            return "django"
        if any(p.glob("*.csv")):
            return "csvdir"
    return None


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Write a data dictionary")
    ap.add_argument("sources", nargs="+")
    ap.add_argument("--out", default="data-dictionary")
    ap.add_argument("--title", default=None)
    ap.add_argument("--descriptions", default=None)
    ap.add_argument("--show-personal", action="store_true", help="show real example values for personal-data fields")
    ap.add_argument("--day-first", action="store_true")
    ap.add_argument("--diagram", choices=["auto", "full", "keys", "none"], default="auto",
                    help="ER diagram: every field, key fields only (big schemas), or none. auto picks by size")
    a = ap.parse_args(argv)

    csv_tables, csv_values, sq_tables, sq_values, sq_rels, dj_tables, dj_rels, srcs, errors = [], {}, [], {}, [], [], [], [], []
    for s in a.sources:
        p = Path(s)
        kind = classify(p)
        if kind is None:
            errors.append(f"Don't know how to read {s}")
            continue
        srcs.append(p.name)
        if kind in ("csv", "csvdir"):
            for f in ([p] if kind == "csv" else sorted(p.glob("*.csv"))):
                t, v = load_csv(f, a.show_personal, a.day_first)
                if t:
                    csv_tables.append(t)
                    csv_values[t["name"]] = v
                else:
                    errors.append(f"{f.name} is empty")
        elif kind == "sqlite":
            try:
                t, v, r = load_sqlite(p, a.show_personal, a.day_first)
            except sqlite3.DatabaseError as ex:
                errors.append(f"{p.name}: {ex}")
                continue
            sq_tables += t
            sq_values.update(v)
            sq_rels += r
        else:
            t, r = load_django(p)
            dj_tables += t
            dj_rels += r
    if not (csv_tables or sq_tables or dj_tables):
        print(json.dumps({"ok": False, "errors": errors or ["nothing to document"]}, indent=2))
        return 1

    rels = list(sq_rels) + list(dj_rels)
    extra_sq = sq_tables
    if dj_tables and sq_tables:
        extra_sq = merge_django_data(dj_tables, sq_tables, a.show_personal)
        extra_sq = [t for t in extra_sq if not t["name"].startswith(("django_", "auth_", "sqlite_"))] if dj_tables else extra_sq
        rels = list(dj_rels)
    tables = dj_tables + extra_sq + csv_tables
    values = {**csv_values, **sq_values}
    check_declared(rels, values)
    rels += infer_relationships([t for t in tables if t["kind"] in ("csv", "sqlite")], values, rels)

    n_desc = apply_descriptions(tables, Path(a.descriptions) if a.descriptions else None)
    title = a.title or ("Data dictionary: " + ", ".join(srcs))
    doc = {"title": title, "generated": date.today().isoformat(), "sources": srcs, "tables": tables,
           "relationships": rels, "show_personal": a.show_personal}
    out = Path(a.out)
    s = write_outputs(doc, out, a.diagram)
    missing_desc = sum(1 for t in tables for c in t["columns"] if not c.get("description"))
    print(json.dumps({
        "ok": True, "out": str(out), "tables": [{"name": t["name"], "rows": t.get("row_count"), "fields": len(t["columns"])} for t in tables],
        "relationships": [f"{r['from_table']}.{r['from_column']} -> {r['to_table']}.{r['to_column']} ({r['kind']}"
                          + (f", {r['match_pct']}%" if "match_pct" in r else "") + ")" for r in rels],
        "personal_data_fields": [f"{t['name']}.{c['name']} ({c.get('personal_category', 'personal')})"
                                 for t in tables for c in t["columns"] if c.get("personal")],
        "data_quality": [q.replace("`", "") for q in s["quality"]][:10],
        "open_questions": len(s["questions"]) + len(s["inferred_rels"]),
        "documented_pct": s["documented_pct"],
        "broken_links": [f"{r['from_table']}.{r['from_column']}: {r['orphans']} value(s) not found in {r['to_table']}.{r['to_column']} "
                         f"(e.g. {', '.join(map(str, r.get('orphan_examples', [])[:3]))})" for r in rels if r.get("orphans")],
        "fields_without_description": missing_desc, "descriptions_applied": n_desc, "errors": errors,
    }, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):  # print UTF-8 even on a cp1252 Windows console
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
