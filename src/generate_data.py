#!/usr/bin/env python3
"""Generate the P50 SAMPLE funnel data (seed 50, deterministic).

Multan Bazaar Online is a FICTIONAL Pakistani online store. This
script invents 90 days (2026-09-01 .. 2026-11-29) of daily funnel
counts by channel x device:

    sessions -> product_views -> add_to_cart -> checkout_start
             -> orders_paid        (+ spend, gross revenue, refunds)

Planted traps (all disclosed in README/docs, none hidden):
  1. TikTok brings the most sessions but bot-like bounce: only ~16%
     reach a product view (other channels 58-71%), plus a 3-day bot
     spike 2026-11-08..10 where sessions more than double and views
     do not follow.
  2. Attribution double-count: data/raw/platform_reported_SAMPLE.csv
     holds what Meta/Google/TikTok each CLAIM (their own windows);
     the claims sum to more orders than the store actually took.
     The pack uses last-click store orders as truth.
  3. Tracking gap 2026-10-14..16: the product-view tag broke, so
     observed views collapse those 3 days while sessions, cart,
     checkout and orders (backend events) stay normal. Views are
     floored at the cart count (a cart event implies a view), so
     stage monotonicity still holds and the gap is detectable.
  4. Refunds: gross revenue is NOT the headline; refunds are netted
     out everywhere (TikTok refund rate is the worst).

Stage counts are binomial draws down the funnel, so every row obeys
sessions >= views >= cart >= checkout >= orders by construction.

Run: python3 src/generate_data.py
Outputs: data/raw/funnel_daily_SAMPLE.csv (1,080 rows)
         data/raw/platform_reported_SAMPLE.csv (weekly claims)
"""
import csv
from datetime import date, timedelta
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
START = date(2026, 9, 1)
DAYS = 90
GAP_DAYS = {date(2026, 10, 14), date(2026, 10, 15), date(2026, 10, 16)}
BOT_DAYS = {date(2026, 11, 8), date(2026, 11, 9), date(2026, 11, 10)}

# base_sessions/day, cpc PKR (0 = unpaid), stage rates
# (view, cart|view, checkout|cart, order|checkout), AOV PKR,
# refund rate, mobile share, platform claim inflation
CHANNELS = {
    "Meta Ads":       dict(base=1450, cpc=65, rates=(.62, .34, .55, .62),
                           aov=4200, refund=.060, mobile=.82, claim=1.22),
    "Google Ads":     dict(base=980,  cpc=95, rates=(.68, .38, .58, .66),
                           aov=5100, refund=.045, mobile=.68, claim=1.15),
    "TikTok":         dict(base=2600, cpc=22, rates=(.16, .22, .45, .50),
                           aov=2900, refund=.110, mobile=.93, claim=1.35),
    "Organic Search": dict(base=760,  cpc=0,  rates=(.71, .36, .57, .64),
                           aov=4700, refund=.040, mobile=.64, claim=None),
    "WhatsApp":       dict(base=420,  cpc=0,  rates=(.58, .45, .70, .78),
                           aov=3800, refund=.030, mobile=.97, claim=None),
    "Referral":       dict(base=300,  cpc=0,  rates=(.64, .33, .52, .58),
                           aov=4400, refund=.050, mobile=.72, claim=None),
}
# Desktop converts better at every stage; mobile slightly worse.
DEVICE_MULT = {"mobile": (0.97, 0.95, 0.96, 0.97),
               "desktop": (1.10, 1.14, 1.10, 1.08)}


