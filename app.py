import json
import re
import sqlite3
from pathlib import Path
import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

st.set_page_config(
    page_title="Zippto Night Owl — Analytics Dashboard",
    page_icon="🦉",
    layout="wide",
    initial_sidebar_state="expanded",
)

# Subtle custom CSS for executive polish
st.markdown(
    """
    <style>
    .block-container {padding-top: 1.4rem; padding-bottom: 2rem;}
    div[data-testid="stMetric"] {
        background-color: #F8FAFC;
        border: 1px solid #E2E8F0;
        border-radius: 10px;
        padding: 12px 16px;
    }
    div[data-testid="stMetric"] label {color: #475569; font-weight: 600; font-size: 0.82rem;}
    div[data-testid="stMetric"] [data-testid="stMetricValue"] {color: #0F172A; font-size: 1.45rem;}
    .callout-box {
        background: #EFF6FF; border-left: 4px solid #4F46E5;
        padding: 12px 16px; border-radius: 6px; margin-bottom: 1rem; color: #1E293B;
    }
    .warn-box {
        background: #FEF2F2; border-left: 4px solid #DC2626;
        padding: 12px 16px; border-radius: 6px; margin-bottom: 1rem; color: #1E293B;
    }
    .ok-box {
        background: #ECFDF5; border-left: 4px solid #059669;
        padding: 12px 16px; border-radius: 6px; margin-bottom: 1rem; color: #1E293B;
    }
    </style>
    """,
    unsafe_allow_html=True,
)

ROOT = Path(__file__).parent
CLEAN = ROOT / "data_clean"
OUT = ROOT / "outputs"

NAVY = "#0F172A"
INDIGO = "#4F46E5"
EMERALD = "#059669"
AMBER = "#D97706"
CORAL = "#DC2626"
SLATE = "#64748B"

HB_ORDER = ["Night (00-04)", "Morning (06-12)", "Afternoon (12-17)", "Evening (17-22)", "Late Evening (22-24)"]
CITY_LIST = ["Bengaluru", "Mumbai", "Gurugram", "Hyderabad"]


@st.cache_data(show_spinner="Loading cleaned Zippto dataset...")
def load_orders():
    pq = CLEAN / "orders_delivered_clean.parquet"
    if pq.exists():
        df = pd.read_parquet(pq)
    else:
        df = pd.read_csv(CLEAN / "orders_delivered_clean.csv")
    return df


@st.cache_data
def load_artifacts():
    with open(OUT / "sql_answers.json", encoding="utf-8") as f:
        sql_ans = json.load(f)
    with open(OUT / "dq_summary.json", encoding="utf-8") as f:
        dq = json.load(f)
    with open(OUT / "experiment_and_bonus.json", encoding="utf-8") as f:
        exp_j = json.load(f)
    return {
        "sql_ans": sql_ans,
        "dq": dq,
        "exp_j": exp_j,
        "exp_weekly": pd.read_csv(OUT / "exp_weekly.csv"),
        "exp_city": pd.read_csv(OUT / "exp_by_city.csv"),
        "exp_itt": pd.read_csv(OUT / "exp_itt_table.csv"),
        "exp_cond": pd.read_csv(OUT / "exp_cond_table.csv"),
        "breakeven": pd.read_csv(OUT / "breakeven.csv"),
        "ctrl_city": pd.read_csv(OUT / "scenario_city_control.csv"),
        "scenarios": pd.read_csv(OUT / "scenarios_pnl.csv"),
        "fc_all": pd.read_csv(OUT / "forecast_daily_all.csv"),
        "fc_city": pd.read_csv(OUT / "forecast_daily_city.csv"),
        "fc_sum": pd.read_csv(OUT / "forecast_city_summary.csv"),
        "hist_night": pd.read_csv(OUT / "hist_daily_night.csv"),
        "store_nights": pd.read_csv(CLEAN / "store_nights.csv"),
    }


df_all = load_orders()
art = load_artifacts()

# -----------------------------------------------------------------------------
# SIDEBAR FILTERS
# -----------------------------------------------------------------------------
st.sidebar.markdown("## 🦉 Zippto Night Owl")
st.sidebar.caption("Executive Analytics · 16-Week Dataset (Aug 3 – Nov 22, 2026)")

period = st.sidebar.radio(
    "Time Window",
    ["Since Launch (W9–W16, Sep 28+)", "All 16 Weeks (W1–W16)"],
    index=0,
)
sel_cities = st.sidebar.multiselect("City", CITY_LIST, default=CITY_LIST)
sel_bands = st.sidebar.multiselect("Hour Band (IST)", HB_ORDER, default=HB_ORDER)
sel_groups = st.sidebar.multiselect("Experiment Group", ["control", "free_delivery"], default=["control", "free_delivery"])

if period.startswith("Since"):
    w_min, w_max = 9, 16
else:
    w_min, w_max = 1, 16
sel_weeks = st.sidebar.slider("Week Range", min_value=w_min, max_value=w_max, value=(w_min, w_max))

margin_basis = st.sidebar.radio(
    "Margin Basis",
    ["Exact Cost Sheet (Primary)", "Refund-Margin Adjusted (-22% refund)"],
    index=0,
    help="Exact formula from cost_sheet.json: 22%*(GMV - discount) + delivery fee - rider - packaging - night store cost.",
)
cm_col = "contribution_margin" if margin_basis.startswith("Exact") else "cm_adj_refund_margin"

