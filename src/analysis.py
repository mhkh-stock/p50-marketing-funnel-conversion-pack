#!/usr/bin/env python3
"""P50 funnel analysis: aggregates -> summary JSON + output CSVs.

Reads the SQLite views (data/processed/funnel.db), computes per
channel / device / week funnel metrics, cost per stage, CAC, ROAS
(on NET revenue, refunds removed), Wilson 95% CIs for session->order
conversion, a chi-square test of channel x converted, two-proportion
z-tests, and detects the data-quality traps from the data itself:
  * tracking-gap days  (daily view rate collapses vs the median)
  * bot-spike days     (any channel: sessions flood vs its own
                        median while its view rate collapses)
  * platform double-count (claims vs last-click store truth)

Nothing about the SAMPLE shape is assumed: channels, devices, dates
and which channels are paid all come from the database (paid = spend
on any day or a platform claim, decided in build_db.py). Named-pair
tests (Google vs Meta, desktop vs mobile) run only when both sides
exist, and say so in the summary when they do not. A rate whose
denominator is zero is null (shown n/a downstream), never 0, inf or
a crash; a p-value that underflows to 0.0 is stored as null with a
"<0.001" display string, never as p = 0.

Attribution is last-click as recorded by the store. Unpaid channels
have spend 0, so CAC/ROAS are null there -- never faked as 0 or inf.

Run: python3 src/analysis.py   (after src/build_db.py)
Outputs: outputs/funnel_summary.json, funnel_by_channel_SAMPLE.csv,
         weekly_funnel_SAMPLE.csv, daily_funnel_SAMPLE.csv,
         stage_costs_SAMPLE.csv
"""
import csv
import json
import math
import sqlite3
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs"
STAGES = ["sessions", "product_views", "add_to_cart", "checkout_start",
          "orders_paid"]
KNOWN_ORDER = ["Meta Ads", "Google Ads", "TikTok", "Organic Search",
               "WhatsApp", "Referral"]
Z95 = 1.959963984540054


def ratio(num, den):
    """num/den, or None when the denominator is zero (n/a, not 0)."""
    return num / den if den else None


def wilson(k, n, z=Z95):
    """Wilson score interval for a binomial proportion."""
    if n == 0:
        return (None, None)
    p = k / n
    den = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / den
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return (max(0.0, centre - half), min(1.0, centre + half))


def gammaincc(a, x):
    """Regularized upper incomplete gamma Q(a, x) (Numerical Recipes
    series / continued fraction). Used for the chi-square p-value."""
    if x < 0 or a <= 0:
        raise ValueError("bad args")
    if x == 0:
        return 1.0
    gln = math.lgamma(a)
    if x < a + 1:  # series for P, return 1-P
        ap, total, delta = a, 1.0 / a, 1.0 / a
        for _ in range(1000):
            ap += 1
            delta *= x / ap
            total += delta
            if abs(delta) < abs(total) * 1e-15:
                break
        return 1.0 - total * math.exp(-x + a * math.log(x) - gln)
    tiny = 1e-300  # continued fraction for Q
    b, c, d = x + 1 - a, 1 / tiny, 1.0 / (x + 1 - a)
    h = d
    for i in range(1, 1000):
        an = -i * (i - a)
        b += 2
        d = an * d + b
        if abs(d) < tiny:
            d = tiny
        c = b + an / c
        if abs(c) < tiny:
            c = tiny
        d = 1.0 / d
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < 1e-15:
            break
    return math.exp(-x + a * math.log(x) - gln) * h


def chi2_sf(x, df):
    return gammaincc(df / 2.0, x / 2.0)


def p_value(p):
    """(stored value, display): an underflowed 0.0 becomes null +
    '<0.001' -- a p-value is never reported as exactly 0."""
    if p is None:
        return None, "n/a"
    if p == 0.0 or p < 0.001:
        return (None if p == 0.0 else p), "<0.001"
    return p, f"{p:.3f}"


def two_prop_z(k1, n1, k2, n2):
    """Two-proportion z-test; (None, None) when it is undefined
    (an empty group, or both proportions pinned at 0 or 1)."""
    if not n1 or not n2:
        return None, None
    p1, p2 = k1 / n1, k2 / n2
    p = (k1 + k2) / (n1 + n2)
    se = math.sqrt(p * (1 - p) * (1 / n1 + 1 / n2))
    if se == 0:
        return (0.0, 1.0) if p1 == p2 else (None, None)
    z = (p1 - p2) / se
    return z, math.erfc(abs(z) / math.sqrt(2))


