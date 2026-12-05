# ad-spend-review

**A weekly ad review you can send to a client.** Checks Google Ads, Meta and Microsoft Ads campaigns against
each campaign's own targets, from the CSV exports you can already download, and writes a client-ready report.

**Best for:** freelance marketers and small agencies managing several clients · business owners running
their own ads · anyone who wants a consistent weekly check instead of eyeballing dashboards

![Example report](../../docs/images/ad-spend-review.png)

## Install

```bash
npx skills add cmotwere/skills --skill ad-spend-review
```

Or copy this folder into `~/.claude/skills/ad-spend-review/` (Claude Code), or zip it and upload it in claude.ai
under Settings → Capabilities → Skills. Needs Python 3.9 or newer; no packages to install.

Check it works on your machine: `python scripts/selftest.py` should print **9/9 checks passed**.

## Ask it

- *"Review last week's ad spend for Bright Smile Dental."*
- *"Which campaigns are wasting money?"*
- *"Set up a new client for weekly reviews."*

## What it checks

- **Cost per lead or sale against target**, with thresholds tied to each campaign's own target, so the same rules work for a $5 lead and a $500 lead
- **Return on ad spend** against target, for e-commerce
- **Overspending** beyond the budget
- **Broken conversion tracking:** a sudden drop is flagged as a tracking problem first, so you don't cut a campaign that's actually working
- **Creative fatigue** on Meta: people seeing the same ad too often while clicks fall
- **Hidden winners:** campaigns beating target but held back by budget
- **Awareness campaigns**, judged on reach cost and frequency rather than conversions

Presets: lead generation, local services, e-commerce, B2B / high-ticket and SaaS free trials.

## What you get

A Markdown report and a client-ready HTML page with your agency's name on it: summary with
period-over-period change, then Critical, Watch and Opportunities, each with a next step.
See real ones: [examples/sample_review.html](examples/sample_review.html) ·
[examples/sample_review.md](examples/sample_review.md) (a sample dental practice with planted problems).

`references/exporting.md` shows exactly which reports to download from each platform.

## What it never does

No API access, no ad account logins, and it never changes anything in your ad accounts.

## Folder layout

```
ad-spend-review/
├── SKILL.md        instructions the agent follows
├── README.md       this page
├── scripts/        the code, including selftest.py
├── references/     detailed rules and how-tos the agent reads when needed
├── assets/         sample inputs used by the self-test
└── examples/       real output generated from the samples
```

---

Part of [cmotwere/skills](https://github.com/cmotwere/skills). MIT licensed. Issues and suggestions welcome.
