import json
from pathlib import Path

ROOT = Path(".")
OUT = ROOT / "outputs"
SQL_DIR = ROOT / "sql"
NB_DIR = ROOT / "notebooks"
SQL_DIR.mkdir(exist_ok=True)
NB_DIR.mkdir(exist_ok=True)

with open(OUT / "sql_answers.json", encoding="utf-8") as f:
    sql_data = json.load(f)

titles = {
    "Q1": "How many delivered orders are there after cleaning (all 16 weeks)?",
    "Q2": "Net GMV (GMV minus refunds) by city since launch, ranked.",
    "Q3": "Share of orders since launch that are night orders (%).",
    "Q4": "Average order value (GMV) of night and day orders since launch.",
    "Q5": "On-time % (delivered within promised minutes) for night and day orders since launch.",
    "Q6": "Contribution margin per order for night and day orders since launch.",
    "Q7": "Which city has the most negative contribution margin per night order?",
    "Q8": "Night repeat rate: of customers with a night order since launch, what % placed 2 or more?",
    "Q9": "Refund rate (refunded GMV as % of GMV) for night and day orders since launch.",
    "Q10": "How many duplicate order rows did you remove?",
    "Q11": "How many raw rows have timestamps in UTC?",
    "Q12": "Experiment: night orders per assigned user in free_delivery vs control since launch, and % lift.",
}

# 1. Write standalone sql/zippto_12_questions.sql
lines = [
    "-- =============================================================================",
    "-- Zippto Night Owl: Verified SQL Queries for All 12 Business Questions (M3)",
    "-- Database: SQLite (data_clean/zippto.db, built by scripts/03_build_db_and_analyze.py)",
    "-- Definitions:",
    "--   Night        = orders placed 00:00 to 04:00 IST (hour_ist IN (0, 1, 2, 3))",
    "--   Since launch = created_at_ist >= '2026-09-28 00:00:00' (is_post_launch = 1)",
    "--   Cleaned data = DELIVERED only, deduped on order_id after city & UTC->IST",
    "--                  normalization, is_test=False, refunds (-R) linked to parents.",
    "-- =============================================================================",
    "",
]

for qid in [f"Q{i}" for i in range(1, 13)]:
    q_sql = sql_data["queries"][qid].strip()
    lines.append(f"-- -----------------------------------------------------------------------------")
    lines.append(f"-- {qid}: {titles[qid]}")
    lines.append(f"-- -----------------------------------------------------------------------------")
    lines.append(q_sql)
    lines.append("")

# Add bonus analytical SQL queries (Hour band UE, Store-level night P&L, Weekly novelty decay)
lines.extend([
    "-- -----------------------------------------------------------------------------",
    "-- BONUS A: Unit economics by hour band (since launch)",
    "-- -----------------------------------------------------------------------------",
    """SELECT
    hour_band,
    COUNT(*) AS orders,
    ROUND(AVG(gmv), 2) AS aov_gmv,
    ROUND(AVG(discount), 2) AS avg_discount,
    ROUND(AVG(delivery_fee), 2) AS avg_delivery_fee,
    ROUND(AVG(net_revenue), 2) AS avg_net_revenue,
    ROUND(AVG(rider_cost_per_order), 2) AS avg_rider_cost,
    ROUND(AVG(packaging_cost), 2) AS avg_packaging_cost,
    ROUND(AVG(night_store_cost), 2) AS avg_night_store_cost,
    ROUND(AVG(contribution_margin), 2) AS avg_cm_per_order,
    ROUND(SUM(contribution_margin), 2) AS total_cm,
    ROUND(100.0 * AVG(on_time), 2) AS on_time_pct,
    ROUND(100.0 * SUM(refund_gmv) / SUM(gmv), 2) AS refund_rate_gmv_pct
FROM orders_delivered
WHERE is_post_launch = 1
GROUP BY hour_band
ORDER BY MIN(hour_ist);""",
    "",
    "-- -----------------------------------------------------------------------------",
    "-- BONUS B: Dark-store night P&L drill-down (16 night-enabled stores)",
    "-- -----------------------------------------------------------------------------",
    """SELECT
    city,
    store_id,
    COUNT(*) AS night_orders,
    ROUND(COUNT(*) / 56.0, 1) AS orders_per_store_night,
    ROUND(AVG(gmv), 2) AS aov,
    ROUND(AVG(contribution_margin), 2) AS cm_per_order,
    ROUND(SUM(contribution_margin), 2) AS total_cm
FROM orders_delivered
WHERE is_post_launch = 1 AND is_night = 1
GROUP BY city, store_id
ORDER BY total_cm ASC;""",
    "",
    "-- -----------------------------------------------------------------------------",
    "-- BONUS C: Week-by-week experiment lift (novelty decay check, LW1-LW8)",
    "-- -----------------------------------------------------------------------------",
    """WITH grp_users AS (
    SELECT experiment_group, COUNT(*) AS n_users
    FROM experiment_assignment
    GROUP BY experiment_group
),
wk AS (
    SELECT week_num, week_start, experiment_group, COUNT(*) AS orders
    FROM orders_delivered
    WHERE is_post_launch = 1 AND is_night = 1
    GROUP BY week_num, week_start, experiment_group
)
SELECT
    w.week_num - 8 AS launch_week,
    w.week_start,
    SUM(CASE WHEN w.experiment_group = 'free_delivery' THEN w.orders ELSE 0 END) AS treat_orders,
    SUM(CASE WHEN w.experiment_group = 'control' THEN w.orders ELSE 0 END) AS ctrl_orders,
    ROUND(100.0 * (
        (1.0 * SUM(CASE WHEN w.experiment_group = 'free_delivery' THEN w.orders ELSE 0 END) /
         (SELECT n_users FROM grp_users WHERE experiment_group = 'free_delivery')) /
        (1.0 * SUM(CASE WHEN w.experiment_group = 'control' THEN w.orders ELSE 0 END) /
         (SELECT n_users FROM grp_users WHERE experiment_group = 'control')) - 1.0
    ), 2) AS lift_pct
FROM wk w
GROUP BY w.week_num, w.week_start
ORDER BY w.week_num;""",
    "",
])