def funnel_metrics(row):
    """row: dict with stage counts + money. Returns derived metrics;
    any rate with a zero denominator is None (n/a downstream)."""
    m = dict(row)
    for a, b in zip(STAGES, STAGES[1:]):
        m[f"{b}_rate"] = ratio(row[b], row[a])
        m[f"dropoff_{a}_to_{b}"] = (None if m[f"{b}_rate"] is None
                                    else 1 - m[f"{b}_rate"])
    m["conversion_rate"] = ratio(row["orders_paid"], row["sessions"])
    lo, hi = wilson(row["orders_paid"], row["sessions"])
    m["cr_ci95_low"], m["cr_ci95_high"] = lo, hi
    m["net_revenue_pkr"] = row["gross_revenue_pkr"] - row["refunds_pkr"]
    m["aov_gross_pkr"] = ratio(row["gross_revenue_pkr"],
                               row["orders_paid"])
    m["aov_net_pkr"] = ratio(m["net_revenue_pkr"], row["orders_paid"])
    m["refund_rate"] = ratio(row["refund_orders"], row["orders_paid"])
    if row["spend_pkr"] > 0:
        m["cac_pkr"] = ratio(row["spend_pkr"], row["orders_paid"])
        m["roas_net"] = m["net_revenue_pkr"] / row["spend_pkr"]
        m["roas_gross"] = row["gross_revenue_pkr"] / row["spend_pkr"]
        for s in STAGES:
            m[f"cost_per_{s}"] = ratio(row["spend_pkr"], row[s])
    else:
        m["cac_pkr"] = m["roas_net"] = m["roas_gross"] = None
        for s in STAGES:
            m[f"cost_per_{s}"] = None
    return m


