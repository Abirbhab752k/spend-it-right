"""Zero-Hallucination LLM Orchestrator (google-genai + numeric grounding guardrail + fallback)."""

from __future__ import annotations

import json
import os
import re
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field

from agents.optimizer import format_in, format_inr

DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"


class ParsedCampaignGoal(BaseModel):
    product: str = Field(..., description="Core product or brand launch description")
    target_audience: str = Field(..., description="Primary target audience")
    inferred_topics: list[str] = Field(default_factory=list, description="Relevant creator niches/topics")
    avoid_topics: list[str] = Field(default_factory=list, description="Topics or themes to avoid")
    budget_inr: Optional[int] = Field(default=None, description="Total campaign budget in INR if specified")
    objective: Literal["balanced", "views", "engagement"] = "balanced"
    risk_mode: Literal["balanced", "conservative", "upside"] = "balanced"
    clarifying_question: Optional[str] = Field(
        default=None,
        description="Set ONLY if missing info materially changes the plan (e.g. budget completely omitted)",
    )


class PushbackAction(BaseModel):
    action: Literal[
        "cut_budget",
        "explain_creator",
        "swap_or_exclude_creator",
        "change_risk",
        "change_objective",
        "new_campaign",
        "reset",
    ]
    budget_inr: Optional[int] = None
    creator_id: Optional[str] = None
    swap_mode: Optional[Literal["exclude", "include", "swap"]] = None
    risk_mode: Optional[Literal["balanced", "conservative", "upside"]] = None
    objective: Optional[Literal["balanced", "views", "engagement"]] = None
    new_prompt: Optional[str] = None


class GroundedNarrative(BaseModel):
    strategy_takeaway: str
    response_message: str


_CREATOR_ID_RE = re.compile(r"\bCreator_\d+\b", re.IGNORECASE)


def parse_inr_amount(text: str) -> int | None:
    """Parse INR amounts from plain text (supports ₹10,00,000, 6L, 6 lakh, 1.2 cr, 50k)."""
    if not text:
        return None
    # Match lakh / cr / k first
    m_unit = re.search(
        r"(?:₹|rs\.?|inr)?\s*(\d+(?:,\d+)*(?:\.\d+)?)\s*(crore|cr|lakhs|lakh|lac|l|k)\b",
        text,
        re.IGNORECASE,
    )
    if m_unit:
        num = float(m_unit.group(1).replace(",", ""))
        unit = m_unit.group(2).lower()
        if unit in ("crore", "cr"):
            return int(round(num * 10_000_000))
        if unit in ("lakhs", "lakh", "lac", "l"):
            return int(round(num * 100_000))
        if unit == "k":
            return int(round(num * 1_000))

    # Match explicit currency numbers or large comma-formatted numbers
    m_curr = re.search(
        r"(?:₹|rs\.?|inr)\s*(\d[\d,]*)",
        text,
        re.IGNORECASE,
    )
    if m_curr:
        val = int(m_curr.group(1).replace(",", ""))
        if val >= 1000:
            return val

    m_big = re.search(r"\b(\d{1,3}(?:,\d{2,3})+|\d{5,9})\b", text)
    if m_big:
        val = int(m_big.group(1).replace(",", ""))
        if val >= 5000:
            return val
    return None


def _extract_creator_id(text: str) -> str | None:
    m = re.search(r"\bcreator[_\s-]?(\d{1,4})\b", text, re.IGNORECASE)
    if not m:
        return None
    num = int(m.group(1))
    return f"Creator_{num:03d}"