sql_path = SQL_DIR / "zippto_12_questions.sql"
sql_path.write_text("\n".join(lines), encoding="utf-8")
print(f"Wrote {sql_path} ({sql_path.stat().st_size:,} bytes)")

# 2. Build clean Jupyter notebook notebooks/zippto_night_owl_analysis.ipynb
def md_cell(text):
    return {"cell_type": "markdown", "metadata": {}, "source": text.splitlines(keepends=True)}

def code_cell(code):
    return {
        "cell_type": "code",
        "execution_count": None,
        "metadata": {},
        "outputs": [],
        "source": code.splitlines(keepends=True),
    }

cells = [
    md_cell(
        "# Zippto Night Owl: Data Quality, Unit Economics, 12 SQL Questions & Experiment Analysis\n\n"
        "**Question:** Are midnight-to-4 AM orders making or losing money?\n\n"
        "> **TL;DR:** Night orders lose **-₹21.52/order (-₹6.32L/8wk, -₹41.0L/yr)** today — driven by **(1)** a free-delivery waiver whose lift collapsed from **+36.6% (LW1)** to **-0.03% (LW8, p=0.994)**, and **(2)** low store density in Gurugram & Hyderabad (83.8% of losses). Ending free delivery and consolidating GUR/HYD from 4 → 2 night stores flips Night Owl to **+₹1.47L/8wk (+₹9.6L/yr)** — a **+₹50.6L/yr turnaround**.\n"
    ),
    code_cell(
        "import json, sqlite3\n"
        "from pathlib import Path\n"
        "import numpy as np\n"
        "import pandas as pd\n"
        "from scipy import stats\n"
        "import statsmodels.formula.api as smf\n\n"
        "ROOT = Path.cwd().parent if Path.cwd().name == 'notebooks' else Path.cwd()\n"
        "RAW = ROOT / 'data_raw'\n"
        "CLEAN = ROOT / 'data_clean'\n"
        "OUT = ROOT / 'outputs'\n\n"
        "# Load pre-cleaned parquet (18 MB, included in repo) or full SQLite DB if present locally\n"
        "orders = pd.read_parquet(CLEAN / 'orders_delivered_clean.parquet')\n"
        "store_nights = pd.read_csv(CLEAN / 'store_nights.csv')\n"
        "customers = pd.read_csv(RAW / 'customers.csv', dtype=str)\n"
        "exp = pd.read_csv(RAW / 'experiment_assignment.csv', dtype=str)\n"
        "print(f'Clean delivered orders (16 weeks): {len(orders):,}')\n"
        "print(f'Post-launch delivered orders (W9-W16): {(orders.is_post_launch == 1).sum():,}')\n"
        "print(f'Post-launch night orders (00-04 IST): {((orders.is_post_launch == 1) & (orders.is_night == 1)).sum():,}')"
    ),
    md_cell(
        "## 1. Data Quality Summary (M1)\n"
        "See `scripts/00_audit_raw.py` through `scripts/03_build_db_and_analyze.py` for the full raw cleaning pipeline from `orders.csv` (`340,249` raw rows → `316,981` clean delivered orders)."
    ),
    code_cell(
        "with open(OUT / 'dq_summary.json') as f:\n"
        "    dq = json.load(f)\n"
        "pd.DataFrame([\n"
        "    ('Raw rows', dq['raw_rows'], 'orders.csv across 16 weeks'),\n"
        "    ('Duplicates removed (order_id)', dq['duplicate_order_id_rows_removed_total'], '1,133 exact + 2,569 cross-format (city/UTC-IST)'),\n"
        "    ('Test orders removed (post-dedup)', dq['test_rows_removed_after_dedup'], 'is_test=True / C_TEST_QA, all GMV=₹1'),\n"
        "    ('UTC timestamps converted to IST', dq['utc_raw_rows'], '30.04% from legacy_pos; flips 8,769 night->day & 6,715 day->night if unfixed'),\n"
        "    ('City spelling variants normalized', dq['city_variant_raw_rows_fixed'], '13 raw strings -> 4 canonical cities'),\n"
        "    ('Refund rows linked (-R suffix)', dq['refund_rows_clean'], '100% matched to parent delivered order (+6h lag trap)'),\n"
        "    ('Clean delivered orders (16w)', dq['delivered_orders_clean_16w'], 'Excl. cancelled (8,661) & joined refunds'),\n"
        "], columns=['Step / Issue', 'Count', 'Notes'])"
    ),
    md_cell(
        "## 2. The 12 Business Questions — Verified SQL Queries (M3)\n"
        "All 12 queries live in `sql/zippto_12_questions.sql` and execute against `zippto.db` (or in-memory SQLite for Q1–Q9 & Q12)."
    ),
    code_cell(
        "with open(OUT / 'sql_answers.json') as f:\n"
        "    sql_ans = json.load(f)\n\n"
        "db_path = CLEAN / 'zippto.db'\n"
        "use_full_db = db_path.exists()\n"
        "conn = sqlite3.connect(str(db_path)) if use_full_db else sqlite3.connect(':memory:')\n"
        "if not use_full_db:\n"
        "    orders.to_sql('orders_delivered', conn, index=False)\n"
        "    store_nights.to_sql('store_nights', conn, index=False)\n"
        "    exp.to_sql('experiment_assignment', conn, index=False)\n\n"
        "for qid in [f'Q{i}' for i in range(1, 13)]:\n"
        "    print(f'=== {qid} ===')\n"
        "    if qid in ('Q10', 'Q11') and not use_full_db:\n"
        "        display(pd.DataFrame(sql_ans['results'][qid]))\n"
        "    else:\n"
        "        display(pd.read_sql_query(sql_ans['queries'][qid], conn))\n"
        "conn.close()"
    ),
    md_cell("## 3. Unit Economics by Hour Band & City (M2)"),
    code_cell(
        "display(pd.read_csv(OUT / 'ue_hour_band.csv'))\n"
        "display(pd.read_csv(OUT / 'breakeven.csv'))\n"
        "display(pd.read_csv(OUT / 'scenarios_pnl.csv'))"
    ),
    md_cell("## 4. Free-Delivery Experiment & Novelty Decay (M4)"),
    code_cell(
        "print('ITT Results (42,000 assigned users, 8 weeks pooled):')\n"
        "display(pd.read_csv(OUT / 'exp_itt_table.csv')[['label', 'treat_mean', 'ctrl_mean', 'diff', 'ci95_lo', 'ci95_hi', 'lift_pct', 'p_value']])\n\n"
        "print('Week-by-week Novelty Decay (LW1 -> LW8):')\n"
        "display(pd.read_csv(OUT / 'exp_weekly.csv')[['launch_week', 'week_start', 'orders_treat', 'orders_ctrl', 'lift_pct', 'lift_ci_lo', 'lift_ci_hi', 'p_value']])"
    ),
    md_cell("## 5. Bonus: Daytime Halo & 4-Week Night Demand Forecast"),
    code_cell(
        "with open(OUT / 'experiment_and_bonus.json') as f:\n"
        "    eb = json.load(f)\n"
        "print('Bonus 1 — Daytime Halo:', json.dumps(eb['halo_bonus1'], indent=2))\n"
        "print('Bonus 2 — Forecast Metrics:', json.dumps(eb['forecast_bonus2'], indent=2))\n"
        "display(pd.read_csv(OUT / 'forecast_city_summary.csv'))"
    ),
]

nb = {
    "cells": cells,
    "metadata": {
        "kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
        "language_info": {"name": "python", "version": "3.13"},
    },
    "nbformat": 4,
    "nbformat_minor": 5,
}
nb_path = NB_DIR / "zippto_night_owl_analysis.ipynb"
nb_path.write_text(json.dumps(nb, indent=2), encoding="utf-8")
print(f"Wrote {nb_path} ({nb_path.stat().st_size:,} bytes)")
