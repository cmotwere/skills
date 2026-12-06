#!/usr/bin/env python3
"""Write a data dictionary for CSV files, a SQLite database or a Django project's models.

For each table and field: type, nullability, keys, allowed values, ranges, missing-data rates,
examples (masked for personal data) and relationships, declared or inferred from the data. Writes
data_dictionary.md (with a Mermaid ER diagram), data_dictionary.html, data_dictionary.json and a
descriptions template to fill in. Reads sources only; never modifies them.

Usage:
    python data_dictionary.py SOURCE [SOURCE ...] [--out DIR] [--title TEXT]
                              [--descriptions descriptions.json] [--show-personal] [--day-first]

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
PERSONAL_NAME_RX = re.compile(
    r"(?i)(^|_)(e?mail|phone|mobile|tel|ssn|social_security|passport|national_id|dob|birth|address|street|"
    r"postcode|zip|first_?name|last_?name|surname|full_?name|ip_?addr|salary|iban|card)($|_)")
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


# ------------------------------------------------------------------ helpers
PEOPLE_TABLE_RX = re.compile(r"(?i)(employee|customer|user|person|people|member|student|patient|staff|contact|"
                             r"client|applicant|candidate|tenant|resident|guest|author|account|profile|donor)")


def is_personal(name: str, ptype: str = "", table: str = "") -> bool:
    if PERSONAL_NAME_RX.search(name) or ptype == "email":
        return True
    return name.lower() in ("name", "display_name", "username", "user_name") and bool(PEOPLE_TABLE_RX.search(table))


def column_from_profile(prof: dict, show_personal: bool, table: str = "") -> dict:
    t = prof.get("type", "empty")
    col = {"name": prof["name"], "type": TYPE_LABEL.get(t, t), "missing_pct": prof.get("missing_pct", 0),
           "nullable": prof.get("missing", 0) > 0}
    personal = is_personal(prof["name"], t, table)
    col["personal"] = personal
    if t in ("integer", "decimal"):
        col["range"] = [prof.get("min"), prof.get("max")]
        if prof.get("percent"):
            col["format"] = "percent"
    if t == "date":
        col["range"] = [prof.get("min"), prof.get("max")]
        col["format"] = prof.get("date_format")
    if prof.get("top") and personal and not show_personal:
        col["notes"] = f"Values hidden: likely personal data ({prof.get('unique', '?')} distinct)"
    elif prof.get("top"):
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
    if prof.get("bad_count"):
        col["notes"] = ((col.get("notes", "") + "; ") if col.get("notes") else "") + \
            f"{prof['bad_count']} value(s) don't match the type"
    return col


# ------------------------------------------------------------------ CSV
def load_csv(path: Path, show_personal: bool, day_first: bool):
    try:
        prof, header, norm, parsed, *_ = pf.analyse(path, day_first)
    except SystemExit:
        return None, {}
    cols, values = [], {}
    for j, cp in enumerate(prof["column_profiles"]):
        cols.append(column_from_profile(cp, show_personal, path.stem))
        values[cp["name"]] = {norm[i][j].strip() for i in range(len(norm)) if not pf.is_missing(norm[i][j])}
        if cp.get("type") in ("integer", "decimal"):
            values[cp["name"]] = {normalise_key(v) for v in values[cp["name"]]}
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
            col = column_from_profile(prof, show_personal, t)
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
                       "nullable": literal(kw(call, "null")) is True,
                       "personal": is_personal(fname, "", node.name)}
                if literal(kw(call, "primary_key")) is True or ftype.endswith("AutoField"):
                    col["key"], has_pk = "PK", True
                elif literal(kw(call, "unique")) is True:
                    col["key"] = "unique"
                if ftype == "EmailField":
                    col["personal"] = True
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
            if c.get("personal") and not show_personal:
                if s.get("distinct") is not None or s.get("examples"):
                    c["notes"] = f"Values hidden: likely personal data ({s.get('distinct', '?')} distinct)"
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
def mermaid(tables, rels):
    def ident(s):
        return re.sub(r"\W", "_", s).upper() or "T"

    def ty(c):
        return re.sub(r"\W+", "_", (c.get("type") or "text").split(" ")[0]) or "text"
    lines = ["erDiagram"]
    fk_cols = {(r["from_table"], r["from_column"]) for r in rels}
    for t in tables:
        lines.append(f"    {ident(t['name'])} {{")
        for c in t["columns"][:25]:
            tag = " PK" if (c.get("key") or "").startswith("PK") else (" FK" if (t["name"], c["name"]) in fk_cols else
                                                                        (" UK" if (c.get("key") or "").startswith("unique") else ""))
            lines.append(f"        {ty(c)} {re.sub(r'[^A-Za-z0-9_]', '_', c['name'])}{tag}")
        if len(t["columns"]) > 25:
            lines.append(f"        more {len(t['columns']) - 25}_more_columns")
        lines.append("    }")
    names = {t["name"] for t in tables}
    for r in rels:
        if r["to_table"] not in names:
            continue
        card = {"one-to-one": "||--||", "many-to-many": "}o--o{"}.get(r.get("cardinality"), "}o--||")
        label = r["from_column"] + (" (inferred)" if r["kind"] == "inferred" else "")
        lines.append(f'    {ident(r["from_table"])} {card} {ident(r["to_table"])} : "{label}"')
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
    if c.get("notes"):
        det.append(c["notes"])
    return det


def write_outputs(doc, out: Path):
    out.mkdir(parents=True, exist_ok=True)
    (out / "data_dictionary.json").write_text(json.dumps(doc, indent=2, default=str), encoding="utf-8")
    md = [f"# {doc['title']}", "", f"Generated {doc['generated']} from: {', '.join(doc['sources'])}", ""]
    md += ["| Table | Rows | Fields | Description |", "|---|---|---|---|"]
    for t in doc["tables"]:
        rc = f"{t['row_count']:,}" if isinstance(t.get("row_count"), int) else "–"
        md.append(f"| [{t['name']}](#{re.sub(r'[^a-z0-9-]', '', t['name'].lower().replace(' ', '-'))}) | {rc} | "
                  f"{len(t['columns'])} | {desc_md(t)} |")
    if doc["relationships"]:
        md += ["", "## Relationships", "", "```mermaid", mermaid(doc["tables"], doc["relationships"]), "```", ""]
        for r in doc["relationships"]:
            md.append(f"- `{r['from_table']}.{r['from_column']}` → `{r['to_table']}.{r['to_column']}` "
                      f"({r.get('cardinality', 'many-to-one')}, {r['kind']}"
                      + (f", {r['match_pct']}% of values match" if "match_pct" in r else "")
                      + (f", {r['orphans']} value(s) with no match, e.g. {', '.join(map(str, r.get('orphan_examples', [])[:3]))}" if r.get("orphans") else "") + ")")
    for t in doc["tables"]:
        md += ["", f"## {t['name']}", ""]
        meta = [f"Source: `{t['source']}`"]
        if t.get("model"):
            meta.append(f"Model: `{t['model']}`")
        if isinstance(t.get("row_count"), int):
            meta.append(f"Rows: {t['row_count']:,}" + (f" (profiled {t['sampled_rows']:,})" if t.get("sampled_rows", t["row_count"]) < t["row_count"] else ""))
        md += [" · ".join(meta), ""]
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
    md += ["", "---", "🔒 = likely personal data; values are hidden unless run with --show-personal. Descriptions marked *(draft)* have not been reviewed.",
           "Types, ranges and missing rates are computed from the data; descriptions come from the source code "
           "or the descriptions file."]
    (out / "data_dictionary.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    write_html(doc, out)
    (out / "descriptions_template.json").write_text(json.dumps(template(doc["tables"]), indent=2), encoding="utf-8")


def desc_md(o):
    d = o.get("description") or ""
    return (d + " *(draft)*") if d and o.get("description_draft") else d


def write_html(doc, out: Path):
    e = html.escape
    css = ("body{font-family:system-ui,Segoe UI,Arial,sans-serif;max-width:1100px;margin:32px auto;padding:0 16px;color:#111827}"
           "h1{font-size:26px}h2{font-size:19px;margin-top:36px;border-bottom:1px solid #e5e7eb;padding-bottom:6px}"
           ".meta{color:#6b7280;font-size:13px}table{border-collapse:collapse;width:100%;font-size:13px;margin:8px 0}"
           "th{background:#f9fafb;text-align:left}td,th{border:1px solid #e5e7eb;padding:6px 8px;vertical-align:top}"
           "code{background:#f3f4f6;padding:1px 4px;border-radius:4px}.draft{color:#b45309;font-style:italic}"
           ".pii{color:#b91c1c}.key{font-weight:600}")
    h = [f"<!doctype html><html><head><meta charset='utf-8'><title>{e(doc['title'])}</title><style>{css}</style></head><body>",
         f"<h1>{e(doc['title'])}</h1><div class='meta'>Generated {e(doc['generated'])} from {e(', '.join(doc['sources']))}</div>",
         "<table><tr><th>Table</th><th>Rows</th><th>Fields</th><th>Description</th></tr>"]
    for t in doc["tables"]:
        rc = f"{t['row_count']:,}" if isinstance(t.get("row_count"), int) else "–"
        h.append(f"<tr><td><a href='#t-{e(t['name'])}'>{e(t['name'])}</a></td><td>{rc}</td><td>{len(t['columns'])}</td>"
                 f"<td>{desc_html(t)}</td></tr>")
    h.append("</table>")
    if doc["relationships"]:
        h.append("<h2>Relationships</h2><pre class='mermaid'>" + e(mermaid(doc["tables"], doc["relationships"])) + "</pre><ul>")
        for r in doc["relationships"]:
            h.append(f"<li><code>{e(r['from_table'])}.{e(r['from_column'])}</code> → <code>{e(r['to_table'])}.{e(r['to_column'])}</code> "
                     f"<span class='meta'>{e(r.get('cardinality', 'many-to-one'))}, {e(r['kind'])}"
                     + (f", {r['match_pct']}% match" if "match_pct" in r else "") + "</span></li>")
        h.append("</ul><script type='module'>import mermaid from 'https://cdn.jsdelivr.net/npm/mermaid@10/dist/mermaid.esm.min.mjs';"
                 "mermaid.initialize({startOnLoad:true});</script>")
    for t in doc["tables"]:
        h.append(f"<h2 id='t-{e(t['name'])}'>{e(t['name'])}</h2><div class='meta'>Source <code>{e(t['source'])}</code>"
                 + (f" · model <code>{e(t['model'])}</code>" if t.get("model") else "")
                 + (f" · {t['row_count']:,} rows" if isinstance(t.get("row_count"), int) else "") + "</div>")
        if t.get("description"):
            h.append(f"<p>{desc_html(t)}</p>")
        h.append("<table><tr><th>Field</th><th>Type</th><th>Key</th><th>Nullable</th><th>Missing</th><th>Description</th><th>Details</th></tr>")
        for c in t["columns"]:
            lock = ' <span class="pii" title="likely personal data">🔒</span>' if c.get("personal") else ""
            h.append(f"<tr><td><code>{e(c['name'])}</code>{lock}</td>"
                     f"<td>{e(str(c.get('type', '')))}</td><td class='key'>{e(str(c.get('key', '')))}</td>"
                     f"<td>{'yes' if c.get('nullable') else 'no'}</td><td>{e(str(c['missing_pct']) + '%') if 'missing_pct' in c else '–'}</td>"
                     f"<td>{desc_html(c)}</td><td>{e('; '.join(col_rows(c)))}</td></tr>")
        h.append("</table>")
    h.append("<p class='meta'>🔒 likely personal data (values hidden). <span class='draft'>Italic</span> descriptions are drafts. "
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
           "relationships": rels}
    out = Path(a.out)
    write_outputs(doc, out)
    missing_desc = sum(1 for t in tables for c in t["columns"] if not c.get("description"))
    print(json.dumps({
        "ok": True, "out": str(out), "tables": [{"name": t["name"], "rows": t.get("row_count"), "fields": len(t["columns"])} for t in tables],
        "relationships": [f"{r['from_table']}.{r['from_column']} -> {r['to_table']}.{r['to_column']} ({r['kind']}"
                          + (f", {r['match_pct']}%" if "match_pct" in r else "") + ")" for r in rels],
        "personal_data_fields": [f"{t['name']}.{c['name']}" for t in tables for c in t["columns"] if c.get("personal")],
        "broken_links": [f"{r['from_table']}.{r['from_column']}: {r['orphans']} value(s) not found in {r['to_table']}.{r['to_column']} "
                         f"(e.g. {', '.join(map(str, r.get('orphan_examples', [])[:3]))})" for r in rels if r.get("orphans")],
        "fields_without_description": missing_desc, "descriptions_applied": n_desc, "errors": errors,
    }, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):  # print UTF-8 even on a cp1252 Windows console
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
