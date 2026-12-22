import json
from pathlib import Path
import numpy as np
import pandas as pd
from scipy import stats
import statsmodels.api as sm
import statsmodels.formula.api as smf

CLEAN = Path("data_clean")
RAW = Path("data_raw")
OUT = Path("outputs")
OUT.mkdir(exist_ok=True)

orders = pd.read_csv(CLEAN / "orders_delivered_clean.csv", dtype={"order_id": str, "customer_id": str, "store_id": str})
customers = pd.read_csv(RAW / "customers.csv", dtype=str)
exp = pd.read_csv(RAW / "experiment_assignment.csv", dtype=str)
stores = pd.read_csv(RAW / "stores.csv")
store_nights = pd.read_csv(CLEAN / "store_nights.csv")

# Merge customer universe (42,000 assigned users)
users = customers.merge(exp, on="customer_id", how="inner")
assert len(users) == 42000

pre = orders[orders["is_post_launch"] == 0].copy()
post = orders[orders["is_post_launch"] == 1].copy()
post_night = post[post["is_night"] == 1].copy()
post_day = post[post["is_night"] == 0].copy()

# -----------------------------------------------------------------------------
# M4.1 SAMPLE RATIO MISMATCH (SRM) & RANDOMIZATION BALANCE (A/A PRE-LAUNCH)
# -----------------------------------------------------------------------------
grp_counts = users["experiment_group"].value_counts()
n_treat = int(grp_counts["free_delivery"])
n_ctrl = int(grp_counts["control"])
srm_chi2, srm_p = stats.chisquare([n_treat, n_ctrl], f_exp=[len(users)/2, len(users)/2])

print("=" * 80)
print("M4.1 SRM CHECK & RANDOMIZATION BALANCE")
print("=" * 80)
print(f"free_delivery: {n_treat} ({100*n_treat/len(users):.3f}%), control: {n_ctrl} ({100*n_ctrl/len(users):.3f}%)")
print(f"SRM Chi-square: chi2={srm_chi2:.4f}, p={srm_p:.4f}")

# City balance
city_ct = pd.crosstab(users["city"], users["experiment_group"])
city_chi2, city_p, _, _ = stats.chi2_contingency(city_ct)
print(f"City balance chi2={city_chi2:.4f}, p={city_p:.4f}")
print(city_ct)

# Signup date balance
users["signup_dt"] = pd.to_datetime(users["signup_date"])
users["tenure_days"] = (pd.Timestamp("2026-09-28") - users["signup_dt"]).dt.days
t_tenure, p_tenure = stats.ttest_ind(
    users.loc[users["experiment_group"]=="free_delivery", "tenure_days"],
    users.loc[users["experiment_group"]=="control", "tenure_days"],
    equal_var=False,
)
print(f"Pre-launch tenure days: treat={users.loc[users['experiment_group']=='free_delivery','tenure_days'].mean():.2f}, ctrl={users.loc[users['experiment_group']=='control','tenure_days'].mean():.2f}, p={p_tenure:.4f}")

# Pre-launch (W1-W8) A/A behavioral balance per user
pre_u = pre.groupby("customer_id").agg(
    pre_orders=("order_id", "count"),
    pre_gmv=("gmv", "sum"),
    pre_cm=("contribution_margin", "sum"),
    pre_on_time=("on_time", "mean"),
    pre_refund_gmv=("refund_gmv", "sum"),
).reset_index()
users_pre = users.merge(pre_u, on="customer_id", how="left")
for c in ["pre_orders", "pre_gmv", "pre_cm", "pre_refund_gmv"]:
    users_pre[c] = users_pre[c].fillna(0.0)
users_pre["pre_active"] = (users_pre["pre_orders"] > 0).astype(int)

def compare_means(df, col, group_col="experiment_group", treat="free_delivery", ctrl="control"):
    x = df.loc[df[group_col] == treat, col].dropna().to_numpy(dtype=float)
    y = df.loc[df[group_col] == ctrl, col].dropna().to_numpy(dtype=float)
    mx, my = x.mean(), y.mean()
    diff = mx - my
    se = np.sqrt(x.var(ddof=1)/len(x) + y.var(ddof=1)/len(y))
    # Welch df
    df_w = (x.var(ddof=1)/len(x) + y.var(ddof=1)/len(y))**2 / (
        (x.var(ddof=1)/len(x))**2 / (len(x)-1) + (y.var(ddof=1)/len(y))**2 / (len(y)-1)
    )
    t_stat, p_val = stats.ttest_ind(x, y, equal_var=False)
    t_crit = stats.t.ppf(0.975, df_w)
    ci_lo, ci_hi = diff - t_crit * se, diff + t_crit * se
    lift_pct = 100.0 * diff / my if my != 0 else np.nan
    lift_lo = 100.0 * ci_lo / my if my != 0 else np.nan
    lift_hi = 100.0 * ci_hi / my if my != 0 else np.nan
    return {
        "metric": col,
        "treat_mean": round(float(mx), 5),
        "ctrl_mean": round(float(my), 5),
        "diff": round(float(diff), 5),
        "se": round(float(se), 5),
        "ci95_lo": round(float(ci_lo), 5),
        "ci95_hi": round(float(ci_hi), 5),
        "lift_pct": round(float(lift_pct), 2) if not np.isnan(lift_pct) else None,
        "lift_ci_lo": round(float(lift_lo), 2) if not np.isnan(lift_lo) else None,
        "lift_ci_hi": round(float(lift_hi), 2) if not np.isnan(lift_hi) else None,
        "t_stat": round(float(t_stat), 4),
        "p_value": float(p_val),
        "n_treat": len(x),
        "n_ctrl": len(y),
    }

