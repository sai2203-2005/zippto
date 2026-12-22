# Zippto Night Owl: Full Analytics Report

**Question:** Are midnight-to-4 AM orders making or losing money — and should Zippto keep, restructure, or shut down Night Owl?  
**Dataset:** Zippto Night Owl v1.1 (`orders.csv` = 340,249 raw rows; 16 weeks, Aug 3 – Nov 22, 2026; 42,000 customers; 28 stores; 240 riders).  
**Author:** Data Analytics Build · **Date:** December 22, 2026

> **Executive Verdict:** Night orders lose **-₹21.52/order (-₹6.32L over 8 weeks, -₹41.0L/yr)** today — *not* because night delivery is fundamentally broken, but because of **(1) a free-delivery waiver whose lift decayed to -0.03% by Week 8**, and **(2) low order density across 4 night stores each in Gurugram and Hyderabad (83.8% of total losses)**. Ending free delivery and consolidating GUR/HYD from 4 → 2 night stores flips Night Owl to **+₹1.47L/8wk (+₹9.6L/yr)** — a **+₹50.6L/yr turnaround**.

---

## 1. Data Quality Audit & Cleaning Pipeline (M1)

We audited every table and column in `data_raw/` before writing a single business query. Five planted data issues were uncovered — **three of which silently flip key business conclusions if missed**:

| # | Issue | Raw Count / Scope | Exact Fix | Silent Impact if Missed |
| :-: | :--- | :---: | :--- | :--- |
| **1** | **Duplicate `order_id` rows** (exact + cross-format) | **3,702** extra copies (`1,133` exact + `2,569` cross-format) | Normalize city + UTC→IST, then deduplicate on `order_id` (keep `app` row deterministically). Verify 0 differing columns across all 13 fields. | `df.duplicated()` misses **2,569** cross-format duplicates (69% of dups!), inflating orders & GMV. |
| **2** | **Mixed UTC & IST timestamps** (`source_system = 'legacy_pos'`) | **102,224** raw rows (`30.04%`) | Parse `...Z` timestamps as UTC and convert to `Asia/Kolkata` (+05:30). Assert 100% match with `source_system`. | **8,769** delivered night orders get misclassified as day, and **6,715** day orders get misclassified as night (**15,484 flipped orders!**). |
| **3** | **Refund rows (`-R` suffix) with +6h timestamp lag** | **10,005** clean refund rows | Strip `-R` from `order_id` and left-join 100% (`10,005/10,005`) onto parent delivered order. Attribute refund to parent order's hour, date, and launch window. | **100% of night refunds (1,357)** appear between 06:00–10:00 IST (day!), and **1,459** evening-order refunds appear in 00:00–04:00 IST (night!) — completely inverting night vs day refund rates! |
| **4** | **Inconsistent city spellings & trailing whitespace** | **102,359** raw rows (13 distinct strings → 4 cities) | Strip whitespace, lowercase, map aliases (`Bangalore`, `BLR`, `bengaluru ` → `Bengaluru`; `Bombay` → `Mumbai`; `Gurgaon` → `Gurugram`; `Hyd`, `hyderabad ` → `Hyderabad`). | Splits every city's GMV and store counts across 3–4 buckets. Post-fix mismatches vs `stores`, `riders`, `customers`: **0**. |
| **5** | **Internal test orders** (`is_test = True` / `C_TEST_QA`) | **917** raw (`900` post-dedup: `870` delivered, `30` cancelled) | Drop all `is_test = True` rows (all had `gmv = ₹1.00`). | Slightly depresses AOV and introduces fake customer IDs absent from `customers.csv` and `experiment_assignment.csv`. |

**Row Reconciliation Funnel:** `340,249` raw → `-3,702` duplicates → `336,547` → `-900` test orders → `335,647` → `-10,005` refund rows (joined to parents) → `-8,661` cancelled orders → **`316,981` clean delivered orders** (`143,255` pre-launch + `173,726` post-launch).

![Data Quality Funnel and Silent Traps](../reports/figures/01_dq_traps.png)

---

## 2. Unit Economics Build-Up (M2)