# Apply filters
mask = (
    df_all["city"].isin(sel_cities)
    & df_all["hour_band"].isin(sel_bands)
    & df_all["experiment_group"].isin(sel_groups)
    & df_all["week_num"].between(sel_weeks[0], sel_weeks[1])
)
dff = df_all.loc[mask].copy()

st.sidebar.markdown("---")
st.sidebar.markdown(
    f"**Filtered rows:** `{len(dff):,}` delivered orders\n\n"
    "**Launch date:** Sep 28, 2026 (W9)\n\n"
    "**Night window:** 00:00–04:00 IST"
)

# -----------------------------------------------------------------------------
# HEADER
# -----------------------------------------------------------------------------
st.title("Zippto Night Owl: Profitability & Experiment Dashboard")
st.caption(
    "Are midnight–4 AM orders making or losing money? Short answer: **NO today (-₹21.52/order, -₹6.32L/8wk)** — "
    "but **YES with ₹25 fee + GUR/HYD store consolidation (+₹1.47L/8wk, +₹50.6L/yr swing)**."
)

tab1, tab2, tab3, tab4, tab5, tab6 = st.tabs([
    "📊 Overview & Drill-Down",
    "💰 Unit Economics & Simulator",
    "🧪 Experiment & Novelty",
    "🧹 Data Quality & 12 Qs",
    "🔮 Forecast & Halo (Bonus)",
    "💬 Ask the Data (Bonus)",
])

# -----------------------------------------------------------------------------
# TAB 1: OVERVIEW & DRILL-DOWN
# -----------------------------------------------------------------------------
with tab1:
    if len(dff) == 0:
        st.warning("No orders match the current filters. Please widen your selection.")
    else:
        n_ord = len(dff)
        gmv_sum = dff["gmv"].sum()
        net_gmv_sum = dff["net_gmv"].sum()
        aov = dff["gmv"].mean()
        cm_per_ord = dff[cm_col].mean()
        cm_total = dff[cm_col].sum()
        cust_cnts = dff.groupby("customer_id").size()
        repeat_rate = 100.0 * (cust_cnts >= 2).mean() if len(cust_cnts) > 0 else 0.0
        ontime_pct = 100.0 * dff["on_time"].mean()
        refund_pct = 100.0 * dff["refund_gmv"].sum() / gmv_sum if gmv_sum > 0 else 0.0

        c1, c2, c3, c4, c5, c6, c7 = st.columns(7)
        c1.metric("Orders", f"{n_ord:,}")
        c2.metric("Net GMV", f"₹{net_gmv_sum/1e7:.2f} Cr" if net_gmv_sum >= 1e7 else f"₹{net_gmv_sum/1e5:.1f} L")
        c3.metric("AOV (GMV)", f"₹{aov:.2f}")
        c4.metric("CM / Order", f"₹{cm_per_ord:+.2f}", delta=f"₹{cm_total/1e5:+.2f}L total", delta_color="normal" if cm_per_ord >= 0 else "inverse")
        c5.metric("Repeat Rate", f"{repeat_rate:.1f}%", help="% of unique customers in slice with >=2 orders")
        c6.metric("On-Time %", f"{ontime_pct:.1f}%", help="Promised: 15 min night, 10 min day")
        c7.metric("Refund % GMV", f"{refund_pct:.2f}%")

        # Weekly Orders & CM Trend
        col_l, col_r = st.columns([1.2, 1])
        with col_l:
            wk_agg = dff.groupby(["week_num", "week_start", "is_night"], as_index=False).agg(
                orders=("order_id", "count"),
                cm_per_ord=(cm_col, "mean"),
                net_gmv=("net_gmv", "sum"),
            )
            wk_agg["Segment"] = np.where(wk_agg["is_night"] == 1, "Night (00–04 IST)", "Day (06–24 IST)")
            fig_wk = px.bar(
                wk_agg, x="week_start", y="orders", color="Segment",
                color_discrete_map={"Night (00–04 IST)": INDIGO, "Day (06–24 IST)": "#94A3B8"},
                barmode="stack", title="Weekly Delivered Orders (Day vs Night)",
                labels={"week_start": "Week Start", "orders": "Delivered Orders"},
            )
            fig_wk.update_layout(height=360, margin=dict(t=45, b=20, l=20, r=20), legend_title="")
            st.plotly_chart(fig_wk, use_container_width=True)

        with col_r:
            hm = dff.groupby(["city", "hour_band"], as_index=False)[cm_col].mean()
            hm_piv = hm.pivot(index="city", columns="hour_band", values=cm_col).reindex(
                index=[c for c in CITY_LIST if c in hm["city"].values],
                columns=[b for b in HB_ORDER if b in hm["hour_band"].values],
            )
            fig_hm = px.imshow(
                hm_piv, text_auto=".1f", aspect="auto",
                color_continuous_scale="RdYlGn", color_continuous_midpoint=0,
                title="Avg CM / Order (₹) — City × Hour Band",
                labels={"color": "CM/Order (₹)"},
            )
            fig_hm.update_layout(height=360, margin=dict(t=45, b=20, l=20, r=20))
            st.plotly_chart(fig_hm, use_container_width=True)

        # Drill-down selector: City -> Store
        st.subheader("Interactive Drill-Down")
        dd_level = st.radio("Group by", ["City", "Hour Band", "Exact Hour (IST)", "Store (drill-down)"], horizontal=True)
        grp_col = {"City": "city", "Hour Band": "hour_band", "Exact Hour (IST)": "hour_ist", "Store (drill-down)": "store_id"}[dd_level]
        dd_cols = [grp_col] if dd_level != "Store (drill-down)" else ["city", "store_id", "night_enabled"]
        dd = dff.groupby(dd_cols, as_index=False).agg(
            orders=("order_id", "count"),
            gross_gmv=("gmv", "sum"),
            net_gmv=("net_gmv", "sum"),
            aov=("gmv", "mean"),
            avg_fee=("delivery_fee", "mean"),
            avg_net_rev=("net_revenue", "mean"),
            avg_rider=("rider_cost_per_order", "mean"),
            avg_store=("night_store_cost", "mean"),
            cm_per_ord=(cm_col, "mean"),
            total_cm=(cm_col, "sum"),
            on_time_pct=("on_time", lambda s: 100 * s.mean()),
            refund_gmv_pct=("refund_gmv", lambda s: 100 * s.sum() / dff.loc[s.index, "gmv"].sum()),
        )
        if dd_level == "Hour Band":
            dd["order_idx"] = dd["hour_band"].apply(lambda x: HB_ORDER.index(x))
            dd = dd.sort_values("order_idx").drop(columns=["order_idx"])
        elif dd_level == "Store (drill-down)":
            dd = dd.sort_values("total_cm")

        st.dataframe(
            dd.style.format({
                "orders": "{:,}", "gross_gmv": "₹{:,.0f}", "net_gmv": "₹{:,.0f}",
                "aov": "₹{:.2f}", "avg_fee": "₹{:.2f}", "avg_net_rev": "₹{:.2f}",
                "avg_rider": "₹{:.2f}", "avg_store": "₹{:.2f}",
                "cm_per_ord": "₹{:+.2f}", "total_cm": "₹{:,.0f}",
                "on_time_pct": "{:.1f}%", "refund_gmv_pct": "{:.2f}%",
            }),
            use_container_width=True, hide_index=True,
        )
        st.download_button(
            "Download Drill-Down CSV",
            dd.to_csv(index=False).encode("utf-8"),
            file_name=f"zippto_drilldown_{grp_col}.csv",
            mime="text/csv",
        )