aa_rows = [
    compare_means(users_pre, "pre_active"),
    compare_means(users_pre, "pre_orders"),
    compare_means(users_pre, "pre_gmv"),
    compare_means(users_pre, "pre_cm"),
    compare_means(users_pre, "pre_refund_gmv"),
]
# Pre-launch order-level AOV
aa_ord = [compare_means(pre, "gmv"), compare_means(pre, "on_time"), compare_means(pre, "discount")]
print("\nPre-launch A/A Balance (user-level):")
print(pd.DataFrame(aa_rows)[["metric", "treat_mean", "ctrl_mean", "diff", "lift_pct", "p_value"]].to_string(index=False))
print("\nPre-launch A/A Balance (order-level):")
print(pd.DataFrame(aa_ord)[["metric", "treat_mean", "ctrl_mean", "diff", "lift_pct", "p_value"]].to_string(index=False))

# -----------------------------------------------------------------------------
# M4.2 POST-LAUNCH EXPERIMENT EFFECTS (ITT USER-LEVEL & ORDER-LEVEL)
# -----------------------------------------------------------------------------
pn_u = post_night.groupby("customer_id").agg(
    night_orders=("order_id", "count"),
    night_gmv=("gmv", "sum"),
    night_net_gmv=("net_gmv", "sum"),
    night_net_rev=("net_revenue", "sum"),
    night_var_cm=("order_id", lambda s: (post_night.loc[s.index, "net_revenue"] - post_night.loc[s.index, "rider_cost_per_order"] - post_night.loc[s.index, "packaging_cost"]).sum()),
    night_cm=("contribution_margin", "sum"),
    night_cm_ref_adj=("cm_adj_refund_margin", "sum"),
    night_disc=("discount", "sum"),
    night_fee=("delivery_fee", "sum"),
    night_refund_gmv=("refund_gmv", "sum"),
).reset_index()

pd_u = post_day.groupby("customer_id").agg(
    day_orders=("order_id", "count"),
    day_gmv=("gmv", "sum"),
    day_cm=("contribution_margin", "sum"),
).reset_index()

uu = users_pre.merge(pn_u, on="customer_id", how="left").merge(pd_u, on="customer_id", how="left")
fill_cols = ["night_orders", "night_gmv", "night_net_gmv", "night_net_rev", "night_var_cm", "night_cm", "night_cm_ref_adj", "night_disc", "night_fee", "night_refund_gmv", "day_orders", "day_gmv", "day_cm"]
for c in fill_cols:
    uu[c] = uu[c].fillna(0.0)
uu["night_converted"] = (uu["night_orders"] > 0).astype(int)
uu["night_repeat_2plus"] = (uu["night_orders"] >= 2).astype(int)
uu["total_orders_post"] = uu["night_orders"] + uu["day_orders"]
uu["total_cm_post"] = uu["night_cm"] + uu["day_cm"]
uu["total_gmv_post"] = uu["night_gmv"] + uu["day_gmv"]

# Conditional on being a night buyer (frequency among converters — note selection caution!)
night_buyers = uu[uu["night_converted"] == 1].copy()

# Order-level night metrics (note selection caution!)
post_night = post_night.copy()
post_night["var_cm"] = post_night["net_revenue"] - post_night["rider_cost_per_order"] - post_night["packaging_cost"]
post_night["used_night15"] = (post_night["promo_code"] == "NIGHT15").astype(int)

# Bootstrap CI for repeat rate among night buyers
itt_metrics = [
    ("ITT: Night conversion (%)", compare_means(uu, "night_converted")),
    ("ITT: Night repeat 2+ (%)", compare_means(uu, "night_repeat_2plus")),
    ("ITT: Night orders / user", compare_means(uu, "night_orders")),
    ("ITT: Night GMV / user (INR)", compare_means(uu, "night_gmv")),
    ("ITT: Night Net Rev / user (INR)", compare_means(uu, "night_net_rev")),
    ("ITT: Night Var CM / user (INR)", compare_means(uu, "night_var_cm")),
    ("ITT: Night Total CM / user (INR)", compare_means(uu, "night_cm")),
    ("ITT: Night CM (refund-adj) / user", compare_means(uu, "night_cm_ref_adj")),
    ("ITT: Day orders / user (Halo!)", compare_means(uu, "day_orders")),
    ("ITT: Day GMV / user (INR)", compare_means(uu, "day_gmv")),
    ("ITT: Day CM / user (INR)", compare_means(uu, "day_cm")),
    ("ITT: Total orders / user", compare_means(uu, "total_orders_post")),
    ("ITT: Total CM / user (INR)", compare_means(uu, "total_cm_post")),
]

