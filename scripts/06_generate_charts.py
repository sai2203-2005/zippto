import json
from pathlib import Path
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
import matplotlib.ticker as mtick

OUT = Path("outputs")
CLEAN = Path("data_clean")
FIG = Path("reports/figures")
FIG.mkdir(parents=True, exist_ok=True)

# Global typography & style
plt.rcParams.update({
    "font.family": "DejaVu Sans",
    "font.size": 10,
    "axes.titlesize": 13,
    "axes.titleweight": "bold",
    "axes.labelsize": 10,
    "axes.spines.top": False,
    "axes.spines.right": False,
    "axes.edgecolor": "#CBD5E1",
    "axes.grid": True,
    "grid.color": "#E2E8F0",
    "grid.linewidth": 0.7,
    "grid.alpha": 0.8,
    "figure.facecolor": "white",
    "axes.facecolor": "white",
    "savefig.dpi": 200,
    "savefig.bbox": "tight",
})

NAVY = "#0F172A"
INDIGO = "#4F46E5"
BLUE = "#2563EB"
EMERALD = "#059669"
AMBER = "#D97706"
CORAL = "#DC2626"
SLATE = "#64748B"
LIGHT_BG = "#F8FAFC"

# Load data
orders = pd.read_csv(CLEAN / "orders_delivered_clean.csv")
post = orders[orders["is_post_launch"] == 1].copy()
post_n = post[post["is_night"] == 1].copy()
wk = pd.read_csv(OUT / "exp_weekly.csv")
city_exp = pd.read_csv(OUT / "exp_by_city.csv")
be_df = pd.read_csv(OUT / "breakeven.csv")
ctrl_city = pd.read_csv(OUT / "scenario_city_control.csv")
scenarios = pd.read_csv(OUT / "scenarios_pnl.csv")
fc_daily = pd.read_csv(OUT / "forecast_daily_all.csv")
hist_daily = pd.read_csv(OUT / "hist_daily_night.csv")
with open(OUT / "dq_summary.json") as f:
    dq = json.load(f)
with open(OUT / "experiment_and_bonus.json") as f:
    exp_json = json.load(f)

# -----------------------------------------------------------------------------
# FIGURE 1: Data Quality Funnel & Timestamp/Refund Traps
# -----------------------------------------------------------------------------
fig, axes = plt.subplots(1, 2, figsize=(14.5, 5.1), gridspec_kw={"width_ratios": [1.15, 1], "wspace": 0.48})

# Panel A: Cleaning Funnel
ax = axes[0]
stages = ["Raw rows\n(orders.csv)", "After dedup\n(order_id)", "After removing\ntest (C_TEST_QA)", "Clean delivered\n(excl. ref & canc)"]
vals = [dq["raw_rows"], dq["rows_after_dedup"], dq["rows_after_test_removal"], dq["delivered_orders_clean_16w"]]
colors = [SLATE, BLUE, INDIGO, EMERALD]
bars = ax.barh(stages[::-1], vals[::-1], color=colors[::-1], height=0.58, edgecolor="none")
for b, v in zip(bars, vals[::-1]):
    ax.text(v + 3500, b.get_y() + b.get_height()/2, f"{v:,}", va="center", fontweight="bold", color=NAVY, fontsize=9.5)
ax.set_xlim(0, 420000)
ax.xaxis.set_major_formatter(mtick.StrMethodFormatter("{x:,.0f}"))
ax.set_title("A. Order Cleaning Funnel (All 16 Weeks)", loc="left", pad=12)
ax.set_xlabel("Row count")
ax.grid(axis="y", visible=False)

