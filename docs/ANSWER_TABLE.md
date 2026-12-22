# The 12 Business Questions — Verified Answer Table & SQL Queries

**Definitions applied to every query:**
- **Night** = orders placed `00:00` to `04:00` IST (`hour_ist IN (0, 1, 2, 3)`). Everything else is **day** (`06:00–24:00` IST; zero delivered orders occur in `04:00–06:00` IST).
- **Since launch** = `created_at_ist >= '2026-09-28 00:00:00'` (`is_post_launch = 1`, Weeks 9–16, 56 nights).
- **Cleaned data:** Delivered orders only (`status = 'DELIVERED'`), deduplicated on `order_id` after city & UTC→IST normalization, test orders (`is_test = True` / `customer_id = 'C_TEST_QA'`) excluded. Refunds (`-R` suffix) are 100% linked to their parent delivered order (`refund_gmv` stored positive on `orders_delivered`).
- **Database:** Queries execute directly against `data_clean/zippto.db` (reproducible via `python scripts/03_build_db_and_analyze.py`).

---

## Summary Answer Table

| # | Question | Verified Answer | Notes |
| :---: | :--- | :--- | :--- |
| **Q1** | Delivered orders after cleaning (all 16 weeks) | **316,981** | 143,255 pre-launch + 173,726 post-launch |
| **Q2** | Net GMV (GMV − refunds) by city since launch, ranked | **1. Bengaluru: ₹32,123,771.74**<br>**2. Mumbai: ₹29,164,027.49**<br>**3. Gurugram: ₹17,017,372.66**<br>**4. Hyderabad: ₹16,815,852.52** | Total net GMV: ₹95,121,024.41 (Gross: ₹97,003,805.44; Refunds: ₹1,882,781.03) |
| **Q3** | Share of orders since launch that are night (%) | **16.89%** (`16.8904%`) | 29,343 night / 173,726 total delivered |
| **Q4** | Average order value (GMV) — night vs day since launch | **Night: ₹475.08**<br>**Day: ₹575.30** | Net GMV AOV: Night ₹462.16, Day ₹564.89 |
| **Q5** | On-time % (within promised min) — night vs day since launch | **Night: 80.31%**<br>**Day: 66.58%** | Promised = **15 min** night vs **10 min** day |
| **Q6** | Contribution margin / order — night vs day since launch | **Night: -₹21.52**<br>**Day: +₹97.17** | Exact `cost_sheet.json` formula incl. ₹2,300/store-night across all 896 store-nights (0 empty). Refund-margin adj.: Night -₹24.36, Day +₹94.88 |
| **Q7** | City with most negative CM per night order | **Hyderabad (-₹52.14 / order)** | Close #2: Gurugram (-₹50.65); Mumbai (-₹9.41); Bengaluru (-₹1.77) |
| **Q8** | Night repeat rate (≥2 night orders among night buyers) | **85.72%** | 7,687 repeat / 8,968 unique night customers |
| **Q9** | Refund rate (refunded GMV % of GMV) — night vs day | **Night: 2.72%**<br>**Day: 1.81%** | Order-level refund rate: Night 4.62% (1,357/29,343), Day 2.99% (4,320/144,383) |
| **Q10** | Duplicate order rows removed | **3,702** | 1,133 exact + 2,569 cross-format (city/UTC-IST). Breakdown: 3,685 non-test + 17 test |
| **Q11** | Raw rows with timestamps in UTC | **102,224** (`30.04%`) | 100% match `source_system = 'legacy_pos'` and trailing `'Z'` |
| **Q12** | Experiment: night orders / assigned user & % lift | **Free delivery: 0.7467** (15,754 / 21,098)<br>**Control: 0.6501** (13,589 / 20,902)<br>**Lift: +14.85%** | Pooled 8-wk lift (`p = 1.66e-10`). *Decayed to -0.03% by Week 8 (`p = 0.994`)* |

---

## Executable SQL Queries

