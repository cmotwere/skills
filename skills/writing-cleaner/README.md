# writing-cleaner

**Find what makes a draft sound generic, and fix it.** It scores your writing from 0 to 100 by counting the
patterns that make text read as padded or machine-made, highlights every one, and checks the rewrite.

**Best for:** LinkedIn posts, blog posts, emails, cover letters and READMEs · anyone editing AI-assisted drafts ·
docs teams who want a style check in CI

![Example report](../../docs/images/writing-cleaner.png)

## Install

```bash
npx skills add cmotwere/skills --skill writing-cleaner
```

Or copy this folder into `~/.claude/skills/writing-cleaner/` (Claude Code), or zip it and upload it in claude.ai
under Settings → Capabilities → Skills. Needs Python 3.9 or newer; no packages to install.

Check it works on your machine: `python scripts/selftest.py` should print **28/28 checks passed**.

## Ask it

- *"Make this LinkedIn post sound less like AI."*
- *"Clean up this cover letter. Keep it formal."*
- *"Score my README and fix the worst parts."*

## What it counts

| Family | Examples |
|---|---|
| **Stock phrases** | "delve", "in today's fast-paced world", "navigate the complexities", "unlock the potential", "a testament to", "game-changer" |
| **Filler and hedges** | "it's important to note that", "in order to", "due to the fact that", "a wide range of", "Moreover," at the start of every paragraph |
| **Template sentences** | "It's not just X, it's Y", "The result? ...", "Imagine a world where", lists of three adjectives |
| **Formatting tics** | emoji bullets, bold everywhere, bullets that all start with a bold label, a dash in every sentence |
| **Chatbot lines** | "Great question!", "Certainly!", "I hope this helps", "Let me know if you have any questions" |
| **Rhythm** | every sentence the same length, the same opener again and again, mostly passive sentences |

62 phrase patterns plus the formatting and rhythm checks, each with a weight and a plain alternative. The full
list and the scoring formula are in [references/patterns.md](references/patterns.md).

## Why a score

The score is counted, not guessed. The same text always gets the same score, every point traces back to a
highlighted phrase, and you can compare a draft with its rewrite: the sample in this folder goes from **20 to 100**.

## What you get

A JSON summary, plus `report.html` (your text with every pattern highlighted, hover for why), `report.md` and
`findings.json`. Real ones: [examples/report.html](examples/report.html) · [examples/report.md](examples/report.md),
made from [the generic sample](assets/sample_generic.md) and [its rewrite](assets/sample_clean.md).

Options: `--profile technical|academic|business|marketing` relaxes rules that are normal in that kind of writing,
`--allow "Product Name"` stops a name being flagged, `--compare before.md after.md` shows what changed, and
`--fail-under 70` fails a CI job when a file scores too low. It reads pasted text, `.md`, `.txt`, `.docx` and `.html`.

## What it isn't

It doesn't detect AI and doesn't claim a rewrite will pass an AI detector. People write "delve" and
"game-changer" too; the score measures whether the writing is generic, not who wrote it. Quotes, code and URLs
are left alone.

## Folder layout

```
writing-cleaner/
├── SKILL.md        instructions the agent follows
├── README.md       this page
├── scripts/        the scorer and selftest.py
├── references/     every pattern and the rewrite rules
├── assets/         a generic sample and its rewrite
└── examples/       real reports generated from the samples
```

---

Part of [cmotwere/skills](https://github.com/cmotwere/skills). MIT licensed. Issues and suggestions welcome.