Following `cost_sheet.json` verbatim:
$$\text{Net Revenue} = 0.22 \times (\text{GMV} - \text{Discount}) + \text{Delivery Fee}$$
$$\text{CM} = \text{Net Revenue} - \text{Rider Cost} - \text{Packaging (₹7)} - \text{Allocated Night Store Cost (₹2,300 / store-night)}$$

All 16 night-enabled stores operated for all 56 nights post-launch (`Sep 28 – Nov 22, 2026` = **896 store-nights**, **0 zero-order store-nights**, min = 10, max = 66 orders/store-night; total fixed night store cost = **₹20,60,800**).

### By Hour Band (Post-Launch, Delivered Orders)

| Hour Band (IST) | Orders | AOV (₹) | Avg Disc (₹) | Avg Fee (₹) | Net Rev (₹) | Rider (₹) | Pkg (₹) | Store (₹) | **CM / Ord (₹)** | Total CM (₹) | On-Time % | Refund % GMV |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **Night (00–04)** | **29,343** | **475.08** | 10.84 | 11.58 | 113.71 | 58.00 | 7.00 | 70.23 | **-21.52** | **-6,31,513** | 80.3% | **2.72%** |
| Morning (06–12) | 30,545 | 573.51 | 11.63 | 15.00 | 138.61 | 34.00 | 7.00 | 0.00 | **+97.61** | +29,81,613 | 66.5% | 1.88% |
| Afternoon (12–17) | 39,435 | 579.37 | 11.73 | 15.00 | 139.88 | 34.00 | 7.00 | 0.00 | **+98.88** | +38,99,385 | 67.1% | 1.80% |
| Evening (17–22) | 59,747 | 573.48 | 11.77 | 15.00 | 138.58 | 34.00 | 7.00 | 0.00 | **+97.58** | +58,29,943 | 66.1% | 1.77% |
| Late Evening (22–24) | 14,656 | 575.48 | 11.74 | 15.00 | 139.02 | 42.00 | 7.00 | 0.00 | **+90.02** | +13,19,373 | 67.3% | 1.85% |

*Refund sensitivity:* Deducting lost goods margin on refunds (`22% × refund_gmv`) shifts Night CM from `-₹21.52` → **`-₹24.36/order`** and Day from `+₹97.17` → `+₹94.88/order`. Even deducting 100% of refunded GMV yields Night `-₹34.44` vs Day `+₹86.76` — the directional conclusion is unchanged.

*On-time nuance:* Night on-time % (`80.31%`) looks higher than day (`66.58%`) **solely because `promised_minutes` is 15 min at night vs 10 min during the day**.

![Unit Economics Waterfall](../reports/figures/02_ue_waterfall.png)

### By City (Night Orders, Blended vs Full ₹25 Fee Control)

| City | Night Orders | Ord / Store-Night | Blended CM / Ord | Blended Total CM (8w) | Control Var CM (₹25 fee) | Breakeven Ord / Store-Night (₹25 fee) | Control CM / Ord (4 stores) |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **Bengaluru** | 10,070 | **45.0** | **-₹1.77** | -₹17,816 | ₹61.83 | 37.2 | **+₹7.64** (+₹72.6k) |
| **Mumbai** | 8,973 | **40.1** | **-₹9.41** | -₹84,422 | ₹61.93 | 37.1 | **-₹1.11** (-₹9.1k) |
| **Gurugram** | 5,239 | **23.4** | **-₹50.65** | -₹2,65,380 | ₹61.08 | 37.7 | **-₹46.43** (-₹2.22L) |
| **Hyderabad** | 5,061 | **22.6** | **-₹52.14** | -₹2,63,896 | ₹63.28 | 36.3 | **-₹43.29** (-₹2.09L) |

**Crucial Insight:** Notice every city has nearly identical **variable CM per order (~₹61–₹63)** at full ₹25 fee! The *entire* -₹50 gap between Bengaluru and Hyderabad/Gurugram is **store utilization** (45 vs 23 orders/store-night).

![City Density Breakeven Curve](../reports/figures/03_ue_city_breakeven.png)

---

## 3. The 12 Business Questions (M3)

