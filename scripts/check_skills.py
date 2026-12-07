#!/usr/bin/env python3
"""Check every skill's SKILL.md front matter the way skill installers read it.

Installers parse the block between the first two '---' lines as YAML. A plain (unquoted) value that
contains ': ' or ' #', or starts with a YAML indicator, breaks the parse and the skill is silently
skipped. This also checks that name matches the folder and the description fits the 1024-character limit.

Usage: python scripts/check_skills.py [ROOT]      exit 1 if any skill has a problem
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

INDICATORS = tuple("[]{}>|*&!%@`'\",?#")


def check_value(key: str, value: str) -> list[str]:
    v = value.strip()
    if not v:
        return [f"{key} is empty"]
    if v[0] in "\"'":
        if len(v) < 2 or v[-1] != v[0]:
            return [f"{key} starts with a quote but doesn't end with the same quote"]
        return []
    problems = []
    if ": " in v or v.endswith(":"):
        problems.append(f"{key} contains ': ' (YAML reads it as a new key). Rephrase, or quote the whole value")
    if " #" in v:
        problems.append(f"{key} contains ' #' (YAML treats the rest as a comment)")
    if v.startswith(INDICATORS) or re.match(r"[-?:](\s|$)", v):
        problems.append(f"{key} starts with '{v[0]}', which YAML treats as special. Quote the value")
    return problems


def check_skill(path: Path) -> list[str]:
    text = path.read_text(encoding="utf-8")
    m = re.match(r"---\r?\n(.*?)\r?\n---\r?\n", text, re.S)
    if not m:
        return ["no front matter between --- lines at the top"]
    fields, problems = {}, []
    for line in m.group(1).splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        km = re.match(r"([A-Za-z_][\w-]*):(?:\s(.*)|$)", line)
        if not km:
            problems.append(f"line isn't 'key: value': {line[:60]}")
            continue
        fields[km.group(1)] = km.group(2) or ""
        problems += check_value(km.group(1), km.group(2) or "")
    name, desc = fields.get("name", "").strip().strip("\"'"), fields.get("description", "").strip().strip("\"'")
    if not name:
        problems.append("name is missing")
    elif path.name == "SKILL.md" and name != path.parent.name:
        problems.append(f"name '{name}' doesn't match the folder '{path.parent.name}'")
    elif not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", name) or len(name) > 64:
        problems.append("name must be lowercase letters, digits and hyphens, at most 64 characters")
    if not desc:
        problems.append("description is missing")
    elif len(desc) > 1024:
        problems.append(f"description is {len(desc)} characters; the limit is 1024")
    return problems


def main(argv=None) -> int:
    root = Path((argv or sys.argv[1:] or ["."])[0])
    files = sorted(root.glob("skills/*/SKILL.md")) + sorted(root.glob("templates/*/SKILL.template.md"))
    bad = 0
    for f in files:
        problems = check_skill(f)
        bad += bool(problems)
        print(f"{'FAIL' if problems else 'OK  '}  {f.as_posix()}")
        for pr in problems:
            print(f"        {pr}")
    print(f"\n{len(files) - bad}/{len(files)} skill files OK.")
    return 1 if bad or not files else 0


if __name__ == "__main__":
    sys.exit(main())
