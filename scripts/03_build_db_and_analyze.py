import json
import sqlite3
from pathlib import Path
import numpy as np
import pandas as pd

ROOT = Path(".")
RAW = ROOT / "data_raw"
CLEAN = ROOT / "data_clean"
CLEAN.mkdir(exist_ok=True)
OUT = ROOT / "outputs"
OUT.mkdir(exist_ok=True)

# -----------------------------------------------------------------------------
# 1. LOAD RAW DATA & COST SHEET
# -----------------------------------------------------------------------------
orders_raw = pd.read_csv(
    RAW / "orders.csv",
    dtype={"order_id": str, "customer_id": str, "store_id": str, "rider_id": str},
)
customers = pd.read_csv(RAW / "customers.csv", dtype=str)
stores = pd.read_csv(RAW / "stores.csv", dtype={"store_id": str, "city": str, "night_enabled": bool})
riders = pd.read_csv(RAW / "riders.csv", dtype=str)
exp = pd.read_csv(RAW / "experiment_assignment.csv", dtype=str)
cost_rider = pd.read_csv(RAW / "cost_rider_by_hour.csv")
with open(RAW / "cost_sheet.json", "r", encoding="utf-8") as f:
    cost_sheet = json.load(f)

GM_RATE = float(cost_sheet["gross_margin_on_goods"])
PKG_COST = float(cost_sheet["packaging_cost_per_order"])
NIGHT_STORE_COST = float(cost_sheet["night_store_cost_per_store_per_night_inr"])
LAUNCH_TS = pd.Timestamp("2026-09-28 00:00:00")

# -----------------------------------------------------------------------------
# 2. CLEAN & NORMALIZE ORDERS
# -----------------------------------------------------------------------------
df = orders_raw.copy()

# Normalize city spellings + trim whitespace
city_map = {
    "bengaluru": "Bengaluru", "bangalore": "Bengaluru", "blr": "Bengaluru",
    "mumbai": "Mumbai", "bombay": "Mumbai",
    "gurugram": "Gurugram", "gurgaon": "Gurugram",
    "hyderabad": "Hyderabad", "hyd": "Hyderabad",
}
raw_city_counts = df["city"].value_counts().to_dict()
df["city_raw"] = df["city"]
df["city"] = df["city"].str.strip().str.lower().map(city_map)
assert df["city"].isna().sum() == 0, "Unmapped city found!"

# Identify UTC rows (source_system == 'legacy_pos' and trailing 'Z')
df["is_utc_raw"] = df["created_at"].str.endswith("Z")
assert (df["is_utc_raw"] == (df["source_system"] == "legacy_pos")).all(), "UTC/source_system mismatch!"

# Parse timestamps into IST (naive Asia/Kolkata)
ts_ist = pd.Series(pd.NaT, index=df.index, dtype="datetime64[ns]")
app_m = df["source_system"] == "app"
pos_m = df["source_system"] == "legacy_pos"
ts_ist.loc[app_m] = pd.to_datetime(df.loc[app_m, "created_at"], format="%Y-%m-%d %H:%M:%S")
ts_ist.loc[pos_m] = (
    pd.to_datetime(df.loc[pos_m, "created_at"], format="%Y-%m-%dT%H:%M:%SZ", utc=True)
    .dt.tz_convert("Asia/Kolkata")
    .dt.tz_localize(None)
)
df["created_at_ist"] = ts_ist
assert df["created_at_ist"].isna().sum() == 0

# Track audit counts step-by-step
n_raw = len(df)
n_utc_raw = int(df["is_utc_raw"].sum())
n_exact_dups = int(orders_raw.duplicated().sum())
n_city_variants_fixed = int((df["city_raw"] != df["city"]).sum())

