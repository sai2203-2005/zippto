import pandas as pd
import numpy as np
from pathlib import Path

DATA = Path("data_raw")
orders = pd.read_csv(DATA / "orders.csv", dtype={"order_id": str, "customer_id": str, "store_id": str, "rider_id": str})
customers = pd.read_csv(DATA / "customers.csv", dtype=str)
stores = pd.read_csv(DATA / "stores.csv")
exp = pd.read_csv(DATA / "experiment_assignment.csv", dtype=str)

city_map = {
    "bengaluru": "Bengaluru", "bangalore": "Bengaluru", "blr": "Bengaluru",
    "mumbai": "Mumbai", "bombay": "Mumbai",
    "gurugram": "Gurugram", "gurgaon": "Gurugram",
    "hyderabad": "Hyderabad", "hyd": "Hyderabad",
}
orders["city_clean"] = orders["city"].str.strip().str.lower().map(city_map)

ts_ist = pd.Series(pd.NaT, index=orders.index, dtype="datetime64[ns]")
app_m = orders["source_system"] == "app"
pos_m = orders["source_system"] == "legacy_pos"
ts_ist.loc[app_m] = pd.to_datetime(orders.loc[app_m, "created_at"], format="%Y-%m-%d %H:%M:%S")
ts_ist.loc[pos_m] = pd.to_datetime(orders.loc[pos_m, "created_at"], format="%Y-%m-%dT%H:%M:%SZ", utc=True).dt.tz_convert("Asia/Kolkata").dt.tz_localize(None)
orders["ts_ist"] = ts_ist

print("=== 1. DUPLICATES AFTER NORMALIZATION ===")
dup_raw = orders[orders.duplicated(subset=["order_id"], keep=False)]
check_cols = ["customer_id", "store_id", "rider_id", "city_clean", "ts_ist", "status", "gmv", "discount", "delivery_fee", "promo_code", "promised_minutes", "delivered_minutes", "is_test"]
diffs = {}
for c in check_cols:
    n = (dup_raw.groupby("order_id")[c].nunique(dropna=False) > 1).sum()
    if n > 0:
        diffs[c] = n
print("Columns differing across duplicate order_id AFTER normalizing city & UTC->IST:", diffs)
print("Total duplicate rows (extra copies) ALL raw:", orders.duplicated(subset=["order_id"]).sum())
print("  of which is_test=True:", orders[orders["is_test"]].duplicated(subset=["order_id"]).sum())
print("  of which is_test=False:", orders[~orders["is_test"]].duplicated(subset=["order_id"]).sum())
print("  by status (extra copies):")
print(orders[orders.duplicated(subset=["order_id"])]["status"].value_counts())

print("\nCheck exact duplicates (raw all columns):", orders.duplicated().sum())
print("Check exact duplicates after city+ts_ist normalization (excluding source_system):",
      orders.duplicated(subset=["order_id"] + check_cols).sum())

print("\n=== 2. CHECK ORDER CLEANING FUNNEL ===")
dedup = orders.drop_duplicates(subset=["order_id"], keep="first").copy()
print("After dedup (order_id):", len(dedup))
print("  status counts:\n", dedup["status"].value_counts())
print("  is_test counts by status:\n", pd.crosstab(dedup["status"], dedup["is_test"], margins=True))
notest = dedup[~dedup["is_test"]].copy()
print("After removing test orders:", len(notest))
print("  status counts:\n", notest["status"].value_counts())

print("\n=== 3. REFUND LINKING (strip '-R') ===")
deliv = notest[notest["status"] == "DELIVERED"].copy()
refs = notest[notest["status"] == "REFUNDED"].copy()
canc = notest[notest["status"] == "CANCELLED"].copy()
refs["parent_order_id"] = refs["order_id"].str.replace(r"-R$", "", regex=True)

print("All refund rows end with '-R':", refs["order_id"].str.endswith("-R").all())
print("Refund parent_order_id in DELIVERED:", refs["parent_order_id"].isin(deliv["order_id"]).sum(), "/", len(refs))
print("Refund parent_order_id in CANCELLED:", refs["parent_order_id"].isin(canc["order_id"]).sum())
print("Duplicate parent_order_id among refunds:", refs["parent_order_id"].duplicated().sum())

# Merge refund with parent delivered order
rm = refs.merge(deliv, left_on="parent_order_id", right_on="order_id", suffixes=("_ref", "_ord"))
rm["lag_hours"] = (rm["ts_ist_ref"] - rm["ts_ist_ord"]).dt.total_seconds() / 3600
rm["ref_ratio"] = (-rm["gmv_ref"]) / rm["gmv_ord"]
rm["ord_is_night"] = rm["ts_ist_ord"].dt.hour.isin([0,1,2,3])
rm["ref_is_night"] = rm["ts_ist_ref"].dt.hour.isin([0,1,2,3])
rm["ord_post_launch"] = rm["ts_ist_ord"] >= pd.Timestamp("2026-09-28")
rm["ref_post_launch"] = rm["ts_ist_ref"] >= pd.Timestamp("2026-09-28")