cond_metrics = [
    ("Buyer-only: Night orders / buyer", compare_means(night_buyers, "night_orders")),
    ("Buyer-only: Repeat 2+ rate", compare_means(night_buyers, "night_repeat_2plus")),
    ("Order-level: Night AOV (INR)", compare_means(post_night, "gmv")),
    ("Order-level: Night Net GMV (INR)", compare_means(post_night, "net_gmv")),
    ("Order-level: Delivery fee (INR)", compare_means(post_night, "delivery_fee")),
    ("Order-level: Discount (INR)", compare_means(post_night, "discount")),
    ("Order-level: NIGHT15 usage", compare_means(post_night, "used_night15")),
    ("Order-level: Net revenue (INR)", compare_means(post_night, "net_revenue")),
    ("Order-level: Var CM before store", compare_means(post_night, "var_cm")),
    ("Order-level: CM incl. store (INR)", compare_means(post_night, "contribution_margin")),
    ("Order-level: On-time %", compare_means(post_night, "on_time")),
    ("Order-level: Refund rate (order)", compare_means(post_night, "has_refund")),
]

print("\n" + "=" * 80)
print("M4.2 POST-LAUNCH EXPERIMENT RESULTS (ITT — UNBIASED CAUSAL)")
print("=" * 80)
itt_df = pd.DataFrame([{**{"label": lbl}, **r} for lbl, r in itt_metrics])
print(itt_df[["label", "treat_mean", "ctrl_mean", "diff", "ci95_lo", "ci95_hi", "lift_pct", "p_value"]].to_string(index=False))

print("\n" + "=" * 80)
print("M4.2 CONDITIONAL / ORDER-LEVEL METRICS (NOTE: SELECTION AFFECTS THESE)")
print("=" * 80)
cond_df = pd.DataFrame([{**{"label": lbl}, **r} for lbl, r in cond_metrics])
print(cond_df[["label", "treat_mean", "ctrl_mean", "diff", "ci95_lo", "ci95_hi", "lift_pct", "p_value"]].to_string(index=False))

# Two-proportion z-test check on conversion
z_conv = (uu.loc[uu["experiment_group"]=="free_delivery","night_converted"].mean() - uu.loc[uu["experiment_group"]=="control","night_converted"].mean()) / np.sqrt(
    uu["night_converted"].mean() * (1 - uu["night_converted"].mean()) * (1/n_treat + 1/n_ctrl)
)
p_conv_z = 2 * (1 - stats.norm.cdf(abs(z_conv)))
print(f"\nCheck conversion two-proportion z-test: z={z_conv:.4f}, p={p_conv_z:.3e}")

# -----------------------------------------------------------------------------
# M4.3 WEEK-BY-WEEK NOVELTY EFFECT CHECK (W9 - W16)
# -----------------------------------------------------------------------------
print("\n" + "=" * 80)
print("M4.3 WEEK-BY-WEEK NOVELTY EFFECT CHECK")
print("=" * 80)
wk_rows = []
for w in sorted(post_night["week_num"].unique()):
    sub = post_night[post_night["week_num"] == w]
    w_start = sub["week_start"].iloc[0]
    cnt = sub.groupby("experiment_group")["order_id"].count()
    n_ord_t = int(cnt.get("free_delivery", 0))
    n_ord_c = int(cnt.get("control", 0))
    rate_t = n_ord_t / n_treat
    rate_c = n_ord_c / n_ctrl
    # User-level counts in this week
    uc = sub.groupby("customer_id").size().reindex(users["customer_id"], fill_value=0)
    tmp = pd.DataFrame({"customer_id": users["customer_id"], "experiment_group": users["experiment_group"], "cnt": uc.values})
    res = compare_means(tmp, "cnt")
    # Also conversion in this week
    tmp["conv"] = (tmp["cnt"] > 0).astype(int)
    res_c = compare_means(tmp, "conv")
    # AOV in this week
    res_aov = compare_means(sub, "gmv")
    # Var CM / user in this week
    vcm_u = sub.groupby("customer_id")["var_cm"].sum().reindex(users["customer_id"], fill_value=0)
    tmp["vcm"] = vcm_u.values
    res_vcm = compare_means(tmp, "vcm")
    wk_rows.append({
        "week_num": int(w),
        "launch_week": int(w - 8),
        "week_start": w_start,
        "orders_treat": n_ord_t,
        "orders_ctrl": n_ord_c,
        "rate_treat": round(rate_t, 5),
        "rate_ctrl": round(rate_c, 5),
        "diff_orders_per_user": round(res["diff"], 5),
        "ci_lo": round(res["ci95_lo"], 5),
        "ci_hi": round(res["ci95_hi"], 5),
        "lift_pct": res["lift_pct"],
        "lift_ci_lo": res["lift_ci_lo"],
        "lift_ci_hi": res["lift_ci_hi"],
        "p_value": round(res["p_value"], 6),
        "conv_lift_pct": res_c["lift_pct"],
        "aov_treat": round(res_aov["treat_mean"], 2),
        "aov_ctrl": round(res_aov["ctrl_mean"], 2),
        "vcm_diff_per_user": round(res_vcm["diff"], 2),
    })
