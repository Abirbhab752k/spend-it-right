"""Deterministic Campaign Budget Optimizer (scipy.optimize.milp with greedy-swap fallback)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np
from scipy.optimize import Bounds, LinearConstraint, milp

from agents.campaign_auditor import AuditReport
from agents.conflict_resolver import ConflictDecision
from agents.influencer_intel import IntelPrediction
from agents.trend_scout import TopicTrend
from data_pipeline.schema import format_in, format_inr

DIMINISHING_RETURNS = [1.0, 0.88, 0.76, 0.65]
DIVERSIFICATION_CAP_FRACTION = 0.35


@dataclass
class EvaluatedCreator:
    creator_id: str
    primary_niche: str
    primary_format: str
    simulated_fee_per_post_inr: int
    subscriber_count_snapshot: int
    intel: IntelPrediction
    trend: TopicTrend
    audit: AuditReport
    conflict: ConflictDecision
    unit_utility: float = 0.0


def compute_candidate_utility(
    candidate: EvaluatedCreator,
    objective: str = "balanced",
    risk_mode: str = "balanced",
) -> float:
    """
    Compute deterministic per-post utility directly from calibrated Intel predictions,
    Trend Scout multiplier, Campaign Auditor fit, and Conflict Resolver penalties.

    Strictly linear/monotonic in calibrated view & engagement forecasts so changing
    predictions visibly updates optimizer utility and allocations.
    """
    if not candidate.conflict.eligible or candidate.conflict.max_posts_allowed <= 0:
        return 0.0

    intel = candidate.intel
    # Risk posture shifts quantile weighting
    if risk_mode == "conservative":
        v_score = 0.55 * intel.pred_low_views + 0.45 * intel.pred_median_views
        e_score = 0.55 * intel.pred_low_eng + 0.45 * intel.pred_median_eng
        spread_penalty = 1.0 / (1.0 + 0.25 * intel.uncertainty_width_ratio)
    elif risk_mode == "upside":
        v_score = 0.05 * intel.pred_low_views + 0.45 * intel.pred_median_views + 0.50 * intel.pred_high_views
        e_score = 0.05 * intel.pred_low_eng + 0.45 * intel.pred_median_eng + 0.50 * intel.pred_high_eng
        spread_penalty = 1.0
    else:  # balanced
        v_score = 0.20 * intel.pred_low_views + 0.65 * intel.pred_median_views + 0.15 * intel.pred_high_views
        e_score = 0.20 * intel.pred_low_eng + 0.65 * intel.pred_median_eng + 0.15 * intel.pred_high_eng
        spread_penalty = 1.0 / (1.0 + 0.10 * intel.uncertainty_width_ratio)

    # Normalize engagement to views scale (~20x multiplier corresponds to ~5% eng rate)
    eng_equiv = e_score * 20.0
    if objective == "views":
        raw_reach_score = 0.85 * v_score + 0.15 * eng_equiv
    elif objective == "engagement":
        raw_reach_score = 0.20 * v_score + 0.80 * eng_equiv
    else:
        raw_reach_score = 0.55 * v_score + 0.45 * eng_equiv

    fit_weight = 0.35 + 0.65 * candidate.audit.brand_fit_score
    utility = (
        raw_reach_score
        * fit_weight
        * candidate.trend.trend_multiplier
        * candidate.conflict.utility_multiplier
        * spread_penalty
    )
    return float(max(0.0, utility))


def _post_count_multiplier(k: int) -> float:
    total = 0.0
    for idx in range(k):
        factor = DIMINISHING_RETURNS[idx] if idx < len(DIMINISHING_RETURNS) else 0.55
        total += factor
    return total


def _greedy_swap_fallback(
    options: list[tuple[int, int, int, float]],  # (creator_idx, posts_k, cost, util)
    n_creators: int,
    budget_inr: int,
    forced_indices: set[int],
) -> dict[int, int]:
    """Deterministic greedy-by-value-per-INR + single-swap fallback solver."""
    selected_posts: dict[int, int] = {}
    spent = 0

    # First place any forced creators at 1 post if feasible
    for ci in sorted(forced_indices):
        one_opts = [o for o in options if o[0] == ci and o[1] == 1 and o[2] <= budget_inr - spent]
        if one_opts:
            _, k, cost, _ = one_opts[0]
            selected_posts[ci] = k
            spent += cost

    # Sort marginal increments (1 post at a time) by marginal utility / marginal fee
    improved = True
    while improved:
        improved = False
        best_choice = None
        best_ratio = -1.0
        for ci in range(n_creators):
            cur_k = selected_posts.get(ci, 0)
            next_opts = [o for o in options if o[0] == ci and o[1] == cur_k + 1]
            if not next_opts:
                continue
            _, nk, ncost, nutil = next_opts[0]
            cur_opts = [o for o in options if o[0] == ci and o[1] == cur_k]
            cur_cost = cur_opts[0][2] if cur_opts else 0
            cur_util = cur_opts[0][3] if cur_opts else 0.0
            delta_cost = ncost - cur_cost
            delta_util = nutil - cur_util
            if delta_cost <= (budget_inr - spent) and delta_util > 0:
                ratio = delta_util / max(delta_cost, 1)
                if ratio > best_ratio:
                    best_ratio = ratio
                    best_choice = (ci, nk, delta_cost)
        if best_choice is not None:
            ci, nk, dc = best_choice
            selected_posts[ci] = nk
            spent += dc
            improved = True

    return selected_posts


def optimize_campaign_plan(
    candidates: list[EvaluatedCreator],
    budget_inr: int,
    objective: str = "balanced",
    risk_mode: str = "balanced",
    max_posts_per_creator: int = 3,
    excluded_creators: set[str] | None = None,
    forced_creators: set[str] | None = None,
) -> dict[str, Any]:
    """
    Solve integer creator post allocation under budget and 35% diversification cap.

    Returns selected allocations, portfolio totals, why/given_up/wrong notes,
    and full rejection diagnostics for every non-selected creator.
    """
    excluded = excluded_creators or set()
    forced = forced_creators or set()

    # Recompute utilities cleanly for the active objective & risk posture
    for c in candidates:
        if c.creator_id in excluded:
            c.unit_utility = 0.0
        else:
            c.unit_utility = compute_candidate_utility(c, objective=objective, risk_mode=risk_mode)

    # Check feasibility of 35% cap
    max_single_creator_spend = int(np.floor(DIVERSIFICATION_CAP_FRACTION * budget_inr))
    eligible_for_cap = [
        c
        for c in candidates
        if c.conflict.eligible
        and c.creator_id not in excluded
        and c.unit_utility > 0
        and c.simulated_fee_per_post_inr <= max_single_creator_spend
    ]
    diversification_cap_enforced = len(eligible_for_cap) >= 3
    effective_creator_cap_inr = max_single_creator_spend if diversification_cap_enforced else budget_inr

    # Build discrete decision options: (creator_idx, posts_k, total_cost_inr, total_util)
    options: list[tuple[int, int, int, float]] = []
    forced_indices: set[int] = set()
    for idx, c in enumerate(candidates):
        if c.creator_id in excluded or not c.conflict.eligible or c.unit_utility <= 0:
            continue
        if c.creator_id in forced:
            forced_indices.add(idx)
        max_k = min(max_posts_per_creator, c.conflict.max_posts_allowed)
        for k in range(1, max_k + 1):
            cost_k = k * c.simulated_fee_per_post_inr
            if cost_k <= budget_inr and cost_k <= effective_creator_cap_inr:
                util_k = c.unit_utility * _post_count_multiplier(k)
                # Slight utilization tie-breaker (1e-4) to prefer fuller budget use on equal utility
                options.append((idx, k, cost_k, util_k))

    chosen_posts_by_idx: dict[int, int] = {}
    solver_used = "milp"

    if options:
        n_vars = len(options)
        c_vec = np.array([-(opt[3] + 0.001 * opt[2]) for opt in options], dtype=float)
        integrality = np.ones(n_vars, dtype=int)
        bounds = Bounds(lb=np.zeros(n_vars), ub=np.ones(n_vars))

        rows = []
        lbs = []
        ubs = []

        # Budget constraint
        rows.append([float(opt[2]) for opt in options])
        lbs.append(0.0)
        ubs.append(float(budget_inr))

        # At most one post-count option per creator (or == 1 if forced & feasible)
        for ci in range(len(candidates)):
            ci_cols = [1.0 if opt[0] == ci else 0.0 for opt in options]
            if any(ci_cols):
                rows.append(ci_cols)
                if ci in forced_indices:
                    lbs.append(1.0)
                    ubs.append(1.0)
                else:
                    lbs.append(0.0)
                    ubs.append(1.0)

        A = np.array(rows, dtype=float)
        constraints = LinearConstraint(A, lb=np.array(lbs, dtype=float), ub=np.array(ubs, dtype=float))

        res = milp(c=c_vec, integrality=integrality, bounds=bounds, constraints=constraints)
        if res.success and res.x is not None:
            for opt, val in zip(options, res.x):
                if val > 0.5:
                    chosen_posts_by_idx[opt[0]] = opt[1]
        else:
            solver_used = "greedy_fallback"
            chosen_posts_by_idx = _greedy_swap_fallback(
                options=options,
                n_creators=len(candidates),
                budget_inr=budget_inr,
                forced_indices=forced_indices,
            )
    else:
        solver_used = "empty_feasible_set"

    # Sort selected creators by allocation spend descending, then utility
    selected_indices = sorted(
        chosen_posts_by_idx.keys(),
        key=lambda i: (-chosen_posts_by_idx[i] * candidates[i].simulated_fee_per_post_inr, -candidates[i].unit_utility),
    )

    # Identify eligible non-selected runners-up ordered by efficiency (utility per INR)
    non_selected_eligible = [
        c
        for i, c in enumerate(candidates)
        if i not in chosen_posts_by_idx
        and c.conflict.eligible
        and c.creator_id not in excluded
        and c.unit_utility > 0
    ]
    non_selected_eligible.sort(
        key=lambda c: -(c.unit_utility / max(c.simulated_fee_per_post_inr, 1))
    )
    cap_feasible_runners = [
        c for c in non_selected_eligible if c.simulated_fee_per_post_inr <= effective_creator_cap_inr
    ]
    top_runner_up = (
        cap_feasible_runners[0]
        if cap_feasible_runners
        else (non_selected_eligible[0] if non_selected_eligible else None)
    )

    # Build detailed selected creator payloads
    selected_items: list[dict[str, Any]] = []
    total_allocated = 0
    total_v_low = 0
    total_v_med = 0
    total_v_high = 0
    total_e_low = 0
    total_e_med = 0
    total_e_high = 0

    for rank, ci in enumerate(selected_indices):
        c = candidates[ci]
        k = chosen_posts_by_idx[ci]
        cost_inr = k * c.simulated_fee_per_post_inr
        mult = _post_count_multiplier(k)

        v_low = int(round(c.intel.pred_low_views * mult))
        v_med = int(round(c.intel.pred_median_views * mult))
        v_high = int(round(c.intel.pred_high_views * mult))
        e_low = int(round(c.intel.pred_low_eng * mult))
        e_med = int(round(c.intel.pred_median_eng * mult))
        e_high = int(round(c.intel.pred_high_eng * mult))

        total_allocated += cost_inr
        total_v_low += v_low
        total_v_med += v_med
        total_v_high += v_high
        total_e_low += e_low
        total_e_med += e_med
        total_e_high += e_high

        # Grounded Why / Given Up / Could Prove Wrong + Scannable Short Tags
        views_per_lakh = int(round((c.intel.pred_median_views / max(c.simulated_fee_per_post_inr, 1)) * 100_000))
        why = (
            f"{c.audit.brand_fit_score:.0%} brief fit in {c.primary_niche.replace('_', ' ')} "
            f"with {c.trend.label} topic momentum ({c.trend.forecast_growth_pct:+.1f}%). "
            f"Projects {format_in(c.intel.pred_median_views)} median views/post (~{format_in(views_per_lakh)} views per ₹1,00,000) "
            f"at {c.intel.recent_eng_rate:.1%} engagement."
        )
        rationale_short = (
            f"{c.audit.brand_fit_score:.0%} fit · {c.trend.label} {c.trend.forecast_growth_pct:+.1f}% · "
            f"{format_in(c.intel.pred_median_views)} med/post"
        )

        if top_runner_up is not None:
            ru_eff = top_runner_up.unit_utility / max(top_runner_up.simulated_fee_per_post_inr, 1)
            c_eff = c.unit_utility / max(c.simulated_fee_per_post_inr, 1)
            eff_diff_pct = int(round(((c_eff / max(ru_eff, 1e-9)) - 1.0) * 100))
            if eff_diff_pct >= 0:
                given_up = (
                    f"Backed ahead of {top_runner_up.creator_id} ({format_inr(top_runner_up.simulated_fee_per_post_inr)}/post) "
                    f"for {eff_diff_pct}% higher risk-adjusted return per rupee and stronger campaign fit."
                )
                tradeoff_short = f"Ahead of {top_runner_up.creator_id} (+{eff_diff_pct}% return/₹)"
            else:
                given_up = (
                    f"Chosen alongside {top_runner_up.creator_id} left in reserve "
                    f"({format_inr(top_runner_up.simulated_fee_per_post_inr)}/post) due to budget/post-count packing."
                )
                tradeoff_short = f"{top_runner_up.creator_id} held in reserve ({format_inr(top_runner_up.simulated_fee_per_post_inr)}/post)"
        else:
            given_up = "Left lower-fit or costlier off-niche creators unallocated to keep spend focused."
            tradeoff_short = "Lower-fit creators left unallocated"

        wrong_parts = [
            f"80% range spans {format_in(c.intel.pred_low_views)}–{format_in(c.intel.pred_high_views)} views/post "
            f"(based on {c.intel.creator_prior_niche_count} prior niche posts out of {c.intel.creator_prior_post_count} total)."
        ]
        if c.trend.label == "Cooling":
            wrong_parts.append(f"Topic is cooling ({c.trend.forecast_growth_pct:+.1f}%), so fatigue may drag down reach.")
        elif c.audit.audit_status != "clear":
            wrong_parts.append("Audit flag requires confirming authentic audience quality before adding more posts.")
        elif k >= 2:
            wrong_parts.append(f"Assumes {k} posts hold ~{int(round(DIMINISHING_RETURNS[k-1]*100))}% marginal efficiency on repeat exposure.")

        risk_short = f"{format_in(c.intel.pred_low_views)}–{format_in(c.intel.pred_high_views)} band · {c.intel.creator_prior_niche_count} niche posts"
        if c.audit.audit_status == "clear":
            audit_short = "Clear — no peer anomalies"
        elif c.audit.audit_flags:
            audit_short = c.audit.audit_flags[0].replace("Signal to check: ", "Signal to verify: ")
        else:
            audit_short = "Signal to verify: peer-metric variance"

        selected_items.append(
            {
                "creator_id": c.creator_id,
                "primary_niche": c.primary_niche,
                "primary_format": c.primary_format,
                "posts": k,
                "simulated_fee_per_post_inr": c.simulated_fee_per_post_inr,
                "total_cost_inr": cost_inr,
                "budget_share_pct": round((cost_inr / max(budget_inr, 1)) * 100.0, 1),
                "is_simulated_price": True,
                "per_post_pred_views_low": c.intel.pred_low_views,
                "per_post_pred_views_median": c.intel.pred_median_views,
                "per_post_pred_views_high": c.intel.pred_high_views,
                "creator_recent_median_views": c.intel.creator_recent5_median_views,
                "total_pred_views_low": v_low,
                "total_pred_views_median": v_med,
                "total_pred_views_high": v_high,
                "total_pred_eng_low": e_low,
                "total_pred_eng_median": e_med,
                "total_pred_eng_high": e_high,
                "recent_eng_rate_pct": round(c.intel.recent_eng_rate * 100.0, 2),
                "trend_label": c.trend.label,
                "trend_growth_pct": c.trend.forecast_growth_pct,
                "brand_fit_pct": int(round(c.audit.brand_fit_score * 100)),
                "audit_status": c.audit.audit_status,
                "audit_flags": c.audit.audit_flags,
                "prior_topic_posts": c.intel.creator_prior_niche_count,
                "prior_total_posts": c.intel.creator_prior_post_count,
                "why": why,
                "what_was_given_up": given_up,
                "what_could_prove_us_wrong": " ".join(wrong_parts),
                "rationale_short": rationale_short,
                "tradeoff_short": tradeoff_short,
                "risk_short": risk_short,
                "audit_short": audit_short,
                "agent_conflict": (
                    {
                        "title": c.conflict.conflict_title,
                        "explanation": c.conflict.conflict_explanation,
                        "rules_triggered": c.conflict.rules_triggered,
                    }
                    if c.conflict.has_conflict
                    else None
                ),
                "change_tag": None,
                "rank": rank + 1,
            }
        )

    # Full rejection diagnostics for ALL non-selected creators
    rejection_diagnostics: dict[str, dict[str, Any]] = {}
    remaining_budget = budget_inr - total_allocated
    lowest_selected = selected_items[-1] if selected_items else None

    for i, c in enumerate(candidates):
        if i in chosen_posts_by_idx:
            continue

        if c.creator_id in excluded:
            code = "user_excluded"
            reason = f"{c.creator_id} was explicitly excluded during campaign refinement."
        elif not c.conflict.eligible:
            code = c.conflict.rules_triggered[0] if c.conflict.rules_triggered else "ineligible"
            raw_reason = c.conflict.exclusion_reason or "Excluded by conflict resolution rules."
            reason = raw_reason if c.creator_id in raw_reason else f"{c.creator_id}: {raw_reason}"
        elif c.simulated_fee_per_post_inr > effective_creator_cap_inr:
            code = "exceeds_diversification_cap"
            reason = (
                f"{c.creator_id}'s 1-post fee ({format_inr(c.simulated_fee_per_post_inr)}) exceeds the 35% single-creator cap "
                f"({format_inr(effective_creator_cap_inr)}) at a {format_inr(budget_inr)} budget."
            )
        elif c.simulated_fee_per_post_inr > remaining_budget and lowest_selected is not None:
            c_eff = c.unit_utility / max(c.simulated_fee_per_post_inr, 1)
            # Compare against lowest selected creator's marginal value per INR
            low_cand = next(x for x in candidates if x.creator_id == lowest_selected["creator_id"])
            low_eff = low_cand.unit_utility / max(low_cand.simulated_fee_per_post_inr, 1)
            if c_eff < low_eff:
                gap_pct = int(round((1.0 - c_eff / max(low_eff, 1e-9)) * 100))
                code = "lower_efficiency_than_selected"
                reason = (
                    f"Not selected: {c.creator_id} costs {format_inr(c.simulated_fee_per_post_inr)}/post for "
                    f"{format_in(c.intel.pred_median_views)} median views ({c.audit.brand_fit_score:.0%} fit, "
                    f"{c.trend.label} {c.trend.forecast_growth_pct:+.1f}%), delivering {gap_pct}% lower "
                    f"efficiency/₹ than {lowest_selected['creator_id']}."
                )
            else:
                code = "budget_packing_tradeoff"
                reason = (
                    f"Not selected: {c.creator_id} ({format_inr(c.simulated_fee_per_post_inr)}/post) excluded by "
                    f"remaining {format_inr(remaining_budget)} budget packing."
                )
        else:
            code = "outranked_on_utility"
            reason = (
                f"{c.creator_id} was outranked on {objective} return/₹ "
                f"({format_in(c.intel.pred_median_views)} median views at {format_inr(c.simulated_fee_per_post_inr)}/post, "
                f"{c.audit.brand_fit_score:.0%} fit)."
            )

        rejection_diagnostics[c.creator_id] = {
            "creator_id": c.creator_id,
            "primary_niche": c.primary_niche,
            "primary_format": c.primary_format,
            "reason_code": code,
            "reason_text": reason,
            "simulated_fee_per_post_inr": c.simulated_fee_per_post_inr,
            "is_simulated_price": True,
            "pred_views_low": c.intel.pred_low_views,
            "pred_views_median": c.intel.pred_median_views,
            "pred_views_high": c.intel.pred_high_views,
            "pred_eng_median": c.intel.pred_median_eng,
            "recent_eng_rate_pct": round(c.intel.recent_eng_rate * 100.0, 2),
            "brand_fit_pct": int(round(c.audit.brand_fit_score * 100)),
            "trend_label": c.trend.label,
            "trend_growth_pct": c.trend.forecast_growth_pct,
            "audit_status": c.audit.audit_status,
            "audit_flags": c.audit.audit_flags,
            "prior_topic_posts": c.intel.creator_prior_niche_count,
            "conflict_explanation": c.conflict.conflict_explanation,
        }

    util_pct = round((total_allocated / max(budget_inr, 1)) * 100.0, 1)
    top_runner_up_id = top_runner_up.creator_id if top_runner_up else (
        next(iter(rejection_diagnostics.keys()), None)
    )

    return {
        "budget_inr": int(budget_inr),
        "total_allocated_inr": int(total_allocated),
        "unallocated_inr": int(budget_inr - total_allocated),
        "utilization_pct": util_pct,
        "objective": objective,
        "risk_mode": risk_mode,
        "solver_used": solver_used,
        "diversification_cap_pct": int(DIVERSIFICATION_CAP_FRACTION * 100),
        "diversification_cap_enforced": diversification_cap_enforced,
        "total_pred_views_low": int(total_v_low),
        "total_pred_views_median": int(total_v_med),
        "total_pred_views_high": int(total_v_high),
        "total_pred_eng_low": int(total_e_low),
        "total_pred_eng_median": int(total_e_med),
        "total_pred_eng_high": int(total_e_high),
        "selected_creators": selected_items,
        "top_runner_up_id": top_runner_up_id,
        "rejection_diagnostics": rejection_diagnostics,
    }
