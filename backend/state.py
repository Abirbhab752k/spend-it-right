"""Campaign planning engine, agent pipeline execution, and session state management."""

from __future__ import annotations

import copy
import json
import threading
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from agents.campaign_auditor import CampaignAuditorAgent
from agents.conflict_resolver import resolve_agent_conflicts
from agents.influencer_intel import InfluencerIntelAgent
from agents.llm_orchestrator import (
    LLMOrchestrator,
    ParsedCampaignGoal,
    build_deterministic_plan_narrative,
    verify_numeric_grounding,
)
from agents.optimizer import EvaluatedCreator, optimize_campaign_plan
from agents.trend_scout import TrendScoutAgent
from data_pipeline.schema import ARTIFACTS_DIR, PROCESSED_DIR, REPORTS_DIR, format_in, format_inr

DEFAULT_PROVISIONAL_BUDGET_INR = 1_000_000


@dataclass
class SessionState:
    session_id: str
    original_prompt: str
    original_goal: ParsedCampaignGoal
    current_goal: ParsedCampaignGoal
    is_provisional_budget: bool
    excluded_creators: set[str] = field(default_factory=set)
    forced_creators: set[str] = field(default_factory=set)
    current_plan: dict[str, Any] = field(default_factory=dict)
    previous_plan: dict[str, Any] | None = None
    history: list[dict[str, Any]] = field(default_factory=list)


