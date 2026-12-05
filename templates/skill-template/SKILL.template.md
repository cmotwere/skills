---
name: your-skill-name
description: One or two sentences saying what the skill does and when to use it, in the words people use when they ask for it (e.g. "Use when asked to find TODO comments, list unfinished work, or check code before a release"). Under 1,024 characters. Rename this file to SKILL.md.
---

# Your skill name

<!-- One line on the contract: what the script decides, what the agent explains, what is never changed. -->
This skill **reads and reports. It never changes the person's files.**

The script is `scripts/check.py` (Python 3.9+ standard library only). First time on a machine? Run
`python scripts/selftest.py`, which should print N/N checks passed.

## 1. Run it

```bash
python scripts/check.py path/to/input --out path/to/report-folder
```

It prints a JSON summary and writes `report.md` and `findings.json` to `--out`.

## 2. Explain the result

<!-- Tell the agent what to lead with, in what order, and how to phrase uncertainty. -->
- Lead with the most severe findings, one plain sentence each: what, why it matters, the fix.
- Quote numbers and locations exactly from the output. Don't add findings the script didn't report.

## 3. Fix, with permission

<!-- Only if the skill offers fixes. Each change needs the person's agreement. -->

## Don'ts

- Don't modify the input.
- Don't print secrets or personal data in the reply.
- Don't claim more than the checks cover. `references/rules.md` lists what is checked.
