#!/usr/bin/env python3
"""Score a piece of writing for generic, padded, "AI-sounding" style, and show where the problems are.

The score (0-100, higher is cleaner) comes from counted patterns, not from guessing who wrote the text:
stock phrases ("delve", "in today's fast-paced world"), filler and hedges ("it is important to note",
"in order to"), structural tics ("It's not just X, it's Y", "The result?"), formatting tics (emoji
bullets, heavy bold) and rhythm (every sentence the same length, the same opener again and again).
It says nothing about authorship: people write like this too, and it doesn't try to beat AI detectors.

Reads .txt, .md, .docx and .html files, or text given with --text. Markdown code, URLs, link targets and
anything in double quotes (a quotation, or a phrase being discussed) are ignored. Prints a JSON summary; with --out also writes report.md, report.html and findings.json.

Usage:
    python clean_score.py FILE [--out DIR] [--profile general|business|technical|academic|marketing]
                          [--allow word,word] [--ignore RULE,RULE] [--fail-under 70]
    python clean_score.py --text "Some text to check"
    python clean_score.py --compare BEFORE AFTER [--out DIR]
"""
from __future__ import annotations

import argparse
import html
import json
import math
import re
import statistics
import sys
import zipfile
from pathlib import Path
from xml.etree import ElementTree