class CampaignEngine:
    """Thread-safe coordinator binding data, specialist agents, optimizer, and session state."""

    def __init__(
        self,
        processed_dir: Path = PROCESSED_DIR,
        artifacts_dir: Path = ARTIFACTS_DIR,
        reports_dir: Path = REPORTS_DIR,
    ) -> None:
        self.processed_dir = processed_dir
        self.artifacts_dir = artifacts_dir
        self.reports_dir = reports_dir

        self.posts_df = pd.read_csv(processed_dir / "posts.csv")
        self.creators_df = pd.read_csv(processed_dir / "creators.csv")
        self.dataset_meta = json.loads((processed_dir / "dataset_meta.json").read_text(encoding="utf-8"))
        self.intel_meta = json.loads((artifacts_dir / "metadata.json").read_text(encoding="utf-8"))

        self.cutoff_date: str = self.dataset_meta["cutoff_date"]
        self.data_mode: str = self.dataset_meta["data_mode"]
        self.is_bootstrap: bool = bool(self.dataset_meta["is_bootstrap"])

        self.trend_agent = TrendScoutAgent(self.posts_df, self.cutoff_date)
        self.intel_agent = InfluencerIntelAgent(
            bundle_path=artifacts_dir / "intel_bundle.joblib",
            meta_path=artifacts_dir / "metadata.json",
        )
        self.auditor_agent = CampaignAuditorAgent(self.posts_df, self.cutoff_date)
        self.llm = LLMOrchestrator()

        self._sessions: dict[str, SessionState] = {}
        self._lock = threading.Lock()
        self._known_creators = sorted(self.creators_df["creator_id"].astype(str).tolist())

        # Precompute cutoff-invariant Intel & Trend predictions once at startup for sub-100ms responses
        self._base_intel: dict[str, Any] = {}
        self._base_trend: dict[str, Any] = {}
        cutoff_ts = pd.to_datetime(self.cutoff_date, utc=True)
        posts_ts = pd.to_datetime(self.posts_df["published_at"], utc=True)
        pre_cutoff_posts = self.posts_df[posts_ts <= cutoff_ts].copy()
        pre_cutoff_posts["published_at"] = pd.to_datetime(pre_cutoff_posts["published_at"], utc=True)

        for _, crow in self.creators_df.iterrows():
            cid = str(crow["creator_id"])
            niche = str(crow["primary_niche"])
            fmt = str(crow["primary_format"])
            self._base_intel[cid] = self.intel_agent.predict_creator(
                pre_cutoff_posts, cid, niche, fmt, cutoff_date=cutoff_ts
            )
            self._base_trend[cid] = self.trend_agent.assess_creator_trend(cid, niche)

        self._pool_median_views = (
            float(np.median([p.pred_median_views for p in self._base_intel.values()]))
            if self._base_intel
            else 100_000.0
        )

    def evaluate_all_creators(
        self,
        goal: ParsedCampaignGoal,
        forced_creators: set[str] | None = None,
    ) -> list[EvaluatedCreator]:
        """Run Trend Scout, Influencer Intel, Campaign Auditor, and Conflict Resolver across pool."""
        forced = forced_creators or set()
        evaluated: list[EvaluatedCreator] = []
        for _, crow in self.creators_df.iterrows():
            cid = str(crow["creator_id"])
            intel = self._base_intel[cid]
            trend = self._base_trend[cid]
            audit = self.auditor_agent.audit_creator(
                creator_id=cid,
                product=goal.product,
                target_audience=goal.target_audience,
                inferred_topics=goal.inferred_topics,
                avoid_topics=goal.avoid_topics,
            )
            conflict = resolve_agent_conflicts(
                intel=intel,
                trend=trend,
                audit=audit,
                pool_median_views=self._pool_median_views,
                risk_mode=goal.risk_mode,
                forced_include=(cid in forced),
            )
            evaluated.append(
                EvaluatedCreator(
                    creator_id=cid,
                    primary_niche=str(crow["primary_niche"]),
                    primary_format=str(crow["primary_format"]),
                    simulated_fee_per_post_inr=int(crow["simulated_fee_per_post_inr"]),
                    subscriber_count_snapshot=int(crow["subscriber_count_snapshot"]),
                    intel=intel,
                    trend=trend,
                    audit=audit,
                    conflict=conflict,
                )
            )
        return evaluated

    def _run_plan(
        self,
        goal: ParsedCampaignGoal,
        excluded_creators: set[str],
        forced_creators: set[str],
    ) -> dict[str, Any]:
        budget = goal.budget_inr if goal.budget_inr and goal.budget_inr > 0 else DEFAULT_PROVISIONAL_BUDGET_INR
        candidates = self.evaluate_all_creators(goal, forced_creators=forced_creators)
        return optimize_campaign_plan(
            candidates=candidates,
            budget_inr=budget,
            objective=goal.objective,
            risk_mode=goal.risk_mode,
            excluded_creators=excluded_creators,
            forced_creators=forced_creators,
        )

    @staticmethod
    def compute_plan_diff(prev_plan: dict[str, Any] | None, new_plan: dict[str, Any]) -> dict[str, Any] | None:
        if prev_plan is None:
            return None

        prev_map = {s["creator_id"]: s for s in prev_plan["selected_creators"]}
        new_map = {s["creator_id"]: s for s in new_plan["selected_creators"]}

        added = [cid for cid in new_map if cid not in prev_map]
        dropped = [
            {
                "creator_id": cid,
                "previous_posts": prev_map[cid]["posts"],
                "previous_cost_inr": prev_map[cid]["total_cost_inr"],
            }
            for cid in prev_map
            if cid not in new_map
        ]
        updated = []

        for s in new_plan["selected_creators"]:
            cid = s["creator_id"]
            if cid in added:
                s["change_tag"] = "Added"
            elif cid in prev_map:
                p = prev_map[cid]
                if p["posts"] != s["posts"] or p["total_cost_inr"] != s["total_cost_inr"]:
                    tag = "Capped" if s["posts"] < p["posts"] else "Updated"
                    s["change_tag"] = tag
                    updated.append(
                        {
                            "creator_id": cid,
                            "prev_posts": p["posts"],
                            "new_posts": s["posts"],
                            "prev_cost_inr": p["total_cost_inr"],
                            "new_cost_inr": s["total_cost_inr"],
                            "tag": tag,
                        }
                    )
                else:
                    s["change_tag"] = None

        bullets: list[str] = []
        budget_changed = None
        if prev_plan["budget_inr"] != new_plan["budget_inr"]:
            budget_changed = {"from": prev_plan["budget_inr"], "to": new_plan["budget_inr"]}
            bullets.append(
                f"Budget adjusted: {format_inr(prev_plan['budget_inr'])} → {format_inr(new_plan['budget_inr'])}."
            )
        risk_changed = None
        if prev_plan["risk_mode"] != new_plan["risk_mode"]:
            risk_changed = {"from": prev_plan["risk_mode"], "to": new_plan["risk_mode"]}
            bullets.append(f"Risk posture: {prev_plan['risk_mode']} → {new_plan['risk_mode']}.")
        obj_changed = None
        if prev_plan["objective"] != new_plan["objective"]:
            obj_changed = {"from": prev_plan["objective"], "to": new_plan["objective"]}
            bullets.append(f"Objective: {prev_plan['objective']} → {new_plan['objective']}.")
        if added:
            bullets.append(f"Added: {', '.join(added)}.")
        if dropped:
            bullets.append(f"Dropped: {', '.join(d['creator_id'] for d in dropped)}.")
        if updated:
            upd_strs = [
                f"{u['creator_id']} ({u['prev_posts']}→{u['new_posts']} {'post' if u['new_posts'] == 1 else 'posts'})"
                for u in updated
            ]
            bullets.append(f"Adjusted: {', '.join(upd_strs)}.")
        if not bullets:
            bullets.append("Allocations unchanged; diagnostic returned.")

        # Build Before vs. After Diff table rows
        all_ids = sorted(set(prev_map.keys()) | set(new_map.keys()))
        comparison_rows: list[dict[str, Any]] = []
        for cid in all_ids:
            p = prev_map.get(cid)
            n = new_map.get(cid)
            if p and not n:
                status = "Dropped"
            elif n and not p:
                status = "Added"
            elif p and n and n["posts"] < p["posts"]:
                status = "Capped"
            elif p and n and (n["posts"] != p["posts"] or n["total_cost_inr"] != p["total_cost_inr"]):
                status = "Adjusted"
            else:
                status = "Unchanged"
            comparison_rows.append(
                {
                    "creator_id": cid,
                    "niche": (n or p)["primary_niche"],
                    "status": status,
                    "before_posts": p["posts"] if p else 0,
                    "after_posts": n["posts"] if n else 0,
                    "before_cost_inr": p["total_cost_inr"] if p else 0,
                    "after_cost_inr": n["total_cost_inr"] if n else 0,
                    "before_views_median": p["total_pred_views_median"] if p else 0,
                    "after_views_median": n["total_pred_views_median"] if n else 0,
                }
            )
        status_rank = {"Added": 0, "Capped": 1, "Adjusted": 2, "Dropped": 3, "Unchanged": 4}
        comparison_rows.sort(key=lambda r: (status_rank.get(r["status"], 9), -r["after_cost_inr"], -r["before_cost_inr"]))

        return {
            "budget_changed": budget_changed,
            "risk_changed": risk_changed,
            "objective_changed": obj_changed,
            "added_creators": added,
            "dropped_creators": dropped,
            "updated_creators": updated,
            "comparison_rows": comparison_rows,
            "summary_bullets": bullets,
        }

    def create_plan(self, prompt: str, session_id: str | None = None) -> dict[str, Any]:
        sid = session_id or f"sess_{uuid.uuid4().hex[:10]}"
        goal, llm_mode_parse = self.llm.parse_goal(prompt)
        is_provisional = goal.budget_inr is None or goal.budget_inr <= 0
        if is_provisional:
            effective_goal = goal.model_copy(update={"budget_inr": DEFAULT_PROVISIONAL_BUDGET_INR})
        else:
            effective_goal = goal

        plan = self._run_plan(effective_goal, excluded_creators=set(), forced_creators=set())
        narrative, llm_mode_exp, guardrail_triggered = self.llm.explain_with_guardrail(
            goal=effective_goal,
            plan=plan,
            user_text=prompt,
        )
        llm_mode = "gemini" if (llm_mode_parse == "gemini" or llm_mode_exp == "gemini") else "fallback"

        turn_entry = {
            "role": "manager",
            "message": prompt,
            "action": "create_plan",
            "response": narrative.response_message,
            "diff_bullets": [],
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }

        state = SessionState(
            session_id=sid,
            original_prompt=prompt,
            original_goal=effective_goal,
            current_goal=effective_goal.model_copy(deep=True),
            is_provisional_budget=is_provisional,
            current_plan=plan,
            history=[turn_entry],
        )
        with self._lock:
            self._sessions[sid] = state

        return {
            "session_id": sid,
            "data_mode": self.data_mode,
            "is_bootstrap": self.is_bootstrap,
            "llm_mode": llm_mode,
            "guardrail_triggered": guardrail_triggered,
            "cutoff_date": self.cutoff_date,
            "parsed_goal": effective_goal.model_dump(),
            "clarifying_question": goal.clarifying_question,
            "is_provisional_budget": is_provisional,
            "strategy_takeaway": narrative.strategy_takeaway,
            "response_message": narrative.response_message,
            "action_executed": "create_plan",
            "diff": None,
            "plan": plan,
            "history": state.history,
        }

    def refine_plan(
        self,
        session_id: str,
        message: str,
        fallback_prompt: str | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            missing_session = session_id not in self._sessions
        if missing_session:
            if fallback_prompt:
                self.create_plan(fallback_prompt, session_id=session_id)
            else:
                raise KeyError(f"Unknown session_id: {session_id}")
        with self._lock:
            state = copy.deepcopy(self._sessions[session_id])

        action, llm_mode_route = self.llm.route_pushback(message, self._known_creators)
        prev_plan = copy.deepcopy(state.current_plan)
        goal = state.current_goal.model_copy(deep=True)
        action_note: str | None = None
        new_plan = prev_plan
        guardrail_triggered = False
        llm_mode_exp = llm_mode_route

        if action.action == "reset":
            goal = state.original_goal.model_copy(deep=True)
            state.excluded_creators.clear()
            state.forced_creators.clear()
            new_plan = self._run_plan(goal, state.excluded_creators, state.forced_creators)
            action_note = f"Reset to original {format_inr(goal.budget_inr or DEFAULT_PROVISIONAL_BUDGET_INR)} plan."

        elif action.action == "new_campaign":
            return self.create_plan(action.new_prompt or message, session_id=session_id)

        elif action.action == "cut_budget":
            if action.budget_inr and action.budget_inr >= 15000:
                goal.budget_inr = int(action.budget_inr)
                state.is_provisional_budget = False
                new_plan = self._run_plan(goal, state.excluded_creators, state.forced_creators)
                action_note = (
                    f"Recalculated for {format_inr(goal.budget_inr)}: {format_inr(new_plan['total_allocated_inr'])} "
                    f"across {len(new_plan['selected_creators'])} creators "
                    f"({format_in(new_plan['total_pred_views_median'])} median views)."
                )
            else:
                action_note = "Provide a budget of at least ₹15,000 to recalculate."

        elif action.action == "change_risk" and action.risk_mode:
            goal.risk_mode = action.risk_mode
            new_plan = self._run_plan(goal, state.excluded_creators, state.forced_creators)
            action_note = (
                f"Risk set to {goal.risk_mode}: 80% views range "
                f"{format_in(new_plan['total_pred_views_low'])}–{format_in(new_plan['total_pred_views_high'])}."
            )

        elif action.action == "change_objective" and action.objective:
            goal.objective = action.objective
            new_plan = self._run_plan(goal, state.excluded_creators, state.forced_creators)
            action_note = (
                f"Prioritized {goal.objective}: {format_in(new_plan['total_pred_eng_median'])} median engagement, "
                f"{format_in(new_plan['total_pred_views_median'])} median views."
            )

        elif action.action == "swap_or_exclude_creator" and action.creator_id:
            cid = action.creator_id
            if cid not in self._known_creators:
                action_note = f"{cid} not found. Top runner-up: {prev_plan.get('top_runner_up_id')}."
            elif action.swap_mode in ("exclude", "swap"):
                state.excluded_creators.add(cid)
                state.forced_creators.discard(cid)
                new_plan = self._run_plan(goal, state.excluded_creators, state.forced_creators)
                action_note = (
                    f"Excluded {cid}; reallocated {format_inr(new_plan['total_allocated_inr'])} "
                    f"across {len(new_plan['selected_creators'])} creators."
                )
            else:  # include
                state.excluded_creators.discard(cid)
                state.forced_creators.add(cid)
                new_plan = self._run_plan(goal, state.excluded_creators, state.forced_creators)
                in_plan = any(s["creator_id"] == cid for s in new_plan["selected_creators"])
                if in_plan:
                    action_note = f"Included {cid} within {format_inr(goal.budget_inr or DEFAULT_PROVISIONAL_BUDGET_INR)}."
                else:
                    diag = new_plan["rejection_diagnostics"].get(cid, {})
                    action_note = diag.get("reason_text", f"Could not include {cid} under current constraints.")

        elif action.action == "explain_creator" and action.creator_id:
            cid = action.creator_id
            sel_match = next((s for s in prev_plan["selected_creators"] if s["creator_id"] == cid), None)
            if sel_match:
                p_lbl = "post" if sel_match["posts"] == 1 else "posts"
                action_note = (
                    f"{cid} is backed for {sel_match['posts']} {p_lbl} at {format_inr(sel_match['total_cost_inr'])} — "
                    f"{sel_match['rationale_short']}."
                )
            elif cid in prev_plan["rejection_diagnostics"]:
                d = prev_plan["rejection_diagnostics"][cid]
                action_note = (
                    f"{d['reason_text']} (80% band: {format_in(d['pred_views_low'])}–{format_in(d['pred_views_high'])}; "
                    f"{d['prior_topic_posts']} niche posts; audit: {d['audit_status']})."
                )
            else:
                action_note = f"{cid} not found. Top runner-up: {prev_plan.get('top_runner_up_id')}."

        diff = self.compute_plan_diff(prev_plan, new_plan)
        if action.action == "explain_creator" and action_note:
            # Grounded directly on diagnostic JSON
            narrative = build_deterministic_plan_narrative(goal, new_plan, action_note=action_note)
            ok, _ = verify_numeric_grounding(
                f"{narrative.strategy_takeaway} {narrative.response_message}",
                new_plan,
                extra_user_text=message,
            )
            if not ok:
                guardrail_triggered = True
        else:
            narrative, llm_mode_exp, guardrail_triggered = self.llm.explain_with_guardrail(
                goal=goal,
                plan=new_plan,
                user_text=message,
                action_note=action_note,
            )

        llm_mode = "gemini" if (llm_mode_route == "gemini" or llm_mode_exp == "gemini") else "fallback"

        state.current_goal = goal
        state.previous_plan = prev_plan
        state.current_plan = new_plan
        state.history.append(
            {
                "role": "manager",
                "message": message,
                "action": action.action,
                "response": narrative.response_message,
                "diff_bullets": diff["summary_bullets"] if diff else [],
                "timestamp": datetime.now(timezone.utc).isoformat(),
            }
        )

        with self._lock:
            self._sessions[session_id] = state

        return {
            "session_id": session_id,
            "data_mode": self.data_mode,
            "is_bootstrap": self.is_bootstrap,
            "llm_mode": llm_mode,
            "guardrail_triggered": guardrail_triggered,
            "cutoff_date": self.cutoff_date,
            "parsed_goal": goal.model_dump(),
            "clarifying_question": None,
            "is_provisional_budget": state.is_provisional_budget,
            "strategy_takeaway": narrative.strategy_takeaway,
            "response_message": narrative.response_message,
            "action_executed": action.action,
            "diff": diff,
            "plan": new_plan,
            "history": state.history,
        }

    def approve_plan(self, session_id: str) -> dict[str, Any]:
        with self._lock:
            if session_id not in self._sessions:
                raise KeyError(f"Unknown session_id: {session_id}")
            state = self._sessions[session_id]

        plan = state.current_plan
        goal = state.current_goal
        approved_at = datetime.now(timezone.utc).isoformat()

        md_lines = [
            f"# Approved Campaign Brief — {goal.product}",
            "",
            f"- **Approved At:** `{approved_at}`",
            f"- **Target Audience:** {goal.target_audience}",
            f"- **Budget:** {format_inr(plan['total_allocated_inr'])} allocated of {format_inr(plan['budget_inr'])} ({plan['utilization_pct']:.1f}%)",
            f"- **Expected Outcome (80% Calibrated Range):** {format_in(plan['total_pred_views_low'])} – {format_in(plan['total_pred_views_median'])} – {format_in(plan['total_pred_views_high'])} views | {format_in(plan['total_pred_eng_median'])} median engagement",
            f"- **Objective & Risk Mode:** `{plan['objective']}` / `{plan['risk_mode']}`",
            f"- **Data Mode:** `{self.data_mode}` (cutoff `{self.cutoff_date}`) | **Pricing:** Simulated CPM estimates (`is_simulated_price: true`)",
            "",
        ]
        if self.is_bootstrap:
            md_lines.append(
                "> **Bootstrap Notice:** Generated on bootstrap fixture data (`DATA_MODE=bootstrap`). Load real public data before live submission.\n"
            )

        md_lines.append("## Recommended Creator Allocations\n")
        for s in plan["selected_creators"]:
            p_lbl = "post" if s["posts"] == 1 else "posts"
            md_lines.append(
                f"### {s['creator_id']} — {s['posts']} {p_lbl} · {format_inr(s['total_cost_inr'])} ({format_inr(s['simulated_fee_per_post_inr'])}/post simulated)"
            )
            md_lines.append(
                f"- **Niche / Trend:** `{s['primary_niche']}` · {s['trend_label']} ({s['trend_growth_pct']:+.1f}%) · {s['brand_fit_pct']}% fit"
            )
            md_lines.append(
                f"- **Expected Views (80% range):** {format_in(s['total_pred_views_low'])} – {format_in(s['total_pred_views_median'])} – {format_in(s['total_pred_views_high'])}"
            )
            md_lines.append(f"- **Why:** {s['why']}")
            md_lines.append(f"- **Given Up:** {s['what_was_given_up']}")
            md_lines.append(f"- **Could Prove Wrong:** {s['what_could_prove_us_wrong']}")
            if s.get("agent_conflict"):
                md_lines.append(f"- **Agent Conflict Resolved:** {s['agent_conflict']['explanation']}")
            md_lines.append("")

        json_brief = {
            "session_id": session_id,
            "approved_at": approved_at,
            "data_mode": self.data_mode,
            "is_bootstrap": self.is_bootstrap,
            "is_simulated_price": True,
            "cutoff_date": self.cutoff_date,
            "goal": goal.model_dump(),
            "plan": plan,
        }

        return {
            "session_id": session_id,
            "approved_at": approved_at,
            "data_mode": self.data_mode,
            "is_bootstrap": self.is_bootstrap,
            "is_simulated_price": True,
            "markdown_brief": "\n".join(md_lines),
            "json_brief": json_brief,
        }

    def get_creator_diagnostic(self, creator_id: str, session_id: str | None = None) -> dict[str, Any]:
        row = self.creators_df[self.creators_df["creator_id"] == creator_id]
        if row.empty:
            raise KeyError(f"Unknown creator_id: {creator_id}")
        crow = row.iloc[0]

        pre_df = self.posts_df.copy()
        pre_df["published_at_dt"] = pd.to_datetime(pre_df["published_at"], utc=True)
        cutoff_ts = pd.to_datetime(self.cutoff_date, utc=True)
        c_pre = (
            pre_df[(pre_df["creator_id"] == creator_id) & (pre_df["published_at_dt"] <= cutoff_ts)]
            .sort_values("published_at_dt", ascending=False)
            .head(5)
        )
        sample_posts = [
            {
                "post_id": str(r["post_id"]),
                "published_at": str(r["published_at"]),
                "niche": str(r["niche"]),
                "format": str(r["format"]),
                "title": str(r["title"]) if pd.notna(r["title"]) else "",
                "views": int(round(r["views"])),
                "likes": int(round(r["likes"])),
                "comments": int(round(r["comments"])),
            }
            for _, r in c_pre.iterrows()
        ]

        campaign_context = None
        if session_id and session_id in self._sessions:
            plan = self._sessions[session_id].current_plan
            sel = next((s for s in plan["selected_creators"] if s["creator_id"] == creator_id), None)
            if sel:
                campaign_context = {"status": "selected", "details": sel}
            elif creator_id in plan["rejection_diagnostics"]:
                campaign_context = {"status": "not_selected", "details": plan["rejection_diagnostics"][creator_id]}

        return {
            "creator_id": creator_id,
            "data_mode": self.data_mode,
            "cutoff_date": self.cutoff_date,
            "primary_niche": str(crow["primary_niche"]),
            "primary_format": str(crow["primary_format"]),
            "pre_cutoff_post_count": int(crow["pre_cutoff_post_count"]),
            "pre_cutoff_median_views": float(crow["pre_cutoff_median_views"]),
            "pre_cutoff_median_eng_rate": float(crow["pre_cutoff_median_eng_rate"]),
            "simulated_fee_per_post_inr": int(crow["simulated_fee_per_post_inr"]),
            "is_simulated_price": True,
            "subscriber_count_snapshot": int(crow["subscriber_count_snapshot"]),
            "static_snapshot_caveat": self.dataset_meta.get("static_snapshot_caveat", ""),
            "recent_posts_sample": sample_posts,
            "campaign_context": campaign_context,
        }

    def get_evidence(self) -> dict[str, Any]:
        summary_path = self.reports_dir / "eval_summary.json"
        if not summary_path.exists():
            raise FileNotFoundError("eval_summary.json not found. Run `python -m models.evaluate` first.")
        return json.loads(summary_path.read_text(encoding="utf-8"))

    def get_trends_and_audit(self, session_id: str | None = None) -> dict[str, Any]:
        """Return pre-cutoff topic momentum, neutral audit signals, and resolved agent conflicts."""
        with self._lock:
            state = self._sessions.get(session_id) if session_id else None

        if state is not None:
            goal = state.current_goal
            forced = state.forced_creators
            selected_ids = {s["creator_id"]: s for s in state.current_plan.get("selected_creators", [])}
        else:
            goal = ParsedCampaignGoal(
                product="Sunscreen",
                target_audience="college students",
                inferred_topics=["skincare_beauty", "college_lifestyle", "sunscreen"],
                avoid_topics=["skin whitening", "bleach", "gambling", "betting"],
                budget_inr=DEFAULT_PROVISIONAL_BUDGET_INR,
            )
            forced = set()
            selected_ids = {}

        evaluated = self.evaluate_all_creators(goal, forced_creators=forced)

        audit_signals = []
        resolved_conflicts = []
        for c in evaluated:
            if c.audit.audit_status != "clear" or c.audit.off_brand_flags:
                flags_clean = [f.replace("Signal to check:", "Signal to verify:") for f in c.audit.audit_flags]
                if c.audit.off_brand_flags:
                    flags_clean.append(f"Avoided theme match: {', '.join(c.audit.off_brand_flags[:3])}")
                audit_signals.append(
                    {
                        "creator_id": c.creator_id,
                        "primary_niche": c.primary_niche,
                        "audit_status": c.audit.audit_status,
                        "eng_peer_ratio": c.audit.eng_peer_ratio,
                        "view_spike_ratio": c.audit.view_spike_ratio,
                        "signals": flags_clean or ["Signal to verify: peer-metric variance"],
                        "disposition": (
                            "Held out"
                            if not c.conflict.eligible
                            else f"Capped to {c.conflict.max_posts_allowed} post"
                        ),
                    }
                )
            if c.conflict.has_conflict:
                sel = selected_ids.get(c.creator_id)
                resolved_conflicts.append(
                    {
                        "creator_id": c.creator_id,
                        "primary_niche": c.primary_niche,
                        "trend_label": c.trend.label,
                        "trend_growth_pct": c.trend.forecast_growth_pct,
                        "audit_status": c.audit.audit_status,
                        "title": c.conflict.conflict_title or "Constraint Applied",
                        "explanation": c.conflict.conflict_explanation,
                        "rules_triggered": c.conflict.rules_triggered,
                        "eligible": c.conflict.eligible,
                        "max_posts_allowed": c.conflict.max_posts_allowed,
                        "allocated_posts": sel["posts"] if sel else 0,
                    }
                )

        return {
            "data_mode": self.data_mode,
            "is_bootstrap": self.is_bootstrap,
            "cutoff_date": self.cutoff_date,
            "niche_trends": self.trend_agent.get_niche_summary(),
            "topic_trends": self.trend_agent.get_topic_summary()[:12],
            "audit_signals": audit_signals,
            "resolved_conflicts": resolved_conflicts,
        }
