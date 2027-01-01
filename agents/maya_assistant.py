"""Maya AI Guide & Workspace Assistant (google-genai + numeric grounding + deterministic fallback)."""

from __future__ import annotations

import json
import os
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field

from agents.llm_orchestrator import DEFAULT_GEMINI_MODEL, verify_numeric_grounding
from agents.optimizer import format_in, format_inr

PageId = Literal["overview", "creators", "scenario", "trends", "evidence", "export", "new"]


class MayaReplySchema(BaseModel):
    reply: str = Field(..., description="1-3 crisp sentences grounded in app state and real numbers")
    suggested_page: Optional[PageId] = None
    suggested_label: Optional[str] = None


def _deterministic_maya_reply(
    message: str,
    active_page: str,
    plan_summary: dict[str, Any] | None,
    evidence_summary: dict[str, Any] | None,
) -> dict[str, Any]:
    low = (message or "").lower().strip()

    if any(k in low for k in ("fee", "price", "cost", "cpm", "simulated")):
        return {
            "reply": (
                "Creator fees are simulated estimates computed from each creator's pre-cutoff median views "
                "multiplied by their niche CPM tier and format multiplier (`is_simulated_price: true`). "
                "They let you compare efficiency consistently without private rate cards."
            ),
            "suggested_page": "creators" if plan_summary else "new",
            "suggested_label": "Open Creator Plan" if plan_summary else "Go to New Brief",
            "llm_mode": "fallback",
            "guardrail_triggered": False,
        }

    if any(k in low for k in ("evidence", "accuracy", "validation", "calibration", "backtest", "model", "leakage")):
        if evidence_summary:
            intel = evidence_summary.get("baselines", {}).get("influencer_intel", {})
            cal = evidence_summary.get("calibration", {})
            bt_10l = evidence_summary.get("portfolio_backtest", {}).get("1000000", {})
            return {
                "reply": (
                    f"Influencer Intel is trained on {format_in(evidence_summary.get('total_posts', 0))} YouTube posts "
                    f"from {format_in(evidence_summary.get('total_creators', 0))} creators, reaching Spearman ρ "
                    f"{intel.get('spearman_r', 0):.3f} and {cal.get('empirical_coverage_pct', 0)}% 80% coverage on held-out uploads. "
                    f"In the ₹10,00,000 backtest it beat Most-Followed by +{bt_10l.get('views_lift_vs_most_followed_pct', 0)}% views."
                ),
                "suggested_page": "evidence",
                "suggested_label": "Open Model Evidence",
                "llm_mode": "fallback",
                "guardrail_triggered": False,
            }

    if any(k in low for k in ("trend", "rising", "cooling", "audit", "anomaly", "conflict", "flag")):
        return {
            "reply": (
                "Trends & Audit tracks pre-cutoff niche momentum and runs neutral IsolationForest peer checks "
                "(`Signal to verify`) so conflicts like rising momentum + audit check cap spend at 1 post."
            ),
            "suggested_page": "trends",
            "suggested_label": "Go to Trends & Audit",
            "llm_mode": "fallback",
            "guardrail_triggered": False,
        }

    if any(k in low for k in ("budget", "cut", "why not", "challenge", "diff", "scenario", "swap", "safer")):
        if plan_summary:
            ru = plan_summary.get("top_runner_up_id")
            hint = f"Try asking 'Why not {ru}?' or 'Cut the budget to ₹6,00,000'." if ru else "Enter a budget cut or exclusion."
            return {
                "reply": (
                    f"Use Scenario Studio to challenge the current {format_inr(plan_summary.get('budget_inr', 0))} plan "
                    f"and compare Before vs. After diffs live. {hint}"
                ),
                "suggested_page": "scenario",
                "suggested_label": "Open Scenario Studio",
                "llm_mode": "fallback",
                "guardrail_triggered": False,
            }
        return {
            "reply": "Start a brief first, then open Scenario Studio to cut budgets, test safer postures, or inspect runner-ups.",
            "suggested_page": "new",
            "suggested_label": "Create a Brief",
            "llm_mode": "fallback",
            "guardrail_triggered": False,
        }

    if any(k in low for k in ("export", "approve", "markdown", "json", "download")):
        return {
            "reply": "Click Approve Plan in the top bar or open Export Brief to copy Markdown or download the finalized JSON brief.",
            "suggested_page": "export" if plan_summary else "new",
            "suggested_label": "Open Export Brief" if plan_summary else "Go to New Brief",
            "llm_mode": "fallback",
            "guardrail_triggered": False,
        }

    if any(k in low for k in ("data", "youtube", "source", "coview", "2026-11-16", "privacy", "anonym")):
        if evidence_summary:
            span = evidence_summary.get("date_span") or {}
            return {
                "reply": (
                    f"The active dataset uses {evidence_summary.get('source', 'YouTube Data API v3')} across "
                    f"{format_in(evidence_summary.get('total_creators', 0))} anonymized creators and "
                    f"{format_in(evidence_summary.get('total_posts', 0))} posts ({span.get('start', '')} to {span.get('end', '')}), "
                    f"with {format_in(evidence_summary.get('post_coview_change_count', 0))} post-2026-11-16 uploads flagged."
                ),
                "suggested_page": "evidence",
                "suggested_label": "View Data Provenance",
                "llm_mode": "fallback",
                "guardrail_triggered": False,
            }

    if plan_summary:
        return {
            "reply": (
                f"You're viewing {active_page}. Your plan allocates {format_inr(plan_summary.get('total_allocated_inr', 0))} "
                f"of {format_inr(plan_summary.get('budget_inr', 0))} across {plan_summary.get('creator_count', 0)} creators "
                f"for {format_in(plan_summary.get('total_pred_views_median', 0))} median views."
            ),
            "suggested_page": "creators" if active_page == "overview" else "overview",
            "suggested_label": "Inspect Creator Plan" if active_page == "overview" else "View Overview",
            "llm_mode": "fallback",
            "guardrail_triggered": False,
        }

    return {
        "reply": (
            "I'm Maya, your Spend It Right guide. Enter a product and ₹ budget in New Brief to build an optimized plan, "
            "or explore Trends & Audit and Model Evidence from the ≡ menu."
        ),
        "suggested_page": "new" if active_page != "new" else "evidence",
        "suggested_label": "Go to New Brief" if active_page != "new" else "Open Model Evidence",
        "llm_mode": "fallback",
        "guardrail_triggered": False,
    }