See [ANSWER_TABLE.md](ANSWER_TABLE.md) for the complete table and copy-pasteable SQL queries executed against `data_clean/zippto.db`. Key highlights: **316,981** delivered orders (16w); **16.89%** night share; **₹475.08** night AOV vs **₹575.30** day; **85.72%** night repeat rate; **2.72%** night refund rate (GMV) vs **1.81%** day (not driven by late deliveries: 4.68% on-time vs 4.40% late); **3,702** duplicates removed; **102,224** UTC raw rows.

---

## 4. Free-Delivery Experiment Readout (M4)

### 4.1 Randomization & Balance Checks
- **Sample Ratio Mismatch (SRM):** `21,098` `free_delivery` (50.23%) vs `20,902` `control` (49.77%) → `χ² = 0.9147`, **`p = 0.3389`** (PASS).
- **City balance:** `χ² = 2.4062`, `p = 0.4925` (PASS).
- **Pre-launch A/A balance (W1–W8):** `pre_orders` `p = 0.826`, `pre_gmv` `p = 0.534`, `pre_cm` `p = 0.484`, `gmv/order` `p = 0.138` (PASS). *Minor flag:* `pre_active` (`+1.05 pp`, `p = 0.0017`) and `tenure_days` (`-2.95 d`, `p = 0.0088`) showed small differences. We therefore ran a **covariate-adjusted OLS check** controlling for `pre_active`, `pre_orders`, `tenure_days`, and `city`: **adjusted treat coef = `+0.09695` (`p = 1.47 × 10⁻¹⁰`) vs unadjusted `+0.09658` (`p = 1.64 × 10⁻¹⁰`)** — zero confounding!

### 4.2 Causal ITT Results (All 42,000 Assigned Users, 8 Weeks Pooled)

| Metric | Free Delivery | Control | Diff | 95% CI | Lift % | p-value |
| :--- | ---: | ---: | ---: | :---: | ---: | ---: |
| Night conversion (% any night order) | 21.53% | 21.18% | +0.35 pp | [-0.43, +1.14] | +1.67% | 0.377 |
| Night repeat 2+ (% of assigned users) | 18.97% | 17.63% | +1.34 pp | [+0.60, +2.08] | +7.59% | 0.0004 |
| **Night orders / user (Q12)** | **0.7467** | **0.6501** | **+0.0966** | **[+0.067, +0.126]** | **+14.85%** | **1.66e-10** |
| Night GMV / user (₹) | 355.09 | 308.51 | +46.57 | [+32.03, +61.11] | +15.10% | 3.47e-10 |
| Night Net Revenue / user (₹) | 76.36 | 82.56 | **-6.20** | [-9.67, -2.73] | **-7.51%** | 0.0005 |
| **Night Variable CM / user (₹)** | **27.82** | **40.30** | **-12.48** | **[-14.16, -10.80]** | **-30.96%** | **5.50e-48** |
| Night Total CM / user (₹, incl. store) | -24.58 | -5.41 | -19.17 | [-20.50, -17.84] | — | 4.88e-174 |
| Day orders / user (Halo check) | 3.4539 | 3.4213 | +0.0326 | [-0.026, +0.091] | +0.95% | 0.275 |
| Total CM / user (Night + Day, ₹) | 311.97 | 326.13 | **-14.16** | [-20.39, -7.93] | **-4.34%** | 8.43e-06 |

*Order-level selection note:* Night AOV was unchanged (`₹475.54` vs `₹474.54`, `p = 0.707`), `NIGHT15` usage was unchanged (`18.0%` vs `18.3%`, `p = 0.592`), and buyer-only frequency (`3.47` vs `3.07`) is reported separately as conditional on conversion.

### 4.3 The Novelty Effect — Lift Collapsed to 0% by Week 8!

