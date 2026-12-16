#!/usr/bin/env python3
"""Build the 4 P50 charts (PNG) from outputs/funnel_summary.json.

1. funnel_stages.png   stage conversion % by channel (the leak map)
2. weekly_trend.png    weekly sessions vs orders (tracking gap marked)
3. cac_roas.png        paid channels: CAC vs net AOV + ROAS (net)
4. device_cr.png       mobile vs desktop conversion with Wilson CIs

Run: python3 src/build_charts.py   (after src/analysis.py)
"""
import json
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

    # 1. Stage-to-stage conversion by channel
    labels = ["Session→\nView", "View→\nCart", "Cart→\nCheckout",
              "Checkout→\nOrder"]
    keys = ["product_views_rate", "add_to_cart_rate",
            "checkout_start_rate", "orders_paid_rate"]
    fig, ax = plt.subplots(figsize=(9, 4.6))
    x = np.arange(len(labels))
    for i, c in enumerate(order):
        vals = [ch[c][k] * 100 for k in keys]
        ax.plot(x, vals, marker="o", linewidth=2.4 if c == "TikTok" else 1.6,
                color=RED if c == "TikTok" else None, label=c)
    ax.set_xticks(x, labels)
    ax.set_ylabel("Stage conversion (%)")
    ax.set_title("Where each channel leaks — TikTok dies at session→view\n"
                 "Multan Bazaar Online (SAMPLE), 90 days")
    ax.legend(ncol=3, frameon=False, fontsize=9)
    ax.grid(axis="y", alpha=.3)
    save(fig, "funnel_stages.png")

    # 2. Weekly sessions vs orders; gap week annotated
    wk = s["weekly"]
    labels_w = [w["week_start"][5:] for w in wk]
    fig, ax = plt.subplots(figsize=(9, 4.6))
    ax.bar(labels_w, [w["sessions"] for w in wk], color=TEAL, alpha=.75,
           label="Sessions")
    ax2 = ax.twinx()
    ax2.plot(labels_w, [w["orders_paid"] for w in wk], color=AMBER,
             marker="o", linewidth=2.2, label="Orders (paid)")
    gap_week = "2026-10-12"  # Monday of the 14-16 Oct tracking gap
    if gap_week in [w["week_start"] for w in wk]:
        i = [w["week_start"] for w in wk].index(gap_week)
        ax.annotate("view-tag gap\n14–16 Oct", xy=(i, wk[i]["sessions"]),
                    xytext=(i - 2.2, wk[i]["sessions"] * 1.12),
                    arrowprops=dict(arrowstyle="->", color=RED), color=RED,
                    fontsize=9)
    ax.set_ylabel("Sessions / week")
    ax2.set_ylabel("Orders / week")
    ax.set_xlabel("Week starting (Mon)")
    ax.set_title("Weekly sessions and orders — orders never dipped;\n"
                 "only the view tag broke (SAMPLE)")
    plt.setp(ax.get_xticklabels(), rotation=45, ha="right")
    save(fig, "weekly_trend.png")

    # 3. Paid channels: CAC vs net AOV, ROAS labels
    paid = ["Meta Ads", "Google Ads", "TikTok"]
    fig, ax = plt.subplots(figsize=(8, 4.6))
    x = np.arange(len(paid))
    cac = [ch[c]["cac_pkr"] for c in paid]
    aov = [ch[c]["aov_net_pkr"] for c in paid]
    ax.bar(x - .2, cac, .4, color=RED, label="CAC (PKR / order)")
    ax.bar(x + .2, aov, .4, color=TEAL, label="Net AOV (PKR, after refunds)")
    for i, c in enumerate(paid):
        ax.text(i, max(cac[i], aov[i]) * 1.04,
                f"ROAS {ch[c]['roas_net']:.2f}x", ha="center",
                fontweight="bold",
                color=RED if ch[c]["roas_net"] < 1 else TEAL)
    ax.set_xticks(x, paid)
    ax.set_ylabel("PKR")
    ax.set_title("Paid channels: TikTok pays more per order than the\n"
                 "order is worth after refunds (SAMPLE)")
    ax.legend(frameon=False)
    ax.grid(axis="y", alpha=.3)
    save(fig, "cac_roas.png")

    # 4. Device conversion with Wilson CIs + channel CR dots
    fig, ax = plt.subplots(figsize=(8, 4.6))
    devs = ["mobile", "desktop"]
    crs = [s["devices"][d]["conversion_rate"] * 100 for d in devs]
    errs = [[(s["devices"][d]["conversion_rate"]
              - s["devices"][d]["cr_ci95_low"]) * 100 for d in devs],
            [(s["devices"][d]["cr_ci95_high"]
              - s["devices"][d]["conversion_rate"]) * 100 for d in devs]]
    ax.bar(devs, crs, .45, color=[GREY, TEAL],
           yerr=errs, capsize=6, error_kw={"elinewidth": 1.6})
    for i, d in enumerate(devs):
        ax.text(i, crs[i] + .35, f"{crs[i]:.2f}%", ha="center",
                fontweight="bold")
    ax.set_ylabel("Session→order conversion (%)")
    ax.set_title("Desktop converts 2.4x mobile (Wilson 95% CIs;\n"
                 "mobile = 83% of sessions) (SAMPLE)")
    ax.grid(axis="y", alpha=.3)
    save(fig, "device_cr.png")


if __name__ == "__main__":
    main()
