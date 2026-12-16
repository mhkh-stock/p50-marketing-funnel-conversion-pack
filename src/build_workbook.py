#!/usr/bin/env python3
"""Build outputs/funnel_workbook_SAMPLE.xlsx (P50).

Sheets: ReadMe, Dashboard (live KPIs), Funnel_by_Channel (live
SUMIFS over Daily_Data + stage rates / CR / CAC / ROAS formulas),
Weekly_Trend (live SUMIFS by week), Stage_Costs (formulas over
Funnel_by_Channel), Daily_Data (1,080 SAMPLE rows; net revenue is a
live formula), Method. Formulas are plain SUM/SUMIFS/IF only -- no
post-2007 functions -- so Excel and LibreOffice calculate them
identically (src/recalc.py + src/checks.py prove the values).
Unpaid channels show "n/a (unpaid)" for CAC/ROAS via IF, never 0.

Run: python3 src/build_workbook.py   (after src/analysis.py)
"""
import csv
import json
from datetime import date, timedelta
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs"
TEAL = "0F766E"
TITLE = Font(size=16, bold=True, color=TEAL)
HEAD = Font(bold=True, color="FFFFFF")
HEAD_FILL = PatternFill("solid", fgColor=TEAL)
BOLD = Font(bold=True)
RED = Font(bold=True, color="B91C1C")
PKR, PCT, PCT2, NUM = '#,##0', '0.0%', '0.00%', '#,##0'
ORDER = ["Meta Ads", "Google Ads", "TikTok", "Organic Search",
         "WhatsApp", "Referral"]
PAID = ORDER[:3]
# Daily_Data columns: A date B week_start C channel D device E sessions
# F views G cart H checkout I orders J spend K gross L refunds M net
SUM_COLS = {"sessions": "E", "product_views": "F", "add_to_cart": "G",
            "checkout_start": "H", "orders_paid": "I", "spend_pkr": "J",
            "gross_revenue_pkr": "K", "refunds_pkr": "L",
            "net_revenue_pkr": "M"}


def header(ws, row, labels):
    for i, lab in enumerate(labels, 1):
        c = ws.cell(row=row, column=i, value=lab)
        c.font, c.fill = HEAD, HEAD_FILL
        c.alignment = Alignment(horizontal="center", wrap_text=True)


def widths(ws, spec):
    for col, w in spec.items():
        ws.column_dimensions[col].width = w


def print_ready(ws, landscape=True):
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
    ws.page_setup.orientation = "landscape" if landscape else "portrait"
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.oddFooter.center.text = ("Multan Bazaar Online (SAMPLE) - P50 - "
                               "Page &P of &N")


