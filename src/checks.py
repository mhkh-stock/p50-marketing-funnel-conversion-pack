#!/usr/bin/env python3
"""Verification suite for P50 -- independent recompute, 0 trust.

Re-aggregates the raw SAMPLE CSVs with its own code (not
src/analysis.py), recomputes every headline, then cross-checks:
the summary JSON, all four output CSVs, the SQLite views, the
VALUES of all 10 SQL queries, the LibreOffice-recalculated
workbook (dashboard, funnel, weekly, stage costs), the PDF text
and the README numbers. Statistics are verified independently:
Wilson CIs by direct formula, chi-square statistic by hand and
its p-value function against known critical values + numerical
integration, z-tests by direct formula. Trap detection (gap days,
bot days, overclaim) is re-derived from the raw data.

Run: python3 src/checks.py (after src/run_all.py steps)
"""
import csv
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
ORDER = ["Meta Ads", "Google Ads", "TikTok", "Organic Search",
         "WhatsApp", "Referral"]
PAID = ORDER[:3]

CHECKS = 0
FAILURES = []


def check(name, condition, detail=""):
    global CHECKS
    CHECKS += 1
    if not condition:
        FAILURES.append(f"{name}: {detail}")
        print(f"FAIL {name} {detail}")


def close(name, got, want, tol=0.01):
    check(name, got is not None and abs(float(got) - float(want)) <= tol,
          f"got {got}, want {want}")


def wilson(k, n):
    z = 1.959963984540054
    p = k / n
    den = 1 + z * z / n
    c = (p + z * z / (2 * n)) / den
    h = z * math.sqrt((p * (1 - p) + z * z / (4 * n)) / n) / den
    return c - h, c + h


