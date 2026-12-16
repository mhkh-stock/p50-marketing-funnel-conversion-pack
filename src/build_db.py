#!/usr/bin/env python3
"""Build data/processed/funnel.db from the SAMPLE CSVs (P50).

Validates before loading: exact headers, 90 days x 6 channels x
2 devices = 1,080 fact rows, no missing/duplicate keys, funnel
monotonicity on every row, unpaid channels spend exactly 0.
The .db is a local rebuildable artefact -- never stored in the repo.

Run: python3 src/build_db.py
"""
import csv
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
DB = ROOT / "data" / "processed" / "funnel.db"

CHANNELS = [("Meta Ads", 1, "Paid social, last-click"),
            ("Google Ads", 1, "Paid search/shopping, last-click"),
            ("TikTok", 1, "Paid short video, last-click"),
            ("Organic Search", 0, "Unpaid search"),
            ("WhatsApp", 0, "Chat orders, no ad spend"),
            ("Referral", 0, "Partner/affiliate links, no ad spend")]
FACT_COLS = ["date", "channel", "device", "sessions", "product_views",
             "add_to_cart", "checkout_start", "orders_paid", "spend_pkr",
             "gross_revenue_pkr", "refunds_pkr", "refund_orders"]


def load_csv(name, cols):
    with open(RAW / name, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        if reader.fieldnames != cols:
            sys.exit(f"{name}: header {reader.fieldnames} != expected {cols}")
        return list(reader)


def main():
    rows = load_csv("funnel_daily_SAMPLE.csv", FACT_COLS)
    claims = load_csv("platform_reported_SAMPLE.csv",
                      ["week_start", "platform", "claimed_orders",
                       "claimed_revenue_pkr"])
    keys = [(r["date"], r["channel"], r["device"]) for r in rows]
    if len(rows) != 1080 or len(set(keys)) != 1080:
        sys.exit(f"fact rows {len(rows)}, unique keys {len(set(keys))} "
                 "-- expected 1080/1080 (90d x 6ch x 2dev)")
    paid = {c for c, p, _ in CHANNELS if p}
    for r in rows:
        n = {k: int(r[k]) for k in FACT_COLS[3:]}
        if not (n["sessions"] >= n["product_views"] >= n["add_to_cart"]
                >= n["checkout_start"] >= n["orders_paid"] >= 0):
            sys.exit(f"monotonicity broken: {r}")
        if r["channel"] not in paid and n["spend_pkr"] != 0:
            sys.exit(f"unpaid channel with spend: {r}")
        if n["refund_orders"] > n["orders_paid"] \
                or n["refunds_pkr"] > n["gross_revenue_pkr"]:
            sys.exit(f"refunds exceed orders/revenue: {r}")

    DB.parent.mkdir(parents=True, exist_ok=True)
    if DB.exists():
        DB.unlink()
    con = sqlite3.connect(DB)
    con.executescript((ROOT / "data" / "schema.sql").read_text("utf-8"))
    con.executemany("INSERT INTO dim_channel VALUES (?,?,?)", CHANNELS)
    con.executemany("INSERT INTO dim_device VALUES (?)",
                    [("mobile",), ("desktop",)])
    con.executemany(
        f"INSERT INTO fact_funnel_daily VALUES ({','.join('?' * 12)})",
        [[r["date"], r["channel"], r["device"]]
         + [int(r[k]) for k in FACT_COLS[3:]] for r in rows])
    con.executemany(
        "INSERT INTO platform_reported VALUES (?,?,?,?)",
        [[c["week_start"], c["platform"], int(c["claimed_orders"]),
          int(c["claimed_revenue_pkr"])] for c in claims])
    con.commit()
    n = con.execute("SELECT COUNT(*) FROM fact_funnel_daily").fetchone()[0]
    print(f"built {DB} ({n} fact rows, {len(claims)} claim rows, "
          "monotonicity + spend rules validated)")
    con.close()


if __name__ == "__main__":
    main()
