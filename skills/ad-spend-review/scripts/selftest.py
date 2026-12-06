#!/usr/bin/env python3
"""Self-test: runs the review on the two bundled samples in a temporary folder and checks that
every planted problem is found. Takes a few seconds.

  1. assets/sample/        a dental practice on Google Ads and Meta (lead_gen preset)
  2. assets/sample/multi/  a home-goods retailer on Meta (with a Facebook/Instagram split), TikTok,
                           LinkedIn, Pinterest, Snapchat, X, Reddit and Amazon Ads (retail preset)

It also checks that every industry preset loads and only uses known threshold names.

Usage:
  python selftest.py            # prints PASS/FAIL per check; exit code 0 when all pass
  python selftest.py --keep     # keep the temporary client folder to look at the reports
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SAMPLE = HERE.parent / "assets" / "sample"


def sh(*args):
    r = subprocess.run([sys.executable, *map(str, args)], capture_output=True, text=True, encoding="utf-8")
    if r.returncode:
        print(r.stderr or r.stdout)
        sys.exit(f"selftest: {args[0]} failed")
    return json.loads(r.stdout[r.stdout.index("{"):])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--keep", action="store_true")
    a = ap.parse_args()
    tmp = Path(tempfile.mkdtemp(prefix="adreview_selftest_"))
    client = tmp / "bright-smile"
    sh(HERE / "setup_client.py", "--dir", client, "--name", "Bright Smile Dental", "--preset", "lead_gen",
       "--brand", "bright smile", "--agency", "Selftest Agency")  # fmt: skip
    shutil.copy(SAMPLE / "targets.csv", client / "client" / "targets.csv")
    for f in ("google_ads_campaigns.csv", "meta_ads_campaigns.csv"):
        shutil.copy(SAMPLE / f, client / "exports" / f)
    res = sh(HERE / "run_review.py", "--client-dir", client, "--from", "2026-10-22", "--to", "2026-10-28")

    findings = json.loads((client / "work" / "findings_2026-10-28.json").read_text(encoding="utf-8"))["findings"]
    has = lambda camp, metric, sev=None: any(  # noqa: E731
        x["campaign_name"] == camp and x["metric"] == metric and (sev is None or x["severity"] == sev) for x in findings)
    html = (client / "out" / "2026-10-28_review.html").read_text(encoding="utf-8")

    checks = [
        ("imports: 2 files read", len([i for i in res["imported"] if "error" not in i]) == 2),
        ("tracking: Retargeting conversion drop is critical", has("Meta - Retargeting", "conversion_drop", "critical")),
        ("overspend: Performance Max spend pace is critical", has("Performance Max - New Patients", "spend_pace", "critical")),
        ("CPA: Dental Implants over target is critical", has("Search - Dental Implants", "cpa", "critical")),
        ("fatigue: Whitening Offer flagged", has("Meta - Whitening Offer", "fatigue")),
        ("fatigued campaign is not called an opportunity", not has("Meta - Whitening Offer", "winner")),
        ("winner: Emergency Dentist is an opportunity", has("Search - Emergency Dentist", "winner", "opportunity")),
        ("report: HTML written with agency name", "Prepared by Selftest Agency" in html and "Critical (3)" in html),
        ("report: no proposal section (review only)", "Proposed changes" not in html),
    ]  # fmt: skip
    checks += multi_platform_checks(tmp) + preset_checks()
    for name, ok in checks:
        print(f"{'PASS' if ok else 'FAIL'}  {name}")
    passed = sum(ok for _, ok in checks)
    print(f"\n{passed}/{len(checks)} checks passed.")
    if a.keep:
        print(f"Client folder kept at: {client}")
    else:
        shutil.rmtree(tmp, ignore_errors=True)
    sys.exit(0 if passed == len(checks) else 1)


def multi_platform_checks(tmp: Path) -> list[tuple[str, bool]]:
    client = tmp / "juniper-lane"
    sh(HERE / "setup_client.py", "--dir", client, "--name", "Juniper Lane Home", "--preset", "retail",
       "--brand", "juniper lane", "--agency", "Selftest Agency", "--accent", "#2f6f5e")  # fmt: skip
    multi = SAMPLE / "multi"
    shutil.copy(multi / "targets.csv", client / "client" / "targets.csv")
    for f in multi.glob("*.csv"):
        if f.name != "targets.csv":
            shutil.copy(f, client / "exports" / f.name)
    res = sh(HERE / "run_review.py", "--client-dir", client, "--from", "2026-11-10", "--to", "2026-11-16")
    plat = {i["file"]: i.get("platform") for i in res["imported"]}
    ev = json.loads((client / "work" / "findings_2026-11-16.json").read_text(encoding="utf-8"))
    findings = ev["findings"]
    has = lambda camp, metric, sev=None: any(  # noqa: E731
        x["campaign_name"] == camp and x["metric"] == metric and (sev is None or x["severity"] == sev) for x in findings)
    html = (client / "out" / "2026-11-16_review.html").read_text(encoding="utf-8")
    md = (client / "out" / "2026-11-16_review.md").read_text(encoding="utf-8")
    c = ev["counts"]
    expected = {"custom_report_2026-11-17.csv": "tiktok_ads", "ads_report.csv": "pinterest_ads",
                "campaign_performance_report.csv": "linkedin_ads", "meta_ads_by_platform.csv": "meta_ads",
                "snapchat_campaigns.csv": "snapchat_ads", "x_twitter_campaigns.csv": "x_ads",
                "reddit_ads_campaigns.csv": "reddit_ads", "amazon_sponsored_products_campaign_report.csv": "amazon_ads"}
    sys.path.insert(0, str(HERE))
    import normalize_export as ne  # noqa: E402
    return [
        ("multi: 8 platforms detected (from headers or file names)", all(plat.get(k) == v for k, v in expected.items())),
        ("multi: LinkedIn title rows skipped", any(c_["platform"] == "linkedin_ads" for c_ in ev["campaigns"])),
        ("multi: file name 'snapshot.csv' is not taken for Snapchat", ne.platform_from_filename("snapshot.csv") is None),
        ("multi: Facebook/Instagram split imported", (client / "work" / "placement_split.csv").exists()),
        ("multi: Instagram placement gap flagged", has("Meta - Holiday Catalog", "placement_gap", "watch")),
        ("multi: Snapchat tracking break is critical", any(x["metric"] == "tracking_break" and x["platform"] == "snapchat_ads"
                                                            and x["severity"] == "critical" for x in findings)),
        ("multi: TikTok ROAS under target is critical", has("TikTok - Cozy Living Spark Ads", "roas", "critical")),
        ("multi: Pinterest is an opportunity", has("Pinterest - Shopping Pins", "winner", "opportunity")),
        ("multi: X awareness campaign judged on CPM, not flagged", not any(x["campaign_name"].startswith("X -") for x in findings)),
        ("multi: each campaign counted once", c["critical"] + c["watch"] + c["opportunity"] + c["on_target"]
                                              + c["no_target"] == c["campaigns"] == 9),
        ("multi: report has platform, campaign and placement tables", all(s in md for s in
                                              ("## By platform", "## Campaigns", "## Facebook vs Instagram"))),
        ("multi: HTML has the day-by-day chart and accent colour", "<svg" in html and "#2f6f5e" in html),
        ("multi: platform names are readable", "Snapchat" in md and "snapchat_ads" not in md),
    ]  # fmt: skip


def preset_checks() -> list[tuple[str, bool]]:
    sys.path.insert(0, str(HERE))
    import ad_common as ad  # noqa: E402
    presets = sorted(p.stem for p in ad.PRESETS_DIR.glob("*.json"))
    problems = []
    for name in presets:
        cfg = ad.load_preset(name)
        for key in ("_preset", "_label", "_description", "_review_days", "_goal"):
            if key not in cfg:
                problems.append(f"{name}: missing {key}")
        if cfg.get("_preset") != name or cfg.get("_goal") not in ("cpa", "roas"):
            problems.append(f"{name}: bad _preset/_goal")
        for key, val in cfg.items():
            if key.startswith("_"):
                continue
            if key not in ad.DEFAULT_THRESHOLDS:
                problems.append(f"{name}: unknown setting {key}")
            elif isinstance(val, dict) and key != "junk_words":
                problems += [f"{name}: unknown {key}.{k}" for k in val if k not in ad.DEFAULT_THRESHOLDS[key]]
    if problems:
        print("\n".join(problems))
    edu = ad.junk_words(ad.load_preset("education"))
    return [
        (f"presets: all {len(presets)} load and use known settings", not problems and len(presets) >= 15),
        ("presets: education doesn't treat 'course' or 'degree' as junk", "course" not in edu and "degree" not in edu),
        ("presets: retail doesn't treat 'free' as junk (free shipping)", "free" not in ad.junk_words(ad.load_preset("retail"))),
    ]


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):  # print UTF-8 even on a cp1252 Windows console
        sys.stdout.reconfigure(encoding="utf-8")
    main()