def _infer_topics_deterministic(text: str) -> list[str]:
    low = text.lower()
    topics: list[str] = []
    keyword_map = [
        (("sunscreen", "spf", "skincare", "serum", "cleanser", "moisturizer", "beauty", "cosmetic", "acne"), "skincare_beauty"),
        (("college", "student", "campus", "hostel", "dorm", "university", "fresher", "youth"), "college_lifestyle"),
        (("laptop", "keyboard", "tech", "gadget", "phone", "coding", "developer", "software", "ai", "monitor"), "tech_gadgets"),
        (("upi", "finance", "budget", "bank", "credit", "saving", "invest", "fintech", "sip", "loan"), "personal_finance"),
        (("fitness", "workout", "gym", "protein", "run", "running", "nutrition", "health", "yoga"), "fitness_wellness"),
    ]
    for keys, niche in keyword_map:
        if any(re.search(rf"\b{re.escape(k)}\b", low) for k in keys):
            topics.append(niche)
    for extra in ("sunscreen", "spf", "skincare", "college", "budgeting", "keyboard", "laptop", "fitness"):
        if re.search(rf"\b{re.escape(extra)}\b", low) and extra not in topics:
            topics.append(extra)
    return topics or ["college_lifestyle"]


def _infer_product_and_audience(text: str) -> tuple[str, str]:
    low = text.lower()
    product = "New brand launch"
    for candidate, label in [
        ("sunscreen", "Sunscreen"),
        ("skincare", "Skincare line"),
        ("budgeting app", "Student budgeting app"),
        ("fintech", "Fintech app"),
        ("upi", "UPI savings app"),
        ("keyboard", "Mechanical keyboard"),
        ("laptop", "Student laptop"),
        ("protein", "Nutrition & protein supplement"),
        ("fitness app", "Fitness app"),
    ]:
        if candidate in low:
            product = label
            break
    else:
        # Take clean short phrase
        cleaned = re.sub(r"(?:with|and\s+we\s+have|budget).*$", "", text, flags=re.IGNORECASE).strip()
        if 4 <= len(cleaned) <= 70:
            product = cleaned

    audience = "Indian young adults"
    for aud_key, aud_label in [
        ("college student", "college students"),
        ("college", "college students"),
        ("student", "students"),
        ("developer", "software developers"),
        ("coder", "students and developers"),
        ("runner", "runners & fitness enthusiasts"),
        ("gen z", "Gen Z consumers"),
    ]:
        if aud_key in low:
            audience = aud_label
            break
    return product, audience


def deterministic_parse_goal(prompt_text: str) -> ParsedCampaignGoal:
    """Deterministic fallback goal parser using regex & keyword rules."""
    budget = parse_inr_amount(prompt_text)
    low = prompt_text.lower()

    objective: Literal["balanced", "views", "engagement"] = "balanced"
    if any(w in low for w in ("engagement", "comments", "likes", "community", "interaction")):
        objective = "engagement"
    elif any(w in low for w in ("maximum reach", "max views", "most views", "awareness", "impressions")):
        objective = "views"

    risk_mode: Literal["balanced", "conservative", "upside"] = "balanced"
    if any(w in low for w in ("safe", "safer", "conservative", "low risk", "cautious")):
        risk_mode = "conservative"
    elif any(w in low for w in ("upside", "aggressive", "high risk", "bold")):
        risk_mode = "upside"

    avoid_topics: list[str] = ["skin whitening", "bleach cream", "gambling", "betting"]
    m_avoid = re.search(r"(?:avoid|no|exclude)\s+([a-zA-Z0-9,\s/-]{3,40})", low)
    if m_avoid:
        snippet = m_avoid.group(1).strip()
        if "creator_" not in snippet:
            avoid_topics.extend([p.strip() for p in re.split(r",|and", snippet) if len(p.strip()) >= 3][:3])

    product, audience = _infer_product_and_audience(prompt_text)
    topics = _infer_topics_deterministic(prompt_text)

    clarifying = None
    if budget is None:
        clarifying = (
            "What total budget (in ₹) should we allocate? I've generated an initial "
            "₹10,00,000 baseline plan below — share your budget to recalculate immediately."
        )

    return ParsedCampaignGoal(
        product=product,
        target_audience=audience,
        inferred_topics=topics,
        avoid_topics=list(dict.fromkeys(avoid_topics)),
        budget_inr=budget,
        objective=objective,
        risk_mode=risk_mode,
        clarifying_question=clarifying,
    )