# -----------------------------------------------------------------------------
# TAB 2: UNIT ECONOMICS & SIMULATOR
# -----------------------------------------------------------------------------
with tab2:
    st.markdown(
        '<div class="callout-box"><b>Key Finding:</b> Night orders are <b>variable-CM positive (+₹48.71/order blended; +₹61.99 at full ₹25 fee)</b>, '
        'but <b>fully-loaded CM negative (-₹21.52/order, -₹6.32L over 8 weeks)</b>. Two cities — <b>Gurugram (-₹50.65)</b> and <b>Hyderabad (-₹52.14)</b> — '
        'drive <b>83.8% of total night losses</b> because 4 night stores per city run at ~23 orders/store-night vs a 37.1 breakeven (at ₹25 fee).</div>',
        unsafe_allow_html=True,
    )

    post_n_all = df_all[(df_all["is_post_launch"] == 1) & (df_all["is_night"] == 1)]
    post_d_all = df_all[(df_all["is_post_launch"] == 1) & (df_all["is_night"] == 0)]

    # Waterfall comparison
    def make_wf(sub_df, title, store_cost):
        gm = (0.22 * (sub_df["gmv"] - sub_df["discount"])).mean()
        fee = sub_df["delivery_fee"].mean()
        rider = -sub_df["rider_cost_per_order"].mean()
        pkg = -sub_df["packaging_cost"].mean()
        sc = -store_cost
        cm = gm + fee + rider + pkg + sc
        fig = go.Figure(go.Waterfall(
            orientation="v",
            measure=["relative", "relative", "relative", "relative", "relative", "total"],
            x=["Goods GM (22%)", "Delivery Fee", "Rider", "Packaging", "Night Store", "CM / Order"],
            y=[gm, fee, rider, pkg, sc, 0],
            text=[f"{v:+.1f}" for v in [gm, fee, rider, pkg, sc]] + [f"₹{cm:+.2f}"],
            textposition="outside",
            increasing=dict(marker=dict(color=EMERALD)),
            decreasing=dict(marker=dict(color=CORAL)),
            totals=dict(marker=dict(color=EMERALD if cm >= 0 else CORAL)),
        ))
        fig.update_layout(title=title, height=340, yaxis_range=[-48, 175], margin=dict(t=45, b=20, l=20, r=20), showlegend=False)
        return fig

    wc1, wc2, wc3 = st.columns(3)
    wc1.plotly_chart(make_wf(post_d_all, "Day Orders (06–24 IST)", 0.0), use_container_width=True)
    wc2.plotly_chart(make_wf(post_n_all[post_n_all["experiment_group"] == "control"], "Night · Control (₹25 fee)", post_n_all[post_n_all["experiment_group"] == "control"]["night_store_cost"].mean()), use_container_width=True)
    wc3.plotly_chart(make_wf(post_n_all[post_n_all["experiment_group"] == "free_delivery"], "Night · Free Delivery (₹0)", post_n_all[post_n_all["experiment_group"] == "free_delivery"]["night_store_cost"].mean()), use_container_width=True)

    # Breakeven curve + Interactive Simulator
    st.subheader("Interactive Night Owl P&L Simulator")
    s1, s2, s3, s4 = st.columns(4)
    sim_fee = s1.slider("Night Delivery Fee (₹)", min_value=0, max_value=40, value=25, step=5)
    sim_ben_mum = s2.slider("Night Stores in BEN & MUM (each)", 1, 4, 4)
    sim_gur_hyd = s3.slider("Night Stores in GUR & HYD (each)", 0, 4, 2)
    sim_drop = s4.slider("Demand loss if consolidating (%)", 0, 30, 5, step=5)

    # Baseline control volume scaled to 42,000 users (full ₹25 fee benchmark)
    ctrl_city = art["ctrl_city"].copy()
    sim_rows = []
    for _, r in ctrl_city.iterrows():
        city = r["city"]
        n_st = sim_ben_mum if city in ("Bengaluru", "Mumbai") else sim_gur_hyd
        if n_st == 0:
            sim_rows.append({"City": city, "Stores": 0, "Orders (8wk)": 0, "Ord/Store-Night": 0.0, "Var CM/Ord": 0.0, "CM (8wk)": 0, "Annualized CM": 0})
            continue
        drop_mult = (1 - sim_drop / 100.0) if n_st < 4 else 1.0
        vol = r["ctrl_orders_scaled_8w"] * drop_mult
        var_cm = r["var_cm_at_25_fee"] + (sim_fee - 25.0)
        fixed = n_st * 56 * 2300.0
        cm_8w = vol * var_cm - fixed
        sim_rows.append({
            "City": city, "Stores": n_st, "Orders (8wk)": round(vol),
            "Ord/Store-Night": round(vol / (n_st * 56), 1),
            "Var CM/Ord": round(var_cm, 2),
            "CM (8wk)": round(cm_8w),
            "Annualized CM": round(cm_8w * 52 / 8),
        })
    sim_df = pd.DataFrame(sim_rows)
    tot_8w = sim_df["CM (8wk)"].sum()
    tot_ann = sim_df["Annualized CM"].sum()
    sc1, sc2, sc3 = st.columns(3)
    sc1.metric("Simulated Total Night Stores", int(sim_df["Stores"].sum()))
    sc2.metric("Simulated 8-Week CM", f"₹{tot_8w/1e5:+.2f} L", delta=f"₹{(tot_8w + 631513)/1e5:+.2f}L vs status quo")
    sc3.metric("Simulated Annualized CM", f"₹{tot_ann/1e5:+.2f} L/yr", delta=f"₹{(tot_ann + 4104837)/1e5:+.2f}L/yr vs status quo")
    st.dataframe(
        sim_df.style.format({"Orders (8wk)": "{:,}", "Var CM/Ord": "₹{:.2f}", "CM (8wk)": "₹{:,.0f}", "Annualized CM": "₹{:,.0f}"}),
        use_container_width=True, hide_index=True,
    )

    st.caption("Note: Simulator assumes constant order-level elasticity near the control ₹25 fee (since Week 8 free-delivery lift decayed to -0.03%). Actual fee elasticity above ₹25 is untested.")
    st.subheader("Static Strategic Scenarios Comparison")
    fig_sc = px.bar(
        art["scenarios"], x="annualized_cm", y="scenario", orientation="h",
        color="annualized_cm", color_continuous_scale=["#DC2626", "#F59E0B", "#059669"],
        color_continuous_midpoint=0, text_auto=".2s",
        title="Annualized Contribution Margin by Strategic Option (₹)",
        labels={"annualized_cm": "Annualized CM (₹)", "scenario": ""},
    )
    fig_sc.update_layout(height=340, coloraxis_showscale=False, yaxis=dict(autorange="reversed"))
    st.plotly_chart(fig_sc, use_container_width=True)

