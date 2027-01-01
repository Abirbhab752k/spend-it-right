"""Tests for strict email/password validation, scrypt auth endpoints, WebAuthn bindings, and Maya assistant."""

from __future__ import annotations

import json
import os
from pathlib import Path

from fastapi.testclient import TestClient

from agents.maya_assistant import MayaAssistant
from backend.auth import AuthManager, validate_email_strict, validate_password_strict
from backend.main import app, get_auth, get_maya
from data_pipeline.schema import PRIVATE_MAP_PATH


def test_email_validation_rules() -> None:
    valid_cases = [
        "a@domain.com",
        "ab.cd@sub.example.com",
        "First_Last+tag@Company.COM",
        "user-1@mail-server.co.com",
    ]
    for e in valid_cases:
        ok, err, norm = validate_email_strict(e)
        assert ok is True, f"Expected valid email {e}, got {err}"
        assert norm == e.lower()

    invalid_cases = [
        "",
        "ab cd@company.com",
        " user@company.com",
        ".user@company.com",
        "user.@company.com",
        "a..b@company.com",
        "user@.com",
        "user@domain",
        "user@company.org",
        "user@company.in",
        "user@company.com.",
        "@company.com",
        "user@@company.com",
    ]
    for e in invalid_cases:
        ok, err, _ = validate_email_strict(e)
        assert ok is False, f"Expected invalid email {e}"
        assert err


def test_password_validation_rules() -> None:
    for pw in ("Abcd1@#$", "Abcd@#$x", "Hello_World9", "A1B2C3D4", "@#$12-_@"):
        ok, err = validate_password_strict(pw)
        assert ok is True, f"Expected valid password {pw}, got {err}"

    for pw in (
        "Abc1@#x",       # < 8 chars
        "Abcd 1@#$",     # space
        "Abcd!@#$9",     # disallowed !
        "Abcd%@#$9",     # disallowed %
        "Abcd*@#$9",     # disallowed *
    ):
        ok, err = validate_password_strict(pw)
        assert ok is False, f"Expected invalid password {pw}"
        assert err


