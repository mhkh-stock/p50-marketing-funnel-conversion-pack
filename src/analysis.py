#!/usr/bin/env python3
"""P50 funnel analysis: aggregates -> summary JSON + output CSVs.

Reads the SQLite views (data/processed/funnel.db), computes per
channel / device / week funnel metrics, cost per stage, CAC, ROAS
(on NET revenue, refunds removed), Wilson 95% CIs for session->order
conversion, a chi-square test of channel x converted, two-proportion
z-tests, and detects the planted traps from the data itself:
  * tracking-gap days  (daily view rate collapses vs the median)
  * TikTok bot-spike days (sessions >> median, view rate collapses)
  * platform double-count (claims vs last-click store truth)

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
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs"
STAGES = ["sessions", "product_views", "add_to_cart", "checkout_start",
          "orders_paid"]
PAID = ["Meta Ads", "Google Ads", "TikTok"]
Z95 = 1.959963984540054


def wilson(k, n, z=Z95):
    """Wilson score interval for a binomial proportion."""
    if n == 0:
        return (0.0, 0.0)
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


def two_prop_z(k1, n1, k2, n2):
    p1, p2 = k1 / n1, k2 / n2
    p = (k1 + k2) / (n1 + n2)
    se = math.sqrt(p * (1 - p) * (1 / n1 + 1 / n2))
    z = (p1 - p2) / se
    pval = math.erfc(abs(z) / math.sqrt(2))
    return z, pval


def funnel_metrics(row):
    """row: dict with stage counts + money. Returns derived metrics."""
    m = dict(row)
    for a, b in zip(STAGES, STAGES[1:]):
        m[f"{b}_rate"] = row[b] / row[a] if row[a] else 0.0
        m[f"dropoff_{a}_to_{b}"] = 1 - m[f"{b}_rate"]
    m["conversion_rate"] = row["orders_paid"] / row["sessions"]
    lo, hi = wilson(row["orders_paid"], row["sessions"])
    m["cr_ci95_low"], m["cr_ci95_high"] = lo, hi
    m["net_revenue_pkr"] = row["gross_revenue_pkr"] - row["refunds_pkr"]
    m["aov_gross_pkr"] = row["gross_revenue_pkr"] / row["orders_paid"]
    m["aov_net_pkr"] = m["net_revenue_pkr"] / row["orders_paid"]
    m["refund_rate"] = row["refund_orders"] / row["orders_paid"]
    if row["spend_pkr"] > 0:
        m["cac_pkr"] = row["spend_pkr"] / row["orders_paid"]
        m["roas_net"] = m["net_revenue_pkr"] / row["spend_pkr"]
        m["roas_gross"] = row["gross_revenue_pkr"] / row["spend_pkr"]
        for s in STAGES:
            m[f"cost_per_{s}"] = row["spend_pkr"] / row[s]
    else:
        m["cac_pkr"] = m["roas_net"] = m["roas_gross"] = None
        for s in STAGES:
            m[f"cost_per_{s}"] = None
    return m


def main():
    con = sqlite3.connect(ROOT / "data" / "processed" / "funnel.db")
    con.row_factory = sqlite3.Row

    channels = {}
    for r in con.execute("SELECT * FROM v_channel_funnel"):
        channels[r["channel"]] = funnel_metrics(dict(r))
    order = ["Meta Ads", "Google Ads", "TikTok", "Organic Search",
             "WhatsApp", "Referral"]
    channels = {c: channels[c] for c in order}

    total_row = {k: sum(channels[c][k] for c in order) for k in
                 STAGES + ["spend_pkr", "gross_revenue_pkr", "refunds_pkr",
                           "refund_orders"]}
    total = funnel_metrics(total_row)
    # Blended CAC/ROAS over paid channels only (honest denominator).
    paid_spend = sum(channels[c]["spend_pkr"] for c in PAID)
    paid_orders = sum(channels[c]["orders_paid"] for c in PAID)
    paid_net = sum(channels[c]["net_revenue_pkr"] for c in PAID)
    total["paid_cac_pkr"] = paid_spend / paid_orders
    total["paid_roas_net"] = paid_net / paid_spend

    devices = {r["device"]: funnel_metrics(
        {**dict(r), "spend_pkr": 0, "gross_revenue_pkr": r["net_revenue_pkr"],
         "refunds_pkr": 0, "refund_orders": 0})
        for r in con.execute("SELECT * FROM v_device_funnel")}
    # Device rows above reuse net as gross only for stage/CR math;
    # money fields for devices are reported from net directly.
    for d in devices.values():
        d.pop("aov_gross_pkr"); d.pop("refund_rate")

    weekly = [dict(r) for r in con.execute(
        "SELECT * FROM v_weekly_funnel ORDER BY week_start")]
    for w in weekly:
        w["conversion_rate"] = w["orders_paid"] / w["sessions"]
        w["view_rate"] = w["product_views"] / w["sessions"]
    daily = [dict(r) for r in con.execute(
        "SELECT * FROM v_daily_total ORDER BY date")]
    for d in daily:
        d["conversion_rate"] = d["orders_paid"] / d["sessions"]
        d["view_rate"] = d["product_views"] / d["sessions"]

    # --- trap detection, from the data (not from the generator) ---
    med_view = statistics.median(d["view_rate"] for d in daily)
    gap_days = [d["date"] for d in daily if d["view_rate"] < 0.6 * med_view]
    tiktok_daily = [dict(r) for r in con.execute(
        "SELECT date, SUM(sessions) s, SUM(product_views) v "
        "FROM fact_funnel_daily WHERE channel='TikTok' GROUP BY date "
        "ORDER BY date")]
    med_tt_sessions = statistics.median(r["s"] for r in tiktok_daily)
    bot_days = [r["date"] for r in tiktok_daily
                if r["s"] > 1.8 * med_tt_sessions
                and r["v"] / r["s"] < 0.10]

    claims = {r["platform"]: dict(r) for r in con.execute(
        "SELECT platform, SUM(claimed_orders) claimed_orders, "
        "SUM(claimed_revenue_pkr) claimed_revenue_pkr "
        "FROM platform_reported GROUP BY platform")}
    claimed_orders = sum(c["claimed_orders"] for c in claims.values())
    attribution = {
        "claimed_orders_total": claimed_orders,
        "actual_paid_orders_lastclick": paid_orders,
        "overclaim_orders": claimed_orders - paid_orders,
        "overclaim_pct": (claimed_orders - paid_orders) / paid_orders,
        "by_platform": {p: {
            "claimed_orders": claims[p]["claimed_orders"],
            "actual_orders": channels[p]["orders_paid"],
            "claimed_revenue_pkr": claims[p]["claimed_revenue_pkr"],
            "actual_gross_revenue_pkr": channels[p]["gross_revenue_pkr"],
            "overclaim_pct": claims[p]["claimed_orders"]
            / channels[p]["orders_paid"] - 1} for p in PAID},
    }

    # --- statistics ---
    # Chi-square: channel (6) x converted (yes/no), df = 5.
    tot_s, tot_o = total["sessions"], total["orders_paid"]
    chi2 = 0.0
    for c in order:
        s, o = channels[c]["sessions"], channels[c]["orders_paid"]
        for obs, exp in ((o, s * tot_o / tot_s),
                         (s - o, s * (tot_s - tot_o) / tot_s)):
            chi2 += (obs - exp) ** 2 / exp
    best = max(order, key=lambda c: channels[c]["conversion_rate"])
    worst = min(order, key=lambda c: channels[c]["conversion_rate"])
    z_bw, p_bw = two_prop_z(channels[best]["orders_paid"],
                            channels[best]["sessions"],
                            channels[worst]["orders_paid"],
                            channels[worst]["sessions"])
    z_dev, p_dev = two_prop_z(devices["desktop"]["orders_paid"],
                              devices["desktop"]["sessions"],
                              devices["mobile"]["orders_paid"],
                              devices["mobile"]["sessions"])
    # Google vs Meta: the two serious paid channels.
    z_gm, p_gm = two_prop_z(channels["Google Ads"]["orders_paid"],
                            channels["Google Ads"]["sessions"],
                            channels["Meta Ads"]["orders_paid"],
                            channels["Meta Ads"]["sessions"])
    stats = {
        "chi2_channel_x_converted": chi2, "chi2_df": 5,
        "chi2_p": chi2_sf(chi2, 5),
        "best_channel": best, "worst_channel": worst,
        "z_best_vs_worst": z_bw, "p_best_vs_worst": p_bw,
        "z_google_vs_meta": z_gm, "p_google_vs_meta": p_gm,
        "z_desktop_vs_mobile": z_dev, "p_desktop_vs_mobile": p_dev,
    }

    summary = {
        "store": "Multan Bazaar Online (SAMPLE, fictional)",
        "period": {"start": daily[0]["date"], "end": daily[-1]["date"],
                   "days": len(daily)},
        "attribution": "last-click (store truth); platform claims shown "
                       "separately, never summed",
        "total": total, "channels": channels, "devices": devices,
        "weekly": weekly, "stats": stats,
        "traps": {"tracking_gap_days": gap_days,
                  "median_daily_view_rate": med_view,
                  "tiktok_bot_spike_days": bot_days,
                  "tiktok_median_daily_sessions": med_tt_sessions,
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
              [{"channel": c, **channels[c]} for c in PAID],
              ["channel", "spend_pkr"] + [f"cost_per_{s}" for s in STAGES]
              + ["cac_pkr", "roas_net", "roas_gross"])
    print(f"sessions {tot_s:,}  orders {tot_o:,}  "
          f"CR {total['conversion_rate']:.2%}  "
          f"net PKR {total['net_revenue_pkr']:,}  "
          f"paid CAC PKR {total['paid_cac_pkr']:,.0f}  "
          f"paid ROAS {total['paid_roas_net']:.2f}x")
    print(f"gap days {gap_days}  bot days {bot_days}  "
          f"overclaim {attribution['overclaim_pct']:.1%}  "
          f"chi2 {chi2:,.0f} (df 5)")
    con.close()


if __name__ == "__main__":
    main()