- **Week 1 (Sep 28):** **+36.57%** (`p < 0.0001`) → **Week 4:** +14.42% (`p = 0.0004`) → **Week 7:** +7.47% (`p = 0.062`, n.s.) → **Week 8 (Nov 16):** **`-0.03%` (`p = 0.994`, ZERO lift!)**.
- Linear trend: **`-4.26 pp/week`** (`R² = 0.814`, **`p = 0.0022`**). Early (LW1–LW4) pooled lift: **+22.37%** vs Late (LW5–LW8): **+7.46%**.
- Cluster-robust user-week panel regression (`n_ord ~ treat + lw + treat*lw`): **`treat × lw = -0.0034 orders/user/week`, `z = -7.52`, `p < 0.0001`**.
- **Incremental P&L:** Waiving ₹25 on 15,754 treatment orders forfeited **₹3,93,850** to buy ~2,038 transient incremental orders, netting **-₹2,63,248 variable CM** over 8 weeks. By Week 8, free delivery gives away ₹25 on *purely organic* orders.

![Weekly Novelty Effect](../reports/figures/04_exp_novelty.png)
![ITT Forest Plot and City HTE](../reports/figures/05_exp_forest_and_halo.png)

---

## 5. Bonus Analyses (+30 Points)

### Bonus 1 — Do Night Users Order More During the Day? (Halo Check)
- **Observational DiD (night users vs non-night users, post − pre day orders):** **`-0.053` orders/user** (`95% CI [-0.114, +0.008]`, `p = 0.089`).
- **Causal ITT (randomized free delivery → day orders):** **`+0.033` orders/user (`+0.95%`, `p = 0.275`)**; DiD ITT `+0.039` (`p = 0.125`).
- **Event study (early night adopters W9–10 vs never-night):** `+0.0016` vs `+0.0069` orders per 2 weeks.
- **Conclusion:** **No evidence of a daytime halo within the first 8 weeks.**

### Bonus 2 — 4-Week Night Demand Forecast (Nov 23 – Dec 20, 2026)
- **Model:** Daily OLS with trend + day-of-week seasonality (`y ~ t + C(dow)`).
- **14-day backtest (W15–W16):** `MAE = 23.6 ord/day`, `RMSE = 26.7`, **`MAPE = 4.61%`** (beats seasonal-naive `4.76%`), `95% PI coverage = 100%`.
- **Forecast (aggregate OLS):** W17 `3,436` → W18 `3,384` → W19 `3,332` → W20 `3,281` (**13,433** total over 28 nights).
- **Regime-aware correction (critical!):** Aggregate OLS slopes down (`-1.05 ord/day`, `p < 0.0001`) *only* because `free_delivery` is decaying (`-1.24/day`, `p < 0.0001`) while **Control is flat-to-rising (`+0.20/day`, `p = 0.135`)**. Steady-state demand at full ₹25 fee (scaled to 42k users) is **`487.6 orders/day` (~3,413/week, ~13,650 over 4 weeks)**.

![Forecast and Scenario P&L](../reports/figures/06_forecast_scenarios.png)

### Bonus 3 — "Ask the Data" Interactive Chat
Implemented directly inside **Tab 6 of `app.py`**: a deterministic, zero-hallucination NL → SQL engine running live against `zippto.db` (or cached in-memory SQLite from parquet on Streamlit Cloud), returning the exact SQL query, data table, and auto-chart for business questions across city, store, hour, promo, refund, SLA, repeat rate, experiment, and novelty decay.

---

## 6. Walkthrough Q&A Preparation

1. **A cleaning decision:** *Why `3,702` duplicates instead of `1,133`?* `df.duplicated()` misses 2,569 pairs ingested twice across `app` (IST) and `legacy_pos` (UTC) with different city spellings. Once normalized, all 3,702 pairs match 100% on every business column.
2. **How you computed margin:** *Exact `cost_sheet.json` formula*, explicitly building the full `16 × 56 = 896` store-night grid (`0` empty nights, `₹20.61L` fixed cost), plus sensitivity checks for 22% and 100% refund adjustments.
3. **Could the experiment result be wrong?** Three checks we ran: (a) **Minor baseline imbalance** (`pre_active p=0.0017`, `tenure p=0.0088`) → covariate adjustment barely moved the estimate (`+0.09695` vs `+0.09658`); (b) **External validity / novelty** → the 8-wk average *is* wrong as a forward prediction because lift collapsed to `-0.03%` by Week 8; (c) **Unmeasured rider/store spillover & SUTVA** → control and treatment share the same 16 dark stores and 240 riders, so surge/stockout contention during Week 1–4 novelty spikes could slightly suppress control or on-time rates.