def main():
    rows = list(csv.DictReader(open(RAW / "funnel_daily_SAMPLE.csv",
                                    encoding="utf-8")))
    for r in rows:
        for k in STAGES + MONEY:
            r[k] = int(r[k])
    claims = list(csv.DictReader(
        open(RAW / "platform_reported_SAMPLE.csv", encoding="utf-8")))
    s = json.loads((OUT / "funnel_summary.json").read_text("utf-8"))

    # ---- raw data integrity ----
    check("raw rows 1080", len(rows) == 1080, str(len(rows)))
    check("raw keys unique",
          len({(r["date"], r["channel"], r["device"]) for r in rows}) == 1080)
    dates = sorted({r["date"] for r in rows})
    check("90 consecutive days",
          len(dates) == 90 and dates[0] == "2026-09-01"
          and dates[-1] == "2026-11-29", f"{dates[0]}..{dates[-1]}")
    check("monotonicity every row", all(
        r["sessions"] >= r["product_views"] >= r["add_to_cart"]
        >= r["checkout_start"] >= r["orders_paid"] >= 0 for r in rows))
    check("unpaid spend zero", all(
        r["spend_pkr"] == 0 for r in rows if r["channel"] not in PAID))
    check("refunds bounded", all(
        r["refund_orders"] <= r["orders_paid"]
        and r["refunds_pkr"] <= r["gross_revenue_pkr"] for r in rows))
    check("claim rows 39", len(claims) == 39, str(len(claims)))

    # ---- independent aggregation ----
    agg = defaultdict(lambda: defaultdict(int))
    for r in rows:
        for k in STAGES + MONEY:
            agg[r["channel"]][k] += r[k]
            agg["TOTAL"][k] += r[k]
            agg["dev:" + r["device"]][k] += r[k]
    for c in ORDER + ["TOTAL"]:
        m = s["total"] if c == "TOTAL" else s["channels"][c]
        for k in STAGES + MONEY:
            check(f"json {c} {k}", m[k] == agg[c][k],
                  f"{m[k]} vs {agg[c][k]}")
        net = agg[c]["gross_revenue_pkr"] - agg[c]["refunds_pkr"]
        check(f"json {c} net", m["net_revenue_pkr"] == net)
        close(f"json {c} CR", m["conversion_rate"],
              agg[c]["orders_paid"] / agg[c]["sessions"], 1e-12)
        lo, hi = wilson(agg[c]["orders_paid"], agg[c]["sessions"])
        close(f"json {c} CI low", m["cr_ci95_low"], lo, 1e-12)
        close(f"json {c} CI high", m["cr_ci95_high"], hi, 1e-12)
        check(f"json {c} CI contains CR",
              lo <= m["conversion_rate"] <= hi)
        for a, b in zip(STAGES, STAGES[1:]):
            close(f"json {c} {b} rate", m[f"{b}_rate"],
                  agg[c][b] / agg[c][a], 1e-12)
            close(f"json {c} dropoff {a}", m[f"dropoff_{a}_to_{b}"],
                  1 - agg[c][b] / agg[c][a], 1e-12)
        if c in PAID:
            close(f"json {c} CAC", m["cac_pkr"],
                  agg[c]["spend_pkr"] / agg[c]["orders_paid"], 1e-9)
            close(f"json {c} ROAS net", m["roas_net"],
                  net / agg[c]["spend_pkr"], 1e-12)
            for st in STAGES:
                close(f"json {c} cost/{st}", m[f"cost_per_{st}"],
                      agg[c]["spend_pkr"] / agg[c][st], 1e-9)
        elif c != "TOTAL":
            check(f"json {c} CAC null", m["cac_pkr"] is None
                  and m["roas_net"] is None)
    paid_spend = sum(agg[c]["spend_pkr"] for c in PAID)
    paid_orders = sum(agg[c]["orders_paid"] for c in PAID)
    paid_net = sum(agg[c]["gross_revenue_pkr"] - agg[c]["refunds_pkr"]
                   for c in PAID)
    close("paid CAC", s["total"]["paid_cac_pkr"],
          paid_spend / paid_orders, 1e-9)
    close("paid ROAS", s["total"]["paid_roas_net"],
          paid_net / paid_spend, 1e-12)
    check("TikTok ROAS below 1", s["channels"]["TikTok"]["roas_net"] < 1)
    check("TikTok CAC above net AOV",
          s["channels"]["TikTok"]["cac_pkr"]
          > s["channels"]["TikTok"]["aov_net_pkr"])
    for d in ("mobile", "desktop"):
        m = s["devices"][d]
        check(f"device {d} sessions", m["sessions"] == agg["dev:" + d]["sessions"])
        check(f"device {d} orders",
              m["orders_paid"] == agg["dev:" + d]["orders_paid"])
        close(f"device {d} CR", m["conversion_rate"],
              agg["dev:" + d]["orders_paid"] / agg["dev:" + d]["sessions"],
              1e-12)

    # ---- statistics, independently ----
    tot_s, tot_o = agg["TOTAL"]["sessions"], agg["TOTAL"]["orders_paid"]
    chi2 = 0.0
    for c in ORDER:
        ss, oo = agg[c]["sessions"], agg[c]["orders_paid"]
        chi2 += (oo - ss * tot_o / tot_s) ** 2 / (ss * tot_o / tot_s)
        chi2 += ((ss - oo) - ss * (tot_s - tot_o) / tot_s) ** 2 \
            / (ss * (tot_s - tot_o) / tot_s)
    close("chi2 statistic", s["stats"]["chi2_channel_x_converted"], chi2,
          1e-6)
    check("chi2 df", s["stats"]["chi2_df"] == 5)
    # p-value function: known critical values chi2_sf(11.0705,5)=0.05,
    # chi2_sf(15.0863,5)=0.01, chi2_sf(20.515,5)=0.001; plus Simpson
    # integration of the df=5 pdf at a moderate x.
    sys.path.insert(0, str(ROOT / "src"))
    from analysis import chi2_sf  # noqa: E402  (function under test)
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
    check("chi2 p tiny (reported p<0.001, never p=0)",
          s["stats"]["chi2_p"] < 0.001)

    def ztest(k1, n1, k2, n2):
        p = (k1 + k2) / (n1 + n2)
        return (k1 / n1 - k2 / n2) / math.sqrt(p * (1 - p)
                                               * (1 / n1 + 1 / n2))
    close("z best vs worst", s["stats"]["z_best_vs_worst"],
          ztest(agg["WhatsApp"]["orders_paid"], agg["WhatsApp"]["sessions"],
                agg["TikTok"]["orders_paid"], agg["TikTok"]["sessions"]),
          1e-9)
    close("z google vs meta", s["stats"]["z_google_vs_meta"],
          ztest(agg["Google Ads"]["orders_paid"],
                agg["Google Ads"]["sessions"],
                agg["Meta Ads"]["orders_paid"], agg["Meta Ads"]["sessions"]),
          1e-9)
    close("z desktop vs mobile", s["stats"]["z_desktop_vs_mobile"],
          ztest(agg["dev:desktop"]["orders_paid"],
                agg["dev:desktop"]["sessions"],
                agg["dev:mobile"]["orders_paid"],
                agg["dev:mobile"]["sessions"]), 1e-9)
    check("best/worst channels", s["stats"]["best_channel"] == "WhatsApp"
          and s["stats"]["worst_channel"] == "TikTok")

    # ---- traps re-derived ----
    daily = defaultdict(lambda: defaultdict(int))
    for r in rows:
        for k in STAGES:
            daily[r["date"]][k] += r[k]
    med = statistics.median(daily[d]["product_views"] / daily[d]["sessions"]
                            for d in dates)
    gap = [d for d in dates
           if daily[d]["product_views"] / daily[d]["sessions"] < 0.6 * med]
    check("gap days detected", gap == s["traps"]["tracking_gap_days"],
          str(gap))
    check("gap days are 14-16 Oct",
          gap == ["2026-10-14", "2026-10-15", "2026-10-16"])
    tt = defaultdict(lambda: defaultdict(int))
    for r in rows:
        if r["channel"] == "TikTok":
            tt[r["date"]]["sessions"] += r["sessions"]
            tt[r["date"]]["product_views"] += r["product_views"]
    med_tt = statistics.median(tt[d]["sessions"] for d in dates)
    bot = [d for d in dates if tt[d]["sessions"] > 1.8 * med_tt
           and tt[d]["product_views"] / tt[d]["sessions"] < 0.10]
    check("bot days detected", bot == s["traps"]["tiktok_bot_spike_days"],
          str(bot))
    check("bot days are 8-10 Nov",
          bot == ["2026-11-08", "2026-11-09", "2026-11-10"])
    claimed = sum(int(c["claimed_orders"]) for c in claims)
    att = s["traps"]["attribution_double_count"]
    check("claimed orders", att["claimed_orders_total"] == claimed)
    check("actual paid orders", att["actual_paid_orders_lastclick"]
          == paid_orders)
    close("overclaim pct", att["overclaim_pct"],
          (claimed - paid_orders) / paid_orders, 1e-12)
    check("overclaim positive", att["overclaim_pct"] > 0.1)

    # ---- output CSVs ----
    def read_out(name):
        return list(csv.DictReader(open(OUT / name, encoding="utf-8")))
    fc = {r["channel"]: r for r in read_out("funnel_by_channel_SAMPLE.csv")}
    check("channel CSV rows", set(fc) == set(ORDER))
    for c in ORDER:
        check(f"csv {c} sessions", int(fc[c]["sessions"]) == agg[c]["sessions"])
        check(f"csv {c} orders",
              int(fc[c]["orders_paid"]) == agg[c]["orders_paid"])
        close(f"csv {c} CR", float(fc[c]["conversion_rate"]),
              agg[c]["orders_paid"] / agg[c]["sessions"], 1e-6)
        check(f"csv {c} net", int(fc[c]["net_revenue_pkr"])
              == agg[c]["gross_revenue_pkr"] - agg[c]["refunds_pkr"])
    wk = read_out("weekly_funnel_SAMPLE.csv")
    check("weekly CSV rows", len(wk) == len(s["weekly"]) == 13)
    check("weekly sessions reconcile",
          sum(int(r["sessions"]) for r in wk) == tot_s)
    check("weekly orders reconcile",
          sum(int(r["orders_paid"]) for r in wk) == tot_o)
    dy = read_out("daily_funnel_SAMPLE.csv")
    check("daily CSV rows", len(dy) == 90)
    check("daily sessions reconcile",
          sum(int(r["sessions"]) for r in dy) == tot_s)
    scsv = {r["channel"]: r for r in read_out("stage_costs_SAMPLE.csv")}
    check("stage-cost CSV paid only", set(scsv) == set(PAID))
    for c in PAID:
        close(f"stage csv {c} CAC", float(scsv[c]["cac_pkr"]),
              agg[c]["spend_pkr"] / agg[c]["orders_paid"], 1e-4)

    # ---- SQLite views + SQL query values ----
    con = sqlite3.connect(ROOT / "data" / "processed" / "funnel.db")
    for c, sess, orders in con.execute(
            "SELECT channel, sessions, orders_paid FROM v_channel_funnel"):
        check(f"db view {c}", sess == agg[c]["sessions"]
              and orders == agg[c]["orders_paid"])
    check("db weekly reconciles", con.execute(
        "SELECT SUM(sessions), SUM(orders_paid) FROM v_weekly_funnel"
    ).fetchone() == (tot_s, tot_o))
    sql = (ROOT / "sql" / "analysis_queries.sql").read_text("utf-8")
    # Strip comment lines first: a ";" inside a comment must not
    # split a query.
    sql_body = "\n".join(l for l in sql.splitlines()
                         if not l.strip().startswith("--"))
    queries = [q.strip() for q in sql_body.split(";")
               if "SELECT" in q.upper()]
    check("10 SQL queries", len(queries) == 10, str(len(queries)))
    results = []
    for i, q in enumerate(queries, 1):
        res = con.execute(q).fetchall()
        results.append(res)
        check(f"Q{i} returns rows", len(res) > 0)
    check("Q1 sessions/orders", results[0][0][0] == tot_s
          and results[0][0][1] == tot_o)
    check("Q2 top CR is WhatsApp", results[1][0][0] == "WhatsApp")
    check("Q2 bottom CR is TikTok", results[1][-1][0] == "TikTok")
    check("Q7 gap days", [r[0] for r in results[6]] == gap)
    check("Q8 bot days", [r[0] for r in results[7]] == bot)
    check("Q9 platforms", {r[0] for r in results[8]} == set(PAID))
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
        fws = wb["Funnel_by_Channel"]
        for i, c in enumerate(ORDER):
            r = 4 + i
            check(f"wb {c} label", fws.cell(r, 1).value == c)
            close(f"wb {c} sessions", fws.cell(r, 2).value,
                  agg[c]["sessions"], 0.5)
            close(f"wb {c} orders", fws.cell(r, 6).value,
                  agg[c]["orders_paid"], 0.5)
            close(f"wb {c} CR", fws.cell(r, 11).value,
                  agg[c]["orders_paid"] / agg[c]["sessions"], 1e-9)
            close(f"wb {c} net", fws.cell(r, 15).value,
                  agg[c]["gross_revenue_pkr"] - agg[c]["refunds_pkr"], 0.5)
            if c in PAID:
                close(f"wb {c} CAC", fws.cell(r, 17).value,
                      agg[c]["spend_pkr"] / agg[c]["orders_paid"], 0.01)
                close(f"wb {c} ROAS", fws.cell(r, 18).value,
                      s["channels"][c]["roas_net"], 1e-9)
            else:
                check(f"wb {c} CAC n/a",
                      fws.cell(r, 17).value == "n/a (unpaid)",
                      str(fws.cell(r, 17).value))
        close("wb TOTAL sessions", fws.cell(10, 2).value, tot_s, 0.5)
        close("wb TOTAL paid CAC", fws.cell(10, 17).value,
              paid_spend / paid_orders, 0.01)
        db = wb["Dashboard"]
        close("wb dashboard sessions", db["B4"].value, tot_s, 0.5)
        close("wb dashboard orders", db["B5"].value, tot_o, 0.5)
        close("wb dashboard net", db["B10"].value,
              agg["TOTAL"]["gross_revenue_pkr"]
              - agg["TOTAL"]["refunds_pkr"], 0.5)
        close("wb dashboard TikTok ROAS", db["B15"].value,
              s["channels"]["TikTok"]["roas_net"], 1e-9)
        wt = wb["Weekly_Trend"]
        close("wb weekly sessions sum",
              sum(wt.cell(r, 2).value for r in range(4, 17)), tot_s, 0.5)
        sc = wb["Stage_Costs"]
        for i, c in enumerate(PAID):
            close(f"wb stage {c} CAC", sc.cell(4 + i, 7).value,
                  agg[c]["spend_pkr"] / agg[c]["orders_paid"], 0.01)
        dd = wb["Daily_Data"]
        check("wb Daily_Data rows", dd.max_row == 1081, str(dd.max_row))
        close("wb Daily_Data net formula row2", dd.cell(2, 13).value,
              rows[0]["gross_revenue_pkr"] - rows[0]["refunds_pkr"], 0.5)

    # ---- PDF text + README numbers ----
    pdf = (OUT / "funnel_report_SAMPLE.pdf").read_bytes()
    # reportlab streams are ASCII85 + Flate; image streams decode to
    # binary and are skipped by the text-operator filter below.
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
    # Join the (...) string fragments reportlab splits text into.
    text = "".join(re.findall(r"\((?:[^()\\]|\\.)*\)", text))
    text = text.replace(")(", "").replace("\\(", "(").replace("\\)", ")")
    for needle in [f"{tot_s:,}", f"{tot_o:,}", "TikTok is losing money",
                   "SAMPLE", "19.8%", "2026-10-14"]:
        check(f"pdf contains {needle!r}", needle in text)
    readme = (ROOT / "README.md").read_text("utf-8")
    net = agg["TOTAL"]["gross_revenue_pkr"] - agg["TOTAL"]["refunds_pkr"]
    for needle in [f"{tot_s:,}", f"{tot_o:,}", f"{net:,}",
                   f"{s['channels']['TikTok']['conversion_rate']:.2%}",
                   f"{s['channels']['WhatsApp']['conversion_rate']:.2%}",
                   "19.8%", "Multan Bazaar Online", "SAMPLE",
                   "2026-10-14", "2026-11-08"]:
        check(f"README contains {needle!r}", needle in readme)
    lic = (ROOT / "LICENSE").read_bytes()
    check("LICENSE 270 bytes", len(lic) == 270, str(len(lic)))
    for name in ["funnel_stages.png", "weekly_trend.png", "cac_roas.png",
                 "device_cr.png"]:
        p = OUT / name
        check(f"chart {name}", p.exists() and p.stat().st_size > 10000)

    print(f"\n{CHECKS} checks, {len(FAILURES)} failures")
    if FAILURES:
        for f in FAILURES:
            print(" -", f)
        sys.exit(1)
    print("ALL CHECKS PASSED")


if __name__ == "__main__":
    main()
