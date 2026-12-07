#!/usr/bin/env python3
"""Self-test: scores the two bundled samples and a set of small texts, and checks every result.

Usage: python selftest.py
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ASSETS = HERE.parent / "assets"
sys.path.insert(0, str(HERE))
import clean_score as cs  # noqa: E402


def run(*args):
    p = subprocess.run([sys.executable, str(HERE / "clean_score.py"), *map(str, args)],
                       capture_output=True, text=True, encoding="utf-8")
    try:
        return p.returncode, json.loads(p.stdout)
    except json.JSONDecodeError:
        return p.returncode, {"raw": p.stdout + p.stderr}


def rules(text, **kw):
    return {r["rule"] for r in cs.analyse(text, **kw)["rules"]}


def make_docx(path: Path, paragraphs):
    body = "".join(f"<w:p><w:r><w:t xml:space='preserve'>{p}</w:t></w:r></w:p>" for p in paragraphs)
    doc = ("<?xml version='1.0' encoding='UTF-8' standalone='yes'?>"
           "<w:document xmlns:w='http://schemas.openxmlformats.org/wordprocessingml/2006/main'>"
           f"<w:body>{body}</w:body></w:document>")
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("[Content_Types].xml", "<?xml version='1.0'?><Types xmlns='http://schemas.openxmlformats.org/package/2006/content-types'/>")
        z.writestr("word/document.xml", doc)


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="writing_cleaner_selftest_"))
    results = []

    def check(name, ok):
        results.append(bool(ok))
        print(f"{'PASS' if ok else 'FAIL'}  {name}")

    try:
        generic = (ASSETS / "sample_generic.md").read_text(encoding="utf-8")
        clean = (ASSETS / "sample_clean.md").read_text(encoding="utf-8")
        g, c = cs.analyse(generic), cs.analyse(clean)
        gr = {r["rule"] for r in g["rules"]}
        check(f"generic sample scores low ({g['score']})", g["score"] <= 40)
        check(f"clean rewrite scores high ({c['score']})", c["score"] >= 90)
        check("stock phrases found: fast-paced world, delve-style words, landscape, navigate, testament",
              {"fast-paced-world", "landscape", "navigate", "testament", "unlock", "game-changer", "embark"} <= gr)
        check("filler found: important to note, in order to, wide range", {"important-to-note", "in-order-to", "wide-range"} <= gr)
        check("template sentences found: not just X it's Y, 'The result?', lists of three",
              {"not-just", "reveal-question", "triplets"} <= gr)
        check("sign-offs found: I hope this helps, let me know", {"hope-this-helps", "let-me-know"} <= gr)
        check("formatting found: emoji bullets, bold labels", {"emoji-bullets", "label-bullets"} <= gr)
        check("findings carry line numbers and the matched text",
              any(f["rule"] == "not-just" and f["line"] == 3 and "not just" in f["text"] for f in g["findings"]))

        # --- precision on ordinary sentences
        plain = ("We need the report by Friday. Ana, Kofi and Ama will review it before it goes to the board. "
                 "The landscaping crew starts at eight, so park on the street. Our journey to Accra took six hours by bus.")
        check("ordinary sentences aren't flagged (landscaping, a real journey, a list of names)",
              not (rules(plain) & {"landscape", "journey", "triplets"}))
        check("code blocks, inline code and URLs are ignored",
              not rules("Run `delve --robust` first.\n\n```\nleverage = synergy()\n```\n\nSee https://example.com/delve-seamless."))
        check("'delve' is caught", "delve" in rules("Let us delve into the numbers."))
        check("the set-up question pattern is caught mid-text", "reveal-question" in rules("We changed one thing. The result? Sales doubled."))
        dashes = "We tried it — and it worked. Then we tried again — and it failed. So we stopped — for now. That was that."
        check("dash overuse is caught", "em-dash" in rules(dashes))
        same = " ".join(["The team met on Monday to review the plan for next week."] * 9)
        check("sentences all the same length lower the score", any("same length" in n for n in cs.analyse(same)["rhythm_notes"]))
        check("the same opener again and again is noticed", any("start with 'The'" in n for n in cs.analyse(same)["rhythm_notes"]))

        # --- profiles, allow and ignore
        tech = "The parser is robust to malformed input, so we leverage it in the importer to skip broken rows quietly."
        check("technical profile allows 'robust' and 'leverage'",
              {"robust", "leverage"} <= rules(tech) and not ({"robust", "leverage"} & rules(tech, profile="technical")))
        check("academic profile allows 'Furthermore,'",
              "transitions" in rules("It held. Furthermore, it scaled.") and "transitions" not in rules("It held. Furthermore, it scaled.", profile="academic"))
        check("--allow keeps a product name ('Seamless') from being flagged",
              "seamless" not in rules("Seamless Pay settles in two days.", allow=["Seamless"]))
        check("--ignore turns a rule off", "in-order-to" not in rules("We met in order to plan.", ignore=["in-order-to"]))

        # --- file types and the command line
        make_docx(tmp / "draft.docx", ["In today's fast-paced world, it's important to note that data matters.",
                                       "I hope this helps!"])
        code, d = run(tmp / "draft.docx")
        check("reads .docx", code == 0 and d.get("score", 100) < 70 and any("fast-paced" in x for x in d.get("top_patterns", [])))
        (tmp / "page.html").write_text("<html><head><style>.delve{}</style></head><body><p>Look no further.</p>"
                                       "<pre>synergy()</pre></body></html>", encoding="utf-8")
        code, h = run(tmp / "page.html")
        check("reads .html, skipping styles and code", code == 0 and any("look-no-further" in x for x in h.get("top_patterns", []))
              and not any("synergy" in x or "delve" in x for x in h.get("top_patterns", [])))
        code, t = run("--text", "Great question! Let me know if you have any questions.")
        check("--text works and catches chatbot lines", code == 0 and t.get("score", 100) < 60)
        code, _ = run(ASSETS / "sample_generic.md", "--fail-under", "70")
        code2, _ = run(ASSETS / "sample_clean.md", "--fail-under", "70")
        check("--fail-under exits 1 below the bar and 0 above it", code == 1 and code2 == 0)
        code, cmp = run("--compare", ASSETS / "sample_generic.md", ASSETS / "sample_clean.md", "--out", tmp / "cmp")
        check("--compare shows the change and what was fixed",
              code == 0 and cmp.get("change", 0) >= 50 and "not-just" in cmp.get("fixed", []) and not cmp.get("new"))
        code, rep = run(ASSETS / "sample_generic.md", "--out", tmp / "rep")
        page = (tmp / "rep" / "report.html").read_text(encoding="utf-8") if (tmp / "rep" / "report.html").exists() else ""
        check("report.html highlights the text with explanations", "<mark" in page and "title='" in page
              and f">{g['score']}<" in page)
        check("report.md and findings.json written",
              (tmp / "rep" / "report.md").exists() and json.loads((tmp / "rep" / "findings.json").read_text(encoding="utf-8"))["score"] == g["score"])
        code, e = run(tmp / "missing.md")
        check("a missing file is a clear error (exit 2)", code == 2 and not e.get("ok"))

        # --- the skill's own documents should pass its own check
        own = [HERE.parent / "README.md", HERE.parent / "SKILL.md", HERE.parent / "references" / "rewriting.md"]
        scores = {p.name: cs.analyse(p.read_text(encoding="utf-8"), profile="technical")["score"] for p in own if p.exists()}
        check(f"this skill's own README, SKILL.md and guide score 85+ ({scores})",
              len(scores) == 3 and min(scores.values()) >= 85)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    passed = sum(results)
    print(f"\n{passed}/{len(results)} checks passed.")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):  # print UTF-8 even on a cp1252 Windows console
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
