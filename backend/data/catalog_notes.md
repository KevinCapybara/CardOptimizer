# Catalog notes (2026-12-04.5card.1)

This is a five-card hackathon catalog. It is not an official nationwide ranking.

Popularity proxy: issuer scale (JPMorgan Chase, American Express, Citi, Wells Fargo), mainstream US consumer availability, and coverage of grocery, dining, gas or travel, and flat-rate general spend.

Scoring notes:

- Category rates are total headline rates. Use the best matching rule. A rule with `categories: []` is the base fallback.
- Rules in `primary_earn` are alternatives, not amounts to add together.
- Chase Sapphire Preferred `point_value_usd` of `0.01` is a demo cash-equivalent assumption. Chase says redemption values vary. Do not treat it as a cardholder balance.
- Cash-back cards use `point_value_usd` `1.00`. Freedom Unlimited cash back is tracked as points at 100 points per $1, which is the same cash-back math.
- Citi Double Cash headline 2% is 1% when you buy plus 1% as you pay. The Citi Travel portal bonus was left out because it is not a general travel rate.
- Sapphire Preferred grocery is online only and excludes Target, Walmart, and wholesale clubs.
- Blue Cash Preferred grocery is U.S. supermarkets only. Superstores, convenience stores, warehouse clubs, and meal-kit delivery are not grocery. The 6% select-streaming rate was omitted because the provider list was not confirmed here.
- Sapphire Preferred streaming, vacation-home, Lyft, and Peloton bonuses were omitted. EV charging is stated at 3X with gas but is not given its own category.