### Q1 — Delivered orders after cleaning (all 16 weeks)
```sql
SELECT COUNT(*) AS delivered_orders_all_16w
FROM orders_delivered;
```
**Result:** `316,981`

### Q2 — Net GMV by city since launch, ranked
```sql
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
```
**Result:**
| rnk | city | orders | gross_gmv | refunded_gmv | net_gmv |
| :-: | :--- | ---: | ---: | ---: | ---: |
| 1 | Bengaluru | 58,749 | 32,768,928.70 | 645,156.96 | 32,123,771.74 |
| 2 | Mumbai | 53,326 | 29,750,190.00 | 586,162.51 | 29,164,027.49 |
| 3 | Gurugram | 31,009 | 17,351,666.92 | 334,294.26 | 17,017,372.66 |
| 4 | Hyderabad | 30,642 | 17,133,019.82 | 317,167.30 | 16,815,852.52 |

### Q3 — Share of orders since launch that are night (%)
```sql
SELECT
    SUM(CASE WHEN is_night = 1 THEN 1 ELSE 0 END) AS night_orders,
    COUNT(*) AS total_orders,
    ROUND(100.0 * SUM(CASE WHEN is_night = 1 THEN 1 ELSE 0 END) / COUNT(*), 4) AS night_share_pct
FROM orders_delivered
WHERE is_post_launch = 1;
```
**Result:** `29,343 / 173,726 = 16.8904%`

### Q4 — Average order value (GMV) of night and day orders since launch
```sql
SELECT
    CASE WHEN is_night = 1 THEN 'Night (00-04 IST)' ELSE 'Day (06-24 IST)' END AS segment,
    COUNT(*) AS orders,
    ROUND(AVG(gmv), 2) AS aov_gmv,
    ROUND(AVG(gmv - refund_gmv), 2) AS aov_net_gmv
FROM orders_delivered
WHERE is_post_launch = 1
GROUP BY is_night
ORDER BY is_night DESC;
```
**Result:** Night `₹475.08`, Day `₹575.30`

### Q5 — On-time % for night and day orders since launch
```sql
SELECT
    CASE WHEN is_night = 1 THEN 'Night (00-04 IST)' ELSE 'Day (06-24 IST)' END AS segment,
    COUNT(*) AS orders,
    SUM(on_time) AS on_time_orders,
    ROUND(100.0 * SUM(on_time) / COUNT(*), 2) AS on_time_pct
FROM orders_delivered
WHERE is_post_launch = 1
GROUP BY is_night
ORDER BY is_night DESC;
```
**Result:** Night `80.31%` (23,566 / 29,343; promised = 15 min), Day `66.58%` (96,136 / 144,383; promised = 10 min)

### Q6 — Contribution margin per order (night vs day since launch)
```sql
WITH fixed_store AS (
    SELECT COUNT(*) AS store_nights, SUM(fixed_cost_inr) AS total_night_store_cost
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
```
**Result:**
| segment | orders | net_rev | rider | pkg | night_store | **CM (exact)** | CM (22% ref adj) | CM (100% ref adj) |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Night | 29,343 | ₹113.71 | ₹58.00 | ₹7.00 | ₹70.23 | **-₹21.52** | -₹24.36 | -₹34.44 |
| Day | 144,383 | ₹138.99 | ₹34.81 | ₹7.00 | ₹0.00 | **+₹97.17** | +₹94.88 | +₹86.76 |

