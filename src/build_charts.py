#!/usr/bin/env python3
"""Build the 4 P50 charts (PNG) from outputs/funnel_summary.json.

1. funnel_stages.png   stage conversion % by channel (the leak map)
2. weekly_trend.png    weekly sessions vs orders (tracking gap marked)
3. cac_roas.png        paid channels: CAC vs net AOV + ROAS (net)
4. device_cr.png       device conversion with Wilson CIs

Every title, label and annotation is derived from the summary --
channel names, the worst converter, the period, the detected gap
days -- so the same code tells the truth on client-shaped data
(different channels, devices or dates), not only on the SAMPLE.

Run: python3 src/build_charts.py   (after src/analysis.py)
"""
import json
from datetime import date, timedelta
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs"
TEAL, AMBER, RED, GREY = "#0F766E", "#D97706", "#B91C1C", "#6B7280"
plt.rcParams.update({"font.size": 10, "axes.spines.top": False,
                     "axes.spines.right": False})


def save(fig, name):
    fig.tight_layout()
    fig.savefig(OUT / name, dpi=150)
    plt.close(fig)
    print(f"wrote outputs/{name}")


def main():
    s = json.loads((OUT / "funnel_summary.json").read_text("utf-8"))
    ch, order = s["channels"], list(s["channels"].keys())
    period = s["period"]
    worst = s["stats"]["worst_channel"]

    # 1. Stage-to-stage conversion by channel
    labels = ["Session→\nView", "View→\nCart", "Cart→\nCheckout",
              "Checkout→\nOrder"]
    keys = ["product_views_rate", "add_to_cart_rate",
            "checkout_start_rate", "orders_paid_rate"]
    fig, ax = plt.subplots(figsize=(9, 4.6))
    x = np.arange(len(labels))
    for c in order:
        vals = [(ch[c][k] * 100 if ch[c][k] is not None else np.nan)
                for k in keys]
        ax.plot(x, vals, marker="o",
                linewidth=2.4 if c == worst else 1.6,
                color=RED if c == worst else None, label=c)
    ax.set_xticks(x, labels)
    ax.set_ylabel("Stage conversion (%)")
    ax.set_title(f"Where each channel leaks — {worst} converts worst\n"
                 f"Multan Bazaar Online (SAMPLE), {period['days']} days "
                 f"({period['start']} to {period['end']})")
    ax.legend(ncol=3, frameon=False, fontsize=9)
    ax.grid(axis="y", alpha=.3)
    save(fig, "funnel_stages.png")

    # 2. Weekly sessions vs orders; detected gap week annotated
    wk = s["weekly"]
    labels_w = [w["week_start"][5:] for w in wk]
    fig, ax = plt.subplots(figsize=(9, 4.6))
    ax.bar(labels_w, [w["sessions"] for w in wk], color=TEAL, alpha=.75,
           label="Sessions")
    ax2 = ax.twinx()
    ax2.plot(labels_w, [w["orders_paid"] for w in wk], color=AMBER,
             marker="o", linewidth=2.2, label="Orders (paid)")
    gap_days = s["traps"]["tracking_gap_days"]
    if gap_days:
        first = date.fromisoformat(gap_days[0])
        gap_week = (first - timedelta(days=first.weekday())).isoformat()
        if gap_week in [w["week_start"] for w in wk]:
            i = [w["week_start"] for w in wk].index(gap_week)
            ax.annotate(f"view-tag gap\n{gap_days[0]}"
                        + (f" to {gap_days[-1]}" if len(gap_days) > 1
                           else ""),
                        xy=(i, wk[i]["sessions"]),
                        xytext=(max(i - 2.2, 0), wk[i]["sessions"] * 1.12),
                        arrowprops=dict(arrowstyle="->", color=RED),
                        color=RED, fontsize=9)
    ax.set_ylabel("Sessions / week")
    ax2.set_ylabel("Orders / week")
    ax.set_xlabel("Week starting (Mon)")
    ax.set_title("Weekly sessions and orders (SAMPLE)"
                 + (" — tracking-gap week marked" if gap_days else ""))
    plt.setp(ax.get_xticklabels(), rotation=45, ha="right")
    save(fig, "weekly_trend.png")

    # 3. Paid channels: CAC vs net AOV, ROAS labels
    paid = [c for c in s["paid_channels"]
            if ch[c]["cac_pkr"] is not None]
    fig, ax = plt.subplots(figsize=(8, 4.6))
    if paid:
        x = np.arange(len(paid))
        cac = [ch[c]["cac_pkr"] for c in paid]
        aov = [ch[c]["aov_net_pkr"] or 0 for c in paid]
        ax.bar(x - .2, cac, .4, color=RED, label="CAC (PKR / order)")
        ax.bar(x + .2, aov, .4, color=TEAL,
               label="Net AOV (PKR, after refunds)")
        for i, c in enumerate(paid):
            ax.text(i, max(cac[i], aov[i]) * 1.04,
                    f"ROAS {ch[c]['roas_net']:.2f}x", ha="center",
                    fontweight="bold",
                    color=RED if ch[c]["roas_net"] < 1 else TEAL)
        ax.set_ylim(0, max(cac + aov) * 1.22)
        ax.set_xticks(x, paid)
        losing = [c for c in paid if ch[c]["roas_net"] < 1]
        ax.set_title("Paid channels: CAC vs net AOV (SAMPLE)"
                     + (f"\n{', '.join(losing)}: ROAS below 1 — pays "
                        f"more per order than it is worth"
                        if losing else
                        "\nevery paid channel covers its CAC"))
    else:
        ax.text(0.5, 0.5, "No paid channels in this data",
                ha="center", va="center")
        ax.set_title("Paid channels: CAC vs net AOV (SAMPLE)")
    ax.set_ylabel("PKR")
    ax.legend(frameon=False)
    ax.grid(axis="y", alpha=.3)
    save(fig, "cac_roas.png")

    # 4. Device conversion with Wilson CIs
    devs = [d for d in s["devices"]
            if s["devices"][d]["conversion_rate"] is not None]
    fig, ax = plt.subplots(figsize=(8, 4.6))
    if devs:
        crs = [s["devices"][d]["conversion_rate"] * 100 for d in devs]
        errs = [[(s["devices"][d]["conversion_rate"]
                  - s["devices"][d]["cr_ci95_low"]) * 100 for d in devs],
                [(s["devices"][d]["cr_ci95_high"]
                  - s["devices"][d]["conversion_rate"]) * 100
                 for d in devs]]
        colours = [TEAL if cr == max(crs) else GREY for cr in crs]
        ax.bar(devs, crs, .45, color=colours,
               yerr=errs, capsize=6, error_kw={"elinewidth": 1.6})
        for i, d in enumerate(devs):
            ax.text(i, crs[i] + .35, f"{crs[i]:.2f}%", ha="center",
                    fontweight="bold")
        top = devs[crs.index(max(crs))]
        share = (s["devices"][top]["sessions"]
                 / s["total"]["sessions"]) if s["total"]["sessions"] else 0
        ax.set_title(f"Conversion by device (Wilson 95% CIs; SAMPLE)\n"
                     f"{top} converts best and is {share:.0%} of sessions")
    else:
        ax.text(0.5, 0.5, "No device sessions in this data",
                ha="center", va="center")
        ax.set_title("Conversion by device (SAMPLE)")
    ax.set_ylabel("Session→order conversion (%)")
    ax.grid(axis="y", alpha=.3)
    save(fig, "device_cr.png")


if __name__ == "__main__":
    main()
