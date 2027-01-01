"""Tests verifying explicit Conflict Resolver rules."""

from __future__ import annotations

from agents.campaign_auditor import AuditReport
from agents.conflict_resolver import resolve_agent_conflicts
from agents.influencer_intel import IntelPrediction
from agents.trend_scout import TopicTrend


def _intel(cid: str, med: int = 160_000, prior_niche: int = 18, width_ratio: float = 0.85) -> IntelPrediction:
    half = int(med * width_ratio * 0.5)
    return IntelPrediction(
        creator_id=cid,
        pred_low_views=max(10_000, med - half),
        pred_median_views=med,
        pred_high_views=med + half,
        pred_low_eng=5_000,
        pred_median_eng=8_000,
        pred_high_eng=12_000,
        creator_prior_median_views=med,
        creator_recent5_median_views=med,
        creator_prior_post_count=25,
        creator_prior_niche_count=prior_niche,
        creator_prior_topic_count=prior_niche,
        recent_eng_rate=0.055,
        uncertainty_width_ratio=width_ratio,
        conformal_q_hat=0.22,
    )


def _trend(label: str = "Rising", growth: float = 16.0) -> TopicTrend:
    return TopicTrend(
        topic_key="skincare_beauty",
        kind="niche",
        label=label,
        forecast_growth_pct=growth,
        momentum_score=0.75 if label == "Rising" else 0.30,
        trend_multiplier=1.10 if label == "Rising" else 0.85,
        recent_4w_median_views=150_000.0,
        prior_8w_median_views=130_000.0,
        weekly_post_volume=4.0,
        median_eng_rate=0.055,
    )


def test_rising_trend_plus_audit_check_caps_to_one_post() -> None:
    decision = resolve_agent_conflicts(
        intel=_intel("Creator_007"),
        trend=_trend("Rising", 18.0),
        audit=AuditReport(
            creator_id="Creator_007",
            audit_status="check",
            audit_flags=["Signal to check: engagement-to-view ratio is 3.4× peer median on 2 recent posts"],
            brand_fit_score=0.84,
        ),
        pool_median_views=140_000.0,
    )
    assert decision.eligible is True
    assert decision.max_posts_allowed == 1
    assert decision.has_conflict is True
    assert "rising_plus_audit_check_cap" in decision.rules_triggered
    assert "1-post" in (decision.conflict_explanation or "")


def test_high_caution_audit_holds_out_creator() -> None:
    decision = resolve_agent_conflicts(
        intel=_intel("Creator_008"),
        trend=_trend("Rising", 15.0),
        audit=AuditReport(
            creator_id="Creator_008",
            audit_status="high_caution",
            audit_flags=["Signal to check: engagement spike 5.1× peer median", "Signal to check: 4.2× view spike"],
            brand_fit_score=0.82,
        ),
        pool_median_views=140_000.0,
    )
    assert decision.eligible is False
    assert decision.max_posts_allowed == 0
    assert "audit_high_caution_holdout" in decision.rules_triggered


def test_high_predicted_views_plus_cooling_trend_applies_timing_discount() -> None:
    decision = resolve_agent_conflicts(
        intel=_intel("Creator_011", med=230_000),
        trend=_trend("Cooling", -14.5),
        audit=AuditReport(creator_id="Creator_011", audit_status="clear", brand_fit_score=0.78),
        pool_median_views=150_000.0,
    )
    assert decision.eligible is True
    assert decision.has_conflict is True
    assert decision.utility_multiplier < 0.85
    assert "high_views_cooling_trend_discount" in decision.rules_triggered


def test_thin_topic_history_and_wide_band_reduces_cap_and_cites_count() -> None:
    decision = resolve_agent_conflicts(
        intel=_intel("Creator_009", med=135_000, prior_niche=4, width_ratio=2.1),
        trend=_trend("Stable", 1.0),
        audit=AuditReport(creator_id="Creator_009", audit_status="clear", brand_fit_score=0.80),
        pool_median_views=140_000.0,
    )
    assert decision.eligible is True
    assert decision.max_posts_allowed == 1
    assert "wide_uncertainty_or_thin_topic" in decision.rules_triggered
    assert "4 prior posts" in (decision.conflict_explanation or "")


def test_poor_brand_fit_excludes_regardless_of_high_views() -> None:
    decision = resolve_agent_conflicts(
        intel=_intel("Creator_017", med=950_000),
        trend=_trend("Rising", 25.0),
        audit=AuditReport(
            creator_id="Creator_017",
            audit_status="clear",
            brand_fit_score=0.12,
            off_brand_flags=["skin whitening"],
        ),
        pool_median_views=140_000.0,
    )
    assert decision.eligible is False
    assert decision.max_posts_allowed == 0
    assert "poor_brand_fit" in decision.rules_triggered
