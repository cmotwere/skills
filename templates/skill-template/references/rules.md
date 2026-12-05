# Rules

Document every rule the script applies: its ID, severity, what triggers it, what doesn't, and the fix.
The agent reads this file only when it needs detail, so `SKILL.md` can stay short.

| ID | Severity | Triggers on | Fix |
|---|---|---|---|
| T01 | medium | a `# FIXME` or `# HACK` comment | fix it, or open an issue and link it |
| T02 | low | a `# TODO` comment | do it, or track it in an issue |
