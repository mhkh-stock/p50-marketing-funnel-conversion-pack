# P50 — Package Note (Fiverr-ready)

**Gig title:** I will analyse your marketing funnel by channel — conversion, CAC, ROAS and where the money leaks, with honest attribution

**What the client gets:** a channel-by-channel funnel audit that
answers "which channels actually make money?" from the store's own
numbers, not the ad platforms': sessions → product views → cart →
checkout → paid orders by channel and device; stage conversion and
drop-off rates that show exactly where each channel leaks;
conversion rates with 95% confidence intervals and statistical
tests (chi-square, two-proportion z) so "channel A beats channel B"
is proven, not eyeballed; CAC, cost per funnel stage and ROAS
computed on revenue **net of refunds**; a platform-claims check
that measures how much Meta/Google/TikTok dashboards overstate
orders versus store truth; data-quality flags for tracking gaps
and bot-traffic spikes, named instead of silently averaged away;
and clear budget recommendations. Delivered as a live-formula Excel
workbook (replace the daily rows, everything recalculates), a PDF
report, charts and CSVs, with the SQL + Python pipeline included
at Premium.

**Honest note (in the repo, stated plainly):** this is a sample
delivery on synthetic data — Multan Bazaar Online, a fictional
store, 90 days, 746,782 sessions, 41,607 orders, with the traps
planted on purpose (bot-like TikTok traffic, +19.8% platform
overclaiming, a 3-day tracking gap, refunds). The skill and the
method are real, the business is not. The sample proves the method
works: it catches TikTok losing money (ROAS 0.80x, CAC PKR 3,241
vs net AOV PKR 2,593), ranks WhatsApp best (12.42% conversion) and
Google best paid (ROAS 5.39x), and detects the exact gap and bot
days from the data. On a client order the same pipeline runs on
the client's analytics + ad-spend + store exports, and any missing
split (e.g. no device data) is stated in the delivery note, never
invented.

## Tiers (Hashir's band)

| Tier | Price | Delivery | Includes |
|---|---|---|---|
| Basic | $20 | 2 days | Funnel by channel from client exports: stage rates, drop-offs, conversion with CIs, CAC/ROAS (net of refunds), leak summary + workbook |
| Standard | $65 | 4 days | Everything in Basic + device split, weekly trend, cost-per-stage, statistical channel comparison, platform-claims double-count check, tracking-gap/bot flags, PDF report + charts |
| Premium | $140 | 6 days | Everything in Standard + full Python + SQL pipeline they can rerun monthly, documented method, budget-reallocation scenarios from the measured CAC/ROAS, and 1 revision round |

**What's NOT included:** running or fixing the ad campaigns
themselves (this is measurement and budget evidence, not media
buying); incrementality testing such as geo holdouts or conversion
lift (quoted separately — it needs campaign changes); user-level
journey stitching across devices (daily aggregates by channel ×
device; last-click attribution stated upfront); guaranteeing a
channel will perform — the pack proves what happened and what it
cost, future results depend on creative, price and landing pages.

**Delivery time note:** counts from the day the client shares the
exports (daily sessions/stages by channel, ad spend by channel,
store orders/revenue/refunds by channel — screenshots of platform
dashboards are not enough, CSV exports are needed) — not from
order placement. If refunds or device split cannot be exported,
the pack is built without them and the limit is stated in the
delivery note, not hidden.

**Proof this service works:** this repo's SAMPLE — 746,782
sessions → 41,607 orders, net revenue PKR 176,061,540 after
PKR 8,377,890 refunds, TikTok caught losing money at ROAS 0.80x
despite 41.4% of traffic, platform overclaim measured at +19.8%,
tracking gap (2026-10-14…16) and bot spike (2026-11-08…10)
detected from the data, live SUMIFS workbook verified by
LibreOffice recalculation, and a verification suite that recomputes
every number independently from the raw files.
