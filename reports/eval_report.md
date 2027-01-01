# Spend It Right — Model & Portfolio Evaluation Report

- **Data Mode:** `real` | **Source:** `YouTube Data API v3`
- **Date Window:** `2018-03-02` to `2026-12-31` (110 creators, 20149 posts)
- **Cutoff Date ("Today" for planning):** `2026-10-26T15:23:15Z`
- **YouTube Co-Views Shift Flag (`>= 2026-11-16`):** `3016` posts flagged `post_coview_change=true`.
- **Past-Only Feature Leakage Check:** `PASSED`
- **Static Snapshot Caveat:** subscriber_count_snapshot is a point-in-time snapshot from data collection, NOT a historical time series. It is excluded from the primary ML model to avoid temporal leakage and used only as a naive benchmark for the 'Most-Followed' baseline.

## 1. Temporal Split
- Train (`<= 2026-08-08T12:00:17Z`): **11,383** posts
- Conformal Calibration (`<= 2026-10-26T15:23:15Z`): **4,259** posts
- Held-Out Evaluation (`> 2026-10-26T15:23:15Z`): **4,287** posts

## 2. Held-Out Accuracy vs. Baselines
| Model | MAE (views) | Safe MAPE (%) | WAPE (%) | Spearman ρ |
|---|---:|---:|---:|---:|
| Influencer Intel (Quantile + CQR · all 4,287) | 2,43,726 | 135.72% | 68.29% | 0.838 |
| Creator Rolling Avg (Recent 5 · all 4,287) | 2,46,511 | 138.92% | 69.07% | 0.830 |
| Influencer Intel (same n=40 sample) | 1,83,741 | 106.28% | 49.21% | 0.827 |
| LLM Zero-Shot (n=40) | 2,22,988 | 105.74% | 59.72% | 0.829 |

## 3. Confidence Calibration (Target: 80% Coverage)
- **Overall Held-Out Empirical Coverage:** **71.5%** (mean width: 9,13,663 views, conformal `q_hat=0.0980`)
- **Sparse History Slice (`<9` niche posts or `<18` total):** 73.9% (n=23)
- **Experienced Creators Slice:** 71.5% (n=4,264)

## 4. Portfolio Backtest vs. Most-Followed Baseline
| Budget | Optimizer Views | Most-Followed Views | Views Lift | Optimizer Eng | Most-Followed Eng | Eng Lift |
|---|---:|---:|---:|---:|---:|---:|
| ₹10,00,000 | 31,45,422 | 25,94,701 | +21.2% | 87,452 | 44,675 | +95.8% |
| ₹6,00,000 | 16,34,330 | 12,54,431 | +30.3% | 44,027 | 24,597 | +79.0% |

## Honest Failure Cases & Limitations
- `Creator_087` (tech_gadgets): Realized 9,21,08,468 views vs 80% band [22,29,763–3,26,54,534] (above upper bound (viral outlier)).
- `Creator_087` (tech_gadgets): Realized 3,81,09,076 views vs 80% band [12,63,786–3,24,46,742] (above upper bound (viral outlier)).
- `Creator_087` (tech_gadgets): Realized 2,86,84,119 views vs 80% band [6,74,787–2,62,49,432] (above upper bound (viral outlier)).
- `Creator_098` (tech_gadgets): Realized 2,79,14,555 views vs 80% band [28,27,400–1,61,14,785] (above upper bound (viral outlier)).
- **Simulated Fees Notice:** All INR campaign fees (`simulated_fee_per_post_inr`) are deterministic estimates derived from pre-cutoff median views × niche CPM tier (`is_simulated_price: true`), not contracted creator quotes.