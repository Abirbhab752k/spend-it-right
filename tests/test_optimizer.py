"""Tests for optimizer budget, 35% cap, sensitivity to model predictions, and diagnostics."""

from __future__ import annotations

from agents.campaign_auditor import AuditReport
from agents.conflict_resolver import ConflictDecision
from agents.influencer_intel import IntelPrediction
from agents.optimizer import EvaluatedCreator, _greedy_swap_fallback, optimize_campaign_plan
from agents.trend_scout import TopicTrend


def _make_candidate(
    cid: str,
    fee: int,
    med_views: int,
    fit: float = 0.85,
    max_posts: int = 3,
    niche: str = "skincare_beauty",
) -> EvaluatedCreator:
    intel = IntelPrediction(
        creator_id=cid,
        pred_low_views=int(med_views * 0.65),
        pred_median_views=med_views,
        pred_high_views=int(med_views * 1.45),
        pred_low_eng=int(med_views * 0.65 * 0.05),
        pred_median_eng=int(med_views * 0.055),
        pred_high_eng=int(med_views * 1.45 * 0.06),
        creator_prior_median_views=med_views,
        creator_recent5_median_views=med_views,
        creator_prior_post_count=20,
        creator_prior_niche_count=15,
        creator_prior_topic_count=15,
        recent_eng_rate=0.055,
        uncertainty_width_ratio=0.80,
        conformal_q_hat=0.22,
    )
    trend = TopicTrend(
        topic_key=niche,
        kind="niche",
        label="Rising",
        forecast_growth_pct=15.0,
        momentum_score=0.75,
        trend_multiplier=1.1,
        recent_4w_median_views=float(med_views),
        prior_8w_median_views=float(med_views * 0.85),
        weekly_post_volume=4.0,
        median_eng_rate=0.055,
    )
    audit = AuditReport(
        creator_id=cid,
        audit_status="clear",
        brand_fit_score=fit,
    )
    conflict = ConflictDecision(
        creator_id=cid,
        eligible=True,
        max_posts_allowed=max_posts,
        utility_multiplier=1.0,
        risk_penalty=0.0,
        has_conflict=False,
    )
    return EvaluatedCreator(
        creator_id=cid,
        primary_niche=niche,
        primary_format="tutorial",
        simulated_fee_per_post_inr=fee,
        subscriber_count_snapshot=250_000,
        intel=intel,
        trend=trend,
        audit=audit,
        conflict=conflict,
    )


def test_optimizer_respects_budget_and_35_percent_cap() -> None:
    pool = [
        _make_candidate("Creator_001", fee=120_000, med_views=300_000, fit=0.92),
        _make_candidate("Creator_002", fee=100_000, med_views=220_000, fit=0.88),
        _make_candidate("Creator_003", fee=90_000, med_views=180_000, fit=0.85),
        _make_candidate("Creator_004", fee=80_000, med_views=140_000, fit=0.82),
        _make_candidate("Creator_005", fee=75_000, med_views=110_000, fit=0.78),
    ]

    for budget in (1_000_000, 600_000, 400_000):
        plan = optimize_campaign_plan(pool, budget_inr=budget)
        assert plan["total_allocated_inr"] <= budget
        assert plan["diversification_cap_enforced"] is True
        cap_inr = int(budget * 0.35)
        for item in plan["selected_creators"]:
            assert item["total_cost_inr"] <= cap_inr
            assert 1 <= item["posts"] <= 3

        # Check all non-selected creators appear in rejection_diagnostics
        sel_ids = {s["creator_id"] for s in plan["selected_creators"]}
        for c in pool:
            if c.creator_id not in sel_ids:
                assert c.creator_id in plan["rejection_diagnostics"]
                assert plan["rejection_diagnostics"][c.creator_id]["reason_text"]


def test_changing_prediction_visibly_alters_plan() -> None:
    # Creator_004 starts weak so it is excluded under ₹3,00,000 budget, then boosted 5x
    base_pool = [
        _make_candidate("Creator_001", fee=100_000, med_views=220_000, fit=0.9),
        _make_candidate("Creator_002", fee=100_000, med_views=210_000, fit=0.9),
        _make_candidate("Creator_003", fee=100_000, med_views=200_000, fit=0.9),
        _make_candidate("Creator_004", fee=100_000, med_views=75_000, fit=0.9),
    ]
    plan_before = optimize_campaign_plan(base_pool, budget_inr=300_000, max_posts_per_creator=1)
    selected_before = {s["creator_id"] for s in plan_before["selected_creators"]}
    assert "Creator_004" not in selected_before

    boosted_pool = [
        _make_candidate("Creator_001", fee=100_000, med_views=220_000, fit=0.9),
        _make_candidate("Creator_002", fee=100_000, med_views=210_000, fit=0.9),
        _make_candidate("Creator_003", fee=100_000, med_views=200_000, fit=0.9),
        _make_candidate("Creator_004", fee=100_000, med_views=950_000, fit=0.9),
    ]
    plan_after = optimize_campaign_plan(boosted_pool, budget_inr=300_000, max_posts_per_creator=1)
    selected_after = {s["creator_id"] for s in plan_after["selected_creators"]}
    assert "Creator_004" in selected_after
    assert selected_before != selected_after


def test_greedy_fallback_respects_budget() -> None:
    options = [
        (0, 1, 100_000, 200.0),
        (0, 2, 200_000, 360.0),
        (1, 1, 120_000, 220.0),
        (2, 1, 90_000, 150.0),
    ]
    chosen = _greedy_swap_fallback(options, n_creators=3, budget_inr=220_000, forced_indices=set())
    total_cost = sum(
        next(o[2] for o in options if o[0] == ci and o[1] == k)
        for ci, k in chosen.items()
    )
    assert total_cost <= 220_000
    assert len(chosen) >= 1
