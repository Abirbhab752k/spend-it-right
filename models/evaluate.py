"""Run all 4 mandatory validation checks and generate eval_summary.json, eval_report.md, and charts."""

from __future__ import annotations

import argparse
import json
import os
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import joblib
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from dotenv import load_dotenv
from scipy.stats import spearmanr

from agents.campaign_auditor import CampaignAuditorAgent
from agents.conflict_resolver import resolve_agent_conflicts
from agents.influencer_intel import InfluencerIntelAgent
from agents.optimizer import EvaluatedCreator, format_inr, optimize_campaign_plan
from agents.trend_scout import TrendScoutAgent
from data_pipeline.schema import ARTIFACTS_DIR, CHARTS_DIR, PROCESSED_DIR, REPORTS_DIR, ensure_data_dirs, format_in
from models.features import FEATURE_COLUMNS, build_historical_feature_frame
from models.train_intel import enforce_monotonic_quantiles, log_lift_to_views


def safe_mape(y_true: np.ndarray, y_pred: np.ndarray, floor: float = 1000.0) -> float:
    denom = np.maximum(np.abs(y_true), floor)
    return float(np.mean(np.abs(y_true - y_pred) / denom) * 100.0)


def wape(y_true: np.ndarray, y_pred: np.ndarray) -> float:
    return float(np.sum(np.abs(y_true - y_pred)) / max(np.sum(np.abs(y_true)), 1.0) * 100.0)


def compute_metrics(y_true: np.ndarray, y_pred: np.ndarray) -> dict[str, float]:
    mae = float(np.mean(np.abs(y_true - y_pred)))
    smape = safe_mape(y_true, y_pred)
    w_err = wape(y_true, y_pred)
    rho, p_val = spearmanr(y_true, y_pred)
    rho_clean = 0.0 if np.isnan(rho) else float(rho)
    return {
        "mae": round(mae, 1),
        "safe_mape_pct": round(smape, 2),
        "wape_pct": round(w_err, 2),
        "spearman_r": round(rho_clean, 4),
        "spearman_p": round(0.0 if np.isnan(p_val) else float(p_val), 6),
    }