class MayaAssistant:
    """Grounded AI assistant using google-genai (without deprecated temperature/top_p/top_k)."""

    def __init__(self) -> None:
        self.api_key = os.getenv("GEMINI_API_KEY", "").strip()
        self.model_name = os.getenv("GEMINI_MODEL", DEFAULT_GEMINI_MODEL).strip() or DEFAULT_GEMINI_MODEL
        self._client = None
        if self.api_key and self.api_key != "your_gemini_api_key_here":
            try:
                from google import genai

                self._client = genai.Client(api_key=self.api_key)
            except Exception:  # noqa: BLE001
                self._client = None

    def chat(
        self,
        message: str,
        history: list[dict[str, str]],
        active_page: str,
        plan_summary: dict[str, Any] | None,
        evidence_summary: dict[str, Any] | None,
    ) -> dict[str, Any]:
        fallback = _deterministic_maya_reply(message, active_page, plan_summary, evidence_summary)
        if not self._client:
            return fallback

        try:
            from google.genai import types

            compact_evidence = None
            if evidence_summary:
                compact_evidence = {
                    "data_mode": evidence_summary.get("data_mode"),
                    "source": evidence_summary.get("source"),
                    "total_creators": evidence_summary.get("total_creators"),
                    "total_posts": evidence_summary.get("total_posts"),
                    "date_span": evidence_summary.get("date_span"),
                    "cutoff_date": (evidence_summary.get("temporal_split") or {}).get("cutoff_date"),
                    "post_coview_change_count": evidence_summary.get("post_coview_change_count"),
                    "intel_mae": (evidence_summary.get("baselines") or {}).get("influencer_intel", {}).get("mae"),
                    "intel_spearman_r": (evidence_summary.get("baselines") or {}).get("influencer_intel", {}).get("spearman_r"),
                    "empirical_coverage_pct": (evidence_summary.get("calibration") or {}).get("empirical_coverage_pct"),
                    "backtest_10l_views_lift_pct": (evidence_summary.get("portfolio_backtest") or {}).get("1000000", {}).get("views_lift_vs_most_followed_pct"),
                    "backtest_6l_views_lift_pct": (evidence_summary.get("portfolio_backtest") or {}).get("600000", {}).get("views_lift_vs_most_followed_pct"),
                }

            context_payload = {
                "active_page": active_page,
                "pages": ["overview", "creators", "scenario", "trends", "evidence", "export", "new"],
                "plan_summary": plan_summary,
                "evidence_summary": compact_evidence,
            }
            recent_hist = history[-4:] if history else []
            prompt = (
                "You are Maya, the concise AI guide inside Spend It Right. "
                "Answer in 1 to 3 crisp sentences grounded STRICTLY in the JSON context below. "
                "Never invent creator IDs, prices, percentages, or metrics not present in the context. "
                "Optionally suggest a relevant page ID and short action label (e.g., 'Open Model Evidence').\n\n"
                f"Context JSON: {json.dumps(context_payload)}\n"
                f"Recent history: {json.dumps(recent_hist)}\n"
                f"User question: {message}"
            )
            resp = self._client.models.generate_content(
                model=self.model_name,
                contents=prompt,
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=MayaReplySchema,
                ),
            )
            parsed = MayaReplySchema.model_validate_json(resp.text)
            ok, _ = verify_numeric_grounding(parsed.reply, context_payload, extra_user_text=message)
            if not ok:
                return {**fallback, "guardrail_triggered": True}

            return {
                "reply": parsed.reply,
                "suggested_page": parsed.suggested_page or fallback.get("suggested_page"),
                "suggested_label": parsed.suggested_label or fallback.get("suggested_label"),
                "llm_mode": "gemini",
                "guardrail_triggered": False,
            }
        except Exception:  # noqa: BLE001
            return fallback
