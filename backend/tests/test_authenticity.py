"""Automated unit, RBAC, and integration tests for Activity Authenticity Detection."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.productivity.authenticity import compute_variety_score, evaluate_authenticity_window


@pytest.fixture()
def client():
    with TestClient(app) as c:
        yield c


def _login(client: TestClient, email: str) -> dict:
    r = client.post("/api/v1/auth/login", json={"email": email, "password": "DemoOnly!2026"})
    assert r.status_code == 200, r.text
    return r.json()


def _hdr(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_variety_score_normalization_and_single_channel_cap():
    # Single-channel mouse move spam cannot exceed its 25% weight
    spam = compute_variety_score(mouse_move_count=5000, mouse_click_count=0, scroll_count=0, keyboard_count=0, window_switch_count=0)
    assert spam == 25.0

    # Balanced multi-channel input reaches 100
    full = compute_variety_score(mouse_move_count=60, mouse_click_count=10, scroll_count=12, keyboard_count=60, window_switch_count=5)
    assert full == 100.0


def test_authenticity_rule_scenarios():
    # 1. Paper wedged into touchpad / clip holding touchpad button (>= 90s)
    stuck = evaluate_authenticity_window(
        mouse_move_count=2,
        mouse_click_count=0,
        scroll_count=0,
        keyboard_count=0,
        window_switch_count=0,
        stuck_touch_seconds=95,
        stationary_pointer_seconds=0,
        held_key_seconds=0,
        continuous_mouse_press=True,
        source_mode="electron",
    )
    assert stuck["classification"] == "SUSPICIOUS"
    assert "STUCK_TOUCH" in stuck["anomaly_flags"]

    # 2. Held keyboard input (>= 90s) without capturing key values
    held_kb = evaluate_authenticity_window(
        mouse_move_count=0,
        mouse_click_count=0,
        scroll_count=0,
        keyboard_count=200,
        window_switch_count=0,
        stuck_touch_seconds=0,
        stationary_pointer_seconds=180,
        held_key_seconds=92,
        held_keyboard_input=True,
        source_mode="electron",
    )
    assert held_kb["classification"] == "SUSPICIOUS"
    assert "HELD_KEY" in held_kb["anomaly_flags"]

    # 3. Stationary pointer >= 180s with no meaningful input -> IDLE
    stationary = evaluate_authenticity_window(
        mouse_move_count=0,
        mouse_click_count=0,
        scroll_count=0,
        keyboard_count=0,
        window_switch_count=0,
        stuck_touch_seconds=0,
        stationary_pointer_seconds=185,
        held_key_seconds=0,
        source_mode="electron",
    )
    assert stationary["classification"] == "IDLE"
    assert "STATIONARY_POINTER" in stationary["anomaly_flags"]

    # 4. Physical mouse jiggler / repetitive movement & software auto-clicker
    jiggler = evaluate_authenticity_window(
        mouse_move_count=120,
        mouse_click_count=0,
        scroll_count=0,
        keyboard_count=0,
        window_switch_count=0,
        stuck_touch_seconds=0,
        stationary_pointer_seconds=0,
        held_key_seconds=0,
        repetitive_mouse_movement=True,
        repeated_pointer_positions=True,
        source_mode="electron",
    )
    assert jiggler["classification"] == "SUSPICIOUS"

    autoclicker = evaluate_authenticity_window(
        mouse_move_count=0,
        mouse_click_count=60,
        scroll_count=0,
        keyboard_count=0,
        window_switch_count=0,
        stuck_touch_seconds=0,
        stationary_pointer_seconds=180,
        held_key_seconds=0,
        regular_input_intervals=True,
        repetitive_clicking=True,
        source_mode="electron",
    )
    assert autoclicker["classification"] == "SUSPICIOUS"

    # 5. Browser minimized / limited visibility zero activity -> UNVERIFIED (not IDLE)
    browser_min = evaluate_authenticity_window(
        mouse_move_count=0,
        mouse_click_count=0,
        scroll_count=0,
        keyboard_count=0,
        window_switch_count=0,
        stuck_touch_seconds=0,
        stationary_pointer_seconds=0,
        held_key_seconds=0,
        telemetry_complete=False,
        source_mode="browser_limited",
    )
    assert browser_min["classification"] == "UNVERIFIED"

    # 6. Legitimate call/work corroborated by portal -> ACTIVE
    call_ok = evaluate_authenticity_window(
        mouse_move_count=0,
        mouse_click_count=0,
        scroll_count=0,
        keyboard_count=0,
        window_switch_count=0,
        stuck_touch_seconds=0,
        stationary_pointer_seconds=190,
        held_key_seconds=0,
        corroborated_portal="Caller ID",
        source_mode="electron",
    )
    assert call_ok["classification"] == "ACTIVE"


def test_feature_flag_rbac_dedup_presence_and_dispute_workflow(client: TestClient):
    emp_tok = _login(client, "employee@akshara.example")["access_token"]
    mgr_tok = _login(client, "manager@akshara.example")["access_token"]
    mgmt_tok = _login(client, "management@akshara.example")["access_token"]
    admin_tok = _login(client, "admin@akshara.example")["access_token"]

    # Default feature flag is disabled
    cfg0 = client.get("/api/v1/authenticity/config", headers=_hdr(emp_tok)).json()
    assert cfg0["enabled"] is False

    # Only ADMIN can modify thresholds & feature flag
    assert client.put("/api/v1/authenticity/config", headers=_hdr(emp_tok), json={"enabled": True}).status_code == 403
    assert client.put("/api/v1/authenticity/config", headers=_hdr(mgmt_tok), json={"enabled": True}).status_code == 403
    assert client.get("/api/v1/authenticity/dashboard", headers=_hdr(emp_tok)).status_code == 403

    # Disabled state skips ingestion cleanly
    now = datetime.now(timezone.utc)
    disabled_res = client.post(
        "/api/v1/authenticity/summaries",
        headers=_hdr(emp_tok),
        json={
            "event_uid": "auth-disabled-1",
            "window_start": (now - timedelta(minutes=1)).isoformat(),
            "window_end": now.isoformat(),
        },
    )
    assert disabled_res.status_code == 201
    assert disabled_res.json()["status"] == "feature_disabled"

    # Enable via ADMIN
    en = client.put("/api/v1/authenticity/config", headers=_hdr(admin_tok), json={"enabled": True})
    assert en.status_code == 200
    assert en.json()["enabled"] is True

    # Start active work session
    client.post("/api/v1/sessions/start", headers=_hdr(emp_tok))

    # Desktop (electron) summary + duplicate browser summary -> browser is superseded
    w_start = (now - timedelta(minutes=1)).isoformat()
    w_end = now.isoformat()
    desk = client.post(
        "/api/v1/authenticity/summaries",
        headers=_hdr(emp_tok),
        json={
            "event_uid": "auth-elec-1",
            "window_start": w_start,
            "window_end": w_end,
            "source_mode": "electron",
            "capability_status": "AVAILABLE",
            "stuck_touch_seconds": 95,
            "continuous_mouse_press": True,
        },
    )
    assert desk.status_code == 201
    ev_id = desk.json()["event"]["id"]
    assert desk.json()["event"]["classification"] == "SUSPICIOUS"

    dup_browser = client.post(
        "/api/v1/authenticity/summaries",
        headers=_hdr(emp_tok),
        json={
            "event_uid": "auth-web-dup-1",
            "window_start": w_start,
            "window_end": w_end,
            "source_mode": "browser_limited",
            "mouse_move_count": 5,
        },
    )
    assert dup_browser.status_code == 201
    assert dup_browser.json()["status"] == "superseded_by_desktop"

    # Presence check trigger & timeout / confirmation
    chk = client.post("/api/v1/authenticity/presence-checks/trigger", headers=_hdr(emp_tok)).json()["presence_check"]
    assert chk is not None
    resp = client.post(
        f"/api/v1/authenticity/presence-checks/{chk['check_uid']}/respond",
        headers=_hdr(emp_tok),
        json={"status": "DEFERRED_READING", "deferral_reason": "Reading policy PDF"},
    )
    assert resp.status_code == 200
    assert resp.json()["status"] == "DEFERRED_READING"

    # Employee submits dispute; Manager/Admin reviews and approves
    dispute = client.post(
        f"/api/v1/authenticity/events/{ev_id}/dispute",
        headers=_hdr(emp_tok),
        json={"reason_category": "Accessibility", "explanation": "Trackpad palm rest triggered held touch"},
    )
    assert dispute.status_code == 201
    dispute_id = dispute.json()["id"]

    # Admin receives notification for the submitted explanation
    admin_notifs = client.get("/api/v1/notifications", headers=_hdr(admin_tok)).json()
    assert any(n["title"] == "Activity Explanation Submitted" for n in admin_notifs)

    # Self-review blocked
    assert (
        client.post(
            f"/api/v1/authenticity/disputes/{dispute_id}/review",
            headers=_hdr(emp_tok),
            json={"decision": "APPROVED", "remarks": "Self"},
        ).status_code
        == 403
    )

    rev = client.post(
        f"/api/v1/authenticity/disputes/{dispute_id}/review",
        headers=_hdr(mgr_tok),
        json={"decision": "APPROVED", "remarks": "Verified legitimate accessibility context"},
    )
    assert rev.status_code == 200
    assert rev.json()["status"] == "APPROVED"

    # Management dashboard & individual report work
    assert client.get("/api/v1/authenticity/dashboard", headers=_hdr(mgmt_tok)).status_code == 200

    # Restore feature flag to default disabled after test
    client.put("/api/v1/authenticity/config", headers=_hdr(admin_tok), json={"enabled": False})
    client.post("/api/v1/sessions/end", headers=_hdr(emp_tok))
