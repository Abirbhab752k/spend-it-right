"""FastAPI application for Spend It Right."""

from __future__ import annotations

import os
import re
from functools import lru_cache

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from agents.maya_assistant import MayaAssistant
from backend.auth import AuthManager, AuthValidationError
from backend.schemas import (
    ApprovePlanRequest,
    ApproveResponse,
    AuthCredentialsRequest,
    AuthResponse,
    BiometricLoginRequest,
    BiometricRegisterRequest,
    CreatePlanRequest,
    CreatorDiagnosticResponse,
    HealthResponse,
    MayaChatRequest,
    MayaChatResponse,
    PlanResponse,
    PresetPrompt,
    RefinePlanRequest,
)
from backend.state import CampaignEngine
from data_pipeline.schema import CHARTS_DIR

load_dotenv()


@lru_cache(maxsize=1)
def get_engine() -> CampaignEngine:
    return CampaignEngine()


@lru_cache(maxsize=1)
def get_auth() -> AuthManager:
    return AuthManager()


@lru_cache(maxsize=1)
def get_maya() -> MayaAssistant:
    return MayaAssistant()


def _extract_bearer_token(authorization: str | None) -> str:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="Missing or invalid Authorization header.")
    return authorization.split(" ", 1)[1].strip()


def _parse_allowed_origins() -> tuple[list[str], str | None]:
    origins_raw = os.getenv(
        "ALLOWED_ORIGINS",
        "http://localhost:5173,http://127.0.0.1:5173,http://localhost:4173,http://127.0.0.1:4173",
    )
    allowed_origins = [o.strip().rstrip("/") for o in origins_raw.split(",") if o.strip()]
    origin_regex = os.getenv("ALLOWED_ORIGIN_REGEX", "").strip() or None
    return allowed_origins, origin_regex


def _validate_webauthn_origin(
    header_origin: str | None,
    payload_origin: str | None,
    allowed_origins: list[str],
    origin_regex: str | None,
) -> None:
    """Validate browser Origin against ALLOWED_ORIGINS / ALLOWED_ORIGIN_REGEX when supplied."""
    candidate = (header_origin or payload_origin or "").strip().rstrip("/")
    if not candidate:
        return
    if "*" in allowed_origins or candidate in allowed_origins:
        return
    if origin_regex and re.fullmatch(origin_regex, candidate):
        return
    raise HTTPException(
        status_code=403,
        detail="Origin is not allowed for passkey operations. Configure ALLOWED_ORIGINS on the backend.",
    )


