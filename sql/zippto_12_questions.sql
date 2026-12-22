-- =============================================================================
-- Zippto Night Owl: Verified SQL Queries for All 12 Business Questions (M3)
-- Database: SQLite (data_clean/zippto.db, built by scripts/03_build_db_and_analyze.py)
-- Definitions:
--   Night        = orders placed 00:00 to 04:00 IST (hour_ist IN (0, 1, 2, 3))
--   Since launch = created_at_ist >= '2026-09-28 00:00:00' (is_post_launch = 1)
--   Cleaned data = DELIVERED only, deduped on order_id after city & UTC->IST
--                  normalization, is_test=False, refunds (-R) linked to parents.
-- =============================================================================

-- -----------------------------------------------------------------------------
-- Q1: How many delivered orders are there after cleaning (all 16 weeks)?
-- -----------------------------------------------------------------------------
SELECT COUNT(*) AS delivered_orders_all_16w
        FROM orders_delivered;

-- -----------------------------------------------------------------------------
-- Q2: Net GMV (GMV minus refunds) by city since launch, ranked.
-- -----------------------------------------------------------------------------
WITH city_agg AS (
            SELECT
                o.city,
                ROUND(SUM(o.gmv), 2) AS gross_gmv,
                ROUND(SUM(o.refund_gmv), 2) AS refunded_gmv,
                ROUND(SUM(o.gmv - o.refund_gmv), 2) AS net_gmv,
                COUNT(*) AS orders
            FROM orders_delivered o
            WHERE o.is_post_launch = 1
            GROUP BY o.city
        )
        SELECT
            RANK() OVER (ORDER BY net_gmv DESC) AS rnk,
            city, orders, gross_gmv, refunded_gmv, net_gmv
        FROM city_agg
        ORDER BY rnk;

-- -----------------------------------------------------------------------------
-- Q3: Share of orders since launch that are night orders (%).
-- -----------------------------------------------------------------------------
SELECT
            SUM(CASE WHEN is_night = 1 THEN 1 ELSE 0 END) AS night_orders,
            COUNT(*) AS total_orders,
            ROUND(100.0 * SUM(CASE WHEN is_night = 1 THEN 1 ELSE 0 END) / COUNT(*), 4) AS night_share_pct
        FROM orders_delivered
        WHERE is_post_launch = 1;

-- -----------------------------------------------------------------------------
-- Q4: Average order value (GMV) of night and day orders since launch.
-- -----------------------------------------------------------------------------
SELECT
            CASE WHEN is_night = 1 THEN 'Night (00-04 IST)' ELSE 'Day (06-24 IST)' END AS segment,
            COUNT(*) AS orders,
            ROUND(AVG(gmv), 2) AS aov_gmv,
            ROUND(AVG(gmv - refund_gmv), 2) AS aov_net_gmv
        FROM orders_delivered
        WHERE is_post_launch = 1
        GROUP BY is_night
        ORDER BY is_night DESC;

-- -----------------------------------------------------------------------------
-- Q5: On-time % (delivered within promised minutes) for night and day orders since launch.
-- -----------------------------------------------------------------------------
SELECT
            CASE WHEN is_night = 1 THEN 'Night (00-04 IST)' ELSE 'Day (06-24 IST)' END AS segment,
            COUNT(*) AS orders,
            SUM(on_time) AS on_time_orders,
            ROUND(100.0 * SUM(on_time) / COUNT(*), 2) AS on_time_pct
        FROM orders_delivered
        WHERE is_post_launch = 1
        GROUP BY is_night
        ORDER BY is_night DESC;

-- -----------------------------------------------------------------------------
-- Q6: Contribution margin per order for night and day orders since launch.
-- -----------------------------------------------------------------------------
WITH fixed_store AS (
            SELECT
                COUNT(*) AS store_nights,
                SUM(fixed_cost_inr) AS total_night_store_cost
            FROM store_nights
        ),
        seg AS (
            SELECT
                is_night,
                COUNT(*) AS orders,
                SUM(0.22 * (gmv - discount) + delivery_fee) AS total_net_revenue,
                SUM(rider_cost_per_order) AS total_rider_cost,
                SUM(packaging_cost) AS total_packaging_cost,
                SUM(0.22 * refund_gmv) AS refund_margin_hit,
                SUM(refund_gmv) AS total_refund_gmv
            FROM orders_delivered
            WHERE is_post_launch = 1
            GROUP BY is_night
        )
        SELECT
            CASE WHEN s.is_night = 1 THEN 'Night (00-04 IST)' ELSE 'Day (06-24 IST)' END AS segment,
            s.orders,
            ROUND(s.total_net_revenue / s.orders, 2) AS net_rev_per_order,
            ROUND(s.total_rider_cost / s.orders, 2) AS rider_cost_per_order,
            ROUND(s.total_packaging_cost / s.orders, 2) AS pkg_cost_per_order,
            ROUND(CASE WHEN s.is_night = 1 THEN f.total_night_store_cost / s.orders ELSE 0.0 END, 2) AS night_store_cost_per_order,
            ROUND((s.total_net_revenue - s.total_rider_cost - s.total_packaging_cost
                   - CASE WHEN s.is_night = 1 THEN f.total_night_store_cost ELSE 0.0 END) / s.orders, 2) AS cm_per_order_exact,
            ROUND((s.total_net_revenue - s.refund_margin_hit - s.total_rider_cost - s.total_packaging_cost
                   - CASE WHEN s.is_night = 1 THEN f.total_night_store_cost ELSE 0.0 END) / s.orders, 2) AS cm_per_order_refund_margin_adj,
            ROUND((s.total_net_revenue - s.total_refund_gmv - s.total_rider_cost - s.total_packaging_cost
                   - CASE WHEN s.is_night = 1 THEN f.total_night_store_cost ELSE 0.0 END) / s.orders, 2) AS cm_per_order_full_refund_adj
        FROM seg s
        CROSS JOIN fixed_store f
        ORDER BY s.is_night DESC;

