"""End-to-end FastAPI endpoint tests."""

from __future__ import annotations

import json

from fastapi.testclient import TestClient

from backend.main import app
from data_pipeline.schema import PRIVATE_MAP_PATH

client = TestClient(app)


def test_health_and_presets_and_evidence() -> None:
    r_health = client.get("/api/health")
    assert r_health.status_code == 200
    h = r_health.json()
    assert h["status"] == "ok"
    assert h["data_mode"] in ("bootstrap", "real")
    assert h["is_simulated_price"] is True
    assert h["total_creators"] >= 10

    r_presets = client.get("/api/presets")
    assert r_presets.status_code == 200
    presets = r_presets.json()
    assert len(presets) == 3
    assert any("10,00,000" in p["prompt"] for p in presets)

    r_ev = client.get("/api/evidence")
    assert r_ev.status_code == 200
    ev = r_ev.json()
    assert "calibration" in ev
    assert "portfolio_backtest" in ev
    assert ev["temporal_split"]["past_only_leakage_check_passed"] is True

    r_ta = client.get("/api/trends-audit")
    assert r_ta.status_code == 200
    ta = r_ta.json()
    assert len(ta["niche_trends"]) >= 4
    assert len(ta["audit_signals"]) >= 1
    assert len(ta["resolved_conflicts"]) >= 1


def test_full_create_refine_creator_approve_flow_and_anonymization() -> None:
    # 1. Create plan
    r1 = client.post(
        "/api/plan/create",
        json={"prompt": "We are launching a sunscreen for college students and we have ₹10,00,000"},
    )
    assert r1.status_code == 200
    d1 = r1.json()
    sid = d1["session_id"]
    assert d1["plan"]["budget_inr"] == 1_000_000
    assert d1["plan"]["total_allocated_inr"] <= 1_000_000
    assert len(d1["plan"]["selected_creators"]) >= 3
    assert d1["clarifying_question"] is None

    runner_up = d1["plan"]["top_runner_up_id"]
    assert runner_up is not None

    # 2. Ask "Why not <runner_up>?"
    r2 = client.post(
        "/api/plan/refine",
        json={"session_id": sid, "message": f"Why not {runner_up}?"},
    )
    assert r2.status_code == 200
    d2 = r2.json()
    assert d2["action_executed"] == "explain_creator"
    assert runner_up in d2["response_message"]

    # 3. Cut budget to ₹6,00,000
    r3 = client.post(
        "/api/plan/refine",
        json={"session_id": sid, "message": "Cut the budget to ₹6,00,000"},
    )
    assert r3.status_code == 200
    d3 = r3.json()
    assert d3["action_executed"] == "cut_budget"
    assert d3["plan"]["budget_inr"] == 600_000
    assert d3["plan"]["total_allocated_inr"] <= 600_000
    assert d3["diff"]["budget_changed"] == {"from": 1_000_000, "to": 600_000}
    assert len(d3["diff"]["comparison_rows"]) >= 3

    # Verify resilient fallback_prompt recovery when session_id is unknown
    r_rec = client.post(
        "/api/plan/refine",
        json={
            "session_id": "expired_sess_id",
            "message": "Cut the budget to ₹6,00,000",
            "fallback_prompt": "We are launching a sunscreen for college students and we have ₹10,00,000",
        },
    )
    assert r_rec.status_code == 200
    assert r_rec.json()["plan"]["budget_inr"] == 600_000

    # 4. Creator diagnostic endpoint
    first_cid = d3["plan"]["selected_creators"][0]["creator_id"]
    r_c = client.get(f"/api/creators/{first_cid}", params={"session_id": sid})
    assert r_c.status_code == 200
    assert r_c.json()["is_simulated_price"] is True

    # 5. Approve plan
    r_app = client.post("/api/plan/approve", json={"session_id": sid})
    assert r_app.status_code == 200
    app_data = r_app.json()
    assert first_cid in app_data["markdown_brief"]
    assert app_data["is_simulated_price"] is True

    # 6. Verify no real raw creator names appear anywhere in API payloads
    private_map = json.loads(PRIVATE_MAP_PATH.read_text(encoding="utf-8"))
    raw_names = list(private_map["raw_to_anonymized"].keys())
    combined_json = json.dumps([d1, d2, d3, r_c.json(), app_data])
    for raw in raw_names:
        assert raw not in combined_json