def deterministic_route_pushback(message: str) -> PushbackAction:
    """Deterministic fallback router for manager pushback turns."""
    low = message.lower().strip()
    cid = _extract_creator_id(message)
    budget = parse_inr_amount(message)

    if any(k in low for k in ("reset", "start over", "original plan", "undo all")):
        return PushbackAction(action="reset")

    if cid is not None:
        if any(k in low for k in ("why not", "what about", "explain", "missed", "skipped", "rejected")):
            return PushbackAction(action="explain_creator", creator_id=cid)
        if any(k in low for k in ("drop", "remove", "exclude", "ban", "cut creator", "don't use", "dont use")):
            return PushbackAction(action="swap_or_exclude_creator", creator_id=cid, swap_mode="exclude")
        if any(k in low for k in ("swap", "replace")):
            return PushbackAction(action="swap_or_exclude_creator", creator_id=cid, swap_mode="swap")
        if any(k in low for k in ("include", "add", "back", "use", "try", "force")):
            return PushbackAction(action="swap_or_exclude_creator", creator_id=cid, swap_mode="include")
        return PushbackAction(action="explain_creator", creator_id=cid)

    if budget is not None and any(
        k in low for k in ("budget", "cut", "reduce", "increase", "set", "cap", "₹", "rs", "lakh", "l", "spend", "have")
    ):
        # If message looks like a whole new product launch + budget, route to new_campaign only if explicitly stated
        if any(k in low for k in ("launch", "launching", "new campaign")):
            return PushbackAction(action="new_campaign", new_prompt=message, budget_inr=budget)
        return PushbackAction(action="cut_budget", budget_inr=budget)

    if any(k in low for k in ("safe", "safer", "conservative", "lower risk", "risk-averse", "cautious")):
        return PushbackAction(action="change_risk", risk_mode="conservative")
    if any(k in low for k in ("upside", "aggressive", "bolder", "higher risk", "max upside")):
        return PushbackAction(action="change_risk", risk_mode="upside")
    if "balanced risk" in low or "moderate risk" in low:
        return PushbackAction(action="change_risk", risk_mode="balanced")

    if any(k in low for k in ("engagement", "comments", "likes", "interaction")):
        return PushbackAction(action="change_objective", objective="engagement")
    if any(k in low for k in ("views", "reach", "impressions", "eyeballs")):
        return PushbackAction(action="change_objective", objective="views")
    if "balanced" in low:
        return PushbackAction(action="change_objective", objective="balanced")

    if budget is not None:
        return PushbackAction(action="cut_budget", budget_inr=budget)

    return PushbackAction(action="new_campaign", new_prompt=message)


def _collect_allowed_numbers(obj: Any, acc: set[float]) -> None:
    """Recursively gather all numeric scalars and human-readable scaled variants from payload."""
    if isinstance(obj, bool):
        return
    if isinstance(obj, (int, float)):
        val = float(obj)
        acc.add(val)
        acc.add(abs(val))
        acc.add(round(val))
        acc.add(round(abs(val)))
        acc.add(round(abs(val), 1))
        acc.add(round(abs(val), 2))
        # Scaled variants (K, L, M, %)
        for div in (1_000.0, 100_000.0, 1_000_000.0, 10_000_000.0):
            scaled = abs(val) / div
            acc.add(round(scaled, 1))
            acc.add(round(scaled, 2))
            acc.add(float(int(round(scaled))))
        return
    if isinstance(obj, dict):
        for v in obj.values():
            _collect_allowed_numbers(v, acc)
    elif isinstance(obj, (list, tuple)):
        for item in obj:
            _collect_allowed_numbers(item, acc)
    elif isinstance(obj, str):
        cleaned = _CREATOR_ID_RE.sub(" ", obj)
        for m in re.finditer(r"\d+(?:,\d+)*(?:\.\d+)?", cleaned):
            try:
                val = float(m.group(0).replace(",", ""))
                acc.add(val)
                acc.add(round(val, 1))
            except ValueError:
                pass


