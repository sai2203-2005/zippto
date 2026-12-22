import json
from pathlib import Path
import numpy as np
import pandas as pd

ROOT = Path(".")
CLEAN = ROOT / "data_clean"
OUT = ROOT / "outputs"

print("Loading cleaned orders...")
df = pd.read_parquet(CLEAN / "orders_delivered_clean.parquet")
with open(OUT / "sql_answers.json", encoding="utf-8") as f:
    sql_ans = json.load(f)
with open(OUT / "dq_summary.json", encoding="utf-8") as f:
    dq = json.load(f)
with open(OUT / "experiment_and_bonus.json", encoding="utf-8") as f:
    exp_j = json.load(f)

exp_weekly = pd.read_csv(OUT / "exp_weekly.csv")
exp_city = pd.read_csv(OUT / "exp_by_city.csv")
exp_itt = pd.read_csv(OUT / "exp_itt_table.csv")
ctrl_city = pd.read_csv(OUT / "scenario_city_control.csv")
scenarios = pd.read_csv(OUT / "scenarios_pnl.csv")
fc_all = pd.read_csv(OUT / "forecast_daily_all.csv")
fc_city = pd.read_csv(OUT / "forecast_daily_city.csv")
fc_sum = pd.read_csv(OUT / "forecast_city_summary.csv")
hist_night = pd.read_csv(OUT / "hist_daily_night.csv")

# 1. Pre-aggregate multidimensional OLAP cube: city x hour_band x week_num x experiment_group
cube_df = (
    df.groupby(["city", "hour_band", "week_num", "week_start", "experiment_group", "is_night", "is_post_launch"], as_index=False)
    .agg(
        orders=("order_id", "count"),
        gmv=("gmv", "sum"),
        discount=("discount", "sum"),
        fee=("delivery_fee", "sum"),
        net_rev=("net_revenue", "sum"),
        rider=("rider_cost_per_order", "sum"),
        pkg=("packaging_cost", "sum"),
        store=("night_store_cost", "sum"),
        cm=("contribution_margin", "sum"),
        cm_ref=("cm_adj_refund_margin", "sum"),
        refund_gmv=("refund_gmv", "sum"),
        refund_cnt=("has_refund", "sum"),
        on_time=("on_time", "sum"),
        uniq_cust_slice=("customer_id", "nunique"),
    )
)
# Compact column rounding
for c in ["gmv", "discount", "fee", "net_rev", "rider", "pkg", "store", "cm", "cm_ref", "refund_gmv"]:
    cube_df[c] = cube_df[c].round(2)

# 2. Store-level night cube (city x store_id x week_num x experiment_group)
store_df = (
    df[df["is_post_launch"] == 1]
    .groupby(["city", "store_id", "night_enabled", "is_night", "experiment_group"], as_index=False)
    .agg(
        orders=("order_id", "count"),
        gmv=("gmv", "sum"),
        net_gmv=("net_gmv", "sum"),
        net_rev=("net_revenue", "sum"),
        rider=("rider_cost_per_order", "sum"),
        store=("night_store_cost", "sum"),
        cm=("contribution_margin", "sum"),
        cm_ref=("cm_adj_refund_margin", "sum"),
        refund_gmv=("refund_gmv", "sum"),
        on_time=("on_time", "sum"),
    )
)
for c in ["gmv", "net_gmv", "net_rev", "rider", "store", "cm", "cm_ref", "refund_gmv"]:
    store_df[c] = store_df[c].round(2)

# 3. Exact repeat-rate lookup by (is_post_launch, is_night, city)
repeat_rows = []
for label, sub in [
    ("post_all", df[df["is_post_launch"] == 1]),
    ("post_night", df[(df["is_post_launch"] == 1) & (df["is_night"] == 1)]),
    ("post_day", df[(df["is_post_launch"] == 1) & (df["is_night"] == 0)]),
    ("all_16w", df),
]:
    cnt = sub.groupby("customer_id").size()
    repeat_rows.append({"key": label, "cust": int(len(cnt)), "rep": int((cnt >= 2).sum()), "rate": round(100 * (cnt >= 2).mean(), 2)})
for city in ["Bengaluru", "Mumbai", "Gurugram", "Hyderabad"]:
    for is_n in [0, 1]:
        sub = df[(df["is_post_launch"] == 1) & (df["city"] == city) & (df["is_night"] == is_n)]
        cnt = sub.groupby("customer_id").size()
        repeat_rows.append({"key": f"{city}_{is_n}", "cust": int(len(cnt)), "rep": int((cnt >= 2).sum()), "rate": round(100 * (cnt >= 2).mean(), 2)})

# 4. Exact hour-level post-launch summary (for Ask the Data & waterfall)
hour_df = (
    df[df["is_post_launch"] == 1]
    .groupby(["city", "hour_ist", "is_night", "experiment_group"], as_index=False)
    .agg(
        orders=("order_id", "count"),
        gmv=("gmv", "sum"),
        discount=("discount", "sum"),
        fee=("delivery_fee", "sum"),
        net_rev=("net_revenue", "sum"),
        rider=("rider_cost_per_order", "sum"),
        pkg=("packaging_cost", "sum"),
        store=("night_store_cost", "sum"),
        cm=("contribution_margin", "sum"),
        on_time=("on_time", "sum"),
        refund_gmv=("refund_gmv", "sum"),
    )
)
for c in ["gmv", "discount", "fee", "net_rev", "rider", "pkg", "store", "cm", "refund_gmv"]:
    hour_df[c] = hour_df[c].round(2)

# 5. Promo code summary post-launch
promo_df = (
    df[df["is_post_launch"] == 1]
    .groupby(["promo_code", "is_night", "city"], as_index=False)
    .agg(
        orders=("order_id", "count"),
        gmv=("gmv", "sum"),
        discount=("discount", "sum"),
        cm=("contribution_margin", "sum"),
    )
)
promo_df["promo_code"] = promo_df["promo_code"].fillna("NONE")

# Historical daily night by city for forecast dropdown
hist_city = (
    df[(df["is_post_launch"] == 1) & (df["is_night"] == 1)]
    .groupby(["city", "order_date"], as_index=False)
    .size()
    .rename(columns={"size": "night_orders"})
)

# Control scaled daily series for forecast baseline
ctrl_daily = (
    df[(df["is_post_launch"] == 1) & (df["is_night"] == 1) & (df["experiment_group"] == "control")]
    .groupby("order_date", as_index=False)
    .size()
    .rename(columns={"size": "n"})
)
ctrl_daily["scaled"] = (ctrl_daily["n"] * (42000.0 / 20902.0)).round(1)

payload = {
    "cube": cube_df.to_dict(orient="records"),
    "stores": store_df.to_dict(orient="records"),
    "hours": hour_df.to_dict(orient="records"),
    "promos": promo_df.to_dict(orient="records"),
    "repeat_lookup": repeat_rows,
    "dq": dq,
    "sql_ans": sql_ans,
    "exp_j": exp_j,
    "exp_weekly": exp_weekly.to_dict(orient="records"),
    "exp_city": exp_city.to_dict(orient="records"),
    "exp_itt": exp_itt.to_dict(orient="records"),
    "ctrl_city": ctrl_city.to_dict(orient="records"),
    "scenarios": scenarios.to_dict(orient="records"),
    "fc_all": fc_all.to_dict(orient="records"),
    "fc_city": fc_city.to_dict(orient="records"),
    "fc_sum": fc_sum.to_dict(orient="records"),
    "hist_night": hist_night.to_dict(orient="records"),
    "hist_city": hist_city.to_dict(orient="records"),
    "ctrl_daily": ctrl_daily.to_dict(orient="records"),
}

data_json = json.dumps(payload, separators=(",", ":"))
print(f"Embedded JSON size: {len(data_json)/1024:.1f} KB")

HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>Zippto Night Owl — Live Analytics Dashboard</title>
<script src="https://cdn.plot.ly/plotly-2.35.2.min.js"></script>
<style>
:root {
  --navy: #0F172A; --indigo: #4F46E5; --blue: #2563EB;
  --emerald: #059669; --amber: #D97706; --coral: #DC2626;
  --slate: #64748B; --bg: #F1F5F9; --card: #FFFFFF; --border: #E2E8F0;
}
* { box-sizing: border-box; }
body { margin: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; background: var(--bg); color: var(--navy); font-size: 14px; }
header { background: linear-gradient(135deg, #0F172A 0%, #1E1B4B 100%); color: white; padding: 18px 26px; display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 12px; }
header h1 { margin: 0; font-size: 1.45rem; letter-spacing: -0.02em; }
header p { margin: 4px 0 0; color: #CBD5E1; font-size: 0.88rem; }
.badge-row { display: flex; gap: 8px; flex-wrap: wrap; }
.badge { background: rgba(255,255,255,0.12); border: 1px solid rgba(255,255,255,0.22); padding: 4px 10px; border-radius: 999px; font-size: 0.78rem; color: #F8FAFC; text-decoration: none; }
.badge.green { background: rgba(5,150,105,0.3); border-color: #10B981; }
.layout { max-width: 1420px; margin: 0 auto; padding: 16px 20px 40px; }
.filters { background: var(--card); border: 1px solid var(--border); border-radius: 12px; padding: 14px 18px; display: grid; grid-template-columns: repeat(auto-fit, minmax(175px, 1fr)); gap: 12px; margin-bottom: 16px; box-shadow: 0 1px 3px rgba(15,23,42,0.04); }
.fgroup label { display: block; font-size: 0.74rem; font-weight: 700; color: var(--slate); text-transform: uppercase; letter-spacing: 0.04em; margin-bottom: 5px; }
.fgroup select, .fgroup input[type=range] { width: 100%; padding: 6px 8px; border: 1px solid #CBD5E1; border-radius: 7px; font-size: 0.86rem; background: #F8FAFC; }
.pill-group { display: flex; flex-wrap: wrap; gap: 4px; }
.pill { border: 1px solid #CBD5E1; background: #F8FAFC; color: var(--navy); padding: 4px 9px; border-radius: 6px; font-size: 0.78rem; cursor: pointer; user-select: none; }
.pill.active { background: var(--indigo); color: white; border-color: var(--indigo); font-weight: 600; }
.tabs { display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: 14px; border-bottom: 2px solid var(--border); padding-bottom: 8px; }
.tab-btn { padding: 8px 15px; border: none; background: transparent; color: var(--slate); font-weight: 600; font-size: 0.88rem; cursor: pointer; border-radius: 8px; transition: 0.15s; }
.tab-btn:hover { background: #E2E8F0; color: var(--navy); }
.tab-btn.active { background: var(--indigo); color: white; }
.tab-pane { display: none; }
.tab-pane.active { display: block; }
.kpi-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(165px, 1fr)); gap: 12px; margin-bottom: 16px; }
.kpi { background: var(--card); border: 1px solid var(--border); border-top: 3px solid var(--indigo); border-radius: 10px; padding: 13px 15px; box-shadow: 0 1px 2px rgba(15,23,42,0.03); }
.kpi.red { border-top-color: var(--coral); }
.kpi.green { border-top-color: var(--emerald); }
.kpi.amber { border-top-color: var(--amber); }
.kpi .lbl { font-size: 0.73rem; font-weight: 700; color: var(--slate); text-transform: uppercase; letter-spacing: 0.03em; }
.kpi .val { font-size: 1.45rem; font-weight: 800; margin-top: 4px; color: var(--navy); }
.kpi .sub { font-size: 0.76rem; color: var(--slate); margin-top: 2px; }
.grid2 { display: grid; grid-template-columns: 1.15fr 1fr; gap: 14px; margin-bottom: 14px; }
.grid3 { display: grid; grid-template-columns: repeat(3, 1fr); gap: 12px; margin-bottom: 14px; }
@media (max-width: 980px) { .grid2, .grid3 { grid-template-columns: 1fr; } }
.card { background: var(--card); border: 1px solid var(--border); border-radius: 12px; padding: 16px; margin-bottom: 14px; box-shadow: 0 1px 3px rgba(15,23,42,0.04); }
.card h3 { margin: 0 0 10px; font-size: 1rem; color: var(--navy); display: flex; justify-content: space-between; align-items: center; }
.callout { background: #EFF6FF; border-left: 4px solid var(--indigo); padding: 11px 15px; border-radius: 8px; margin-bottom: 14px; line-height: 1.45; }
.callout.warn { background: #FEF2F2; border-left-color: var(--coral); }
.callout.ok { background: #ECFDF5; border-left-color: var(--emerald); }
table { width: 100%; border-collapse: collapse; font-size: 0.82rem; }
th { background: #0F172A; color: white; padding: 7px 9px; text-align: left; font-weight: 600; position: sticky; top: 0; }
td { padding: 6.5px 9px; border-bottom: 1px solid #E2E8F0; }
tr:nth-child(even) td { background: #F8FAFC; }
td.num, th.num { text-align: right; font-variant-numeric: tabular-nums; }
.neg { color: var(--coral); font-weight: 700; }
.pos { color: var(--emerald); font-weight: 700; }
.table-wrap { max-height: 410px; overflow: auto; border: 1px solid var(--border); border-radius: 8px; }
pre.sql { background: #0F172A; color: #E2E8F0; padding: 10px 12px; border-radius: 8px; font-size: 0.77rem; overflow-x: auto; margin: 8px 0 0; }
details { background: #F8FAFC; border: 1px solid var(--border); border-radius: 8px; padding: 9px 13px; margin-bottom: 8px; }
details summary { cursor: pointer; font-weight: 700; color: var(--navy); }
.sim-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(210px, 1fr)); gap: 14px; margin-bottom: 14px; }
.sim-box { background: #F8FAFC; border: 1px solid var(--border); padding: 10px 13px; border-radius: 8px; }
.sim-box label { font-weight: 600; font-size: 0.82rem; display: flex; justify-content: space-between; margin-bottom: 6px; }
.chip-row { display: flex; flex-wrap: wrap; gap: 7px; margin-bottom: 10px; }
.chip { background: #EEF2FF; color: #312E81; border: 1px solid #C7D2FE; padding: 6px 11px; border-radius: 999px; font-size: 0.8rem; cursor: pointer; font-weight: 600; }
.chip:hover { background: var(--indigo); color: white; }
.chat-bar { display: flex; gap: 8px; margin-bottom: 12px; }
.chat-bar input { flex: 1; padding: 9px 12px; border: 1px solid #CBD5E1; border-radius: 8px; font-size: 0.9rem; }
.chat-bar button { background: var(--indigo); color: white; border: none; padding: 9px 18px; border-radius: 8px; font-weight: 700; cursor: pointer; }
.chat-msg { background: #F8FAFC; border: 1px solid var(--border); border-radius: 10px; padding: 12px; margin-bottom: 10px; }
.footer { text-align: center; color: var(--slate); font-size: 0.78rem; margin-top: 22px; }
</style>
</head>
<body>

<header>
  <div>
    <h1>🦉 Zippto Night Owl — Live Analytics Dashboard</h1>
    <p>Are midnight–4 AM grocery orders making or losing money? <b>No today (−₹21.52/ord, −₹6.32L/8wk)</b> · <b>Yes with ₹25 fee + GUR/HYD 4→2 consolidation (+₹9.6L/yr, +₹50.6L/yr swing)</b></p>
  </div>
  <div class="badge-row">
    <span class="badge green">● Public · No Login Required</span>
    <span class="badge">316,981 Clean Orders</span>
    <a class="badge" href="https://github.com/sai2203-2005/zippto" target="_blank">GitHub Repo ↗</a>
    <a class="badge" href="https://github.com/sai2203-2005/zippto/blob/main/reports/Zippto_Night_Owl_CFO_Memo.pdf" target="_blank">CFO Memo PDF ↗</a>
  </div>
</header>

<div class="layout">
  <!-- GLOBAL FILTER BAR -->
  <div class="filters">
    <div class="fgroup">
      <label>Time Window</label>
      <select id="fPeriod" onchange="onPeriodChange()">
        <option value="post" selected>Since Launch (W9–W16, Sep 28+)</option>
        <option value="all">All 16 Weeks (W1–W16)</option>
      </select>
    </div>
    <div class="fgroup">
      <label>Cities</label>
      <div class="pill-group" id="fCities"></div>
    </div>
    <div class="fgroup">
      <label>Hour Band (IST)</label>
      <div class="pill-group" id="fBands"></div>
    </div>
    <div class="fgroup">
      <label>Experiment Group</label>
      <div class="pill-group" id="fGroups"></div>
    </div>
    <div class="fgroup">
      <label>Week Range: <span id="wkLbl">W9–W16</span></label>
      <div style="display:flex;gap:6px;align-items:center;">
        <input type="range" id="fWmin" min="9" max="16" value="9" oninput="renderOverview()" />
        <input type="range" id="fWmax" min="9" max="16" value="16" oninput="renderOverview()" />
      </div>
    </div>
    <div class="fgroup">
      <label>Margin Basis</label>
      <select id="fMargin" onchange="renderOverview()">
        <option value="cm" selected>Exact Cost Sheet (Primary)</option>
        <option value="cm_ref">Refund-Margin Adj (−22% refund)</option>
      </select>
    </div>
  </div>

  <!-- TABS -->
  <div class="tabs">
    <button class="tab-btn active" onclick="showTab('overview', this)">📊 Overview & Drill-Down</button>
    <button class="tab-btn" onclick="showTab('ue', this)">💰 Unit Economics & Simulator</button>
    <button class="tab-btn" onclick="showTab('exp', this)">🧪 Experiment & Novelty</button>
    <button class="tab-btn" onclick="showTab('dq', this)">🧹 Data Quality & 12 Qs</button>
    <button class="tab-btn" onclick="showTab('bonus', this)">🔮 Forecast & Halo</button>
    <button class="tab-btn" onclick="showTab('chat', this)">💬 Ask the Data</button>
  </div>

  <!-- TAB 1: OVERVIEW -->
  <div id="tab-overview" class="tab-pane active">
    <div class="kpi-grid" id="kpiGrid"></div>
    <div class="grid2">
      <div class="card"><h3>Weekly Delivered Orders (Day vs Night)</h3><div id="chWeekly" style="height:340px;"></div></div>
      <div class="card"><h3>Contribution Margin / Order (₹) — City × Hour Band</h3><div id="chHeat" style="height:340px;"></div></div>
    </div>
    <div class="card">
      <h3>
        <span>Interactive Drill-Down Table</span>
        <select id="ddLevel" onchange="renderDrilldown()" style="padding:5px 10px;border-radius:6px;border:1px solid #CBD5E1;font-size:0.83rem;">
          <option value="city">By City</option>
          <option value="hour_band">By Hour Band</option>
          <option value="hour_ist">By Exact Hour (IST, Post-Launch)</option>
          <option value="store_id">By Dark Store (Drill-Down, Post-Launch)</option>
        </select>
      </h3>
      <div class="table-wrap" id="ddTable"></div>
    </div>
  </div>

  <!-- TAB 2: UNIT ECONOMICS & SIMULATOR -->
  <div id="tab-ue" class="tab-pane">
    <div class="callout">
      <b>Key Unit Economics Finding:</b> Night orders are <b>variable-CM positive (+₹48.71/ord blended; +₹61.99/ord at full ₹25 fee)</b>, but <b>fully-loaded CM negative (−₹21.52/ord, −₹6.32L over 8 weeks)</b>. Two cities — <b>Gurugram (−₹50.65)</b> and <b>Hyderabad (−₹52.14)</b> — generate <b>83.8% of total night losses</b> due to ~23 ord/store-night vs 37.1 breakeven (at ₹25 fee).
    </div>
    <div class="grid3">
      <div class="card"><h3>Day Orders (06–24 IST)</h3><div id="wfDay" style="height:300px;"></div></div>
      <div class="card"><h3>Night · Control (₹25 fee)</h3><div id="wfCtrl" style="height:300px;"></div></div>
      <div class="card"><h3>Night · Free Delivery (₹0)</h3><div id="wfTreat" style="height:300px;"></div></div>
    </div>
    <div class="card">
      <h3>Interactive Night Owl P&L Simulator (Based on Control ₹25-Fee Steady-State Demand)</h3>
      <div class="sim-grid">
        <div class="sim-box"><label>Night Delivery Fee <span id="lblFee">₹25</span></label><input type="range" id="simFee" min="0" max="40" step="5" value="25" oninput="renderSim()" /></div>
        <div class="sim-box"><label>BEN & MUM Night Stores (each) <span id="lblBM">4</span></label><input type="range" id="simBM" min="1" max="4" step="1" value="4" oninput="renderSim()" /></div>
        <div class="sim-box"><label>GUR & HYD Night Stores (each) <span id="lblGH">2</span></label><input type="range" id="simGH" min="0" max="4" step="1" value="2" oninput="renderSim()" /></div>
        <div class="sim-box"><label>Consolidation Demand Drop <span id="lblDrop">5%</span></label><input type="range" id="simDrop" min="0" max="30" step="5" value="5" oninput="renderSim()" /></div>
      </div>
      <div class="kpi-grid" id="simKpis"></div>
      <div class="table-wrap" id="simTable"></div>
    </div>
    <div class="card"><h3>Strategic Scenarios Comparison (Annualized Contribution Margin, ₹ Lakhs/yr)</h3><div id="chScen" style="height:310px;"></div></div>
  </div>

  <!-- TAB 3: EXPERIMENT & NOVELTY -->
  <div id="tab-exp" class="tab-pane">
    <div class="callout warn">
      <b>Critical Finding — Complete Novelty Decay:</b> Pooled over 8 weeks, free delivery shows <b>+14.85% lift</b> (p = 1.66e-10). Underneath, weekly lift collapsed linearly at <b>−4.26 pp/week (R² = 0.814, p = 0.0022)</b> — from <b>+36.6% (LW1)</b> down to <b>−0.03% (LW8, p = 0.994)</b>! Total variable CM destroyed: <b>−₹2.63L (−₹12.48/user, p = 5.5e-48)</b>.
    </div>
    <div class="kpi-grid">
      <div class="kpi green"><div class="lbl">SRM Check (Chi²)</div><div class="val">p = 0.339</div><div class="sub">21,098 treat vs 20,902 ctrl (PASS)</div></div>
      <div class="kpi"><div class="lbl">8-Wk Pooled Lift</div><div class="val">+14.85%</div><div class="sub">0.7467 vs 0.6501 ord/user</div></div>
      <div class="kpi amber"><div class="lbl">Week 8 Lift</div><div class="val">−0.03%</div><div class="sub">p = 0.994 (fully decayed!)</div></div>
      <div class="kpi red"><div class="lbl">Var CM Impact / User</div><div class="val">−₹12.48</div><div class="sub">−₹2.63L total in 8 weeks</div></div>
    </div>
    <div class="grid2">
      <div class="card"><h3>Weekly Lift % with 95% CI (Novelty Decay)</h3><div id="chLift" style="height:340px;"></div></div>
      <div class="card"><h3>Night Orders / User by Week (Control Flat vs Treat Decaying)</h3><div id="chRate" style="height:340px;"></div></div>
    </div>
    <div class="card"><h3>ITT Experiment Results (All 42,000 Assigned Users, Unbiased Causal)</h3><div class="table-wrap" id="ittTable"></div></div>
    <div class="card"><h3>City-Level Heterogeneity (Lift % & Variable CM Impact)</h3><div class="table-wrap" id="expCityTable"></div></div>
  </div>

  <!-- TAB 4: DATA QUALITY & 12 QS -->
  <div id="tab-dq" class="tab-pane">
    <div class="card"><h3>M1. Data Quality Audit Summary (340,249 Raw → 316,981 Clean Delivered)</h3><div class="table-wrap" id="dqTable"></div></div>
    <div class="card"><h3>M3. The 12 Business Questions — Verified Answers & Executable SQLite Queries</h3><div id="qList"></div></div>
  </div>

  <!-- TAB 5: BONUS FORECAST & HALO -->
  <div id="tab-bonus" class="tab-pane">
    <div class="callout">
      <b>Bonus 1 — Daytime Halo Verdict: NO measurable halo in Weeks 9–16.</b> Observational DiD (night buyers vs non-night buyers): <b>−0.053 day orders/user (p = 0.089)</b>. Causal ITT (randomized free delivery → daytime orders): <b>+0.033 (+0.95%, p = 0.275, not significant)</b>.
    </div>
    <div class="card">
      <h3>
        <span>Bonus 2 — 4-Week Night Demand Forecast (Nov 23 – Dec 20, 2026)</span>
        <select id="fcCity" onchange="renderForecast()" style="padding:5px 10px;border-radius:6px;border:1px solid #CBD5E1;font-size:0.83rem;">
          <option value="All">All Cities</option>
          <option value="Bengaluru">Bengaluru</option>
          <option value="Mumbai">Mumbai</option>
          <option value="Gurugram">Gurugram</option>
          <option value="Hyderabad">Hyderabad</option>
        </select>
      </h3>
      <div id="chFc" style="height:370px;"></div>
      <p style="font-size:0.81rem;color:#475569;margin:8px 0 0;">Backtest (last 14 days, W15–W16): <b>MAPE = 4.61%</b> (vs 4.76% seasonal naive), 95% PI coverage = 100%. Note: Downward OLS slope (−1.05 ord/day) is driven by free-delivery novelty decay (−1.24/day, p&lt;0.001) while Control is flat (+0.20/day, p=0.135); steady-state floor ≈ <b>488 orders/day (~3,413/wk)</b>.</p>
    </div>
    <div class="card"><h3>City-Level 4-Week Forecast Summary</h3><div class="table-wrap" id="fcSumTable"></div></div>
  </div>

  <!-- TAB 6: ASK THE DATA -->
  <div id="tab-chat" class="tab-pane">
    <div class="card">
      <h3>Bonus 3 — Ask the Data (Zero-Hallucination Client-Side Query Engine)</h3>
      <p style="font-size:0.83rem;color:#475569;margin-top:0;">Click any question chip or type your own business question — queries run instantaneously over the verified pre-aggregated dataset and show the exact SQLite SQL equivalent.</p>
      <div class="chip-row" id="chatChips"></div>
      <div class="chat-bar">
        <input id="chatInput" placeholder="e.g., Worst stores in Gurugram at night · refund rate by city · weekly novelty decay · NIGHT15 promo..." onkeydown="if(event.key==='Enter')askChat()" />
        <button onclick="askChat()">Ask</button>
      </div>
      <div id="chatLog"></div>
    </div>
  </div>

  <div class="footer">Zippto Night Owl v1.1 Analytics Dashboard · Static zero-login build synced from verified SQLite & Python pipeline · <a href="https://github.com/sai2203-2005/zippto" target="_blank">View Source & Notebooks on GitHub</a></div>
</div>

<script id="zippto-data" type="application/json">__DATA_JSON__</script>
<script>
const D = JSON.parse(document.getElementById('zippto-data').textContent);
const CITIES = ['Bengaluru','Mumbai','Gurugram','Hyderabad'];
const BANDS = ['Night (00-04)','Morning (06-12)','Afternoon (12-17)','Evening (17-22)','Late Evening (22-24)'];
const GROUPS = ['control','free_delivery'];
const state = { cities: new Set(CITIES), bands: new Set(BANDS), groups: new Set(GROUPS) };

function fmtINR(v, sign=false) {
  const s = v < 0 ? '−' : (sign && v > 0 ? '+' : '');
  const a = Math.abs(v);
  return s + '₹' + a.toLocaleString('en-IN', {maximumFractionDigits: a < 1000 ? 2 : 0});
}
function fmtL(v, sign=false) {
  const s = v < 0 ? '−' : (sign && v > 0 ? '+' : '');
  const a = Math.abs(v);
  if (a >= 1e7) return s + '₹' + (a/1e7).toFixed(2) + ' Cr';
  return s + '₹' + (a/1e5).toFixed(2) + ' L';
}

function buildPills(elId, items, setRef) {
  const el = document.getElementById(elId);
  el.innerHTML = '';
  items.forEach(it => {
    const b = document.createElement('span');
    b.className = 'pill active';
    b.textContent = it.replace(' (00-04)','').replace(' (06-12)','').replace(' (12-17)','').replace(' (17-22)','').replace(' (22-24)','');
    b.title = it;
    b.onclick = () => {
      if (setRef.has(it) && setRef.size > 1) { setRef.delete(it); b.classList.remove('active'); }
      else { setRef.add(it); b.classList.add('active'); }
      renderOverview();
    };
    el.appendChild(b);
  });
}

function showTab(name, btn) {
  document.querySelectorAll('.tab-pane').forEach(p => p.classList.remove('active'));
  document.querySelectorAll('.tab-btn').forEach(b => b.classList.remove('active'));
  document.getElementById('tab-' + name).classList.add('active');
  btn.classList.add('active');
  if (name === 'ue') { renderUE(); renderSim(); }
  if (name === 'exp') renderExp();
  if (name === 'bonus') renderForecast();
  setTimeout(() => window.dispatchEvent(new Event('resize')), 60);
}

function onPeriodChange() {
  const p = document.getElementById('fPeriod').value;
  const mn = document.getElementById('fWmin'), mx = document.getElementById('fWmax');
  if (p === 'post') { mn.min = 9; mx.min = 9; mn.value = 9; mx.value = 16; }
  else { mn.min = 1; mx.min = 1; mn.value = 1; mx.value = 16; }
  renderOverview();
}

function getFilteredCube() {
  let wmin = +document.getElementById('fWmin').value;
  let wmax = +document.getElementById('fWmax').value;
  if (wmin > wmax) [wmin, wmax] = [wmax, wmin];
  document.getElementById('wkLbl').textContent = `W${wmin}–W${wmax}`;
  return D.cube.filter(r =>
    state.cities.has(r.city) && state.bands.has(r.hour_band) &&
    state.groups.has(r.experiment_group) && r.week_num >= wmin && r.week_num <= wmax
  );
}

function renderOverview() {
  const rows = getFilteredCube();
  const mCol = document.getElementById('fMargin').value;
  let ord=0, gmv=0, refGmv=0, cm=0, ot=0, refCnt=0;
  rows.forEach(r => { ord+=r.orders; gmv+=r.gmv; refGmv+=r.refund_gmv; cm+=r[mCol]; ot+=r.on_time; refCnt+=r.refund_cnt; });
  const netGmv = gmv - refGmv;
  const aov = ord ? gmv/ord : 0;
  const cmOrd = ord ? cm/ord : 0;
  const otPct = ord ? 100*ot/ord : 0;
  const refPct = gmv ? 100*refGmv/gmv : 0;

  // Lookup exact repeat rate for canonical slices
  let repText = '85.7% night';
  if (state.cities.size === 4 && state.groups.size === 2) {
    if (state.bands.size === 1 && state.bands.has('Night (00-04)')) repText = D.repeat_lookup.find(x=>x.key==='post_night').rate + '%';
    else if (state.bands.size === 5 && document.getElementById('fPeriod').value === 'post') repText = D.repeat_lookup.find(x=>x.key==='post_all').rate + '%';
    else if (state.bands.size === 5) repText = D.repeat_lookup.find(x=>x.key==='all_16w').rate + '%';
    else repText = D.repeat_lookup.find(x=>x.key==='post_day').rate + '%';
  }

  document.getElementById('kpiGrid').innerHTML = `
    <div class="kpi"><div class="lbl">Delivered Orders</div><div class="val">${ord.toLocaleString('en-IN')}</div><div class="sub">Filtered slice</div></div>
    <div class="kpi"><div class="lbl">Net GMV</div><div class="val">${fmtL(netGmv)}</div><div class="sub">Gross ${fmtL(gmv)}</div></div>
    <div class="kpi"><div class="lbl">AOV (GMV)</div><div class="val">${fmtINR(aov)}</div><div class="sub">Avg basket size</div></div>
    <div class="kpi ${cmOrd>=0?'green':'red'}"><div class="lbl">CM / Order</div><div class="val ${cmOrd>=0?'pos':'neg'}">${fmtINR(cmOrd, true)}</div><div class="sub">${fmtL(cm, true)} total</div></div>
    <div class="kpi"><div class="lbl">Repeat Rate</div><div class="val">${repText}</div><div class="sub">≥2 orders (since launch)</div></div>
    <div class="kpi ${otPct>=75?'green':'amber'}"><div class="lbl">On-Time %</div><div class="val">${otPct.toFixed(1)}%</div><div class="sub">15m night · 10m day SLA</div></div>
    <div class="kpi"><div class="lbl">Refund % GMV</div><div class="val">${refPct.toFixed(2)}%</div><div class="sub">${refCnt.toLocaleString('en-IN')} orders</div></div>
  `;

  // Weekly stacked bar
  const wkMap = {};
  rows.forEach(r => {
    const k = r.week_start;
    if (!wkMap[k]) wkMap[k] = { d: 0, n: 0, w: r.week_num };
    if (r.is_night) wkMap[k].n += r.orders; else wkMap[k].d += r.orders;
  });
  const wks = Object.keys(wkMap).sort();
  Plotly.newPlot('chWeekly', [
    { x: wks, y: wks.map(k => wkMap[k].n), name: 'Night (00–04 IST)', type: 'bar', marker: { color: '#4F46E5' } },
    { x: wks, y: wks.map(k => wkMap[k].d), name: 'Day (06–24 IST)', type: 'bar', marker: { color: '#94A3B8' } },
  ], { barmode: 'stack', margin: { t: 10, b: 40, l: 48, r: 12 }, legend: { orientation: 'h', y: 1.12 }, yaxis: { title: 'Orders' } }, { responsive: true, displayModeBar: false });

  // City x Hour Band heatmap
  const cList = CITIES.filter(c => state.cities.has(c));
  const bList = BANDS.filter(b => state.bands.has(b));
  const hmZ = cList.map(c => bList.map(b => {
    let o=0, v=0;
    rows.forEach(r => { if (r.city===c && r.hour_band===b) { o+=r.orders; v+=r[mCol]; } });
    return o ? +(v/o).toFixed(1) : null;
  }));
  Plotly.newPlot('chHeat', [{
    z: hmZ, x: bList.map(b => b.replace(' (','<br>(')), y: cList, type: 'heatmap',
    colorscale: 'RdYlGn', zmid: 0, text: hmZ.map(row => row.map(v => v===null?'':'₹'+v)),
    texttemplate: '%{text}', textfont: { size: 11, color: '#0F172A' }, showscale: true,
    colorbar: { title: '₹/ord', thickness: 12 }
  }], { margin: { t: 10, b: 55, l: 78, r: 12 } }, { responsive: true, displayModeBar: false });

  renderDrilldown();
}

function renderDrilldown() {
  const lvl = document.getElementById('ddLevel').value;
  const mCol = document.getElementById('fMargin').value;
  let data = [];
  if (lvl === 'city' || lvl === 'hour_band') {
    const rows = getFilteredCube();
    const map = {};
    rows.forEach(r => {
      const k = r[lvl];
      if (!map[k]) map[k] = { key: k, orders:0, gmv:0, ref:0, net_rev:0, rider:0, store:0, cm:0, ot:0 };
      const m = map[k];
      m.orders+=r.orders; m.gmv+=r.gmv; m.ref+=r.refund_gmv; m.net_rev+=r.net_rev;
      m.rider+=r.rider; m.store+=r.store; m.cm+=r[mCol]; m.ot+=r.on_time;
    });
    data = Object.values(map);
    if (lvl === 'hour_band') data.sort((a,b) => BANDS.indexOf(a.key) - BANDS.indexOf(b.key));
    else data.sort((a,b) => b.gmv - a.gmv);
  } else if (lvl === 'hour_ist') {
    const map = {};
    D.hours.filter(r => state.cities.has(r.city) && state.groups.has(r.experiment_group)).forEach(r => {
      const k = r.hour_ist;
      if (!map[k]) map[k] = { key: `Hour ${String(k).padStart(2,'0')}:00 IST`, h:k, orders:0, gmv:0, ref:0, net_rev:0, rider:0, store:0, cm:0, ot:0 };
      const m = map[k];
      m.orders+=r.orders; m.gmv+=r.gmv; m.ref+=r.refund_gmv; m.net_rev+=r.net_rev; m.rider+=r.rider; m.store+=r.store; m.cm+=r.cm; m.ot+=r.on_time;
    });
    data = Object.values(map).sort((a,b) => a.h - b.h);
  } else {
    const isNightOnly = state.bands.size === 1 && state.bands.has('Night (00-04)');
    const map = {};
    D.stores.filter(r => state.cities.has(r.city) && state.groups.has(r.experiment_group) && (!isNightOnly || r.is_night===1)).forEach(r => {
      const k = r.store_id;
      if (!map[k]) map[k] = { key: `${r.store_id} (${r.city}${r.night_enabled?' · Night':''})`, orders:0, gmv:0, ref:0, net_rev:0, rider:0, store:0, cm:0, ot:0 };
      const m = map[k];
      m.orders+=r.orders; m.gmv+=r.gmv; m.ref+=r.refund_gmv; m.net_rev+=r.net_rev; m.rider+=r.rider; m.store+=r.store; m.cm+=r[mCol]; m.ot+=r.on_time;
    });
    data = Object.values(map).sort((a,b) => a.cm - b.cm);
  }

  let html = `<table><thead><tr><th>Dimension</th><th class="num">Orders</th><th class="num">Net GMV</th><th class="num">AOV</th><th class="num">Net Rev/Ord</th><th class="num">Rider/Ord</th><th class="num">Store/Ord</th><th class="num">CM / Ord</th><th class="num">Total CM</th><th class="num">On-Time</th><th class="num">Refund %</th></tr></thead><tbody>`;
  data.forEach(d => {
    const cmo = d.orders ? d.cm/d.orders : 0;
    html += `<tr>
      <td><b>${d.key}</b></td>
      <td class="num">${d.orders.toLocaleString('en-IN')}</td>
      <td class="num">${fmtL(d.gmv - d.ref)}</td>
      <td class="num">${fmtINR(d.orders?d.gmv/d.orders:0)}</td>
      <td class="num">${fmtINR(d.orders?d.net_rev/d.orders:0)}</td>
      <td class="num">${fmtINR(d.orders?d.rider/d.orders:0)}</td>
      <td class="num">${fmtINR(d.orders?d.store/d.orders:0)}</td>
      <td class="num ${cmo>=0?'pos':'neg'}">${fmtINR(cmo, true)}</td>
      <td class="num ${d.cm>=0?'pos':'neg'}">${fmtL(d.cm, true)}</td>
      <td class="num">${(d.orders?100*d.ot/d.orders:0).toFixed(1)}%</td>
      <td class="num">${(d.gmv?100*d.ref/d.gmv:0).toFixed(2)}%</td>
    </tr>`;
  });
  html += '</tbody></table>';
  document.getElementById('ddTable').innerHTML = html;
}

function renderUE() {
  const wf = (el, gm, fee, rider, pkg, store) => {
    const cm = gm + fee + rider + pkg + store;
    Plotly.newPlot(el, [{
      type: 'waterfall', orientation: 'v',
      measure: ['relative','relative','relative','relative','relative','total'],
      x: ['Goods GM<br>(22%)','Delivery<br>Fee','Rider','Pkg','Night<br>Store','CM/Ord'],
      y: [gm, fee, rider, pkg, store, 0],
      text: [gm,fee,rider,pkg,store].map(v => (v>=0?'+':'')+v.toFixed(1)).concat([`₹${cm.toFixed(2)}`]),
      textposition: 'outside',
      increasing: { marker: { color: '#059669' } },
      decreasing: { marker: { color: '#DC2626' } },
      totals: { marker: { color: cm>=0 ? '#059669' : '#DC2626' } }
    }], { margin: { t: 10, b: 48, l: 42, r: 10 }, yaxis: { range: [-48, 175] }, showlegend: false }, { responsive: true, displayModeBar: false });
  };
  wf('wfDay', 123.99, 15.0, -34.81, -7.0, 0.0);
  wf('wfCtrl', 101.99, 25.0, -58.0, -7.0, -70.30);
  wf('wfTreat', 102.26, 0.0, -58.0, -7.0, -70.17);

  Plotly.newPlot('chScen', [{
    type: 'bar', orientation: 'h',
    y: D.scenarios.map(s => s.scenario).reverse(),
    x: D.scenarios.map(s => +(s.annualized_cm/1e5).toFixed(2)).reverse(),
    text: D.scenarios.map(s => (s.annualized_cm>=0?'+':'') + '₹' + (s.annualized_cm/1e5).toFixed(1) + 'L/yr').reverse(),
    textposition: 'outside',
    marker: { color: D.scenarios.map(s => s.annualized_cm>0 ? '#059669' : (s.annualized_cm===0?'#64748B':'#DC2626')).reverse() }
  }], { margin: { t: 10, b: 36, l: 330, r: 80 }, xaxis: { title: 'Annualized CM (₹ Lakhs / year)', range: [-55, 22] } }, { responsive: true, displayModeBar: false });
}

function renderSim() {
  const fee = +document.getElementById('simFee').value;
  const bm = +document.getElementById('simBM').value;
  const gh = +document.getElementById('simGH').value;
  const drop = +document.getElementById('simDrop').value;
  document.getElementById('lblFee').textContent = '₹' + fee;
  document.getElementById('lblBM').textContent = bm;
  document.getElementById('lblGH').textContent = gh;
  document.getElementById('lblDrop').textContent = drop + '%';

  let totSt=0, tot8=0;
  let rows = '';
  D.ctrl_city.forEach(r => {
    const nSt = (r.city==='Bengaluru'||r.city==='Mumbai') ? bm : gh;
    totSt += nSt;
    if (nSt === 0) {
      rows += `<tr><td><b>${r.city}</b></td><td class="num">0</td><td class="num">0</td><td class="num">0.0</td><td class="num">—</td><td class="num">₹0</td><td class="num">₹0</td></tr>`;
      return;
    }
    const vol = r.ctrl_orders_scaled_8w * (nSt < 4 ? (1 - drop/100) : 1);
    const varCm = r.var_cm_at_25_fee + (fee - 25);
    const cm8 = vol * varCm - nSt * 56 * 2300;
    tot8 += cm8;
    const ann = cm8 * 52 / 8;
    rows += `<tr><td><b>${r.city}</b></td><td class="num">${nSt}</td><td class="num">${Math.round(vol).toLocaleString('en-IN')}</td><td class="num">${(vol/(nSt*56)).toFixed(1)}</td><td class="num">₹${varCm.toFixed(2)}</td><td class="num ${cm8>=0?'pos':'neg'}">${fmtINR(cm8, true)}</td><td class="num ${ann>=0?'pos':'neg'}">${fmtL(ann, true)}/yr</td></tr>`;
  });
  const totAnn = tot8 * 52 / 8;
  document.getElementById('simKpis').innerHTML = `
    <div class="kpi"><div class="lbl">Total Night Stores</div><div class="val">${totSt}</div><div class="sub">vs 16 status quo</div></div>
    <div class="kpi ${tot8>=0?'green':'red'}"><div class="lbl">Simulated 8-Wk CM</div><div class="val ${tot8>=0?'pos':'neg'}">${fmtL(tot8, true)}</div><div class="sub">${fmtL(tot8+631513, true)} vs status quo</div></div>
    <div class="kpi ${totAnn>=0?'green':'red'}"><div class="lbl">Simulated Annual CM</div><div class="val ${totAnn>=0?'pos':'neg'}">${fmtL(totAnn, true)}/yr</div><div class="sub">${fmtL(totAnn+4104837, true)}/yr swing</div></div>
  `;
  document.getElementById('simTable').innerHTML = `<table><thead><tr><th>City</th><th class="num">Stores</th><th class="num">Orders (8wk)</th><th class="num">Ord/Store-Night</th><th class="num">Var CM/Ord</th><th class="num">CM (8wk)</th><th class="num">Annualized CM</th></tr></thead><tbody>${rows}</tbody></table>`;
}

function renderExp() {
  const wk = D.exp_weekly;
  const xs = wk.map(r => 'LW' + r.launch_week);
  const tr = D.exp_j.novelty_trend;
  Plotly.newPlot('chLift', [
    { x: xs, y: wk.map(r => r.lift_pct), type: 'scatter', mode: 'lines+markers', name: 'Weekly Lift % (95% CI)',
      error_y: { type: 'data', symmetric: false, array: wk.map(r => r.lift_ci_hi - r.lift_pct), arrayminus: wk.map(r => r.lift_pct - r.lift_ci_lo) },
      line: { color: '#4F46E5', width: 2.5 }, marker: { size: 8 } },
    { x: xs, y: wk.map(r => tr.intercept_pct + tr.slope_pp_per_week * r.launch_week), type: 'scatter', mode: 'lines',
      name: `Linear trend (${tr.slope_pp_per_week.toFixed(2)} pp/wk)`, line: { color: '#DC2626', dash: 'dash', width: 2 } }
  ], { margin: { t: 10, b: 36, l: 48, r: 14 }, yaxis: { title: 'Lift vs Control (%)' }, shapes: [{ type:'line', x0:0, x1:1, xref:'paper', y0:0, y1:0, line:{color:'#0F172A',width:1.2} }], legend: { orientation: 'h', y: 1.13 } }, { responsive: true, displayModeBar: false });

  Plotly.newPlot('chRate', [
    { x: xs, y: wk.map(r => r.rate_treat), name: 'Free Delivery (₹0 fee)', mode: 'lines+markers', line: { color: '#DC2626', width: 2.5 }, marker: { size: 7 } },
    { x: xs, y: wk.map(r => r.rate_ctrl), name: 'Control (₹25 fee)', mode: 'lines+markers', line: { color: '#059669', width: 2.5 }, marker: { size: 7 } }
  ], { margin: { t: 10, b: 36, l: 52, r: 14 }, yaxis: { title: 'Night Orders / User' }, legend: { orientation: 'h', y: 1.13 } }, { responsive: true, displayModeBar: false });

  let ih = `<table><thead><tr><th>Metric</th><th class="num">Free Deliv</th><th class="num">Control</th><th class="num">Diff</th><th class="num">95% CI</th><th class="num">Lift %</th><th class="num">p-value</th></tr></thead><tbody>`;
  D.exp_itt.forEach(r => {
    const cls = r.p_value < 0.05 ? (r.diff >= 0 && !r.label.includes('CM') && !r.label.includes('Net Rev') ? 'pos' : (r.diff < 0 ? 'neg' : '')) : '';
    ih += `<tr><td><b>${r.label}</b></td><td class="num">${r.treat_mean.toFixed(4)}</td><td class="num">${r.ctrl_mean.toFixed(4)}</td><td class="num ${cls}">${r.diff>=0?'+':''}${r.diff.toFixed(4)}</td><td class="num">[${r.ci95_lo.toFixed(3)}, ${r.ci95_hi.toFixed(3)}]</td><td class="num ${cls}">${r.lift_pct!==null?(r.lift_pct>=0?'+':'')+r.lift_pct.toFixed(2)+'%':'—'}</td><td class="num">${r.p_value < 0.001 ? r.p_value.toExponential(2) : r.p_value.toFixed(4)}</td></tr>`;
  });
  document.getElementById('ittTable').innerHTML = ih + '</tbody></table>';

  let ch = `<table><thead><tr><th>City</th><th class="num">Users</th><th class="num">Treat Ord/u</th><th class="num">Ctrl Ord/u</th><th class="num">Lift %</th><th class="num">95% CI</th><th class="num">p-value</th><th class="num">ΔVar CM / u</th><th class="num">Day Halo p</th></tr></thead><tbody>`;
  D.exp_city.forEach(r => {
    ch += `<tr><td><b>${r.city}</b></td><td class="num">${r.n_users.toLocaleString('en-IN')}</td><td class="num">${r.rate_treat.toFixed(4)}</td><td class="num">${r.rate_ctrl.toFixed(4)}</td><td class="num pos">+${r.lift_pct.toFixed(2)}%</td><td class="num">[${r.lift_ci_lo.toFixed(1)}%, ${r.lift_ci_hi.toFixed(1)}%]</td><td class="num">${r.p_value.toFixed(4)}</td><td class="num neg">₹${r.var_cm_diff_per_user.toFixed(2)}</td><td class="num">${r.day_halo_p.toFixed(3)}</td></tr>`;
  });
  document.getElementById('expCityTable').innerHTML = ch + '</tbody></table>';
}

function renderDQ() {
  const dq = D.dq;
  const rows = [
    ['Duplicates (order_id, normalized)', dq.duplicate_order_id_rows_removed_total.toLocaleString('en-IN'), '1,133 exact + 2,569 cross-format (city/UTC-IST). Deduplicated cleanly (3,685 non-test + 17 test).'],
    ['UTC Timestamps (legacy_pos)', dq.utc_raw_rows.toLocaleString('en-IN'), '30.04% stamped in UTC (...Z). Converted to IST (+05:30). Unfixed flips 8,769 night→day & 6,715 day→night!'],
    ['City Spelling & Whitespace', dq.city_variant_raw_rows_fixed.toLocaleString('en-IN'), '13 raw values (BLR, Bangalore, Bombay, Gurgaon, Hyd, trailing spaces) → 4 canonical cities.'],
    ['Test Orders (is_test / C_TEST_QA)', dq.test_rows_removed_after_dedup.toLocaleString('en-IN'), '917 raw (900 post-dedup: 870 delivered, 30 cancelled). All had GMV = ₹1.00.'],
    ['Refund Rows (-R suffix, +6h lag)', dq.refund_rows_clean.toLocaleString('en-IN'), '100% (10,005/10,005) link to parent delivered order. All stamped exactly +6h after parent!'],
    ['Cancelled Orders', dq.cancelled_rows_clean.toLocaleString('en-IN'), 'Excluded from delivered-order KPIs per definition.'],
  ];
  document.getElementById('dqTable').innerHTML = `<table><thead><tr><th>Issue</th><th class="num">Rows Affected</th><th>Fix & Impact</th></tr></thead><tbody>${rows.map(r=>`<tr><td><b>${r[0]}</b></td><td class="num">${r[1]}</td><td>${r[2]}</td></tr>`).join('')}</tbody></table>`;

  const titles = {
    Q1:'Delivered orders after cleaning (all 16 weeks)', Q2:'Net GMV by city since launch, ranked',
    Q3:'Share of orders since launch that are night (%)', Q4:'AOV (GMV) — night vs day since launch',
    Q5:'On-time % — night vs day since launch', Q6:'Contribution margin / order — night vs day',
    Q7:'City with most negative CM per night order', Q8:'Night repeat rate (≥2 orders)',
    Q9:'Refund rate (refunded GMV % of GMV)', Q10:'Duplicate order rows removed',
    Q11:'Raw rows with timestamps in UTC', Q12:'Experiment: night orders/user & % lift',
  };
  let qHtml = '';
  for (let i=1; i<=12; i++) {
    const k = 'Q' + i;
    const res = D.sql_ans.results[k];
    const cols = Object.keys(res[0]);
    const tbl = `<table><thead><tr>${cols.map(c=>`<th>${c}</th>`).join('')}</tr></thead><tbody>${res.map(r=>`<tr>${cols.map(c=>`<td>${r[c]}</td>`).join('')}</tr>`).join('')}</tbody></table>`;
    qHtml += `<details ${['Q1','Q6','Q7','Q12'].includes(k)?'open':''}><summary>${k}: ${titles[k]}</summary><div style="margin-top:8px;">${tbl}<pre class="sql">${D.sql_ans.queries[k].trim()}</pre></div></details>`;
  }
  document.getElementById('qList').innerHTML = qHtml;
}

function renderForecast() {
  const city = document.getElementById('fcCity').value;
  const h = city === 'All' ? D.hist_night : D.hist_city.filter(r => r.city === city);
  const f = city === 'All' ? D.fc_all : D.fc_city.filter(r => r.city === city);
  const traces = [
    { x: h.map(r => r.order_date), y: h.map(r => r.night_orders), name: 'Actual (W9–W16)', mode: 'lines+markers', line: { color: '#0F172A', width: 2 }, marker: { size: 4 } },
    { x: f.map(r => r.date), y: f.map(r => r.forecast), name: 'OLS Forecast (W17–W20)', mode: 'lines', line: { color: '#4F46E5', width: 2.5 } },
    { x: f.map(r=>r.date).concat(f.map(r=>r.date).reverse()), y: f.map(r=>r.hi95).concat(f.map(r=>r.lo95).reverse()),
      fill: 'toself', fillcolor: 'rgba(79,70,229,0.14)', line: { color: 'transparent' }, name: '95% PI' },
    { x: f.map(r=>r.date).concat(f.map(r=>r.date).reverse()), y: f.map(r=>r.hi80).concat(f.map(r=>r.lo80).reverse()),
      fill: 'toself', fillcolor: 'rgba(79,70,229,0.22)', line: { color: 'transparent' }, name: '80% PI' },
  ];
  if (city === 'All') {
    traces.push({ x: D.ctrl_daily.map(r=>r.order_date), y: D.ctrl_daily.map(r=>r.scaled), name: 'Control steady-state (scaled 42k)', mode: 'lines', line: { color: '#059669', dash: 'dot', width: 1.5 } });
  }
  Plotly.newPlot('chFc', traces, { margin: { t: 10, b: 40, l: 48, r: 16 }, yaxis: { title: 'Orders / Night' }, legend: { orientation: 'h', y: 1.12 } }, { responsive: true, displayModeBar: false });

  document.getElementById('fcSumTable').innerHTML = `<table><thead><tr><th>City</th><th class="num">Hist Daily Avg</th><th class="num">Trend / Day</th><th class="num">Trend p-val</th><th class="num">W17–W20 Total FC</th><th class="num">FC Ord / Store-Night</th></tr></thead><tbody>` +
    D.fc_sum.map(r => `<tr><td><b>${r.city}</b></td><td class="num">${r.hist_daily_avg}</td><td class="num">${r.trend_per_day}</td><td class="num">${r.trend_p}</td><td class="num">${r.w17_20_total_fc.toLocaleString('en-IN')}</td><td class="num">${r.avg_orders_per_store_night_fc}</td></tr>`).join('') + '</tbody></table>';
}

const CHIPS = [
  'Show margin by city at night',
  'Which stores lose the most money at night?',
  'Show weekly novelty decay lift',
  'Compare free delivery vs control',
  'What is the refund rate by city?',
  'Show hourly night orders and margin',
  'Show NIGHT15 promo performance',
];

function initChat() {
  document.getElementById('chatChips').innerHTML = CHIPS.map(c => `<span class="chip" onclick="document.getElementById('chatInput').value='${c}';askChat();">${c}</span>`).join('');
  document.getElementById('chatLog').innerHTML = `<div class="chat-msg"><b>Ready!</b> Ask any question above or type your own (e.g., <i>"Gurugram night stores"</i> or <i>"Mumbai refund rate"</i>).</div>`;
}

function askChat() {
  const q = document.getElementById('chatInput').value.trim();
  if (!q) return;
  const ql = q.toLowerCase();
  const cityMatch = [['Bengaluru',['bengaluru','bangalore','blr']],['Mumbai',['mumbai','bombay']],['Gurugram',['gurugram','gurgaon']],['Hyderabad',['hyderabad','hyd']]].find(([_,a]) => a.some(x => ql.includes(x)))?.[0] || null;
  let title='', sql='', cols=[], rows=[];

  if (ql.includes('novelty') || ql.includes('week') || ql.includes('decay')) {
    title = 'Weekly experiment lift (Free Delivery vs Control, LW1–LW8):';
    sql = `SELECT week_num - 8 AS lw, week_start, orders_treat, orders_ctrl, lift_pct, p_value FROM weekly_exp ORDER BY lw;`;
    cols = ['LW','Week Start','Treat Ord','Ctrl Ord','Lift %','p-value'];
    rows = D.exp_weekly.map(r => [`LW${r.launch_week}`, r.week_start, r.orders_treat, r.orders_ctrl, (r.lift_pct>=0?'+':'')+r.lift_pct+'%', r.p_value.toFixed(4)]);
  } else if (ql.includes('store') || ql.includes('dark')) {
    title = `Dark-store night P&L${cityMatch?' in '+cityMatch:''}:`;
    sql = `SELECT city, store_id, COUNT(*) AS night_orders, ROUND(COUNT(*)/56.0,1) AS ord_per_sn, ROUND(AVG(contribution_margin),2) AS cm_ord, ROUND(SUM(contribution_margin),0) AS total_cm FROM orders_delivered WHERE is_post_launch=1 AND is_night=1${cityMatch?` AND city='${cityMatch}'`:''} GROUP BY city, store_id ORDER BY total_cm ASC;`;
    const m = {};
    D.stores.filter(r => r.is_night===1 && (!cityMatch || r.city===cityMatch)).forEach(r => {
      if (!m[r.store_id]) m[r.store_id] = { city:r.city, id:r.store_id, o:0, cm:0 };
      m[r.store_id].o+=r.orders; m[r.store_id].cm+=r.cm;
    });
    cols = ['City','Store','Night Orders','Ord/Store-Night','CM / Ord','Total CM'];
    rows = Object.values(m).sort((a,b)=>a.cm-b.cm).map(r => [r.city, r.id, r.o, (r.o/56).toFixed(1), fmtINR(r.cm/r.o, true), fmtINR(r.cm, true)]);
  } else if (ql.includes('promo') || ql.includes('night15') || ql.includes('save15') || ql.includes('discount')) {
    title = 'Promo code performance (since launch):';
    sql = `SELECT promo_code, CASE WHEN is_night=1 THEN 'Night' ELSE 'Day' END AS seg, COUNT(*) AS orders, ROUND(AVG(gmv),2) AS aov, ROUND(AVG(discount),2) AS avg_disc, ROUND(AVG(contribution_margin),2) AS cm_ord FROM orders_delivered WHERE is_post_launch=1 GROUP BY promo_code, is_night;`;
    const m = {};
    D.promos.filter(r => !cityMatch || r.city===cityMatch).forEach(r => {
      const k = r.promo_code + '|' + r.is_night;
      if (!m[k]) m[k] = { p:r.promo_code, s:r.is_night?'Night':'Day', o:0, g:0, d:0, cm:0 };
      m[k].o+=r.orders; m[k].g+=r.gmv; m[k].d+=r.discount; m[k].cm+=r.cm;
    });
    cols = ['Promo','Segment','Orders','AOV','Avg Disc','CM / Ord'];
    rows = Object.values(m).sort((a,b)=>b.o-a.o).map(r => [r.p, r.s, r.o.toLocaleString('en-IN'), fmtINR(r.g/r.o), fmtINR(r.d/r.o), fmtINR(r.cm/r.o, true)]);
  } else if (ql.includes('hour') || ql.includes('midnight')) {
    title = `Hourly night performance (00–04 IST)${cityMatch?' in '+cityMatch:''}:`;
    sql = `SELECT hour_ist, COUNT(*) AS orders, ROUND(AVG(gmv),2) AS aov, ROUND(AVG(contribution_margin),2) AS cm_ord, ROUND(SUM(contribution_margin),0) AS total_cm FROM orders_delivered WHERE is_post_launch=1 AND is_night=1${cityMatch?` AND city='${cityMatch}'`:''} GROUP BY hour_ist ORDER BY hour_ist;`;
    const m = {};
    D.hours.filter(r => r.is_night===1 && (!cityMatch || r.city===cityMatch)).forEach(r => {
      if (!m[r.hour_ist]) m[r.hour_ist] = { h:r.hour_ist, o:0, g:0, cm:0 };
      m[r.hour_ist].o+=r.orders; m[r.hour_ist].g+=r.gmv; m[r.hour_ist].cm+=r.cm;
    });
    cols = ['Hour (IST)','Orders','AOV','CM / Ord','Total CM'];
    rows = Object.values(m).sort((a,b)=>a.h-b.h).map(r => [`0${r.h}:00–0${r.h+1}:00`, r.o.toLocaleString('en-IN'), fmtINR(r.g/r.o), fmtINR(r.cm/r.o, true), fmtINR(r.cm, true)]);
  } else if (ql.includes('experiment') || ql.includes('free delivery') || ql.includes('control') || ql.includes('lift')) {
    title = 'Free-delivery experiment summary (42,000 assigned users, since launch):';
    sql = D.sql_ans.queries.Q12.trim();
    cols = ['Group','Assigned Users','Night Orders','Orders/User','Lift vs Ctrl'];
    rows = D.sql_ans.results.Q12.map(r => [r.experiment_group, r.assigned_users.toLocaleString('en-IN'), r.night_orders.toLocaleString('en-IN'), r.night_orders_per_user, r.lift_vs_control_pct+'%']);
  } else if (ql.includes('refund')) {
    title = `Refund rate (% of GMV) by city & segment${cityMatch?' ('+cityMatch+')':''}:`;
    sql = `SELECT city, CASE WHEN is_night=1 THEN 'Night' ELSE 'Day' END AS seg, COUNT(*) AS orders, ROUND(100.0*SUM(refund_gmv)/SUM(gmv),2) AS refund_gmv_pct FROM orders_delivered WHERE is_post_launch=1${cityMatch?` AND city='${cityMatch}'`:''} GROUP BY city, is_night ORDER BY refund_gmv_pct DESC;`;
    const m = {};
    D.cube.filter(r => r.is_post_launch===1 && (!cityMatch || r.city===cityMatch)).forEach(r => {
      const k = r.city + '|' + r.is_night;
      if (!m[k]) m[k] = { c:r.city, s:r.is_night?'Night':'Day', o:0, g:0, rg:0 };
      m[k].o+=r.orders; m[k].g+=r.gmv; m[k].rg+=r.refund_gmv;
    });
    cols = ['City','Segment','Orders','Refund % GMV'];
    rows = Object.values(m).sort((a,b)=>(b.rg/b.g)-(a.rg/a.g)).map(r => [r.c, r.s, r.o.toLocaleString('en-IN'), (100*r.rg/r.g).toFixed(2)+'%']);
  } else {
    title = `Night unit economics by city${cityMatch?' ('+cityMatch+')':''} since launch:`;
    sql = `SELECT city, COUNT(*) AS night_orders, ROUND(AVG(gmv),2) AS aov, ROUND(AVG(contribution_margin),2) AS cm_per_order, ROUND(SUM(contribution_margin),0) AS total_cm FROM orders_delivered WHERE is_post_launch=1 AND is_night=1${cityMatch?` AND city='${cityMatch}'`:''} GROUP BY city ORDER BY cm_per_order ASC;`;
    const m = {};
    D.cube.filter(r => r.is_post_launch===1 && r.is_night===1 && (!cityMatch || r.city===cityMatch)).forEach(r => {
      if (!m[r.city]) m[r.city] = { c:r.city, o:0, g:0, cm:0 };
      m[r.city].o+=r.orders; m[r.city].g+=r.gmv; m[r.city].cm+=r.cm;
    });
    cols = ['City','Night Orders','AOV','CM / Ord','Total CM'];
    rows = Object.values(m).sort((a,b)=>(a.cm/a.o)-(b.cm/b.o)).map(r => [r.c, r.o.toLocaleString('en-IN'), fmtINR(r.g/r.o), fmtINR(r.cm/r.o, true), fmtINR(r.cm, true)]);
  }

  const tbl = `<table><thead><tr>${cols.map(c=>`<th>${c}</th>`).join('')}</tr></thead><tbody>${rows.map(r=>`<tr>${r.map(v=>`<td>${v}</td>`).join('')}</tr>`).join('')}</tbody></table>`;
  const msg = `<div class="chat-msg"><div style="color:#4F46E5;font-weight:700;margin-bottom:4px;">You: ${q}</div><div style="font-weight:600;margin-bottom:6px;">${title}</div>${tbl}<details style="margin-top:8px;"><summary>View SQLite SQL</summary><pre class="sql">${sql}</pre></details></div>`;
  document.getElementById('chatLog').insertAdjacentHTML('afterbegin', msg);
}

// BOOT
buildPills('fCities', CITIES, state.cities);
buildPills('fBands', BANDS, state.bands);
buildPills('fGroups', GROUPS, state.groups);
renderOverview();
renderDQ();
initChat();
</script>
</body>
</html>
"""

html_out = HTML_TEMPLATE.replace("__DATA_JSON__", data_json)
out_path = ROOT / "index.html"
out_path.write_text(html_out, encoding="utf-8")
print(f"Generated {out_path} ({out_path.stat().st_size/1024:.1f} KB)")