# ------------------------------------------------------------------ rules
# (id, family, weight 1-3, pattern, message, suggestion). Patterns are case-insensitive and match whole words.
# Families: stock (stock phrases), filler (padding and hedges), structure (sentence-level tics),
# format (formatting tics), closing (chatbot sign-offs).
W = r"\b"
RULES = [
    # --- stock phrases: words and phrases that mark text as generic
    ("delve", "stock", 3, r"\bdelv(e|es|ed|ing)\b", "'delve' is the best-known AI tell", "look at, dig into, cover"),
    ("tapestry", "stock", 3, r"\b(rich |vibrant |intricate )?tapestry\b", "'tapestry' as a metaphor", "say what the parts are"),
    ("testament", "stock", 3, r"\b(is|stands as|serves as) a testament to\b", "'a testament to'", "shows, proves"),
    ("fast-paced-world", "stock", 3, r"\bin (today's|today’s|the|this|our) (fast-paced|ever-changing|ever-evolving|rapidly evolving|rapidly changing|modern|digital|connected|competitive)( (digital|modern|business|tech|online))? (world|age|era|landscape|environment|economy|marketplace)\b",
     "a stock opener about 'today's world'", "start with your actual point"),
    ("landscape", "stock", 2, r"\b(digital|business|competitive|marketing|tech|technology|evolving|ever-\w+|current|modern|regulatory|media|financial|retail|healthcare|ai|job|education|security) landscape\b",
     "'landscape' as a metaphor", "market, field, rules, or name the specific thing"),
    ("navigate", "stock", 2, r"\bnavigat(e|es|ed|ing) (the |these |those |this |a |an )?(complexit\w+|challenges|landscape|world|waters|uncertaint\w+|intricacies|maze|nuances)\b",
     "'navigate the complexities'", "handle, deal with, work through"),
    ("realm", "stock", 2, r"\bin the (realm|world|sphere) of\b", "'in the realm of'", "in, for"),
    ("embark", "stock", 3, r"\bembark(s|ed|ing)? on (a |an |your |this |our |the )?(\w+ )?(journey|adventure|quest|path)\b", "'embark on a journey'", "start, begin"),
    ("journey", "stock", 1, r"\b(your|our|the|this|my|their) (learning|growth|career|customer|buyer|wellness|fitness|data|digital|transformation|personal|entrepreneurial|leadership|healing|coding|ai|success) journey\b|\b(join (us|me) on|along) (this|our|the|my) journey\b",
     "'journey' for a process", "process, path, or the steps themselves"),
    ("unlock", "stock", 2, r"\bunlock(s|ed|ing)? (the |your |its |their |new |a |an )?(full |true |hidden )?(power|potential|secrets?|value|possibilities|benefits|insights|growth|opportunit\w+)\b",
     "'unlock the potential'", "get, use, make possible"),
    ("game-changer", "stock", 2, r"\bgame[- ]chang(er|ers|ing)\b", "'game-changer'", "say what changes and by how much"),
    ("seamless", "stock", 1, r"\bseamless(ly)?\b", "'seamless'", "smooth, without extra steps, or drop it"),
    ("elevate", "stock", 2, r"\belevat(e|es|ed|ing) (your|the|our|their|its)\b", "'elevate your ...'", "improve, raise"),
    ("harness", "stock", 2, r"\bharness(es|ed|ing)? (the )?(power|potential|capabilities|strength)\b", "'harness the power of'", "use"),
    ("cutting-edge", "stock", 1, r"\b(cutting[- ]edge|state[- ]of[- ]the[- ]art|next[- ]generation|best[- ]in[- ]class|world[- ]class)\b", "hype adjective", "say what's new about it"),
    ("pivotal", "stock", 1, r"\b(pivotal|paramount|indispensable)\b", "inflated importance word", "important, key, or show why it matters"),
    ("crucial", "stock", 1, r"\b(crucial|vital|essential) (role|part|component|aspect|element|step)\b", "'plays a crucial role'", "say what it does"),
    ("foster", "stock", 1, r"\bfoster(s|ed|ing)?\b", "'foster'", "build, encourage, help"),
    ("underscore", "stock", 1, r"\bunderscor(e|es|ed|ing)\b", "'underscores'", "shows, highlights"),
    ("showcase", "stock", 1, r"\bshowcas(e|es|ed|ing)\b", "'showcase'", "show"),
    ("multifaceted", "stock", 2, r"\b(multifaceted|intricate|nuanced) (nature|world|landscape|challenge|issue|approach|interplay)\b", "'the multifaceted nature of'", "name the facets"),
    ("ever-evolving", "stock", 2, r"\bever[- ](evolving|changing|growing|expanding)\b", "'ever-evolving'", "changing, or say how"),
    ("dive-into", "stock", 1, r"\b(let's |let us |we'll |we will )?(dive|deep[- ]dive) (into|deeper)\b|\ba deep dive\b", "'let's dive into'", "cut it, or 'here's how X works'"),
    ("look-no-further", "stock", 3, r"\blook no further\b", "'look no further'", "cut it"),
    ("whether-youre", "stock", 2, r"\bwhether you(’|')?re an? \w+(?: \w+)?(,| or) ", "'Whether you're a beginner or an expert'", "name the reader you actually mean"),
    ("at-the-end-of-the-day", "stock", 2, r"\bat the end of the day\b", "'at the end of the day'", "in the end, or cut it"),
    ("robust", "stock", 1, r"\brobust\b", "'robust'", "reliable, strong, or say what it withstands"),
    ("leverage", "stock", 1, r"\bleverag(e|es|ed|ing)\b", "'leverage' as a verb", "use"),
    ("synergy", "stock", 2, r"\bsynerg(y|ies|istic)\b", "'synergy'", "say what works better together"),
    ("empower", "stock", 1, r"\bempower(s|ed|ing|ment)?\b", "'empower'", "let, help, give"),
    ("revolutionize", "stock", 2, r"\brevolutioni[sz](e|es|ed|ing)\b", "'revolutionize'", "change, improve, and by how much"),
    ("treasure-trove", "stock", 3, r"\b(treasure trove|plethora|myriad|cornerstone|bustling|beacon of)\b", "ornamental word", "many, key, busy, or be specific"),
    ("transformative", "stock", 1, r"\btransformative\b", "'transformative'", "say what it changes"),
    ("meticulous", "stock", 2, r"\bmeticulous(ly)?\b", "'meticulous'", "careful, or show the care"),
    ("comprehensive-guide", "stock", 2, r"\b(comprehensive|ultimate|definitive) guide\b", "'the ultimate guide'", "guide, or say what it covers"),
    # --- filler and hedges: words that add length but no meaning
    ("important-to-note", "filler", 2, r"\b(it(’|')?s|it is) (important|worth|crucial|essential|interesting) (to note|noting|to mention|to remember|to understand|to highlight) (that )?",
     "'it's important to note that'", "cut it and state the point"),
    ("should-be-noted", "filler", 2, r"\bit should be (noted|mentioned|emphasi[sz]ed) that\b", "'it should be noted that'", "cut it"),
    ("in-order-to", "filler", 1, r"\bin order to\b", "'in order to'", "to"),
    ("due-to-the-fact", "filler", 2, r"\b(due to|owing to|in light of) the fact that\b", "'due to the fact that'", "because"),
    ("at-this-point", "filler", 1, r"\bat this (point|moment) in time\b", "'at this point in time'", "now"),
    ("wide-range", "filler", 1, r"\ba (wide|broad|diverse) (range|array|variety|spectrum) of\b", "'a wide range of'", "many, or list them"),
    ("intensifiers", "filler", 1, r"\b(very|really|extremely|incredibly|truly|highly|deeply|absolutely|literally|totally) (important|unique|helpful|valuable|powerful|effective|crucial|essential|different|interesting|excited|grateful|good|great|easy|simple)\b",
     "intensifier + vague adjective", "pick a stronger word or give a number"),
    ("hedge", "filler", 1, r"\b(arguably|essentially|basically|generally speaking|in many ways|to some extent|it could be argued|in a sense)\b", "hedge", "commit, or say what the exception is"),
    ("transitions", "filler", 1, r"(^|[.!?]\s+)(Moreover|Furthermore|Additionally|In addition|Consequently|Thus|Hence|Notably|Importantly|Indeed),",
     "formal connector opening a sentence", "often cut; 'also', 'so', 'and' read more naturally"),
    ("in-conclusion", "filler", 2, r"(^|[.!?]\s+)(In conclusion|In summary|To sum up|Ultimately|All in all|Overall),", "'In conclusion,'", "end on the point itself"),
    ("when-it-comes-to", "filler", 1, r"\bwhen it comes to\b", "'when it comes to'", "for, in, with"),
    ("the-fact-that", "filler", 1, r"\bthe fact that\b", "'the fact that'", "rewrite around the verb"),
    ("serves-as", "filler", 1, r"\b(serves|acts|functions) as (a|an|the)\b", "'serves as a'", "is"),
    ("ability-to", "filler", 1, r"\b(has|have|gives you|provides) the (ability|capability|capacity) to\b", "'has the ability to'", "can"),
    # --- structure: sentence patterns that read as templates
    ("not-just", "structure", 3, r"\b(it(’|')?s|this is|that(’|')?s|isn(’|')?t|is) not (just|only|merely|simply) (about )?[^.;:!?]{1,60}?(,|;|—|–| -) (it(’|')?s|but|this is|it is|that(’|')?s)\b",
     "'It's not just X, it's Y'", "say Y directly"),
    ("not-only-but", "structure", 1, r"\bnot only\b[^.!?]{1,80}\bbut (also )?\b", "'not only ... but also'", "and, or two sentences"),
    ("reveal-question", "structure", 3, r"(^|[.!?]\s+|\n)(The result|The answer|The catch|The best part|The kicker|The secret|The truth|The problem|The twist|The bottom line|Why|How)\?\s+",
     "set-up question ('The result? ...')", "just say it"),
    ("lets-be-honest", "structure", 2, r"\b(let(’|')?s be honest|let(’|')?s face it|here(’|')?s the thing|here(’|')?s the truth|spoiler alert|plot twist)\b", "chatty set-up phrase", "cut it"),
    ("imagine", "structure", 2, r"(^|[.!?]\s+|\n)Imagine (a|an|if|having|being|you|your|what|that)\b", "'Imagine a world where'", "start with the real situation"),
    ("from-x-to-y", "structure", 1, r"(^|[.!?]\s+|\n)From [^,.]{2,40} to [^,.]{2,40},", "'From X to Y,' opener", "name what you mean"),
    ("rhetorical-q", "structure", 1, r"(^|\n)(Ever wondered|Have you ever wondered|Did you know|Are you (tired|struggling|looking))\b[^?]*\?", "hook question", "start with the answer"),
    # --- chatbot sign-offs and openers
    ("hope-this-helps", "closing", 3, r"\b(i hope (this|that) helps|hope this helps|i hope you find this (helpful|useful))\b", "chatbot sign-off", "cut it"),
    ("let-me-know", "closing", 2, r"\b(let me know if you have any (other |further |more )?questions|feel free to (reach out|ask|contact))\b", "stock sign-off", "cut it, or ask one specific question"),
    ("great-question", "closing", 3, r"\b(great|excellent|good) question\b", "'Great question!'", "cut it"),
    ("as-an-ai", "closing", 3, r"\bas an ai( language model| assistant)?\b", "'As an AI'", "cut it"),
    ("certainly", "closing", 2, r"(^|\n)(Certainly|Absolutely|Of course|Sure)!", "'Certainly!' opener", "cut it"),
    ("happy-to-help", "closing", 2, r"\b(i(’|')?m|i am) (happy|glad|here) to help\b", "'I'm happy to help'", "cut it"),
]
FAMILY_LABEL = {"stock": "Stock phrases", "filler": "Filler and hedges", "structure": "Template sentences",
                "format": "Formatting tics", "closing": "Chatbot openers and sign-offs", "rhythm": "Rhythm"}