# Panel B: Silent Traps (if unfixed)
ax = axes[1]
trap_labels = [
    "UTC night → day\n(misclassified)",
    "UTC day → night\n(misclassified)",
    "Refunds (day → night)\n(+6h lag trap)",
    "Refunds (night → day)\n(+6h lag trap)",
    "Cross-format dups\n(missed by exact)",
]
trap_vals = [
    dq["utc_night_misclassified_as_day_if_unfixed"],
    dq["utc_day_misclassified_as_night_if_unfixed"],
    dq["refunds_day_ord_stamped_in_night"],
    dq["refunds_night_ord_stamped_in_day"],
    dq["duplicate_order_id_rows_removed_total"] - dq["exact_duplicate_rows_all_cols"],
]
t_colors = [CORAL, CORAL, AMBER, AMBER, INDIGO]
bars = ax.barh(trap_labels[::-1], trap_vals[::-1], color=t_colors[::-1], height=0.58)
for b, v in zip(bars, trap_vals[::-1]):
    ax.text(v + 180, b.get_y() + b.get_height()/2, f"{v:,}", va="center", fontweight="bold", color=NAVY, fontsize=9.5)
ax.set_xlim(0, 10800)
ax.xaxis.set_major_formatter(mtick.StrMethodFormatter("{x:,.0f}"))
ax.set_title("B. Silent Data Traps Avoided", loc="left", pad=12)
ax.set_xlabel("Affected rows")
ax.grid(axis="y", visible=False)

fig.suptitle("Data Quality Audit: Cleaning Funnel & High-Impact Planted Issues", fontsize=14.5, fontweight="bold", color=NAVY, y=1.03)
fig.text(0.01, -0.04, f"Source: Zippto Night Owl v1.1 (orders.csv, n=340,249 raw rows). Removed: {dq['duplicate_order_id_rows_removed_total']:,} dups (1,133 exact + 2,569 cross-format) & {dq['test_rows_removed_after_dedup']:,} test orders. City variants fixed: {dq['city_variant_raw_rows_fixed']:,}. UTC rows: {dq['utc_raw_rows']:,} (30.04%).", fontsize=8, color=SLATE)
plt.savefig(FIG / "01_dq_traps.png")
plt.close()

# -----------------------------------------------------------------------------
# FIGURE 2: Unit Economics Bridge (Day vs Night Control vs Night Free Delivery)
# -----------------------------------------------------------------------------
def ue_parts(df, night_store_per_ord=0.0):
    gm = (0.22 * (df["gmv"] - df["discount"])).mean()
    fee = df["delivery_fee"].mean()
    rider = -df["rider_cost_per_order"].mean()
    pkg = -df["packaging_cost"].mean()
    store = -night_store_per_ord
    cm = gm + fee + rider + pkg + store
    return [gm, fee, rider, pkg, store, cm]

day_df = post[post["is_night"] == 0]
ctrl_n = post_n[post_n["experiment_group"] == "control"]
treat_n = post_n[post_n["experiment_group"] == "free_delivery"]

groups = [
    ("Day Orders\n(06–24 IST, n=144,383)", ue_parts(day_df, 0.0)),
    ("Night · Control\n(₹25 fee, n=13,589)", ue_parts(ctrl_n, ctrl_n["night_store_cost"].mean())),
    ("Night · Free Delivery\n(₹0 fee, n=15,754)", ue_parts(treat_n, treat_n["night_store_cost"].mean())),
]
labels = ["Goods GM\n(22% net)", "Delivery\nFee", "Rider\nCost", "Pkg\nCost", "Night\nStore", "CM /\nOrder"]

