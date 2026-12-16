# P50 — Marketing Funnel & Conversion Pack: which channels actually make money?

**Client (SAMPLE):** Multan Bazaar Online — fictional Pakistani
online store · **Period:** 90 days, 2026-09-01 … 2026-11-29 ·
**Status: SAMPLE delivery on DEMO data**
**Tools:** Python + SQLite · Excel live formulas · reportlab ·
matplotlib
**Deliverable:** `outputs/funnel_workbook_SAMPLE.xlsx` (dashboard,
live SUMIFS funnel/weekly/stage-cost sheets) +
`outputs/funnel_report_SAMPLE.pdf` + 4 charts + funnel / weekly /
daily / stage-cost CSVs

> ⚠️ **What this is and is not.** Multan Bazaar Online is a
> fictional business and the 1,080 daily rows (90 days × 6 channels
> × 2 devices) are demo data, generated (seed 50) with planted
> traps: a bot-like TikTok traffic flood, platform attribution
> double-counting, a 3-day tracking gap, and refunds that gross
> revenue hides. No real business, customer or campaign is
> involved, and this is never claimed as real client work. The
> method — last-click store truth, net-of-refund money, cost per
> funnel stage, confidence intervals, trap detection instead of
> deletion — is the product.

## Business question it answers

> "Meta, Google and TikTok all tell me they are working. Which
> channels actually make money, where does the funnel leak, and
> can I trust the platforms' numbers?"

Short answer from this SAMPLE: **TikTok is losing money, WhatsApp
converts best, and the platforms together claim 19.8% more orders
than the store ever took.**

## Findings (computed from the SAMPLE data)

- **The funnel:** 746,782 sessions → 323,921 product views (43.4%)
  → 113,478 add-to-cart (35.0%) → 64,472 checkout starts (56.8%)
  → **41,607 paid orders (64.5%)**, overall conversion **5.57%**.
  Ad spend PKR 27,717,350; gross revenue PKR 184,439,430; refunds
  PKR 8,377,890 (2,026 orders, 4.9%); **net revenue
  PKR 176,061,540**, net AOV PKR 4,232. Every revenue number in
  this pack is net of refunds.
- **TikTok loses money.** 309,394 sessions (41.4% of all traffic)
  but only 14.6% ever viewed a product (other channels 55–71%),
  conversion **0.68%** (95% CI 0.65%–0.71%), just 2,094 orders
  (5.0% of orders). CAC PKR 3,241 against a net AOV of PKR 2,593 —
  **ROAS 0.80x, below 1 before product cost** — on PKR 6,787,510
  spend, with the worst refund rate (10.3%). Cheap sessions
  (PKR 21.9) become the most expensive views (PKR 149.9) and carts
  (PKR 691) of any paid channel. A bot spike on
  **2026-11-08 … 2026-11-10** (sessions >2× the 3,308/day median,
  view rate under 10%) is inside those totals and named, not
  deleted.
- **WhatsApp converts best: 12.42%** (95% CI 12.12%–12.71%),
  5,964 orders, zero media spend. Then Google Ads 10.45%
  (CAC PKR 904, ROAS 5.39x — best paid channel), Organic Search
  10.32%, Meta Ads 7.01% (CAC PKR 935, ROAS 4.24x), Referral
  6.55%. Blended paid CAC PKR 1,115, paid ROAS 3.81x. Unpaid
  channels show CAC/ROAS as **n/a, never 0**.
- **Channel differences are real, not noise:** chi-square
  (channel × converted) = 27,452, df 5, p < 0.001; Google vs Meta
  z = 31.6, p < 0.001; best-vs-worst (WhatsApp vs TikTok)
  z = 161.3, p < 0.001. (P-values that underflow are reported as
  p < 0.001, never p = 0.)
- **Attribution double-count, measured.** Platform dashboards
  claim 29,763 orders; the store took 24,848 from paid channels
  (last-click) — an overclaim of 4,915 orders (**+19.8%**):
  TikTok +36.5%, Meta +21.7%, Google +14.6%. Summing platform
  reports would overstate paid performance by a fifth. This pack
  judges budget on store orders only.
- **Tracking gap, flagged not hidden.** On **2026-10-14 …
  2026-10-16** the daily product-view rate collapsed to ~19%
  against a 45% median while sessions and orders stayed normal —
  the view tag broke, demand did not. Those days stay in totals;
  their stage rates are named non-comparable.
- **Device:** mobile is 83.1% of sessions but converts at 4.50%
  vs desktop 10.86% (z = 89.9, p < 0.001) — the biggest single
  lever after the TikTok budget.

## The method (plainly stated)