print("Customer match (ref vs parent ord):", (rm["customer_id_ref"] == rm["customer_id_ord"]).mean())
print("Store match:", (rm["store_id_ref"] == rm["store_id_ord"]).mean())
print("City match:", (rm["city_clean_ref"] == rm["city_clean_ord"]).mean())
print("Refund lag (hours):", rm["lag_hours"].describe().to_dict())
print("Refund ratio (-gmv_ref / gmv_ord):", rm["ref_ratio"].describe().to_dict())
print("Partial (<0.99) vs Full (>=0.99) refunds:", (rm["ref_ratio"] < 0.99).sum(), "partial,", (rm["ref_ratio"] >= 0.99).sum(), "full")
print("ord_is_night vs ref_is_night (parent post-launch):")
pl_rm = rm[rm["ord_post_launch"]]
print(pd.crosstab(pl_rm["ord_is_night"], pl_rm["ref_is_night"], margins=True))
print("ord_post_launch vs ref_post_launch:")
print(pd.crosstab(rm["ord_post_launch"], rm["ref_post_launch"], margins=True))
print("Refunded GMV by parent is_night (post-launch):")
print(pl_rm.groupby("ord_is_night")["gmv_ref"].agg(["count", "sum", "mean"]))

print("\n=== 4. DELIVERED HOUR RANGE & PRE-LAUNCH CHECK ===")
deliv["hour_ist"] = deliv["ts_ist"].dt.hour
deliv["is_post_launch"] = deliv["ts_ist"] >= pd.Timestamp("2026-09-28")
print("Pre-launch delivered hours:", sorted(deliv.loc[~deliv["is_post_launch"], "hour_ist"].unique()))
print("Post-launch delivered hours:", sorted(deliv.loc[deliv["is_post_launch"], "hour_ist"].unique()))
print("Pre-launch cancelled hours:", sorted(canc.loc[canc["ts_ist"] < pd.Timestamp("2026-09-28"), "ts_ist"].dt.hour.unique()))
print("Post-launch cancelled hours:", sorted(canc.loc[canc["ts_ist"] >= pd.Timestamp("2026-09-28"), "ts_ist"].dt.hour.unique()))

print("\n=== 5. DELIVERED ORDER COUNTS (ALL 16 WEEKS & POST-LAUNCH) ===")
deliv["is_night"] = deliv["hour_ist"].isin([0,1,2,3])
print("All 16 weeks delivered:", len(deliv))
print("  Pre-launch delivered:", (~deliv["is_post_launch"]).sum())
print("  Post-launch delivered:", deliv["is_post_launch"].sum())
print("    Post-launch day:", (deliv["is_post_launch"] & ~deliv["is_night"]).sum())
print("    Post-launch night:", (deliv["is_post_launch"] & deliv["is_night"]).sum())

print("\n=== 6. CHECK CUSTOMERS WITH ZERO ORDERS ===")
all_custs = set(customers["customer_id"])
ord_custs = set(deliv["customer_id"])
print(f"Total customers: {len(all_custs)}, customers with >=1 delivered order (16w): {len(ord_custs)}")
print("Customers in exp table not in customers:", len(set(exp["customer_id"]) - all_custs))
print("Customers in customers not in exp:", len(all_custs - set(exp["customer_id"])))
# Check city distribution across experiment groups
ce = customers.merge(exp, on="customer_id")
print("\nExperiment assignment by city:")
print(pd.crosstab(ce["city"], ce["experiment_group"], normalize="index").round(4))
print("Experiment assignment counts:")
print(ce["experiment_group"].value_counts())

print("\n=== 7. CHECK ORDER TIMESTAMP DUPS: app vs legacy_pos kept ===")
# Does dedup keep='first' give identical results regardless of which copy is kept?
print("Any date difference in raw ts (before UTC conversion) crossing 2026-09-28?")
raw_naive = pd.to_datetime(orders["created_at"].str.replace("Z", "", regex=False).str.replace("T", " ", regex=False))
orders["raw_hour"] = raw_naive.dt.hour
orders["raw_is_night"] = orders["raw_hour"].isin([0,1,2,3])
orders["ist_is_night"] = orders["ts_ist"].dt.hour.isin([0,1,2,3])
leg_deliv = notest[(notest["source_system"]=="legacy_pos") & (notest["status"]=="DELIVERED")].copy()
leg_raw = pd.to_datetime(leg_deliv["created_at"].str.replace("Z", "", regex=False).str.replace("T", " ", regex=False))
leg_deliv["raw_is_night"] = leg_raw.dt.hour.isin([0,1,2,3])
leg_deliv["ist_is_night"] = leg_deliv["ts_ist"].dt.hour.isin([0,1,2,3])
print("legacy_pos DELIVERED raw_is_night vs ist_is_night:")
print(pd.crosstab(leg_deliv["raw_is_night"], leg_deliv["ist_is_night"], margins=True))