-- -----------------------------------------------------------------------------
-- Q7: Which city has the most negative contribution margin per night order?
-- -----------------------------------------------------------------------------
WITH city_fixed AS (
            SELECT city, COUNT(*) AS store_nights, SUM(fixed_cost_inr) AS fixed_cost
            FROM store_nights
            GROUP BY city
        ),
        city_ord AS (
            SELECT
                city,
                COUNT(*) AS night_orders,
                SUM(0.22 * (gmv - discount) + delivery_fee) AS net_revenue,
                SUM(rider_cost_per_order) AS rider_cost,
                SUM(packaging_cost) AS pkg_cost,
                SUM(0.22 * refund_gmv) AS ref_margin_hit,
                SUM(refund_gmv) AS ref_gmv
            FROM orders_delivered
            WHERE is_post_launch = 1 AND is_night = 1
            GROUP BY city
        )
        SELECT
            o.city,
            o.night_orders,
            cf.store_nights,
            ROUND((o.net_revenue - o.rider_cost - o.pkg_cost - cf.fixed_cost) / o.night_orders, 2) AS cm_per_night_order,
            ROUND((o.net_revenue - o.ref_margin_hit - o.rider_cost - o.pkg_cost - cf.fixed_cost) / o.night_orders, 2) AS cm_refund_margin_adj,
            ROUND((o.net_revenue - o.rider_cost - o.pkg_cost) / o.night_orders, 2) AS cm_before_store_cost
        FROM city_ord o
        JOIN city_fixed cf ON o.city = cf.city
        ORDER BY cm_per_night_order ASC;

-- -----------------------------------------------------------------------------
-- Q8: Night repeat rate: of customers with a night order since launch, what % placed 2 or more?
-- -----------------------------------------------------------------------------
WITH cust_night AS (
            SELECT customer_id, COUNT(*) AS n_orders
            FROM orders_delivered
            WHERE is_post_launch = 1 AND is_night = 1
            GROUP BY customer_id
        )
        SELECT
            COUNT(*) AS night_customers,
            SUM(CASE WHEN n_orders >= 2 THEN 1 ELSE 0 END) AS repeat_customers,
            ROUND(100.0 * SUM(CASE WHEN n_orders >= 2 THEN 1 ELSE 0 END) / COUNT(*), 2) AS night_repeat_rate_pct
        FROM cust_night;

-- -----------------------------------------------------------------------------
-- Q9: Refund rate (refunded GMV as % of GMV) for night and day orders since launch.
-- -----------------------------------------------------------------------------
SELECT
            CASE WHEN is_night = 1 THEN 'Night (00-04 IST)' ELSE 'Day (06-24 IST)' END AS segment,
            COUNT(*) AS orders,
            SUM(has_refund) AS refunded_orders,
            ROUND(SUM(gmv), 2) AS gross_gmv,
            ROUND(SUM(refund_gmv), 2) AS refunded_gmv,
            ROUND(100.0 * SUM(refund_gmv) / SUM(gmv), 2) AS refund_rate_gmv_pct,
            ROUND(100.0 * SUM(has_refund) / COUNT(*), 2) AS refund_rate_order_pct
        FROM orders_delivered
        WHERE is_post_launch = 1
        GROUP BY is_night
        ORDER BY is_night DESC;

-- -----------------------------------------------------------------------------
-- Q10: How many duplicate order rows did you remove?
-- -----------------------------------------------------------------------------
SELECT
            COUNT(*) AS total_raw_rows,
            COUNT(DISTINCT order_id) AS distinct_order_ids,
            COUNT(*) - COUNT(DISTINCT order_id) AS duplicate_rows_removed_total,
            SUM(CASE WHEN is_test = 0 THEN 1 ELSE 0 END) - COUNT(DISTINCT CASE WHEN is_test = 0 THEN order_id END) AS duplicate_rows_non_test
        FROM orders_raw;

-- -----------------------------------------------------------------------------
-- Q11: How many raw rows have timestamps in UTC?
-- -----------------------------------------------------------------------------
SELECT
            COUNT(*) AS total_raw_rows,
            SUM(CASE WHEN source_system = 'legacy_pos' AND created_at LIKE '%Z' THEN 1 ELSE 0 END) AS raw_rows_in_utc,
            ROUND(100.0 * SUM(CASE WHEN created_at LIKE '%Z' THEN 1 ELSE 0 END) / COUNT(*), 2) AS pct_utc
        FROM orders_raw;