def main():
    rng = np.random.default_rng(50)
    rows = []
    for d in range(DAYS):
        day = START + timedelta(days=d)
        growth = 1 + 0.0035 * d                      # +31% over 90 days
        weekend = 1.18 if day.weekday() >= 4 else 1.0  # Fri-Sun boost
        payday = 1.12 if day.day <= 5 else 1.0
        for ch, cfg in CHANNELS.items():
            lam = cfg["base"] * growth * weekend * payday
            if ch in ("Google Ads", "Organic Search") and day.weekday() >= 5:
                lam *= 0.85                          # search dips Sat-Sun
            sessions_total = int(rng.poisson(lam))
            if ch == "TikTok" and day in BOT_DAYS:
                sessions_total = int(sessions_total * 2.2)  # bot spike
            share = min(.99, max(.01, rng.normal(cfg["mobile"], .015)))
            split = {"mobile": int(round(sessions_total * share))}
            split["desktop"] = sessions_total - split["mobile"]
            for device in ("mobile", "desktop"):
                sessions = split[device]
                rates = [min(.97, r * m) for r, m in
                         zip(cfg["rates"], DEVICE_MULT[device])]
                if ch == "TikTok" and day in BOT_DAYS:
                    rates[0] *= 0.45                 # bots never view
                views = int(rng.binomial(sessions, rates[0]))
                cart = int(rng.binomial(views, rates[1]))
                checkout = int(rng.binomial(cart, rates[2]))
                orders = int(rng.binomial(checkout, rates[3]))
                if day in GAP_DAYS:
                    # View tag broken: observed views collapse, floored
                    # at cart (a cart event implies a view happened).
                    views = max(int(rng.binomial(views, 0.40)), cart)
                aov_day = cfg["aov"] * rng.normal(1.0, 0.06)
                gross = int(round(orders * aov_day / 10.0)) * 10
                refund_orders = int(rng.binomial(orders, cfg["refund"]))
                refunds = int(round(refund_orders * aov_day * 0.95 / 10.0)) * 10
                spend = 0
                if cfg["cpc"]:
                    spend = int(round(sessions * cfg["cpc"]
                                      * rng.normal(1.0, 0.05) / 10.0)) * 10
                rows.append({
                    "date": day.isoformat(), "channel": ch, "device": device,
                    "sessions": sessions, "product_views": views,
                    "add_to_cart": cart, "checkout_start": checkout,
                    "orders_paid": orders, "spend_pkr": spend,
                    "gross_revenue_pkr": gross, "refunds_pkr": refunds,
                    "refund_orders": refund_orders,
                })
    RAW.mkdir(parents=True, exist_ok=True)
    cols = list(rows[0].keys())
    with open(RAW / "funnel_daily_SAMPLE.csv", "w", newline="",
              encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        w.writerows(rows)

    # Platform-reported claims: each paid platform counts orders in its
    # own attribution window, so claims overlap and overstate the truth.
    weeks = sorted({(date.fromisoformat(r["date"])
                     - timedelta(days=date.fromisoformat(r["date"]).weekday()))
                    for r in rows})
    claims = []
    for wk in weeks:
        for ch, cfg in CHANNELS.items():
            if cfg["claim"] is None:
                continue
            actual_orders = sum(r["orders_paid"] for r in rows
                                if r["channel"] == ch
                                and wk <= date.fromisoformat(r["date"])
                                < wk + timedelta(days=7))
            actual_rev = sum(r["gross_revenue_pkr"] for r in rows
                             if r["channel"] == ch
                             and wk <= date.fromisoformat(r["date"])
                             < wk + timedelta(days=7))
            claims.append({
                "week_start": wk.isoformat(), "platform": ch,
                "claimed_orders": int(round(actual_orders * cfg["claim"]
                                            * rng.normal(1.0, 0.02))),
                "claimed_revenue_pkr": int(round(
                    actual_rev * cfg["claim"] * rng.normal(1.0, 0.02)
                    / 10.0)) * 10,
            })
    with open(RAW / "platform_reported_SAMPLE.csv", "w", newline="",
              encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(claims[0].keys()))
        w.writeheader()
        w.writerows(claims)
    print(f"wrote {len(rows)} daily rows, {len(claims)} platform-claim rows "
          f"({START} .. {START + timedelta(days=DAYS - 1)}, seed 50)")


if __name__ == "__main__":
    main()