def verify_numeric_grounding(
    text: str,
    allowed_payload: Any,
    extra_user_text: str = "",
) -> tuple[bool, list[str]]:
    """
    Validate that every numeric token in LLM prose appears in `allowed_payload` or `extra_user_text`.

    Ignores Creator_XXX identifier digits. Returns `(is_grounded, ungrounded_tokens)`.
    """
    allowed: set[float] = {0.0, 1.0, 2.0, 3.0, 80.0}  # 80% conformal level + small post counts
    _collect_allowed_numbers(allowed_payload, allowed)
    if extra_user_text:
        _collect_allowed_numbers(extra_user_text, allowed)
        parsed_b = parse_inr_amount(extra_user_text)
        if parsed_b is not None:
            _collect_allowed_numbers(parsed_b, allowed)

    scrubbed = _CREATOR_ID_RE.sub(" ", text or "")
    ungrounded: list[str] = []

    # Check scaled numbers first (e.g. ₹10L, 1.2M, 450K)
    consumed_spans: list[tuple[int, int]] = []
    for m in re.finditer(r"(?:₹|rs\.?|inr)?\s*(\d+(?:,\d+)*(?:\.\d+)?)\s*(crore|cr|lakhs|lakh|lac|l|m|k)\b", scrubbed, re.IGNORECASE):
        consumed_spans.append(m.span())
        num = float(m.group(1).replace(",", ""))
        unit = m.group(2).lower()
        mult = 1.0
        if unit in ("crore", "cr"):
            mult = 10_000_000.0
        elif unit in ("lakhs", "lakh", "lac", "l"):
            mult = 100_000.0
        elif unit == "m":
            mult = 1_000_000.0
        elif unit == "k":
            mult = 1_000.0
        val_full = num * mult
        if not (_matches_allowed(num, allowed) or _matches_allowed(val_full, allowed)):
            ungrounded.append(m.group(0).strip())

    # Check remaining numeric tokens outside already-checked scaled spans
    for m in re.finditer(r"(?:₹|rs\.?)?\s*\d+(?:,\d+)*(?:\.\d+)?%?", scrubbed, re.IGNORECASE):
        s, e = m.span()
        if any(cs <= s and e <= ce for cs, ce in consumed_spans):
            continue
        raw = m.group(0).strip()
        num_str = re.sub(r"[^0-9.]", "", raw)
        if not num_str or num_str == ".":
            continue
        val = float(num_str)
        if not _matches_allowed(val, allowed):
            ungrounded.append(raw)

    return (len(ungrounded) == 0), ungrounded


def _matches_allowed(val: float, allowed: set[float]) -> bool:
    for a in allowed:
        tol = 0.02 if abs(a) <= 20 else max(0.5, 0.02 * abs(a))
        if abs(val - a) <= tol:
            return True
    return False