# Deduplicate on order_id (prefer 'app' row if both exist for deterministic ordering)
df["src_rank"] = np.where(df["source_system"] == "app", 0, 1)
df_sorted = df.sort_values(["order_id", "src_rank"]).reset_index(drop=True)
n_dups_removed_all = int(df_sorted.duplicated(subset=["order_id"]).sum())
n_dups_removed_test = int(df_sorted.loc[df_sorted.duplicated(subset=["order_id"]), "is_test"].sum())
n_dups_removed_nontest = n_dups_removed_all - n_dups_removed_test

dedup_status_counts = df_sorted.loc[df_sorted.duplicated(subset=["order_id"]), "status"].value_counts().to_dict()

df_dedup = df_sorted.drop_duplicates(subset=["order_id"], keep="first").copy()
n_after_dedup = len(df_dedup)

# Remove test orders (is_test == True, identically customer_id == 'C_TEST_QA')
n_test_removed_after_dedup = int(df_dedup["is_test"].sum())
n_test_raw = int(df["is_test"].sum())
df_clean_all = df_dedup[~df_dedup["is_test"]].copy()
n_after_test = len(df_clean_all)

# Split statuses
deliv = df_clean_all[df_clean_all["status"] == "DELIVERED"].copy()
refunds = df_clean_all[df_clean_all["status"] == "REFUNDED"].copy()
cancelled = df_clean_all[df_clean_all["status"] == "CANCELLED"].copy()

# Link refunds to parent delivered orders
refunds["parent_order_id"] = refunds["order_id"].str.replace(r"-R$", "", regex=True)
assert refunds["parent_order_id"].isin(deliv["order_id"]).all(), "Orphan refund!"
assert refunds["parent_order_id"].duplicated().sum() == 0, "Multiple refunds per order!"

refund_map = refunds[["parent_order_id", "gmv", "created_at_ist"]].rename(
    columns={
        "parent_order_id": "order_id",
        "gmv": "refund_gmv_neg",
        "created_at_ist": "refund_at_ist",
    }
)
deliv = deliv.merge(refund_map, on="order_id", how="left")
deliv["refund_gmv"] = (-deliv["refund_gmv_neg"].fillna(0.0)).round(2)
deliv["has_refund"] = deliv["refund_gmv"] > 0
deliv["net_gmv"] = deliv["gmv"] - deliv["refund_gmv"]

