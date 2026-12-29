"""Comprehensive enterprise test suite for Akshara Work Intelligence."""
from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.core.database import Base, get_db
from app.main import app
from app.productivity.engine import classify_intervals
from app.seed import seed
from app.security.rate_limit import login_rate_limiter


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    db_file = tmp_path_factory.mktemp("db") / "enterprise_test.db"
    test_engine = create_engine(f"sqlite:///{db_file}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(test_engine)

    # Seed into test_engine
    import app.seed as seed_mod
    orig_engine = seed_mod.engine
    seed_mod.engine = test_engine
    try:
        seed()
    finally:
        seed_mod.engine = orig_engine

    def _override_db():
        with Session(test_engine) as s:
            yield s

    app.dependency_overrides[get_db] = _override_db
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()
    test_engine.dispose()


def _login(client: TestClient, email: str, password: str = "DemoOnly!2026") -> dict:
    login_rate_limiter.reset()
    r = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return r.json()


def _hdr(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_auth_refresh_logout_and_rbac(client: TestClient):
    bad = client.post("/api/v1/auth/login", json={"email": "employee@akshara.example", "password": "wrong"})
    assert bad.status_code == 401

    emp_login = _login(client, "employee@akshara.example")
    tok = emp_login["access_token"]
    ref = emp_login["refresh_token"]

    # Employee isolation
    emps = client.get("/api/v1/employees", headers=_hdr(tok)).json()
    assert len(emps) == 1
    assert emps[0]["email"] == "employee@akshara.example"

    # Refresh rotation
    r2 = client.post("/api/v1/auth/refresh", json={"refresh_token": ref})
    assert r2.status_code == 200
    new_tok = r2.json()["access_token"]
    # Old refresh token cannot be reused (clear cookie jar to test old token explicitly)
    client.cookies.clear()
    r3 = client.post("/api/v1/auth/refresh", json={"refresh_token": ref})
    assert r3.status_code == 401

    # Logout revokes tokens
    lo = client.post("/api/v1/auth/logout", headers=_hdr(new_tok))
    assert lo.status_code == 200


def test_interval_overlap_and_overnight_classification():
    base = datetime(2026, 12, 20, 9, 0, tzinfo=timezone.utc)
    # 2h session, 1h client meeting + 1h business_app overlapping same hour, 30m break overlapping
    intervals = [
        (base, base + timedelta(hours=2), "unverified", "session"),
        (base, base + timedelta(hours=1), "client", "call"),
        (base, base + timedelta(hours=1), "business_app", "crm"),
        (base + timedelta(minutes=30), base + timedelta(minutes=60), "break", "lunch"),
    ]
    totals, _ = classify_intervals(intervals)
    # Break wins 30m, client wins remaining 30m (no double count with business_app), unverified 60m
    assert totals["break"] == 1800
    assert totals["client"] == 1800
    assert totals["business_app"] == 0
    assert totals["unverified"] == 3600
    assert sum(totals.values()) == 7200


def test_scoring_policy_validation(client: TestClient):
    admin = _login(client, "admin@akshara.example")["access_token"]
    bad = client.post(
        "/api/v1/productivity/policies",
        headers=_hdr(admin),
        json={
            "role_category": "Development",
            "task_weight": 50,
            "quality_weight": 50,
            "erp_crm_weight": 10,
            "client_weight": 0,
            "compliance_weight": 0,
            "activity_weight": 0,
        },
    )
    assert bad.status_code == 422

    ok = client.post(
        "/api/v1/productivity/policies",
        headers=_hdr(admin),
        json={
            "role_category": "Development",
            "task_weight": 35,
            "quality_weight": 25,
            "erp_crm_weight": 10,
            "client_weight": 10,
            "compliance_weight": 10,
            "activity_weight": 10,
        },
    )
    assert ok.status_code == 200


def test_full_end_to_end_acceptance_scenario(client: TestClient):
    admin_tok = _login(client, "admin@akshara.example")["access_token"]
    mgr_tok = _login(client, "manager@akshara.example")["access_token"]
    mgmt_tok = _login(client, "management@akshara.example")["access_token"]

    # 1. Admin finds manager ID & creates a new employee
    mgr_me = client.get("/api/v1/me", headers=_hdr(mgr_tok)).json()
    create_res = client.post(
        "/api/v1/employees",
        headers=_hdr(admin_tok),
        json={
            "name": "Aarav Acceptance",
            "email": "aarav.accept@akshara.example",
            "password": "DemoOnly!2026",
            "department": "Development",
            "designation": "Senior Engineer",
            "role": "EMPLOYEE",
            "manager_id": mgr_me["id"],
        },
    )
    assert create_res.status_code == 201, create_res.text
    emp_id = create_res.json()["id"]

    # 2. Manager assigns a task
    today = datetime.now(timezone.utc).date().isoformat()
    task_res = client.post(
        "/api/v1/tasks",
        headers=_hdr(mgr_tok),
        json={
            "employee_id": emp_id,
            "title": "Deliver API Integration",
            "priority": "High",
            "due_date": today,
            "estimated_hours": 4.0,
            "subtasks": ["Implement", "Test"],
        },
    )
    assert task_res.status_code == 201, task_res.text
    task_id = task_res.json()["id"]

    # 3. Employee signs in, views privacy notice, starts work session
    emp_tok = _login(client, "aarav.accept@akshara.example")["access_token"]
    notice = client.get("/api/v1/privacy/notice", headers=_hdr(emp_tok))
    assert notice.status_code == 200
    assert client.post("/api/v1/sessions/start", headers=_hdr(emp_tok)).status_code == 200

    # 4. Activity batch sync with duplicate prevention & 2.1 telemetry
    now_dt = datetime.now(timezone.utc)
    batch_payload = {
        "device_uid": "win-dev-001",
        "events": [
            {
                "event_uid": "evt-unique-001",
                "event_type": "heartbeat",
                "start_time": (now_dt - timedelta(minutes=10)).isoformat(),
                "end_time": now_dt.isoformat(),
                "active_seconds": 540,
                "idle_seconds": 60,
                "continuous_inactivity_seconds": 60,
                "keyboard_count": 65,
                "mouse_move_count": 40,
                "mouse_click_count": 10,
                "scroll_count": 5,
                "last_interaction_at": (now_dt - timedelta(minutes=1)).isoformat(),
                "app_name": "VS Code",
                "app_category": "business_app",
                "domain": "github.com",
                "website_category": "Development tools",
            }
        ],
    }
    b1 = client.post("/api/v1/activity/batch", headers=_hdr(emp_tok), json=batch_payload)
    assert b1.status_code == 200
    assert b1.json()["accepted"] == 1
    b2 = client.post("/api/v1/activity/batch", headers=_hdr(emp_tok), json=batch_payload)
    assert b2.json()["duplicates"] == 1

    hourly = client.get(f"/api/v1/activity/hourly-distribution?day={today}", headers=_hdr(emp_tok))
    assert hourly.status_code == 200
    h_json = hourly.json()
    assert h_json["total_active_seconds"] == 540
    assert h_json["max_continuous_inactivity_seconds"] == 60
    assert h_json["last_interaction_at"] is not None

    # 5. Employee uses dummy business portal
    p_res = client.post(
        "/api/v1/portals/ERP/records",
        headers=_hdr(emp_tok),
        json={"action": "Completed transaction", "reference": "ERP-9901", "title": "Invoice reconciliation", "duration_minutes": 30},
    )
    assert p_res.status_code == 201

    # 6. Employee updates task, takes break, resumes, submits deliverable
    assert client.patch("/api/v1/tasks/" + str(task_id), headers=_hdr(emp_tok), json={"progress": 100, "deliverable": "PR #42 merged"}).status_code == 200
    assert client.post("/api/v1/sessions/break", headers=_hdr(emp_tok)).status_code == 200
    assert client.post("/api/v1/sessions/resume", headers=_hdr(emp_tok)).status_code == 200

    # 7. Manager reviews & approves task
    rev = client.post(
        f"/api/v1/tasks/{task_id}/review",
        headers=_hdr(mgr_tok),
        json={"approved": True, "quality_rating": 92, "remarks": "Clean implementation"},
    )
    assert rev.status_code == 200
    assert rev.json()["status"] == "COMPLETED"

    # 8. Employee submits correction request & manager approves
    corr = client.post(
        "/api/v1/approvals",
        headers=_hdr(emp_tok),
        json={
            "request_type": "Productive-time correction",
            "target_date": today,
            "start_time": (now_dt - timedelta(minutes=15)).isoformat(),
            "end_time": now_dt.isoformat(),
            "requested_category": "task",
            "explanation": "Completed architecture spec",
        },
    )
    assert corr.status_code == 201
    req_id = corr.json()["id"]
    dec = client.post(
        f"/api/v1/approvals/{req_id}/decision",
        headers=_hdr(mgr_tok),
        json={"approved": True, "remarks": "Verified against PR #42"},
    )
    assert dec.status_code == 200
    assert dec.json()["status"] == "APPROVED"

    # 9. Admin triggers daily closeout & report generation
    trig = client.post("/api/v1/reports/trigger-daily", headers=_hdr(admin_tok), json={"report_date": today, "force_close_sessions": True})
    assert trig.status_code == 200
    assert trig.json()["status"] == "COMPLETED"

    # 10. Employee receives notification & downloads individual PDF
    notifs = client.get("/api/v1/notifications", headers=_hdr(emp_tok)).json()
    assert any("Daily Performance Report" in n["title"] for n in notifs)
    ind_pdf = client.get(f"/api/v1/reports/daily/{emp_id}?day={today}", headers=_hdr(emp_tok))
    assert ind_pdf.status_code == 200
    assert ind_pdf.content.startswith(b"%PDF")

    # 11. Management downloads consolidated PDF & XLSX and views audit log
    cons_pdf = client.get(f"/api/v1/reports/pdf?day={today}", headers=_hdr(mgmt_tok))
    assert cons_pdf.status_code == 200
    assert cons_pdf.content.startswith(b"%PDF")

    cons_xlsx = client.get(f"/api/v1/reports/xlsx?day={today}", headers=_hdr(mgmt_tok))
    assert cons_xlsx.status_code == 200
    assert cons_xlsx.content.startswith(b"PK")

    audit = client.get("/api/v1/audit", headers=_hdr(admin_tok))
    assert audit.status_code == 200
    assert len(audit.json()) > 0


def test_optional_webcam_attention_consent_and_signals(client: TestClient):
    emp_tok = _login(client, "employee@akshara.example")["access_token"]
    # Ensure disabled by default
    opts = client.get("/api/v1/privacy/monitoring-options", headers=_hdr(emp_tok)).json()
    assert opts["webcam_attention"]["enabled"] is False
    assert opts["webcam_attention"]["facial_recognition"] is False
    assert opts["webcam_attention"]["emotion_detection"] is False
    assert opts["webcam_attention"]["raw_video_retained"] is False

    # Blocked without consent
    blocked = client.post(
        "/api/v1/activity/webcam-signals",
        headers=_hdr(emp_tok),
        json={"face_present": True, "face_visible": True, "screen_facing_gaze": True, "workstation_absent": False},
    )
    assert blocked.status_code == 403

    # Start session & grant explicit consent
    client.post("/api/v1/sessions/start", headers=_hdr(emp_tok))
    consent = client.post(
        "/api/v1/privacy/consent",
        headers=_hdr(emp_tok),
        json={"feature_name": "webcam_attention", "authorized": True, "notice_version": "1.0"},
    )
    assert consent.status_code == 200

    rec = client.post(
        "/api/v1/activity/webcam-signals",
        headers=_hdr(emp_tok),
        json={"face_present": True, "face_visible": True, "screen_facing_gaze": True, "workstation_absent": False, "is_simulated": True},
    )
    assert rec.status_code == 201
    assert rec.json()["supporting_indicator_only"] is True

    listed = client.get("/api/v1/activity/webcam-signals", headers=_hdr(emp_tok)).json()
    assert len(listed["events"]) >= 1

    # Revoke consent -> blocked again
    client.post(
        "/api/v1/privacy/consent",
        headers=_hdr(emp_tok),
        json={"feature_name": "webcam_attention", "authorized": False, "notice_version": "1.0"},
    )
    revoked = client.post(
        "/api/v1/activity/webcam-signals",
        headers=_hdr(emp_tok),
        json={"face_present": True, "face_visible": True, "screen_facing_gaze": True, "workstation_absent": False},
    )
    assert revoked.status_code == 403
    client.post("/api/v1/sessions/end", headers=_hdr(emp_tok))


def test_optional_screenshot_verification_and_access_audit(client: TestClient):
    emp_tok = _login(client, "employee@akshara.example")["access_token"]
    admin_tok = _login(client, "admin@akshara.example")["access_token"]

    opts = client.get("/api/v1/privacy/monitoring-options", headers=_hdr(emp_tok)).json()
    assert opts["screenshot_verification"]["enabled"] is False
    assert opts["screenshot_verification"]["continuous_recording"] is False

    # Blocked without consent
    blocked = client.post(
        "/api/v1/activity/screenshots",
        headers=_hdr(emp_tok),
        json={"trigger_type": "configurable_interval"},
    )
    assert blocked.status_code == 403

    client.post("/api/v1/sessions/start", headers=_hdr(emp_tok))
    client.post(
        "/api/v1/privacy/consent",
        headers=_hdr(emp_tok),
        json={"feature_name": "screenshot_verification", "authorized": True, "notice_version": "1.0"},
    )
    cap = client.post(
        "/api/v1/activity/screenshots",
        headers=_hdr(emp_tok),
        json={"trigger_type": "review_trigger", "interval_minutes": 30, "retention_days": 30, "sensitive_redaction_applied": True},
    )
    assert cap.status_code == 201
    assert cap.json()["sensitive_redaction_applied"] is True
    assert cap.json()["retention_days"] == 30

    listed = client.get("/api/v1/activity/screenshots", headers=_hdr(emp_tok))
    assert listed.status_code == 200
    assert len(listed.json()["events"]) >= 1

    # Verify audit trail of screenshot access
    audit = client.get("/api/v1/audit", headers=_hdr(admin_tok)).json()
    assert any(a["action"] == "screenshot_records_accessed" for a in audit)

    # Only ADMIN and MANAGEMENT can set org-wide screenshot timer
    mgr_tok = _login(client, "manager@akshara.example")["access_token"]
    mgmt_tok = _login(client, "management@akshara.example")["access_token"]
    assert client.post("/api/v1/privacy/screenshot-config", headers=_hdr(emp_tok), json={"interval_minutes": 15}).status_code == 403
    assert client.post("/api/v1/privacy/screenshot-config", headers=_hdr(mgr_tok), json={"interval_minutes": 15}).status_code == 403
    assert client.post("/api/v1/privacy/screenshot-config", headers=_hdr(mgmt_tok), json={"interval_minutes": 20, "retention_days": 45}).status_code == 200
    assert client.post("/api/v1/privacy/screenshot-config", headers=_hdr(admin_tok), json={"interval_minutes": 15, "retention_days": 30}).status_code == 200

    opts_after = client.get("/api/v1/privacy/monitoring-options", headers=_hdr(emp_tok)).json()
    assert opts_after["screenshot_verification"]["interval_minutes"] == 15
    client.post("/api/v1/sessions/end", headers=_hdr(emp_tok))


def test_admin_controls_and_alert_routing(client: TestClient):
    admin_tok = _login(client, "admin@akshara.example")["access_token"]
    emp_tok = _login(client, "employee@akshara.example")["access_token"]

    # Approved apps & report schedule (Admin only)
    assert client.post("/api/v1/admin/approved-apps", headers=_hdr(emp_tok), json={"apps": ["VS Code"]}).status_code == 403
    apps_res = client.post("/api/v1/admin/approved-apps", headers=_hdr(admin_tok), json={"apps": ["Akshara ERP", "VS Code"]})
    assert apps_res.status_code == 200
    assert "VS Code" in apps_res.json()["apps"]

    sched_res = client.post("/api/v1/admin/report-schedule", headers=_hdr(admin_tok), json={"hour": 18, "minute": 30, "timezone": "Asia/Kolkata"})
    assert sched_res.status_code == 200
    assert sched_res.json()["minute"] == 30

    # Role permissions
    rp = client.get("/api/v1/roles/permissions", headers=_hdr(admin_tok))
    assert rp.status_code == 200
    assert "ADMIN" in rp.json()

    # Alert routing rules & evaluation
    rules = client.post(
        "/api/v1/notifications/rules",
        headers=_hdr(admin_tok),
        json={"rules": {"not_logged_in": ["ADMIN"], "missing_daily_report": ["ADMIN"], "missed_deadline": ["EMPLOYEE", "MANAGER"]}},
    )
    assert rules.status_code == 200

    eval_res = client.post("/api/v1/notifications/evaluate-alerts", headers=_hdr(admin_tok), json={})
    assert eval_res.status_code == 200
    assert eval_res.json()["notifications_created"] >= 1


def test_external_portal_dummy_sync_and_catalog(client: TestClient):
    emp_tok = _login(client, "employee@akshara.example")["access_token"]
    mgr_tok = _login(client, "manager@akshara.example")["access_token"]
    cat = client.get("/api/v1/portals/catalog", headers=_hdr(emp_tok)).json()
    by_name = {c["name"]: c for c in cat}

    # Employee is blocked from syncing external client portals and cannot view Workbook client records
    assert client.post("/api/v1/portals/Workbook/sync", headers=_hdr(emp_tok)).status_code == 403
    emp_wb = client.get("/api/v1/portals/records?portal_name=Workbook", headers=_hdr(emp_tok)).json()
    assert len(emp_wb) == 0

    assert by_name["Sale Point"]["mode"] == "simulated"
    for pname in ("Workbook", "Caller ID", "Sprint Board"):
        assert by_name[pname]["mode"] == "dummy"
        res = client.post(f"/api/v1/portals/{pname}/sync", headers=_hdr(mgr_tok))
        assert res.status_code == 200
        assert res.json()["mode"] == "dummy"
        assert res.json()["synced_count"] == 1

    # Sale Point for Manager includes Workbook entries
    sp_records = client.get("/api/v1/portals/records?portal_name=Sale Point", headers=_hdr(mgr_tok)).json()
    assert any(r.get("source_portal") == "Workbook" for r in sp_records)


def test_sop_announcements_chatbot_retrieval_and_recency(client: TestClient, monkeypatch):
    from app.integrations import akshara_docs

    emp_tok = _login(client, "employee@akshara.example")["access_token"]
    akshara_docs.clear_akshara_docs_cache()
    monkeypatch.delenv("AKSHARA_DOCS_API_BASE_URL", raising=False)
    monkeypatch.delenv("AKSHARA_DOCS_API_KEY", raising=False)

    # 1. When external portal is unconfigured, Work Intelligence internal SOPs must NOT be used
    unconf = client.post("/api/v1/chat", headers=_hdr(emp_tok), json={"query": "What is the attendance WFH SOP?", "category": "SOP"})
    assert unconf.status_code == 200
    assert "WFH Attendance & Work Session SOP" not in unconf.json()["answer"]
    assert unconf.json()["citations"] == []

    # 2. When external portal docs are available, RAG answers from them and ranks newest announcements first
    monkeypatch.setattr(
        "app.api.v1.chat.get_external_akshara_docs",
        lambda: [
            {
                "id": 500001,
                "title": "Akshara Holiday Calendar - 2026",
                "category": "SOP",
                "content": "Total Holidays: 8 per year. 6 Fixed Holidays (Republic Day 26 Jan, May Day 01 May, Independence Day 15 Aug, Gandhi Jayanti 02 Oct, Diwali 09 Nov, Christmas 25 Dec) and 2 Flexi Holidays for Employees.",
                "tags": ["holiday", "calendar", "external"],
                "link_path": "",
                "external_slug": "holiday-calendar-2026",
                "has_pdf": True,
                "publishedAt": "2026-12-01T09:00:00+00:00",
                "updatedAt": "2026-12-01T09:00:00+00:00",
            },
            {
                "id": 500002,
                "title": "Older Portal Notice",
                "category": "Announcement",
                "content": "Older announcement from November.",
                "tags": ["announcement", "external"],
                "link_path": "",
                "external_slug": "",
                "has_pdf": False,
                "publishedAt": "2026-11-10T09:00:00+00:00",
                "updatedAt": "2026-11-10T09:00:00+00:00",
            },
            {
                "id": 500003,
                "title": "Latest Portal Leave & Holiday Update",
                "category": "Announcement",
                "content": "Employees can choose 2 Flexi Holidays starting Jan 2026.",
                "tags": ["announcement", "latest", "external"],
                "link_path": "",
                "external_slug": "",
                "has_pdf": False,
                "publishedAt": "2026-12-29T09:00:00+00:00",
                "updatedAt": "2026-12-29T09:00:00+00:00",
            },
        ],
    )

    sop_res = client.post("/api/v1/chat", headers=_hdr(emp_tok), json={"query": "What is the holiday calendar for 2026?", "category": "SOP"})
    assert sop_res.status_code == 200
    assert "8 per year" in sop_res.json()["answer"] or "Flexi Holidays" in sop_res.json()["answer"]

    ann_res = client.post("/api/v1/chat", headers=_hdr(emp_tok), json={"query": "What are the latest announcements?", "category": "Announcement"})
    assert ann_res.status_code == 200
    ann_data = ann_res.json()
    assert len(ann_data["citations"]) >= 2
    assert ann_data["citations"][0]["updatedAt"] >= ann_data["citations"][1]["updatedAt"]


def test_external_akshara_docs_integration_and_privacy_proxy(client: TestClient, monkeypatch):
    from app.integrations import akshara_docs

    emp_tok = _login(client, "employee@akshara.example")["access_token"]
    akshara_docs.clear_akshara_docs_cache()
    monkeypatch.setenv("AKSHARA_DOCS_API_BASE_URL", "https://example-internal.test/api/external")
    monkeypatch.setenv("AKSHARA_DOCS_API_KEY", "test-key-only")

    class FakeResp:
        def __init__(self, status_code=200, json_data=None, content=b"", headers=None):
            self.status_code = status_code
            self._json = json_data or {}
            self.content = content
            self.headers = headers or {}

        def raise_for_status(self):
            if self.status_code >= 400:
                import httpx

                req = httpx.Request("GET", "https://example-internal.test")
                raise httpx.HTTPStatusError("err", request=req, response=httpx.Response(self.status_code, request=req))

        def json(self):
            return self._json

    class FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def get(self, url, headers=None):
            assert headers and headers.get("X-API-Key") == "test-key-only"
            if "/documents?" in url:
                return FakeResp(
                    200,
                    {
                        "success": True,
                        "data": [
                            {
                                "id": "doc-1",
                                "slug": "posh-policy",
                                "title": "Prevention of Sexual Harassment (POSH) Policy",
                                "documentType": "POLICY",
                                "content": "",
                                "publishedAt": "2026-12-28T09:00:00+00:00",
                                "updatedAt": "2026-12-28T09:00:00+00:00",
                            }
                        ],
                    },
                )
            if "/announcements?" in url:
                return FakeResp(
                    200,
                    {
                        "success": True,
                        "data": [
                            {
                                "id": "ann-1",
                                "title": "Townhall Q1 2027 Schedule",
                                "content": "All hands townhall scheduled for January 5 at 4 PM IST.",
                                "publishedAt": "2026-12-29T12:00:00+00:00",
                                "updatedAt": "2026-12-29T12:00:00+00:00",
                            }
                        ],
                    },
                )
            if "/faqs?" in url:
                return FakeResp(200, {"success": True, "data": []})
            if "/documents/posh-policy/file" in url:
                return FakeResp(
                    200,
                    content=b"%PDF-1.4\n%fake-pdf",
                    headers={"Content-Type": "application/pdf", "Content-Disposition": "attachment; filename=posh-policy.pdf"},
                )
            return FakeResp(404)

    monkeypatch.setattr("app.integrations.akshara_docs.httpx.Client", FakeClient)
    monkeypatch.setattr(
        "app.integrations.akshara_docs._extract_pdf_text",
        lambda raw: (
            "Section 1: Overview of Akshara workplace conduct. "
            + ("General onboarding rules and etiquette. " * 25)
            + "Section 4: POSH Redressal — Zero tolerance for workplace harassment; report incidents to the Internal Complaints Committee (ICC) within 90 days."
        ),
    )

    res = client.post("/api/v1/chat", headers=_hdr(emp_tok), json={"query": "Where do I report incidents to the Internal Complaints Committee?", "category": "SOP"})
    assert res.status_code == 200
    data = res.json()
    assert "Internal Complaints Committee" in data["answer"]
    assert data["rag"]["chunks_searched"] >= 2
    posh_cite = next(c for c in data["citations"] if "POSH" in c["title"])
    assert posh_cite["has_pdf"] is True
    assert posh_cite["external_slug"] == "posh-policy"

    # Server-side PDF proxy works for authenticated employee without exposing API key
    pdf_res = client.get("/api/v1/sop-announcements/external-file/posh-policy?download=true", headers=_hdr(emp_tok))
    assert pdf_res.status_code == 200
    assert pdf_res.content.startswith(b"%PDF-1.4")

    # External status does not leak API key or URL
    status_res = client.get("/api/v1/sop-announcements/external-status", headers=_hdr(emp_tok))
    assert status_res.status_code == 200
    assert status_res.json()["configured"] is True
    assert status_res.json()["status"] == "connected"
    assert "test-key-only" not in status_res.text
    assert "example-internal.test" not in status_res.text

    akshara_docs.clear_akshara_docs_cache()