wk_df = pd.DataFrame(wk_rows)
print(wk_df[["launch_week", "week_start", "orders_treat", "orders_ctrl", "rate_treat", "rate_ctrl", "lift_pct", "lift_ci_lo", "lift_ci_hi", "p_value"]].to_string(index=False))

# Test linear trend in lift over launch weeks 1..8
slope, intercept, r_val, p_trend, std_err = stats.linregress(wk_df["launch_week"], wk_df["lift_pct"])
print(f"\nLinear trend in weekly % lift (W1->W8): slope={slope:.2f} pp/week, intercept={intercept:.2f}%, R2={r_val**2:.3f}, p={p_trend:.4f}")
# Early (W1-W4) vs Late (W5-W8) pooled lift
early = wk_df[wk_df["launch_week"] <= 4]
late = wk_df[wk_df["launch_week"] >= 5]
early_lift = 100 * (early["orders_treat"].sum()/n_treat / (early["orders_ctrl"].sum()/n_ctrl) - 1)
late_lift = 100 * (late["orders_treat"].sum()/n_treat / (late["orders_ctrl"].sum()/n_ctrl) - 1)
print(f"Early weeks (LW1-LW4) pooled lift: {early_lift:.2f}% | Late weeks (LW5-LW8) pooled lift: {late_lift:.2f}%")

# Formal interaction regression: user-week panel
uw = post_night.groupby(["customer_id", "week_num"], as_index=False).size().rename(columns={"size": "n_ord"})
grid = pd.MultiIndex.from_product([users["customer_id"], range(9, 17)], names=["customer_id", "week_num"]).to_frame(index=False)
uw_full = grid.merge(uw, on=["customer_id", "week_num"], how="left").merge(users[["customer_id", "experiment_group", "city"]], on="customer_id")
uw_full["n_ord"] = uw_full["n_ord"].fillna(0)
uw_full["treat"] = (uw_full["experiment_group"] == "free_delivery").astype(int)
uw_full["lw"] = uw_full["week_num"] - 9  # 0 to 7
uw_full["treat_x_lw"] = uw_full["treat"] * uw_full["lw"]
reg = smf.ols("n_ord ~ treat + lw + treat_x_lw", data=uw_full).fit(cov_type="cluster", cov_kwds={"groups": uw_full["customer_id"]})
print("\nCluster-robust OLS (user-week panel): n_ord ~ treat + lw + treat*lw")
print(reg.summary().tables[1])

# Also CUPED variance-reduced ITT estimate using pre-launch orders as covariate!
cov = uu["pre_orders"].to_numpy()
y_n = uu["night_orders"].to_numpy()
theta = np.cov(y_n, cov)[0, 1] / np.var(cov, ddof=1)
uu["night_orders_cuped"] = y_n - theta * (cov - cov.mean())
cuped_res = compare_means(uu, "night_orders_cuped")
print(f"\nCUPED variance reduction check: theta={theta:.4f}, raw_se={itt_df.loc[2,'se']:.5f}, cuped_se={cuped_res['se']:.5f}, diff={cuped_res['diff']:.5f}, p={cuped_res['p_value']:.3e}")

# -----------------------------------------------------------------------------
# M4.4 HETEROGENEITY BY CITY
# -----------------------------------------------------------------------------
print("\n" + "=" * 80)
print("M4.4 EXPERIMENT HETEROGENEITY BY CITY")
print("=" * 80)
city_exp_rows = []
for c in ["Bengaluru", "Mumbai", "Gurugram", "Hyderabad"]:
    sub_u = uu[uu["city"] == c]
    r_ord = compare_means(sub_u, "night_orders")
    r_conv = compare_means(sub_u, "night_converted")
    r_vcm = compare_means(sub_u, "night_var_cm")
    r_day = compare_means(sub_u, "day_orders")
    city_exp_rows.append({
        "city": c,
        "n_users": len(sub_u),
        "rate_treat": round(r_ord["treat_mean"], 4),
        "rate_ctrl": round(r_ord["ctrl_mean"], 4),
        "lift_pct": r_ord["lift_pct"],
        "lift_ci_lo": r_ord["lift_ci_lo"],
        "lift_ci_hi": r_ord["lift_ci_hi"],
        "p_value": round(r_ord["p_value"], 6),
        "conv_lift_pct": r_conv["lift_pct"],
        "var_cm_diff_per_user": round(r_vcm["diff"], 2),
        "var_cm_total_impact": round(r_vcm["diff"] * r_ord["n_treat"], 0),
        "day_halo_lift_pct": r_day["lift_pct"],
        "day_halo_p": round(r_day["p_value"], 4),
    })
city_exp_df = pd.DataFrame(city_exp_rows)
print(city_exp_df.to_string(index=False))