def _run_llm_zero_shot_baseline(test_df: pd.DataFrame, max_samples: int) -> dict[str, Any]:
    """Run optional zero-shot LLM view prediction baseline on capped test sample."""
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key or api_key == "your_gemini_api_key_here":
        return {
            "status": "skipped_no_api_key",
            "reason": "GEMINI_API_KEY is not set; skipped live zero-shot LLM baseline.",
            "n_samples": 0,
            "metrics": None,
        }

    try:
        from google import genai
        from google.genai import types
        from pydantic import BaseModel

        class ZeroShotPrediction(BaseModel):
            predicted_views: int

        model_name = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip() or "gemini-3.5-flash-lite"
        client = genai.Client(api_key=api_key)
        step = max(1, len(test_df) // max(max_samples, 1))
        sample_df = test_df.iloc[::step].head(max_samples).copy()
        preds = []
        actuals = []
        for idx_sample, (_, row) in enumerate(sample_df.iterrows()):
            prompt = (
                f"Predict views for an upcoming {row['niche']} {row['format']} post by {row['creator_id']}. "
                f"Past-only stats before publish time: prior_posts={int(row['creator_prior_post_count'])}, "
                f"prior_median_views={int(row['creator_prior_median_views'])}, "
                f"recent5_median_views={int(np.expm1(row['creator_recent5_log_median_views']))}, "
                f"prior_eng_rate={row['creator_prior_median_eng_rate']:.3f}, "
                f"topic_momentum={row['topic_momentum_score']:.2f}. "
                f"Return JSON with integer predicted_views."
            )
            if idx_sample > 0:
                time.sleep(4.3)
            resp = None
            for attempt in range(4):
                try:
                    resp = client.models.generate_content(
                        model=model_name,
                        contents=prompt,
                        config=types.GenerateContentConfig(
                            response_mime_type="application/json",
                            response_schema=ZeroShotPrediction,
                        ),
                    )
                    break
                except Exception as call_exc:  # noqa: BLE001
                    msg = str(call_exc)
                    is_retryable = (
                        ("429" in msg and "PerDay" not in msg)
                        or "503" in msg
                        or "UNAVAILABLE" in msg
                        or "500" in msg
                    )
                    if is_retryable and attempt < 3:
                        m_delay = re.search(r"retry in (\d+(?:\.\d+)?)s", msg, re.IGNORECASE)
                        backoff = [8.0, 18.0, 35.0][attempt]
                        wait_s = float(m_delay.group(1)) + 2.0 if m_delay else backoff
                        time.sleep(min(wait_s, 65.0))
                        continue
                    raise
            parsed = json.loads(resp.text)
            preds.append(float(parsed["predicted_views"]))
            actuals.append(float(row["views"]))
            if (idx_sample + 1) % 10 == 0:
                print(f"[LLM baseline] completed {idx_sample + 1}/{len(sample_df)}", flush=True)

        y_t = np.asarray(actuals, dtype=float)
        y_p = np.asarray(preds, dtype=float)
        return {
            "status": "completed",
            "model": model_name,
            "n_samples": len(sample_df),
            "metrics": compute_metrics(y_t, y_p),
            "intel_on_same_sample": compute_metrics(
                y_t, sample_df["intel_pred_median"].to_numpy(dtype=float)
            ),
        }
    except Exception as exc:  # noqa: BLE001
        return {
            "status": "skipped_error",
            "reason": f"LLM baseline skipped due to runtime error: {type(exc).__name__}: {exc}",
            "n_samples": 0,
            "metrics": None,
        }


def _optional_lightgbm_benchmark(
    train_df: pd.DataFrame, val_df: pd.DataFrame, test_df: pd.DataFrame
) -> dict[str, Any]:
    """Optionally benchmark LightGBM quantile model inside evaluate.py ONLY if installed."""
    try:
        import lightgbm as lgb  # type: ignore
    except ImportError:
        return {"status": "not_installed"}

    try:
        from sklearn.compose import ColumnTransformer
        from sklearn.preprocessing import OrdinalEncoder
        from models.features import CATEGORICAL_FEATURES, NUMERIC_FEATURES

        pre = ColumnTransformer(
            [
                ("num", "passthrough", NUMERIC_FEATURES),
                ("cat", OrdinalEncoder(handle_unknown="use_encoded_value", unknown_value=-1), CATEGORICAL_FEATURES),
            ]
        )
        X_tr = pre.fit_transform(train_df[FEATURE_COLUMNS])
        X_val = pre.transform(val_df[FEATURE_COLUMNS])
        X_te = pre.transform(test_df[FEATURE_COLUMNS])
        y_tr = train_df["target_log_lift"].to_numpy(dtype=float)

        reg = lgb.LGBMRegressor(objective="quantile", alpha=0.5, random_state=42, verbose=-1)
        reg.fit(X_tr, y_tr)
        pred_log = reg.predict(X_te)
        pred_views = log_lift_to_views(pred_log, test_df["creator_prior_median_views"].to_numpy(dtype=float))
        return {
            "status": "completed",
            "metrics": compute_metrics(test_df["views"].to_numpy(dtype=float), pred_views),
        }
    except Exception as exc:  # noqa: BLE001
        return {"status": "error", "reason": str(exc)}


def _simulate_most_followed_portfolio(
    creators_df: pd.DataFrame,
    budget_inr: int,
    max_posts: int = 3,
) -> list[dict[str, Any]]:
    """Naive baseline: allocate budget greedily to creators with highest subscriber_count_snapshot."""
    ordered = creators_df.sort_values("subscriber_count_snapshot", ascending=False).reset_index(drop=True)
    max_per_creator = int(np.floor(0.35 * budget_inr))
    allocations = []
    spent = 0
    for _, row in ordered.iterrows():
        fee = int(row["simulated_fee_per_post_inr"])
        if fee > max_per_creator or fee > (budget_inr - spent):
            continue
        k = min(max_posts, max_per_creator // fee, (budget_inr - spent) // fee)
        if k >= 1:
            cost = k * fee
            allocations.append(
                {
                    "creator_id": str(row["creator_id"]),
                    "posts": int(k),
                    "fee_per_post_inr": fee,
                    "total_cost_inr": int(cost),
                    "subscriber_count_snapshot": int(row["subscriber_count_snapshot"]),
                    "primary_niche": str(row["primary_niche"]),
                }
            )
            spent += cost
    return allocations


def _realize_post_cutoff_outcomes(
    allocations: list[dict[str, Any]],
    post_cutoff_df: pd.DataFrame,
) -> dict[str, Any]:
    """Compute actual realized views & engagement from held-out post-cutoff uploads."""
    total_views = 0.0
    total_eng = 0.0
    total_cost = 0
    breakdown = []

    for item in allocations:
        cid = item["creator_id"]
        k = int(item["posts"])
        cost = int(item["total_cost_inr"])
        total_cost += cost
        c_post = post_cutoff_df[post_cutoff_df["creator_id"] == cid].sort_values("published_at")
        if c_post.empty:
            realized_v = 0.0
            realized_e = 0.0
        elif len(c_post) >= k:
            sliced = c_post.head(k)
            realized_v = float(sliced["views"].sum())
            realized_e = float((sliced["likes"] + sliced["comments"]).sum())
        else:
            # Scale mean per-post outcome when fewer than k uploads occurred after cutoff
            mean_v = float(c_post["views"].mean())
            mean_e = float((c_post["likes"] + c_post["comments"]).mean())
            realized_v = mean_v * k
            realized_e = mean_e * k

        total_views += realized_v
        total_eng += realized_e
        breakdown.append(
            {
                "creator_id": cid,
                "posts": k,
                "total_cost_inr": cost,
                "realized_views": int(round(realized_v)),
                "realized_engagement": int(round(realized_e)),
                "n_heldout_uploads_available": int(len(c_post)),
            }
        )

    return {
        "total_cost_inr": int(total_cost),
        "realized_views": int(round(total_views)),
        "realized_engagement": int(round(total_eng)),
        "creators_selected": len(allocations),
        "total_posts": sum(int(a["posts"]) for a in allocations),
        "breakdown": breakdown,
    }


def _run_portfolio_backtest(
    posts_df: pd.DataFrame,
    creators_df: pd.DataFrame,
    cutoff_date: str,
    budgets: list[int],
) -> dict[str, Any]:
    """Compare Spend It Right optimizer picks vs Most-Followed baseline on held-out post-cutoff data."""
    post_df = posts_df.copy()
    post_df["published_at"] = pd.to_datetime(post_df["published_at"], utc=True)
    cutoff_ts = pd.to_datetime(cutoff_date, utc=True)
    post_cutoff_df = post_df[post_df["published_at"] > cutoff_ts].copy()

    trend_agent = TrendScoutAgent(posts_df, cutoff_date)
    intel_agent = InfluencerIntelAgent()
    auditor_agent = CampaignAuditorAgent(posts_df, cutoff_date)

    # Representative launch campaign: Sunscreen for college students
    product = "Sunscreen"
    target_audience = "college students"
    inferred_topics = ["skincare_beauty", "college_lifestyle", "sunscreen", "spf"]
    avoid_topics = ["skin whitening", "bleach", "gambling", "betting"]

    raw_intel = {}
    raw_trend = {}
    raw_audit = {}
    for _, crow in creators_df.iterrows():
        cid = str(crow["creator_id"])
        niche = str(crow["primary_niche"])
        fmt = str(crow["primary_format"])
        raw_intel[cid] = intel_agent.predict_creator(posts_df, cid, niche, fmt, cutoff_date=cutoff_date)
        raw_trend[cid] = trend_agent.assess_creator_trend(cid, niche)
        raw_audit[cid] = auditor_agent.audit_creator(cid, product, target_audience, inferred_topics, avoid_topics)

    pool_median_views = float(np.median([p.pred_median_views for p in raw_intel.values()]))

    candidates: list[EvaluatedCreator] = []
    for _, crow in creators_df.iterrows():
        cid = str(crow["creator_id"])
        conflict = resolve_agent_conflicts(
            intel=raw_intel[cid],
            trend=raw_trend[cid],
            audit=raw_audit[cid],
            pool_median_views=pool_median_views,
            risk_mode="balanced",
        )
        candidates.append(
            EvaluatedCreator(
                creator_id=cid,
                primary_niche=str(crow["primary_niche"]),
                primary_format=str(crow["primary_format"]),
                simulated_fee_per_post_inr=int(crow["simulated_fee_per_post_inr"]),
                subscriber_count_snapshot=int(crow["subscriber_count_snapshot"]),
                intel=raw_intel[cid],
                trend=raw_trend[cid],
                audit=raw_audit[cid],
                conflict=conflict,
            )
        )

    results = {}
    for b in budgets:
        opt_plan = optimize_campaign_plan(candidates=candidates, budget_inr=b, objective="balanced", risk_mode="balanced")
        opt_allocs = [
            {
                "creator_id": s["creator_id"],
                "posts": s["posts"],
                "total_cost_inr": s["total_cost_inr"],
            }
            for s in opt_plan["selected_creators"]
        ]
        opt_realized = _realize_post_cutoff_outcomes(opt_allocs, post_cutoff_df)

        mf_allocs = _simulate_most_followed_portfolio(creators_df, budget_inr=b)
        mf_realized = _realize_post_cutoff_outcomes(mf_allocs, post_cutoff_df)

        views_lift_pct = round(
            (opt_realized["realized_views"] / max(mf_realized["realized_views"], 1) - 1.0) * 100.0, 1
        )
        eng_lift_pct = round(
            (opt_realized["realized_engagement"] / max(mf_realized["realized_engagement"], 1) - 1.0) * 100.0, 1
        )

        results[str(b)] = {
            "budget_inr": b,
            "budget_formatted": format_inr(b),
            "optimizer": {
                "allocated_inr": opt_plan["total_allocated_inr"],
                "predicted_views_range": [
                    opt_plan["total_pred_views_low"],
                    opt_plan["total_pred_views_median"],
                    opt_plan["total_pred_views_high"],
                ],
                "realized_views": opt_realized["realized_views"],
                "realized_engagement": opt_realized["realized_engagement"],
                "creators_selected": opt_realized["creators_selected"],
                "total_posts": opt_realized["total_posts"],
                "breakdown": opt_realized["breakdown"],
            },
            "most_followed_baseline": {
                "allocated_inr": mf_realized["total_cost_inr"],
                "realized_views": mf_realized["realized_views"],
                "realized_engagement": mf_realized["realized_engagement"],
                "creators_selected": mf_realized["creators_selected"],
                "total_posts": mf_realized["total_posts"],
                "breakdown": mf_realized["breakdown"],
            },
            "views_lift_vs_most_followed_pct": views_lift_pct,
            "engagement_lift_vs_most_followed_pct": eng_lift_pct,
        }
    return results


def _generate_charts(
    summary: dict[str, Any],
    test_df: pd.DataFrame,
    trend_summary: list[dict[str, Any]],
    charts_dir: Path,
) -> list[str]:
    """Generate clean, non-cluttered matplotlib PNG charts for evaluation & Evidence drawer."""
    charts_dir.mkdir(parents=True, exist_ok=True)
    plt.rcParams.update(
        {
            "figure.facecolor": "#FAF9F6",
            "axes.facecolor": "#FFFFFF",
            "axes.edgecolor": "#E7E5E4",
            "axes.grid": True,
            "grid.color": "#F5F5F4",
            "font.size": 10,
            "text.color": "#1C1917",
        }
    )

    generated = []

    # 1. Model vs Baselines WAPE & Spearman
    fig, axes = plt.subplots(1, 2, figsize=(10.5, 4.2))
    labels = ["Influencer Intel\n(Quantile + CQR)", "Creator Rolling\nAvg (Recent 5)"]
    wapes = [
        summary["baselines"]["influencer_intel"]["wape_pct"],
        summary["baselines"]["rolling_average"]["wape_pct"],
    ]
    rhos = [
        summary["baselines"]["influencer_intel"]["spearman_r"],
        summary["baselines"]["rolling_average"]["spearman_r"],
    ]
    colors = ["#4338CA", "#A8A29E"]

    lgb_info = summary["baselines"].get("lightgbm_optional", {})
    if lgb_info.get("status") == "completed" and lgb_info.get("metrics"):
        labels.append("LightGBM\n(Optional)")
        wapes.append(lgb_info["metrics"]["wape_pct"])
        rhos.append(lgb_info["metrics"]["spearman_r"])
        colors.append("#047857")

    axes[0].bar(labels, wapes, color=colors, width=0.52)
    axes[0].set_title("Held-Out WAPE % (Lower is Better)", fontweight="bold")
    axes[0].set_ylabel("WAPE (%)")
    for idx, val in enumerate(wapes):
        axes[0].text(idx, val + 0.6, f"{val:.1f}%", ha="center", fontweight="bold")

    axes[1].bar(labels, rhos, color=colors, width=0.52)
    axes[1].set_title("Spearman Rank Correlation (Higher is Better)", fontweight="bold")
    axes[1].set_ylabel("Spearman ρ")
    axes[1].set_ylim(0, 1.05)
    for idx, val in enumerate(rhos):
        axes[1].text(idx, val + 0.025, f"{val:.3f}", ha="center", fontweight="bold")

    fig.suptitle("Check 2: Influencer Intel vs. Baselines (Held-Out Post-Cutoff)", fontsize=12, fontweight="bold")
    fig.tight_layout()
    p1 = charts_dir / "model_comparison.png"
    fig.savefig(p1, dpi=150)
    plt.close(fig)
    generated.append(p1.name)

    # 2. Calibration Coverage + Prediction Band Ribbon
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.3))
    cal = summary["calibration"]
    cov_labels = ["All Held-Out", "Sparse History", "Experienced"]
    cov_vals = [
        cal["empirical_coverage_pct"],
        cal["slices"]["sparse_history"]["empirical_coverage_pct"],
        cal["slices"]["experienced"]["empirical_coverage_pct"],
    ]
    bars = axes[0].bar(cov_labels, cov_vals, color=["#4338CA", "#D97706", "#047857"], width=0.5)
    axes[0].axhline(80.0, color="#1C1917", linestyle="--", linewidth=1.2, label="Target 80%")
    axes[0].set_ylim(0, 105)
    axes[0].set_ylabel("Empirical Coverage (%)")
    axes[0].set_title("80% Prediction Interval Coverage", fontweight="bold")
    axes[0].legend(loc="lower right")
    for b, val in zip(bars, cov_vals):
        axes[0].text(b.get_x() + b.get_width() / 2, val + 2.0, f"{val:.1f}%", ha="center", fontweight="bold")

    sample = test_df.sort_values("intel_pred_median").head(45).reset_index(drop=True)
    x_idx = np.arange(len(sample))
    axes[1].fill_between(
        x_idx,
        sample["intel_pred_low"] / 1000.0,
        sample["intel_pred_high"] / 1000.0,
        color="#C7D2FE",
        alpha=0.65,
        label="Calibrated 80% Band",
    )
    axes[1].plot(x_idx, sample["intel_pred_median"] / 1000.0, color="#4338CA", linewidth=1.6, label="Predicted Median")
    axes[1].scatter(x_idx, sample["views"] / 1000.0, color="#1C1917", s=16, zorder=4, label="Actual Held-Out Views")
    axes[1].set_title("Sample Held-Out Forecasts vs. Actuals (in K views)", fontweight="bold")
    axes[1].set_xlabel("Sorted Held-Out Posts")
    axes[1].set_ylabel("Views (Thousands)")
    axes[1].legend(loc="upper left", fontsize=8)

    fig.suptitle("Check 3: Split Conformal Calibration Reliability", fontsize=12, fontweight="bold")
    fig.tight_layout()
    p2 = charts_dir / "calibration_coverage.png"
    fig.savefig(p2, dpi=150)
    plt.close(fig)
    generated.append(p2.name)

    # 3. Portfolio Backtest Comparison (₹10L & ₹6L)
    fig, axes = plt.subplots(1, 2, figsize=(10.5, 4.2))
    bt = summary["portfolio_backtest"]
    b_keys = sorted(bt.keys(), key=lambda x: int(x), reverse=True)
    b_labels = [bt[k]["budget_formatted"] for k in b_keys]
    x = np.arange(len(b_keys))
    w = 0.34

    opt_v = [bt[k]["optimizer"]["realized_views"] / 1e6 for k in b_keys]
    mf_v = [bt[k]["most_followed_baseline"]["realized_views"] / 1e6 for k in b_keys]
    axes[0].bar(x - w / 2, opt_v, width=w, color="#4338CA", label="Spend It Right Optimizer")
    axes[0].bar(x + w / 2, mf_v, width=w, color="#A8A29E", label="Most-Followed Baseline")
    axes[0].set_xticks(x)
    axes[0].set_xticklabels(b_labels)
    axes[0].set_ylabel("Realized Held-Out Views (M)")
    axes[0].set_title("Realized Held-Out Views", fontweight="bold")
    axes[0].legend(fontsize=8)
    for idx in range(len(x)):
        axes[0].text(x[idx] - w / 2, opt_v[idx] + 0.04, f"{opt_v[idx]:.2f}M", ha="center", fontsize=9, fontweight="bold")
        axes[0].text(x[idx] + w / 2, mf_v[idx] + 0.04, f"{mf_v[idx]:.2f}M", ha="center", fontsize=9)

    opt_e = [bt[k]["optimizer"]["realized_engagement"] / 1e3 for k in b_keys]
    mf_e = [bt[k]["most_followed_baseline"]["realized_engagement"] / 1e3 for k in b_keys]
    axes[1].bar(x - w / 2, opt_e, width=w, color="#047857", label="Spend It Right Optimizer")
    axes[1].bar(x + w / 2, mf_e, width=w, color="#A8A29E", label="Most-Followed Baseline")
    axes[1].set_xticks(x)
    axes[1].set_xticklabels(b_labels)
    axes[1].set_ylabel("Realized Held-Out Engagement (K)")
    axes[1].set_title("Realized Held-Out Engagement", fontweight="bold")
    axes[1].legend(fontsize=8)
    for idx in range(len(x)):
        axes[1].text(x[idx] - w / 2, opt_e[idx] + 1.5, f"{opt_e[idx]:.0f}K", ha="center", fontsize=9, fontweight="bold")
        axes[1].text(x[idx] + w / 2, mf_e[idx] + 1.5, f"{mf_e[idx]:.0f}K", ha="center", fontsize=9)

    fig.suptitle("Check 4: Portfolio Backtest on Unseen Post-Cutoff Uploads", fontsize=12, fontweight="bold")
    fig.tight_layout()
    p3 = charts_dir / "backtest_portfolio.png"
    fig.savefig(p3, dpi=150)
    plt.close(fig)
    generated.append(p3.name)

    # 4. Pre-Cutoff Topic Momentum Chart
    fig, ax = plt.subplots(figsize=(9, 3.8))
    t_df = pd.DataFrame(trend_summary).sort_values("forecast_growth_pct")
    bar_colors = [
        "#047857" if lbl == "Rising" else ("#D97706" if lbl == "Cooling" else "#64748B")
        for lbl in t_df["label"]
    ]
    ax.barh(t_df["topic_key"].str.replace("_", " ").str.title(), t_df["forecast_growth_pct"], color=bar_colors)
    ax.axvline(0.0, color="#1C1917", linewidth=0.9)
    ax.set_xlabel("Forecast 4-Week Growth (%)")
    ax.set_title("Trend Scout: Pre-Cutoff Niche Momentum", fontweight="bold")
    fig.tight_layout()
    p4 = charts_dir / "topic_momentum.png"
    fig.savefig(p4, dpi=150)
    plt.close(fig)
    generated.append(p4.name)

    return generated


