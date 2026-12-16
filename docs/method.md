# P50 method — run-book

## Question

"Which channels actually make money, where does the funnel leak,
and can I trust the numbers my ad platforms show me?"

## Definitions (used identically in Python, SQL, workbook, PDF)

- **Funnel:** sessions → product views → add to cart → checkout
  start → orders (paid). One row per date × channel × device.
- **Stage rate** = next stage ÷ this stage; **drop-off** = 1 − rate.
- **Conversion rate (CR)** = orders ÷ sessions, with a **Wilson 95%
  confidence interval** (correct for small rates; a normal interval
  can go below 0 for TikTok's 0.68%).
- **Net revenue** = gross − refunds. Every revenue headline, AOV and
  ROAS in this pack is net. Gross is shown only to reconcile.
- **CAC** = spend ÷ orders, **paid channels only**. Unpaid channels
  show `n/a`, never 0 (0 would claim customers are free; staff time
  and content are real costs this data does not carry).
- **ROAS (net)** = net revenue ÷ spend. Below 1 = losing money
  before product cost. Above 1 is necessary, not sufficient, for
  profit (product, delivery, COD and staff costs are outside).
- **Cost per stage** = spend ÷ stage count (session/view/cart/
  checkout/order) — shows where paid traffic gets expensive.

## Attribution rule

**Last-click, store-recorded orders are the truth.** Platform
dashboards each claim conversions in their own window (Meta 7-day
click, Google data-driven, TikTok 7-day, …), so summing platform
claims double-counts orders touched by two platforms. In this
SAMPLE the claims overstate paid orders by 19.8% (TikTok +36.5%).
Claims are measured and reported, never added into funnel totals.
Last-click has its own bias — it understates assist channels
(e.g. TikTok views that later buy via search) — stated as a limit,
not hidden.

## Statistics

- **Chi-square test** of channel (6) × converted (yes/no), df = 5:
  are channel conversion differences real or noise?
- **Two-proportion z-tests** for named pairs (best vs worst,
  Google vs Meta, desktop vs mobile).
- P-values that underflow are reported as **p < 0.001**, never
  p = 0 (the summary JSON stores them as null with a `<0.001`
  display string). The chi-square survival function is verified in
  `src/checks.py` against known critical values and numerical
  integration of the pdf. A rate with a zero denominator (a channel
  with no sessions, spend but no orders) is reported as n/a, never
  0 or infinity.

## Data-quality traps — detection, not deletion

- **Tracking gap:** daily view rate < 0.6 × median flags the day.
  Found 2026-10-14…16. Sessions/orders normal ⇒ tag failure, not a
  demand drop. Days stay in totals (orders are real); their stage
  rates are named non-comparable.
- **Bot spike:** channel-day sessions > 1.8 × median **and** view
  rate < 10%. Found TikTok 2026-11-08…10. Kept in totals — the
  spend was real — and named, so the channel is judged with the
  fraud visible, and a second view excluding spike days can be
  requested.
- **Monotonicity** `sessions ≥ views ≥ cart ≥ checkout ≥ orders`
  is checked per row in `build_db.py`, as SQL CHECK constraints,
  and again in `checks.py`. A violation stops the build loudly.

## Reuse on real client data

1. Export daily rows with the columns of
   `data/raw/funnel_daily_SAMPLE.csv` (see `data/README.md`; column
   order may differ, a UTF-8 BOM is fine): analytics
   sessions/stages by channel × device, ad spend by channel, store
   orders/revenue/refunds by last-click channel. Any dates,
   channels and devices work — a channel launched mid-period, a
   third device, a 30-day export. A channel counts as paid when it
   has spend on any day or appears in the claims file.
2. Replace the CSVs, run `python3 src/run_all.py --skip-generate`.
   **Never** run the default rebuild on client data — it regenerates
   the SAMPLE and would overwrite the client's files. The
   platform-claims CSV is optional: absent or header-only simply
   skips the double-count check. Invalid rows (bad dates,
   non-integer or negative counts, duplicate
   date × channel × device, broken monotonicity) stop the build
   with the row named, and the previous database is left untouched.
3. If a channel is missing device split or spend, say so in the
   delivery note; do not invent a split.
4. Compare platform claims (optional second CSV) before any budget
   recommendation.

## Limits

SAMPLE data, one fictional store; daily aggregates hide user-level
journeys and repeat buyers; last-click attribution; CAC excludes
product/delivery/staff costs; refund timing is same-day in the
SAMPLE (real refunds lag orders by days–weeks, so recent-week net
revenue is overstated until refunds settle); no incrementality test
(geo holdout / conversion lift) — correlation of spend with orders
is not proof the ads caused them.
