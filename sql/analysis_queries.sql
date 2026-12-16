-- P50 Marketing Funnel & Conversion Pack -- analysis queries (SQLite)
-- Run against data/processed/funnel.db (built by src/build_db.py).
-- Attribution: last-click store truth. ROAS/CAC use NET revenue
-- (refunds removed) and paid channels only.

-- Q1. Headline KPIs for the whole 90 days
SELECT SUM(sessions) AS sessions,
       SUM(orders_paid) AS orders,
       ROUND(100.0 * SUM(orders_paid) / SUM(sessions), 2) AS cr_pct,
       SUM(spend_pkr) AS spend_pkr,
       SUM(gross_revenue_pkr - refunds_pkr) AS net_revenue_pkr
FROM fact_funnel_daily;

-- Q2. Funnel by channel with stage rates and conversion
SELECT channel, sessions, product_views, add_to_cart, checkout_start,
       orders_paid,
       ROUND(100.0 * product_views / sessions, 1)      AS view_pct,
       ROUND(100.0 * add_to_cart / product_views, 1)   AS cart_pct,
       ROUND(100.0 * checkout_start / add_to_cart, 1)  AS checkout_pct,
       ROUND(100.0 * orders_paid / checkout_start, 1)  AS order_pct,
       ROUND(100.0 * orders_paid / sessions, 2)        AS cr_pct
FROM v_channel_funnel
ORDER BY cr_pct DESC;

-- Q3. Paid economics: CAC and ROAS on net (refund-removed) revenue
SELECT channel, spend_pkr, orders_paid,
       ROUND(1.0 * spend_pkr / orders_paid)            AS cac_pkr,
       ROUND(1.0 * net_revenue_pkr / orders_paid)      AS aov_net_pkr,
       ROUND(1.0 * net_revenue_pkr / spend_pkr, 2)     AS roas_net,
       ROUND(100.0 * refund_orders / orders_paid, 1)   AS refund_pct
FROM v_channel_funnel
WHERE spend_pkr > 0
ORDER BY roas_net DESC;

-- Q4. Cost per funnel stage (paid channels)
SELECT channel,
       ROUND(1.0 * spend_pkr / sessions, 1)       AS cost_per_session,
       ROUND(1.0 * spend_pkr / product_views, 1)  AS cost_per_view,
       ROUND(1.0 * spend_pkr / add_to_cart, 1)    AS cost_per_cart,
       ROUND(1.0 * spend_pkr / checkout_start, 1) AS cost_per_checkout,
       ROUND(1.0 * spend_pkr / orders_paid)       AS cost_per_order
FROM v_channel_funnel
WHERE spend_pkr > 0;

-- Q5. Device split: volume vs conversion
SELECT device, sessions, orders_paid,
       ROUND(100.0 * sessions / (SELECT SUM(sessions)
             FROM fact_funnel_daily), 1)          AS session_share_pct,
       ROUND(100.0 * orders_paid / sessions, 2)   AS cr_pct,
       net_revenue_pkr
FROM v_device_funnel
ORDER BY cr_pct DESC;

-- Q6. Weekly trend (Monday weeks) with conversion
SELECT week_start, sessions, orders_paid,
       ROUND(100.0 * orders_paid / sessions, 2) AS cr_pct,
       spend_pkr, net_revenue_pkr
FROM v_weekly_funnel
ORDER BY week_start;

-- Q7. Tracking-gap detector: days whose view rate collapses
-- (median daily view rate is ~45%, gap days near 19%; the TikTok
-- bot day 2026-11-08 sits at 28.7% and is separated by Q8)
SELECT date, sessions, product_views, orders_paid,
       ROUND(100.0 * product_views / sessions, 1) AS view_pct
FROM v_daily_total
WHERE 1.0 * product_views / sessions < 0.25
ORDER BY date;

-- Q8. Bot-spike detector: TikTok days with session floods
SELECT date, SUM(sessions) AS sessions, SUM(product_views) AS views,
       ROUND(100.0 * SUM(product_views) / SUM(sessions), 1) AS view_pct,
       SUM(orders_paid) AS orders
FROM fact_funnel_daily
WHERE channel = 'TikTok'
GROUP BY date
HAVING SUM(sessions) > 6000
ORDER BY date;

-- Q9. Attribution double-count: platform claims vs last-click truth
SELECT p.platform,
       SUM(p.claimed_orders)  AS claimed_orders,
       v.orders_paid          AS actual_orders_lastclick,
       ROUND(100.0 * (SUM(p.claimed_orders) - v.orders_paid)
             / v.orders_paid, 1) AS overclaim_pct,
       SUM(p.claimed_revenue_pkr) AS claimed_revenue_pkr,
       v.gross_revenue_pkr        AS actual_gross_revenue_pkr
FROM platform_reported p
JOIN v_channel_funnel v ON v.channel = p.platform
GROUP BY p.platform
ORDER BY overclaim_pct DESC;

-- Q10. Where the money leaks: sessions lost at each stage, by channel
SELECT channel,
       sessions - product_views     AS lost_before_view,
       product_views - add_to_cart  AS lost_before_cart,
       add_to_cart - checkout_start AS lost_before_checkout,
       checkout_start - orders_paid AS lost_before_order
FROM v_channel_funnel
ORDER BY lost_before_view DESC;
