"""Pydantic v2 API schemas for Spend It Right."""

from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import BaseModel, Field


class HealthResponse(BaseModel):
    status: str
    data_mode: str
    is_bootstrap: bool
    llm_mode: str
    gemini_model: str
    cutoff_date: str
    total_creators: int
    total_posts: int
    model_type: str
    is_simulated_price: bool = True


class PresetPrompt(BaseModel):
    id: str
    title: str
    prompt: str
    tag: str


class CreatePlanRequest(BaseModel):
    prompt: str = Field(..., min_length=3, max_length=2000)
    session_id: Optional[str] = None


class RefinePlanRequest(BaseModel):
    session_id: str = Field(..., min_length=1)
    message: str = Field(..., min_length=1, max_length=2000)
    fallback_prompt: Optional[str] = None


class ApprovePlanRequest(BaseModel):
    session_id: str = Field(..., min_length=1)


class PlanDiff(BaseModel):
    budget_changed: Optional[dict[str, int]] = None
    risk_changed: Optional[dict[str, str]] = None
    objective_changed: Optional[dict[str, str]] = None
    added_creators: list[str] = Field(default_factory=list)
    dropped_creators: list[dict[str, Any]] = Field(default_factory=list)
    updated_creators: list[dict[str, Any]] = Field(default_factory=list)
    comparison_rows: list[dict[str, Any]] = Field(default_factory=list)
    summary_bullets: list[str] = Field(default_factory=list)


class PlanResponse(BaseModel):
    session_id: str
    data_mode: str
    is_bootstrap: bool
    llm_mode: Literal["gemini", "fallback"]
    guardrail_triggered: bool = False
    cutoff_date: str
    parsed_goal: dict[str, Any]
    clarifying_question: Optional[str] = None
    is_provisional_budget: bool = False
    strategy_takeaway: str
    response_message: str
    action_executed: str
    diff: Optional[PlanDiff] = None
    plan: dict[str, Any]
    history: list[dict[str, Any]] = Field(default_factory=list)


class ApproveResponse(BaseModel):
    session_id: str
    approved_at: str
    data_mode: str
    is_bootstrap: bool
    is_simulated_price: bool = True
    markdown_brief: str
    json_brief: dict[str, Any]


class CreatorDiagnosticResponse(BaseModel):
    creator_id: str
    data_mode: str
    cutoff_date: str
    primary_niche: str
    primary_format: str
    pre_cutoff_post_count: int
    pre_cutoff_median_views: float
    pre_cutoff_median_eng_rate: float
    simulated_fee_per_post_inr: int
    is_simulated_price: bool = True
    subscriber_count_snapshot: int
    static_snapshot_caveat: str
    recent_posts_sample: list[dict[str, Any]]
    campaign_context: Optional[dict[str, Any]] = None


class AuthCredentialsRequest(BaseModel):
    email: str = Field(..., min_length=1, max_length=254)
    password: str = Field(..., min_length=1, max_length=200)


class BiometricRegisterRequest(BaseModel):
    credential_id: str = Field(..., min_length=4, max_length=512)
    label: str = Field(default="Platform Passkey", max_length=120)
    authenticator_attachment: str = Field(default="platform", max_length=40)
    public_key_b64: Optional[str] = None
    rp_id: Optional[str] = Field(default=None, max_length=255)
    origin: Optional[str] = Field(default=None, max_length=512)


class BiometricLoginRequest(BaseModel):
    email: str = Field(..., min_length=1, max_length=254)
    credential_id: str = Field(..., min_length=4, max_length=512)
    rp_id: Optional[str] = Field(default=None, max_length=255)
    origin: Optional[str] = Field(default=None, max_length=512)


class AuthResponse(BaseModel):
    token: str
    user: dict[str, Any]


class MayaChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=1500)
    history: list[dict[str, str]] = Field(default_factory=list)
    active_page: str = "new"
    plan_summary: Optional[dict[str, Any]] = None
    evidence_summary: Optional[dict[str, Any]] = None


class MayaChatResponse(BaseModel):
    reply: str
    suggested_page: Optional[str] = None
    suggested_label: Optional[str] = None
    llm_mode: Literal["gemini", "fallback"] = "fallback"
    guardrail_triggered: bool = False
