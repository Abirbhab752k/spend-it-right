"""Tests for numeric grounding guardrail and deterministic goal/pushback parsing."""

from __future__ import annotations

from agents.llm_orchestrator import (
    GroundedNarrative,
    LLMOrchestrator,
    deterministic_parse_goal,
    deterministic_route_pushback,
    parse_inr_amount,
    verify_numeric_grounding,
)


def test_parse_inr_formats() -> None:
    assert parse_inr_amount("we have ₹10,00,000") == 1_000_000
    assert parse_inr_amount("Cut the budget to ₹6,00,000") == 600_000
    assert parse_inr_amount("6L budget") == 600_000
    assert parse_inr_amount("8.5 lakh") == 850_000
    assert parse_inr_amount("budget is 1.2 cr") == 12_000_000


def test_clarifying_question_only_when_budget_missing() -> None:
    with_budget = deterministic_parse_goal("We are launching a sunscreen for college students and we have ₹10,00,000")
    assert with_budget.budget_inr == 1_000_000
    assert with_budget.clarifying_question is None

    no_budget = deterministic_parse_goal("We are launching a sunscreen for college students")
    assert no_budget.budget_inr is None
    assert no_budget.clarifying_question is not None


def test_pushback_routing_variants() -> None:
    assert deterministic_route_pushback("Why not Creator_019?").action == "explain_creator"
    assert deterministic_route_pushback("Why not Creator_019?").creator_id == "Creator_019"

    cut = deterministic_route_pushback("Cut the budget to ₹6,00,000")
    assert cut.action == "cut_budget"
    assert cut.budget_inr == 600_000

    safer = deterministic_route_pushback("Make this safer")
    assert safer.action == "change_risk"
    assert safer.risk_mode == "conservative"

    eng = deterministic_route_pushback("Prioritize engagement over views")
    assert eng.action == "change_objective"
    assert eng.objective == "engagement"


def test_numeric_grounding_guardrail_catches_hallucinated_numbers() -> None:
    sample_plan = {
        "budget_inr": 1_000_000,
        "total_allocated_inr": 965_000,
        "utilization_pct": 96.5,
        "objective": "balanced",
        "risk_mode": "balanced",
        "total_pred_views_low": 1_020_000,
        "total_pred_views_median": 1_650_000,
        "total_pred_views_high": 2_950_000,
        "total_pred_eng_median": 92_000,
        "top_runner_up_id": "Creator_019",
        "selected_creators": [
            {
                "creator_id": "Creator_014",
                "posts": 3,
                "total_cost_inr": 210_000,
                "total_pred_views_median": 420_000,
                "trend_label": "Rising",
                "trend_growth_pct": 18.4,
                "agent_conflict": None,
            }
        ],
    }

    # Valid grounded prose passes
    ok_valid, bad_valid = verify_numeric_grounding(
        "Allocated ₹9,65,000 of ₹10,00,000 (96.5%) with Creator_014 delivering 420,000 median views (+18.4%).",
        sample_plan,
    )
    assert ok_valid is True
    assert bad_valid == []

    # Hallucinated fee & percentage caught immediately
    ok_fake, bad_fake = verify_numeric_grounding(
        "Creator_014 costs ₹4,95,000 and grows at 77.3% with 8,900,000 impressions.",
        sample_plan,
    )
    assert ok_fake is False
    assert len(bad_fake) >= 2

    # Orchestrator automatically falls back & marks guardrail_triggered=True
    orch = LLMOrchestrator()
    goal = deterministic_parse_goal("Sunscreen for college students ₹10,00,000")
    hallucinated = GroundedNarrative(
        strategy_takeaway="Spending ₹99,99,999 for 88% uplift.",
        response_message="Backed Creator_014 for 9,500,000 views.",
    )
    narrative, _, triggered = orch.explain_with_guardrail(
        goal=goal,
        plan=sample_plan,
        user_text="Sunscreen ₹10,00,000",
        candidate_override=hallucinated,
    )
    assert triggered is True
    assert "₹99,99,999" not in narrative.strategy_takeaway
    assert "₹9,65,000" in narrative.strategy_takeaway
