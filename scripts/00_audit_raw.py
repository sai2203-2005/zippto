import pandas as pd
import numpy as np
from pathlib import Path

DATA = Path("data_raw")

print("=" * 80)
print("LOADING TABLES")
print("=" * 80)
orders = pd.read_csv(DATA / "orders.csv", dtype={"order_id": str, "customer_id": str, "store_id": str, "rider_id": str})
customers = pd.read_csv(DATA / "customers.csv", dtype=str)
stores = pd.read_csv(DATA / "stores.csv")
riders = pd.read_csv(DATA / "riders.csv")
exp = pd.read_csv(DATA / "experiment_assignment.csv", dtype=str)

for name, df in [("orders", orders), ("customers", customers), ("stores", stores), ("riders", riders), ("experiment", exp)]:
    print(f"\n--- {name}: shape={df.shape} ---")
    print("Columns:", list(df.columns))
    print("Nulls:\n", df.isna().sum()[df.isna().sum() > 0])
    print(df.head(3).to_string())

print("\n" + "=" * 80)
print("ORDERS DEEP AUDIT")
print("=" * 80)
print("\nDtypes:\n", orders.dtypes)
print("\nUnique status values:\n", orders["status"].value_counts(dropna=False))
if "source_system" in orders.columns:
    print("\nsource_system values:\n", orders["source_system"].value_counts(dropna=False))
if "city" in orders.columns:
    print("\ncity raw values:\n", orders["city"].value_counts(dropna=False))
if "promo_code" in orders.columns:
    print("\npromo_code values:\n", orders["promo_code"].value_counts(dropna=False).head(30))
if "is_test" in orders.columns:
    print("\nis_test values:\n", orders["is_test"].value_counts(dropna=False))
if "payment_method" in orders.columns:
    print("\npayment_method values:\n", orders["payment_method"].value_counts(dropna=False))

print("\nNumeric summaries (orders):")
print(orders.describe(include=[np.number]).to_string())

print("\nExact duplicate rows (all cols):", orders.duplicated().sum())
print("Duplicate (order_id, status):", orders.duplicated(subset=["order_id", "status"]).sum())
print("Duplicate order_id total:", orders.duplicated(subset=["order_id"]).sum())

# Inspect duplicate order_ids by status combination
oid_status = orders.groupby("order_id")["status"].apply(lambda s: "|".join(sorted(s.astype(str)))).value_counts()
print("\norder_id status combinations:\n", oid_status.head(20))

# Sample timestamps by source_system
ts_cols = [c for c in orders.columns if "time" in c.lower() or "date" in c.lower() or "at" in c.lower()]
print("\nTimestamp columns:", ts_cols)
if "source_system" in orders.columns:
    for sys in orders["source_system"].dropna().unique():
        sub = orders[orders["source_system"] == sys]
        print(f"\nSample timestamps for source_system={sys!r} (n={len(sub)}):")
        print(sub[ts_cols + ["status", "city"]].head(5).to_string())
        for tc in ts_cols:
            parsed = pd.to_datetime(sub[tc], errors="coerce")
            print(f"  {tc}: min={parsed.min()}, max={parsed.max()}, na_after_parse={parsed.isna().sum()}")
            print(f"  {tc} hour distribution (top 10):", parsed.dt.hour.value_counts().sort_index().to_dict())

print("\n" + "=" * 80)
print("CHECK TEST ORDERS SIGNALS")
print("=" * 80)
for col in ["customer_id", "order_id", "store_id", "rider_id", "city", "promo_code"]:
    if col in orders.columns:
        hits = orders[col].astype(str).str.contains("test|demo|qa|dummy|internal|staff|emp|debug|fake|bot|admin", case=False, na=False)
        if hits.sum() > 0:
            print(f"Column {col} matches test/internal pattern: {hits.sum()} rows")
            print(orders.loc[hits, col].value_counts().head(10))

print("\nCheck customers table anomalies:")
for col in customers.columns:
    if customers[col].nunique() <= 30:
        print(f"\ncustomers.{col}:\n", customers[col].value_counts(dropna=False))
    else:
        hits = customers[col].astype(str).str.contains("test|demo|qa|dummy|internal|staff|emp|debug|fake|bot|admin", case=False, na=False)
        if hits.sum() > 0:
            print(f"customers.{col} matches test pattern: {hits.sum()}")
            print(customers.loc[hits].head(5).to_string())

print("\nCheck experiment_assignment table:")
for col in exp.columns:
    if exp[col].nunique() <= 30:
        print(f"\nexperiment.{col}:\n", exp[col].value_counts(dropna=False))
print("Unique customer_id in exp:", exp["customer_id"].nunique(), "rows:", len(exp))
print("Duplicate customer_id in exp:", exp.duplicated(subset=["customer_id"]).sum())
print("Unique customer_id in customers:", customers["customer_id"].nunique(), "rows:", len(customers))
print("Orders customer_id not in customers:", (~orders["customer_id"].isin(customers["customer_id"])).sum())
print("Orders customer_id not in exp:", (~orders["customer_id"].isin(exp["customer_id"])).sum())
print("Orders store_id not in stores:", (~orders["store_id"].isin(stores["store_id"])).sum())
print("Orders rider_id not in riders:", (~orders["rider_id"].isin(riders["rider_id"])).sum())

print("\nCheck negative/zero/extreme values in orders:")
for col in orders.select_dtypes(include=[np.number]).columns:
    print(f"  {col}: <0: {(orders[col]<0).sum()}, ==0: {(orders[col]==0).sum()}, min={orders[col].min()}, p1={orders[col].quantile(0.01)}, p50={orders[col].median()}, p99={orders[col].quantile(0.99)}, max={orders[col].max()}")
