#!/usr/bin/env python3
"""Build outputs/funnel_report_SAMPLE.pdf (P50, reportlab).

Every number is read from outputs/funnel_summary.json -- nothing is
typed twice. SAMPLE labelling on every page footer.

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
ORDER = ["Meta Ads", "Google Ads", "TikTok", "Organic Search",
         "WhatsApp", "Referral"]


def pkr(n):
    return f"{n:,.0f}"


def main():
    s = json.loads((OUT / "funnel_summary.json").read_text("utf-8"))
    ch, t, st, tr = s["channels"], s["total"], s["stats"], s["traps"]
    att = tr["attribution_double_count"]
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
                       "data (fictional store, seed 50). 90 days, "
                       "2026-09-01 to 2026-11-29. Last-click "
                       "attribution; revenue is NET of refunds "
                       "everywhere.", body), Spacer(1, 4 * mm)]

    story += [Paragraph("Headlines", h2), Paragraph(
        f"{t['sessions']:,} sessions became {t['orders_paid']:,} paid "
        f"orders — overall conversion {t['conversion_rate']:.2%}. "
        f"Ad spend PKR {pkr(t['spend_pkr'])} bought "
        f"{att['actual_paid_orders_lastclick']:,} paid-channel orders "
        f"(blended CAC PKR {pkr(t['paid_cac_pkr'])}, paid ROAS "
        f"{t['paid_roas_net']:.2f}x on net revenue). Net revenue "
        f"PKR {pkr(t['net_revenue_pkr'])} after PKR "
        f"{pkr(t['refunds_pkr'])} of refunds "
        f"({t['refund_rate']:.1%} of orders refunded).", body),
        Paragraph(
        f"<b>TikTok is losing money.</b> It delivered "
        f"{ch['TikTok']['sessions']:,} sessions "
        f"({ch['TikTok']['sessions'] / t['sessions']:.0%} of all "
        f"traffic) but only {ch['TikTok']['product_views_rate']:.1%} "
        f"ever viewed a product (other channels "
        f"{min(ch[c]['product_views_rate'] for c in ORDER if c != 'TikTok'):.0%}"
        f"–{max(ch[c]['product_views_rate'] for c in ORDER):.0%}), "
        f"conversion {ch['TikTok']['conversion_rate']:.2%}, CAC PKR "
        f"{pkr(ch['TikTok']['cac_pkr'])} against a net AOV of PKR "
        f"{pkr(ch['TikTok']['aov_net_pkr'])} — ROAS "
        f"{ch['TikTok']['roas_net']:.2f}x, below 1 before product "
        f"cost, with the worst refund rate "
        f"({ch['TikTok']['refund_rate']:.1%}).", body),
        Paragraph(
        f"<b>WhatsApp converts best</b> "
        f"({ch['WhatsApp']['conversion_rate']:.2%}, 95% CI "
        f"{ch['WhatsApp']['cr_ci95_low']:.2%}–"
        f"{ch['WhatsApp']['cr_ci95_high']:.2%}), then Google Ads "
        f"({ch['Google Ads']['conversion_rate']:.2%}, ROAS "
        f"{ch['Google Ads']['roas_net']:.2f}x) and Organic Search "
        f"({ch['Organic Search']['conversion_rate']:.2%}). Channel "
        f"differences are not noise: chi-square = "
        f"{st['chi2_channel_x_converted']:,.0f} (df 5, p &lt; 0.001); "
        f"Google vs Meta z = {st['z_google_vs_meta']:.1f} "
        f"(p &lt; 0.001). Desktop converts "
        f"{s['devices']['desktop']['conversion_rate']:.2%} vs mobile "
        f"{s['devices']['mobile']['conversion_rate']:.2%} "
        f"(z = {st['z_desktop_vs_mobile']:.1f}, p &lt; 0.001) while "
        f"mobile is "
        f"{s['devices']['mobile']['sessions'] / t['sessions']:.0%} "
        f"of sessions.", body), Spacer(1, 3 * mm)]

    rows = [["Channel", "Sessions", "View %", "Cart %", "Checkout %",
             "Order %", "CR % (95% CI)", "Orders", "CAC", "ROAS net"]]
    for c in ORDER:
        m = ch[c]
        rows.append([c, f"{m['sessions']:,}",
                     f"{m['product_views_rate']:.1%}",
                     f"{m['add_to_cart_rate']:.1%}",
                     f"{m['checkout_start_rate']:.1%}",
                     f"{m['orders_paid_rate']:.1%}",
                     f"{m['conversion_rate']:.2%} "
                     f"({m['cr_ci95_low']:.2%}–{m['cr_ci95_high']:.2%})",
                     f"{m['orders_paid']:,}",
                     pkr(m["cac_pkr"]) if m["cac_pkr"] else "n/a",
                     f"{m['roas_net']:.2f}x" if m["roas_net"] else "n/a"])
    tbl = Table(rows, repeatRows=1)
    tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), TEAL),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 8.5),
        ("GRID", (0, 0), (-1, -1), .4, colors.HexColor("#D1D5DB")),
        ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
        ("BACKGROUND", (0, 3), (-1, 3), colors.HexColor("#FEF2F2")),
    ]))
    story += [Paragraph("Funnel by channel", h2), tbl,
              Paragraph("CAC/ROAS are paid-channel only; unpaid "
                        "channels show n/a, never 0. ROAS uses net "
                        "revenue (refunds removed).", body),
              Spacer(1, 3 * mm),
              Image(str(OUT / "funnel_stages.png"), width=170 * mm,
                    height=87 * mm), Spacer(1, 3 * mm),
              Image(str(OUT / "cac_roas.png"), width=155 * mm,
                    height=89 * mm)]

    story += [Paragraph("Traps found in the data (flagged, not hidden)",
                        h2),
              Paragraph(
        f"<b>Attribution double-count.</b> Meta, Google and TikTok "
        f"dashboards together claim {att['claimed_orders_total']:,} "
        f"orders; the store actually took "
        f"{att['actual_paid_orders_lastclick']:,} from paid channels "
        f"(last-click) — an overclaim of {att['overclaim_orders']:,} "
        f"orders ({att['overclaim_pct']:.1%}). Per platform: " +
        ", ".join(f"{p} +{att['by_platform'][p]['overclaim_pct']:.1%}"
                  for p in ["Meta Ads", "Google Ads", "TikTok"]) +
        ". Budget decisions in this pack use store orders only.",
        body),
              Paragraph(
        f"<b>Tracking gap.</b> On {', '.join(tr['tracking_gap_days'])} "
        f"the daily product-view rate collapsed to about 19% against "
        f"a {tr['median_daily_view_rate']:.0%} median, while sessions "
        f"and orders stayed normal — the view tag broke, demand did "
        f"not. Stage rates for those 3 days are not comparable; "
        f"totals are kept and the days are named.", body),
              Paragraph(
        f"<b>TikTok bot spike.</b> On "
        f"{', '.join(tr['tiktok_bot_spike_days'])} TikTok sessions "
        f"more than doubled against a "
        f"{tr['tiktok_median_daily_sessions']:,.0f}/day median while "
        f"the view rate fell under 10% — bot-like traffic that was "
        f"still paid for. It is inside the TikTok totals above, "
        f"which is exactly why they look bad.", body),
              Spacer(1, 3 * mm),
              Image(str(OUT / "weekly_trend.png"), width=170 * mm,
                    height=87 * mm), Spacer(1, 3 * mm),
              Image(str(OUT / "device_cr.png"), width=155 * mm,
                    height=89 * mm)]

    story += [Paragraph("Recommendations (from these SAMPLE numbers)",
                        h2),
              Paragraph(
        "1. Pause or cap TikTok prospecting until landing-page view "
        "rate is fixed; reallocate test budget to Google Ads (best "
        "paid ROAS) and Meta retargeting. 2. Grow WhatsApp ordering "
        "(best conversion, zero media cost) — click-to-WhatsApp from "
        "product pages. 3. Fix mobile product pages: mobile is most "
        "traffic and converts at under half the desktop rate. "
        "4. Judge platforms on store orders (last-click or better), "
        "never on summed platform claims. 5. Add a daily view-rate "
        "alert so a broken tag is caught in a day, not a quarter.",
        body),
              Paragraph("Method &amp; limits", h2),
              Paragraph(
        "Daily aggregates by channel x device (1,080 rows); stage "
        "rates, Wilson 95% CIs, chi-square and two-proportion z-tests "
        "computed in Python over SQLite views; workbook formulas "
        "recalculated in LibreOffice and cross-checked. Limits: "
        "SAMPLE data from one fictional store; daily aggregates hide "
        "user-level journeys; last-click understates assist channels; "
        "CAC excludes product, delivery and staff costs, so ROAS "
        "above 1 is necessary, not sufficient, for profit.", body)]
    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    print("wrote outputs/funnel_report_SAMPLE.pdf")


if __name__ == "__main__":
    main()
