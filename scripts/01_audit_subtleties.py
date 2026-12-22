import pandas as pd
import numpy as np
from pathlib import Path

DATA = Path("data_raw")
orders = pd.read_csv(DATA / "orders.csv", dtype={"order_id": str, "customer_id": str, "store_id": str, "rider_id": str})
customers = pd.read_csv(DATA / "customers.csv", dtype=str)
stores = pd.read_csv(DATA / "stores.csv")
riders = pd.read_csv(DATA / "riders.csv")
exp = pd.read_csv(DATA / "experiment_assignment.csv", dtype=str)

print("=== 1. EXACT CITY VALUES (repr) ===")
for c, n in orders["city"].value_counts(dropna=False).items():
    print(f"  {c!r}: {n}")

print("\n=== 2. CHECK ORDER CITY VS STORE CITY VS RIDER CITY VS CUSTOMER CITY ===")
m = orders.merge(stores, on="store_id", suffixes=("", "_store")).merge(riders, on="rider_id", suffixes=("", "_rider")).merge(customers, on="customer_id", how="left", suffixes=("", "_cust"))
city_map = {
    "bengaluru": "Bengaluru", "bangalore": "Bengaluru", "blr": "Bengaluru",
    "mumbai": "Mumbai", "bombay": "Mumbai",
    "gurugram": "Gurugram", "gurgaon": "Gurugram",
    "hyderabad": "Hyderabad", "hyd": "Hyderabad",
}
m["city_norm"] = m["city"].str.strip().str.lower().map(city_map)
print("Unmapped city values:", m["city_norm"].isna().sum())
print("city_norm != city_store:", (m["city_norm"] != m["city_store"]).sum())
print("city_norm != city_rider:", (m["city_norm"] != m["city_rider"]).sum())
print("city_norm != city_cust (non-test):", (m.loc[~m["is_test"], "city_norm"] != m.loc[~m["is_test"], "city_cust"]).sum())
print("city_store != city_rider:", (m["city_store"] != m["city_rider"]).sum())
print("city_store != city_cust (non-test):", (m.loc[~m["is_test"], "city_store"] != m.loc[~m["is_test"], "city_cust"]).sum())

print("\n=== 3. INSPECT DUPLICATE order_id PAIRS ===")
dup_ids = orders[orders.duplicated(subset=["order_id"], keep=False)].sort_values(["order_id"])
print("Total rows involved in duplicate order_id:", len(dup_ids))
print("Unique duplicate order_ids:", dup_ids["order_id"].nunique())
print("Counts per order_id:", dup_ids.groupby("order_id").size().value_counts().to_dict())

# Compare which columns differ across duplicate order_id pairs
diffs = {}
for col in orders.columns:
    if col == "order_id":
        continue
    n_diff = (dup_ids.groupby("order_id")[col].nunique(dropna=False) > 1).sum()
    if n_diff > 0:
        diffs[col] = n_diff
print("Columns that differ among duplicate order_ids:", diffs)

# Show sample non-exact duplicates
non_exact_mask = ~dup_ids.duplicated(keep=False)
# Better: find order_ids where at least one column differs
any_diff = dup_ids.groupby("order_id").apply(lambda g: g.drop_duplicates().shape[0] > 1, include_groups=False)
diff_oids = any_diff[any_diff].index
print(f"Unique order_ids with differing cols: {len(diff_oids)}")
print("Sample differing duplicate pairs:")
print(dup_ids[dup_ids["order_id"].isin(diff_oids[:8])].to_string())

# Check if duplicates include test rows
print("\nDuplicate order_ids where is_test=True:", dup_ids["is_test"].sum(), "unique oids:", dup_ids.loc[dup_ids["is_test"], "order_id"].nunique())
print("Duplicate order_ids by status:\n", dup_ids.drop_duplicates(subset=["order_id"])["status"].value_counts())

print("\n=== 4. INSPECT REFUNDED ROWS ===")
ref = orders[orders["status"] == "REFUNDED"]
print("Refunded rows:", len(ref))
print("Sample refunded rows:")
print(ref.head(10).to_string())
print("Refunded order_id prefixes/patterns:")
print(ref["order_id"].str[0].value_counts())
print("All order_id prefixes:")
print(orders["order_id"].str[0].value_counts())
print("Check refunded order_id length:")
print(ref["order_id"].str.len().value_counts())
print("All order_id length:")
print(orders["order_id"].str.len().value_counts())
print("Delivered order_id range:", orders.loc[orders["status"]=="DELIVERED", "order_id"].min(), "to", orders.loc[orders["status"]=="DELIVERED", "order_id"].max())
print("Refunded order_id range:", ref["order_id"].min(), "to", ref["order_id"].max())
print("Cancelled order_id range:", orders.loc[orders["status"]=="CANCELLED", "order_id"].min(), "to", orders.loc[orders["status"]=="CANCELLED", "order_id"].max())
print("Overlap between DELIVERED order_ids and REFUNDED order_ids:", len(set(orders.loc[orders["status"]=="DELIVERED","order_id"]) & set(ref["order_id"])))
# Check if stripping prefix/suffix matches
print("Refunded GMV summary:", ref["gmv"].describe().to_dict())
print("Refunded discount > 0:", (ref["discount"] > 0).sum())
print("Refunded delivery_fee value_counts:", ref["delivery_fee"].value_counts().to_dict())
print("Refunded delivered_minutes non-null:", ref["delivered_minutes"].notna().sum())
print("Refunded is_test:", ref["is_test"].sum())
print("Refunded promo_code:", ref["promo_code"].value_counts(dropna=False).to_dict())
print("Refunded source_system:", ref["source_system"].value_counts().to_dict())
print("Refunded customers also having DELIVERED orders:", ref["customer_id"].isin(orders.loc[orders["status"]=="DELIVERED","customer_id"]).mean())

