# How to rewrite

The score finds the problems. Fixing them well takes judgement. These are the rules for the rewrite.

## Keep

- **Every fact, number, name, date and claim.** A rewrite that drops a caveat or changes a figure is worse than the original, however clean it reads.
- **The writer's voice and terms.** If they say "clients", don't switch to "customers". If they write in British English, keep it.
- **The format they need.** A LinkedIn post stays a LinkedIn post and an email stays an email. Keep roughly the same length unless they ask for shorter. Padding usually goes, so 10–30% shorter is normal.
- **Anything inside code blocks, quotes from other people, and legal or safety wording.** Don't touch these.

## Never

- Invent specifics to replace vague words. If the draft says "a wide range of features" and you don't know which, write "many features", or ask. Don't make up three.
- Add stories, statistics or quotes that weren't there.
- Promise the text will pass an AI detector. The score measures generic style, not authorship.

## Fix by family

**Stock phrases.** Replace them with the plain word from the "try instead" column, or cut them. Most "In today's fast-paced world" openers can go entirely: start with the second sentence.

**Filler and hedges.** Delete first, then reread. "It's important to note that prices rose" becomes "Prices rose." "In order to" becomes "to". If a hedge marks a real uncertainty, say what the uncertainty is ("in most of the cases we tested").

**Template sentences.**
- "It's not just X, it's Y" → state Y. If the contrast matters, keep it as a plain sentence: "X matters, and so does Y."
- "The result? Z." → "The result was Z," or just "Z."
- "Imagine a world where..." → describe the real situation or the reader's actual problem.
- Lists of three adjectives → keep the one that's true and specific, or replace all three with evidence.

**Chatbot openers and sign-offs.** Cut "Great question!", "Certainly!", "I hope this helps" and "Let me know if you have any questions". If the piece needs a call to action, make it specific: "Send me your three numbers and I'll suggest a first dashboard."

**Formatting tics.** Turn emoji bullets into plain bullets, or into prose if the points connect. Keep bold for at most one thing per section. Replace most dashes with commas, colons or full stops; keep one if it earns its place.

**Rhythm.** Read the draft aloud, or picture it read. Break the longest sentence in two, join two short choppy ones, and let one very short sentence land after a long one. Vary how sentences start, especially when several begin with "The" or "This".

## What good looks like

Specific beats general: "the Tuesday slump" instead of "patterns in your data". Concrete nouns and active verbs: "the person at the till knows why sales dropped" instead of "frontline insights can be leveraged". One idea per sentence, mostly.

Compare `assets/sample_generic.md` (score 20) with `assets/sample_clean.md` (score 100). The second one says the same thing, adds no facts the first didn't imply, and is shorter.

## After rewriting

Run `clean_score.py --compare original rewrite` and check three things:
1. The score went up. Aim for 85+, but don't chase 100 by flattening the voice.
2. `new` is empty: the rewrite didn't introduce patterns of its own.
3. Read both versions side by side. Did every fact survive?
