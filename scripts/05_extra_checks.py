import pandas as pd
import numpy as np
import statsmodels.formula.api as smf
from scipy import stats

CLEAN = "data_clean"
OUT = "outputs"
RAW = "data_raw"

wk = pd.read_csv(f"{OUT}/exp_weekly.csv")
print("=== WEEKLY EXPERIMENT TABLE (ALL 8 LAUNCH WEEKS) ===")
print(wk[["launch_week", "week_start", "orders_treat", "orders_ctrl", "rate_treat", "rate_ctrl", "lift_pct", "lift_ci_lo", "lift_ci_hi", "p_value", "vcm_diff_per_user"]].to_string(index=False))

# Control vs Treatment weekly trend
st_c = stats.linregress(wk["launch_week"], wk["orders_ctrl"])
st_t = stats.linregress(wk["launch_week"], wk["orders_treat"])
print(f"\nControl weekly orders trend: slope={st_c.slope:.1f} orders/week (p={st_c.pvalue:.4f}, R2={st_c.rvalue**2:.3f})")
print(f"Treatment weekly orders trend: slope={st_t.slope:.1f} orders/week (p={st_t.pvalue:.4f}, R2={st_t.rvalue**2:.3f})")

# Load clean orders + users for city control-only UE + covariate-adjusted OLS + scenario modeling
orders = pd.read_csv(f"{CLEAN}/orders_delivered_clean.csv", dtype={"customer_id": str})
customers = pd.read_csv(f"{RAW}/customers.csv", dtype=str)
exp = pd.read_csv(f"{RAW}/experiment_assignment.csv", dtype=str)
users = customers.merge(exp, on="customer_id")
users["tenure_days"] = (pd.Timestamp("2026-09-28") - pd.to_datetime(users["signup_date"])).dt.days

pre = orders[orders["is_post_launch"] == 0]
pre_u = pre.groupby("customer_id").size().rename("pre_orders")
users = users.merge(pre_u, on="customer_id", how="left")
users["pre_orders"] = users["pre_orders"].fillna(0)
users["pre_active"] = (users["pre_orders"] > 0).astype(int)

post_n = orders[(orders["is_post_launch"] == 1) & (orders["is_night"] == 1)].copy()
post_n["var_cm"] = post_n["net_revenue"] - post_n["rider_cost_per_order"] - post_n["packaging_cost"]

pn_u = post_n.groupby("customer_id").agg(night_orders=("order_id", "count"), night_vcm=("var_cm", "sum"))
users = users.merge(pn_u, on="customer_id", how="left").fillna({"night_orders": 0, "night_vcm": 0})
users["treat"] = (users["experiment_group"] == "free_delivery").astype(int)

print("\n=== COVARIATE-ADJUSTED REGRESSION (CONTROLLING FOR pre_active, tenure_days, city) ===")
m_raw = smf.ols("night_orders ~ treat", data=users).fit(cov_type="HC1")
m_adj = smf.ols("night_orders ~ treat + pre_active + pre_orders + tenure_days + C(city)", data=users).fit(cov_type="HC1")
print(f"Unadjusted treat coef: {m_raw.params['treat']:.5f} (se={m_raw.bse['treat']:.5f}, p={m_raw.pvalues['treat']:.3e})")
print(f"Adjusted treat coef:   {m_adj.params['treat']:.5f} (se={m_adj.bse['treat']:.5f}, p={m_adj.pvalues['treat']:.3e})")

# Same for LW8 only!
lw8 = post_n[post_n["week_num"] == 16].groupby("customer_id").size().rename("lw8_ord")
users["lw8_ord"] = users["customer_id"].map(lw8).fillna(0)
m_lw8 = smf.ols("lw8_ord ~ treat + pre_active + pre_orders + tenure_days + C(city)", data=users).fit(cov_type="HC1")
print(f"LW8 Adjusted treat coef: {m_lw8.params['treat']:.5f} (se={m_lw8.bse['treat']:.5f}, p={m_lw8.pvalues['treat']:.4f})")