def evaluate_all(
    posts_path: Path = PROCESSED_DIR / "posts.csv",
    creators_path: Path = PROCESSED_DIR / "creators.csv",
    meta_path: Path = PROCESSED_DIR / "dataset_meta.json",
    bundle_path: Path = ARTIFACTS_DIR / "intel_bundle.joblib",
    intel_meta_path: Path = ARTIFACTS_DIR / "metadata.json",
    reports_dir: Path = REPORTS_DIR,
    llm_baseline_n: int = 40,
) -> dict[str, Any]:
    """Execute all 4 mandatory validation checks and persist summary, markdown report, and charts."""
    load_dotenv()
    ensure_data_dirs()
    reports_dir.mkdir(parents=True, exist_ok=True)
    charts_dir = reports_dir / "charts"

    posts_df = pd.read_csv(posts_path)
    creators_df = pd.read_csv(creators_path)
    dataset_meta = json.loads(meta_path.read_text(encoding="utf-8"))
    intel_meta = json.loads(intel_meta_path.read_text(encoding="utf-8"))
    bundle = joblib.load(bundle_path)

    cutoff_ts = pd.to_datetime(dataset_meta["cutoff_date"], utc=True)
    val_start_ts = pd.to_datetime(dataset_meta["val_start_date"], utc=True)

    feat_df = build_historical_feature_frame(posts_df)
    feat_df["published_at"] = pd.to_datetime(feat_df["published_at"], utc=True)

    # Verify zero future leakage: mutating post-cutoff views must not alter pre-cutoff features
    mutated = posts_df.copy()
    mut_ts = pd.to_datetime(mutated["published_at"], utc=True)
    mutated.loc[mut_ts > cutoff_ts, "views"] = 999_999_999.0
    feat_mut = build_historical_feature_frame(mutated)
    feat_mut["published_at"] = pd.to_datetime(feat_mut["published_at"], utc=True)
    pre_orig = feat_df[feat_df["published_at"] <= cutoff_ts][FEATURE_COLUMNS].reset_index(drop=True)
    pre_mut = feat_mut[feat_mut["published_at"] <= cutoff_ts][FEATURE_COLUMNS].reset_index(drop=True)
    leakage_passed = bool(np.allclose(
        pre_orig.select_dtypes(include=[np.number]).to_numpy(),
        pre_mut.select_dtypes(include=[np.number]).to_numpy(),
        equal_nan=True,
    ))

    train_df = feat_df[(feat_df["published_at"] <= val_start_ts) & (feat_df["creator_prior_post_count"] >= 2)].reset_index(drop=True)
    val_df = feat_df[
        (feat_df["published_at"] > val_start_ts)
        & (feat_df["published_at"] <= cutoff_ts)
        & (feat_df["creator_prior_post_count"] >= 2)
    ].reset_index(drop=True)
    test_df = feat_df[feat_df["published_at"] > cutoff_ts].reset_index(drop=True)

    models = bundle["models"]
    q_hat = float(bundle["conformal_q_hat"])

    X_test = test_df[FEATURE_COLUMNS]
    q10 = np.asarray(models["q10"].predict(X_test), dtype=float)
    q50 = np.asarray(models["q50"].predict(X_test), dtype=float)
    q90 = np.asarray(models["q90"].predict(X_test), dtype=float)
    q10, q50, q90 = enforce_monotonic_quantiles(q10, q50, q90)

    prior_med = test_df["creator_prior_median_views"].to_numpy(dtype=float)
    pred_low = log_lift_to_views(q10 - q_hat, prior_med)
    pred_med = log_lift_to_views(q50, prior_med)
    pred_high = np.maximum(pred_med, log_lift_to_views(q90 + q_hat, prior_med))

    test_df["intel_pred_low"] = pred_low
    test_df["intel_pred_median"] = pred_med
    test_df["intel_pred_high"] = pred_high
    test_df["rolling_avg_pred"] = np.expm1(test_df["creator_recent5_log_median_views"].to_numpy(dtype=float))

    y_true = test_df["views"].to_numpy(dtype=float)

    # Check 2: Model vs Baselines
    intel_metrics = compute_metrics(y_true, pred_med)
    rolling_metrics = compute_metrics(y_true, test_df["rolling_avg_pred"].to_numpy(dtype=float))
    llm_baseline = _run_llm_zero_shot_baseline(test_df, max_samples=llm_baseline_n)
    lgb_baseline = _optional_lightgbm_benchmark(train_df, val_df, test_df)

    # Check 3: Calibration Coverage
    covered = (y_true >= pred_low) & (y_true <= pred_high)
    widths = pred_high - pred_low
    rel_widths = widths / np.maximum(pred_med, 1.0)
    sparse_mask = (test_df["creator_prior_niche_count"] < 9) | (test_df["creator_prior_post_count"] < 18)
    exp_mask = ~sparse_mask

    def _slice_stats(mask: pd.Series) -> dict[str, Any]:
        n_rows = int(mask.sum())
        if n_rows == 0:
            return {"count": 0, "empirical_coverage_pct": 0.0, "mean_width_views": 0}
        return {
            "count": n_rows,
            "empirical_coverage_pct": round(float(np.mean(covered[mask]) * 100.0), 1),
            "mean_width_views": int(round(float(np.mean(widths[mask])))),
            "mean_rel_width": round(float(np.mean(rel_widths[mask])), 2),
        }

    # Check 4: Portfolio Backtests at ₹10L and ₹6L
    backtest = _run_portfolio_backtest(
        posts_df=posts_df,
        creators_df=creators_df,
        cutoff_date=dataset_meta["cutoff_date"],
        budgets=[1_000_000, 600_000],
    )

    # Honest Failure Cases (largest post-cutoff surprises / outside 80% interval)
    test_df["abs_err"] = np.abs(test_df["views"] - test_df["intel_pred_median"])
    test_df["outside_band"] = ~covered
    failures_df = test_df[test_df["outside_band"]].sort_values("abs_err", ascending=False).head(4)
    failure_cases = []
    for _, r in failures_df.iterrows():
        direction = "above upper bound (viral outlier)" if r["views"] > r["intel_pred_high"] else "below lower bound (underperformed)"
        failure_cases.append(
            {
                "post_id": str(r["post_id"]),
                "creator_id": str(r["creator_id"]),
                "niche": str(r["niche"]),
                "actual_views": int(round(r["views"])),
                "predicted_band": [int(round(r["intel_pred_low"])), int(round(r["intel_pred_median"])), int(round(r["intel_pred_high"]))],
                "prior_niche_posts": int(r["creator_prior_niche_count"]),
                "note": f"Realized {format_in(r['views'])} views vs 80% band [{format_in(r['intel_pred_low'])}–{format_in(r['intel_pred_high'])}] ({direction}).",
            }
        )

    trend_agent = TrendScoutAgent(posts_df, dataset_meta["cutoff_date"])
    trend_summary = trend_agent.get_niche_summary()

    summary: dict[str, Any] = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "data_mode": dataset_meta["data_mode"],
        "is_bootstrap": dataset_meta["is_bootstrap"],
        "source": dataset_meta.get("source", "YouTube Data API v3"),
        "fetched_at": dataset_meta.get("fetched_at"),
        "date_span": dataset_meta.get("date_span"),
        "total_creators": dataset_meta.get("total_creators", int(len(creators_df))),
        "total_posts": dataset_meta.get("total_posts", int(len(posts_df))),
        "niche_split": dataset_meta.get("niche_split"),
        "format_split": dataset_meta.get("format_split"),
        "coview_change_date": dataset_meta.get("coview_change_date", "2026-11-16"),
        "post_coview_change_count": dataset_meta.get("post_coview_change_count", 0),
        "coview_note": (
            "Uploads on or after 2026-11-16 are flagged `post_coview_change=true` to account for "
            "YouTube's TV co-view attribution shift."
        ),
        "bootstrap_disclaimer": (
            "BOOTSTRAP FIXTURE DATA: Do not cite these numbers as real public post metrics. "
            "Replace with YouTube API or Kaggle CSV ingestion before submitting metrics."
            if dataset_meta["is_bootstrap"]
            else None
        ),
        "temporal_split": {
            "val_start_date": dataset_meta["val_start_date"],
            "cutoff_date": dataset_meta["cutoff_date"],
            "train_rows": int(len(train_df)),
            "val_rows": int(len(val_df)),
            "test_rows": int(len(test_df)),
            "past_only_leakage_check_passed": leakage_passed,
            "static_snapshot_caveat": intel_meta.get("static_snapshot_caveat", ""),
        },
        "baselines": {
            "influencer_intel": intel_metrics,
            "rolling_average": rolling_metrics,
            "llm_zero_shot": llm_baseline,
            "lightgbm_optional": lgb_baseline,
        },
        "calibration": {
            "target_coverage_pct": 80.0,
            "conformal_q_hat": round(q_hat, 4),
            "empirical_coverage_pct": round(float(np.mean(covered) * 100.0), 1),
            "mean_width_views": int(round(float(np.mean(widths)))),
            "mean_rel_width": round(float(np.mean(rel_widths)), 2),
            "slices": {
                "sparse_history": _slice_stats(sparse_mask),
                "experienced": _slice_stats(exp_mask),
            },
        },
        "portfolio_backtest": backtest,
        "trend_summary": trend_summary,
        "failure_cases": failure_cases,
        "charts": [],
    }

    chart_names = _generate_charts(summary, test_df, trend_summary, charts_dir)
    summary["charts"] = [f"reports/charts/{name}" for name in chart_names]

    summary_path = reports_dir / "eval_summary.json"
    summary_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")

    # Build concise, honest Markdown evaluation report
    lines = ["# Spend It Right — Model & Portfolio Evaluation Report\n"]
    if dataset_meta["is_bootstrap"]:
        lines.append(
            "> **WARNING — BOOTSTRAP FIXTURE (`DATA_MODE=bootstrap`)**: "
            "The metrics below were computed on synthetic fixture posts generated strictly for "
            "end-to-end verification. Do **not** present bootstrap metrics as real-world results. "
            "Load real public posts via `fetch_youtube_data.py` or `ingest_csv.py` before final demos.\n"
        )
    lines.append(f"- **Data Mode:** `{dataset_meta['data_mode']}` | **Source:** `{summary['source']}`")
    if summary.get("date_span"):
        lines.append(f"- **Date Window:** `{summary['date_span']['start']}` to `{summary['date_span']['end']}` ({summary['total_creators']} creators, {summary['total_posts']} posts)")
    lines.append(f"- **Cutoff Date (\"Today\" for planning):** `{dataset_meta['cutoff_date']}`")
    lines.append(
        f"- **YouTube Co-Views Shift Flag (`>= {summary['coview_change_date']}`):** "
        f"`{summary['post_coview_change_count']}` posts flagged `post_coview_change=true`."
    )
    lines.append(f"- **Past-Only Feature Leakage Check:** `{'PASSED' if leakage_passed else 'FAILED'}`")
    lines.append(f"- **Static Snapshot Caveat:** {intel_meta.get('static_snapshot_caveat', '')}\n")

    lines.append("## 1. Temporal Split")
    lines.append(f"- Train (`<= {dataset_meta['val_start_date']}`): **{format_in(len(train_df))}** posts")
    lines.append(f"- Conformal Calibration (`<= {dataset_meta['cutoff_date']}`): **{format_in(len(val_df))}** posts")
    lines.append(f"- Held-Out Evaluation (`> {dataset_meta['cutoff_date']}`): **{format_in(len(test_df))}** posts\n")

    lines.append("## 2. Held-Out Accuracy vs. Baselines")
    lines.append("| Model | MAE (views) | Safe MAPE (%) | WAPE (%) | Spearman ρ |")
    lines.append("|---|---:|---:|---:|---:|")
    lines.append(
        f"| Influencer Intel (Quantile + CQR · all {format_in(len(test_df))}) | {format_in(intel_metrics['mae'])} | {intel_metrics['safe_mape_pct']:.2f}% | {intel_metrics['wape_pct']:.2f}% | {intel_metrics['spearman_r']:.3f} |"
    )
    lines.append(
        f"| Creator Rolling Avg (Recent 5 · all {format_in(len(test_df))}) | {format_in(rolling_metrics['mae'])} | {rolling_metrics['safe_mape_pct']:.2f}% | {rolling_metrics['wape_pct']:.2f}% | {rolling_metrics['spearman_r']:.3f} |"
    )
    if lgb_baseline.get("status") == "completed":
        m = lgb_baseline["metrics"]
        lines.append(
            f"| LightGBM Quantile (Optional) | {format_in(m['mae'])} | {m['safe_mape_pct']:.2f}% | {m['wape_pct']:.2f}% | {m['spearman_r']:.3f} |"
        )
    if llm_baseline.get("status") == "completed":
        same = llm_baseline.get("intel_on_same_sample")
        if same:
            lines.append(
                f"| Influencer Intel (same n={llm_baseline['n_samples']} sample) | {format_in(same['mae'])} | {same['safe_mape_pct']:.2f}% | {same['wape_pct']:.2f}% | {same['spearman_r']:.3f} |"
            )
        m = llm_baseline["metrics"]
        lines.append(
            f"| LLM Zero-Shot (n={llm_baseline['n_samples']}) | {format_in(m['mae'])} | {m['safe_mape_pct']:.2f}% | {m['wape_pct']:.2f}% | {m['spearman_r']:.3f} |"
        )
    else:
        lines.append(f"\n*LLM Zero-Shot Baseline:* `{llm_baseline['status']}` — {llm_baseline.get('reason', '')}\n")

    lines.append("\n## 3. Confidence Calibration (Target: 80% Coverage)")
    lines.append(
        f"- **Overall Held-Out Empirical Coverage:** **{summary['calibration']['empirical_coverage_pct']}%** "
        f"(mean width: {format_in(summary['calibration']['mean_width_views'])} views, conformal `q_hat={q_hat:.4f}`)"
    )
    lines.append(
        f"- **Sparse History Slice (`<9` niche posts or `<18` total):** "
        f"{summary['calibration']['slices']['sparse_history']['empirical_coverage_pct']}% "
        f"(n={format_in(summary['calibration']['slices']['sparse_history']['count'])})"
    )
    lines.append(
        f"- **Experienced Creators Slice:** "
        f"{summary['calibration']['slices']['experienced']['empirical_coverage_pct']}% "
        f"(n={format_in(summary['calibration']['slices']['experienced']['count'])})\n"
    )

    lines.append("## 4. Portfolio Backtest vs. Most-Followed Baseline")
    lines.append("| Budget | Optimizer Views | Most-Followed Views | Views Lift | Optimizer Eng | Most-Followed Eng | Eng Lift |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|")
    for k in sorted(backtest.keys(), key=lambda x: int(x), reverse=True):
        bt = backtest[k]
        lines.append(
            f"| {bt['budget_formatted']} | {format_in(bt['optimizer']['realized_views'])} | "
            f"{format_in(bt['most_followed_baseline']['realized_views'])} | {bt['views_lift_vs_most_followed_pct']:+.1f}% | "
            f"{format_in(bt['optimizer']['realized_engagement'])} | {format_in(bt['most_followed_baseline']['realized_engagement'])} | "
            f"{bt['engagement_lift_vs_most_followed_pct']:+.1f}% |"
        )

    lines.append("\n## Honest Failure Cases & Limitations")
    for fc in failure_cases:
        lines.append(f"- `{fc['creator_id']}` ({fc['niche']}): {fc['note']}")
    lines.append(
        "- **Simulated Fees Notice:** All INR campaign fees (`simulated_fee_per_post_inr`) are deterministic "
        "estimates derived from pre-cutoff median views × niche CPM tier (`is_simulated_price: true`), not contracted creator quotes."
    )

    report_path = reports_dir / "eval_report.md"
    report_path.write_text("\n".join(lines), encoding="utf-8")
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description="Run all 4 Spend It Right validation checks.")
    parser.add_argument("--llm-baseline-n", type=int, default=40, help="Max samples for optional LLM zero-shot baseline.")
    args = parser.parse_args()

    summary = evaluate_all(llm_baseline_n=args.llm_baseline_n)
    print(json.dumps({k: v for k, v in summary.items() if k != "trend_summary"}, indent=2))


if __name__ == "__main__":
    main()