fig, axes = plt.subplots(1, 3, figsize=(15.0, 4.9), sharey=True, gridspec_kw={"wspace": 0.14})
for ax, (title, vals) in zip(axes, groups):
    running = 0
    for i, (lbl, v) in enumerate(zip(labels, vals)):
        if i < len(labels) - 1:
            bottom = running if v >= 0 else running + v
            color = EMERALD if v >= 0 else (CORAL if i in (2, 4) else AMBER)
            ax.bar(i, abs(v), bottom=bottom, color=color, width=0.62, edgecolor="white", linewidth=0.8)
            y_txt = bottom + abs(v) + 3 if v >= 0 else bottom - 9
            ax.text(i, y_txt, f"{v:+.0f}", ha="center", va="bottom" if v >= 0 else "top", fontsize=8.5, fontweight="bold", color=NAVY)
            running += v
            # connector
            ax.plot([i + 0.31, i + 0.69], [running, running], color="#94A3B8", linestyle="--", linewidth=0.7)
        else:
            color = EMERALD if v >= 0 else CORAL
            ax.bar(i, v, color=color, width=0.62, edgecolor=NAVY, linewidth=0.9)
            y_txt = v + 4 if v >= 0 else v - 5
            ax.text(i, y_txt, f"₹{v:+.2f}", ha="center", va="bottom" if v >= 0 else "top", fontsize=9.5, fontweight="bold", color=color)
    ax.axhline(0, color=NAVY, linewidth=1)
    ax.set_xticks(range(len(labels)))
    ax.set_xticklabels(labels, fontsize=7.8)
    ax.set_title(title, fontsize=11, pad=10, color=NAVY)
    ax.set_ylim(-52, 165)
    ax.grid(axis="x", visible=False)

axes[0].set_ylabel("INR per delivered order (₹)")
fig.suptitle("Unit Economics Waterfall: Blended Night Orders Lose ₹21.52 — Driven by Store Cost & Fee Waivers", fontsize=13.5, fontweight="bold", color=NAVY, y=1.03)
fig.text(0.01, -0.02, "Note: Exact cost_sheet.json formula (CM = 22%*(GMV - discount) + delivery fee - rider - packaging - allocated night store cost). Including refund GM hit lowers night CM by ~₹2.84/order (blended -₹24.36).", fontsize=8, color=SLATE)
plt.savefig(FIG / "02_ue_waterfall.png")
plt.close()

# -----------------------------------------------------------------------------
# FIGURE 3: City Density vs Contribution Margin (Breakeven Curve)
# -----------------------------------------------------------------------------
fig, ax = plt.subplots(figsize=(9.5, 5.2))
x_curve = np.linspace(15, 65, 200)
y_blended = 48.71 - 2300.0 / x_curve
y_ctrl = 61.99 - 2300.0 / x_curve
y_treat = 37.26 - 2300.0 / x_curve

ax.plot(x_curve, y_ctrl, color=EMERALD, linewidth=2.3, label="Full ₹25 fee (Control) · BE = 37.1 ord/store-night")
ax.plot(x_curve, y_blended, color=INDIGO, linewidth=2.0, linestyle="--", label="Blended actual (50% free) · BE = 47.2 ord/store-night")
ax.plot(x_curve, y_treat, color=CORAL, linewidth=1.8, linestyle=":", label="Free delivery (₹0 fee) · BE = 61.7 ord/store-night")
ax.axhline(0, color=NAVY, linewidth=1.1, alpha=0.8)
ax.axhspan(-85, 0, color="#FEE2E2", alpha=0.22, zorder=0)

# Plot actual blended city points
cn_n = be_df[be_df["city"] != "All Cities"].copy()
offsets = {"Bengaluru": (1.6, 4.0), "Mumbai": (1.2, -13.5), "Gurugram": (1.5, -10.5), "Hyderabad": (-5.8, 12.0)}
for _, r in cn_n.iterrows():
    ax.scatter(r["orders_per_store_night"], r["cm_per_order"], s=180, color=NAVY, zorder=5, edgecolor="white", linewidth=1.5)
    dx, dy = offsets[r["city"]]
    ax.annotate(
        f"{r['city']}\n({r['orders_per_store_night']:.1f} ord/sn | ₹{r['cm_per_order']:+.2f})",
        (r["orders_per_store_night"], r["cm_per_order"]),
        xytext=(r["orders_per_store_night"] + dx, r["cm_per_order"] + dy),
        fontsize=8.6, fontweight="bold", color=NAVY,
        bbox=dict(boxstyle="round,pad=0.25", facecolor="white", edgecolor="#CBD5E1", alpha=0.92),
    )