# Check if free_delivery users ordered MORE in night_orders in LW1 specifically vs control
print("\n=== CONTROL-ONLY CITY UNIT ECONOMICS (AT FULL ₹25 DELIVERY FEE) ===")
ctrl_n = post_n[post_n["experiment_group"] == "control"]
ctrl_scale = len(users) / (users["experiment_group"] == "control").sum()
rows = []
for c in ["Bengaluru", "Mumbai", "Gurugram", "Hyderabad"]:
    sub = ctrl_n[ctrl_n["city"] == c]
    est_orders_all = len(sub) * ctrl_scale
    avg_vcm = sub["var_cm"].mean()
    orders_per_sn_4 = est_orders_all / (4 * 56)
    fixed_4 = 4 * 56 * 2300
    fixed_2 = 2 * 56 * 2300
    cm_4 = est_orders_all * avg_vcm - fixed_4
    cm_2 = est_orders_all * avg_vcm - fixed_2  # assuming 0 demand loss; also check 10% loss!
    cm_2_loss10 = (est_orders_all * 0.90) * avg_vcm - fixed_2
    be_orders_sn = 2300 / avg_vcm
    rows.append({
        "city": c,
        "ctrl_orders_scaled_8w": round(est_orders_all, 0),
        "orders_per_sn_4stores": round(orders_per_sn_4, 1),
        "var_cm_at_25_fee": round(avg_vcm, 2),
        "be_orders_per_sn": round(be_orders_sn, 1),
        "cm_8w_4stores": round(cm_4, 0),
        "cm_per_ord_4stores": round(cm_4 / est_orders_all, 2),
        "cm_8w_2stores_0loss": round(cm_2, 0),
        "cm_8w_2stores_10loss": round(cm_2_loss10, 0),
    })
ctrl_city = pd.DataFrame(rows)
print(ctrl_city.to_string(index=False))
ctrl_city.to_csv(f"{OUT}/scenario_city_control.csv", index=False)

# Overall scenarios (8-week and annualized 52-week)
total_ctrl_ord_8w = ctrl_city["ctrl_orders_scaled_8w"].sum()
status_quo_8w = post_n["contribution_margin"].sum()
end_free_deliv_16_8w = ctrl_city["cm_8w_4stores"].sum()
# Consolidate Gurugram + Hyderabad (4->2 each) + Bengaluru + Mumbai (keep 4 each) = 12 stores
consolidate_12_0loss_8w = (
    ctrl_city.loc[ctrl_city["city"].isin(["Bengaluru", "Mumbai"]), "cm_8w_4stores"].sum()
    + ctrl_city.loc[ctrl_city["city"].isin(["Gurugram", "Hyderabad"]), "cm_8w_2stores_0loss"].sum()
)
consolidate_12_10loss_8w = (
    ctrl_city.loc[ctrl_city["city"].isin(["Bengaluru", "Mumbai"]), "cm_8w_4stores"].sum()
    + ctrl_city.loc[ctrl_city["city"].isin(["Gurugram", "Hyderabad"]), "cm_8w_2stores_10loss"].sum()
)
# Also remove NIGHT15 (avg discount ~₹10.84/order)?
avg_disc_ctrl = ctrl_n["discount"].mean()
# Removing NIGHT15 saves 0.22 * discount per order! (wait: 0.22 * 10.97 = ₹2.41/order)
no_night15_gain = total_ctrl_ord_8w * (0.22 * avg_disc_ctrl)

# Also check if we run Bengaluru & Mumbai ONLY (8 stores) and pause Gurugram & Hyderabad
ben_mum_only_8w = ctrl_city.loc[ctrl_city["city"].isin(["Bengaluru", "Mumbai"]), "cm_8w_4stores"].sum()

# Minimum order value / fee tweak: check orders >= ₹500 share in control!
print(f"\n=== ORDER SIZE / DELIVERY FEE DIAGNOSTICS (CONTROL NIGHT) ===")
print("Share of night orders < ₹300:", round(100 * (ctrl_n["gmv"] < 300).mean(), 1), "%")
print("Share of night orders >= ₹500:", round(100 * (ctrl_n["gmv"] >= 500).mean(), 1), "%")
print("Share of night orders >= ₹600:", round(100 * (ctrl_n["gmv"] >= 600).mean(), 1), "%")
print("Avg var CM of night orders < ₹300 (₹25 fee):", round(ctrl_n.loc[ctrl_n["gmv"] < 300, "var_cm"].mean(), 2))
print("Avg var CM of night orders >= ₹500 (₹25 fee):", round(ctrl_n.loc[ctrl_n["gmv"] >= 500, "var_cm"].mean(), 2))
print("Avg var CM of night orders >= ₹600 (₹0 fee):", round((ctrl_n.loc[ctrl_n["gmv"] >= 600, "var_cm"] - 25).mean(), 2))
print("Avg var CM of night orders >= ₹750 (₹0 fee):", round((ctrl_n.loc[ctrl_n["gmv"] >= 750, "var_cm"] - 25).mean(), 2))