def create_app() -> FastAPI:
    app = FastAPI(
        title="Spend It Right — AI Creator Campaign Co-Pilot",
        version="1.0.0",
        description="Unified creator campaign planning backed by past-only quantile ML, Trend Scout, Campaign Auditor, and deterministic MILP optimization.",
    )

    allowed_origins, origin_regex = _parse_allowed_origins()
    app.add_middleware(
        CORSMiddleware,
        allow_origins=allowed_origins,
        allow_origin_regex=origin_regex,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/")
    def root() -> dict[str, str]:
        return {"status": "ok", "docs": "/docs", "health": "/api/health"}

    if CHARTS_DIR.exists():
        app.mount("/api/charts", StaticFiles(directory=str(CHARTS_DIR)), name="charts")

    @app.get("/api/health", response_model=HealthResponse)
    def health() -> HealthResponse:
        eng = get_engine()
        get_auth()
        return HealthResponse(
            status="ok",
            data_mode=eng.data_mode,
            is_bootstrap=eng.is_bootstrap,
            llm_mode="gemini" if eng.llm.has_live_client else "fallback",
            gemini_model=eng.llm.model_name,
            cutoff_date=eng.cutoff_date,
            total_creators=len(eng.creators_df),
            total_posts=len(eng.posts_df),
            model_type=eng.intel_meta.get("model_type", "HistGradientBoostingRegressor"),
            is_simulated_price=True,
        )

    @app.get("/api/presets", response_model=list[PresetPrompt])
    def presets() -> list[PresetPrompt]:
        return [
            PresetPrompt(
                id="sunscreen_10l",
                title="Sunscreen for College Students",
                prompt="We are launching a sunscreen for college students and we have ₹10,00,000",
                tag="₹10,00,000 · Skincare + Campus",
            ),
            PresetPrompt(
                id="fintech_8l",
                title="Student UPI & Savings App",
                prompt="We are launching a zero-fee student UPI budgeting app and have ₹8,00,000 focused on engagement",
                tag="₹8,00,000 · Fintech + Engagement",
            ),
            PresetPrompt(
                id="keyboard_12l",
                title="Developer Mechanical Keyboard",
                prompt="Launching an affordable wireless mechanical keyboard for coding students with ₹12,00,000",
                tag="₹12,00,000 · Tech + Setup",
            ),
        ]

    @app.post("/api/plan/create", response_model=PlanResponse)
    def create_plan(req: CreatePlanRequest) -> PlanResponse:
        eng = get_engine()
        res = eng.create_plan(prompt=req.prompt, session_id=req.session_id)
        return PlanResponse(**res)

    @app.post("/api/plan/refine", response_model=PlanResponse)
    def refine_plan(req: RefinePlanRequest) -> PlanResponse:
        eng = get_engine()
        try:
            res = eng.refine_plan(
                session_id=req.session_id,
                message=req.message,
                fallback_prompt=req.fallback_prompt,
            )
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return PlanResponse(**res)

    @app.post("/api/plan/approve", response_model=ApproveResponse)
    def approve_plan(req: ApprovePlanRequest) -> ApproveResponse:
        eng = get_engine()
        try:
            res = eng.approve_plan(session_id=req.session_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return ApproveResponse(**res)

    @app.get("/api/creators/{creator_id}", response_model=CreatorDiagnosticResponse)
    def get_creator(creator_id: str, session_id: str | None = None) -> CreatorDiagnosticResponse:
        eng = get_engine()
        try:
            res = eng.get_creator_diagnostic(creator_id=creator_id, session_id=session_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return CreatorDiagnosticResponse(**res)

    @app.get("/api/evidence")
    def get_evidence() -> dict:
        eng = get_engine()
        try:
            return eng.get_evidence()
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.get("/api/trends-audit")
    def get_trends_audit(session_id: str | None = None) -> dict:
        eng = get_engine()
        return eng.get_trends_and_audit(session_id=session_id)

    # --- Auth & WebAuthn Credential Binding ---

    @app.post("/api/auth/signup", response_model=AuthResponse)
    def auth_signup(
        req: AuthCredentialsRequest,
        auth: AuthManager = Depends(get_auth),
    ) -> AuthResponse:
        try:
            res = auth.signup(req.email, req.password)
        except AuthValidationError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except FileExistsError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        return AuthResponse(**res)

    @app.post("/api/auth/login", response_model=AuthResponse)
    def auth_login(
        req: AuthCredentialsRequest,
        auth: AuthManager = Depends(get_auth),
    ) -> AuthResponse:
        try:
            res = auth.login(req.email, req.password)
        except AuthValidationError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except PermissionError as exc:
            raise HTTPException(status_code=401, detail=str(exc)) from exc
        return AuthResponse(**res)

    @app.post("/api/auth/logout")
    def auth_logout(
        authorization: str | None = Header(default=None),
        auth: AuthManager = Depends(get_auth),
    ) -> dict:
        if authorization and authorization.lower().startswith("bearer "):
            auth.logout(authorization.split(" ", 1)[1].strip())
        return {"status": "signed_out"}

    @app.get("/api/auth/me")
    def auth_me(
        authorization: str | None = Header(default=None),
        auth: AuthManager = Depends(get_auth),
    ) -> dict:
        token = _extract_bearer_token(authorization)
        try:
            return {"user": auth.get_current_user(token)}
        except PermissionError as exc:
            raise HTTPException(status_code=401, detail=str(exc)) from exc

    @app.post("/api/auth/biometric/register")
    def biometric_register(
        req: BiometricRegisterRequest,
        origin: str | None = Header(default=None),
        authorization: str | None = Header(default=None),
        auth: AuthManager = Depends(get_auth),
    ) -> dict:
        _validate_webauthn_origin(origin, req.origin, allowed_origins, origin_regex)
        token = _extract_bearer_token(authorization)
        try:
            return auth.register_biometric(
                token=token,
                credential_id=req.credential_id,
                label=req.label,
                authenticator_attachment=req.authenticator_attachment,
                public_key_b64=req.public_key_b64,
                rp_id=req.rp_id,
                origin=req.origin or origin,
            )
        except AuthValidationError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except PermissionError as exc:
            raise HTTPException(status_code=401, detail=str(exc)) from exc

    @app.post("/api/auth/biometric/login", response_model=AuthResponse)
    def biometric_login(
        req: BiometricLoginRequest,
        origin: str | None = Header(default=None),
        auth: AuthManager = Depends(get_auth),
    ) -> AuthResponse:
        _validate_webauthn_origin(origin, req.origin, allowed_origins, origin_regex)
        try:
            res = auth.biometric_login(email=req.email, credential_id=req.credential_id)
        except AuthValidationError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except PermissionError as exc:
            raise HTTPException(status_code=401, detail=str(exc)) from exc
        return AuthResponse(**res)

    @app.delete("/api/auth/biometric")
    def biometric_remove(
        credential_id: str | None = None,
        authorization: str | None = Header(default=None),
        auth: AuthManager = Depends(get_auth),
    ) -> dict:
        token = _extract_bearer_token(authorization)
        try:
            return auth.remove_biometric(token=token, credential_id=credential_id)
        except PermissionError as exc:
            raise HTTPException(status_code=401, detail=str(exc)) from exc

    # --- Maya AI Guide & Workspace Assistant ---

    @app.post("/api/maya/chat", response_model=MayaChatResponse)
    def maya_chat(
        req: MayaChatRequest,
        maya: MayaAssistant = Depends(get_maya),
    ) -> MayaChatResponse:
        eng = get_engine()
        ev = req.evidence_summary
        if ev is None:
            try:
                ev = eng.get_evidence()
            except FileNotFoundError:
                ev = None
        res = maya.chat(
            message=req.message,
            history=req.history,
            active_page=req.active_page,
            plan_summary=req.plan_summary,
            evidence_summary=ev,
        )
        return MayaChatResponse(**res)

    return app


app = create_app()