# Enrich time features, day/night, post-launch, week index
deliv["order_date"] = deliv["created_at_ist"].dt.strftime("%Y-%m-%d")
deliv["hour_ist"] = deliv["created_at_ist"].dt.hour.astype(int)
deliv["is_night"] = deliv["hour_ist"].isin([0, 1, 2, 3]).astype(int)
deliv["is_post_launch"] = (deliv["created_at_ist"] >= LAUNCH_TS).astype(int)
deliv["day_of_week"] = deliv["created_at_ist"].dt.day_name()
deliv["dow_num"] = deliv["created_at_ist"].dt.dayofweek.astype(int)
deliv["week_num"] = ((deliv["created_at_ist"] - pd.Timestamp("2026-08-03")).dt.days // 7 + 1).astype(int)
deliv["week_start"] = (
    pd.Timestamp("2026-08-03") + pd.to_timedelta((deliv["week_num"] - 1) * 7, unit="D")
).dt.strftime("%Y-%m-%d")

# Hour band
def hour_band(h):
    if 0 <= h <= 3:
        return "Night (00-04)"
    elif 6 <= h <= 11:
        return "Morning (06-12)"
    elif 12 <= h <= 16:
        return "Afternoon (12-17)"
    elif 17 <= h <= 21:
        return "Evening (17-22)"
    else:
        return "Late Evening (22-24)"

deliv["hour_band"] = deliv["hour_ist"].apply(hour_band)
deliv["on_time"] = (deliv["delivered_minutes"] <= deliv["promised_minutes"]).astype(int)

# Join dimensions
deliv = deliv.merge(stores[["store_id", "night_enabled"]], on="store_id", how="left")
deliv = deliv.merge(exp[["customer_id", "experiment_group"]], on="customer_id", how="left")
deliv = deliv.merge(customers[["customer_id", "signup_date"]], on="customer_id", how="left")
deliv = deliv.merge(cost_rider, left_on="hour_ist", right_on="hour", how="left").drop(columns=["hour"])

# Unit economics columns (cost_sheet.json exact formula)
deliv["gross_margin_goods"] = GM_RATE * (deliv["gmv"] - deliv["discount"])
deliv["net_revenue"] = deliv["gross_margin_goods"] + deliv["delivery_fee"]
deliv["packaging_cost"] = PKG_COST

# Build full store-night calendar (16 night-enabled stores x 56 nights post-launch)
night_stores = stores.loc[stores["night_enabled"], "store_id"].tolist()
night_dates = pd.date_range("2026-09-28", "2026-11-22", freq="D").strftime("%Y-%m-%d").tolist()
store_nights = pd.MultiIndex.from_product([night_stores, night_dates], names=["store_id", "order_date"]).to_frame(index=False)
store_nights = store_nights.merge(stores[["store_id", "city"]], on="store_id", how="left")
store_nights["fixed_cost_inr"] = NIGHT_STORE_COST
sn_orders = (
    deliv[(deliv["is_post_launch"] == 1) & (deliv["is_night"] == 1)]
    .groupby(["store_id", "order_date"], as_index=False)
    .size()
    .rename(columns={"size": "night_orders"})
)
store_nights = store_nights.merge(sn_orders, on=["store_id", "order_date"], how="left")
store_nights["night_orders"] = store_nights["night_orders"].fillna(0).astype(int)
store_nights["cost_per_order"] = np.where(
    store_nights["night_orders"] > 0,
    store_nights["fixed_cost_inr"] / store_nights["night_orders"],
    0.0,
)

# Attach allocated night store cost per order (only on post-launch night orders)
deliv = deliv.merge(
    store_nights[["store_id", "order_date", "cost_per_order"]].rename(columns={"cost_per_order": "night_store_cost_alloc"}),
    on=["store_id", "order_date"],
    how="left",
)
deliv["night_store_cost"] = np.where(
    (deliv["is_post_launch"] == 1) & (deliv["is_night"] == 1),
    deliv["night_store_cost_alloc"].fillna(0.0),
    0.0,
)
deliv.drop(columns=["night_store_cost_alloc"], inplace=True)

# Contribution margin (Primary: exact cost_sheet.json wording)
deliv["contribution_margin"] = (
    deliv["net_revenue"] - deliv["rider_cost_per_order"] - deliv["packaging_cost"] - deliv["night_store_cost"]
)
# Sensitivity 1: Deduct GM% on refunded GMV (lost margin on refunded goods)
deliv["cm_adj_refund_margin"] = deliv["contribution_margin"] - (GM_RATE * deliv["refund_gmv"])
# Sensitivity 2: Deduct 100% of refunded GMV (assuming unsalvageable goods)
deliv["cm_adj_full_refund"] = deliv["contribution_margin"] - deliv["refund_gmv"]

# Save cleaned CSVs (for dashboard & reproducibility)
keep_cols = [
    "order_id", "customer_id", "store_id", "rider_id", "city",
    "created_at_ist", "order_date", "week_num", "week_start", "day_of_week", "dow_num",
    "hour_ist", "hour_band", "is_night", "is_post_launch", "source_system",
    "gmv", "discount", "delivery_fee", "promo_code", "promised_minutes", "delivered_minutes", "on_time",
    "refund_gmv", "has_refund", "net_gmv", "refund_at_ist",
    "night_enabled", "experiment_group", "signup_date",
    "gross_margin_goods", "net_revenue", "rider_cost_per_order", "packaging_cost", "night_store_cost",
    "contribution_margin", "cm_adj_refund_margin", "cm_adj_full_refund",
]
deliv_out = deliv[keep_cols].copy()
deliv_out["created_at_ist"] = deliv_out["created_at_ist"].dt.strftime("%Y-%m-%d %H:%M:%S")
deliv_out["refund_at_ist"] = deliv_out["refund_at_ist"].dt.strftime("%Y-%m-%d %H:%M:%S")
deliv_out["promo_code"] = deliv_out["promo_code"].fillna("NONE")

deliv_out.to_csv(CLEAN / "orders_delivered_clean.csv", index=False)
store_nights.to_csv(CLEAN / "store_nights.csv", index=False)
cancelled_out = cancelled[["order_id", "customer_id", "store_id", "rider_id", "city", "created_at_ist", "source_system", "gmv", "discount", "delivery_fee", "promo_code"]].copy()
cancelled_out["created_at_ist"] = cancelled_out["created_at_ist"].dt.strftime("%Y-%m-%d %H:%M:%S")
cancelled_out.to_csv(CLEAN / "orders_cancelled_clean.csv", index=False)

# -----------------------------------------------------------------------------
# 3. BUILD SQLITE DATABASE FOR VERIFIABLE SQL ANSWERS
# -----------------------------------------------------------------------------
db_path = CLEAN / "zippto.db"
if db_path.exists():
    db_path.unlink()
conn = sqlite3.connect(db_path)

# Raw orders (minimal subset + all cols for Q10, Q11)
orders_raw.to_sql("orders_raw", conn, index=False)
# Cleaned tables
deliv_out.to_sql("orders_delivered", conn, index=False)
refunds_sql = refunds[["order_id", "parent_order_id", "customer_id", "store_id", "city", "created_at_ist", "gmv", "source_system"]].copy()
refunds_sql["created_at_ist"] = refunds_sql["created_at_ist"].dt.strftime("%Y-%m-%d %H:%M:%S")
refunds_sql.to_sql("orders_refunded", conn, index=False)
cancelled_out.to_sql("orders_cancelled", conn, index=False)
customers.to_sql("customers", conn, index=False)
stores.to_sql("stores", conn, index=False)
riders.to_sql("riders", conn, index=False)
exp.to_sql("experiment_assignment", conn, index=False)
cost_rider.to_sql("cost_rider_by_hour", conn, index=False)
store_nights.to_sql("store_nights", conn, index=False)

# Create useful indexes
for idx_sql in [
    "CREATE INDEX idx_od_post_night ON orders_delivered(is_post_launch, is_night)",
    "CREATE INDEX idx_od_city ON orders_delivered(city)",
    "CREATE INDEX idx_od_cust ON orders_delivered(customer_id)",
    "CREATE INDEX idx_raw_oid ON orders_raw(order_id)",
]:
    conn.execute(idx_sql)
conn.commit()

# -----------------------------------------------------------------------------
# 4. EXECUTE ALL 12 BUSINESS QUESTIONS IN SQL
# -----------------------------------------------------------------------------
queries = {
    "Q1": """
        SELECT COUNT(*) AS delivered_orders_all_16w
        FROM orders_delivered;
    """,
    "Q2": """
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
    """,
    "Q3": """
        SELECT
            SUM(CASE WHEN is_night = 1 THEN 1 ELSE 0 END) AS night_orders,
            COUNT(*) AS total_orders,
            ROUND(100.0 * SUM(CASE WHEN is_night = 1 THEN 1 ELSE 0 END) / COUNT(*), 4) AS night_share_pct
        FROM orders_delivered
        WHERE is_post_launch = 1;
    """,
    "Q4": """
        SELECT
            CASE WHEN is_night = 1 THEN 'Night (00-04 IST)' ELSE 'Day (06-24 IST)' END AS segment,
            COUNT(*) AS orders,
            ROUND(AVG(gmv), 2) AS aov_gmv,
            ROUND(AVG(gmv - refund_gmv), 2) AS aov_net_gmv
        FROM orders_delivered
        WHERE is_post_launch = 1
        GROUP BY is_night
        ORDER BY is_night DESC;
    """,
    "Q5": """
        SELECT
            CASE WHEN is_night = 1 THEN 'Night (00-04 IST)' ELSE 'Day (06-24 IST)' END AS segment,
            COUNT(*) AS orders,
            SUM(on_time) AS on_time_orders,
            ROUND(100.0 * SUM(on_time) / COUNT(*), 2) AS on_time_pct
        FROM orders_delivered
        WHERE is_post_launch = 1
        GROUP BY is_night
        ORDER BY is_night DESC;
    """,
    "Q6": """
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
    """,
    "Q7": """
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
    """,
    "Q8": """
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
    """,
    "Q9": """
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
    """,
    "Q10": """
        SELECT
            COUNT(*) AS total_raw_rows,
            COUNT(DISTINCT order_id) AS distinct_order_ids,
            COUNT(*) - COUNT(DISTINCT order_id) AS duplicate_rows_removed_total,
            SUM(CASE WHEN is_test = 0 THEN 1 ELSE 0 END) - COUNT(DISTINCT CASE WHEN is_test = 0 THEN order_id END) AS duplicate_rows_non_test
        FROM orders_raw;
    """,
    "Q11": """
        SELECT
            COUNT(*) AS total_raw_rows,
            SUM(CASE WHEN source_system = 'legacy_pos' AND created_at LIKE '%Z' THEN 1 ELSE 0 END) AS raw_rows_in_utc,
            ROUND(100.0 * SUM(CASE WHEN created_at LIKE '%Z' THEN 1 ELSE 0 END) / COUNT(*), 2) AS pct_utc
        FROM orders_raw;
    """,
    "Q12": """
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
    """,
}

print("=" * 80)
print("THE 12 BUSINESS QUESTIONS (VERIFIED SQL RESULTS)")
print("=" * 80)
q_results = {}
for k, sql in queries.items():
    res = pd.read_sql_query(sql, conn)
    q_results[k] = res.to_dict(orient="records")
    print(f"\n--- {k} ---")
    print(res.to_string(index=False))

# Also verify M1 Data Quality Summary
dq_summary = {
    "raw_rows": n_raw,
    "exact_duplicate_rows_all_cols": n_exact_dups,
    "duplicate_order_id_rows_removed_total": n_dups_removed_all,
    "duplicate_order_id_rows_removed_non_test": n_dups_removed_nontest,
    "duplicate_order_id_rows_removed_test": n_dups_removed_test,
    "duplicate_status_breakdown": dedup_status_counts,
    "rows_after_dedup": n_after_dedup,
    "test_rows_raw": n_test_raw,
    "test_rows_removed_after_dedup": n_test_removed_after_dedup,
    "rows_after_test_removal": n_after_test,
    "utc_raw_rows": n_utc_raw,
    "city_variant_raw_rows_fixed": n_city_variants_fixed,
    "city_raw_distinct_values": len(raw_city_counts),
    "city_raw_counts": raw_city_counts,
    "delivered_orders_clean_16w": int(len(deliv)),
    "refund_rows_clean": int(len(refunds)),
    "cancelled_rows_clean": int(len(cancelled)),
    "night_store_nights_total": int(len(store_nights)),
    "night_store_nights_zero_orders": int((store_nights["night_orders"] == 0).sum()),
    "total_night_store_cost_inr": float(store_nights["fixed_cost_inr"].sum()),
}

# Check UTC flip impact on clean delivered orders
leg = df_clean_all[(df_clean_all["status"] == "DELIVERED") & (df_clean_all["source_system"] == "legacy_pos")].copy()
leg_raw_hr = pd.to_datetime(leg["created_at"].str.replace("Z", "", regex=False).str.replace("T", " ", regex=False)).dt.hour
dq_summary["legacy_pos_delivered_total"] = int(len(leg))
dq_summary["utc_night_misclassified_as_day_if_unfixed"] = int(leg["created_at_ist"].dt.hour.isin([0,1,2,3]).sum())
dq_summary["utc_day_misclassified_as_night_if_unfixed"] = int(leg_raw_hr.isin([0,1,2,3]).sum())

# Refund lag impact
pl_ref = deliv[(deliv["is_post_launch"] == 1) & (deliv["has_refund"])].copy()
ref_hr = pd.to_datetime(pl_ref["refund_at_ist"]).dt.hour
dq_summary["refunds_night_ord_stamped_in_day"] = int(((pl_ref["is_night"] == 1) & (~ref_hr.isin([0,1,2,3]))).sum())
dq_summary["refunds_day_ord_stamped_in_night"] = int(((pl_ref["is_night"] == 0) & (ref_hr.isin([0,1,2,3]))).sum())

print("\n" + "=" * 80)
print("DATA QUALITY AUDIT SUMMARY")
print("=" * 80)
print(json.dumps(dq_summary, indent=2))

# -----------------------------------------------------------------------------
# 5. UNIT ECONOMICS BY HOUR BAND, CITY, AND EXACT HOUR (M2)
# -----------------------------------------------------------------------------
pl = deliv[deliv["is_post_launch"] == 1].copy()

print("\n" + "=" * 80)
print("UNIT ECONOMICS BY HOUR BAND (POST-LAUNCH)")
print("=" * 80)
hb_order = ["Night (00-04)", "Morning (06-12)", "Afternoon (12-17)", "Evening (17-22)", "Late Evening (22-24)"]
hb = pl.groupby("hour_band").agg(
    orders=("order_id", "count"),
    aov=("gmv", "mean"),
    avg_discount=("discount", "mean"),
    avg_delivery_fee=("delivery_fee", "mean"),
    avg_net_rev=("net_revenue", "mean"),
    avg_rider=("rider_cost_per_order", "mean"),
    avg_pkg=("packaging_cost", "mean"),
    avg_store=("night_store_cost", "mean"),
    avg_cm=("contribution_margin", "mean"),
    total_cm=("contribution_margin", "sum"),
    avg_cm_ref_adj=("cm_adj_refund_margin", "mean"),
    on_time_pct=("on_time", lambda s: 100 * s.mean()),
    refund_gmv_pct=("refund_gmv", lambda s: 100 * s.sum() / pl.loc[s.index, "gmv"].sum()),
).reindex(hb_order)
print(hb.round(2).to_string())

print("\n" + "=" * 80)
print("UNIT ECONOMICS BY CITY x NIGHT/DAY (POST-LAUNCH)")
print("=" * 80)
cn = pl.groupby(["city", "is_night"]).agg(
    orders=("order_id", "count"),
    gmv=("gmv", "sum"),
    net_gmv=("net_gmv", "sum"),
    aov=("gmv", "mean"),
    avg_discount=("discount", "mean"),
    avg_delivery_fee=("delivery_fee", "mean"),
    avg_net_rev=("net_revenue", "mean"),
    avg_rider=("rider_cost_per_order", "mean"),
    avg_pkg=("packaging_cost", "mean"),
    avg_store=("night_store_cost", "mean"),
    avg_cm=("contribution_margin", "mean"),
    total_cm=("contribution_margin", "sum"),
    avg_cm_ref_adj=("cm_adj_refund_margin", "mean"),
    total_cm_ref_adj=("cm_adj_refund_margin", "sum"),
    on_time_pct=("on_time", lambda s: 100 * s.mean()),
    refund_gmv_pct=("refund_gmv", lambda s: 100 * s.sum() / pl.loc[s.index, "gmv"].sum()),
).reset_index()
print(cn.round(2).to_string(index=False))

print("\n" + "=" * 80)
print("UNIT ECONOMICS BY CITY x EXACT NIGHT HOUR (0, 1, 2, 3)")
print("=" * 80)
nh = pl[pl["is_night"] == 1].groupby("hour_ist").agg(
    orders=("order_id", "count"),
    aov=("gmv", "mean"),
    avg_net_rev=("net_revenue", "mean"),
    avg_rider=("rider_cost_per_order", "mean"),
    avg_pkg=("packaging_cost", "mean"),
    avg_store=("night_store_cost", "mean"),
    avg_cm=("contribution_margin", "mean"),
    total_cm=("contribution_margin", "sum"),
    on_time_pct=("on_time", lambda s: 100 * s.mean()),
)
print(nh.round(2).to_string())

print("\n" + "=" * 80)
print("BREAKEVEN ANALYSIS (NIGHT ORDERS)")
print("=" * 80)
n_only = pl[pl["is_night"] == 1]
be_rows = []
for city in ["All Cities", "Bengaluru", "Mumbai", "Gurugram", "Hyderabad"]:
    sub = n_only if city == "All Cities" else n_only[n_only["city"] == city]
    n_stores = 16 if city == "All Cities" else 4
    n_sn = n_stores * 56
    orders_per_sn = len(sub) / n_sn
    avg_aov = sub["gmv"].mean()
    avg_disc = sub["discount"].mean()
    avg_fee = sub["delivery_fee"].mean()
    avg_var_cm = (sub["net_revenue"] - sub["rider_cost_per_order"] - sub["packaging_cost"]).mean()
    total_fixed = n_sn * NIGHT_STORE_COST
    total_cm = sub["contribution_margin"].sum()
    be_orders_per_sn = NIGHT_STORE_COST / avg_var_cm if avg_var_cm > 0 else np.inf
    be_aov = (sub["rider_cost_per_order"].mean() + PKG_COST + sub["night_store_cost"].mean() - avg_fee) / GM_RATE + avg_disc
    be_rows.append({
        "city": city,
        "night_orders": len(sub),
        "orders_per_store_night": round(orders_per_sn, 2),
        "avg_aov": round(avg_aov, 2),
        "avg_fee": round(avg_fee, 2),
        "avg_disc": round(avg_disc, 2),
        "var_cm_before_store": round(avg_var_cm, 2),
        "cm_per_order": round(total_cm / len(sub), 2),
        "total_cm_8w": round(total_cm, 2),
        "breakeven_orders_per_sn": round(be_orders_per_sn, 1),
        "breakeven_aov_at_curr_vol": round(be_aov, 2),
    })
be_df = pd.DataFrame(be_rows)
print(be_df.to_string(index=False))

# Check unit economics by experiment group at night!
print("\n" + "=" * 80)
print("NIGHT UNIT ECONOMICS BY EXPERIMENT GROUP")
print("=" * 80)
n_exp = n_only.groupby("experiment_group").agg(
    orders=("order_id", "count"),
    aov=("gmv", "mean"),
    avg_disc=("discount", "mean"),
    avg_fee=("delivery_fee", "mean"),
    avg_net_rev=("net_revenue", "mean"),
    avg_rider=("rider_cost_per_order", "mean"),
    avg_pkg=("packaging_cost", "mean"),
    avg_store=("night_store_cost", "mean"),
    avg_cm=("contribution_margin", "mean"),
    var_cm_before_store=("order_id", lambda s: (n_only.loc[s.index, "net_revenue"] - n_only.loc[s.index, "rider_cost_per_order"] - n_only.loc[s.index, "packaging_cost"]).mean()),
    total_cm=("contribution_margin", "sum"),
    night15_pct=("promo_code", lambda s: 100 * (s == "NIGHT15").mean()),
)
print(n_exp.round(2).to_string())

# Save JSON outputs
with open(OUT / "sql_answers.json", "w", encoding="utf-8") as f:
    json.dump({"queries": queries, "results": q_results}, f, indent=2)
with open(OUT / "dq_summary.json", "w", encoding="utf-8") as f:
    json.dump(dq_summary, f, indent=2)
hb.reset_index().to_csv(OUT / "ue_hour_band.csv", index=False)
cn.to_csv(OUT / "ue_city_night.csv", index=False)
be_df.to_csv(OUT / "breakeven.csv", index=False)

conn.close()
print("\nSaved zippto.db, orders_delivered_clean.csv, store_nights.csv, and summary JSON/CSVs.")