### Q7 — City with most negative CM per night order
```sql
WITH city_fixed AS (
    SELECT city, COUNT(*) AS store_nights, SUM(fixed_cost_inr) AS fixed_cost
    FROM store_nights
    GROUP BY city
),
city_ord AS (
    SELECT
        city, COUNT(*) AS night_orders,
        SUM(0.22 * (gmv - discount) + delivery_fee) AS net_revenue,
        SUM(rider_cost_per_order) AS rider_cost,
        SUM(packaging_cost) AS pkg_cost,
        SUM(0.22 * refund_gmv) AS ref_margin_hit
    FROM orders_delivered
    WHERE is_post_launch = 1 AND is_night = 1
    GROUP BY city
)
SELECT
    o.city, o.night_orders, cf.store_nights,
    ROUND((o.net_revenue - o.rider_cost - o.pkg_cost - cf.fixed_cost) / o.night_orders, 2) AS cm_per_night_order,
    ROUND((o.net_revenue - o.ref_margin_hit - o.rider_cost - o.pkg_cost - cf.fixed_cost) / o.night_orders, 2) AS cm_refund_margin_adj,
    ROUND((o.net_revenue - o.rider_cost - o.pkg_cost) / o.night_orders, 2) AS cm_before_store_cost
FROM city_ord o
JOIN city_fixed cf ON o.city = cf.city
ORDER BY cm_per_night_order ASC;
```
**Result:** **Hyderabad (`-₹52.14`)**, Gurugram (`-₹50.65`), Mumbai (`-₹9.41`), Bengaluru (`-₹1.77`)

### Q8 — Night repeat rate (≥2 night orders since launch)
```sql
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
```
**Result:** `7,687 / 8,968 = 85.72%`

### Q9 — Refund rate (refunded GMV % of GMV)
```sql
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
```
**Result:** Night `2.72%` of GMV (`4.62%` of orders), Day `1.81%` of GMV (`2.99%` of orders)

### Q10 — Duplicate order rows removed
```sql
SELECT
    COUNT(*) AS total_raw_rows,
    COUNT(DISTINCT order_id) AS distinct_order_ids,
    COUNT(*) - COUNT(DISTINCT order_id) AS duplicate_rows_removed_total,
    SUM(CASE WHEN is_test = 0 THEN 1 ELSE 0 END)
      - COUNT(DISTINCT CASE WHEN is_test = 0 THEN order_id END) AS duplicate_rows_non_test
FROM orders_raw;
```
**Result:** `3,702` total duplicate rows removed (`3,685` non-test + `17` test; of which `1,133` were exact raw duplicates and `2,569` differed in city spelling and/or UTC-vs-IST format)

### Q11 — Raw rows with timestamps in UTC
```sql
SELECT
    COUNT(*) AS total_raw_rows,
    SUM(CASE WHEN source_system = 'legacy_pos' AND created_at LIKE '%Z' THEN 1 ELSE 0 END) AS raw_rows_in_utc,
    ROUND(100.0 * SUM(CASE WHEN created_at LIKE '%Z' THEN 1 ELSE 0 END) / COUNT(*), 2) AS pct_utc
FROM orders_raw;
```
**Result:** `102,224` (`30.04%` of `340,249` raw rows)

### Q12 — Experiment: night orders per assigned user & % lift
```sql
WITH grp_users AS (
    SELECT experiment_group, COUNT(*) AS assigned_users
    FROM experiment_assignment
    GROUP BY experiment_group
),
grp_orders AS (
    SELECT e.experiment_group, COUNT(o.order_id) AS night_orders
    FROM experiment_assignment e
    LEFT JOIN orders_delivered o
        ON e.customer_id = o.customer_id
       AND o.is_post_launch = 1
       AND o.is_night = 1
    GROUP BY e.experiment_group
),
rates AS (
    SELECT u.experiment_group, u.assigned_users, o.night_orders,
           1.0 * o.night_orders / u.assigned_users AS orders_per_user
    FROM grp_users u
    JOIN grp_orders o ON u.experiment_group = o.experiment_group
)
SELECT
    experiment_group, assigned_users, night_orders,
    ROUND(orders_per_user, 4) AS night_orders_per_user,
    ROUND(100.0 * (
        orders_per_user / (SELECT orders_per_user FROM rates WHERE experiment_group = 'control') - 1.0
    ), 2) AS lift_vs_control_pct
FROM rates
ORDER BY experiment_group DESC;
```
**Result:** `free_delivery = 0.7467` (15,754 / 21,098), `control = 0.6501` (13,589 / 20,902), **Lift = `+14.85%`**
