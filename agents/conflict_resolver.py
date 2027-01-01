"""Conflict Resolver: explicit, inspectable rules when specialist agents disagree."""

from __future__ import annotations

from dataclasses import dataclass, field

from agents.campaign_auditor import AuditReport
from agents.influencer_intel import IntelPrediction
from agents.trend_scout import TopicTrend
from data_pipeline.schema import format_in


@dataclass
class ConflictDecision:
    creator_id: str
    eligible: bool
    max_posts_allowed: int
    utility_multiplier: float
    risk_penalty: float
    has_conflict: bool
    conflict_title: str | None = None
    conflict_explanation: str | None = None
    rules_triggered: list[str] = field(default_factory=list)
    exclusion_reason: str | None = None


def resolve_agent_conflicts(
    intel: IntelPrediction,
    trend: TopicTrend,
    audit: AuditReport,
    pool_median_views: float,
    risk_mode: str = "balanced",
    default_max_posts: int = 3,
    forced_include: bool = False,
) -> ConflictDecision:
    """
    Apply explicit, inspectable conflict-resolution rules across the 3 agents:
      1. Poor Brand Fit -> exclude regardless of cheap CPM or high raw views.
      2. Rising Trend + Audit Check Flag -> cap to 1-post test (or hold out if high_caution).
      3. High Predicted Views + Cooling Trend -> apply timing discount & explain.
      4. Wide 80% Uncertainty Band / Few Prior Posts in Topic -> reduce post cap & penalize risk.
    """
    cid = intel.creator_id
    max_posts = default_max_posts
    util_mult = 1.0
    risk_penalty = 0.0
    rules: list[str] = []
    notes: list[str] = []
    eligible = True
    exclusion_reason: str | None = None

    # Rule 1: Poor Brand Fit -> exclude regardless of CPM or raw views
    if audit.off_brand_flags or (audit.brand_fit_score < 0.28 and not forced_include):
        if audit.off_brand_flags:
            reason = (
                f"Excluded due to avoided/off-brand themes ({', '.join(audit.off_brand_flags[:3])}), "
                f"regardless of CPM or raw reach."
            )
        else:
            reason = (
                f"Excluded due to poor brand fit ({audit.brand_fit_score:.0%} alignment with brief), "
                f"regardless of view volume or simulated CPM."
            )
        return ConflictDecision(
            creator_id=cid,
            eligible=False,
            max_posts_allowed=0,
            utility_multiplier=0.0,
            risk_penalty=1.0,
            has_conflict=True,
            conflict_title="Poor Brand Fit — Excluded",
            conflict_explanation=reason,
            rules_triggered=["poor_brand_fit"],
            exclusion_reason=reason,
        )

    # Rule 2: Rising Trend (or promising signal) + Audit Check Flag
    if audit.audit_status == "high_caution" and not forced_include:
        reason = (
            f"Held out: Trend Scout sees {trend.label} momentum ({trend.forecast_growth_pct:+.1f}%), "
            f"but Campaign Auditor flagged multiple severe signals ({'; '.join(audit.audit_flags[:2])})."
        )
        return ConflictDecision(
            creator_id=cid,
            eligible=False,
            max_posts_allowed=0,
            utility_multiplier=0.0,
            risk_penalty=1.0,
            has_conflict=True,
            conflict_title="High-Caution Audit Flag — Held Out",
            conflict_explanation=reason,
            rules_triggered=["audit_high_caution_holdout"],
            exclusion_reason=reason,
        )
    elif audit.audit_status in ("check", "high_caution"):
        max_posts = min(max_posts, 1)
        util_mult *= 0.85 if risk_mode != "conservative" else 0.72
        risk_penalty += 0.20
        rules.append("rising_plus_audit_check_cap")
        flag_text = audit.audit_flags[0] if audit.audit_flags else "peer-metric variance"
        notes.append(
            f"Trend Scout sees {trend.label} ({trend.forecast_growth_pct:+.1f}%), "
            f"while Campaign Auditor noted '{flag_text}'. Capped to a 1-post low-risk test."
        )

    # Rule 3: High Predicted Views + Cooling Trend -> Timing Discount
    if trend.label == "Cooling" and intel.pred_median_views >= pool_median_views * 0.85:
        discount = 0.76 if risk_mode != "conservative" else 0.68
        util_mult *= discount
        max_posts = min(max_posts, 2)
        rules.append("high_views_cooling_trend_discount")
        discount_pct = int(round((1.0 - discount) * 100))
        notes.append(
            f"Influencer Intel projects {format_in(intel.pred_median_views)} median views, but Trend Scout flags "
            f"'{trend.topic_key.replace('_', ' ')}' as Cooling ({trend.forecast_growth_pct:+.1f}%). "
            f"Applied a {discount_pct}% timing discount."
        )

    # Rule 4: Wide 80% Uncertainty Band / Few Prior Posts in Topic
    thin_topic = intel.creator_prior_niche_count < 7
    wide_band = intel.uncertainty_width_ratio > 1.65
    if thin_topic or wide_band:
        if intel.creator_prior_niche_count < 5:
            max_posts = min(max_posts, 1)
        else:
            max_posts = min(max_posts, 2)
        unc_mult = {"conservative": 0.70, "balanced": 0.84, "upside": 0.93}.get(risk_mode, 0.84)
        util_mult *= unc_mult
        risk_penalty += 0.18
        rules.append("wide_uncertainty_or_thin_topic")
        post_lbl = "post" if max_posts == 1 else "posts"
        notes.append(
            f"Only {intel.creator_prior_niche_count} prior posts in target niche and wide 80% band "
            f"({format_in(intel.pred_low_views)}–{format_in(intel.pred_high_views)}); capped at {max_posts} {post_lbl} with risk penalty."
        )

    has_conflict = len(rules) > 0
    conflict_title = None
    if has_conflict:
        if "rising_plus_audit_check_cap" in rules:
            conflict_title = "Capped to 1-Post Test (Audit Check)"
        elif "high_views_cooling_trend_discount" in rules:
            conflict_title = "Timing Discount Applied (Cooling Topic)"
        elif "wide_uncertainty_or_thin_topic" in rules:
            conflict_title = "Capped Due to Thin Topic History"

    return ConflictDecision(
        creator_id=cid,
        eligible=eligible,
        max_posts_allowed=max_posts,
        utility_multiplier=round(util_mult, 4),
        risk_penalty=round(risk_penalty, 4),
        has_conflict=has_conflict,
        conflict_title=conflict_title,
        conflict_explanation=" ".join(notes) if notes else None,
        rules_triggered=rules,
        exclusion_reason=exclusion_reason,
    )
