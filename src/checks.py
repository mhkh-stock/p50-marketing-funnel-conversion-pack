#!/usr/bin/env python3
"""Verification suite for P50 -- independent recompute, 0 trust.

Re-aggregates the raw CSVs with its own code (not src/analysis.py),
recomputes every headline, then cross-checks: every summary-JSON
field (channels, total, devices, weekly, statistics, traps,
attribution), all four output CSVs, the SQLite views, the VALUES of
all 10 SQL queries, the LibreOffice-recalculated workbook (every
funnel/dashboard/weekly/stage-cost cell, Daily_Data totals, and a
scan for formula errors), the PDF text and the README numbers.
Statistics are verified independently: Wilson CIs by direct
formula, chi-square statistic by hand and its p-value function
against known critical values + numerical integration, z-tests by
direct formula. Trap detection (gap days, bot spikes, overclaim)
is re-derived from the raw data. Channels, devices, dates and
paid-ness are derived from the data, never assumed from the SAMPLE
shape, and edge-case unit regressions cover zero denominators,
underflowed p-values and strict input parsing.

Run: python3 src/checks.py (after src/run_all.py steps)
"""
import csv
import hashlib
import json
import math
import re
import sqlite3
import statistics
import sys
import zlib
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW, OUT = ROOT / "data" / "raw", ROOT / "outputs"
STAGES = ["sessions", "product_views", "add_to_cart", "checkout_start",
          "orders_paid"]
MONEY = ["spend_pkr", "gross_revenue_pkr", "refunds_pkr", "refund_orders"]
KNOWN_ORDER = ["Meta Ads", "Google Ads", "TikTok", "Organic Search",
               "WhatsApp", "Referral"]

CHECKS = 0
FAILURES = []


def check(name, condition, detail=""):
    global CHECKS
    CHECKS += 1
    if not condition:
        FAILURES.append(f"{name}: {detail}")
        print(f"FAIL {name} {detail}")


def close(name, got, want, tol=0.01):
    if want is None:
        check(name, got is None, f"got {got}, want None (n/a)")
    else:
        check(name, got is not None and abs(float(got) - float(want)) <= tol,
              f"got {got}, want {want}")


def ratio(num, den):
    return num / den if den else None


def wilson(k, n):
    if n == 0:
        return None, None
    z = 1.959963984540054
    p = k / n
    den = 1 + z * z / n
    c = (p + z * z / (2 * n)) / den
    h = z * math.sqrt((p * (1 - p) + z * z / (4 * n)) / n) / den
    return max(0.0, c - h), min(1.0, c + h)


def expected_metrics(a):
    """Every derived field, recomputed from raw aggregates."""
    m = {}
    for x, y in zip(STAGES, STAGES[1:]):
        m[f"{y}_rate"] = ratio(a[y], a[x])
        m[f"dropoff_{x}_to_{y}"] = (None if m[f"{y}_rate"] is None
                                    else 1 - m[f"{y}_rate"])
    m["conversion_rate"] = ratio(a["orders_paid"], a["sessions"])
    m["cr_ci95_low"], m["cr_ci95_high"] = wilson(a["orders_paid"],
                                                 a["sessions"])
    m["net_revenue_pkr"] = a["gross_revenue_pkr"] - a["refunds_pkr"]
    m["aov_gross_pkr"] = ratio(a["gross_revenue_pkr"], a["orders_paid"])
    m["aov_net_pkr"] = ratio(m["net_revenue_pkr"], a["orders_paid"])
    m["refund_rate"] = ratio(a["refund_orders"], a["orders_paid"])
    if a["spend_pkr"] > 0:
        m["cac_pkr"] = ratio(a["spend_pkr"], a["orders_paid"])
        m["roas_net"] = m["net_revenue_pkr"] / a["spend_pkr"]
        m["roas_gross"] = a["gross_revenue_pkr"] / a["spend_pkr"]
        for st in STAGES:
            m[f"cost_per_{st}"] = ratio(a["spend_pkr"], a[st])
    else:
        m["cac_pkr"] = m["roas_net"] = m["roas_gross"] = None
        for st in STAGES:
            m[f"cost_per_{st}"] = None
    return m


def check_metrics(prefix, got, agg):
    for k in STAGES + MONEY:
        check(f"{prefix} {k}", got[k] == agg[k], f"{got[k]} vs {agg[k]}")
    for k, want in expected_metrics(agg).items():
        if isinstance(want, int):
            check(f"{prefix} {k}", got[k] == want, f"{got[k]} vs {want}")
        else:
            close(f"{prefix} {k}", got[k], want, 1e-9)


