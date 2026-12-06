#!/usr/bin/env python3
"""Step 5 - Build the review report from the computed findings and proposals (no AI).

The report covers: a plain-language summary vs the previous period, critical and watch items each with
their next step, opportunities, a per-platform table, a per-campaign table (this period vs the previous one),
a Facebook vs Instagram table when the Meta export had the Platform breakdown, a daily trend chart (HTML),
and data notes. Claude may rewrite the prose for the
reader, but every number must come from this report or the JSON it was built from.

Usage:
  python report.py --findings work/findings.json --client "Acme Dental" --out out/2026-10-11_review.md
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

import ad_common as ad
from evaluate import campaign_status

NEXT_STEP = {  # fixed lookup table
    "cpa": "Review targeting and search terms/placements for this campaign.",
    "roas": "Review recent creative and landing page changes; check for tracking or attribution gaps.",
    "spend_pace": "Confirm the daily budget cap is set correctly on the platform.",
    "conversion_drop": "Check tracking/pixel setup before assuming this is a real performance change.",
    "zero_conversions": "Check tracking/pixel setup for this campaign.",
    "tracking_break": "Fix conversion tracking before judging any campaign on this platform.",
    "ctr_drop": "Refresh ad copy/creative; check ad status and new competitors.",
    "fatigue": "Rotate in new creatives; consider widening the audience.",
    "winner": "Consider giving it more budget.",
    "cpm": "Review audience size and placements.",
    "frequency_cap": "Set or lower the frequency cap, widen the audience or add creatives.",
    "placement_gap": "Check the creative fits that placement, or exclude it or move budget to the better placement.",
}

def label(platform: str) -> str:
    return ad.platform_label(platform)


def pct_change(cur, prior):
    if cur is None or not prior:
        return "–"
    d = round((cur / prior - 1) * 100)
    return f"{'+' if d > 0 else ''}{d}%" if d else "0%"


def status_of(c, findings):
    s = campaign_status(c, findings)
    return {"critical": "Critical", "watch": "Watch", "opportunity": "Opportunity", "on_target": "On target"}.get(s, "No target")


def at_a_glance(f) -> list[str]:
    t, pt, per, c = f["totals"], f["prior_totals"] or {}, f["period"], f["counts"]

    def chg(cur, prior):
        if cur is None or not prior:
            return ""
        d = cur / prior - 1
        return f" ({'up' if d > 0 else 'down'} {abs(d) * 100:.0f}%)" if round(d * 100) else " (unchanged)"
    vs = f"the previous {per['days']} days" if not f.get("compare_label") else f["compare_label"]
    lines = [f"Spend was **{ad.money(t['spend'])}**{chg(t['spend'], pt.get('spend'))} for **{t['conversions']:.1f} "
             f"conversions**{chg(t['conversions'], pt.get('conversions'))}"
             + (f", so each conversion cost **{ad.money(t['cpa'])}**{chg(t['cpa'], pt.get('cpa'))}" if t.get("cpa") else "")
             + (f", returning **{t['roas']:.2f}x** on spend{chg(t['roas'], pt.get('roas'))}" if t.get("roas") else "")
             + (f", compared with {vs}." if pt else ". There's no earlier data to compare with.")]
    crit = [x for x in f["findings"] if x["severity"] == "critical"]
    broken = list(dict.fromkeys(label(x["platform"]) for x in crit if x["campaign_id"] == "*"))
    if broken:
        lines.append(f"**Conversion tracking looks broken on {' and '.join(broken)}:** fix it before judging those campaigns.")
    names = list(dict.fromkeys(x["campaign_name"] for x in crit if x["campaign_id"] != "*"
                               and label(x["platform"]) not in broken))  # fmt: skip
    if names:
        lines.append(f"**{len(names)} {'other ' if broken else ''}campaign{'s' if len(names) != 1 else ''} "
                     f"need{'' if len(names) != 1 else 's'} attention now:** {', '.join(names[:4])}{'…' if len(names) > 4 else ''}.")
    elif not broken:
        lines.append("**No campaign needs urgent action.**")
    opp = [x for x in f["findings"] if x["severity"] == "opportunity"]
    if opp:
        lines.append(f"**Best opportunity:** {opp[0]['campaign_name']} is beating its target and is limited by budget.")
    return lines


def change(cur, prior, lower_is_better=False, neutral=False):
    if cur is None or prior in (None, 0):
        return ""
    d = cur / prior - 1
    arrow = "▲" if d > 0 else "▼" if d < 0 else "="
    if neutral or not d:
        return f" ({arrow} {abs(d) * 100:.0f}% vs previous period)"
    good = (d < 0) if lower_is_better else (d > 0)
    return f" ({arrow} {abs(d) * 100:.0f}%, {'better' if good else 'worse'})"


CSS = """
:root{--ink:#1f2933;--muted:#616e7c;--line:#e4e7eb;--bg:#f7f8fa;--crit:#b42318;--watch:#b54708;--opp:#027a48;--accent:#1d4ed8}
*{box-sizing:border-box}body{margin:0;font:15px/1.55 -apple-system,Segoe UI,Roboto,Helvetica,Arial,sans-serif;color:var(--ink);background:var(--bg)}
.wrap{max-width:880px;margin:0 auto;padding:32px 20px 48px}
header{border-bottom:3px solid var(--accent);padding-bottom:14px;margin-bottom:22px}
header h1{margin:0;font-size:26px}header .sub{color:var(--muted);margin-top:4px}
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:12px;margin:18px 0 26px}
.kpi{background:#fff;border:1px solid var(--line);border-radius:10px;padding:14px}
.kpi .l{color:var(--muted);font-size:12px;text-transform:uppercase;letter-spacing:.04em}
.kpi .v{font-size:22px;font-weight:650;margin-top:2px}.kpi .d{font-size:13px;color:var(--muted)}
.d.good{color:var(--opp)}.d.bad{color:var(--crit)}
section{background:#fff;border:1px solid var(--line);border-radius:10px;padding:16px 20px;margin-bottom:16px}
section h2{margin:0 0 10px;font-size:18px}section.critical h2{color:var(--crit)}section.watch h2{color:var(--watch)}
section.opportunities h2{color:var(--opp)}ul{margin:0;padding-left:20px}li{margin:6px 0}li ul li{margin:2px 0;color:var(--muted);list-style:circle}
p{margin:6px 0}footer{color:var(--muted);font-size:12px;margin-top:22px;border-top:1px solid var(--line);padding-top:12px}
table{width:100%;border-collapse:collapse;font-size:14px;margin:4px 0}.tw{overflow-x:auto}th{text-align:left;color:var(--muted);font-weight:600;
font-size:12px;text-transform:uppercase;letter-spacing:.03em;border-bottom:2px solid var(--line);padding:6px 8px}
td{border-bottom:1px solid var(--line);padding:7px 8px;vertical-align:top}td.n,th.n{text-align:right;white-space:nowrap}
.tag{display:inline-block;border-radius:999px;padding:1px 9px;font-size:12px;font-weight:600}
.tag.Critical{background:#fee4e2;color:var(--crit)}.tag.Watch{background:#fef0c7;color:var(--watch)}
.tag.Opportunity{background:#d1fadf;color:var(--opp)}.tag.On{background:#eef2f6;color:var(--muted)}
.tag.No{background:#f2f4f7;color:var(--muted)}section.at-a-glance p{font-size:16px}
.chart{width:100%;height:auto}.legend{font-size:12px;color:var(--muted);margin-top:4px}
.legend i{display:inline-block;width:10px;height:10px;border-radius:2px;margin:0 4px 0 12px;vertical-align:-1px}
@media print{body{background:#fff;font-size:12px}.wrap{max-width:none;padding:0}section,.kpi{break-inside:avoid}
section{border-color:#ccc}@page{margin:14mm}}
"""


def trend_svg(daily: dict, accent: str) -> str:
    cur, prior = daily.get("current") or [], daily.get("prior") or []
    if len(cur) < 2:
        return ""
    w, h, pad_l, pad_r, pad_b, pad_t = 820, 170, 60, 66, 24, 12
    n = len(cur)
    max_spend = max([d["spend"] for d in cur + prior] + [1])
    max_conv = max([d["conversions"] for d in cur + prior] + [1])
    bw = (w - pad_l - pad_r) / n

    def y(v, m):
        return pad_t + (h - pad_t - pad_b) * (1 - v / m)
    bars = "".join(f'<rect x="{pad_l + i * bw + bw * .15:.1f}" y="{y(d["spend"], max_spend):.1f}" width="{bw * .7:.1f}" '
                   f'height="{h - pad_b - y(d["spend"], max_spend):.1f}" fill="{accent}" opacity=".28">'
                   f'<title>{d["date"]}: {ad.money(d["spend"])}</title></rect>' for i, d in enumerate(cur))  # fmt: skip
    pts = " ".join(f"{pad_l + i * bw + bw / 2:.1f},{y(d['conversions'], max_conv):.1f}" for i, d in enumerate(cur))
    ppts = " ".join(f"{pad_l + i * bw + bw / 2:.1f},{y(d['conversions'], max_conv):.1f}" for i, d in enumerate(prior[:n]))
    labels = "".join(f'<text x="{pad_l + i * bw + bw / 2:.1f}" y="{h - 8}" font-size="11" fill="#616e7c" '
                     f'text-anchor="middle">{d["date"][5:]}</text>' for i, d in enumerate(cur) if n <= 14 or i % max(1, n // 10) == 0)  # fmt: skip
    axis = (f'<text x="{pad_l - 6}" y="{pad_t + 10}" font-size="11" fill="#616e7c" text-anchor="end">{ad.money(max_spend)}</text>'
            f'<text x="{pad_l - 6}" y="{h - pad_b}" font-size="11" fill="#616e7c" text-anchor="end">0</text>'
            f'<text x="{w - pad_r + 6}" y="{pad_t + 10}" font-size="11" fill="#027a48">{max_conv:.0f} conv.</text>'
            f'<text x="{w - pad_r + 6}" y="{h - pad_b}" font-size="11" fill="#027a48">0</text>')  # fmt: skip
    prior_line = f'<polyline points="{ppts}" fill="none" stroke="#9aa5b1" stroke-width="2" stroke-dasharray="5 4"/>' if prior else ""
    svg = (f'<svg class="chart" viewBox="0 0 {w} {h}" role="img" aria-label="Daily spend and conversions">{axis}{bars}'
           f'{prior_line}<polyline points="{pts}" fill="none" stroke="#027a48" stroke-width="2.5"/>{labels}</svg>')
    legend = (f'<div class="legend"><i style="background:{accent}"></i>Spend per day<i style="background:#027a48"></i>'
              f'Conversions per day' + ('<i style="background:#9aa5b1"></i>Conversions, previous period (same weekday '
                                        'order)' if prior else "") + '</div>')  # fmt: skip
    return f'<section class="trend"><h2>Day by day</h2>{svg}{legend}</section>'


def _inline(text: str) -> str:
    import html as _h
    import re as _re
    t = _h.escape(text)
    return _re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", t)


def _delta(cur, prior, lower_is_better=False, neutral=False):
    if cur is None or not prior:
        return "", ""
    d = cur / prior - 1
    txt = f"{'▲' if d > 0 else '▼' if d < 0 else '='} {abs(d) * 100:.0f}% vs previous"
    if neutral or not d:
        return txt, ""
    good = (d < 0) if lower_is_better else (d > 0)
    return txt, "good" if good else "bad"


def _table(rows: list[str]) -> str:
    import html as _h
    cells = [[c.strip() for c in r.strip().strip("|").split("|")] for r in rows if not set(r.replace("|", "").strip()) <= set("-: ")]
    if not cells:
        return ""
    head, body = cells[0], cells[1:]
    num = [all(re.match(r"^[-+$€£\d.,%x–]+( \([-+\d%]+\))?( CPM)?$|^–$", r[i]) for r in body if i < len(r)) for i in range(len(head))]
    th = "".join(f'<th class="{"n" if num[i] else ""}">{_inline(h)}</th>' for i, h in enumerate(head))
    trs = []
    for r in body:
        tds = []
        for i, c in enumerate(r):
            if i == len(head) - 1 and c in ("Critical", "Watch", "Opportunity", "On target", "No target"):
                c_html = f'<span class="tag {c.split()[0]}">{_h.escape(c)}</span>'
            else:
                c_html = _inline(c)
            tds.append(f'<td class="{"n" if i < len(num) and num[i] else ""}">{c_html}</td>')
        trs.append("<tr>" + "".join(tds) + "</tr>")
    return f"<div class='tw'><table><thead><tr>{th}</tr></thead><tbody>{''.join(trs)}</tbody></table></div>"


def to_html(lines, f, client, agency, accent=""):
    t, pt, per = f["totals"], f["prior_totals"] or {}, f["period"]
    tiles = [("Spend", ad.money(t["spend"]), *_delta(t["spend"], pt.get("spend"), neutral=True)),
             ("Conversions", f"{t['conversions']:.1f}", *_delta(t["conversions"], pt.get("conversions"))),
             ("Cost / conversion", ad.money(t["cpa"]), *_delta(t["cpa"], pt.get("cpa"), lower_is_better=True))]  # fmt: skip
    if t.get("roas"):
        tiles.append(("ROAS", f"{t['roas']:.2f}x", *_delta(t["roas"], pt.get("roas"))))
    c = f["counts"]
    tiles.append(("Campaigns", str(c["campaigns"]), f"{c['critical']} critical · {c['watch']} watch", ""))
    kpis = "".join(f'<div class="kpi"><div class="l">{l}</div><div class="v">{v}</div><div class="d {cls}">{d}</div></div>'
                   for l, v, d, cls in tiles)  # fmt: skip

    body, open_section, in_list, in_sub = [], False, False, False

    def close_lists():
        nonlocal in_list, in_sub
        if in_sub:
            body.append("</ul></li>")
            in_sub = False
        elif in_list:
            body.append("</li>")
        if in_list:
            body.append("</ul>")
            in_list = False

    started = False
    table_buf: list[str] = []
    for ln in lines + [""]:
        if ln.startswith("|"):
            table_buf.append(ln)
            continue
        if table_buf:
            close_lists()
            body.append(_table(table_buf))
            table_buf = []
        if ln.strip() == "---":
            break  # the closing disclaimer is in the footer
        if ln.startswith("## "):
            started = True
            close_lists()
            if open_section:
                body.append("</section>")
            title = ln[3:]
            key = title.split(" (")[0].split(" —")[0].lower().replace(" ", "-")
            if key == "summary":
                open_section = False
                continue
            if key == "by-platform" and f.get("daily"):
                body.append(trend_svg(f["daily"], accent or "#1d4ed8"))
            body.append(f'<section class="{key}"><h2>{_inline(title)}</h2>')
            open_section = True
        elif not started or ln.startswith("# ") or ln.startswith("**Period"):
            continue
        elif ln.startswith("  - "):
            if not in_sub:
                body.append("<ul>")
                in_sub = True
            body.append(f"<li>{_inline(ln[4:])}</li>")
        elif ln.startswith("- "):
            if not open_section:
                continue  # summary bullets are shown as tiles
            if in_sub:
                body.append("</ul></li>")
                in_sub = False
            elif in_list:
                body.append("</li>")
            if not in_list:
                body.append("<ul>")
                in_list = True
            body.append(f"<li>{_inline(ln[2:])}")
        elif ln.strip() in ("", "---"):
            continue
        elif open_section:
            close_lists()
            body.append(f"<p>{_inline(ln)}</p>")
    close_lists()
    if open_section:
        body.append("</section>")
    import html as _h
    title = f"Ad spend review — {client}" if client else "Ad spend review"
    prepared = f"Prepared by {_h.escape(agency)} · " if agency else ""
    css = CSS + (f":root{{--accent:{accent}}}" if re.match(r"^#[0-9a-fA-F]{3,8}$", accent or "") else "")
    return (f"<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,"
            f"initial-scale=1'><title>{_h.escape(title)}</title><style>{css}</style></head><body><div class='wrap'>"
            f"<header><h1>{_h.escape(title)}</h1><div class='sub'>{per['from']} to {per['to']} ({per['days']} days) · compared "
            f"with {per['compared_with']['from']} to {per['compared_with']['to']}</div></header><div class='kpis'>{kpis}</div>"
            + "".join(body) +
            f"<footer>{prepared}Findings are computed from the ad platform exports with fixed thresholds against each "
            "campaign's own targets. Before/after comparisons are a rough read, not proof of cause. No changes were made "
            "in the ad accounts.</footer></div></body></html>")  # fmt: skip


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--findings", required=True)
    p.add_argument("--client", default="")
    p.add_argument("--out", required=True)
    p.add_argument("--format", choices=["md", "html"], default="", help="Default: from the --out extension")
    p.add_argument("--agency", default="", help="HTML: shown as 'Prepared by'")
    p.add_argument("--accent", default="", help="HTML: brand colour as #hex, e.g. #0f766e")
    a = p.parse_args()

    f = json.loads(Path(a.findings).read_text(encoding="utf-8"))
    per, t, pt, c = f["period"], f["totals"], f["prior_totals"] or {}, f["counts"]
    L = [f"# Ad spend review{' — ' + a.client if a.client else ''}", "",
         f"**Period:** {per['from']} to {per['to']} ({per['days']} days), compared with {per['compared_with']['from']} to "
         f"{per['compared_with']['to']}.", "",
         "## Summary", "",
         f"- **Spend:** {ad.money(t['spend'])}{change(t['spend'], pt.get('spend'), neutral=True)}",
         f"- **Conversions:** {t['conversions']:.1f}{change(t['conversions'], pt.get('conversions'))}",
         f"- **Cost per conversion:** {ad.money(t['cpa'])}{change(t['cpa'], pt.get('cpa'), lower_is_better=True)}"]  # fmt: skip
    if t.get("roas"):
        L.append(f"- **ROAS:** {t['roas']:.2f}x{change(t['roas'], pt.get('roas'))}")
    L += [f"- **Campaigns:** {c['campaigns']} — {c['critical']} critical, {c['watch']} watch, {c['opportunity']} "
          f"opportunit{'y' if c['opportunity'] == 1 else 'ies'}, {c['on_target']} on target"
          + (f", {c['no_target']} without a target" if c.get("no_target") else ""), ""]  # fmt: skip
    L += ["## At a glance", ""]
    for sentence in at_a_glance(f):
        L += [sentence, ""]

    for sev, title in (("critical", "Critical"), ("watch", "Watch"), ("opportunity", "Opportunities")):
        items = [x for x in f["findings"] if x["severity"] == sev]
        L += [f"## {title} ({len(items)})", ""]
        if not items:
            L += ["None.", ""]
            continue
        for x in items:
            L.append(f"- **{x['campaign_name']}** ({label(x['platform'])}): {x['message']}")
            L.append(f"  - Next step: {NEXT_STEP.get(x['metric'], 'Review manually.')}")
        L.append("")

    plats = f.get("platforms") or []
    if plats:
        L += ["## By platform", "", "| Platform | Spend | Share | Conversions | Cost / conv. | ROAS | Spend vs prev. | Conv. vs prev. |",
              "|---|---|---|---|---|---|---|---|"]  # fmt: skip
        for r in plats:
            pr = r.get("prior") or {}
            L.append(f"| {label(r['platform'])} | {ad.money(r['spend'])} | {r['share'] * 100:.0f}% | {r['conversions']:.1f} | "
                     f"{ad.money(r['cpa']) if r['cpa'] else '–'} | {format(r['roas'], '.2f') + 'x' if r['roas'] else '–'} | "
                     f"{pct_change(r['spend'], pr.get('spend'))} | {pct_change(r['conversions'], pr.get('conversions'))} |")  # fmt: skip
        L.append("")
    camps = f.get("campaigns") or []
    if camps:
        L += ["## Campaigns", "", "Changes in brackets are against the previous period.", "",
              "| Campaign | Spend | Conversions | Cost / conv. or ROAS | Target | Status |", "|---|---|---|---|---|---|"]  # fmt: skip
        for cp in sorted(camps, key=lambda x: -x["spend"]):
            pr = cp.get("prior") or {}
            if cp.get("goal") == "roas":
                eff = f"{cp['roas']:.2f}x" if cp.get("roas") else "–"
                tgt = f"{cp['target_roas']:.2f}x" if cp.get("target_roas") else "–"
            elif cp.get("goal") == "awareness":
                eff = f"{ad.money(cp['cpm'])} CPM" if cp.get("cpm") else "–"
                tgt = f"{ad.money(cp['target_cpm'])} CPM" if cp.get("target_cpm") else "–"
            else:
                eff = ad.money(cp["cpa"]) if cp.get("cpa") else "–"
                tgt = ad.money(cp["target_cpa"]) if cp.get("target_cpa") else "–"
            sp, cv = pct_change(cp["spend"], pr.get("spend")), pct_change(cp["conversions"], pr.get("conversions"))
            L.append(f"| **{cp['campaign_name']}** · {label(cp['platform'])} | {ad.money(cp['spend'])}"
                     f"{' (' + sp + ')' if sp != '–' else ''} | {cp['conversions']:.1f}{' (' + cv + ')' if cv != '–' else ''} | "
                     f"{eff} | {tgt} | {status_of(cp, f['findings'])} |")  # fmt: skip
        L.append("")
    split = [cp for cp in camps if cp.get("placements")]
    if split:
        names = sorted({r["placement"] for cp in split for r in cp["placements"]})
        title = " vs ".join(n.replace("_", " ").title() for n in names[:3]) if len(names) <= 3 else "Placements"
        L += [f"## {title}", "", "| Campaign | Placement | Spend | Share | Conversions | Cost / conv. | ROAS |", "|---|---|---|---|---|---|---|"]
        for cp in split:
            for r in cp["placements"]:
                L.append(f"| {cp['campaign_name']} | {r['placement'].replace('_', ' ').title()} | {ad.money(r['spend'])} | "
                         f"{r['share'] * 100:.0f}% | {r['conversions']:.1f} | {ad.money(r['cpa']) if r['cpa'] else '–'} | "
                         f"{format(r['roas'], '.2f') + 'x' if r['roas'] else '–'} |")  # fmt: skip
        L.append("")
    if f["data_notes"]:
        L += ["## Data notes", ""] + [f"- {n}" for n in f["data_notes"]] + [""]
    L += ["---", "Findings are computed from the platform exports with fixed thresholds; before/after comparisons are a "
          "rough read, not proof of cause."]  # fmt: skip

    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    fmt_ = a.format or ("html" if out.suffix.lower() in (".html", ".htm") else "md")
    if fmt_ == "html":
        out.write_text(to_html(L, f, a.client, a.agency, a.accent), encoding="utf-8")
    else:
        out.write_text("\n".join(L), encoding="utf-8")
    ad.emit({"report": str(out), "lines": len(L)})


if __name__ == "__main__":
    main()
