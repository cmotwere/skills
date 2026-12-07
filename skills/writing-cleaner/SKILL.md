---
name: writing-cleaner
description: Score a draft for generic, padded or AI-sounding writing and rewrite it to read like a person wrote it. Counts 60+ patterns (stock phrases like "delve" and "in today's fast-paced world", filler, hedges, "It's not just X, it's Y", set-up questions, emoji bullets, too much bold or too many dashes, chatbot sign-offs) and checks sentence rhythm, then gives a 0-100 score, a highlighted report and a before/after comparison. Works on pasted text, .md, .txt, .docx and .html. Use when asked to make writing sound less like AI, remove AI slop, humanize or de-fluff a draft, tighten a LinkedIn post, blog post, email, cover letter or README, or check writing before publishing.
---

# Writing cleaner

The score comes from counted patterns, so it's the same every time and you can show where each point went.
You do the rewriting; the script checks it. It needs only Python 3.9+ (standard library). First time on a
machine? Run `python scripts/selftest.py`. It should print 28/28 checks passed.

## 1. Score the draft

Save pasted text to a file first (keep the person's line breaks), then:

```bash
python scripts/clean_score.py draft.md --out writing-report
```

Pick a profile when it fits: `--profile technical` (docs, READMEs: allows "robust", "leverage"),
`academic` (allows "Furthermore,", hedges), `business` or `marketing`. Use `--allow "Name"` for a product or
term the text needs, so it isn't flagged.

It prints a JSON summary: `score` (0-100, higher is cleaner), `grade`, `by_family` (where the points
went), `rhythm_notes`, `top_patterns` and `examples` with line numbers. `writing-report/report.html` shows
the text with every pattern highlighted. Hover a highlight to see why it was flagged.

## 2. Tell the person what you found

In three or four lines: the score and grade, the two or three biggest problems (by family, with one example
each from their text), and anything about rhythm. Don't paste the whole pattern list.

## 3. Rewrite

Follow `references/rewriting.md`. The short version:
- **Keep every fact, number, name and caveat**, the writer's terms and voice, and the format (a post stays a post).
- **Cut first.** Most stock openers, hedges and sign-offs can simply go.
- **Replace vague words with the plain ones** in the "try instead" column. Never invent specifics to fill the gap.
  If the draft says "a wide range of features" and you don't know which, write "many features" or ask.
- **Vary the rhythm**: split the longest sentence, let a short one land, change repeated openers.

## 4. Check the rewrite

```bash
python scripts/clean_score.py --compare draft.md rewrite.md --out writing-report
```

Show the before and after scores and what was fixed. Look at `new`: if the rewrite added patterns of its own,
fix them. Aim for 85+, but stop before the text loses its voice: a 90 that sounds like the person beats a 100
that doesn't.

Then give them the rewrite, and offer the report if they want to see the details.

## Rules

- **The patterns are signals, not crimes.** One "crucial" is fine. Explain the pattern only when it repeats or
  matters, and leave alone the ones that are right for the text (a dash that earns its place, "robust" in an
  engineering spec).
- **The score measures generic style, not authorship.** Never tell anyone a text "was written by AI" because of
  the score, and never promise a rewrite will pass an AI detector. If the person is rewriting work for a class or
  a journal, mention that their institution's rules on AI help still apply.
- **Leave quotes from other people, code, legal and safety wording exactly as they are.**

## For CI or a docs repo

`--fail-under 70` exits with code 1 when a file scores below 70, so a docs folder or a blog repo can check
every Markdown file before publishing. `references/patterns.md` lists every pattern, its weight and how the
score is worked out.