-- -----------------------------------------------------------------------------
-- Q12: Experiment: night orders per assigned user in free_delivery vs control since launch, and % lift.
-- -----------------------------------------------------------------------------
WITH grp_users AS (
            SELECT experiment_group, COUNT(*) AS assigned_users
            FROM experiment_assignment
            GROUP BY experiment_group
        ),
        grp_orders AS (
            SELECT
                e.experiment_group,
                COUNT(o.order_id) AS night_orders
            FROM experiment_assignment e
            LEFT JOIN orders_delivered o
                ON e.customer_id = o.customer_id
               AND o.is_post_launch = 1
               AND o.is_night = 1
            GROUP BY e.experiment_group
        ),
        rates AS (
            SELECT
                u.experiment_group,
                u.assigned_users,
                o.night_orders,
                1.0 * o.night_orders / u.assigned_users AS orders_per_user
            FROM grp_users u
            JOIN grp_orders o ON u.experiment_group = o.experiment_group
        )
        SELECT
            experiment_group,
            assigned_users,
            night_orders,
            ROUND(orders_per_user, 4) AS night_orders_per_user,
            ROUND(100.0 * (
                orders_per_user / (SELECT orders_per_user FROM rates WHERE experiment_group = 'control') - 1.0
            ), 2) AS lift_vs_control_pct
        FROM rates
        ORDER BY experiment_group DESC;

-- -----------------------------------------------------------------------------
-- BONUS A: Unit economics by hour band (since launch)
-- -----------------------------------------------------------------------------
SELECT
    hour_band,
    COUNT(*) AS orders,
    ROUND(AVG(gmv), 2) AS aov_gmv,
    ROUND(AVG(discount), 2) AS avg_discount,
    ROUND(AVG(delivery_fee), 2) AS avg_delivery_fee,
    ROUND(AVG(net_revenue), 2) AS avg_net_revenue,
    ROUND(AVG(rider_cost_per_order), 2) AS avg_rider_cost,
    ROUND(AVG(packaging_cost), 2) AS avg_packaging_cost,
    ROUND(AVG(night_store_cost), 2) AS avg_night_store_cost,
    ROUND(AVG(contribution_margin), 2) AS avg_cm_per_order,
    ROUND(SUM(contribution_margin), 2) AS total_cm,
    ROUND(100.0 * AVG(on_time), 2) AS on_time_pct,
    ROUND(100.0 * SUM(refund_gmv) / SUM(gmv), 2) AS refund_rate_gmv_pct
FROM orders_delivered
WHERE is_post_launch = 1
GROUP BY hour_band
ORDER BY MIN(hour_ist);

-- -----------------------------------------------------------------------------
-- BONUS B: Dark-store night P&L drill-down (16 night-enabled stores)
-- -----------------------------------------------------------------------------
SELECT
    city,
    store_id,
    COUNT(*) AS night_orders,
    ROUND(COUNT(*) / 56.0, 1) AS orders_per_store_night,
    ROUND(AVG(gmv), 2) AS aov,
    ROUND(AVG(contribution_margin), 2) AS cm_per_order,
    ROUND(SUM(contribution_margin), 2) AS total_cm
FROM orders_delivered
WHERE is_post_launch = 1 AND is_night = 1
GROUP BY city, store_id
ORDER BY total_cm ASC;

-- -----------------------------------------------------------------------------
-- BONUS C: Week-by-week experiment lift (novelty decay check, LW1-LW8)
-- -----------------------------------------------------------------------------
WITH grp_users AS (
    SELECT experiment_group, COUNT(*) AS n_users
    FROM experiment_assignment
    GROUP BY experiment_group
),
wk AS (
    SELECT week_num, week_start, experiment_group, COUNT(*) AS orders
    FROM orders_delivered
    WHERE is_post_launch = 1 AND is_night = 1
    GROUP BY week_num, week_start, experiment_group
)
SELECT
    w.week_num - 8 AS launch_week,
    w.week_start,
    SUM(CASE WHEN w.experiment_group = 'free_delivery' THEN w.orders ELSE 0 END) AS treat_orders,
    SUM(CASE WHEN w.experiment_group = 'control' THEN w.orders ELSE 0 END) AS ctrl_orders,
    ROUND(100.0 * (
        (1.0 * SUM(CASE WHEN w.experiment_group = 'free_delivery' THEN w.orders ELSE 0 END) /
         (SELECT n_users FROM grp_users WHERE experiment_group = 'free_delivery')) /
        (1.0 * SUM(CASE WHEN w.experiment_group = 'control' THEN w.orders ELSE 0 END) /
         (SELECT n_users FROM grp_users WHERE experiment_group = 'control')) - 1.0
    ), 2) AS lift_pct
FROM wk w
GROUP BY w.week_num, w.week_start
ORDER BY w.week_num;