FAMILY_COLOR = {"stock": "#fde68a", "filler": "#bfdbfe", "structure": "#fecaca", "format": "#e9d5ff",
                "closing": "#fecaca", "rhythm": "#d1fae5"}

# Profiles relax rules that are normal in a field. A rule in "off" is not checked; "light" halves its weight.
PROFILES = {
    "general": {},
    "business": {"light": ["leverage", "robust", "empower", "seamless"]},
    "technical": {"off": ["robust", "leverage", "seamless", "underscore"], "light": ["in-order-to", "transitions", "serves-as", "triplets"]},
    "academic": {"off": ["transitions", "hedge", "the-fact-that"], "light": ["in-conclusion", "underscore", "not-only-but"]},
    "marketing": {"light": ["seamless", "cutting-edge", "empower", "transformative", "elevate"]},
}

EMOJI_RX = re.compile("[\U0001F300-\U0001FAFF\U00002600-\U000027BF\U0001F000-\U0001F2FF]")
ABBREV = re.compile(r"\b(e\.g|i\.e|etc|vs|mr|mrs|ms|dr|prof|inc|ltd|no|fig|approx|st|u\.s|u\.k)\.$", re.I)


# ------------------------------------------------------------------ reading
def read_docx(path: Path) -> str:
    with zipfile.ZipFile(path) as z:
        xml = z.read("word/document.xml")
    ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    root = ElementTree.fromstring(xml)
    paras = []
    for p in root.iter(f"{ns}p"):
        style = p.find(f"{ns}pPr/{ns}pStyle")
        text = "".join(t.text or "" for t in p.iter(f"{ns}t"))
        if style is not None and style.get(f"{ns}val", "").lower().startswith("heading") and text:
            text = "# " + text
        elif p.find(f"{ns}pPr/{ns}numPr") is not None and text:
            text = "- " + text
        paras.append(text)
    return "\n\n".join(paras)