print("\n=== 5. INSPECT TIMESTAMPS & TIMEZONE (UTC vs IST) ===")
has_z = orders["created_at"].str.endswith("Z")
has_t = orders["created_at"].str.contains("T")
print("created_at endswith 'Z':", has_z.sum())
print("created_at contains 'T':", has_t.sum())
print("crosstab(source_system, has_z):")
print(pd.crosstab(orders["source_system"], has_z, margins=True))
print("crosstab(is_test, has_z):")
print(pd.crosstab(orders["is_test"], has_z, margins=True))

# Check unique timestamp regex patterns
import re
patterns = orders["created_at"].str.replace(r"\d", "D", regex=True).value_counts()
print("Timestamp format patterns:\n", patterns)

# Convert legacy_pos UTC -> IST and compare hour distributions against app
ts_ist = pd.Series(pd.NaT, index=orders.index, dtype="datetime64[ns]")
app_mask = orders["source_system"] == "app"
pos_mask = orders["source_system"] == "legacy_pos"
ts_ist.loc[app_mask] = pd.to_datetime(orders.loc[app_mask, "created_at"], format="%Y-%m-%d %H:%M:%S")
ts_ist.loc[pos_mask] = pd.to_datetime(orders.loc[pos_mask, "created_at"], format="%Y-%m-%dT%H:%M:%SZ", utc=True).dt.tz_convert("Asia/Kolkata").dt.tz_localize(None)

orders["ts_ist"] = ts_ist
orders["hour_ist"] = ts_ist.dt.hour
orders["date_ist"] = ts_ist.dt.date
orders["is_post_launch"] = orders["ts_ist"] >= pd.Timestamp("2026-09-28 00:00:00")
orders["is_night"] = orders["hour_ist"].isin([0, 1, 2, 3])

print("\nCompare hour_ist distribution (% of rows) between app and legacy_pos (post-launch):")
pl = orders[orders["is_post_launch"]]
ct = pd.crosstab(pl["hour_ist"], pl["source_system"], normalize="columns") * 100
print(ct.round(2).to_string())

print("\nPre-launch night orders (should be ~0 if launch is Sep 28):")
pre = orders[~orders["is_post_launch"]]
print("Pre-launch hour_ist counts:", pre["hour_ist"].value_counts().sort_index().to_dict())

print("\nPost-launch hour_ist counts (all raw):")
print(pl["hour_ist"].value_counts().sort_index().to_dict())

print("\nCheck date range in IST:")
print("Min IST:", ts_ist.min(), "Max IST:", ts_ist.max())
print("Min date:", ts_ist.dt.date.min(), "Max date:", ts_ist.dt.date.max())
print("Count of rows on 2026-11-23:", (ts_ist.dt.date == pd.Timestamp("2026-11-23").date()).sum())
print("Count of distinct dates (post-launch):", pl["date_ist"].nunique())
print("Post-launch dates min/max:", pl["date_ist"].min(), pl["date_ist"].max())
print("Weekly order counts (IST, Monday-start):")
orders["week_start"] = (orders["ts_ist"] - pd.to_timedelta(orders["ts_ist"].dt.weekday, unit="D")).dt.date
print(orders.groupby(["week_start", "is_night"]).size().unstack(fill_value=0).to_string())

print("\n=== 6. CHECK TEST ORDERS ===")
test_flag = orders["is_test"]
test_cid = orders["customer_id"] == "C_TEST_QA"
print("is_test & C_TEST_QA:", (test_flag & test_cid).sum())
print("is_test & ~C_TEST_QA:", (test_flag & ~test_cid).sum())
print("~is_test & C_TEST_QA:", (~test_flag & test_cid).sum())
print("Test orders by status:\n", orders.loc[test_flag, "status"].value_counts())
print("Test orders by city:\n", orders.loc[test_flag, "city"].value_counts().head(10))
print("Test orders gmv summary:", orders.loc[test_flag, "gmv"].describe().to_dict())
print("Test orders is_night:", orders.loc[test_flag, "is_night"].value_counts().to_dict())
print("Test orders source_system:", orders.loc[test_flag, "source_system"].value_counts().to_dict())

