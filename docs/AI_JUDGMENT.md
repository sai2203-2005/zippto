# AI Judgment Log — How AI Helped, How We Verified It, and Where It Was Wrong (M7)

This project was built using AI-assisted analytics engineering (Gemini / Antigravity) paired with deterministic verification scripts, cross-checks, and human-style skepticism. Below is a concrete, honest accounting of what worked, how every result was audited, and **where AI / naive automated reasoning was actually wrong**.

---

## 1. Where AI Helped Most

| Phase | Specific Value Delivered | Speed / Quality Gain |
| :--- | :--- | :--- |
| **Deep Anomaly Discovery** | Automatically profiled every column, `repr()` whitespace in city names, regex timestamp patterns (`DDDD-DD-DDTDD:DD:DDZ` vs space-separated naive IST), duplicate column-diff matrices, and `-R` suffix refund linking. | Caught all 5 planted issues including the **cross-format duplicate** trap (2,569 missed by `df.duplicated()`) and the **+6h refund lag** trap in minutes. |
| **Dual-Engine Verification (SQL + pandas)** | Generated both a normalized SQLite database (`zippto.db`) with exact SQL queries for Q1–Q12 *and* independent pandas aggregations to cross-check every metric. | Zero mismatch between SQLite results and pandas tables. |
| **Statistical & Causal Rigor** | Built SRM chi-square, pre-launch A/A checks, Welch t-tests, cluster-robust user-week panel OLS (`treat × week`), covariate-adjusted regressions (controlling for `pre_active` imbalance), CUPED variance reduction, and Wald IV halo checks. | Uncovered the **novelty decay** (`-4.26 pp/wk`, `R² = 0.814`, `p = 0.0022` → **-0.03% in Week 8**). |
| **Interactive Productization** | Built the 6-tab Streamlit dashboard with scenario simulator sliders, downloadable drill-downs, and a deterministic NL-to-SQL chat engine running live over SQLite. | Turned static findings into a CFO-ready decision tool. |

---

## 2. How We Checked Every AI Output (Verification Protocol)

1. **Invariant Assertions in Pipeline (`scripts/03_build_db_and_analyze.py`):**
   - `assert df["city"].isna().sum() == 0` (every raw city string mapped).
   - `assert (df["is_utc_raw"] == (df["source_system"] == "legacy_pos")).all()` (no hidden UTC rows in `app`).
   - `assert refunds["parent_order_id"].isin(deliv["order_id"]).all()` (100% of 10,005 refunds matched a parent delivered order with identical customer, store, and city).
   - Verified post-normalization duplicates had **0 differing columns** across all 13 business fields.
2. **Dimension Cross-Referencing:** Checked order city vs `stores.city`, `riders.city`, and `customers.city` (0 mismatches across 335,647 non-test rows), and confirmed **0** post-launch delivered night orders came from non-night-enabled stores.
3. **Visual Inspection of Every Rendered Chart:** Opened every PNG figure after generation and corrected overlapping labels in `01_dq_traps.png`, `02_ue_waterfall.png`, `03_ue_city_breakeven.png`, `04_exp_novelty.png`, `05_exp_forest_and_halo.png`, and `06_forecast_scenarios.png`.
4. **Independent Sensitivity Checks:** Checked contribution margin under 3 refund treatments (exact `cost_sheet.json`, 22% refund margin hit, 100% refund GMV hit) and checked experiment results both unadjusted and covariate-adjusted (`pre_active`, `pre_orders`, `tenure_days`, `city`).
5. **Pre-submission Reproducibility:** Verified all scripts run end-to-end and output artifacts agree across SQL, CSV, JSON, Markdown, and Streamlit.

---

## 3. Where AI Was Wrong (Honest Failure Log)

### Failure #1 — Misinterpreting Aggregate Forecast Trend as Organic Demand Decline *(Analytical Error)*
- **What happened:** On the first pass of Bonus 2 (4-week night demand forecast), the AI-written OLS script regressed *total* daily night orders (`y ~ t + C(dow)`) and reported a statistically significant **downward trend of `-1.05 orders/day` (`p < 0.0001`, `R² = 0.393`)**, projecting demand falling from 3,436 orders/wk (W17) to 3,281 orders/wk (W20).
- **Why it was wrong:** Blindly extrapolating aggregate demand confuses **experiment novelty decay** with **organic business decline**.
- **How it was caught & fixed:** Splitting the series by experiment arm in `scripts/05_extra_checks.py` revealed **Control (₹25 fee) is actually flat-to-slightly growing (`+0.20 orders/day`, `p = 0.135`, mean 242.7/day = 487.6/day scaled to 42k users)** while **100% of the downward slope came from `free_delivery` decaying (`-1.24 orders/day`, `p < 0.0001`) back down to the control floor**. We corrected the narrative and plotted the control steady-state floor right alongside the OLS forecast in Figure 6!

### Failure #2 — `statsmodels` Prediction Matrix Shape Crash *(Code Bug)*
- **What happened:** In `scripts/04_experiment_and_bonus.py`, the AI wrote `X_fut = pd.get_dummies(..., drop_first=True)` followed by `sm.add_constant(...)`, which produced a `(14, 9)` matrix against an `(8,)` fitted parameter vector when aligning dummy columns for the 14-day backtest window (`ValueError: shapes (14,9) and (8,) not aligned`).
- **How it was caught & fixed:** Caught immediately on execution. Rewrote the feature builder with `drop_first=False`, explicit `const = 1.0`, and strict column selection `X_fut[X_tr.columns]`.

### Failure #3 — In-Memory SQLite Fallback Missing `experiment_assignment` & GitHub 100 MB Limit *(Architecture Oversight)*
- **What happened:** The first draft of `app.py` pointed Tab 6 ("Ask the Data") directly at `data_clean/zippto.db` (137.6 MB — exceeding GitHub's 100 MB file limit!). During the first fix, the fallback built an in-memory SQLite DB with `orders_delivered` *only*, forgetting that the `"experiment"` and `"novelty"` SQL queries join/reference `experiment_assignment`.
- **How it was caught & fixed:** Caught while auditing file sizes and SQL table references before committing. Added `orders_delivered_clean.parquet` (18.67 MB), `.gitignore`'d files >100 MB, and updated `get_chat_conn()` to load both `orders_delivered` and `experiment_assignment.csv` (1.26 MB) into a cached `:memory:` SQLite connection for zero-dependency Streamlit Cloud deployment.

---

### Bottom Line on AI Judgment
AI is remarkably fast at **breadth** (auditing 340k rows, running 12 SQL checks, fitting 8 statistical tests), but **naive averages and unsplit time series still fool it unless you interrogate the mechanism** — as both the Week 8 novelty collapse and the control-vs-treatment demand trend proved.
