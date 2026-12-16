#!/usr/bin/env python3
"""Build data/processed/funnel.db from the daily funnel CSVs (P50).

The SAMPLE is 90 days x 6 channels x 2 devices = 1,080 rows, but the
loader is shape-agnostic: any dates, channels and devices work (a
channel that launched mid-period, a third device, a 30-day export).
A channel counts as paid when it has spend on any day or appears in
the platform-claims file; paid-ness is derived from the data, never
assumed from the channel name. The claims file is optional -- absent
or header-only simply means no attribution check.

Validation happens BEFORE the existing database is touched, and the
new database is built in a temp file and swapped in only on success,
so a broken export can never destroy the last good build. Every
problem is a one-line FAIL naming the file, row and value: wrong or
duplicate headers (column order may differ; a UTF-8 BOM is fine),
invalid dates, blank channel/device, non-integer or negative counts
("1378.0", "1,378", "inf" are rejected, never silently coerced),
duplicate date x channel x device keys, funnel monotonicity
sessions >= views >= cart >= checkout >= orders, refunds bounded by
orders/revenue, duplicate or unknown-platform claim rows.

Run: python3 src/build_db.py
"""
import csv
import os
import re
import sqlite3
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
DB = ROOT / "data" / "processed" / "funnel.db"

FACT_COLS = ["date", "channel", "device", "sessions", "product_views",
             "add_to_cart", "checkout_start", "orders_paid", "spend_pkr",
             "gross_revenue_pkr", "refunds_pkr", "refund_orders"]
CLAIM_COLS = ["week_start", "platform", "claimed_orders",
              "claimed_revenue_pkr"]
INT_RE = re.compile(r"^[+-]?\d+$")
# Display order for the channels this pack knows; unknown channels
# follow alphabetically. This orders output only -- it never decides
# whether a channel exists or is paid.
KNOWN_ORDER = ["Meta Ads", "Google Ads", "TikTok", "Organic Search",
               "WhatsApp", "Referral"]
KNOWN_NOTES = {"Meta Ads": "Paid social, last-click",
               "Google Ads": "Paid search/shopping, last-click",
               "TikTok": "Paid short video, last-click",
               "Organic Search": "Unpaid search",
               "WhatsApp": "Chat orders",
               "Referral": "Partner/affiliate links"}


def fail(msg):
    sys.exit(f"FAIL: {msg}")


def parse_int(value, where):
    text = (value or "").strip()
    if not INT_RE.match(text):
        fail(f"{where}: {value!r} is not a whole number")
    return int(text)


def parse_date(value, where):
    text = (value or "").strip()
    try:
        return date.fromisoformat(text).isoformat()
    except ValueError:
        fail(f"{where}: {value!r} is not a valid YYYY-MM-DD date")