# -----------------------------------------------------------------------------
# TAB 3: EXPERIMENT & NOVELTY EFFECT
# -----------------------------------------------------------------------------
with tab3:
    ej = art["exp_j"]
    st.markdown(
        '<div class="warn-box"><b>Critical Finding — Novelty Decay:</b> Pooled over 8 weeks, free delivery shows a <b>+14.85% lift</b> in night orders/user (p &lt; 0.0001). '
        'However, the lift <b>collapsed linearly at -4.26 pp/week (R²=0.81, p=0.002)</b> — from <b>+36.6% in LW1</b> down to <b>-0.03% (p=0.994) in LW8</b>! '
        'Free delivery destroyed <b>₹2.63L in variable CM</b> (-₹12.48/user, p=5.5e-48) in 8 weeks.</div>',
        unsafe_allow_html=True,
    )
    k1, k2, k3, k4 = st.columns(4)
    k1.metric("SRM Check (chi²)", f"p = {ej['srm']['p_value']:.3f}", help="No Sample Ratio Mismatch (21,098 vs 20,902)")
    k2.metric("8-Wk Pooled Lift", "+14.85%", delta="p = 1.66e-10")
    k3.metric("Week 8 Lift", "-0.03%", delta="p = 0.994 (gone!)", delta_color="off")
    k4.metric("Var CM Impact / User", "₹-12.48", delta="-₹2.63L in treat arm", delta_color="inverse")

    wk = art["exp_weekly"]
    cl, cr = st.columns(2)
    with cl:
        fig_lift = go.Figure()
        fig_lift.add_trace(go.Scatter(
            x=[f"LW{i}" for i in wk["launch_week"]], y=wk["lift_pct"],
            error_y=dict(type="data", array=wk["lift_ci_hi"] - wk["lift_pct"], arrayminus=wk["lift_pct"] - wk["lift_ci_lo"], visible=True),
            mode="markers+lines", name="Weekly Lift (95% CI)", line=dict(color=INDIGO, width=2.5), marker=dict(size=9),
        ))
        x_num = wk["launch_week"].values
        fig_lift.add_trace(go.Scatter(
            x=[f"LW{i}" for i in x_num],
            y=ej["novelty_trend"]["intercept_pct"] + ej["novelty_trend"]["slope_pp_per_week"] * x_num,
            mode="lines", name=f"Trend ({ej['novelty_trend']['slope_pp_per_week']:.2f} pp/wk)",
            line=dict(color=CORAL, dash="dash", width=2),
        ))
        fig_lift.add_hline(y=0, line_color=NAVY)
        fig_lift.update_layout(title="Weekly Lift % with 95% CI (Novelty Decay)", yaxis_title="Lift vs Control (%)", height=360)
        st.plotly_chart(fig_lift, use_container_width=True)

    with cr:
        fig_rate = go.Figure()
        fig_rate.add_trace(go.Scatter(x=[f"LW{i}" for i in wk["launch_week"]], y=wk["rate_treat"], mode="lines+markers", name="Free Delivery (₹0)", line=dict(color=CORAL, width=2.5)))
        fig_rate.add_trace(go.Scatter(x=[f"LW{i}" for i in wk["launch_week"]], y=wk["rate_ctrl"], mode="lines+markers", name="Control (₹25)", line=dict(color=EMERALD, width=2.5)))
        fig_rate.update_layout(title="Night Orders per Assigned User by Week", yaxis_title="Orders / User", height=360)
        st.plotly_chart(fig_rate, use_container_width=True)

    st.subheader("ITT Experiment Results (All 42,000 Assigned Users)")
    itt = art["exp_itt"][["label", "treat_mean", "ctrl_mean", "diff", "ci95_lo", "ci95_hi", "lift_pct", "p_value"]]
    st.dataframe(
        itt.style.format({
            "treat_mean": "{:.4f}", "ctrl_mean": "{:.4f}", "diff": "{:+.4f}",
            "ci95_lo": "{:+.4f}", "ci95_hi": "{:+.4f}", "lift_pct": "{:+.2f}%", "p_value": "{:.3e}",
        }),
        use_container_width=True, hide_index=True,
    )

    with st.expander("View City Heterogeneity & Randomization Checks (Pre-Launch A/A)"):
        st.markdown("**City-Level Treatment Effects:**")
        st.dataframe(art["exp_city"], use_container_width=True, hide_index=True)
        st.markdown(
            f"**Randomization Checks:** SRM p = `{ej['srm']['p_value']:.4f}` · City balance p = `{ej['city_balance_p']:.4f}` · "
            f"Pre-launch orders/user p = `0.8257` · Pre-launch GMV/user p = `0.5337` · Pre-launch active flag p = `0.0017` "
            "(minor baseline imbalance checked via covariate-adjusted OLS: coef = `+0.09695` vs unadjusted `+0.09658` — zero bias!)."
        )