# Plot projected GUR/HYD consolidated points at ₹25 fee (42.8 / 43.2 ord/sn!)
for _, r in ctrl_city[ctrl_city["city"].isin(["Gurugram", "Hyderabad"])].iterrows():
    new_x = r["orders_per_sn_4stores"] * 2
    new_y = r["var_cm_at_25_fee"] - 2300 / new_x
    old_x = r["orders_per_sn_4stores"]
    old_y = r["var_cm_at_25_fee"] - 2300 / old_x
    ax.annotate("", xy=(new_x, new_y), xytext=(old_x, old_y),
                arrowprops=dict(arrowstyle="->", color=EMERALD, lw=1.6, ls="--", alpha=0.8))
    ax.scatter(new_x, new_y, s=110, color=EMERALD, marker="D", zorder=6, edgecolor="white", linewidth=1)

ax.text(44.2, 18.0, "Projected GUR/HYD\n(4→2 stores, ₹25 fee)\n+₹7 to +₹10/order", fontsize=8.2, color=EMERALD, fontweight="bold",
        bbox=dict(boxstyle="round,pad=0.25", facecolor="white", edgecolor=EMERALD, alpha=0.92))
ax.set_xlim(16, 62)
ax.set_ylim(-78, 30)
ax.set_xlabel("Orders per Store-Night (night-enabled stores, 00:00–04:00 IST)")
ax.set_ylabel("Contribution Margin per Night Order (₹)")
ax.set_title("Night Unit Economics Are a Store-Density & Pricing Problem, Not a Category Problem", loc="left", pad=12)
ax.legend(loc="lower right", frameon=True, facecolor="white", edgecolor="#CBD5E1", fontsize=8.7)
fig.text(0.01, -0.02, "Source: Cleaned post-launch night orders (n=29,343 across 16 stores × 56 nights = 896 store-nights). Diamonds show GUR & HYD after 4→2 store consolidation at ₹25 fee (0% demand loss).", fontsize=8, color=SLATE)
plt.savefig(FIG / "03_ue_city_breakeven.png")
plt.close()

# -----------------------------------------------------------------------------
# FIGURE 4: EXPERIMENT NOVELTY EFFECT (THE MONEY CHART!)
# -----------------------------------------------------------------------------
fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13.5, 4.9))

# Panel A: Weekly % lift with 95% CI
x = wk["launch_week"].values
y = wk["lift_pct"].values
y_err_lo = y - wk["lift_ci_lo"].values
y_err_hi = wk["lift_ci_hi"].values - y
ax1.errorbar(x, y, yerr=[y_err_lo, y_err_hi], fmt="o", color=INDIGO, ecolor=INDIGO, elinewidth=1.8, capsize=5, markersize=8, zorder=4, label="Weekly lift (95% CI)")
# Trend line
slope = exp_json["novelty_trend"]["slope_pp_per_week"]
intercept = exp_json["novelty_trend"]["intercept_pct"]
p_tr = exp_json["novelty_trend"]["p_value"]
r2_tr = exp_json["novelty_trend"]["r2"]
ax1.plot(x, intercept + slope * x, color=CORAL, linewidth=2.2, linestyle="--", label=f"Trend: {slope:.2f} pp/wk (R²={r2_tr:.2f}, p={p_tr:.4f})")
ax1.axhline(0, color=NAVY, linewidth=1.1)
ax1.axhline(14.85, color=SLATE, linewidth=1.2, linestyle=":", label="8-wk pooled lift: +14.85%")
for xi, yi in zip(x, y):
    offset_y = 6.2 if xi != 8 else 6.0
    ax1.text(xi, yi + offset_y, f"{yi:+.1f}%", ha="center", va="bottom", fontsize=8.1, fontweight="bold", color=NAVY,
             bbox=dict(boxstyle="round,pad=0.12", facecolor="white", edgecolor="none", alpha=0.82))