def main():
    rows = list(csv.DictReader(open(RAW / "funnel_daily_SAMPLE.csv",
                                    newline="", encoding="utf-8-sig")))
    for r in rows:
        r["channel"] = r["channel"].strip()
        r["device"] = r["device"].strip().lower()
        for k in STAGES + MONEY:
            r[k] = int(r[k])
    claims_path = RAW / "platform_reported_SAMPLE.csv"
    claims = list(csv.DictReader(open(claims_path, newline="",
                                      encoding="utf-8-sig"))) \
        if claims_path.exists() else []
    for c in claims:
        c["platform"] = c["platform"].strip()
        c["claimed_orders"] = int(c["claimed_orders"])
        c["claimed_revenue_pkr"] = int(c["claimed_revenue_pkr"])
    s = json.loads((OUT / "funnel_summary.json").read_text("utf-8"))

    order = sorted({r["channel"] for r in rows}, key=lambda c: (
        KNOWN_ORDER.index(c) if c in KNOWN_ORDER else len(KNOWN_ORDER),
        c.lower()))
    devices = sorted({r["device"] for r in rows},
                     key=lambda d: ({"mobile": 0, "desktop": 1}.get(d, 2), d))
    paid = [c for c in order
            if any(r["spend_pkr"] > 0 for r in rows if r["channel"] == c)
            or c in {c["platform"] for c in claims}]
    dates = sorted({r["date"] for r in rows})

    # ---- raw data integrity ----
    check("raw rows present", len(rows) > 0, str(len(rows)))
    check("raw keys unique",
          len({(r["date"], r["channel"], r["device"]) for r in rows})
          == len(rows))
    check("raw dates valid ISO", all(
        date.fromisoformat(d).isoformat() == d for d in dates))
    check("summary period", s["period"] == {
        "start": dates[0], "end": dates[-1], "days": len(dates)},
        str(s["period"]))
    check("summary channels", list(s["channels"]) == order,
          str(list(s["channels"])))
    check("summary devices", list(s["devices"]) == devices,
          str(list(s["devices"])))
    check("summary paid channels", s["paid_channels"] == paid,
          str(s["paid_channels"]))
    check("monotonicity every row", all(
        r["sessions"] >= r["product_views"] >= r["add_to_cart"]
        >= r["checkout_start"] >= r["orders_paid"] >= 0 for r in rows))
    check("no negative money/counts", all(
        r[k] >= 0 for r in rows for k in STAGES + MONEY))
    check("refunds bounded", all(
        r["refund_orders"] <= r["orders_paid"]
        and r["refunds_pkr"] <= r["gross_revenue_pkr"] for r in rows))
    check("claim platforms are channels",
          {c["platform"] for c in claims} <= set(order))
    check("claim keys unique",
          len({(c["week_start"], c["platform"]) for c in claims})
          == len(claims))

    # ---- independent aggregation: JSON channels/total/devices ----
    agg = defaultdict(lambda: defaultdict(int))
    for r in rows:
        for k in STAGES + MONEY:
            agg[r["channel"]][k] += r[k]
            agg["TOTAL"][k] += r[k]
            agg["dev:" + r["device"]][k] += r[k]
    for c in order:
        check_metrics(f"json {c}", s["channels"][c], agg[c])
    check_metrics("json TOTAL", s["total"], agg["TOTAL"])
    for d in devices:
        check_metrics(f"json device {d}", s["devices"][d],
                      agg["dev:" + d])
    paid_spend = sum(agg[c]["spend_pkr"] for c in paid)
    paid_orders = sum(agg[c]["orders_paid"] for c in paid)
    paid_net = sum(agg[c]["gross_revenue_pkr"] - agg[c]["refunds_pkr"]
                   for c in paid)
    close("paid CAC", s["total"]["paid_cac_pkr"],
          ratio(paid_spend, paid_orders), 1e-9)
    close("paid ROAS", s["total"]["paid_roas_net"],
          ratio(paid_net, paid_spend), 1e-12)
    for c in paid:
        m = s["channels"][c]
        if m["roas_net"] is not None and m["roas_net"] < 1:
            check(f"{c} ROAS below 1 means CAC above net AOV",
                  m["cac_pkr"] is not None and m["aov_net_pkr"] is not None
                  and m["cac_pkr"] > m["aov_net_pkr"])

    # ---- weekly JSON, cellwise ----
    weekly_agg = defaultdict(lambda: defaultdict(int))
    for r in rows:
        d = date.fromisoformat(r["date"])
        wk = (d - timedelta(days=d.weekday())).isoformat()
        for k in STAGES + ["spend_pkr"]:
            weekly_agg[wk][k] += r[k]
        weekly_agg[wk]["net_revenue_pkr"] += \
            r["gross_revenue_pkr"] - r["refunds_pkr"]
    check("weekly JSON weeks",
          [w["week_start"] for w in s["weekly"]] == sorted(weekly_agg))
    for w in s["weekly"]:
        a = weekly_agg[w["week_start"]]
        for k in STAGES + ["spend_pkr", "net_revenue_pkr"]:
            check(f"weekly json {w['week_start']} {k}", w[k] == a[k],
                  f"{w[k]} vs {a[k]}")
        close(f"weekly json {w['week_start']} CR", w["conversion_rate"],
              ratio(a["orders_paid"], a["sessions"]), 1e-12)
        close(f"weekly json {w['week_start']} view rate", w["view_rate"],
              ratio(a["product_views"], a["sessions"]), 1e-12)

    # ---- statistics, independently ----
    tot_s, tot_o = agg["TOTAL"]["sessions"], agg["TOTAL"]["orders_paid"]
    live = [c for c in order if agg[c]["sessions"] > 0]
    chi2 = None
    if len(live) >= 2 and 0 < tot_o < tot_s:
        chi2 = 0.0
        for c in live:
            ss, oo = agg[c]["sessions"], agg[c]["orders_paid"]
            chi2 += (oo - ss * tot_o / tot_s) ** 2 / (ss * tot_o / tot_s)
            chi2 += ((ss - oo) - ss * (tot_s - tot_o) / tot_s) ** 2 \
                / (ss * (tot_s - tot_o) / tot_s)
    close("chi2 statistic", s["stats"]["chi2_channel_x_converted"], chi2,
          1e-6)
    check("chi2 df", s["stats"]["chi2_df"] ==
          (len(live) - 1 if chi2 is not None else None))
    sys.path.insert(0, str(ROOT / "src"))
    from analysis import chi2_sf, funnel_metrics, p_value, two_prop_z, \
        wilson as analysis_wilson  # noqa: E402  (functions under test)
    close("chi2_sf 5% crit", chi2_sf(11.0705, 5), 0.05, 5e-4)
    close("chi2_sf 1% crit", chi2_sf(15.0863, 5), 0.01, 5e-4)
    close("chi2_sf 0.1% crit", chi2_sf(20.515, 5), 0.001, 2e-4)
    def pdf5(x):
        return x ** 1.5 * math.exp(-x / 2) / (2 ** 2.5 * math.gamma(2.5))
    n, a, b = 20000, 8.0, 200.0
    h = (b - a) / n
    integ = h / 3 * (pdf5(a) + pdf5(b) + sum(
        (4 if i % 2 else 2) * pdf5(a + i * h) for i in range(1, n)))
    close("chi2_sf vs Simpson integration", chi2_sf(8.0, 5), integ, 1e-6)
    check("chi2 p never stored as 0",
          s["stats"]["chi2_p"] is None or s["stats"]["chi2_p"] > 0)
    if chi2 is not None:
        p = chi2_sf(chi2, len(live) - 1)
        check("chi2 p display", s["stats"]["chi2_p_display"] ==
              ("<0.001" if p < 0.001 else f"{p:.3f}"))

    def ztest(k1, n1, k2, n2):
        if not n1 or not n2:
            return None
        p = (k1 + k2) / (n1 + n2)
        se = math.sqrt(p * (1 - p) * (1 / n1 + 1 / n2))
        return None if se == 0 else (k1 / n1 - k2 / n2) / se

    cr = {c: ratio(agg[c]["orders_paid"], agg[c]["sessions"])
          for c in live}
    best = max(cr, key=cr.get) if cr else None
    worst = min(cr, key=cr.get) if cr else None
    check("best/worst channels", s["stats"]["best_channel"] == best
          and s["stats"]["worst_channel"] == worst,
          f"{s['stats']['best_channel']}/{s['stats']['worst_channel']} "
          f"vs {best}/{worst}")
    close("z best vs worst", s["stats"]["z_best_vs_worst"],
          ztest(agg[best]["orders_paid"], agg[best]["sessions"],
                agg[worst]["orders_paid"], agg[worst]["sessions"])
          if best and worst and best != worst else None, 1e-9)
    close("z google vs meta", s["stats"]["z_google_vs_meta"],
          ztest(agg["Google Ads"]["orders_paid"],
                agg["Google Ads"]["sessions"],
                agg["Meta Ads"]["orders_paid"], agg["Meta Ads"]["sessions"])
          if "Google Ads" in agg and "Meta Ads" in agg else None, 1e-9)
    close("z desktop vs mobile", s["stats"]["z_desktop_vs_mobile"],
          ztest(agg["dev:desktop"]["orders_paid"],
                agg["dev:desktop"]["sessions"],
                agg["dev:mobile"]["orders_paid"],
                agg["dev:mobile"]["sessions"])
          if "dev:desktop" in agg and "dev:mobile" in agg else None, 1e-9)
    for key in ("p_best_vs_worst", "p_google_vs_meta",
                "p_desktop_vs_mobile"):
        check(f"{key} never stored as 0",
              s["stats"][key] is None or s["stats"][key] > 0)

    # ---- unit regressions: edge values must be n/a, never crashes --
    check("wilson empty", analysis_wilson(0, 0) == (None, None))
    lo, hi = analysis_wilson(0, 100)
    check("wilson zero successes", lo < 1e-12 and 0 < hi < 0.1)
    zero = funnel_metrics({k: 0 for k in STAGES + MONEY})
    check("zero funnel rates n/a", zero["conversion_rate"] is None
          and zero["aov_net_pkr"] is None and zero["cac_pkr"] is None
          and zero["cr_ci95_low"] is None)
    spend_no_orders = funnel_metrics(
        {**{k: 0 for k in STAGES + MONEY}, "sessions": 100,
         "spend_pkr": 5000})
    check("spend without orders: CAC n/a, ROAS 0",
          spend_no_orders["cac_pkr"] is None
          and spend_no_orders["roas_net"] == 0.0
          and spend_no_orders["cost_per_sessions"] == 50.0)
    check("z-test empty group", two_prop_z(0, 0, 5, 100) == (None, None))
    check("z-test both zero", two_prop_z(0, 100, 0, 100) == (0.0, 1.0))
    check("p_value underflow", p_value(0.0) == (None, "<0.001"))
    check("p_value ordinary", p_value(0.0421) == (0.0421, "0.042"))
    from build_db import parse_date, parse_int  # noqa: E402
    for bad in ("1378.0", "1,378", "inf", "nan", "", "12a"):
        try:
            parse_int(bad, "test")
            rejected = False
        except SystemExit:
            rejected = True
        check(f"parse_int rejects {bad!r}", rejected)
    check("parse_int accepts plain", parse_int(" 42 ", "test") == 42)
    try:
        parse_date("2026-13-45", "test")
        rejected = False
    except SystemExit:
        rejected = True
    check("parse_date rejects impossible date", rejected)

    # ---- traps re-derived ----
    daily = defaultdict(lambda: defaultdict(int))
    for r in rows:
        for k in STAGES + ["spend_pkr"]:
            daily[r["date"]][k] += r[k]
        daily[r["date"]]["net_revenue_pkr"] += \
            r["gross_revenue_pkr"] - r["refunds_pkr"]
    rates = [daily[d]["product_views"] / daily[d]["sessions"]
             for d in dates if daily[d]["sessions"]]
    med = statistics.median(rates) if rates else None
    gap = [d for d in dates if med and daily[d]["sessions"]
           and daily[d]["product_views"] / daily[d]["sessions"]
           < 0.6 * med]
    check("gap days detected", gap == s["traps"]["tracking_gap_days"],
          str(gap))
    close("median daily view rate",
          s["traps"]["median_daily_view_rate"], med, 1e-12)
    bot = []
    for c in order:
        cd = defaultdict(lambda: [0, 0])
        for r in rows:
            if r["channel"] == c:
                cd[r["date"]][0] += r["sessions"]
                cd[r["date"]][1] += r["product_views"]
        med_c = statistics.median(v[0] for v in cd.values())
        close(f"median daily sessions {c}",
              s["traps"]["channel_median_daily_sessions"][c], med_c, 1e-9)
        for d in sorted(cd):
            sess, views = cd[d]
            if med_c and sess > 1.8 * med_c and sess \
                    and views / sess < 0.10:
                bot.append({"channel": c, "date": d, "sessions": sess,
                            "view_rate": views / sess})
    bot.sort(key=lambda x: (x["date"], x["channel"]))
    got_bot = s["traps"]["bot_spike_days"]
    check("bot spikes detected",
          [(x["channel"], x["date"], x["sessions"]) for x in got_bot]
          == [(x["channel"], x["date"], x["sessions"]) for x in bot],
          str(got_bot))
    for g, w in zip(got_bot, bot):
        close(f"bot view rate {w['channel']} {w['date']}",
              g["view_rate"], w["view_rate"], 1e-12)
    check("tiktok bot days key",
          s["traps"]["tiktok_bot_spike_days"]
          == [x["date"] for x in bot if x["channel"] == "TikTok"])
    claimed = sum(c["claimed_orders"] for c in claims)
    att = s["traps"]["attribution_double_count"]
    claiming_actual = sum(agg[p]["orders_paid"]
                          for p in {c["platform"] for c in claims})
    check("claimed orders", att["claimed_orders_total"] == claimed)
    check("actual paid orders", att["actual_paid_orders_lastclick"]
          == paid_orders)
    check("actual claiming orders",
          att["actual_claiming_platform_orders_lastclick"]
          == claiming_actual)
    check("overclaim orders", att["overclaim_orders"]
          == claimed - claiming_actual)
    close("overclaim pct", att["overclaim_pct"],
          ratio(claimed - claiming_actual, claiming_actual)
          if claims else None, 1e-12)
    for p in {c["platform"] for c in claims}:
        pc = [c for c in claims if c["platform"] == p]
        entry = att["by_platform"][p]
        check(f"attribution {p} claimed", entry["claimed_orders"]
              == sum(c["claimed_orders"] for c in pc))
        check(f"attribution {p} actual", entry["actual_orders"]
              == agg[p]["orders_paid"])
        check(f"attribution {p} claimed revenue",
              entry["claimed_revenue_pkr"]
              == sum(c["claimed_revenue_pkr"] for c in pc))
        check(f"attribution {p} actual gross",
              entry["actual_gross_revenue_pkr"]
              == agg[p]["gross_revenue_pkr"])
        close(f"attribution {p} overclaim pct", entry["overclaim_pct"],
              ratio(entry["claimed_orders"], agg[p]["orders_paid"]) - 1
              if agg[p]["orders_paid"] else None, 1e-12)

    # ---- output CSVs, cellwise ----
    def read_out(name):
        return list(csv.DictReader(open(OUT / name, newline="",
                                        encoding="utf-8")))

    def csv_num(v):
        return None if v == "" else float(v)

    fc = {r["channel"]: r for r in read_out("funnel_by_channel_SAMPLE.csv")}
    check("channel CSV rows", list(fc) == order, str(list(fc)))
    for c in order:
        exp = {**{k: agg[c][k] for k in STAGES + MONEY},
               **expected_metrics(agg[c])}
        for col, want in exp.items():
            if col not in fc[c]:
                continue
            if isinstance(want, int):
                check(f"csv {c} {col}", int(fc[c][col]) == want)
            else:
                close(f"csv {c} {col}", csv_num(fc[c][col]), want, 1e-6)
    wk = read_out("weekly_funnel_SAMPLE.csv")
    check("weekly CSV weeks",
          [r["week_start"] for r in wk] == sorted(weekly_agg))
    for r in wk:
        a = weekly_agg[r["week_start"]]
        want = [a[k] for k in STAGES] + [
            ratio(a["product_views"], a["sessions"]),
            ratio(a["orders_paid"], a["sessions"]),
            a["spend_pkr"], a["net_revenue_pkr"]]
        got = [int(r[k]) for k in STAGES] + [
            csv_num(r["view_rate"]), csv_num(r["conversion_rate"]),
            int(r["spend_pkr"]), int(r["net_revenue_pkr"])]
        check(f"weekly csv {r['week_start']}",
              all((g is None and w is None) or
                  (g is not None and w is not None
                   and abs(g - w) <= 1e-6)
                  for g, w in zip(got, want)), f"{got} vs {want}")
    dy = read_out("daily_funnel_SAMPLE.csv")
    check("daily CSV dates", [r["date"] for r in dy] == dates)
    for r in dy:
        a = daily[r["date"]]
        want = [a[k] for k in STAGES] + [
            ratio(a["product_views"], a["sessions"]),
            ratio(a["orders_paid"], a["sessions"]),
            a["spend_pkr"], a["net_revenue_pkr"]]
        got = [int(r[k]) for k in STAGES] + [
            csv_num(r["view_rate"]), csv_num(r["conversion_rate"]),
            int(r["spend_pkr"]), int(r["net_revenue_pkr"])]
        check(f"daily csv {r['date']}",
              all((g is None and w is None) or
                  (g is not None and w is not None
                   and abs(g - w) <= 1e-6)
                  for g, w in zip(got, want)), f"{got} vs {want}")
    scsv = {r["channel"]: r for r in read_out("stage_costs_SAMPLE.csv")}
    check("stage-cost CSV paid only", list(scsv) == paid, str(list(scsv)))
    for c in paid:
        exp = expected_metrics(agg[c])
        check(f"stage csv {c} spend",
              int(scsv[c]["spend_pkr"]) == agg[c]["spend_pkr"])
        for col in [f"cost_per_{st}" for st in STAGES] + \
                ["cac_pkr", "roas_net", "roas_gross"]:
            close(f"stage csv {c} {col}", csv_num(scsv[c][col]),
                  exp[col], 1e-6)

    # ---- SQLite views + SQL query values ----
    con = sqlite3.connect(ROOT / "data" / "processed" / "funnel.db")
    con.row_factory = sqlite3.Row
    check("db dim paid flags",
          {r["channel"]: r["is_paid"] for r in con.execute(
              "SELECT * FROM dim_channel")}
          == {c: (1 if c in paid else 0) for c in order})
    for r in con.execute("SELECT * FROM v_channel_funnel"):
        for k in STAGES + MONEY + ["net_revenue_pkr"]:
            want = agg[r["channel"]][k] if k != "net_revenue_pkr" else \
                agg[r["channel"]]["gross_revenue_pkr"] \
                - agg[r["channel"]]["refunds_pkr"]
            check(f"db view {r['channel']} {k}", r[k] == want)
    for r in con.execute("SELECT * FROM v_device_funnel"):
        for k in STAGES + MONEY + ["net_revenue_pkr"]:
            want = agg["dev:" + r["device"]][k] \
                if k != "net_revenue_pkr" else \
                agg["dev:" + r["device"]]["gross_revenue_pkr"] \
                - agg["dev:" + r["device"]]["refunds_pkr"]
            check(f"db device view {r['device']} {k}", r[k] == want)
    check("db weekly reconciles", con.execute(
        "SELECT SUM(sessions), SUM(orders_paid) FROM v_weekly_funnel"
    ).fetchone()[:] == (tot_s, tot_o))
    check("db daily reconciles", con.execute(
        "SELECT SUM(sessions), SUM(orders_paid) FROM v_daily_total"
    ).fetchone()[:] == (tot_s, tot_o))

    sql = (ROOT / "sql" / "analysis_queries.sql").read_text("utf-8")
    sql_body = "\n".join(l for l in sql.splitlines()
                         if not l.strip().startswith("--"))
    queries = [q.strip() for q in sql_body.split(";")
               if "SELECT" in q.upper()]
    check("10 SQL queries", len(queries) == 10, str(len(queries)))
    results = []
    for i, q in enumerate(queries, 1):
        res = [tuple(r) for r in con.execute(q)]
        results.append(res)
        check(f"Q{i} returns rows", len(res) > 0)
    net_total = agg["TOTAL"]["gross_revenue_pkr"] \
        - agg["TOTAL"]["refunds_pkr"]
    q1 = results[0][0]
    check("Q1 values", q1[0] == tot_s and q1[1] == tot_o
          and abs(q1[2] - round(100 * tot_o / tot_s, 2)) < 0.011
          and q1[3] == agg["TOTAL"]["spend_pkr"] and q1[4] == net_total,
          str(q1))
    q2 = {r[0]: r for r in results[1]}
    check("Q2 channels", set(q2) == set(order))
    check("Q2 sorted by CR desc",
          [r[0] for r in results[1]]
          == sorted(order, key=lambda c: -(cr.get(c) or 0)))
    for c in order:
        r, a = q2[c], agg[c]
        check(f"Q2 {c} counts", r[1:6] == tuple(a[k] for k in STAGES))
        for j, (x, y) in enumerate(zip(STAGES, STAGES[1:])):
            close(f"Q2 {c} {y} pct", r[6 + j],
                  round(100 * a[y] / a[x], 1) if a[x] else None, 0.051)
        close(f"Q2 {c} cr pct", r[10],
              round(100 * a["orders_paid"] / a["sessions"], 2)
              if a["sessions"] else None, 0.0051)
    q3 = {r[0]: r for r in results[2]}
    check("Q3 paid spenders only",
          set(q3) == {c for c in order if agg[c]["spend_pkr"] > 0})
    for c, r in q3.items():
        a, exp = agg[c], expected_metrics(agg[c])
        check(f"Q3 {c} spend/orders", r[1] == a["spend_pkr"]
              and r[2] == a["orders_paid"])
        close(f"Q3 {c} CAC", r[3], round(exp["cac_pkr"])
              if exp["cac_pkr"] is not None else None, 0.51)
        close(f"Q3 {c} AOV net", r[4], round(exp["aov_net_pkr"])
              if exp["aov_net_pkr"] is not None else None, 0.51)
        close(f"Q3 {c} ROAS", r[5], round(exp["roas_net"], 2), 0.0051)
        close(f"Q3 {c} refund pct", r[6],
              round(100 * exp["refund_rate"], 1)
              if exp["refund_rate"] is not None else None, 0.051)
    q4 = {r[0]: r for r in results[3]}
    check("Q4 paid spenders only", set(q4) == set(q3))
    for c, r in q4.items():
        exp = expected_metrics(agg[c])
        for j, st in enumerate(STAGES):
            want = exp[f"cost_per_{st}"]
            close(f"Q4 {c} cost/{st}", r[1 + j],
                  round(want, 1) if st != "orders_paid" else round(want)
                  if want is not None else None, 0.51)
    q5 = {r[0]: r for r in results[4]}
    check("Q5 devices", set(q5) == set(devices))
    for d in devices:
        a = agg["dev:" + d]
        check(f"Q5 {d} counts", q5[d][1] == a["sessions"]
              and q5[d][2] == a["orders_paid"]
              and q5[d][5] == a["gross_revenue_pkr"] - a["refunds_pkr"])
        close(f"Q5 {d} share pct", q5[d][3],
              round(100 * a["sessions"] / tot_s, 1), 0.051)
        close(f"Q5 {d} cr pct", q5[d][4],
              round(100 * a["orders_paid"] / a["sessions"], 2)
              if a["sessions"] else None, 0.0051)
    check("Q6 weeks", [r[0] for r in results[5]] == sorted(weekly_agg))
    for r in results[5]:
        a = weekly_agg[r[0]]
        check(f"Q6 {r[0]} counts", r[1] == a["sessions"]
              and r[2] == a["orders_paid"] and r[4] == a["spend_pkr"]
              and r[5] == a["net_revenue_pkr"])
        close(f"Q6 {r[0]} cr pct", r[3],
              round(100 * a["orders_paid"] / a["sessions"], 2)
              if a["sessions"] else None, 0.0051)
    check("Q7 gap days", [r[0] for r in results[6]] == gap,
          str(results[6]))
    for r in results[6]:
        check(f"Q7 {r[0]} counts", r[1] == daily[r[0]]["sessions"]
              and r[2] == daily[r[0]]["product_views"]
              and r[3] == daily[r[0]]["orders_paid"])
    check("Q8 bot spikes",
          [(r[0], r[1], r[2]) for r in results[7]]
          == [(x["channel"], x["date"], x["sessions"]) for x in bot],
          str(results[7]))
    q9 = {r[0]: r for r in results[8]}
    check("Q9 platforms", set(q9) == {c["platform"] for c in claims})
    for p, r in q9.items():
        entry = att["by_platform"][p]
        check(f"Q9 {p} values", r[1] == entry["claimed_orders"]
              and r[2] == entry["actual_orders"]
              and r[4] == entry["claimed_revenue_pkr"]
              and r[5] == entry["actual_gross_revenue_pkr"])
        close(f"Q9 {p} overclaim pct", r[3],
              round(100 * entry["overclaim_pct"], 1)
              if entry["overclaim_pct"] is not None else None, 0.051)
    q10 = {r[0]: r for r in results[9]}
    check("Q10 channels", set(q10) == set(order))
    for c in order:
        a = agg[c]
        check(f"Q10 {c} leaks", q10[c][1:] == (
            a["sessions"] - a["product_views"],
            a["product_views"] - a["add_to_cart"],
            a["add_to_cart"] - a["checkout_start"],
            a["checkout_start"] - a["orders_paid"]))
    con.close()

    # ---- workbook (LibreOffice-recalculated values) ----
    from openpyxl import load_workbook
    recalc = OUT / ".recalc" / "funnel_workbook_SAMPLE.xlsx"
    check("recalc workbook exists", recalc.exists(),
          "run src/recalc.py first")
    if recalc.exists():
        wb = load_workbook(recalc, data_only=True)
        check("workbook sheets", wb.sheetnames == [
            "ReadMe", "Dashboard", "Funnel_by_Channel", "Weekly_Trend",
            "Stage_Costs", "Daily_Data", "Method"], str(wb.sheetnames))
        errors = [f"{ws.title}!{c.coordinate}={c.value}"
                  for ws in wb.worksheets for row in ws.iter_rows()
                  for c in row if isinstance(c.value, str)
                  and c.value.startswith("#")]
        check("workbook no formula errors", not errors, "; ".join(errors))
        fws = wb["Funnel_by_Channel"]
        for i, c in enumerate(order):
            r, a, exp = 4 + i, agg[c], expected_metrics(agg[c])
            check(f"wb {c} label", fws.cell(r, 1).value == c)
            for j, k in enumerate(STAGES):
                close(f"wb {c} {k}", fws.cell(r, 2 + j).value, a[k], 0.5)
            for j, (x, y) in enumerate(zip(STAGES, STAGES[1:])):
                want = exp[f"{y}_rate"]
                got = fws.cell(r, 7 + j).value
                if want is None:
                    check(f"wb {c} {y} rate n/a", got == "n/a", str(got))
                else:
                    close(f"wb {c} {y} rate", got, want, 1e-9)
            close(f"wb {c} CR", fws.cell(r, 11).value,
                  exp["conversion_rate"], 1e-9)
            for j, k in enumerate(["spend_pkr", "gross_revenue_pkr",
                                   "refunds_pkr", "net_revenue_pkr"]):
                want = a[k] if k != "net_revenue_pkr" \
                    else exp["net_revenue_pkr"]
                close(f"wb {c} {k}", fws.cell(r, 12 + j).value, want, 0.5)
            close(f"wb {c} net AOV", fws.cell(r, 16).value,
                  exp["aov_net_pkr"], 0.01)
            if a["spend_pkr"] > 0:
                close(f"wb {c} CAC", fws.cell(r, 17).value,
                      exp["cac_pkr"], 0.01)
                close(f"wb {c} ROAS", fws.cell(r, 18).value,
                      exp["roas_net"], 1e-9)
            else:
                check(f"wb {c} CAC n/a",
                      fws.cell(r, 17).value == "n/a (unpaid)",
                      str(fws.cell(r, 17).value))
                check(f"wb {c} ROAS n/a",
                      fws.cell(r, 18).value == "n/a (unpaid)",
                      str(fws.cell(r, 18).value))
        tr = 4 + len(order)
        check("wb TOTAL label", fws.cell(tr, 1).value == "TOTAL")
        for j, k in enumerate(STAGES):
            close(f"wb TOTAL {k}", fws.cell(tr, 2 + j).value,
                  agg["TOTAL"][k], 0.5)
        close("wb TOTAL CR", fws.cell(tr, 11).value,
              ratio(tot_o, tot_s), 1e-9)
        close("wb TOTAL spend", fws.cell(tr, 12).value,
              agg["TOTAL"]["spend_pkr"], 0.5)
        close("wb TOTAL net", fws.cell(tr, 15).value, net_total, 0.5)
        close("wb TOTAL paid CAC", fws.cell(tr, 17).value,
              ratio(paid_spend, paid_orders), 0.01)
        close("wb TOTAL paid ROAS", fws.cell(tr, 18).value,
              ratio(paid_net, paid_spend), 1e-9)
        db = wb["Dashboard"]
        dash = {}
        for row in db.iter_rows(min_row=4, max_col=2):
            if row[0].value:
                dash[row[0].value] = row[1].value
        expected_dash = {
            "Sessions": tot_s, "Orders (paid)": tot_o,
            "Overall conversion": ratio(tot_o, tot_s),
            "Ad spend (PKR)": agg["TOTAL"]["spend_pkr"],
            "Gross revenue (PKR)": agg["TOTAL"]["gross_revenue_pkr"],
            "Refunds (PKR)": agg["TOTAL"]["refunds_pkr"],
            "Net revenue (PKR)": net_total,
            "Paid CAC (PKR/order)": ratio(paid_spend, paid_orders),
            "Paid ROAS (net)": ratio(paid_net, paid_spend),
        }
        if best:
            expected_dash[f"Best channel CR ({best})"] = cr[best]
        if worst and worst != best:
            expected_dash[f"Worst channel CR ({worst})"] = cr[worst]
        paid_roas = {c: expected_metrics(agg[c])["roas_net"]
                     for c in paid
                     if expected_metrics(agg[c])["roas_net"] is not None}
        if paid_roas:
            low = min(paid_roas, key=paid_roas.get)
            expected_dash[f"Lowest paid ROAS ({low}) — below 1 = "
                          f"losing money"] = paid_roas[low]
        for label, want in expected_dash.items():
            close(f"wb dashboard {label}", dash.get(label), want,
                  0.5 if abs(want or 0) > 10 else 1e-9)
        wt = wb["Weekly_Trend"]
        check("wb weekly labels",
              [wt.cell(r, 1).value for r in range(4, 4 + len(weekly_agg))]
              == sorted(weekly_agg))
        for i, wk_start in enumerate(sorted(weekly_agg)):
            r, a = 4 + i, weekly_agg[wk_start]
            close(f"wb weekly {wk_start} sessions",
                  wt.cell(r, 2).value, a["sessions"], 0.5)
            close(f"wb weekly {wk_start} views",
                  wt.cell(r, 3).value, a["product_views"], 0.5)
            close(f"wb weekly {wk_start} orders",
                  wt.cell(r, 4).value, a["orders_paid"], 0.5)
            close(f"wb weekly {wk_start} view %", wt.cell(r, 5).value,
                  ratio(a["product_views"], a["sessions"]), 1e-9)
            close(f"wb weekly {wk_start} CR", wt.cell(r, 6).value,
                  ratio(a["orders_paid"], a["sessions"]), 1e-9)
            close(f"wb weekly {wk_start} spend",
                  wt.cell(r, 7).value, a["spend_pkr"], 0.5)
            close(f"wb weekly {wk_start} net",
                  wt.cell(r, 8).value, a["net_revenue_pkr"], 0.5)
        sc = wb["Stage_Costs"]
        check("wb stage labels",
              [sc.cell(4 + i, 1).value for i in range(len(paid))] == paid)
        for i, c in enumerate(paid):
            r, exp = 4 + i, expected_metrics(agg[c])
            close(f"wb stage {c} spend", sc.cell(r, 2).value,
                  agg[c]["spend_pkr"], 0.5)
            for j, st in enumerate(STAGES):
                want = exp[f"cost_per_{st}"]
                got = sc.cell(r, 3 + j).value
                if want is None:
                    check(f"wb stage {c} cost/{st} n/a", got == "n/a",
                          str(got))
                else:
                    close(f"wb stage {c} cost/{st}", got, want, 0.01)
            close(f"wb stage {c} net AOV", sc.cell(r, 8).value,
                  exp["aov_net_pkr"], 0.01)
            close(f"wb stage {c} ROAS", sc.cell(r, 9).value,
                  exp["roas_net"], 1e-9)
        dd = wb["Daily_Data"]
        check("wb Daily_Data rows", dd.max_row == len(rows) + 1,
              str(dd.max_row))
        for j, k in enumerate(STAGES + MONEY[:3]):
            close(f"wb Daily_Data {k} column sum",
                  sum(dd.cell(r, 5 + j).value or 0
                      for r in range(2, dd.max_row + 1)),
                  agg["TOTAL"][k], 0.5)
        close("wb Daily_Data net column sum",
              sum(dd.cell(r, 13).value or 0
                  for r in range(2, dd.max_row + 1)), net_total, 0.5)
        check("wb Daily_Data channels",
              {dd.cell(r, 3).value for r in range(2, dd.max_row + 1)}
              == set(order))

    # ---- PDF text + README numbers (derived needles) ----
    pdf = (OUT / "funnel_report_SAMPLE.pdf").read_bytes()
    import base64
    text = ""
    for m in re.finditer(rb"stream\r?\n(.*?)endstream", pdf, re.S):
        try:
            raw = zlib.decompress(
                base64.a85decode(m.group(1).strip(), adobe=True))
        except Exception:
            continue
        if b" Tj" in raw or b" TJ" in raw:
            text += raw.decode("latin-1")
    text = "".join(re.findall(r"\((?:[^()\\]|\\.)*\)", text))
    text = text.replace(")(", "").replace("\\(", "(").replace("\\)", ")")
    losing = [c for c in paid
              if expected_metrics(agg[c])["roas_net"] is not None
              and expected_metrics(agg[c])["roas_net"] < 1]
    pdf_needles = [f"{tot_s:,}", f"{tot_o:,}", f"{net_total:,}",
                   "SAMPLE", dates[0], dates[-1]]
    pdf_needles += [f"{c} is losing money" for c in losing]
    if best:
        pdf_needles.append(f"{best} converts best")
    if att["overclaim_pct"] is not None:
        pdf_needles.append(f"{att['overclaim_pct']:.1%}")
    pdf_needles += gap[:1]
    for needle in pdf_needles:
        check(f"pdf contains {needle!r}", needle in text)

    readme = (ROOT / "README.md").read_text("utf-8")
    readme_needles = [f"{tot_s:,}", f"{tot_o:,}", f"{net_total:,}",
                      f"{agg['TOTAL']['gross_revenue_pkr']:,}",
                      f"{agg['TOTAL']['refunds_pkr']:,}",
                      f"{agg['TOTAL']['spend_pkr']:,}",
                      "Multan Bazaar Online", "SAMPLE"]
    if best:
        readme_needles.append(f"{cr[best]:.2%}")
    if worst:
        readme_needles.append(f"{cr[worst]:.2%}")
    for c in losing:
        exp = expected_metrics(agg[c])
        readme_needles += [f"ROAS {exp['roas_net']:.2f}x",
                           f"CAC PKR {exp['cac_pkr']:,.0f}"]
    if att["overclaim_pct"] is not None:
        readme_needles.append(f"{att['overclaim_pct']:.1%}")
    if chi2 is not None:
        readme_needles.append(f"{chi2:,.0f}")
    readme_needles += gap[:1] + [x["date"] for x in bot[:1]]
    for needle in readme_needles:
        check(f"README contains {needle!r}", needle in readme)

    # ---- pack hygiene ----
    lic = (ROOT / "LICENSE").read_bytes()
    blob = hashlib.sha1(b"blob " + str(len(lic)).encode() + b"\x00"
                        + lic).hexdigest()
    check("LICENSE canonical blob", blob.startswith("c21c637a"), blob)
    gitignore = (ROOT / ".gitignore").read_text("utf-8")
    check(".gitignore covers db + recalc",
          "*.db" in gitignore and ".recalc" in gitignore)
    ai_pattern = re.compile(
        r"\bAI\b|ChatGPT|Claude|GPT-\d|artificial intelligence")
    for rel in ["README.md", "PACKAGE-NOTE.md", "docs/method.md",
                "data/README.md", "data/schema.sql",
                "sql/analysis_queries.sql"] + \
            [f"src/{p.name}" for p in sorted((ROOT / "src").glob("*.py"))
             if p.name != "checks.py"]:
        content = (ROOT / rel).read_text("utf-8")
        check(f"no AI mention in {rel}", not ai_pattern.search(content))
    for name in ["funnel_stages.png", "weekly_trend.png", "cac_roas.png",
                 "device_cr.png"]:
        p = OUT / name
        data = p.read_bytes() if p.exists() else b""
        check(f"chart {name} is a real PNG",
              data[:8] == b"\x89PNG\r\n\x1a\n" and len(data) > 10000,
              f"{len(data)} bytes")

    print(f"\n{CHECKS} checks, {len(FAILURES)} failures")
    if FAILURES:
        for f in FAILURES:
            print(" -", f)
        sys.exit(1)
    print("ALL CHECKS PASSED")


if __name__ == "__main__":
    main()