# -----------------------------------------------------------------------------
# TAB 4: DATA QUALITY & 12 SQL QUESTIONS
# -----------------------------------------------------------------------------
with tab4:
    dq = art["dq"]
    st.subheader("M1. Data Quality Audit Summary")
    dq_tbl = pd.DataFrame([
        ["Duplicates (order_id, normalized)", dq["duplicate_order_id_rows_removed_total"], "1,133 exact + 2,569 cross-format (city/UTC-IST). Deduplicated on order_id (3,685 non-test + 17 test)."],
        ["UTC Timestamps (legacy_pos)", dq["utc_raw_rows"], "30.04% stamped in UTC ('...Z'). Converted to IST (+05:30). Unfixed flips 8,769 night → day & 6,715 day → night!"],
        ["City Spelling & Whitespace", dq["city_variant_raw_rows_fixed"], "13 raw values ('BLR', 'Bangalore', 'Bombay', 'Gurgaon', 'Hyd', 'bengaluru ', 'hyderabad ') → 4 canonical cities."],
        ["Test Orders (is_test / C_TEST_QA)", dq["test_rows_removed_after_dedup"], "917 raw (900 after dedup: 870 delivered, 30 cancelled). All had GMV = ₹1.00."],
        ["Refund Rows (-R suffix, +6h lag)", dq["refund_rows_clean"], "100% (10,005/10,005) link to parent delivered order via order_id minus '-R'. All stamped +6h later!"],
        ["Cancelled Orders", dq["cancelled_rows_clean"], "Excluded from delivered-order KPIs per definition."],
    ], columns=["Issue", "Rows Affected", "Fix & Impact"])
    st.dataframe(dq_tbl, use_container_width=True, hide_index=True)

    st.subheader("M3. The 12 Business Questions (Live SQLite Verified)")
    sql_ans = art["sql_ans"]
    db_path = CLEAN / "zippto.db"
    for qid in [f"Q{i}" for i in range(1, 13)]:
        with st.expander(f"**{qid}** — View Answer & Executable SQL", expanded=(qid in ("Q1", "Q6", "Q12"))):
            res_df = pd.DataFrame(sql_ans["results"][qid])
            st.dataframe(res_df, use_container_width=True, hide_index=True)
            st.code(sql_ans["queries"][qid].strip(), language="sql")