ax1.set_xticks(x)
ax1.set_xticklabels([f"LW{i}" for i in x])
ax1.set_ylim(-14, 52)
ax1.set_ylabel("Free Delivery vs Control Lift (%)")
ax1.set_xlabel("Weeks Since Launch (LW1 = Sep 28, LW8 = Nov 16)")
ax1.set_title("A. Treatment Lift Collapsed to 0% by Week 8", loc="left", pad=10)
ax1.legend(loc="upper right", fontsize=8.1, frameon=True, facecolor="white")

# Panel B: Weekly Orders / User (Control flat vs Treatment decaying!)
ax2.plot(x, wk["rate_treat"], marker="o", linewidth=2.3, markersize=7, color=CORAL, label="Free delivery (₹0 fee) · -61.4 ord/wk (p=0.002)")
ax2.plot(x, wk["rate_ctrl"], marker="s", linewidth=2.3, markersize=7, color=EMERALD, label="Control (₹25 fee) · +9.8 ord/wk (p=0.228, flat)")
ax2.fill_between(x, wk["rate_ctrl"], wk["rate_treat"], where=(wk["rate_treat"] >= wk["rate_ctrl"]), color=AMBER, alpha=0.18, label="Transient novelty lift")
ax2.set_xticks(x)
ax2.set_xticklabels([f"LW{i}" for i in x])
ax2.set_ylim(0.068, 0.118)
ax2.set_ylabel("Night Orders per Assigned User")
ax2.set_xlabel("Weeks Since Launch (LW1 = Sep 28, LW8 = Nov 16)")
ax2.set_title("B. Novelty Decay — Not Organic Growth Drop", loc="left", pad=10)
ax2.legend(loc="upper right", fontsize=8.0, frameon=True, facecolor="white")

fig.suptitle("Free-Delivery Experiment: +14.85% Pooled Lift Masks a Complete Decay to -0.03% by Week 8", fontsize=13.5, fontweight="bold", color=NAVY, y=1.03)
fig.text(0.01, -0.02, "Source: 42,000 randomized users (21,098 free_delivery vs 20,902 control; SRM p=0.339). Cluster-robust panel interaction treat × week = -0.0034 orders/user/wk (z=-7.52, p<0.0001).", fontsize=8, color=SLATE)
plt.savefig(FIG / "04_exp_novelty.png")
plt.close()

# -----------------------------------------------------------------------------
# FIGURE 5: Experiment ITT Forest Plot & Bonus 1 Daytime Halo Check
# -----------------------------------------------------------------------------
itt_df = pd.read_csv(OUT / "exp_itt_table.csv")
sel_labels = [
    ("ITT: Night conversion (%)", "Night Conversion\n(any night order)"),
    ("ITT: Night repeat 2+ (%)", "Night Repeat 2+\n(share of all users)"),
    ("ITT: Night orders / user", "Night Orders / User\n(8-wk pooled)"),
    ("ITT: Night GMV / user (INR)", "Night GMV / User"),
    ("ITT: Night Net Rev / user (INR)", "Night Net Revenue / User"),
    ("ITT: Night Var CM / user (INR)", "Night Var CM / User\n(excl. store cost)"),
    ("ITT: Day orders / user (Halo!)", "Day Orders / User\n(Halo check)"),
    ("ITT: Total CM / user (INR)", "Total CM / User\n(Night + Day)"),
]
rows = []
for raw_l, disp_l in sel_labels:
    r = itt_df[itt_df["label"] == raw_l].iloc[0]
    rows.append((disp_l, r["lift_pct"], r["lift_ci_lo"], r["lift_ci_hi"], r["p_value"]))

fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13.5, 5.0), gridspec_kw={"width_ratios": [1.3, 1]})

