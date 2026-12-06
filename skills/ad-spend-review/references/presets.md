# Industry presets

Pick the preset that matches how the business makes money. It sets the review length, how much
evidence is needed before calling something a problem, how quickly search terms count as
waste, and which words mean "not a buyer". Everything is written into the client's
`thresholds.json`, so you can still tune it per client afterwards.

```bash
python scripts/setup_client.py --list-presets
python scripts/setup_client.py --dir clients/<slug> --name "<Business>" --preset <preset> --brand "<brand words>" --agency "<your agency>"
```

| preset | for | review | goal | what's different |
|---|---|---|---|---|
| `lead_gen` | any service business getting forms, calls or bookings, when no closer preset fits | 7 days | cpa | the default thresholds |
| `local_services` | small local businesses on Google Search / Local Services: plumbers, HVAC, roofers, cleaners, salons, auto repair (home services go here) | 7 days | cpa | waste is flagged sooner (small budgets); apprentice, wholesale and parts store count as junk |
| `ecommerce` | online stores judged on revenue | 7 days | roas | more room before a search term counts as waste (shoppers browse); **"free" is not junk** (free shipping); "used" and "repair" are |
| `retail` | shops selling in store and online: clothing, electronics, furniture, grocery, specialty | 7 days | roas | like ecommerce, plus wholesale/supplier/dropshipping searches are junk; reminds you to count store visits |
| `restaurants` | restaurants, cafes, bars, takeaways, catering | 7 days | cpa | small budgets, so waste and zero-conversion alerts fire sooner; recipe and "how to make" searches are junk |
| `real_estate` | agents, brokerages, developers, property managers | 14 days | cpa | needs fewer leads to judge; licence, exam and agent-salary searches are junk; reminds you about housing ad rules |
| `auto_dealers` | new and used car, motorcycle and RV dealers | 7 days | cpa | parts, salvage, manuals and toy/model searches are junk; keep sales and service targets separate |
| `healthcare` | clinics, dentists, physio, chiropractic, optometry, med spas | 7 days | cpa | medical-school, nursing and job searches are junk; reminds you about health-data privacy in tracking |
| `education` | schools, colleges, bootcamps, online courses, tutoring | 14 days | cpa | **school, course, degree, training and certification are NOT junk**; login, portal and homework searches are |
| `legal` | law firms: injury, family, immigration, criminal, estate | 14 days | cpa | expensive leads, so the evidence bar is lower; law-school, LSAT, paralegal and legal-aid searches are junk |
| `hospitality` | hotels, B&Bs, holiday rentals, tours, attractions, venues | 7 days | roas | "for sale", management-company and franchise searches are junk; booking lag noted |
| `fitness` | gyms, studios, personal trainers, fitness apps | 7 days | cpa | **"free" is not junk** (free trial, free class); certification, home-workout and used-equipment searches are |
| `nonprofit` | charities and nonprofits: donations, sign-ups, volunteers | 14 days | roas | **"free" is not junk**; CEO-salary and 990 lookups are; donation campaigns use ROAS, sign-ups use CPA |
| `b2b` | long sales cycles and expensive leads: software sales, consulting, manufacturing, high-ticket services | 30 days | cpa | needs less volume to judge, conversion drops must be bigger to alarm, and words like "what is", "examples" and "student" are junk |
| `saas_trial` | software with free trials or freemium sign-ups | 14 days | cpa | **"free" is not junk** (free trial); crack, torrent, login and cancel are |

The presets change *how much evidence* is needed and *which searches count as junk*. They
don't contain industry benchmark CPAs or ROAS figures: every business sets its own targets in
`targets.csv`, because averages from someone else's accounts are a poor yardstick for yours.

## Choosing when it's not obvious

- **A business that both sells online and takes leads**, such as a furniture store with
  showroom bookings: use `ecommerce` and set lead-generating campaigns to `goal=cpa` in
  targets.csv. Goals are per campaign, and the preset only sets defaults.
- **Seasonal businesses** (pools, tax prep, holiday retail): use the closest preset and
  compare with the same period last year during peaks:
  `run_review.py --from 2026-06-01 --to 2026-06-07 --compare-from 2025-06-02 --compare-to 2025-06-08`.
- **Brand awareness campaigns**, in any preset: set `goal=awareness` with `target_cpm` (cost per
  1,000 impressions) and `max_frequency` in targets.csv. They are judged on reach cost and
  frequency, and are left out of the conversion and tracking checks.
- **Very small budgets** (under about $20/day per campaign): problems will mostly show as "low
  confidence". That's honest. Review monthly instead (`--from`/`--to` over 30 days).

## The low-confidence rule (all presets)

A CPA or ROAS problem is only marked **critical**, and only gets a budget cut, when there's
enough evidence. For CPA goals, the spend must have been enough to buy at least
`min_conversions_for_judgment` conversions at target (10 for lead_gen). Below that it's
**watch (low confidence)** and the proposal is to review, not cut.

The rule uses spend, not actual conversions, on purpose. A failing campaign has few
conversions *because* it's failing, so counting actual conversions would hide exactly the
campaigns that are wasting money.