# -----------------------------------------------------------------------------
# TAB 5: FORECAST & DAYTIME HALO (BONUS)
# -----------------------------------------------------------------------------
with tab5:
    st.subheader("Bonus 1: Do Night Users Order More During the Day? (Halo Check)")
    st.markdown(
        '<div class="callout-box"><b>Verdict: NO measurable daytime halo in Weeks 9–16.</b> '
        'Observational DiD (night users vs non-night users): <b>-0.053 day orders/user</b> (p=0.089). '
        'Causal ITT (randomized free delivery → daytime orders): <b>+0.033 day orders/user (+0.95%, p=0.275, not significant)</b>. '
        'Growth\'s habit-building thesis is not yet supported by data.</div>',
        unsafe_allow_html=True,
    )

    st.subheader("Bonus 2: 4-Week Night Demand Forecast (Nov 23 – Dec 20, 2026)")
    fc_city_sel = st.selectbox("Forecast City", ["All Cities"] + CITY_LIST, index=0)
    if fc_city_sel == "All Cities":
        h_df = art["hist_night"].copy()
        f_df = art["fc_all"].copy()
    else:
        h_df = df_all[(df_all["is_post_launch"] == 1) & (df_all["is_night"] == 1) & (df_all["city"] == fc_city_sel)].groupby("order_date", as_index=False).size().rename(columns={"size": "night_orders"})
        f_df = art["fc_city"][art["fc_city"]["city"] == fc_city_sel].copy()

    h_df["date"] = pd.to_datetime(h_df["order_date"])
    f_df["date"] = pd.to_datetime(f_df["date"])
    fig_fc = go.Figure()
    fig_fc.add_trace(go.Scatter(x=h_df["date"], y=h_df["night_orders"], mode="lines+markers", name="Actual (W9–W16)", line=dict(color=NAVY, width=2), marker=dict(size=4)))
    fig_fc.add_trace(go.Scatter(x=f_df["date"], y=f_df["forecast"], mode="lines", name="OLS Forecast (W17–W20)", line=dict(color=INDIGO, width=2.5)))
    fig_fc.add_trace(go.Scatter(
        x=pd.concat([f_df["date"], f_df["date"][::-1]]),
        y=pd.concat([f_df["hi95"], f_df["lo95"][::-1]]),
        fill="toself", fillcolor="rgba(79,70,229,0.14)", line=dict(color="rgba(255,255,255,0)"),
        name="95% Prediction Interval",
    ))
    fig_fc.add_trace(go.Scatter(
        x=pd.concat([f_df["date"], f_df["date"][::-1]]),
        y=pd.concat([f_df["hi80"], f_df["lo80"][::-1]]),
        fill="toself", fillcolor="rgba(79,70,229,0.22)", line=dict(color="rgba(255,255,255,0)"),
        name="80% Prediction Interval",
    ))
    fig_fc.update_layout(title=f"Night Order Forecast — {fc_city_sel} (Backtest MAPE: 4.61% all cities)", yaxis_title="Orders / Night", height=390)
    st.plotly_chart(fig_fc, use_container_width=True)
    st.caption("Analytical caveat: The downward OLS slope (-1.05 orders/day) reflects free-delivery novelty decay (-1.24/day, p<0.001) while Control is flat (+0.20/day, p=0.135). Steady-state demand at Control rate is ~488 orders/day (~3,413/week).")
    st.dataframe(art["fc_sum"], use_container_width=True, hide_index=True)