y_pos = np.arange(len(rows))[::-1]
for yp, (lbl, lift, lo, hi, p) in zip(y_pos, rows):
    col = CORAL if ("CM" in lbl or "Net Rev" in lbl) and lift < 0 else (EMERALD if p < 0.05 and lift > 0 else SLATE)
    ax1.errorbar(lift, yp, xerr=[[lift - lo], [hi - lift]], fmt="o", color=col, ecolor=col, elinewidth=2.2, capsize=4, markersize=8)
    txt = f"{lift:+.1f}% (p<0.001)" if p < 0.001 else f"{lift:+.1f}% (p={p:.3f})"
    x_txt = hi + 1.5 if lift >= 0 else lo - 1.5
    ha = "left" if lift >= 0 else "right"
    ax1.text(x_txt, yp, txt, va="center", ha=ha, fontsize=7.9, fontweight="bold", color=col)
ax1.axvline(0, color=NAVY, linewidth=1.1, linestyle="--")
ax1.set_yticks(y_pos)
ax1.set_yticklabels([r[0] for r in rows], fontsize=8.8)
ax1.set_xlim(-64, 39)
ax1.set_xlabel("% Lift: Free Delivery vs Control (95% Welch CI)")
ax1.set_title("A. Causal ITT Effects Across Key Metrics", loc="left", pad=10)
ax1.grid(axis="y", visible=False)

# Panel B: City-level % Lift vs Variable CM Impact
y_c = np.arange(len(city_exp))[::-1]
for yc, (_, r) in zip(y_c, city_exp.iterrows()):
    col = INDIGO if r["p_value"] < 0.05 else SLATE
    ax2.errorbar(r["lift_pct"], yc, xerr=[[r["lift_pct"] - r["lift_ci_lo"]], [r["lift_ci_hi"] - r["lift_pct"]]],
                 fmt="s", color=col, ecolor=col, elinewidth=2.2, capsize=4, markersize=8)
    ax2.text(r["lift_ci_hi"] + 1.2, yc, f"+{r['lift_pct']:.1f}%\nΔCM: ₹{r['var_cm_diff_per_user']:.2f}/u", va="center", fontsize=8, color=NAVY)
ax2.axvline(0, color=NAVY, linewidth=1.1, linestyle="--")
ax2.set_yticks(y_c)
ax2.set_yticklabels(city_exp["city"], fontsize=9.5, fontweight="bold")
ax2.set_xlim(-6, 48)
ax2.set_xlabel("Night Orders / User Lift (%) · 95% CI")
ax2.set_title("B. Every City Lost Margin Under Free Delivery", loc="left", pad=10)
ax2.grid(axis="y", visible=False)

fig.suptitle("Experiment Impact Summary: Volume Up (+14.9% Pooled), Margin Down (-31.0%), No Daytime Halo (+0.95%, n.s.)", fontsize=13.2, fontweight="bold", color=NAVY, y=1.03)
fig.text(0.01, -0.02, "Source: ITT comparison across 42,000 assigned users (W9–W16). Daytime halo check: observational DiD = -0.053 ord/user (p=0.089); causal ITT = +0.033 ord/user (+0.95%, p=0.275).", fontsize=8, color=SLATE)
plt.savefig(FIG / "05_exp_forest_and_halo.png")
plt.close()

# -----------------------------------------------------------------------------
# FIGURE 6: 4-Week Night Demand Forecast & Strategic Scenario P&L
# -----------------------------------------------------------------------------
fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(14.8, 5.1), gridspec_kw={"width_ratios": [1.22, 1], "wspace": 0.45})

# Panel A: History + Forecast (OLS vs Control Steady State!)
hist_daily["date"] = pd.to_datetime(hist_daily["order_date"])
fc_daily["date"] = pd.to_datetime(fc_daily["date"])

# Compute control scaled daily series
ctrl_daily = post_n[post_n["experiment_group"] == "control"].groupby("order_date").size().reset_index(name="n")
ctrl_daily["date"] = pd.to_datetime(ctrl_daily["order_date"])
ctrl_scale = 42000 / 20902
ctrl_daily["scaled"] = ctrl_daily["n"] * ctrl_scale