print("\n=== 7. CHECK NIGHT-ENABLED STORES USAGE ===")
os_m = orders.merge(stores, on="store_id", suffixes=("", "_s"))
print("Orders by is_night vs night_enabled (post-launch):")
print(pd.crosstab([os_m["is_post_launch"], os_m["is_night"]], os_m["night_enabled"], margins=True))
print("Orders by is_night vs night_enabled (post-launch, DELIVERED, non-test):")
sub = os_m[(os_m["status"]=="DELIVERED") & (~os_m["is_test"]) & (os_m["is_post_launch"])]
print(pd.crosstab(sub["is_night"], sub["night_enabled"], margins=True))

print("\n=== 8. CHECK PROMOS, DISCOUNTS, DELIVERY FEES, PROMISED MINUTES ===")
clean_tmp = orders.drop_duplicates(subset=["order_id"]).copy()
clean_tmp = clean_tmp[~clean_tmp["is_test"]]
clean_tmp = clean_tmp.merge(exp, on="customer_id", how="left")
print("\nDelivered post-launch night vs day delivery_fee by experiment_group:")
dpl = clean_tmp[(clean_tmp["status"]=="DELIVERED") & (clean_tmp["is_post_launch"])]
print(pd.crosstab([dpl["is_night"], dpl["experiment_group"]], dpl["delivery_fee"], margins=True))

print("\nPromo codes by is_night (post-launch delivered):")
print(pd.crosstab([dpl["is_post_launch"], dpl["is_night"]], dpl["promo_code"].fillna("NONE"), margins=True))

print("\nDiscount formula check (promo_code vs discount / gmv):")
for pc in ["SAVE15", "NIGHT15"]:
    sub_pc = dpl[dpl["promo_code"] == pc]
    ratio = sub_pc["discount"] / sub_pc["gmv"]
    print(f"  {pc}: n={len(sub_pc)}, discount min={sub_pc['discount'].min()}, max={sub_pc['discount'].max()}, ratio median={ratio.median():.4f}, max_ratio={ratio.max():.4f}")

print("\nPromised minutes by hour_ist:")
print(pd.crosstab(dpl["hour_ist"], dpl["promised_minutes"]))

print("\nCheck exact minute boundary for night (is 04:00:00 included?):")
print("Counts at hour==4, minute==0:", ((orders["ts_ist"].dt.hour == 4) & (orders["ts_ist"].dt.minute == 0)).sum())
print("Counts at hour==3, minute==59:", ((orders["ts_ist"].dt.hour == 3) & (orders["ts_ist"].dt.minute == 59)).sum())
print("Min/max hour 4 timestamp sample:", orders.loc[orders["hour_ist"]==4, "ts_ist"].dt.time.agg(["min","max"]))
print("Min/max hour 3 timestamp sample:", orders.loc[orders["hour_ist"]==3, "ts_ist"].dt.time.agg(["min","max"]))

print("\nCheck store-nights with 0 orders (post-launch, night-enabled stores):")
night_stores = stores[stores["night_enabled"]]["store_id"].tolist()
night_dates = sorted(dpl.loc[dpl["is_night"], "date_ist"].unique())
print(f"Number of night-enabled stores: {len(night_stores)}, distinct night dates: {len(night_dates)}")
print(f"Expected store-nights: {len(night_stores) * len(night_dates)}")
print("Actual store-nights with >=1 delivered night order:", dpl[dpl["is_night"]].groupby(["store_id", "date_ist"]).ngroups)
print("Min/max night date:", min(night_dates), max(night_dates))
# Check 2026-11-23 night orders
print("Night orders on 2026-11-23:", len(dpl[(dpl["is_night"]) & (dpl["date_ist"] == pd.Timestamp("2026-11-23").date())]))
print("Night orders on 2026-09-28:", len(dpl[(dpl["is_night"]) & (dpl["date_ist"] == pd.Timestamp("2026-09-28").date())]))
print("Night orders per date (tail 10):")
print(dpl[dpl["is_night"]].groupby("date_ist").size().tail(10))
print("Night orders per date (head 10):")
print(dpl[dpl["is_night"]].groupby("date_ist").size().head(10))
print("Zero-order store-nights (by city):")
full_idx = pd.MultiIndex.from_product([night_stores, night_dates], names=["store_id", "date_ist"])
counts = dpl[dpl["is_night"]].groupby(["store_id", "date_ist"]).size().reindex(full_idx, fill_value=0)
zero_sn = counts[counts == 0].reset_index(name="n")
zero_sn = zero_sn.merge(stores, on="store_id")
print(f"Total zero-order store-nights: {len(zero_sn)}")
print(zero_sn["city"].value_counts())
print("Distribution of orders per store-night:", counts.describe().to_dict())