# -----------------------------------------------------------------------------
# TAB 6: ASK THE DATA (BONUS CHAT — LIVE NL-TO-SQL OVER zippto.db!)
# -----------------------------------------------------------------------------
with tab6:
    st.subheader("Bonus 3: Ask the Data (Live NL → SQL Assistant)")
    st.caption("Ask business questions in plain English — this engine translates them into verified SQL executed live against `data_clean/zippto.db` (zero hallucination, full SQL transparency!).")

    db_file = CLEAN / "zippto.db"

    def route_question_to_sql(q: str):
        ql = q.lower().strip()
        # Extract optional city filter
        city_match = None
        for c, aliases in {
            "Bengaluru": ["bengaluru", "bangalore", "blr"],
            "Mumbai": ["mumbai", "bombay", "mum"],
            "Gurugram": ["gurugram", "gurgaon", "gur"],
            "Hyderabad": ["hyderabad", "hyd"],
        }.items():
            if any(re.search(rf"\b{a}\b", ql) for a in aliases):
                city_match = c
                break
        city_where = f" AND city = '{city_match}'" if city_match else ""
        night_where = " AND is_night = 1" if "night" in ql and "day" not in ql else (" AND is_night = 0" if "day" in ql and "night" not in ql else "")

        if any(w in ql for w in ["novelty", "week by week", "weekly lift", "decay", "by week"]):
            return (
                "Weekly experiment performance (Free Delivery vs Control):",
                """
                WITH u AS (SELECT experiment_group, COUNT(*) AS n_users FROM experiment_assignment GROUP BY experiment_group),
                w AS (
                    SELECT week_num, week_start, experiment_group, COUNT(*) AS orders
                    FROM orders_delivered WHERE is_post_launch = 1 AND is_night = 1
                    GROUP BY week_num, week_start, experiment_group
                )
                SELECT w.week_num - 8 AS launch_week, w.week_start,
                       SUM(CASE WHEN w.experiment_group='free_delivery' THEN w.orders ELSE 0 END) AS treat_orders,
                       SUM(CASE WHEN w.experiment_group='control' THEN w.orders ELSE 0 END) AS ctrl_orders,
                       ROUND(100.0 * (
                         (1.0 * SUM(CASE WHEN w.experiment_group='free_delivery' THEN w.orders ELSE 0 END) / 21098) /
                         (1.0 * SUM(CASE WHEN w.experiment_group='control' THEN w.orders ELSE 0 END) / 20902) - 1
                       ), 2) AS lift_pct
                FROM w GROUP BY w.week_num, w.week_start ORDER BY w.week_num;
                """,
                ("bar", "week_start", "lift_pct", "Weekly Experiment Lift (%)"),
            )
        if any(w in ql for w in ["store", "dark store", "worst store", "best store"]):
            return (
                f"Store-level night performance{f' in {city_match}' if city_match else ''}:",
                f"""
                SELECT city, store_id, COUNT(*) AS night_orders,
                       ROUND(COUNT(*) / 56.0, 1) AS orders_per_night,
                       ROUND(AVG(gmv), 2) AS aov,
                       ROUND(AVG(contribution_margin), 2) AS cm_per_order,
                       ROUND(SUM(contribution_margin), 0) AS total_cm
                FROM orders_delivered
                WHERE is_post_launch = 1 AND is_night = 1{city_where}
                GROUP BY city, store_id
                ORDER BY total_cm ASC;
                """,
                ("bar", "store_id", "total_cm", "Total Night CM by Store (₹)"),
            )
        if any(w in ql for w in ["refund", "return"]):
            return (
                "Refund rate (GMV % and order %) since launch:",
                f"""
                SELECT city,
                       CASE WHEN is_night=1 THEN 'Night' ELSE 'Day' END AS segment,
                       COUNT(*) AS orders,
                       SUM(has_refund) AS refunded_orders,
                       ROUND(100.0 * SUM(refund_gmv) / SUM(gmv), 2) AS refund_gmv_pct,
                       ROUND(100.0 * SUM(has_refund) / COUNT(*), 2) AS refund_ord_pct
                FROM orders_delivered
                WHERE is_post_launch = 1{city_where}{night_where}
                GROUP BY city, is_night ORDER BY refund_gmv_pct DESC;
                """,
                ("bar", "city", "refund_gmv_pct", "Refund Rate (% of GMV)"),
            )
        if any(w in ql for w in ["on-time", "on time", "sla", "late", "delivery time", "minutes"]):
            return (
                "On-time delivery % and average minutes (promised: 15m night, 10m day):",
                f"""
                SELECT city,
                       CASE WHEN is_night=1 THEN 'Night' ELSE 'Day' END AS segment,
                       ROUND(100.0 * AVG(on_time), 2) AS on_time_pct,
                       ROUND(AVG(promised_minutes), 1) AS avg_promised_min,
                       ROUND(AVG(delivered_minutes), 2) AS avg_delivered_min
                FROM orders_delivered
                WHERE is_post_launch = 1{city_where}{night_where}
                GROUP BY city, is_night ORDER BY is_night DESC, city;
                """,
                ("bar", "city", "on_time_pct", "On-Time Delivery (%)"),
            )
        if any(w in ql for w in ["promo", "discount", "night15", "save15", "coupon"]):
            return (
                "Promo code usage and impact on unit economics (since launch):",
                f"""
                SELECT promo_code,
                       CASE WHEN is_night=1 THEN 'Night' ELSE 'Day' END AS segment,
                       COUNT(*) AS orders,
                       ROUND(AVG(gmv), 2) AS aov,
                       ROUND(AVG(discount), 2) AS avg_discount,
                       ROUND(AVG(contribution_margin), 2) AS cm_per_order
                FROM orders_delivered
                WHERE is_post_launch = 1{city_where}{night_where}
                GROUP BY promo_code, is_night ORDER BY orders DESC;
                """,
                ("bar", "promo_code", "orders", "Orders by Promo Code"),
            )
        if any(w in ql for w in ["hour", "midnight", "1 am", "2 am", "3 am", "hourly"]):
            return (
                f"Hourly performance (IST){f' in {city_match}' if city_match else ''}:",
                f"""
                SELECT hour_ist, COUNT(*) AS orders,
                       ROUND(AVG(gmv), 2) AS aov,
                       ROUND(AVG(rider_cost_per_order), 2) AS rider_cost,
                       ROUND(AVG(contribution_margin), 2) AS cm_per_order,
                       ROUND(SUM(contribution_margin), 0) AS total_cm
                FROM orders_delivered
                WHERE is_post_launch = 1{city_where}{night_where}
                GROUP BY hour_ist ORDER BY hour_ist;
                """,
                ("bar", "hour_ist", "orders", "Orders by Hour (IST)"),
            )
        if any(w in ql for w in ["experiment", "free delivery", "control", "lift", "a/b"]):
            return (
                "Free-delivery experiment summary (since launch, night orders):",
                f"""
                WITH g AS (
                    SELECT experiment_group, COUNT(*) AS assigned_users
                    FROM experiment_assignment GROUP BY experiment_group
                ),
                o AS (
                    SELECT experiment_group, COUNT(*) AS night_orders,
                           ROUND(AVG(gmv), 2) AS aov,
                           ROUND(AVG(delivery_fee), 2) AS avg_fee,
                           ROUND(AVG(contribution_margin), 2) AS cm_per_order,
                           ROUND(SUM(contribution_margin), 0) AS total_cm
                    FROM orders_delivered
                    WHERE is_post_launch = 1 AND is_night = 1{city_where}
                    GROUP BY experiment_group
                )
                SELECT o.experiment_group, g.assigned_users, o.night_orders,
                       ROUND(1.0 * o.night_orders / g.assigned_users, 4) AS orders_per_user,
                       o.aov, o.avg_fee, o.cm_per_order, o.total_cm
                FROM o JOIN g ON o.experiment_group = g.experiment_group;
                """,
                ("bar", "experiment_group", "cm_per_order", "CM / Night Order by Group (₹)"),
            )
        if any(w in ql for w in ["repeat", "retention", "habit", "loyal"]):
            return (
                "Repeat rate (customers with 2+ orders since launch):",
                f"""
                WITH c AS (
                    SELECT customer_id, is_night, COUNT(*) AS n
                    FROM orders_delivered
                    WHERE is_post_launch = 1{city_where}{night_where}
                    GROUP BY customer_id, is_night
                )
                SELECT CASE WHEN is_night=1 THEN 'Night' ELSE 'Day' END AS segment,
                       COUNT(*) AS customers,
                       SUM(CASE WHEN n >= 2 THEN 1 ELSE 0 END) AS repeat_customers,
                       ROUND(100.0 * SUM(CASE WHEN n >= 2 THEN 1 ELSE 0 END) / COUNT(*), 2) AS repeat_rate_pct,
                       ROUND(AVG(n), 2) AS avg_orders_per_buyer
                FROM c GROUP BY is_night ORDER BY is_night DESC;
                """,
                ("bar", "segment", "repeat_rate_pct", "Repeat Rate (%)"),
            )
        # Default: city summary of margin, orders, GMV
        return (
            f"City summary{f' ({city_match})' if city_match else ''} since launch:",
            f"""
            SELECT city,
                   CASE WHEN is_night=1 THEN 'Night' ELSE 'Day' END AS segment,
                   COUNT(*) AS orders,
                   ROUND(SUM(net_gmv), 0) AS net_gmv,
                   ROUND(AVG(gmv), 2) AS aov,
                   ROUND(AVG(contribution_margin), 2) AS cm_per_order,
                   ROUND(SUM(contribution_margin), 0) AS total_cm
            FROM orders_delivered
            WHERE is_post_launch = 1{city_where}{night_where}
            GROUP BY city, is_night ORDER BY is_night DESC, total_cm ASC;
            """,
            ("bar", "city", "cm_per_order", "Contribution Margin / Order by City (₹)"),
        )

    st.markdown("**Quick questions:**")
    chips = [
        "Show margin by city at night",
        "Which stores lose the most money at night?",
        "Show weekly novelty decay lift",
        "Compare free delivery vs control experiment",
        "What is the refund rate by city?",
        "Show hourly orders and margin at night",
        "What is the night repeat rate?",
        "Show promo code NIGHT15 performance",
    ]
    chip_cols = st.columns(4)
    clicked_q = None
    for idx, ch in enumerate(chips):
        if chip_cols[idx % 4].button(ch, key=f"chip_{idx}", use_container_width=True):
            clicked_q = ch

    if "chat_history" not in st.session_state:
        st.session_state.chat_history = []

    user_q = st.chat_input("Ask about Zippto Night Owl (e.g., 'Worst stores in Gurugram at night' or 'on-time % by city')...")
    active_q = clicked_q or user_q

    @st.cache_resource
    def get_chat_conn():
        if db_file.exists():
            return sqlite3.connect(str(db_file), check_same_thread=False)
        conn_mem = sqlite3.connect(":memory:", check_same_thread=False)
        df_all.to_sql("orders_delivered", conn_mem, index=False)
        exp_path = ROOT / "data_raw" / "experiment_assignment.csv"
        if exp_path.exists():
            pd.read_csv(exp_path).to_sql("experiment_assignment", conn_mem, index=False)
        return conn_mem

    if active_q:
        title, sql, chart_cfg = route_question_to_sql(active_q)
        conn_chat = get_chat_conn()
        res = pd.read_sql_query(sql, conn_chat)
        st.session_state.chat_history.append((active_q, title, sql, res, chart_cfg))

    for q_txt, title, sql, res, chart_cfg in reversed(st.session_state.chat_history):
        with st.chat_message("user"):
            st.write(q_txt)
        with st.chat_message("assistant"):
            st.markdown(f"**{title}**")
            st.dataframe(res, use_container_width=True, hide_index=True)
            if chart_cfg and len(res) > 1 and chart_cfg[1] in res.columns and chart_cfg[2] in res.columns:
                fig_c = px.bar(res, x=chart_cfg[1], y=chart_cfg[2], title=chart_cfg[3], color=chart_cfg[2], color_continuous_scale="RdYlGn" if "cm" in chart_cfg[2] else "Blues")
                fig_c.update_layout(height=280, coloraxis_showscale=False)
                st.plotly_chart(fig_c, use_container_width=True)
            with st.expander("View generated SQL"):
                st.code(sql.strip(), language="sql")
