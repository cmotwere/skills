---
name: ad-spend-review
description: Weekly ad spend health check from report exports, with no API access, for Google, Meta (Facebook and Instagram), Microsoft, TikTok, LinkedIn, Pinterest, Snapchat, X, Reddit and Amazon Ads. Flags campaigns over target CPA/ROAS, overspending, conversion tracking breaks, creative fatigue, weak placements, expensive awareness reach and under-funded winners, compares with the previous period or last year, and produces a client-ready HTML report. Industry presets for retail, e-commerce, restaurants, real estate, auto dealers, healthcare, education, legal, hospitality, fitness, nonprofits, local services, lead gen, B2B and SaaS. Use when asked to check ad performance, audit campaigns against targets, or write an ads report.
---

# Ad spend review

This skill **reads and reports, it never acts.** It imports ad platform exports, checks every
campaign against its own targets with fixed rules, and writes a client-ready report. Nothing is
changed in any ad account.

The two principles:
1. **Code decides what's a problem.** Thresholds are multipliers of each campaign's own target,
   kept in the client's `thresholds.json` (from an industry preset), so results are predictable,
   testable and auditable.
2. **Claude explains, it doesn't invent.** Every number you show comes from the report or the
   JSON files in `work/`. Never estimate savings or results the scripts didn't compute.

The scripts in `scripts/` need only the Python 3.9+ standard library. Each one prints a JSON
summary: read it and tell the person what matters. First time on a machine? Run
`python scripts/selftest.py`. It reviews the two bundled samples (a dental practice on Google and Meta, and a retailer on eight
platforms) and should print 25/25 checks passed.

## 1. Set up the client (once)

Ask the person:
- What the business sells, and which **preset** fits (`references/presets.md`, or
  `setup_client.py --list-presets`): `retail`, `ecommerce`, `restaurants`, `real_estate`,
  `auto_dealers`, `healthcare`, `education`, `legal`, `hospitality`, `fitness`, `nonprofit`,
  `local_services`, `lead_gen`, `b2b` or `saas_trial`. Read the preset's `_notes` to the person:
  some carry platform rules (housing ads, health-data privacy) worth checking.
- The agency or person name to put on the report.
- For each campaign: its **goal** (`cpa` for leads or bookings, `roas` for revenue, `awareness`
  for reach), its target, and its daily budget. If they don't know their target CPA, help them
  estimate it (`references/exporting.md`) and say it's a starting point.

```bash
python scripts/setup_client.py --dir clients/<slug> --name "<Business>" --preset retail \
    --agency "<agency name>" --accent "#2f6f5e" --campaigns "Search - Brand,Meta - Catalog,TikTok - Spark"
```

Then fill in `clients/<slug>/client/targets.csv` together with the person.

## 2. Get the exports

Ask for the campaign exports described in `references/exporting.md` (step by step for each
platform), **broken down by day** and covering the review period plus the period before it, and
save them in `clients/<slug>/exports/`. One file per platform; naming it after the platform
(`tiktok_campaigns.csv`) makes detection certain.

For Meta, ask for the **Platform** breakdown too (Breakdown → By delivery → Platform). That's how
Instagram is reviewed separately from Facebook.

## 3. Run the review

```bash
python scripts/run_review.py --client-dir clients/<slug>
```

This imports the exports (safe to re-run), evaluates the period (the preset's length, ending on
the last day in the data), and writes `out/<date>_review.md` and a client-ready
`out/<date>_review.html`: summary tiles, a plain-English "at a glance", findings with next steps,
a day-by-day chart against the previous period, and tables by platform, by campaign (with change
vs the previous period) and, when Meta has the Platform breakdown, Facebook vs Instagram.

Options:
- `--from/--to` sets a specific period.
- `--compare-from/--compare-to` compares with the same weeks last year, for seasonal
  businesses.

If an import fails or `missing_columns` lists conversions, run
`python scripts/normalize_export.py --input <file> --show-columns`, then fix the column with
`--mapping '{"conversions": "Leads"}'`. A review without conversions is only a spend report.
Say so rather than pretend.

## 4. Present

- **Check the `data_notes`**: missing targets, missing days, no prior period, and "low
  confidence" items limit what can be said. Say so plainly.
- **Lead with the 2–3 things that matter most**, in this order: tracking, then overspend and
  cost, then opportunities.
- Hand over the HTML report. It's the client-facing deliverable.

## Out of scope

This skill reviews and reports. It does not do the following, so if the person asks, say it is
outside what the skill covers and don't improvise them from the data:
- search-term analysis or negative keyword suggestions
- specific change proposals such as budget moves
- tracking whether past changes worked

## Don'ts

- Don't change anything in an ad account, even if tools for it are connected.
- Don't judge a campaign whose tracking is in doubt, or call for cuts on low-confidence numbers.
- Don't state projections ("this will save $X/month") the scripts didn't compute.