def main():
    s = json.loads((OUT / "funnel_summary.json").read_text("utf-8"))
    with open(ROOT / "data" / "raw" / "funnel_daily_SAMPLE.csv",
              newline="", encoding="utf-8") as f:
        daily = list(csv.DictReader(f))
    wb = Workbook()

    # ---------- Daily_Data (built first; other sheets reference it) --
    ws = wb.active
    ws.title = "Daily_Data"
    cols = ["date", "week_start", "channel", "device", "sessions",
            "product_views", "add_to_cart", "checkout_start",
            "orders_paid", "spend_pkr", "gross_revenue_pkr",
            "refunds_pkr", "net_revenue_pkr"]
    header(ws, 1, cols)
    for i, r in enumerate(daily, 2):
        d = date.fromisoformat(r["date"])
        wk = d - timedelta(days=d.weekday())
        vals = [r["date"], wk.isoformat(), r["channel"], r["device"]] + \
               [int(r[k]) for k in cols[4:12]]
        for j, v in enumerate(vals, 1):
            ws.cell(row=i, column=j, value=v)
        ws.cell(row=i, column=13, value=f"=K{i}-L{i}").number_format = PKR
    last = len(daily) + 1
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:M{last}"
    widths(ws, {"A": 12, "B": 12, "C": 16, "D": 10, "E": 11, "F": 13,
                "G": 12, "H": 14, "I": 12, "J": 12, "K": 16, "L": 12,
                "M": 16})
    print_ready(ws)

    def sumifs(col, crit_col, crit):
        return (f"=SUMIFS(Daily_Data!${col}$2:${col}${last},"
                f"Daily_Data!${crit_col}$2:${crit_col}${last},{crit})")

    # ---------- Funnel_by_Channel ----------------------------------
    fc = wb.create_sheet("Funnel_by_Channel")
    fc["A1"] = ("Funnel by channel — live SUMIFS over Daily_Data "
                "(SAMPLE, last-click)")
    fc["A1"].font = TITLE
    labels = ["Channel", "Sessions", "Product views", "Add to cart",
              "Checkout start", "Orders (paid)", "View %", "Cart %",
              "Checkout %", "Order %", "Conversion %", "Spend (PKR)",
              "Gross revenue (PKR)", "Refunds (PKR)", "Net revenue (PKR)",
              "Net AOV (PKR)", "CAC (PKR)", "ROAS (net)"]
    header(fc, 3, labels)
    keys = ["sessions", "product_views", "add_to_cart", "checkout_start",
            "orders_paid"]
    for i, ch in enumerate(ORDER):
        r = 4 + i
        fc.cell(row=r, column=1, value=ch).font = BOLD
        for j, k in enumerate(keys):                    # B..F
            c = fc.cell(row=r, column=2 + j,
                        value=sumifs(SUM_COLS[k], "C", f"$A{r}"))
            c.number_format = NUM
        for j, (a, b) in enumerate(zip("BCDE", "CDEF")):  # G..J rates
            c = fc.cell(row=r, column=7 + j, value=f"={b}{r}/{a}{r}")
            c.number_format = PCT
        fc.cell(row=r, column=11, value=f"=F{r}/B{r}").number_format = PCT2
        for j, k in enumerate(["spend_pkr", "gross_revenue_pkr",
                               "refunds_pkr", "net_revenue_pkr"]):  # L..O
            fc.cell(row=r, column=12 + j,
                    value=sumifs(SUM_COLS[k], "C", f"$A{r}")
                    ).number_format = PKR
        fc.cell(row=r, column=16, value=f"=O{r}/F{r}").number_format = PKR
        fc.cell(row=r, column=17,
                value=f'=IF(L{r}=0,"n/a (unpaid)",L{r}/F{r})'
                ).number_format = PKR
        fc.cell(row=r, column=18,
                value=f'=IF(L{r}=0,"n/a (unpaid)",O{r}/L{r})'
                ).number_format = '0.00'
    tr = 4 + len(ORDER)
    fc.cell(row=tr, column=1, value="TOTAL").font = BOLD
    for col in list(range(2, 7)) + list(range(12, 16)):
        L = get_column_letter(col)
        c = fc.cell(row=tr, column=col, value=f"=SUM({L}4:{L}{tr - 1})")
        c.font, c.number_format = BOLD, NUM
    fc.cell(row=tr, column=11, value=f"=F{tr}/B{tr}").number_format = PCT2
    fc.cell(row=tr, column=17, value=f"=L{tr}/SUM(F4:F6)").number_format = PKR
    fc.cell(row=tr, column=18,
            value=f"=SUM(O4:O6)/L{tr}").number_format = '0.00'
    fc.cell(row=tr + 2, column=1,
            value="TOTAL CAC/ROAS are paid-channel only "
                  "(spend / paid orders; paid net revenue / spend). "
                  "Unpaid channels have no CAC — shown as n/a, never 0.")
    widths(fc, {"A": 17, "B": 12, "C": 13, "D": 12, "E": 14, "F": 13,
                "G": 9, "H": 9, "I": 11, "J": 10, "K": 13, "L": 13,
                "M": 17, "N": 14, "O": 16, "P": 12, "Q": 12, "R": 11})
    fc.freeze_panes = "B4"
    print_ready(fc)

    # ---------- Weekly_Trend ---------------------------------------
    wt = wb.create_sheet("Weekly_Trend")
    wt["A1"] = "Weekly funnel — live SUMIFS by Monday week (SAMPLE)"
    wt["A1"].font = TITLE
    header(wt, 3, ["Week starting", "Sessions", "Product views",
                   "Orders (paid)", "View %", "Conversion %",
                   "Spend (PKR)", "Net revenue (PKR)"])
    for i, w in enumerate(s["weekly"]):
        r = 4 + i
        wt.cell(row=r, column=1, value=w["week_start"])
        for j, k in enumerate(["sessions", "product_views",
                               "orders_paid"]):
            wt.cell(row=r, column=2 + j,
                    value=sumifs(SUM_COLS[k], "B", f"$A{r}")
                    ).number_format = NUM
        wt.cell(row=r, column=5, value=f"=C{r}/B{r}").number_format = PCT
        wt.cell(row=r, column=6, value=f"=D{r}/B{r}").number_format = PCT2
        wt.cell(row=r, column=7,
                value=sumifs("J", "B", f"$A{r}")).number_format = PKR
        wt.cell(row=r, column=8,
                value=sumifs("M", "B", f"$A{r}")).number_format = PKR
    wt.cell(row=4 + len(s["weekly"]) + 1, column=1,
            value="Week of 2026-10-12 contains the 14–16 Oct view-tag "
                  "gap: View % dips, orders do not. First/last weeks "
                  "are partial (data starts Tue 2026-09-01, ends "
                  "Sun 2026-11-29).")
    widths(wt, {"A": 15, "B": 12, "C": 14, "D": 13, "E": 10, "F": 13,
                "G": 13, "H": 16})
    print_ready(wt, landscape=False)

    # ---------- Stage_Costs ----------------------------------------
    sc = wb.create_sheet("Stage_Costs")
    sc["A1"] = "Cost per funnel stage — paid channels (SAMPLE, PKR)"
    sc["A1"].font = TITLE
    header(sc, 3, ["Channel", "Spend (PKR)", "Per session", "Per view",
                   "Per cart", "Per checkout", "Per order (CAC)",
                   "Net AOV (PKR)", "ROAS (net)"])
    for i, ch in enumerate(PAID):
        r, fr = 4 + i, 4 + ORDER.index(ch)
        sc.cell(row=r, column=1, value=ch).font = BOLD
        sc.cell(row=r, column=2,
                value=f"=Funnel_by_Channel!L{fr}").number_format = PKR
        for j, col in enumerate("BCDEF"):               # stage counts
            sc.cell(row=r, column=3 + j,
                    value=f"=$B{r}/Funnel_by_Channel!{col}{fr}"
                    ).number_format = '#,##0.0'
        sc.cell(row=r, column=8,
                value=f"=Funnel_by_Channel!P{fr}").number_format = PKR
        c = sc.cell(row=r, column=9,
                    value=f"=Funnel_by_Channel!R{fr}")
        c.number_format = '0.00'
        if s["channels"][ch]["roas_net"] < 1:
            sc.cell(row=r, column=1).font = RED
    sc.cell(row=8, column=1,
            value="TikTok's CAC exceeds its net AOV: every order loses "
                  "money before product cost. ROAS uses NET revenue "
                  "(refunds removed).")
    widths(sc, {"A": 15, "B": 14, "C": 12, "D": 11, "E": 11, "F": 13,
                "G": 15, "H": 13, "I": 11})
    print_ready(sc, landscape=False)

    # ---------- Dashboard ------------------------------------------
    db = wb.create_sheet("Dashboard", 1)
    db["A1"] = "Multan Bazaar Online — funnel dashboard (SAMPLE)"
    db["A1"].font = TITLE
    db["A2"] = ("90 days, 2026-09-01 to 2026-11-29 · last-click · "
                "net revenue = gross − refunds · all KPIs are live "
                "formulas over Funnel_by_Channel / Daily_Data")
    kpis = [("Sessions", f"=Funnel_by_Channel!B{tr}", NUM),
            ("Orders (paid)", f"=Funnel_by_Channel!F{tr}", NUM),
            ("Overall conversion", f"=Funnel_by_Channel!K{tr}", PCT2),
            ("Ad spend (PKR)", f"=Funnel_by_Channel!L{tr}", PKR),
            ("Gross revenue (PKR)", f"=Funnel_by_Channel!M{tr}", PKR),
            ("Refunds (PKR)", f"=Funnel_by_Channel!N{tr}", PKR),
            ("Net revenue (PKR)", f"=Funnel_by_Channel!O{tr}", PKR),
            ("Paid CAC (PKR/order)", f"=Funnel_by_Channel!Q{tr}", PKR),
            ("Paid ROAS (net)", f"=Funnel_by_Channel!R{tr}", '0.00'),
            ("Best channel CR (WhatsApp)", "=Funnel_by_Channel!K8", PCT2),
            ("Worst channel CR (TikTok)", "=Funnel_by_Channel!K6", PCT2),
            ("TikTok ROAS (net) — below 1 = losing money",
             "=Funnel_by_Channel!R6", '0.00')]
    r = 4
    for label, formula, fmt in kpis:
        db.cell(row=r, column=1, value=label).font = BOLD
        c = db.cell(row=r, column=2, value=formula)
        c.number_format = fmt
        if "TikTok ROAS" in label:
            c.font = RED
        r += 1
    db.cell(row=r + 1, column=1,
            value="Read Funnel_by_Channel for the leak map, Stage_Costs "
                  "for unit economics, Weekly_Trend for the tracking "
                  "gap. Method sheet states every definition and limit.")
    widths(db, {"A": 46, "B": 20})
    print_ready(db, landscape=False)

    # ---------- ReadMe + Method ------------------------------------
    rm = wb.create_sheet("ReadMe", 0)
    rm["A1"] = "P50 — Marketing Funnel & Conversion Pack (SAMPLE)"
    rm["A1"].font = TITLE
    lines = [
        "Multan Bazaar Online is a fictional store; every number here",
        "is SAMPLE data (seed 50), never real client work.",
        "",
        "Sheets: Dashboard (live KPIs) · Funnel_by_Channel (live",
        "SUMIFS leak map) · Weekly_Trend · Stage_Costs · Daily_Data",
        "(1,080 rows: 90 days x 6 channels x 2 devices) · Method.",
        "",
        "To reuse on real data: replace Daily_Data rows keeping the",
        "exact columns (date, week_start, channel, device, sessions,",
        "product_views, add_to_cart, checkout_start, orders_paid,",
        "spend_pkr, gross_revenue_pkr, refunds_pkr) and every other",
        "sheet recalculates. Keep one row per date x channel x device",
        "and last-click attribution; do not paste platform-claimed",
        "conversions into orders_paid (see Method).",
    ]
    for i, line in enumerate(lines, 3):
        rm.cell(row=i, column=1, value=line)
    widths(rm, {"A": 72})
    print_ready(rm, landscape=False)

    md = wb.create_sheet("Method")
    md["A1"] = "Method, definitions, limits (SAMPLE pack)"
    md["A1"].font = TITLE
    mlines = [
        "Funnel: sessions -> product views -> add to cart -> checkout",
        "start -> orders (paid). Stage % = next stage / this stage.",
        "Conversion % = orders / sessions. CAC = spend / orders",
        "(paid channels only). ROAS (net) = (gross - refunds) / spend.",
        "Net AOV = net revenue / orders. Refunds are always removed",
        "before any revenue headline.",
        "",
        "Attribution: last-click, as recorded by the store. Platform",
        "dashboards (Meta/Google/TikTok) each claim orders in their own",
        "window; in this SAMPLE their claims sum 19.8% above the",
        "orders the store actually took. Claims are reported in the",
        "PDF/README, never added into this workbook's orders.",
        "",
        "Known data issues, flagged not hidden: product-view tag gap",
        "2026-10-14..16 (view % collapses, orders normal); TikTok bot",
        "spike 2026-11-08..10 (sessions flood, views do not follow).",
        "",
        "Limits: SAMPLE data, one fictional store, daily aggregates",
        "(no user-level journeys), last-click understates assist",
        "channels, unpaid channels have no CAC by definition.",
    ]
    for i, line in enumerate(mlines, 3):
        md.cell(row=i, column=1, value=line)
    widths(md, {"A": 72})
    print_ready(md, landscape=False)

    wb.move_sheet("Daily_Data", offset=4)  # ReadMe..Stage_Costs, Daily, Method
    out = OUT / "funnel_workbook_SAMPLE.xlsx"
    wb.save(out)
    print(f"wrote {out} (Daily_Data {len(daily)} rows, live formulas)")


if __name__ == "__main__":
    main()
