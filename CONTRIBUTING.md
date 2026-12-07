# Contributing

Thanks for helping improve these skills. Bug reports, false positives, new checks and new skills are all
welcome.

## Reporting a problem

Open an issue with:
- the skill and what you asked the agent,
- what happened and what you expected,
- for a wrong finding: the smallest input that reproduces it (with any secrets or personal data removed).

False positives and missed cases are the most useful reports. Each one becomes a new self-test check.

## The rules every skill follows

1. **Code decides, the agent explains.** Findings, numbers and verdicts come from a script, never from the
   model's judgement. `SKILL.md` tells the agent how to run the script and how to explain its output.
2. **Python 3.9+ standard library only.** No `pip install`. A skill must work on a fresh machine.
3. **Read-only by default.** Never modify the user's files, accounts or servers without an explicit yes.
   Write outputs to a separate folder.
4. **Private by default.** Mask secrets, hide personal data, and never print either in the agent's reply.
5. **Every rule has a test.** `scripts/selftest.py` builds or loads sample input with planted problems and
   checks each one is found, and that clean input produces no findings.
6. **Honest limits.** `SKILL.md` says what the checks don't cover.

## Adding a check to an existing skill

1. Add the rule to the script.
2. Plant an example in the skill's sample input (`assets/`), or build it inside `selftest.py`.
   Assemble anything that looks like a real credential at runtime (`"AK" + "IA" + ...`) so the repo itself
   never contains a secret-shaped string.
3. Add a `check(...)` line to `selftest.py` for the new case **and** for a similar case that must not be flagged.
4. Update the check count in the skill's `SKILL.md` and `README.md`, and document the rule in `references/`.
5. If the sample output changes, regenerate the file in `examples/`.

## Adding a new skill

Copy [`templates/skill-template`](templates/skill-template) to `skills/<your-skill-name>/`, **rename
`SKILL.template.md` to `SKILL.md`** (it's named differently so installers don't list the template as a
skill), and follow the comments in each file. The template is a small working skill (it finds TODO
comments) with a passing self-test, so you can start from something that runs. A new skill needs:

- `SKILL.md` with `name` (matching the folder) and a `description` under 1,024 characters that says
  what it does **and when to use it**. The description decides when agents load the skill.
- `README.md` for people, following the same sections as the other skills.
- `scripts/` with the tool and `selftest.py`.
- `assets/` with sample input, and `examples/` with real output from it.
- `LICENSE` (MIT).

Then add a row to the table in the root `README.md`.

## Before opening a pull request

Run every self-test on the oldest supported Python if you can:

```bash
python scripts/check_skills.py   # SKILL.md front matter that installers can read
for s in skills/*/; do python "$s/scripts/selftest.py" | tail -1; done
```

Check the repo is clean with its own tool:

```bash
python skills/repo-launch-check/scripts/launch_check.py . --history --out /tmp/launch-check
```

GitHub Actions runs every self-test on Python 3.9 and 3.13 for each push and pull request.

## Style

- Plain language in reports and docs: say what's wrong, why it matters and how to fix it.
- Every finding has a severity (`critical`, `high`, `medium`, `low`), a location and a fix.
- Keep `SKILL.md` focused on what the agent must do; move long tables and how-tos to `references/`.