# Check profitability of incremental orders!
print("\n" + "=" * 80)
print("INCREMENTAL ECONOMICS: DID FREE DELIVERY PAY FOR ITSELF?")
print("=" * 80)
t_ord = post_night[post_night["experiment_group"] == "free_delivery"]
c_ord = post_night[post_night["experiment_group"] == "control"]
ctrl_rate = len(c_ord) / n_ctrl
treat_rate = len(t_ord) / n_treat
incremental_orders = (treat_rate - ctrl_rate) * n_treat
total_fee_forgone = 25.0 * len(t_ord)
avg_vcm_t = t_ord["var_cm"].mean()
avg_vcm_c = c_ord["var_cm"].mean()
total_vcm_t = t_ord["var_cm"].sum()
total_vcm_c_scaled = c_ord["var_cm"].sum() * (n_treat / n_ctrl)
net_vcm_delta_scaled = total_vcm_t - total_vcm_c_scaled
print(f"Control night orders (scaled to {n_treat} users): {ctrl_rate * n_treat:.1f}")
print(f"Treatment night orders: {len(t_ord)}")
print(f"Incremental night orders from free delivery: {incremental_orders:.1f}")
print(f"Total delivery fees forgone (₹25 x {len(t_ord)}): ₹{total_fee_forgone:,.2f}")
print(f"Treatment var CM/order (excl. store): ₹{avg_vcm_t:.2f} | Control var CM/order: ₹{avg_vcm_c:.2f}")
print(f"Total var CM delta (scaled to treat group, 8w): ₹{net_vcm_delta_scaled:,.2f} (₹{net_vcm_delta_scaled/n_treat:.2f}/user)")
print(f"Annualized (52/8) var CM impact on 42k users: ₹{net_vcm_delta_scaled * (len(users)/n_treat) * (52/8):,.0f}")

# -----------------------------------------------------------------------------
# BONUS 1: HALO EFFECT — DO NIGHT USERS ORDER MORE DURING THE DAY TOO?
# -----------------------------------------------------------------------------
print("\n" + "=" * 80)
print("BONUS 1: DAYTIME HALO EFFECT (CORRELATIONAL DiD + CAUSAL EXPERIMENT CHECK)")
print("=" * 80)
# 1a. Naive cross-sectional comparison (high selection bias!)
uu["is_night_user"] = (uu["night_orders"] > 0).astype(int)
nu_day_post = uu.groupby("is_night_user").agg(
    users=("customer_id", "count"),
    pre_day_orders=("pre_orders", "mean"),
    post_day_orders=("day_orders", "mean"),
    pre_gmv=("pre_gmv", "mean"),
    post_day_gmv=("day_gmv", "mean"),
    night_orders=("night_orders", "mean"),
    post_day_cm=("day_cm", "mean"),
)
nu_day_post["did_orders"] = nu_day_post["post_day_orders"] - nu_day_post["pre_day_orders"]
nu_day_post["pct_change_orders"] = 100 * nu_day_post["did_orders"] / nu_day_post["pre_day_orders"]
print("1a. Observational Pre vs Post (Night users vs Non-night users):")
print(nu_day_post.round(4).to_string())

# DiD regression: day orders post - pre = alpha + beta * is_night_user
uu["delta_day_ord"] = uu["day_orders"] - uu["pre_orders"]
did_res = compare_means(uu, "delta_day_ord", group_col="is_night_user", treat=1, ctrl=0)
print(f"\nDiD (night user vs non-night user, post - pre day orders): {did_res['diff']:.4f} orders/user (95% CI [{did_res['ci95_lo']:.4f}, {did_res['ci95_hi']:.4f}], p={did_res['p_value']:.3e})")

# Repeat-night users (2+ night orders) vs 1-night vs 0-night
uu["night_tier"] = pd.cut(uu["night_orders"], bins=[-1, 0, 1, 2, 100], labels=["0 nights", "1 night", "2 nights", "3+ nights"])
tier_tbl = uu.groupby("night_tier", observed=False).agg(
    users=("customer_id", "count"),
    pre_day_ord=("pre_orders", "mean"),
    post_day_ord=("day_orders", "mean"),
    delta_ord=("delta_day_ord", "mean"),
    delta_pct=("delta_day_ord", lambda s: 100 * s.mean() / uu.loc[s.index, "pre_orders"].mean()),
    post_day_cm=("day_cm", "mean"),
    night_cm=("night_cm", "mean"),
)
print("\nDaytime ordering by Night Order Frequency Tier:")
print(tier_tbl.round(3).to_string())

