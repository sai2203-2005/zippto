# MEMORANDUM

**To:** Chief Financial Officer, Zippto  
**From:** Data Analytics Team  
**Date:** December 22, 2026  
**Subject:** Zippto Night Owl — Keep Night Delivery, End Free Delivery, Consolidate 4 Low-Density Dark Stores (+₹50.6L/yr Swing)

---

### Decision: **Restructure — Do NOT Shut Down Night Owl**

Night orders currently **lose money**: **-₹21.52 per delivered order** (**-₹6.32 Lakh** over Weeks 9–16, or **-₹41.0L annualized**). However, shutting down midnight–4 AM delivery would be the wrong call. **Ending the free-delivery waiver immediately and consolidating Gurugram and Hyderabad from 4 → 2 night-enabled dark stores (16 → 12 total)** flips Night Owl from a **-₹41.0L/yr loss to a +₹9.6L/yr profit** (still **+₹5.7L/yr** even under a conservative -10% demand drop from wider delivery radii) — a **+₹46.7L to +₹50.6L/yr turnaround** while preserving a category that **85.7%** of night customers already repeat.

---

### Three Pieces of Evidence

1. **Free delivery burned cash for a temporary novelty spike that has already hit 0%.**
    Across 42,000 randomized users (SRM `p = 0.339`, covariate-adjusted check matches unadjusted), free delivery produced a **+14.85%** pooled lift in night orders/user (`p = 1.66 × 10⁻¹⁰`). *Look beneath the average:* weekly lift collapsed linearly at **-4.26 pp/week** (`R² = 0.814`, `p = 0.0022`) — from **+36.6% in Launch Week 1** to **-0.03% in Week 8 (`p = 0.994`, indistinguishable from zero)**. Even *with* the early surge, waiving the ₹25 fee gave away **₹3.94L** in fees to buy 2,038 incremental orders, destroying **-₹2.63L in variable contribution margin** (`-₹12.48/user`, `p = 5.5 × 10⁻⁴⁸`). Control orders (₹25 fee) stayed flat-to-rising (`+0.20/day`, `p = 0.135`).

2. **Night unit economics are a store-density problem, not a demand or variable-cost problem.**
    Every night order generates **positive variable contribution margin before fixed store cost**: **+₹48.71/order blended**, and **+₹61.99/order** at full ₹25 fee (even after the ₹58 rider cost and ₹7 packaging). Losses come from spreading **₹2,300/store-night** across too few orders in two cities:
    - Bengaluru (**45.0 ord/store-night**) and Mumbai (**40.1**) are near breakeven *even with 50% free delivery* (`-₹1.77` and `-₹9.41/ord`). At full ₹25 fee (breakeven **37.1**), **Bengaluru is profitable (+₹7.64/ord, +₹72.6k/8wk)** and Mumbai is within 0.6 ord/store-night (`-₹1.11/ord`).
    - Gurugram (**23.4**, `-₹50.65`) and Hyderabad (**22.6**, `-₹52.14`) drive **83.8% of night losses (`-₹5.29L` of `-₹6.32L`)**. Consolidating each 4 → 2 stores doubles utilization (~43 ord/store-night) and flips both profitable (`+₹35.1k` & `+₹48.3k/8wk` at 0% drop; `+₹5.8k` & `+₹17.7k` at -10% drop).

3. **Growth's "daytime habit" thesis is not supported by the data — Night Owl must stand on its own P&L.**
    Observational DiD comparing night buyers vs non-night buyers shows **-0.053 day orders/user** (`p = 0.089`). More decisively, the randomized free-delivery experiment produced no significant daytime spillover: **+0.033 day orders/user (+0.95%, 95% CI [-0.026, +0.091], `p = 0.275`)**. We should *not* justify ongoing night losses with an unproven daytime halo.

---

### Strategic Scenarios Summary (8-Week Actuals & Annualized)

| Option | Night Stores | 8-Wk CM (₹) | Annualized CM (₹) | Swing vs Status Quo |
| :--- | :---: | :---: | :---: | :---: |
| A. Status Quo (50% free delivery) | 16 | -6.32L | -41.0L | — |
| B. End Free Delivery Only (₹25 fee) | 16 | -3.68L | -23.9L | +17.1L/yr |
| **C. ₹25 Fee + Consolidate GUR/HYD 4→2 (0% drop)** ★ | **12** | **+1.47L** | **+9.6L** | **+50.6L/yr** |
| **C'. Same Consolidation (-10% demand drop)** | **12** | **+0.87L** | **+5.7L** | **+46.7L/yr** |
| D. ₹25 Fee + Bengaluru & Mumbai Only | 8 | +0.64L | +4.1L | +45.2L/yr |
| E. Shut Down Night Delivery Entirely | 0 | 0.00 | 0.00 | +41.0L/yr |

---

### Key Risks & 30-Day Mitigation Plan

| Risk | Evidence / Impact | Mitigation & Guardrail |
| :--- | :--- | :--- |
| **SLA erosion & demand loss from 4→2 consolidation** | Wider delivery radii in GUR/HYD could raise delivery time >15 min and cause >10% order drop | Pilot in 1 city first (Hyderabad, -₹52.14/ord) for 2 weeks; track on-time % (baseline 80.1%) and order retention. Fallback: Option D (pause GUR/HYD) |
| **Night refund rate 1.5× higher than day** | **2.72% of GMV** (4.62% of orders) vs day **1.81%** (2.99%) — *not* correlated with late delivery | Audit dark-store night picking/packing QA; halving the gap recovers ~₹0.6L GMV / 8 wk |
| **Fee-reinstatement churn risk** | Free-delivery arm had ₹0 fee for 8 weeks; sudden ₹25 fee could dip frequency | Reintroduce ₹25 fee with a **₹600+ basket waiver** (orders ≥₹600 generate **+₹107.35 var CM** even at ₹0 fee!) |
| **Unmeasured 3–4 AM drag** | Hour 3 represents only **10.1%** of night volume (vs 41.9% in Hour 0) | Evaluate 00:00–02:00 IST closing test in Q1 if rider/store shifts can be prorated |

**Immediate Actions (Next 30 Days):** (1) Sunset free delivery on Dec 29; test ₹25 fee / free over ₹600. (2) Consolidate Hyderabad 4 → 2 night stores as a 2-week pilot, then Gurugram. (3) Fix late-night picking QA to bring refunds toward the 1.81% day benchmark. (4) Keep full-cost tracking (IST timestamps, parent-linked refunds, normalized `order_id` dedup) in weekly CFO reporting.
