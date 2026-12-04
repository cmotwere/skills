# Agent skills by Charles Otwere

[![skills.sh](https://skills.sh/b/cmotwere/skills)](https://skills.sh/cmotwere/skills)

Open-source [Agent Skills](https://agentskills.io) (the `SKILL.md` format) for Claude Code,
claude.ai, Codex, Cursor and other agents that support it. Each skill turns a real business
workflow into rules that code checks, so the results are predictable and testable, not guessed.

Install any skill with one command:

```bash
npx skills add cmotwere/skills --skill <skill-name>
```

## Skills

| Skill | What it does |
|---|---|
| [ad-spend-review](skills/ad-spend-review) | Checks Google Ads, Meta and Microsoft Ads campaigns against your own targets from CSV exports and writes a client-ready report. Read-only: it never changes an ad account. |

More skills are on the way.

---

## ad-spend-review

```bash
npx skills add cmotwere/skills --skill ad-spend-review
```

Checks your Google Ads, Meta and Microsoft Ads campaigns against your own targets and writes a
client-ready report, from the CSV exports you can already download.
**No API access, no ad account logins, and it never changes anything in your accounts.**

### What it checks

- **Cost per lead or sale against target** for every campaign, with thresholds tied to each
  campaign's own target, so the same rules work for a $5 lead and a $500 lead.
- **Return on ad spend** against target, for e-commerce.
- **Overspending** beyond the daily budget.
- **Broken conversion tracking**: a sudden conversion drop is flagged as a tracking problem first,
  so you don't cut a campaign that's actually working.
- **Creative fatigue** on Meta: people seeing the same ad too often while clicks fall.
- **Hidden winners**: campaigns beating target but held back by budget.
- **Awareness campaigns**, judged on reach cost and frequency rather than conversions.

Industry presets: lead generation, local services, e-commerce, B2B / high-ticket and SaaS free
trials. The scripts need only Python 3.9+, with no extra packages.

### Try it in 30 seconds

```bash
python skills/ad-spend-review/scripts/selftest.py
```

It reviews a bundled sample dental practice with planted problems and shows each one being found
(9/9 checks).

### Example

Ask Claude: *"Review last week's ad spend for Bright Smile Dental. The exports are in
clients/bright-smile/exports."* It imports the files, runs the checks, and writes a report like
this (excerpt from the bundled sample):

```
Summary
- Spend: $3,861.18 (▲ 9% vs previous period)
- Conversions: 75.6 (▼ 27%, worse)
- Cost per conversion: $51.07 (▲ 50%, worse)

Critical (3)
- Meta - Retargeting: Conversions dropped 100% (22.0 -> 0.0) vs the previous 7 days.
  A drop this sharp is often a tracking break, not a real performance change.
  Next step: Check tracking/pixel setup before assuming this is a real performance change.
- Performance Max - New Patients: Spent $943.76 against a $700.00 budget (35% over).
  Next step: Confirm the daily budget cap is set correctly on the platform.
- Search - Dental Implants: CPA is $211.74, 76% above target ($120.00).
  Next step: Review targeting and search terms/placements for this campaign.

Opportunities (2)
- Search - Emergency Dentist: Beating target (CPA $39.83) while using 98% of budget:
  likely held back by budget.
```

The same report is also written as a client-ready HTML page with your agency's name on it.

### Other ways to install

- **Claude Code (manual):** copy [`skills/ad-spend-review/`](skills/ad-spend-review) to
  `~/.claude/skills/ad-spend-review/` (or your project's `.claude/skills/`), then ask Claude to
  "review my ad spend".
- **claude.ai:** zip the `skills/ad-spend-review` folder and upload it under
  Settings → Capabilities → Skills.

Then follow its `SKILL.md`: set up a client, drop the exports into its `exports/` folder, and run
the review. `references/exporting.md` shows exactly which reports to download from each platform.

---

## About

Built by [Charles Otwere](https://charlesotwere.com), full-stack Django developer and M.S.
Computer Information Systems & Business Analytics student at West Texas A&M University, with a
decade in marketing, sales and product development before software.

## License

MIT. See [LICENSE](LICENSE).
