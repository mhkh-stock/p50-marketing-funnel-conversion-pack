-- P50 Marketing Funnel & Conversion Pack -- SQLite schema (SAMPLE data)
-- Star-ish: one daily fact table (date x channel x device) + small dims.
-- Attribution: last-click, as recorded by the store. Platform claims
-- live in their own table and are NEVER summed into store truth.

CREATE TABLE dim_channel (
    channel   TEXT PRIMARY KEY,
    is_paid   INTEGER NOT NULL CHECK (is_paid IN (0, 1)),
    note      TEXT NOT NULL
);

CREATE TABLE dim_device (
    device TEXT PRIMARY KEY
);

CREATE TABLE fact_funnel_daily (
    date              TEXT NOT NULL,             -- ISO YYYY-MM-DD
    channel           TEXT NOT NULL REFERENCES dim_channel(channel),
    device            TEXT NOT NULL REFERENCES dim_device(device),
    sessions          INTEGER NOT NULL CHECK (sessions >= 0),
    product_views     INTEGER NOT NULL CHECK (product_views >= 0),
    add_to_cart       INTEGER NOT NULL CHECK (add_to_cart >= 0),
    checkout_start    INTEGER NOT NULL CHECK (checkout_start >= 0),
    orders_paid       INTEGER NOT NULL CHECK (orders_paid >= 0),
    spend_pkr         INTEGER NOT NULL CHECK (spend_pkr >= 0),
    gross_revenue_pkr INTEGER NOT NULL CHECK (gross_revenue_pkr >= 0),
    refunds_pkr       INTEGER NOT NULL CHECK (refunds_pkr >= 0),
    refund_orders     INTEGER NOT NULL CHECK (refund_orders >= 0),
    -- Funnel monotonicity is a database rule, not a hope:
    CHECK (sessions >= product_views),
    CHECK (product_views >= add_to_cart),
    CHECK (add_to_cart >= checkout_start),
    CHECK (checkout_start >= orders_paid),
    CHECK (refund_orders <= orders_paid),
    CHECK (refunds_pkr <= gross_revenue_pkr),
    PRIMARY KEY (date, channel, device)
);

-- What each ad platform CLAIMS in its own attribution window.
-- Kept separate on purpose: claims overlap (double-count trap).
CREATE TABLE platform_reported (
    week_start          TEXT NOT NULL,           -- Monday, ISO date
    platform            TEXT NOT NULL REFERENCES dim_channel(channel),
    claimed_orders      INTEGER NOT NULL CHECK (claimed_orders >= 0),
    claimed_revenue_pkr INTEGER NOT NULL CHECK (claimed_revenue_pkr >= 0),
    PRIMARY KEY (week_start, platform)
);

CREATE VIEW v_channel_funnel AS
SELECT channel,
       SUM(sessions)          AS sessions,
       SUM(product_views)     AS product_views,
       SUM(add_to_cart)       AS add_to_cart,
       SUM(checkout_start)    AS checkout_start,
       SUM(orders_paid)       AS orders_paid,
       SUM(spend_pkr)         AS spend_pkr,
       SUM(gross_revenue_pkr) AS gross_revenue_pkr,
       SUM(refunds_pkr)       AS refunds_pkr,
       SUM(gross_revenue_pkr - refunds_pkr) AS net_revenue_pkr,
       SUM(refund_orders)     AS refund_orders
FROM fact_funnel_daily
GROUP BY channel;

CREATE VIEW v_device_funnel AS
SELECT device,
       SUM(sessions)          AS sessions,
       SUM(product_views)     AS product_views,
       SUM(add_to_cart)       AS add_to_cart,
       SUM(checkout_start)    AS checkout_start,
       SUM(orders_paid)       AS orders_paid,
       SUM(spend_pkr)         AS spend_pkr,
       SUM(gross_revenue_pkr) AS gross_revenue_pkr,
       SUM(refunds_pkr)       AS refunds_pkr,
       SUM(gross_revenue_pkr - refunds_pkr) AS net_revenue_pkr,
       SUM(refund_orders)     AS refund_orders
FROM fact_funnel_daily
GROUP BY device;

-- Monday-start weeks. date(..., 'weekday 0', '-6 days') would jump to
-- Sunday; the expression below is the standard Monday bucket.
CREATE VIEW v_weekly_funnel AS
SELECT date(date, '-' || ((CAST(strftime('%w', date) AS INTEGER) + 6) % 7)
            || ' days') AS week_start,
       SUM(sessions)      AS sessions,
       SUM(product_views) AS product_views,
       SUM(add_to_cart)   AS add_to_cart,
       SUM(checkout_start) AS checkout_start,
       SUM(orders_paid)   AS orders_paid,
       SUM(spend_pkr)     AS spend_pkr,
       SUM(gross_revenue_pkr - refunds_pkr) AS net_revenue_pkr
FROM fact_funnel_daily
GROUP BY week_start;

CREATE VIEW v_daily_total AS
SELECT date,
       SUM(sessions)      AS sessions,
       SUM(product_views) AS product_views,
       SUM(add_to_cart)   AS add_to_cart,
       SUM(checkout_start) AS checkout_start,
       SUM(orders_paid)   AS orders_paid,
       SUM(spend_pkr)     AS spend_pkr,
       SUM(gross_revenue_pkr - refunds_pkr) AS net_revenue_pkr
FROM fact_funnel_daily
GROUP BY date;