Daily aggregates by channel × device in SQLite
(`fact_funnel_daily` + dims + views; funnel monotonicity
`sessions ≥ views ≥ cart ≥ checkout ≥ orders` enforced as CHECK
constraints). Stage rates and drop-offs per channel; conversion
with **Wilson 95% CIs**; **cost per stage** (session/view/cart/
checkout/order); CAC and ROAS on **net** revenue, paid channels
only; chi-square + two-proportion z-tests; trap detectors that
*find* the gap/bot days from the data (view-rate collapse,
session flood) instead of being told. Workbook sheets are live
SUMIFS/formulas over the daily data — replace the rows with real
exports and everything recalculates. The pipeline is not tied to
this SAMPLE's shape: any dates, channels and devices load (paid
channels are derived from spend/platform claims, never assumed from
the name), the platform-claims file is optional, and a broken export
fails loudly with the offending row named instead of silently
dropping or corrupting data. `src/checks.py` recomputes
every number independently from the raw CSVs and cross-checks the
JSON, CSVs, SQLite views, all 10 SQL queries, the
LibreOffice-recalculated workbook, the PDF and this README.

**Attribution, stated upfront:** last-click, store-recorded orders
are the truth; platform claims are measured separately and never
summed in. Last-click understates assist channels — a stated
limit, not a hidden one.

**Limits:** SAMPLE data, one fictional store; daily aggregates
hide user-level journeys and repeat buyers; CAC excludes product,
delivery and staff costs, so ROAS above 1 is necessary, not
sufficient, for profit; refunds are same-day in the SAMPLE (real
refunds lag, so recent-week net revenue is overstated until they
settle); no incrementality test — spend correlating with orders
does not prove the ads caused them.

## What is inside

| File | What it does |
|---|---|
| `outputs/funnel_workbook_SAMPLE.xlsx` | The deliverable: ReadMe + Dashboard (live KPIs) + Funnel_by_Channel / Weekly_Trend (live SUMIFS) + Stage_Costs + Daily_Data (1,080 rows) + Method |
| `outputs/funnel_report_SAMPLE.pdf` | The deliverable: report — headlines, channel table with CIs, traps, recommendations, limits |
| `outputs/funnel_stages.png` / `weekly_trend.png` / `cac_roas.png` / `device_cr.png` | 4 charts: stage leak map, weekly trend with gap marked, CAC vs net AOV, device conversion with CIs |
| `outputs/funnel_by_channel_SAMPLE.csv` | Per-channel funnel, stage rates, CR + Wilson CI, CAC, ROAS |
| `outputs/weekly_funnel_SAMPLE.csv` / `daily_funnel_SAMPLE.csv` | Monday-week and daily funnel totals |
| `outputs/stage_costs_SAMPLE.csv` | Paid channels: cost per session/view/cart/checkout/order |
| `outputs/funnel_summary.json` | Machine-readable headline numbers — every other file reads it |
| `docs/method.md` | Run-book: definitions, attribution rule, statistics, trap detection, reuse steps, limits |
| `data/raw/funnel_daily_SAMPLE.csv` + `platform_reported_SAMPLE.csv` | SAMPLE daily funnel + platform claims (see `data/README.md`) |
| `data/processed/funnel.db` | Built database (SQLite — generated locally; NOT stored in the repo) |
| `data/schema.sql` | Fact/dim DDL with monotonicity CHECKs + channel/device/weekly/daily views |
| `sql/analysis_queries.sql` | 10 queries (KPIs, funnel, CAC/ROAS, stage costs, device, trend, gap/bot detectors, double-count, leak volumes) |
| `src/generate_data.py` | Makes the SAMPLE data (seed 50; NOT run on real client data) |
| `src/build_db.py` / `analysis.py` | Validated load; aggregates + statistics → summary JSON + CSVs |
| `src/build_charts.py` / `build_workbook.py` / `build_report.py` | 4 charts; workbook with live formulas; PDF report |
| `src/recalc.py` | Recalculates the workbook in LibreOffice (headless) |
| `src/checks.py` | Verification suite — independent recompute incl. workbook recalc, PDF, README |
| `src/run_all.py` | One-command rebuild + checks |
| `requirements.txt` | Pinned: `openpyxl==3.1.2`, `reportlab==5.0.1`, `matplotlib==3.8.4`, `numpy==1.26.4` (Python 3.12) |

## How it fits together

```
daily CSV ──▶ SQLite fact+views ──▶ analysis (rates, CIs, CAC/ROAS, tests)
platform claims ──▶ double-count check        │
                                              ▼
              workbook (live SUMIFS) ◀── summary JSON ──▶ PDF + charts + CSVs
              checks.py recomputes everything from raw, 0 trust
```

## Rebuild

```
python3 src/run_all.py                  # regenerates SAMPLE (seed 50)
python3 src/run_all.py --skip-generate  # client files already in data/raw
```

Never run the default rebuild on real client data: the first step
regenerates the SAMPLE CSVs and would overwrite them.