def build_deterministic_plan_narrative(
    goal: ParsedCampaignGoal,
    plan: dict[str, Any],
    action_note: str | None = None,
) -> GroundedNarrative:
    """Create crisp colleague-style grounded narrative strictly from optimizer payload."""
    sel = plan["selected_creators"]
    if not sel:
        return GroundedNarrative(
            strategy_takeaway="No creators satisfied all brand-fit and budget constraints; widen budget or relax exclusions.",
            response_message="I couldn't place any creators within the current constraints. Try adjusting the budget or inclusions.",
        )

    n_sel = len(sel)
    total_posts = sum(int(s["posts"]) for s in sel)
    rising_cnt = sum(1 for s in sel if s["trend_label"] == "Rising")
    conflict_cnt = sum(1 for s in sel if s.get("agent_conflict"))

    pick_word = "pick rides" if rising_cnt == 1 else "picks ride"
    cap_word = "cap" if conflict_cnt == 1 else "caps"
    creator_word = "creator" if n_sel == 1 else "creators"
    post_word = "post" if total_posts == 1 else "posts"

    takeaway = (
        f"{n_sel} {creator_word} ({total_posts} {post_word}) · {format_inr(plan['total_allocated_inr'])} "
        f"of {format_inr(plan['budget_inr'])} ({plan['utilization_pct']:.1f}%) · "
        f"{format_in(plan['total_pred_views_median'])} median views."
    )

    if action_note:
        msg = action_note
    else:
        top = sel[0]
        top_post_word = "post" if top["posts"] == 1 else "posts"
        msg = (
            f"Allocated {format_inr(plan['total_allocated_inr'])} across {n_sel} {creator_word} for {goal.product}; "
            f"top share to {top['creator_id']} ({top['posts']} {top_post_word}, {format_inr(top['total_cost_inr'])})."
        )
    return GroundedNarrative(strategy_takeaway=takeaway, response_message=msg)