# 1b. CAUSAL CHECK: Randomized free_delivery -> night orders -> daytime orders (ITT & IV/LATE!)
causal_day = compare_means(uu, "day_orders")
causal_delta_day = compare_means(uu, "delta_day_ord")
first_stage = compare_means(uu, "night_orders")
iv_wald = causal_day["diff"] / first_stage["diff"] if first_stage["diff"] != 0 else np.nan
iv_wald_delta = causal_delta_day["diff"] / first_stage["diff"] if first_stage["diff"] != 0 else np.nan
print(f"\n1b. CAUSAL ITT on DAY orders: diff={causal_day['diff']:.4f} (lift {causal_day['lift_pct']}%, 95% CI [{causal_day['ci95_lo']:.4f}, {causal_day['ci95_hi']:.4f}], p={causal_day['p_value']:.4f})")
print(f"    CAUSAL ITT on (post - pre) DAY orders: diff={causal_delta_day['diff']:.4f} (95% CI [{causal_delta_day['ci95_lo']:.4f}, {causal_delta_day['ci95_hi']:.4f}], p={causal_delta_day['p_value']:.4f})")
print(f"    Wald IV estimate (extra day orders per extra night order induced by free delivery): {iv_wald:.3f} (DiD IV: {iv_wald_delta:.3f})")

# Pre-post within-person for customers whose FIRST night order was in LW1-LW4 vs LW5-LW8 (event study!)
first_night = post_night.groupby("customer_id")["week_num"].min().reset_index(name="first_night_wk")
uu_es = uu.merge(first_night, on="customer_id", how="left")
es_rows = []
for grp_name, mask in [
    ("Never night", uu_es["first_night_wk"].isna()),
    ("First night W9-W12", uu_es["first_night_wk"].between(9, 12)),
    ("First night W13-W16", uu_es["first_night_wk"].between(13, 16)),
]:
    sub = uu_es[mask]
    es_rows.append({
        "cohort": grp_name,
        "users": len(sub),
        "pre_day_ord_per_wk": round(sub["pre_orders"].mean() / 8, 4),
        "post_day_ord_per_wk": round(sub["day_orders"].mean() / 8, 4),
        "change_pct": round(100 * (sub["day_orders"].mean() / sub["pre_orders"].mean() - 1), 2),
    })
print("\nCohort check (weekly daytime order rate pre vs post):")
print(pd.DataFrame(es_rows).to_string(index=False))

# Check daytime orders in W9-W12 vs W13-W16 for users who placed a night order in W9-W12
early_night_cids = set(first_night.loc[first_night["first_night_wk"].between(9, 10), "customer_id"])
day_early = post_day[post_day["week_num"].between(9, 10)].groupby("customer_id").size()
day_late = post_day[post_day["week_num"].between(11, 16)].groupby("customer_id").size() / 3.0  # per 2 weeks
pre_day_2w = pre.groupby("customer_id").size() / 4.0  # per 2 weeks
comp = pd.DataFrame({"customer_id": users["customer_id"]})
comp["early_night"] = comp["customer_id"].isin(early_night_cids).astype(int)
comp["pre_2w"] = comp["customer_id"].map(pre_day_2w).fillna(0)
comp["w9_10_2w"] = comp["customer_id"].map(day_early).fillna(0)
comp["w11_16_2w"] = comp["customer_id"].map(day_late).fillna(0)
comp["delta_late_vs_pre"] = comp["w11_16_2w"] - comp["pre_2w"]
print("\nEvent-study check: Early night adopters (W9-10) vs Non-adopters daytime orders per 2-week period:")
print(comp.groupby("early_night")[["pre_2w", "w9_10_2w", "w11_16_2w", "delta_late_vs_pre"]].mean().round(4).to_string())

# -----------------------------------------------------------------------------
# BONUS 2: 4-WEEK NIGHT DEMAND FORECAST (WEEKS 17-20: NOV 23 - DEC 20, 2026)
# -----------------------------------------------------------------------------
print("\n" + "=" * 80)
print("BONUS 2: 4-WEEK NIGHT DEMAND FORECAST (WITH BACKTEST ON LAST 14 DAYS)")
print("=" * 80)
daily_all = (
    post_night.groupby("order_date", as_index=False)
    .agg(night_orders=("order_id", "count"), gmv=("gmv", "sum"))
    .sort_values("order_date")
)
daily_all["date"] = pd.to_datetime(daily_all["order_date"])
daily_all["t"] = np.arange(len(daily_all))
daily_all["dow"] = daily_all["date"].dt.dayofweek

def fit_forecast(df_train, horizon=28):
    # OLS: y ~ t + C(dow)
    X_tr = pd.get_dummies(df_train[["dow"]], columns=["dow"], drop_first=True, dtype=float)
    X_tr["t"] = df_train["t"].values
    X_tr = sm.add_constant(X_tr, has_constant="add")
    y_tr = df_train["night_orders"].values
    model = sm.OLS(y_tr, X_tr).fit()
    
    # Forecast dates
    last_date = df_train["date"].max()
    last_t = df_train["t"].max()
    fut_dates = pd.date_range(last_date + pd.Timedelta(days=1), periods=horizon, freq="D")
    df_fut = pd.DataFrame({"date": fut_dates, "t": np.arange(last_t + 1, last_t + 1 + horizon), "dow": fut_dates.dayofweek})
    X_fut = pd.get_dummies(df_fut[["dow"]], columns=["dow"], drop_first=False, dtype=float)
    X_fut["t"] = df_fut["t"].values
    X_fut["const"] = 1.0
    for col in X_tr.columns:
        if col not in X_fut.columns:
            X_fut[col] = 0.0
    X_fut = X_fut[X_tr.columns]
    pred = model.get_prediction(X_fut).summary_frame(alpha=0.05)
    pred80 = model.get_prediction(X_fut).summary_frame(alpha=0.20)
    out = pd.DataFrame({
        "date": fut_dates.strftime("%Y-%m-%d"),
        "day_of_week": fut_dates.day_name(),
        "forecast": pred["mean"].clip(lower=0).round(1).values,
        "lo80": pred80["obs_ci_lower"].clip(lower=0).round(1).values,
        "hi80": pred80["obs_ci_upper"].clip(lower=0).round(1).values,
        "lo95": pred["obs_ci_lower"].clip(lower=0).round(1).values,
        "hi95": pred["obs_ci_upper"].clip(lower=0).round(1).values,
    })
    return model, out