# Check hour 0-2 vs hour 2-4 volume
print("\nNight orders by hour (all post-launch):")
h_cnt = post_n.groupby("hour_ist").size()
print((h_cnt / len(post_n) * 100).round(1).to_dict())

scenarios = pd.DataFrame([
    {"scenario": "A. Status Quo (16 stores, 50% free delivery)", "stores": 16, "cm_8w": round(status_quo_8w, 0), "annualized_cm": round(status_quo_8w * 52 / 8, 0)},
    {"scenario": "B. End Free Delivery (16 stores, ₹25 fee)", "stores": 16, "cm_8w": round(end_free_deliv_16_8w, 0), "annualized_cm": round(end_free_deliv_16_8w * 52 / 8, 0)},
    {"scenario": "C. ₹25 Fee + Consolidate GUR/HYD 4→2 (12 stores, 0% drop)", "stores": 12, "cm_8w": round(consolidate_12_0loss_8w, 0), "annualized_cm": round(consolidate_12_0loss_8w * 52 / 8, 0)},
    {"scenario": "C'. ₹25 Fee + Consolidate GUR/HYD 4→2 (12 stores, -10% drop)", "stores": 12, "cm_8w": round(consolidate_12_10loss_8w, 0), "annualized_cm": round(consolidate_12_10loss_8w * 52 / 8, 0)},
    {"scenario": "D. ₹25 Fee + Bengaluru & Mumbai Only (8 stores)", "stores": 8, "cm_8w": round(ben_mum_only_8w, 0), "annualized_cm": round(ben_mum_only_8w * 52 / 8, 0)},
    {"scenario": "E. Shut Down Night Delivery Entirely", "stores": 0, "cm_8w": 0, "annualized_cm": 0},
])
print("\n=== STRATEGIC SCENARIO P&L COMPARISON ===")
print(scenarios.to_string(index=False))
scenarios.to_csv(f"{OUT}/scenarios_pnl.csv", index=False)

# Also check if refunds differ by city or delivery delay!
print("\n=== REFUND DRIVERS CHECK (NIGHT POST-LAUNCH) ===")
post_n["is_late"] = (post_n["on_time"] == 0).astype(int)
print("Refund order rate by on-time vs late:")
print(post_n.groupby("is_late")["has_refund"].agg(["count", "mean"]).round(4))
print("Refund order rate by city (night):")
print(post_n.groupby("city")["has_refund"].agg(["count", "mean"]).round(4))
print("Refund order rate by experiment_group (night):")
print(post_n.groupby("experiment_group")["has_refund"].agg(["count", "mean"]).round(4))
print("Refund order rate by promo_code (night):")
print(post_n.groupby("promo_code")["has_refund"].agg(["count", "mean"]).round(4))
print("Compare night vs day refund order rate by is_late:")
pl_all = orders[orders["is_post_launch"] == 1].copy()
pl_all["is_late"] = (pl_all["on_time"] == 0).astype(int)
print(pl_all.groupby(["is_night", "is_late"])["has_refund"].agg(["count", "mean"]).round(4))

# Double-check why night orders are negative on forecast (purely novelty decay!)
print("\n=== CHECK NIGHT FORECAST: CONTROL STEADY-STATE ===")
ctrl_daily = ctrl_n.groupby("order_date").size().reset_index(name="n")
ctrl_daily["t"] = np.arange(len(ctrl_daily))
sc = stats.linregress(ctrl_daily["t"], ctrl_daily["n"])
treat_daily = post_n[post_n["experiment_group"]=="free_delivery"].groupby("order_date").size().reset_index(name="n")
treat_daily["t"] = np.arange(len(treat_daily))
st = stats.linregress(treat_daily["t"], treat_daily["n"])
print(f"Control daily trend: slope={sc.slope:.3f} orders/day (p={sc.pvalue:.4f}, R2={sc.rvalue**2:.3f}, mean={ctrl_daily['n'].mean():.1f})")
print(f"Treatment daily trend: slope={st.slope:.3f} orders/day (p={st.pvalue:.4f}, R2={st.rvalue**2:.3f}, mean={treat_daily['n'].mean():.1f})")
print(f"Steady-state forecast (all 42k users at control rate): {ctrl_daily['n'].mean() * ctrl_scale:.1f} orders/day = {ctrl_daily['n'].mean() * ctrl_scale * 7:.0f} orders/week")