def read_html(text: str) -> str:
    text = re.sub(r"(?is)<(script|style|code|pre)\b.*?</\1>", " ", text)
    text = re.sub(r"(?i)<br\s*/?>|</(p|div|li|h[1-6]|tr|blockquote)>", "\n", text)
    text = re.sub(r"(?i)<li\b[^>]*>", "- ", text)
    text = re.sub(r"<[^>]+>", "", text)
    return html.unescape(re.sub(r"\n{3,}", "\n\n", text))


def read_input(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix == ".docx":
        return read_docx(path)
    raw = path.read_bytes()
    for enc in ("utf-8-sig", "utf-16", "cp1252"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    else:
        text = raw.decode("utf-8", "replace")
    if suffix in (".html", ".htm"):
        return read_html(text)
    return text.replace("\r\n", "\n")


def mask(text: str) -> str:
    """Same length as the text, with code, URLs, link targets and HTML comments blanked out, so offsets still
    point at the original."""
    def blank(m):
        return re.sub(r"[^\n]", " ", m.group(0))
    t = re.sub(r"(?ms)^(```|~~~).*?^\1[^\n]*$", blank, text)       # fenced code
    t = re.sub(r"`[^`\n]+`", blank, t)                              # inline code
    t = re.sub(r"<!--.*?-->", blank, t, flags=re.S)
    t = re.sub(r"\]\([^)]*\)", lambda m: "]" + " " * (len(m.group(0)) - 1), t)   # link targets
    t = re.sub(r"https?://\S+|www\.\S+", blank, t)
    # quoted words are someone else's (a quote, or a phrase being discussed): leave them alone
    t = re.sub(r'"[^"\n]{1,120}"|“[^”\n]{1,120}”', blank, t)
    return t


# ------------------------------------------------------------------ analysis
def line_of(text: str, pos: int) -> int:
    return text.count("\n", 0, pos) + 1


def prose_lines(masked: str):
    """Lines that are prose: not headings, table rows or blank."""
    for ln in masked.split("\n"):
        s = ln.strip()
        if not s or s.startswith("#") or s.startswith("|") or re.fullmatch(r"[-*_=\s]{3,}", s):
            continue
        yield re.sub(r"^\s*([-*+]|\d+[.)])\s+", "", s)


def sentences(masked: str) -> list[str]:
    out = []
    for para in re.split(r"\n\s*\n", masked):
        lines = list(prose_lines(para))
        if not lines:
            continue
        # list items are sentences of their own
        block = " ".join(lines) if not re.search(r"(?m)^\s*([-*+]|\d+[.)])\s", para) else "\n".join(lines)
        for chunk in block.split("\n"):
            buf = ""
            for part in re.split(r"(?<=[.!?])\s+(?=[\"'“(]?[A-Z0-9])", chunk.strip()):
                buf = f"{buf} {part}".strip()
                if ABBREV.search(buf):
                    continue
                if buf:
                    out.append(buf)
                buf = ""
            if buf:
                out.append(buf)
    return [s for s in out if re.search(r"[A-Za-z]", s)]


def words(s: str) -> list[str]:
    return re.findall(r"[A-Za-z][A-Za-z'’-]*", s)


def syllables(word: str) -> int:
    w = word.lower().strip("'’")
    if len(w) <= 3:
        return 1
    w = re.sub(r"(?:[^laeiouy]es|ed|[^laeiouy]e)$", "", w)
    w = re.sub(r"^y", "", w)
    return max(1, len(re.findall(r"[aeiouy]{1,2}", w)))


def analyse(text: str, profile="general", allow=(), ignore=()):
    masked = mask(text)
    prof = PROFILES.get(profile, {})
    off = set(prof.get("off", [])) | set(ignore)
    light = set(prof.get("light", []))
    allow_rx = [re.compile(rf"\b{re.escape(a.strip())}\b", re.I) for a in allow if a.strip()]
    sents = sentences(masked)
    word_list = [w for s in sents for w in words(s)]
    n_words = max(1, len(word_list))
    findings = []

    def add(rule, family, weight, start, end, message, suggestion):
        findings.append({"rule": rule, "family": family, "weight": weight, "line": line_of(text, start),
                         "start": start, "end": end, "text": text[start:end].strip(), "message": message,
                         "suggestion": suggestion})

    for rid, fam, weight, rx, msg, sug in RULES:
        if rid in off:
            continue
        flags = re.I | (re.M if "(^|" in rx else 0)
        for m in re.finditer(rx, masked, flags):
            start, end = m.start(), m.end()
            matched = masked[start:end]
            lead = len(matched) - len(matched.lstrip(" .!?\n"))
            start += lead
            if any(a.search(text[start:end]) for a in allow_rx):
                continue
            add(rid, fam, weight / 2 if rid in light else weight, start, end, msg, sug)

    # --- formatting tics
    lines = text.split("\n")
    offs, pos = [], 0
    for ln in lines:
        offs.append(pos)
        pos += len(ln) + 1
    def bullet_body(ln):
        return re.sub(r"^\s*([-*+]|\d+[.)])\s+", "", ln).strip()
    emoji_bullets = [i for i, ln in enumerate(lines) if EMOJI_RX.match(bullet_body(ln)[:1] or " ")]
    if len(emoji_bullets) >= 2 and "emoji-bullets" not in off:
        for i in emoji_bullets:
            m = EMOJI_RX.search(lines[i])   # mark the emoji only, so other findings on the line stay visible
            add("emoji-bullets", "format", 2, offs[i] + m.start(), offs[i] + m.end(), "emoji used as bullets",
                "plain bullets or prose")
    emojis = EMOJI_RX.findall(masked)
    if len(emojis) - len(emoji_bullets) >= 3 and "emoji" not in off:
        m = EMOJI_RX.search(masked)
        add("emoji", "format", 1, m.start(), m.end(), f"{len(emojis)} emoji in {n_words} words", "keep one or none")
    bold = re.findall(r"\*\*[^*\n]+\*\*", masked)
    if len(bold) >= 4 and len(bold) / n_words * 100 > 1.5 and "bold" not in off:
        m = re.search(r"\*\*[^*\n]+\*\*", masked)
        add("bold", "format", 2, m.start(), m.end(), f"{len(bold)} bold phrases in {n_words} words: emphasis everywhere "
            "means emphasis nowhere", "bold one thing per section at most")
    label_bullets = [i for i, ln in enumerate(lines) if re.match(r"\s*([-*+]|\d+[.)])\s+(\S{1,2}\s+)?\*\*[^*]+:?\*\*:?\s", ln)]
    if len(label_bullets) >= 4 and "label-bullets" not in off:
        i = label_bullets[0]
        m = re.search(r"\*\*[^*]+\*\*", lines[i])
        add("label-bullets", "format", 2, offs[i] + m.start(), offs[i] + m.end(),
            f"{len(label_bullets)} bullets that start with a bold label", "fine in a reference list; in an argument, use prose")
    dashes = [m for m in re.finditer(r"—|(?<=\w) – (?=\w)|(?<=\w) -- (?=\w)", masked)]
    if len(dashes) >= 3 and len(dashes) / n_words * 100 > 1.0 and "em-dash" not in off:
        add("em-dash", "format", 2, dashes[0].start(), dashes[0].end(),
            f"{len(dashes)} dashes in {n_words} words ({len(dashes) / n_words * 100:.1f} per 100)",
            "keep the best one or two; use commas, colons or full stops for the rest")

    # --- triplets: "fast, reliable, and secure" over and over
    # lower-case words only, so lists of names, products and formats ("UTF-8, UTF-16 and cp1252") don't count
    item = r"[a-z][a-z-]+(?: [a-z][a-z-]+)?"
    trip = [m for m in re.finditer(rf"(?<!, )\b{item}, {item},? (and|or) {item}\b", masked)
            if not masked[masked.rfind("\n", 0, m.start()) + 1:m.start()].lstrip().startswith(("|", "#"))]
    if len(trip) >= 3 and len(trip) / n_words * 100 > 0.8 and "triplets" not in off:
        for m in trip:
            add("triplets", "structure", 0.5 if "triplets" in light else 1, m.start(), m.end(), "list of three",
                "two items, or one strong one")

    # --- rhythm
    lens = [len(words(s)) for s in sents if words(s)]
    rhythm = {"sentences": len(lens), "words": len(word_list)}
    if lens:
        rhythm.update(mean_sentence=round(statistics.fmean(lens), 1),
                      sd_sentence=round(statistics.pstdev(lens), 1) if len(lens) > 1 else 0.0,
                      longest=max(lens), shortest=min(lens))
        syl = sum(syllables(w) for w in word_list)
        rhythm["reading_ease"] = round(206.835 - 1.015 * (len(word_list) / len(lens)) - 84.6 * (syl / n_words), 1)
    rhythm_pen = []
    if len(lens) >= 8 and "rhythm" not in off:
        if rhythm["mean_sentence"] >= 8 and (rhythm["sd_sentence"] < 0.25 * rhythm["mean_sentence"] or rhythm["sd_sentence"] < 4):
            rhythm_pen.append(("same-length", 8, f"Sentences are all about the same length (average {rhythm['mean_sentence']} "
                               f"words, spread {rhythm['sd_sentence']}). Mix short ones with long ones."))
        if rhythm["mean_sentence"] > 26:
            rhythm_pen.append(("long-sentences", 5, f"Sentences average {rhythm['mean_sentence']} words. Split the longest."))
        openers = [words(s)[0].lower() for s in sents if words(s)]
        common = max(set(openers), key=openers.count) if openers else ""
        if openers and openers.count(common) >= 4 and openers.count(common) / len(openers) >= 0.25 and common not in ("i",):
            rhythm_pen.append(("same-opener", 5, f"{openers.count(common)} of {len(openers)} sentences start with "
                               f"'{common.capitalize()}'. Vary how sentences begin."))
        passive = sum(1 for s in sents if re.search(r"\b(is|are|was|were|be|been|being)\s+(\w+ly\s+)?\w+(ed|en)\b", s))
        rhythm["passive_share"] = round(passive / len(sents), 2)
        if passive / len(sents) > 0.35:
            rhythm_pen.append(("passive", 4, f"{passive} of {len(sents)} sentences are passive. Say who does what."))

    # --- score: weighted pattern hits per 100 words, plus rhythm penalties
    by_family = {}
    for f in findings:
        by_family[f["family"]] = by_family.get(f["family"], 0) + f["weight"]
    density = sum(by_family.values()) / n_words * 100
    pattern_pen = min(80.0, 9.0 * density)
    score = max(0, round(100 - pattern_pen - sum(p for _, p, _ in rhythm_pen)))
    grade = ("clean" if score >= 85 else "mostly clean" if score >= 70 else "needs work" if score >= 50
             else "reads as generic")
    rules_hit = {}
    for f in findings:
        r = rules_hit.setdefault(f["rule"], {"rule": f["rule"], "family": f["family"], "count": 0,
                                             "message": f["message"], "suggestion": f["suggestion"]})
        r["count"] += 1
    return {"score": score, "grade": grade, "words": len(word_list), "profile": profile,
            "pattern_points": round(sum(by_family.values()), 1), "points_per_100_words": round(density, 2),
            "penalties": {"patterns": round(pattern_pen, 1), **{k: p for k, p, _ in rhythm_pen}},
            "by_family": {FAMILY_LABEL[k]: round(v, 1) for k, v in sorted(by_family.items(), key=lambda kv: -kv[1])},
            "rhythm": rhythm, "rhythm_notes": [m for _, _, m in rhythm_pen],
            "rules": sorted(rules_hit.values(), key=lambda r: -r["count"]),
            "findings": sorted(findings, key=lambda f: f["start"])}


# ------------------------------------------------------------------ reports
def highlight(text: str, findings: list) -> str:
    """HTML of the text with every finding marked; overlapping findings keep the first."""
    out, pos = [], 0
    for f in sorted(findings, key=lambda f: (f["start"], -f["end"])):
        if f["start"] < pos or f["end"] <= f["start"] or f["family"] == "format" and f["rule"] in ("emoji", "em-dash", "bold"):
            continue
        out.append(html.escape(text[pos:f["start"]]))
        tip = html.escape(f"{f['message']} → {f['suggestion']}")
        out.append(f"<mark style='background:{FAMILY_COLOR[f['family']]}' title='{tip}'>"
                   f"{html.escape(text[f['start']:f['end']])}</mark>")
        pos = f["end"]
    out.append(html.escape(text[pos:]))
    return "".join(out)


def write_reports(res: dict, text: str, name: str, out: Path, compare: dict | None = None):
    out.mkdir(parents=True, exist_ok=True)
    slim = {k: v for k, v in res.items() if k != "findings"}
    slim["findings"] = [{k: v for k, v in f.items() if k not in ("start", "end")} for f in res["findings"]]
    if compare:
        slim["compare"] = compare
    (out / "findings.json").write_text(json.dumps(slim, indent=2, ensure_ascii=False), encoding="utf-8")

    md = [f"# Writing check: {name}", "",
          f"**Score {res['score']}/100 ({res['grade']})** · {res['words']} words · profile: {res['profile']}", ""]
    if compare:
        md += [f"Before: {compare['before_score']} → after: {compare['after_score']} "
               f"({compare['change']:+d}). Fixed: {', '.join(compare['fixed']) or 'none'}. "
               f"Still there: {', '.join(compare['remaining']) or 'none'}. New: {', '.join(compare['new']) or 'none'}.", ""]
    md += ["## What lowered the score", ""]
    md += [f"- **{fam}**: {pts} points" for fam, pts in res["by_family"].items()] or ["- Nothing from the pattern list."]
    md += [f"- **Rhythm**: {n}" for n in res["rhythm_notes"]]
    md += ["", "## Patterns found", "", "| Pattern | Times | Why it reads as generic | Try instead |", "|---|---|---|---|"]
    md += [f"| {r['rule']} | {r['count']} | {r['message']} | {r['suggestion']} |" for r in res["rules"]] or ["| none | | | |"]
    md += ["", "## Line by line", ""]
    md += [f"- line {f['line']}: \"{f['text'][:80]}\" ({f['message']})" for f in res["findings"]] or ["- Nothing to mark."]
    r = res["rhythm"]
    if r.get("sentences"):
        md += ["", "## Rhythm", "",
               f"{r['sentences']} sentences, average {r.get('mean_sentence')} words (spread {r.get('sd_sentence')}, "
               f"shortest {r.get('shortest')}, longest {r.get('longest')}). Reading ease {r.get('reading_ease')} "
               "(60-70 is plain English; lower is harder)."]
    md += ["", "---", "The score counts patterns that make writing generic. It doesn't say who or what wrote the text."]
    (out / "report.md").write_text("\n".join(md) + "\n", encoding="utf-8")

    color = "#047857" if res["score"] >= 85 else "#b45309" if res["score"] >= 50 else "#b91c1c"
    e = html.escape
    legend = "".join(f"<span class='lg' style='background:{FAMILY_COLOR[k]}'>{e(v)}</span>"
                     for k, v in FAMILY_LABEL.items() if k != "rhythm")
    rows = "".join(f"<tr><td><code>{e(x['rule'])}</code></td><td>{x['count']}</td><td>{e(x['message'])}</td>"
                   f"<td>{e(x['suggestion'])}</td></tr>" for x in res["rules"])
    cmp_html = (f"<p class='cmp'>Before <b>{compare['before_score']}</b> → after <b>{compare['after_score']}</b> "
                f"({compare['change']:+d}). Fixed: {e(', '.join(compare['fixed']) or 'none')}. "
                f"Still there: {e(', '.join(compare['remaining']) or 'none')}.</p>" if compare else "")
    css = ("body{font-family:system-ui,Segoe UI,Arial,sans-serif;max-width:900px;margin:32px auto;padding:0 16px;color:#111827;"
           "line-height:1.55}.score{font-size:44px;font-weight:700;color:" + color + "}.meta{color:#6b7280;font-size:14px}"
           ".text{white-space:pre-wrap;border:1px solid #e5e7eb;border-radius:8px;padding:16px;font-size:15px}"
           "mark{border-radius:3px;padding:0 1px;cursor:help}table{border-collapse:collapse;width:100%;font-size:13px}"
           "td,th{border-bottom:1px solid #f3f4f6;padding:6px;text-align:left;vertical-align:top}"
           ".lg{display:inline-block;border-radius:4px;padding:1px 8px;margin:2px;font-size:12px}"
           ".cmp{background:#f9fafb;padding:8px 12px;border-radius:8px}h2{font-size:18px;margin-top:28px}")
    page = (f"<!doctype html><html><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
            f"<title>Writing check: {e(name)}</title><style>{css}</style></head><body>"
            f"<h1>Writing check: {e(name)}</h1><div class='score'>{res['score']}<span class='meta'>/100 · {e(res['grade'])}</span></div>"
            f"<div class='meta'>{res['words']} words · profile {e(res['profile'])} · {res['points_per_100_words']} pattern "
            f"points per 100 words</div>{cmp_html}"
            + ("<h2>Rhythm</h2><ul>" + "".join(f"<li>{e(n)}</li>" for n in res["rhythm_notes"]) + "</ul>" if res["rhythm_notes"] else "")
            + f"<h2>The text</h2><div>{legend}</div><p class='meta'>Hover a highlight to see why and what to try.</p>"
            f"<div class='text'>{highlight(text, res['findings'])}</div>"
            f"<h2>Patterns found</h2><table><tr><th>Pattern</th><th>Times</th><th>Why</th><th>Try instead</th></tr>{rows}</table>"
            "<p class='meta'>The score counts patterns that make writing generic. It doesn't say who or what wrote the text."
            "</p></body></html>")
    (out / "report.html").write_text(page, encoding="utf-8")


def summary(res: dict) -> dict:
    return {"score": res["score"], "grade": res["grade"], "words": res["words"], "profile": res["profile"],
            "by_family": res["by_family"], "rhythm_notes": res["rhythm_notes"],
            "top_patterns": [f"{r['rule']} x{r['count']}: {r['message']} -> {r['suggestion']}" for r in res["rules"][:10]],
            "examples": [f"line {f['line']}: {f['text'][:70]}" for f in res["findings"][:8]]}


def compare_results(before: dict, after: dict) -> dict:
    b = {r["rule"]: r["count"] for r in before["rules"]}
    a = {r["rule"]: r["count"] for r in after["rules"]}
    return {"before_score": before["score"], "after_score": after["score"], "change": after["score"] - before["score"],
            "before_words": before["words"], "after_words": after["words"],
            "fixed": sorted(set(b) - set(a)), "remaining": sorted(set(a) & set(b)), "new": sorted(set(a) - set(b))}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Score writing for generic, padded, AI-sounding style")
    ap.add_argument("file", nargs="?")
    ap.add_argument("--text", help="check this text instead of a file")
    ap.add_argument("--compare", nargs=2, metavar=("BEFORE", "AFTER"), help="score two versions and show what changed")
    ap.add_argument("--out", help="write report.md, report.html and findings.json here")
    ap.add_argument("--profile", choices=sorted(PROFILES), default="general")
    ap.add_argument("--allow", default="", help="comma-separated words or phrases never to flag (your product's name, a term of art)")
    ap.add_argument("--ignore", default="", help="comma-separated rule ids to skip")
    ap.add_argument("--fail-under", type=int, default=None, help="exit 1 if the score is below this (for CI)")
    a = ap.parse_args(argv)
    allow = [x for x in a.allow.split(",") if x.strip()]
    ignore = [x.strip() for x in a.ignore.split(",") if x.strip()]

    if a.compare:
        texts = [read_input(Path(p)) for p in a.compare]
        before, after = (analyse(t, a.profile, allow, ignore) for t in texts)
        cmp = compare_results(before, after)
        if a.out:
            write_reports(after, texts[1], Path(a.compare[1]).name, Path(a.out), cmp)
        print(json.dumps({"ok": True, **cmp, "after": summary(after)}, indent=2, ensure_ascii=False))
        return 1 if a.fail_under is not None and after["score"] < a.fail_under else 0

    if a.text is not None:
        text, name = a.text, "text"
    elif a.file:
        p = Path(a.file)
        if not p.is_file():
            print(json.dumps({"ok": False, "error": f"not a file: {p}"}))
            return 2
        text, name = read_input(p), p.name
    else:
        text, name = sys.stdin.read(), "stdin"
    if not words(text):
        print(json.dumps({"ok": False, "error": "no words to check"}))
        return 2
    res = analyse(text, a.profile, allow, ignore)
    if a.out:
        write_reports(res, text, name, Path(a.out))
    print(json.dumps({"ok": True, **summary(res), "report": str(Path(a.out) / "report.html") if a.out else None},
                     indent=2, ensure_ascii=False))
    return 1 if a.fail_under is not None and res["score"] < a.fail_under else 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):  # print UTF-8 even on a cp1252 Windows console
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