# Backtest on last 14 days (train = first 42 days)
tr_bt = daily_all.iloc[:42].copy()
te_bt = daily_all.iloc[42:].copy()
m_bt, fc_bt = fit_forecast(tr_bt, horizon=14)
mae = np.mean(np.abs(te_bt["night_orders"].values - fc_bt["forecast"].values))
rmse = np.sqrt(np.mean((te_bt["night_orders"].values - fc_bt["forecast"].values) ** 2))
mape = 100 * np.mean(np.abs(te_bt["night_orders"].values - fc_bt["forecast"].values) / te_bt["night_orders"].values)
naive_mape = 100 * np.mean(np.abs(te_bt["night_orders"].values - tr_bt.groupby("dow")["night_orders"].mean().reindex(te_bt["dow"]).values) / te_bt["night_orders"].values)
cov95 = 100 * np.mean((te_bt["night_orders"].values >= fc_bt["lo95"].values) & (te_bt["night_orders"].values <= fc_bt["hi95"].values))
print(f"Backtest (last 14 days, W15-W16): MAE={mae:.1f} orders/day, RMSE={rmse:.1f}, MAPE={mape:.2f}% (Seasonal naive MAPE={naive_mape:.2f}%), 95% PI coverage={cov95:.1f}%")

# Full model forecast for W17-W20 (Nov 23 - Dec 20, 2026)
m_full, fc_full = fit_forecast(daily_all, horizon=28)
fc_full["forecast_week"] = ["W17 (Nov 23-29)"]*7 + ["W18 (Nov 30-Dec 6)"]*7 + ["W19 (Dec 7-13)"]*7 + ["W20 (Dec 14-20)"]*7
print(f"\nFull OLS trend slope: {m_full.params['t']:.3f} orders/day (p={m_full.pvalues['t']:.4f}, R2={m_full.rsquared:.3f})")
print("Day-of-week pattern in historical night orders:")
print(daily_all.groupby(daily_all["date"].dt.day_name())["night_orders"].mean().reindex(["Monday","Tuesday","Wednesday","Thursday","Friday","Saturday","Sunday"]).round(1).to_string())

print("\n4-Week Weekly Forecast (All Cities):")
wk_fc = fc_full.groupby("forecast_week", sort=False).agg(
    forecast_orders=("forecast", "sum"),
    lo80=("lo80", "sum"),
    hi80=("hi80", "sum"),
    lo95=("lo95", "sum"),
    hi95=("hi95", "sum"),
)
# Correct weekly PI variance from daily residual variance (sqrt(7) scaling for obs error, conservative note)
sigma = np.sqrt(m_full.mse_resid)
wk_fc["wk_lo80_approx"] = (wk_fc["forecast_orders"] - 1.2816 * sigma * np.sqrt(7)).round(0)
wk_fc["wk_hi80_approx"] = (wk_fc["forecast_orders"] + 1.2816 * sigma * np.sqrt(7)).round(0)
wk_fc["wk_lo95_approx"] = (wk_fc["forecast_orders"] - 1.96 * sigma * np.sqrt(7)).round(0)
wk_fc["wk_hi95_approx"] = (wk_fc["forecast_orders"] + 1.96 * sigma * np.sqrt(7)).round(0)
print(wk_fc[["forecast_orders", "wk_lo80_approx", "wk_hi80_approx", "wk_lo95_approx", "wk_hi95_approx"]].round(0).to_string())

# City-level 4-week forecasts
city_fc_list = []
city_fc_wk_rows = []
for city in ["Bengaluru", "Mumbai", "Gurugram", "Hyderabad"]:
    cd = (
        post_night[post_night["city"] == city]
        .groupby("order_date", as_index=False)
        .size()
        .rename(columns={"size": "night_orders"})
        .sort_values("order_date")
    )
    cd["date"] = pd.to_datetime(cd["order_date"])
    cd["t"] = np.arange(len(cd))
    cd["dow"] = cd["date"].dt.dayofweek
    mc, fcc = fit_forecast(cd, horizon=28)
    fcc["city"] = city
    fcc["forecast_week"] = ["W17 (Nov 23-29)"]*7 + ["W18 (Nov 30-Dec 6)"]*7 + ["W19 (Dec 7-13)"]*7 + ["W20 (Dec 14-20)"]*7
    city_fc_list.append(fcc)
    city_fc_wk_rows.append({
        "city": city,
        "hist_daily_avg": round(cd["night_orders"].mean(), 1),
        "trend_per_day": round(mc.params["t"], 3),
        "trend_p": round(mc.pvalues["t"], 4),
        "w17_20_total_fc": round(fcc["forecast"].sum(), 0),
        "avg_orders_per_store_night_fc": round(fcc["forecast"].sum() / (4 * 28), 1),
    })