ax1.plot(hist_daily["date"], hist_daily["night_orders"], color=NAVY, linewidth=1.6, alpha=0.85, label="Actual total (50% free deliv)")
ax1.plot(ctrl_daily["date"], ctrl_daily["scaled"], color=EMERALD, linewidth=1.4, alpha=0.75, linestyle=":", label="Control steady-state (scaled 42k)")
ax1.plot(fc_daily["date"], fc_daily["forecast"], color=INDIGO, linewidth=2.3, label="OLS forecast (W17–W20, MAPE=4.6%)")
ax1.fill_between(fc_daily["date"], fc_daily["lo95"], fc_daily["hi95"], color=INDIGO, alpha=0.14, label="95% prediction interval")
ax1.fill_between(fc_daily["date"], fc_daily["lo80"], fc_daily["hi80"], color=INDIGO, alpha=0.22, label="80% prediction interval")
ax1.axhline(ctrl_daily["scaled"].mean(), color=EMERALD, linewidth=1.3, linestyle="--", alpha=0.8)
ax1.axvline(pd.Timestamp("2026-11-22"), color=SLATE, linestyle="--", linewidth=1.0)
ax1.text(pd.Timestamp("2026-11-24"), 615, "Forecast →\n(Nov 23–Dec 20)", fontsize=8, color=INDIGO, fontweight="bold")
ax1.set_ylim(380, 660)
ax1.set_ylabel("Night Orders per Day (All Cities)")
ax1.set_title("A. 4-Week Night Demand Forecast (Bonus 2)", loc="left", pad=10)
ax1.legend(loc="lower left", fontsize=7.6, frameon=True, facecolor="white")
ax1.tick_params(axis="x", rotation=22)

# Panel B: Scenario P&L (Annualized INR Lakhs)
sc_plot = scenarios.copy()
sc_labels = [
    "A. Status Quo\n(16 st, 50% free)",
    "B. End Free Deliv\n(16 st, ₹25 fee)",
    "C. Consolidate GUR/HYD\n(12 st, 0% drop) ★",
    "C'. Consolidate GUR/HYD\n(12 st, -10% drop)",
    "D. BEN + MUM Only\n(8 st, ₹25 fee)",
    "E. Shut Down Night\n(0 stores)",
]
ann_lakhs = sc_plot["annualized_cm"].values / 1e5
sc_colors = [CORAL, AMBER, EMERALD, "#10B981", BLUE, SLATE]
bars = ax2.barh(sc_labels[::-1], ann_lakhs[::-1], color=sc_colors[::-1], height=0.6)
for b, v in zip(bars, ann_lakhs[::-1]):
    x_pos = v + 1.1 if v >= 0 else v - 1.1
    ha = "left" if v >= 0 else "right"
    ax2.text(x_pos, b.get_y() + b.get_height()/2, f"₹{v:+.1f}L/yr", va="center", ha=ha, fontsize=8.4, fontweight="bold", color=NAVY)
ax2.axvline(0, color=NAVY, linewidth=1.1)
ax2.set_xlim(-56, 22)
ax2.set_xlabel("Annualized Contribution Margin (₹ Lakhs / year)")
ax2.set_title("B. Strategic Scenarios: +₹50.6L/yr Swing Possible", loc="left", pad=10)
ax2.grid(axis="y", visible=False)

fig.suptitle("Forward Outlook: Demand Stabilizes Near ~488/day (Control Floor); Pricing + Consolidation Flips Night Profitable", fontsize=13.0, fontweight="bold", color=NAVY, y=1.03)
fig.text(0.01, -0.02, "Note: Apparent downward OLS slope (-1.05 ord/day) is driven by free-delivery novelty decay (-1.24/day, p<0.001) while control is flat (+0.20/day, p=0.135). ★ Recommended option.", fontsize=8, color=SLATE)
plt.savefig(FIG / "06_forecast_scenarios.png")
plt.close()

print("Generated all 6 publication-grade figures in reports/figures/.")
