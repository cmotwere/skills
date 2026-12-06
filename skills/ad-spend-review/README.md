# ad-spend-review

**A weekly ad review you can send to a client.** Checks campaigns on Google, Meta (Facebook and Instagram),
Microsoft, TikTok, LinkedIn, Pinterest, Snapchat, X, Reddit and Amazon Ads against each campaign's own targets,
from the CSV exports you can already download, and writes a client-ready report.

**Best for:** freelance marketers and small agencies managing several clients · business owners running
their own ads · anyone who wants a consistent weekly check instead of eyeballing dashboards

![Example report](../../docs/images/ad-spend-review.png)

## Install

```bash
npx skills add cmotwere/skills --skill ad-spend-review
```

Or copy this folder into `~/.claude/skills/ad-spend-review/` (Claude Code), or zip it and upload it in claude.ai
under Settings → Capabilities → Skills. Needs Python 3.9 or newer; no packages to install.

Check it works on your machine: `python scripts/selftest.py` should print **25/25 checks passed**.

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
- **Weak placements:** Instagram costing far more per result than Facebook (or the other way round)
- **Hidden winners:** campaigns beating target but held back by budget
- **Awareness campaigns**, judged on reach cost and frequency rather than conversions
- **Change over time:** every number against the previous period, or the same weeks last year for seasonal businesses

**15 industry presets:** retail, e-commerce, restaurants, real estate, auto dealers, healthcare, education,
legal, hospitality, fitness, nonprofits, local services, general lead gen, B2B / high-ticket and SaaS free trials.
They set how much evidence is needed and which searches count as junk (for a school, "course" is a buyer word;
for a plumber it isn't). No made-up industry benchmarks: you set each client's targets.

## What you get

A Markdown report and a client-ready HTML page with your agency's name and colour on it: summary tiles,
a plain-English "at a glance", Critical, Watch and Opportunities with a next step each, a day-by-day chart
against the previous period, and tables by platform, by campaign and Facebook vs Instagram. Prints cleanly to PDF.

See real ones, made from the bundled synthetic samples:
- [examples/sample_review.html](examples/sample_review.html) · [.md](examples/sample_review.md): a dental practice on Google and Meta
- [examples/multi_platform_review.html](examples/multi_platform_review.html) · [.md](examples/multi_platform_review.md): a home-goods retailer on eight platforms

`references/exporting.md` walks through the export for each platform, including the Instagram split.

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