class LLMOrchestrator:
    """Handles structured Gemini calls with automatic numeric guardrails & deterministic fallback."""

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

    @property
    def has_live_client(self) -> bool:
        return self._client is not None

    def parse_goal(self, prompt_text: str) -> tuple[ParsedCampaignGoal, str]:
        """Parse plain-English campaign prompt into structured goal; returns `(goal, llm_mode)`."""
        fallback = deterministic_parse_goal(prompt_text)
        if not self._client:
            return fallback, "fallback"

        try:
            from google.genai import types

            sys_prompt = (
                "Extract structured campaign parameters from the brand manager's brief. "
                "Map inferred_topics using relevant tags such as skincare_beauty, college_lifestyle, "
                "tech, finance, fitness plus key product terms. Convert Indian formats like 10L / 10 lakh "
                "to integer INR (1000000). Set clarifying_question ONLY if missing info materially changes "
                "the plan (e.g., budget completely omitted); otherwise set clarifying_question to null."
            )
            resp = self._client.models.generate_content(
                model=self.model_name,
                contents=f"{sys_prompt}\n\nBrief: {prompt_text}",
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=ParsedCampaignGoal,
                ),
            )
            parsed = ParsedCampaignGoal.model_validate_json(resp.text)
            if parsed.budget_inr is None and fallback.budget_inr is not None:
                parsed.budget_inr = fallback.budget_inr
                parsed.clarifying_question = None
            if not parsed.inferred_topics:
                parsed.inferred_topics = fallback.inferred_topics
            if not parsed.avoid_topics:
                parsed.avoid_topics = fallback.avoid_topics
            if parsed.budget_inr is None and not parsed.clarifying_question:
                parsed.clarifying_question = fallback.clarifying_question
            return parsed, "gemini"
        except Exception:  # noqa: BLE001
            return fallback, "fallback"

    def route_pushback(self, message: str, known_creators: list[str]) -> tuple[PushbackAction, str]:
        """Route a conversational pushback message into a deterministic action; returns `(action, llm_mode)`."""
        fallback = deterministic_route_pushback(message)
        if not self._client:
            return fallback, "fallback"

        try:
            from google.genai import types

            sys_prompt = (
                "Classify the brand manager's refinement message into one deterministic action. "
                "Available actions: cut_budget, explain_creator, swap_or_exclude_creator, "
                "change_risk, change_objective, new_campaign, reset. "
                "Rules: Use explain_creator when asking why a creator was or wasn't chosen "
                "(e.g. 'Why not Creator_X?', 'What about Creator_X?', 'Explain Creator_X'). "
                "Use swap_or_exclude_creator ONLY when explicitly told to add/include/force, "
                "swap/replace, or drop/exclude/remove a creator. "
                f"Known creator IDs include: {', '.join(known_creators[:30])}."
            )
            resp = self._client.models.generate_content(
                model=self.model_name,
                contents=f"{sys_prompt}\n\nMessage: {message}",
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=PushbackAction,
                ),
            )
            action = PushbackAction.model_validate_json(resp.text)
            # Sanity preserve regex-detected creator ID or budget if model missed it
            if action.creator_id is None and fallback.creator_id is not None:
                action.creator_id = fallback.creator_id
            if action.action == "cut_budget" and action.budget_inr is None and fallback.budget_inr is not None:
                action.budget_inr = fallback.budget_inr
            low = message.lower()
            if (
                fallback.action == "explain_creator"
                and action.action == "swap_or_exclude_creator"
                and not any(
                    k in low
                    for k in ("swap", "replace", "drop", "remove", "exclude", "include", "force", "add ")
                )
            ):
                action.action = "explain_creator"
                action.swap_mode = None
            return action, "gemini"
        except Exception:  # noqa: BLE001
            return fallback, "fallback"

    def explain_with_guardrail(
        self,
        goal: ParsedCampaignGoal,
        plan: dict[str, Any],
        user_text: str,
        action_note: str | None = None,
        candidate_override: GroundedNarrative | None = None,
    ) -> tuple[GroundedNarrative, str, bool]:
        """
        Produce grounded narrative and verify ALL numbers against optimizer payload.

        Returns `(narrative, llm_mode, guardrail_triggered)`.
        """
        deterministic = build_deterministic_plan_narrative(goal, plan, action_note=action_note)

        if candidate_override is not None:
            combined = f"{candidate_override.strategy_takeaway} {candidate_override.response_message}"
            ok, _ = verify_numeric_grounding(combined, plan, extra_user_text=user_text)
            if not ok:
                return deterministic, "fallback", True
            return candidate_override, "gemini", False

        if not self._client:
            return deterministic, "fallback", False

        try:
            from google.genai import types

            compact_payload = {
                "budget_inr": plan["budget_inr"],
                "total_allocated_inr": plan["total_allocated_inr"],
                "utilization_pct": plan["utilization_pct"],
                "objective": plan["objective"],
                "risk_mode": plan["risk_mode"],
                "total_pred_views_low": plan["total_pred_views_low"],
                "total_pred_views_median": plan["total_pred_views_median"],
                "total_pred_views_high": plan["total_pred_views_high"],
                "total_pred_eng_median": plan["total_pred_eng_median"],
                "top_runner_up_id": plan.get("top_runner_up_id"),
                "action_note": action_note,
                "selected_creators": [
                    {
                        "creator_id": s["creator_id"],
                        "posts": s["posts"],
                        "total_cost_inr": s["total_cost_inr"],
                        "pred_views_median": s["total_pred_views_median"],
                        "trend_label": s["trend_label"],
                        "trend_growth_pct": s["trend_growth_pct"],
                        "has_conflict": bool(s.get("agent_conflict")),
                    }
                    for s in plan["selected_creators"]
                ],
            }
            prompt = (
                "Write a concise colleague-style summary of this creator campaign plan. "
                "STRICT RULE: Use ONLY numbers present in the JSON payload below (or user prompt). "
                "Never invent or estimate any rupee figure, percentage, or view count.\n\n"
                f"User input: {user_text}\n"
                f"JSON payload: {json.dumps(compact_payload)}"
            )
            resp = self._client.models.generate_content(
                model=self.model_name,
                contents=prompt,
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=GroundedNarrative,
                ),
            )
            cand = GroundedNarrative.model_validate_json(resp.text)
            ok, _ = verify_numeric_grounding(
                f"{cand.strategy_takeaway} {cand.response_message}",
                plan,
                extra_user_text=user_text,
            )
            if not ok:
                return deterministic, "gemini", True
            return cand, "gemini", False
        except Exception:  # noqa: BLE001
            return deterministic, "fallback", False
