# Zippto Night Owl — Analytics Build & Dashboard

> **Are midnight–4 AM grocery orders making or losing money?**  
> **Today: NO (`-₹21.52/order`, `-₹6.32L / 8 wk`, `-₹41.0L/yr`).**  
> **With ₹25 fee + GUR/HYD 4→2 store consolidation: YES (`+₹1.47L / 8 wk`, `+₹9.6L/yr` — a `+₹50.6L/yr` turnaround).**

![Experiment Novelty Effect](reports/figures/04_exp_novelty.png)

## Live Deliverables
- **Live Interactive Dashboard (Zero Login, Instant Load):**
  - Public Preview URL (works now): https://htmlpreview.github.io/?https://github.com/sai2203-2005/zippto/blob/main/index.html
  - Clean GitHub Pages URL (enable *Settings → Pages → Branch: `main` / `/ (root)`*): https://sai2203-2005.github.io/zippto/
- **Streamlit Dashboard Source:** Run locally with `streamlit run app.py` (includes KPI filters, drill-down, P&L scenario simulator, 12 verified SQL Q&As, 4-week forecast, and **Bonus "Ask the Data" NL→SQL chat**).
- **1-Page CFO Memo (M6):** [docs/CFO_MEMO.md](docs/CFO_MEMO.md) · [PDF](reports/Zippto_Night_Owl_CFO_Memo.pdf)
- **Full Analytics Report (M1–M7 + Bonus):** [docs/REPORT.md](docs/REPORT.md) · [PDF](reports/Zippto_Night_Owl_Full_Report.pdf)
- **12 Business Questions & SQL (M3):** [docs/ANSWER_TABLE.md](docs/ANSWER_TABLE.md) · [sql/zippto_12_questions.sql](sql/zippto_12_questions.sql)
- **Executed Analysis Notebook:** [notebooks/zippto_night_owl_analysis.ipynb](notebooks/zippto_night_owl_analysis.ipynb)
- **AI Judgment Log (M7):** [docs/AI_JUDGMENT.md](docs/AI_JUDGMENT.md)

## Key Headline Results

| Area | Key Finding |
| :--- | :--- |
| **Data Quality (M1)** | `340,249` raw → **`316,981` clean delivered**. Removed **3,702** duplicates (1,133 exact + 2,569 cross-format) & **900** test rows; normalized **102,359** city spellings; converted **102,224** UTC rows (`30.04%`) to IST; linked **10,005** `-R` refunds (all +6h lagged!). |
| **Unit Economics (M2)** | Blended Night CM: **`-₹21.52/order`** vs Day **`+₹97.17`**. Variable CM before store cost is **positive** (`+₹48.71` blended, **`+₹61.99` at ₹25 fee**). **Gurugram (`-₹50.65`)** and **Hyderabad (`-₹52.14`)** drive **83.8%** of losses. |
| **Experiment (M4)** | SRM `p=0.339`. Pooled 8-wk lift: **`+14.85%`** (`0.7467` vs `0.6501` orders/user, `p=1.66e-10`). **Novelty decay:** `-4.26 pp/wk` (`R²=0.81`, `p=0.002`) → **Week 8 lift = `-0.03%` (`p=0.994`)**. Destroyed **`-₹2.63L` var CM** (`-₹12.48/user`). |
| **Bonus 1 (Halo)** | No measurable daytime halo: DiD `-0.053` ord/user (`p=0.089`), causal ITT `+0.033` (`+0.95%`, `p=0.275`). |
| **Bonus 2 (Forecast)** | 4-week OLS forecast (MAPE `4.61%`): `3,436 → 3,281`/wk. Control steady-state floor: **`~488/day` (`~3,413/wk`)**. |
| **Bonus 3 (Chat)** | Built-in live NL → SQL assistant in Tab 6 of `app.py` (works offline & on Streamlit Cloud). |

## Repository Structure
```text
zippto/
├── app.py                          # Streamlit dashboard (M5 + Bonus 3 chat)
├── requirements.txt                # Python dependencies
├── data_raw/                       # Reference tables, cost sheet, README, questions.md (orders.csv gitignored; download link in brief)
├── data_clean/
│   ├── orders_delivered_clean.parquet  # Compact cleaned dataset (18.7 MB) powering app.py
│   └── store_nights.csv            # Full 896 store-night fixed cost calendar
├── sql/
│   └── zippto_12_questions.sql     # Standalone verified SQL for Q1–Q12 + bonus queries
├── notebooks/
│   └── zippto_night_owl_analysis.ipynb # Executed Jupyter notebook (M1–M4 + Bonus)
├── outputs/                        # JSON/CSV outputs from SQL, UE, experiment, scenarios, forecast
├── scripts/
│   ├── 00_audit_raw.py             # Initial raw audit
│   ├── 01_audit_subtleties.py      # Deep anomaly audit (city, UTC, refunds, test, stores)
│   ├── 02_verify_refund_and_dups.py # Equivalence & -R linking proofs
│   ├── 03_build_db_and_analyze.py  # Cleaning pipeline, SQLite DB builder, Q1–Q12 SQL, UE
│   ├── 04_experiment_and_bonus.py  # SRM, A/A, ITT, novelty panel, halo, 4-wk forecast
│   ├── 05_extra_checks.py          # Covariate check, control-only city UE, scenario P&L
│   └── 06_generate_charts.py       # 6 publication-grade PNG charts
├── docs/
│   ├── CFO_MEMO.md                 # 1-page CFO decision memo (M6)
│   ├── ANSWER_TABLE.md             # 12 business questions + SQL (M3)
│   ├── REPORT.md                   # Comprehensive analytics report
│   └── AI_JUDGMENT.md              # Honest AI judgment log (M7)
└── reports/
    ├── figures/                    # High-res PNG charts
    ├── Zippto_Night_Owl_CFO_Memo.pdf
    └── Zippto_Night_Owl_Full_Report.pdf
```

## Quick Start (Reproduce Everything)
```bash
pip install -r requirements.txt
# Place orders.csv from the dataset zip into data_raw/orders.csv
python scripts/03_build_db_and_analyze.py
python scripts/04_experiment_and_bonus.py
python scripts/05_extra_checks.py
python scripts/06_generate_charts.py
streamlit run app.py
```