city_fc_summary = pd.DataFrame(city_fc_wk_rows)
print("\nCity-level Forecast Summary (W17-W20, next 28 nights):")
print(city_fc_summary.to_string(index=False))

# Check profitability projection if fee is reinstated vs kept free!
avg_cm_ctrl = post_night[post_night["experiment_group"]=="control"]["contribution_margin"].mean()
avg_cm_treat = post_night[post_night["experiment_group"]=="free_delivery"]["contribution_margin"].mean()
print(f"\n8-week hist daily avg: {daily_all['night_orders'].mean():.1f} | 4-week fc daily avg: {fc_full['forecast'].mean():.1f}")
print(f"Estimated W17-W20 total CM at current mix: ₹{fc_full['forecast'].sum() * post_night['contribution_margin'].mean():,.0f}")

# -----------------------------------------------------------------------------
# SAVE ALL OUTPUTS
# -----------------------------------------------------------------------------
exp_summary = {
    "srm": {"n_treat": n_treat, "n_ctrl": n_ctrl, "chi2": float(srm_chi2), "p_value": float(srm_p)},
    "city_balance_p": float(city_p),
    "tenure_balance_p": float(p_tenure),
    "aa_user_level": aa_rows,
    "aa_order_level": aa_ord,
    "itt_metrics": [{**{"label": lbl}, **r} for lbl, r in itt_metrics],
    "cond_metrics": [{**{"label": lbl}, **r} for lbl, r in cond_metrics],
    "novelty_trend": {
        "slope_pp_per_week": float(slope),
        "intercept_pct": float(intercept),
        "r2": float(r_val**2),
        "p_value": float(p_trend),
        "early_lw1_4_lift_pct": float(early_lift),
        "late_lw5_8_lift_pct": float(late_lift),
        "panel_interaction_coef": float(reg.params["treat_x_lw"]),
        "panel_interaction_p": float(reg.pvalues["treat_x_lw"]),
    },
    "cuped": cuped_res,
    "incremental_economics": {
        "incremental_orders": float(incremental_orders),
        "total_fee_forgone_inr": float(total_fee_forgone),
        "net_vcm_delta_scaled_inr": float(net_vcm_delta_scaled),
        "net_vcm_delta_per_user_inr": float(net_vcm_delta_scaled / n_treat),
    },
    "halo_bonus1": {
        "did_diff_orders": float(did_res["diff"]),
        "did_ci95_lo": float(did_res["ci95_lo"]),
        "did_ci95_hi": float(did_res["ci95_hi"]),
        "did_p": float(did_res["p_value"]),
        "causal_itt_day_orders_diff": float(causal_day["diff"]),
        "causal_itt_day_orders_lift_pct": float(causal_day["lift_pct"]),
        "causal_itt_day_orders_p": float(causal_day["p_value"]),
        "causal_itt_delta_day_p": float(causal_delta_day["p_value"]),
        "wald_iv_day_per_night": float(iv_wald),
    },
    "forecast_bonus2": {
        "backtest_mae": float(mae),
        "backtest_rmse": float(rmse),
        "backtest_mape_pct": float(mape),
        "seasonal_naive_mape_pct": float(naive_mape),
        "backtest_95_coverage_pct": float(cov95),
        "trend_orders_per_day": float(m_full.params["t"]),
        "trend_p_value": float(m_full.pvalues["t"]),
        "r2": float(m_full.rsquared),
        "total_4wk_forecast": float(fc_full["forecast"].sum()),
    },
}

with open(OUT / "experiment_and_bonus.json", "w", encoding="utf-8") as f:
    json.dump(exp_summary, f, indent=2)
wk_df.to_csv(OUT / "exp_weekly.csv", index=False)
city_exp_df.to_csv(OUT / "exp_by_city.csv", index=False)
itt_df.to_csv(OUT / "exp_itt_table.csv", index=False)
cond_df.to_csv(OUT / "exp_cond_table.csv", index=False)
fc_full.to_csv(OUT / "forecast_daily_all.csv", index=False)
pd.concat(city_fc_list, ignore_index=True).to_csv(OUT / "forecast_daily_city.csv", index=False)
city_fc_summary.to_csv(OUT / "forecast_city_summary.csv", index=False)
daily_all[["order_date", "night_orders", "gmv"]].to_csv(OUT / "hist_daily_night.csv", index=False)
print("\nSaved all experiment and bonus outputs to outputs/.")
