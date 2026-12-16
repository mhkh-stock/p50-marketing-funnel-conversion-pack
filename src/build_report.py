#!/usr/bin/env python3
"""Build outputs/funnel_report_SAMPLE.pdf (P50, reportlab).

Every number and every named channel/date is read from
outputs/funnel_summary.json -- nothing is typed twice, and no
SAMPLE-specific claim (which channel loses money, which converts
best, the gap/bot dates, the overclaim) is hard-coded, so the same
code reports client-shaped data truthfully. SAMPLE labelling on
every page footer.

Run: python3 src/build_report.py   (after analysis + charts)
"""
import json
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (Image, Paragraph, SimpleDocTemplate,
                                Spacer, Table, TableStyle)

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs"
TEAL = colors.HexColor("#0F766E")


def pkr(n):
    return "n/a" if n is None else f"{n:,.0f}"


def pct(v, digits=2):
    return "n/a" if v is None else f"{v:.{digits}%}"


def main():
    s = json.loads((OUT / "funnel_summary.json").read_text("utf-8"))
    ch, t, st, tr = s["channels"], s["total"], s["stats"], s["traps"]
    order, paid = list(ch.keys()), list(s["paid_channels"])
    att = tr["attribution_double_count"]
    period = s["period"]
    styles = getSampleStyleSheet()
    h1 = ParagraphStyle("h1", parent=styles["Title"], textColor=TEAL,
                        fontSize=19, leading=23)
    h2 = ParagraphStyle("h2", parent=styles["Heading2"], textColor=TEAL)
    body = ParagraphStyle("body", parent=styles["BodyText"], leading=15)

    def footer(canvas, doc):
        canvas.saveState()
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(colors.HexColor("#6B7280"))
        canvas.drawString(15 * mm, 12 * mm,
                          "Multan Bazaar Online (SAMPLE, fictional) — "
                          "P50 Marketing Funnel & Conversion Pack")
        canvas.drawRightString(195 * mm, 12 * mm, f"Page {doc.page}")
        canvas.restoreState()

    doc = SimpleDocTemplate(str(OUT / "funnel_report_SAMPLE.pdf"),
                            pagesize=A4, topMargin=16 * mm,
                            bottomMargin=16 * mm, leftMargin=15 * mm,
                            rightMargin=15 * mm,
                            title="P50 Marketing Funnel Report (SAMPLE)",
                            author="Muhammad Hashir")
    story = [Paragraph("Marketing Funnel &amp; Conversion Report", h1),
             Paragraph("Multan Bazaar Online — SAMPLE delivery on demo "
                       f"data (fictional store, seed 50). "
                       f"{period['days']} days, {period['start']} to "
                       f"{period['end']}. Last-click attribution; "
                       "revenue is NET of refunds everywhere.", body),
             Spacer(1, 4 * mm)]

    headlines = [Paragraph("Headlines", h2), Paragraph(
        f"{t['sessions']:,} sessions became {t['orders_paid']:,} paid "
        f"orders — overall conversion {pct(t['conversion_rate'])}. "
        f"Ad spend PKR {pkr(t['spend_pkr'])} bought "
        f"{att['actual_paid_orders_lastclick']:,} paid-channel orders "
        f"(blended CAC PKR {pkr(t['paid_cac_pkr'])}, paid ROAS "
        f"{t['paid_roas_net']:.2f}x on net revenue). Net revenue "
        f"PKR {pkr(t['net_revenue_pkr'])} after PKR "
        f"{pkr(t['refunds_pkr'])} of refunds "
        f"({pct(t['refund_rate'], 1)} of orders refunded)."
        if t["paid_roas_net"] is not None else
        f"{t['sessions']:,} sessions became {t['orders_paid']:,} paid "
        f"orders — overall conversion {pct(t['conversion_rate'])}. "
        f"No paid spend in this data. Net revenue "
        f"PKR {pkr(t['net_revenue_pkr'])} after PKR "
        f"{pkr(t['refunds_pkr'])} of refunds "
        f"({pct(t['refund_rate'], 1)} of orders refunded).", body)]

    losing = [c for c in paid if ch[c]["roas_net"] is not None
              and ch[c]["roas_net"] < 1]
    for c in losing:
        others = [ch[o]["product_views_rate"] for o in order
                  if o != c and ch[o]["product_views_rate"] is not None]
        headlines.append(Paragraph(
            f"<b>{c} is losing money.</b> It delivered "
            f"{ch[c]['sessions']:,} sessions "
            f"({ch[c]['sessions'] / t['sessions']:.0%} of all traffic) "
            f"but only {pct(ch[c]['product_views_rate'], 1)} ever "
            f"viewed a product (other channels "
            f"{min(others):.0%}–{max(others):.0%}), conversion "
            f"{pct(ch[c]['conversion_rate'])}, CAC PKR "
            f"{pkr(ch[c]['cac_pkr'])} against a net AOV of PKR "
            f"{pkr(ch[c]['aov_net_pkr'])} — ROAS "
            f"{ch[c]['roas_net']:.2f}x, below 1 before product cost, "
            f"with a refund rate of {pct(ch[c]['refund_rate'], 1)}.",
            body))
    if paid and not losing:
        headlines.append(Paragraph(
            "Every paid channel covers its CAC on net revenue in this "
            "data (ROAS above 1 before product cost).", body))

    best, worst = st["best_channel"], st["worst_channel"]
    ranked = sorted((c for c in order
                     if ch[c]["conversion_rate"] is not None),
                    key=lambda c: -ch[c]["conversion_rate"])
    if best and len(ranked) >= 2:
        runners = ", then ".join(
            f"{c} ({pct(ch[c]['conversion_rate'])}"
            + (f", ROAS {ch[c]['roas_net']:.2f}x"
               if ch[c]["roas_net"] is not None else "") + ")"
            for c in ranked[1:3])
        devs = sorted((d for d in s["devices"]
                       if s["devices"][d]["conversion_rate"] is not None),
                      key=lambda d: -s["devices"][d]["conversion_rate"])
        device_text = ""
        if len(devs) >= 2:
            top, bottom = devs[0], devs[-1]
            device_text = (
                f" {top.capitalize()} converts "
                f"{pct(s['devices'][top]['conversion_rate'])} vs "
                f"{bottom} "
                f"{pct(s['devices'][bottom]['conversion_rate'])} "
                f"while {bottom} is "
                f"{s['devices'][bottom]['sessions'] / t['sessions']:.0%} "
                f"of sessions.")
        stats_text = ""
        if st["chi2_channel_x_converted"] is not None:
            stats_text = (
                f" Channel differences are not noise: chi-square = "
                f"{st['chi2_channel_x_converted']:,.0f} "
                f"(df {st['chi2_df']}, p {st['chi2_p_display']})"
                + (f"; Google vs Meta z = {st['z_google_vs_meta']:.1f} "
                   f"(p {st['p_google_vs_meta_display']})"
                   if st["z_google_vs_meta"] is not None else "")
                + ".")
        headlines.append(Paragraph(
            f"<b>{best} converts best</b> "
            f"({pct(ch[best]['conversion_rate'])}, 95% CI "
            f"{pct(ch[best]['cr_ci95_low'])}–"
            f"{pct(ch[best]['cr_ci95_high'])}), {runners}."
            + stats_text + device_text, body))
    story += headlines + [Spacer(1, 3 * mm)]

    rows = [["Channel", "Sessions", "View %", "Cart %", "Checkout %",
             "Order %", "CR % (95% CI)", "Orders", "CAC", "ROAS net"]]
    for c in order:
        m = ch[c]
        rows.append([c, f"{m['sessions']:,}",
                     pct(m["product_views_rate"], 1),
                     pct(m["add_to_cart_rate"], 1),
                     pct(m["checkout_start_rate"], 1),
                     pct(m["orders_paid_rate"], 1),
                     f"{pct(m['conversion_rate'])} "
                     f"({pct(m['cr_ci95_low'])}–"
                     f"{pct(m['cr_ci95_high'])})",
                     f"{m['orders_paid']:,}",
                     pkr(m["cac_pkr"]),
                     f"{m['roas_net']:.2f}x"
                     if m["roas_net"] is not None else "n/a"])
    tbl = Table(rows, repeatRows=1)
    style = [("BACKGROUND", (0, 0), (-1, 0), TEAL),
             ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
             ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
             ("FONTSIZE", (0, 0), (-1, -1), 8.5),
             ("GRID", (0, 0), (-1, -1), .4, colors.HexColor("#D1D5DB")),
             ("ALIGN", (1, 0), (-1, -1), "RIGHT")]
    for c in losing:
        r = 1 + order.index(c)
        style.append(("BACKGROUND", (0, r), (-1, r),
                      colors.HexColor("#FEF2F2")))
    tbl.setStyle(TableStyle(style))
    story += [Paragraph("Funnel by channel", h2), tbl,
              Paragraph("CAC/ROAS are paid-channel only; unpaid "
                        "channels show n/a, never 0. ROAS uses net "
                        "revenue (refunds removed).", body),
              Spacer(1, 3 * mm),
              Image(str(OUT / "funnel_stages.png"), width=170 * mm,
                    height=87 * mm), Spacer(1, 3 * mm),
              Image(str(OUT / "cac_roas.png"), width=155 * mm,
                    height=89 * mm)]

    traps = [Paragraph("Traps found in the data (flagged, not hidden)",
                       h2)]
    if att["by_platform"]:
        traps.append(Paragraph(
            f"<b>Attribution double-count.</b> The platform dashboards "
            f"together claim {att['claimed_orders_total']:,} orders; "
            f"the store actually took "
            f"{att['actual_claiming_platform_orders_lastclick']:,} "
            f"from those platforms' channels (last-click) — an "
            f"overclaim of {att['overclaim_orders']:,} orders "
            f"({pct(att['overclaim_pct'], 1)}). Per platform: " +
            ", ".join(f"{p} +{pct(v['overclaim_pct'], 1)}"
                      for p, v in att["by_platform"].items()) +
            ". Budget decisions in this pack use store orders only.",
            body))
    else:
        traps.append(Paragraph(
            "<b>Attribution double-count.</b> No platform-claims file "
            "was supplied, so platform overclaiming could not be "
            "measured. Budget decisions in this pack use store "
            "orders only.", body))
    gap = tr["tracking_gap_days"]
    if gap:
        traps.append(Paragraph(
            f"<b>Tracking gap.</b> On {', '.join(gap)} the daily "
            f"product-view rate collapsed below 60% of its "
            f"{pct(tr['median_daily_view_rate'], 0)} median, while "
            f"sessions and orders stayed normal — the view tag "
            f"broke, demand did not. Stage rates for those "
            f"{len(gap)} day(s) are not comparable; totals are kept "
            f"and the days are named.", body))
    bots = tr["bot_spike_days"]
    if bots:
        by_channel = {}
        for b in bots:
            by_channel.setdefault(b["channel"], []).append(b["date"])
        traps.append(Paragraph(
            "<b>Bot-like session spike.</b> " + "; ".join(
                f"on {', '.join(days)} {c} sessions flooded past "
                f"1.8x its "
                f"{tr['channel_median_daily_sessions'][c]:,.0f}/day "
                f"median while the view rate fell under 10%"
                for c, days in by_channel.items())
            + " — bot-like traffic that was still paid for. It is "
              "inside the channel totals above, which is exactly why "
              "they look bad.", body))
    if not gap and not bots:
        traps.append(Paragraph(
            "No tracking-gap days or bot-like session spikes were "
            "detected in this data.", body))
    story += traps + [Spacer(1, 3 * mm),
                      Image(str(OUT / "weekly_trend.png"),
                            width=170 * mm, height=87 * mm),
                      Spacer(1, 3 * mm),
                      Image(str(OUT / "device_cr.png"),
                            width=155 * mm, height=89 * mm)]

    recs = []
    best_paid = max((c for c in paid if ch[c]["roas_net"] is not None),
                    key=lambda c: ch[c]["roas_net"], default=None)
    if losing:
        recs.append(
            f"Pause or cap {', '.join(losing)} prospecting until the "
            f"landing-page view rate is fixed"
            + (f"; reallocate test budget to {best_paid} (best paid "
               f"ROAS)" if best_paid and best_paid not in losing
               else "") + ".")
    if best:
        recs.append(f"Grow {best} (best conversion"
                    + (", zero media cost"
                       if ch[best]["spend_pkr"] == 0 else "") + ").")
    devs = sorted((d for d in s["devices"]
                   if s["devices"][d]["conversion_rate"] is not None),
                  key=lambda d: s["devices"][d]["conversion_rate"])
    if len(devs) >= 2:
        low, high = devs[0], devs[-1]
        if s["devices"][low]["sessions"] > s["devices"][high]["sessions"]:
            recs.append(
                f"Fix {low} product pages: {low} is most traffic and "
                f"converts at {pct(s['devices'][low]['conversion_rate'])}"
                f" vs {pct(s['devices'][high]['conversion_rate'])} on "
                f"{high}.")
    recs.append("Judge platforms on store orders (last-click or "
                "better), never on summed platform claims.")
    recs.append("Add a daily view-rate alert so a broken tag is "
                "caught in a day, not a quarter.")
    story += [Paragraph("Recommendations (from these SAMPLE numbers)",
                        h2),
              Paragraph(" ".join(f"{i}. {r}"
                                 for i, r in enumerate(recs, 1)), body),
              Paragraph("Method &amp; limits", h2),
              Paragraph(
                  f"Daily aggregates by channel x device "
                  f"({len(order)} channels, {len(s['devices'])} "
                  f"devices, {period['days']} days); stage rates, "
                  f"Wilson 95% CIs, chi-square and two-proportion "
                  f"z-tests computed in Python over SQLite views; "
                  f"workbook formulas recalculated in LibreOffice "
                  f"and cross-checked. Limits: SAMPLE data from one "
                  f"fictional store; daily aggregates hide user-level "
                  f"journeys; last-click understates assist channels; "
                  f"CAC excludes product, delivery and staff costs, "
                  f"so ROAS above 1 is necessary, not sufficient, "
                  f"for profit.", body)]
    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    print("wrote outputs/funnel_report_SAMPLE.pdf")


if __name__ == "__main__":
    main()