def test_vercel_auth_state_uses_writable_tmp_directory(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("VERCEL", "1")
    monkeypatch.setenv("TMPDIR", str(tmp_path))
    monkeypatch.delenv("AUTH_DATA_DIR", raising=False)

    auth = AuthManager()

    assert auth.users_path == tmp_path / "spend-it-right" / "private_users.json"
    assert auth.users_path.exists()
    assert (tmp_path / "spend-it-right" / "private_auth_secret.txt").exists()


def test_auth_signup_login_logout_and_biometric_lifecycle(tmp_path: Path) -> None:
    temp_users = tmp_path / "private_users.json"
    temp_auth = AuthManager(users_path=temp_users)
    app.dependency_overrides[get_auth] = lambda: temp_auth

    try:
        client = TestClient(app)

        # Invalid signup rejected
        r_bad = client.post("/api/auth/signup", json={"email": "bad@domain.org", "password": "Abcd1@#x"})
        assert r_bad.status_code == 422

        r_bad_pw = client.post("/api/auth/signup", json={"email": "maya@company.com", "password": "Abcd!234"})
        assert r_bad_pw.status_code == 422

        # Valid signup
        r_up = client.post("/api/auth/signup", json={"email": "maya@company.com", "password": "Abcd@#$x"})
        assert r_up.status_code == 200
        d_up = r_up.json()
        token = d_up["token"]
        assert d_up["user"]["email"] == "maya@company.com"
        assert d_up["user"]["has_biometric"] is False

        # Password must NEVER be stored plaintext
        raw_store = temp_users.read_text(encoding="utf-8")
        assert "Abcd@#$x" not in raw_store
        assert "$" in json.loads(raw_store)["users"]["maya@company.com"]["password_hash"]

        # Duplicate signup blocked
        r_dup = client.post("/api/auth/signup", json={"email": "maya@company.com", "password": "Abcd@#$x"})
        assert r_dup.status_code == 409

        # Wrong password rejected
        r_wrong = client.post("/api/auth/login", json={"email": "maya@company.com", "password": "WrongPass_"})
        assert r_wrong.status_code == 401

        # Valid login + /api/auth/me
        r_in = client.post("/api/auth/login", json={"email": "maya@company.com", "password": "Abcd@#$x"})
        assert r_in.status_code == 200
        tok2 = r_in.json()["token"]

        r_me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {tok2}"})
        assert r_me.status_code == 200
        assert r_me.json()["user"]["email"] == "maya@company.com"

        # Register WebAuthn credential binding
        r_reg = client.post(
            "/api/auth/biometric/register",
            headers={"Authorization": f"Bearer {tok2}"},
            json={"credential_id": "cred_abc123_xyz", "label": "Mac Touch ID"},
        )
        assert r_reg.status_code == 200
        assert r_reg.json()["user"]["has_biometric"] is True

        # Biometric login succeeds
        r_bio_in = client.post(
            "/api/auth/biometric/login",
            json={"email": "maya@company.com", "credential_id": "cred_abc123_xyz"},
        )
        assert r_bio_in.status_code == 200
        bio_tok = r_bio_in.json()["token"]

        # Remove biometric credential
        r_del = client.delete(
            "/api/auth/biometric",
            params={"credential_id": "cred_abc123_xyz"},
            headers={"Authorization": f"Bearer {bio_tok}"},
        )
        assert r_del.status_code == 200
        assert r_del.json()["user"]["has_biometric"] is False

        # Logout invalidates token
        r_out = client.post("/api/auth/logout", headers={"Authorization": f"Bearer {tok2}"})
        assert r_out.status_code == 200
        r_me_after = client.get("/api/auth/me", headers={"Authorization": f"Bearer {tok2}"})
        assert r_me_after.status_code == 401
    finally:
        app.dependency_overrides.clear()


def test_auth_signup_logout_login_disk_reload_roundtrip(tmp_path: Path) -> None:
    temp_users = tmp_path / "private_users.json"
    pw = "Ab1234@#xy"
    auth_first = AuthManager(users_path=temp_users)
    app.dependency_overrides[get_auth] = lambda: auth_first

    try:
        client = TestClient(app)
        r_up = client.post("/api/auth/signup", json={"email": "roundtrip@example.com", "password": pw})
        assert r_up.status_code == 200
        tok = r_up.json()["token"]
        assert r_up.json()["user"]["email"] == "roundtrip@example.com"

        r_out = client.post("/api/auth/logout", headers={"Authorization": f"Bearer {tok}"})
        assert r_out.status_code == 200

        # Simulate reloading the store from disk in a fresh AuthManager instance
        auth_reloaded = AuthManager(users_path=temp_users)
        app.dependency_overrides[get_auth] = lambda: auth_reloaded

        # Wrong password returns 401
        r_wrong = client.post(
            "/api/auth/login",
            json={"email": "roundtrip@example.com", "password": "Ab1234@#xz"},
        )
        assert r_wrong.status_code == 401

        # Exact password succeeds even with mixed-case email normalization
        r_in = client.post(
            "/api/auth/login",
            json={"email": "RoundTrip@Example.COM", "password": pw},
        )
        assert r_in.status_code == 200
        tok_in = r_in.json()["token"]
        r_me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {tok_in}"})
        assert r_me.status_code == 200
        assert r_me.json()["user"]["email"] == "roundtrip@example.com"
    finally:
        app.dependency_overrides.clear()


def test_demo_judge_env_seeding_and_webauthn_origin_check(tmp_path: Path, monkeypatch) -> None:
    temp_users = tmp_path / "private_users.json"
    monkeypatch.setenv("DEMO_JUDGE_EMAIL", "judge.demo@example.com")
    monkeypatch.setenv("DEMO_JUDGE_PASSWORD", "JudgePass12@")

    seeded_auth = AuthManager(users_path=temp_users)
    app.dependency_overrides[get_auth] = lambda: seeded_auth
    try:
        client = TestClient(app)

        # Judge seeded from env can sign in immediately without hardcoded code credentials
        r_login = client.post(
            "/api/auth/login",
            json={"email": "judge.demo@example.com", "password": "JudgePass12@"},
        )
        assert r_login.status_code == 200
        tok = r_login.json()["token"]

        # Biometric registration accepts allowed origin and rejects untrusted foreign origin
        r_bad_origin = client.post(
            "/api/auth/biometric/register",
            headers={"Authorization": f"Bearer {tok}", "Origin": "https://evil.example.org"},
            json={"credential_id": "cred_origin_test", "rp_id": "evil.example.org"},
        )
        assert r_bad_origin.status_code == 403

        r_ok_origin = client.post(
            "/api/auth/biometric/register",
            headers={"Authorization": f"Bearer {tok}", "Origin": "http://localhost:5173"},
            json={
                "credential_id": "cred_origin_test",
                "rp_id": "localhost",
                "origin": "http://localhost:5173",
            },
        )
        assert r_ok_origin.status_code == 200
        assert r_ok_origin.json()["user"]["has_biometric"] is True
    finally:
        app.dependency_overrides.clear()


def test_maya_chat_fallback_and_privacy() -> None:
    maya = MayaAssistant()
    maya._client = None  # Force deterministic offline fallback verification
    app.dependency_overrides[get_maya] = lambda: maya

    try:
        client = TestClient(app)
        r1 = client.post(
            "/api/maya/chat",
            json={
                "message": "How are creator fees calculated and what is the model accuracy?",
                "history": [],
                "active_page": "new",
            },
        )
        assert r1.status_code == 200
        d1 = r1.json()
        assert d1["llm_mode"] == "fallback"
        assert len(d1["reply"]) > 20
        assert "simulated" in d1["reply"].lower()

        r2 = client.post(
            "/api/maya/chat",
            json={
                "message": "Show me model validation evidence and backtest lift",
                "history": [],
                "active_page": "overview",
            },
        )
        assert r2.status_code == 200
        d2 = r2.json()
        assert d2["suggested_page"] == "evidence"

        # Ensure no raw channel names or secrets leak in Maya output
        combined = json.dumps([d1, d2])
        for env_key in ("GEMINI_API_KEY", "YOUTUBE_API_KEY"):
            val = os.getenv(env_key, "").strip()
            if val:
                assert val not in combined

        if PRIVATE_MAP_PATH.exists():
            pmap = json.loads(PRIVATE_MAP_PATH.read_text(encoding="utf-8"))
            for raw_id in list(pmap.get("raw_to_anonymized", {}).keys())[:15]:
                assert raw_id not in combined
    finally:
        app.dependency_overrides.clear()