def load_csv(name, cols, required=True):
    path = RAW / name
    if not path.exists():
        if required:
            fail(f"{name} not found in data/raw -- export it first "
                 f"(columns: {', '.join(cols)})")
        return []
    with open(path, newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        header = [h.strip() if h else h for h in (reader.fieldnames or [])]
        if sorted(header) != sorted(cols) or len(set(header)) != len(header):
            fail(f"{name}: header {reader.fieldnames} does not match "
                 f"expected columns {cols} (any order, no duplicates, "
                 f"nothing missing or extra)")
        rows = []
        for lineno, raw in enumerate(reader, 2):
            if raw.get(None):
                fail(f"{name} line {lineno}: more fields than the header")
            row = {(k.strip() if k else k): v for k, v in raw.items()}
            if all((v or "").strip() == "" for v in row.values()):
                continue  # fully blank line (common in exports)
            row["_where"] = f"{name} line {lineno}"
            rows.append(row)
    return rows


def channel_sort_key(name):
    return (KNOWN_ORDER.index(name) if name in KNOWN_ORDER
            else len(KNOWN_ORDER), name.lower())


def main():
    raw_rows = load_csv("funnel_daily_SAMPLE.csv", FACT_COLS)
    raw_claims = load_csv("platform_reported_SAMPLE.csv", CLAIM_COLS,
                          required=False)
    if not raw_rows:
        fail("funnel_daily_SAMPLE.csv has no data rows -- refusing to "
             "replace the existing database with an empty one")

    rows, seen = [], {}
    for r in raw_rows:
        where = r["_where"]
        channel = (r["channel"] or "").strip()
        device = (r["device"] or "").strip().lower()
        if not channel:
            fail(f"{where}: channel is blank")
        if not device:
            fail(f"{where}: device is blank")
        row = {"date": parse_date(r["date"], where), "channel": channel,
               "device": device}
        for k in FACT_COLS[3:]:
            row[k] = parse_int(r[k], f"{where} {k}")
            if row[k] < 0:
                fail(f"{where}: {k} is negative ({row[k]})")
        if not (row["sessions"] >= row["product_views"]
                >= row["add_to_cart"] >= row["checkout_start"]
                >= row["orders_paid"]):
            fail(f"{where}: funnel monotonicity broken "
                 f"(sessions >= views >= cart >= checkout >= orders): "
                 f"{[row[k] for k in FACT_COLS[3:8]]}")
        if row["refund_orders"] > row["orders_paid"] \
                or row["refunds_pkr"] > row["gross_revenue_pkr"]:
            fail(f"{where}: refunds exceed orders/revenue")
        key = (row["date"], channel, device)
        if key in seen:
            fail(f"{where}: duplicate row for {key} "
                 f"(first seen {seen[key]}) -- aggregate the export "
                 f"to one row per date x channel x device")
        seen[key] = where
        rows.append(row)

    channels = sorted({r["channel"] for r in rows}, key=channel_sort_key)
    devices = sorted({r["device"] for r in rows},
                     key=lambda d: ({"mobile": 0, "desktop": 1}.get(d, 2), d))

    claims, claim_seen = [], {}
    for c in raw_claims:
        where = c["_where"]
        platform = (c["platform"] or "").strip()
        if platform not in channels:
            fail(f"{where}: platform {platform!r} has no rows in the "
                 f"daily funnel file -- claims must name a channel "
                 f"the store recorded ({', '.join(channels)})")
        claim = {"week_start": parse_date(c["week_start"], where),
                 "platform": platform,
                 "claimed_orders": parse_int(c["claimed_orders"], where),
                 "claimed_revenue_pkr": parse_int(
                     c["claimed_revenue_pkr"], where)}
        if claim["claimed_orders"] < 0 or claim["claimed_revenue_pkr"] < 0:
            fail(f"{where}: claimed values cannot be negative")
        key = (claim["week_start"], platform)
        if key in claim_seen:
            fail(f"{where}: duplicate claim for {key} "
                 f"(first seen {claim_seen[key]})")
        claim_seen[key] = where
        claims.append(claim)

    paid = {r["channel"] for r in rows if r["spend_pkr"] > 0} \
        | {c["platform"] for c in claims}

    DB.parent.mkdir(parents=True, exist_ok=True)
    tmp = DB.with_suffix(".db.tmp")
    if tmp.exists():
        tmp.unlink()
    try:
        con = sqlite3.connect(tmp)
        try:
            con.execute("PRAGMA foreign_keys = ON")
            con.executescript(
                (ROOT / "data" / "schema.sql").read_text("utf-8"))
            con.executemany(
                "INSERT INTO dim_channel VALUES (?,?,?)",
                [(c, 1 if c in paid else 0,
                  KNOWN_NOTES.get(c, "Paid channel, last-click"
                                  if c in paid else "Unpaid channel"))
                 for c in channels])
            con.executemany("INSERT INTO dim_device VALUES (?)",
                            [(d,) for d in devices])
            con.executemany(
                f"INSERT INTO fact_funnel_daily "
                f"VALUES ({','.join('?' * 12)})",
                [[r[k] for k in FACT_COLS] for r in rows])
            con.executemany(
                "INSERT INTO platform_reported VALUES (?,?,?,?)",
                [[c[k] for k in CLAIM_COLS] for c in claims])
            con.commit()
            n = con.execute(
                "SELECT COUNT(*) FROM fact_funnel_daily").fetchone()[0]
        finally:
            con.close()
        os.replace(tmp, DB)  # swap in only after a clean build
    except BaseException:
        if tmp.exists():
            tmp.unlink()
        raise
    dates = sorted({r["date"] for r in rows})
    print(f"built {DB} ({n} fact rows, {len(claims)} claim rows, "
          f"{len(dates)} days {dates[0]}..{dates[-1]}, "
          f"{len(channels)} channels ({len(paid)} paid), "
          f"{len(devices)} devices; monotonicity + refund rules "
          f"validated)")


if __name__ == "__main__":
    main()