def main():
    db = ROOT / "data" / "processed" / "funnel.db"
    if not db.exists():
        sys.exit("FAIL: data/processed/funnel.db not found -- "
                 "run src/build_db.py first")
    con = sqlite3.connect(db)
    con.row_factory = sqlite3.Row

    paid = [r["channel"] for r in con.execute(
        "SELECT channel FROM dim_channel WHERE is_paid = 1")]
    raw_channels = {r["channel"]: dict(r) for r in con.execute(
        "SELECT * FROM v_channel_funnel")}
    if not raw_channels:
        sys.exit("FAIL: funnel.db holds no fact rows -- "
                 "rebuild it with src/build_db.py")
    order = sorted(raw_channels, key=lambda c: (
        KNOWN_ORDER.index(c) if c in KNOWN_ORDER else len(KNOWN_ORDER),
        c.lower()))
    paid = [c for c in order if c in paid]
    channels = {c: funnel_metrics(raw_channels[c]) for c in order}

    total_row = {k: sum(channels[c][k] for c in order) for k in
                 STAGES + ["spend_pkr", "gross_revenue_pkr", "refunds_pkr",
                           "refund_orders"]}
    total = funnel_metrics(total_row)
    # Blended CAC/ROAS over paid channels only (honest denominator).
    paid_spend = sum(channels[c]["spend_pkr"] for c in paid)
    paid_orders = sum(channels[c]["orders_paid"] for c in paid)
    paid_net = sum(channels[c]["net_revenue_pkr"] for c in paid)
    total["paid_cac_pkr"] = ratio(paid_spend, paid_orders)
    total["paid_roas_net"] = ratio(paid_net, paid_spend)

    devices = {}
    for r in con.execute("SELECT * FROM v_device_funnel"):
        devices[r["device"]] = funnel_metrics(dict(r))
    devices = {d: devices[d] for d in sorted(
        devices, key=lambda d: ({"mobile": 0, "desktop": 1}.get(d, 2), d))}

    weekly = [dict(r) for r in con.execute(
        "SELECT * FROM v_weekly_funnel ORDER BY week_start")]
    for w in weekly:
        w["conversion_rate"] = ratio(w["orders_paid"], w["sessions"])
        w["view_rate"] = ratio(w["product_views"], w["sessions"])
    daily = [dict(r) for r in con.execute(
        "SELECT * FROM v_daily_total ORDER BY date")]
    for d in daily:
        d["conversion_rate"] = ratio(d["orders_paid"], d["sessions"])
        d["view_rate"] = ratio(d["product_views"], d["sessions"])

    # --- trap detection, from the data (not from the generator) ---
    view_rates = [d["view_rate"] for d in daily
                  if d["view_rate"] is not None]
    med_view = statistics.median(view_rates) if view_rates else None
    gap_days = [d["date"] for d in daily
                if med_view and d["view_rate"] is not None
                and d["view_rate"] < 0.6 * med_view]
    # Bot spike: any channel whose daily sessions flood past 1.8x its
    # own median while its view rate collapses under 10%.
    bot_spikes = []
    channel_median_sessions = {}
    for c in order:
        cdaily = [dict(r) for r in con.execute(
            "SELECT date, SUM(sessions) s, SUM(product_views) v "
            "FROM fact_funnel_daily WHERE channel = ? GROUP BY date "
            "ORDER BY date", (c,))]
        if not cdaily:
            continue
        med = statistics.median(r["s"] for r in cdaily)
        channel_median_sessions[c] = med
        for r in cdaily:
            if med and r["s"] > 1.8 * med and r["s"] \
                    and r["v"] / r["s"] < 0.10:
                bot_spikes.append({"channel": c, "date": r["date"],
                                   "sessions": r["s"],
                                   "view_rate": r["v"] / r["s"]})
    bot_spikes.sort(key=lambda b: (b["date"], b["channel"]))
    tiktok_bot_days = [b["date"] for b in bot_spikes
                       if b["channel"] == "TikTok"]

    claims = {r["platform"]: dict(r) for r in con.execute(
        "SELECT platform, SUM(claimed_orders) claimed_orders, "
        "SUM(claimed_revenue_pkr) claimed_revenue_pkr "
        "FROM platform_reported GROUP BY platform")}
    claimed_orders = sum(c["claimed_orders"] for c in claims.values())
    # Actuals are the claiming platforms' own store orders, so the
    # overclaim stays honest even if a paid channel filed no claim.
    claimed_actual = sum(channels[p]["orders_paid"] for p in claims)
    attribution = {
        "claimed_orders_total": claimed_orders,
        "actual_paid_orders_lastclick": paid_orders,
        "actual_claiming_platform_orders_lastclick": claimed_actual,
        "overclaim_orders": claimed_orders - claimed_actual,
        "overclaim_pct": (ratio(claimed_orders - claimed_actual,
                                claimed_actual) if claims else None),
        "by_platform": {p: {
            "claimed_orders": claims[p]["claimed_orders"],
            "actual_orders": channels[p]["orders_paid"],
            "claimed_revenue_pkr": claims[p]["claimed_revenue_pkr"],
            "actual_gross_revenue_pkr": channels[p]["gross_revenue_pkr"],
            "overclaim_pct": (ratio(claims[p]["claimed_orders"],
                                    channels[p]["orders_paid"]) - 1
                              if channels[p]["orders_paid"] else None)}
            for p in order if p in claims},
    }

    # --- statistics ---
    # Chi-square: channel x converted (yes/no), df = channels - 1,
    # over channels that had sessions.
    tot_s, tot_o = total["sessions"], total["orders_paid"]
    live = [c for c in order if channels[c]["sessions"] > 0]
    chi2 = df = None
    if len(live) >= 2 and 0 < tot_o < tot_s:
        chi2 = 0.0
        for c in live:
            s, o = channels[c]["sessions"], channels[c]["orders_paid"]
            for obs, exp in ((o, s * tot_o / tot_s),
                             (s - o, s * (tot_s - tot_o) / tot_s)):
                chi2 += (obs - exp) ** 2 / exp
        df = len(live) - 1
    ranked = [c for c in live
              if channels[c]["conversion_rate"] is not None]
    best = max(ranked, key=lambda c: channels[c]["conversion_rate"],
               default=None)
    worst = min(ranked, key=lambda c: channels[c]["conversion_rate"],
                default=None)

    def z_pair(a, b, table):
        if a is None or b is None or a == b \
                or a not in table or b not in table:
            return None, None
        return two_prop_z(table[a]["orders_paid"], table[a]["sessions"],
                          table[b]["orders_paid"], table[b]["sessions"])

    z_bw, p_bw = z_pair(best, worst, channels)
    z_gm, p_gm = z_pair("Google Ads", "Meta Ads", channels)
    z_dev, p_dev = z_pair("desktop", "mobile", devices)
    chi2_p, chi2_p_disp = p_value(
        chi2_sf(chi2, df) if chi2 is not None else None)
    stats = {
        "chi2_channel_x_converted": chi2, "chi2_df": df,
        "chi2_p": chi2_p, "chi2_p_display": chi2_p_disp,
        "best_channel": best, "worst_channel": worst,
        "z_best_vs_worst": z_bw,
        "p_best_vs_worst": p_value(p_bw)[0],
        "p_best_vs_worst_display": p_value(p_bw)[1],
        "z_google_vs_meta": z_gm,
        "p_google_vs_meta": p_value(p_gm)[0],
        "p_google_vs_meta_display": p_value(p_gm)[1],
        "z_desktop_vs_mobile": z_dev,
        "p_desktop_vs_mobile": p_value(p_dev)[0],
        "p_desktop_vs_mobile_display": p_value(p_dev)[1],
    }

    summary = {
        "store": "Multan Bazaar Online (SAMPLE, fictional)",
        "period": {"start": daily[0]["date"], "end": daily[-1]["date"],
                   "days": len(daily)},
        "attribution": "last-click (store truth); platform claims shown "
                       "separately, never summed",
        "paid_channels": paid,
        "total": total, "channels": channels, "devices": devices,
        "weekly": weekly, "stats": stats,
        "traps": {"tracking_gap_days": gap_days,
                  "median_daily_view_rate": med_view,
                  "bot_spike_days": bot_spikes,
                  "channel_median_daily_sessions":
                      channel_median_sessions,
                  "tiktok_bot_spike_days": tiktok_bot_days,
                  "tiktok_median_daily_sessions":
                      channel_median_sessions.get("TikTok"),
                  "attribution_double_count": attribution},
    }
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "funnel_summary.json").write_text(
        json.dumps(summary, indent=2), encoding="utf-8")

    def write_csv(name, rows, cols):
        with open(OUT / name, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
            w.writeheader()
            for r in rows:
                w.writerow({k: (round(v, 6) if isinstance(v, float) else v)
                            for k, v in r.items()})

    ch_cols = (["channel"] + STAGES
               + [f"{b}_rate" for b in STAGES[1:]]
               + ["conversion_rate", "cr_ci95_low", "cr_ci95_high",
                  "spend_pkr", "gross_revenue_pkr", "refunds_pkr",
                  "net_revenue_pkr", "aov_net_pkr", "refund_rate",
                  "cac_pkr", "roas_net"])
    write_csv("funnel_by_channel_SAMPLE.csv",
              [{"channel": c, **channels[c]} for c in order], ch_cols)
    write_csv("weekly_funnel_SAMPLE.csv", weekly,
              ["week_start"] + STAGES + ["view_rate", "conversion_rate",
                                         "spend_pkr", "net_revenue_pkr"])
    write_csv("daily_funnel_SAMPLE.csv", daily,
              ["date"] + STAGES + ["view_rate", "conversion_rate",
                                   "spend_pkr", "net_revenue_pkr"])
    write_csv("stage_costs_SAMPLE.csv",
              [{"channel": c, **channels[c]} for c in paid],
              ["channel", "spend_pkr"] + [f"cost_per_{s}" for s in STAGES]
              + ["cac_pkr", "roas_net", "roas_gross"])
    cr = total["conversion_rate"]
    print(f"sessions {tot_s:,}  orders {tot_o:,}  "
          f"CR {cr:.2%}  " if cr is not None else
          f"sessions {tot_s:,}  orders {tot_o:,}  CR n/a  ",
          f"net PKR {total['net_revenue_pkr']:,}  "
          f"paid CAC PKR {total['paid_cac_pkr']:,.0f}  "
          f"paid ROAS {total['paid_roas_net']:.2f}x"
          if total["paid_cac_pkr"] is not None
          and total["paid_roas_net"] is not None
          else f"net PKR {total['net_revenue_pkr']:,}  "
               f"paid CAC/ROAS n/a")
    print(f"gap days {gap_days}  bot spikes "
          f"{[(b['channel'], b['date']) for b in bot_spikes]}  "
          f"overclaim "
          f"{attribution['overclaim_pct']:.1%}  "
          if attribution["overclaim_pct"] is not None
          else "overclaim n/a (no platform claims)  ",
          f"chi2 {chi2:,.0f} (df {df})" if chi2 is not None
          else "chi2 n/a")
    con.close()


if __name__ == "__main__":
    main()
