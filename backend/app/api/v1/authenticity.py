"""Activity Authenticity Detection API: 60s summaries, presence checks, disputes, and dashboards."""
from __future__ import annotations

import json
import random
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ...core.database import get_db, now_iso
from ...models.entities import (
    ActivityAuthenticityEvent,
    AuthenticityDispute,
    BusinessPortalRecord,
    DesktopDevice,
    Employee,
    Notification,
    PresenceCheck,
    SystemSetting,
    WorkSession,
)
from ...productivity.authenticity import (
    SETTING_KEY,
    evaluate_authenticity_window,
    find_corroborating_portal,
    get_authenticity_config,
)
from ...productivity.engine import calculate_employee_day
from ...security.audit import record_audit
from ...security.rbac import (
    assert_employee_in_scope,
    get_current_user,
    require_roles,
    visible_employee_ids,
)

router = APIRouter(prefix="/authenticity", tags=["Activity Authenticity"])

ALLOWED_DISPUTE_REASONS = {
    "Reading",
    "Meeting",
    "Call",
    "Training Video",
    "Accessibility",
    "Offline Work",
    "Technical",
    "Other",
}


class VarietyWeightsIn(BaseModel):
    mouse_move: int = Field(ge=0, le=100)
    mouse_click: int = Field(ge=0, le=100)
    scroll: int = Field(ge=0, le=100)
    keyboard: int = Field(ge=0, le=100)
    window_switch: int = Field(ge=0, le=100)


class AuthenticityConfigIn(BaseModel):
    enabled: bool = False
    stuck_touch_threshold_sec: int = Field(default=90, ge=30, le=600)
    held_key_threshold_sec: int = Field(default=90, ge=30, le=600)
    stationary_tolerance_px: int = Field(default=5, ge=1, le=50)
    stationary_duration_sec: int = Field(default=180, ge=60, le=900)
    presence_timeout_sec: int = Field(default=75, ge=30, le=300)
    presence_cooldown_min: int = Field(default=25, ge=5, le=180)
    variety_weights: VarietyWeightsIn | None = None


class AuthenticitySummaryIn(BaseModel):
    event_uid: str = Field(min_length=3, max_length=120)
    device_uid: str | None = None
    window_start: datetime
    window_end: datetime
    source_mode: str = "browser_limited"  # 'electron' | 'browser_limited'
    telemetry_complete: bool = True
    capability_status: str = "LIMITED_BROWSER"  # 'AVAILABLE' | 'LIMITED_BROWSER' | 'UNAVAILABLE'
    mouse_move_count: int = Field(default=0, ge=0, le=100000)
    mouse_click_count: int = Field(default=0, ge=0, le=100000)
    scroll_count: int = Field(default=0, ge=0, le=100000)
    keyboard_count: int = Field(default=0, ge=0, le=100000)
    window_switch_count: int = Field(default=0, ge=0, le=10000)
    stuck_touch_seconds: int = Field(default=0, ge=0, le=86400)
    stationary_pointer_seconds: int = Field(default=0, ge=0, le=86400)
    held_key_seconds: int = Field(default=0, ge=0, le=86400)
    repetitive_mouse_movement: bool = False
    repeated_pointer_positions: bool = False
    regular_input_intervals: bool = False
    continuous_mouse_press: bool = False
    held_keyboard_input: bool = False
    repetitive_clicking: bool = False
    sustained_pointer_low_variety: bool = False
    is_offline_synced: bool = False


class PresenceRespondIn(BaseModel):
    status: str  # 'CONFIRMED' | 'TIMED_OUT' | 'DEFERRED_MEETING' | 'DEFERRED_READING' | 'DEFERRED_ACCESSIBILITY' | 'DEFERRED_OFFLINE'
    deferral_reason: str = Field(default="", max_length=120)


class DisputeCreateIn(BaseModel):
    reason_category: str = "Reading"
    explanation: str = Field(min_length=3, max_length=800)


class DisputeReviewIn(BaseModel):
    decision: str  # 'APPROVED' | 'REJECTED' | 'ACKNOWLEDGED'
    remarks: str = Field(min_length=2, max_length=500)


def _serialize_event(ev: ActivityAuthenticityEvent, emp: Employee | None = None) -> dict:
    try:
        flags = json.loads(ev.anomaly_flags_json or "[]")
    except Exception:
        flags = []
    return {
        "id": ev.id,
        "event_uid": ev.event_uid,
        "employee_id": ev.employee_id,
        "employee_name": emp.name if emp else "",
        "employee_code": emp.employee_code if emp else "",
        "department": emp.department if emp else "",
        "session_id": ev.session_id,
        "window_start": ev.window_start,
        "window_end": ev.window_end,
        "source_mode": ev.source_mode,
        "telemetry_complete": ev.telemetry_complete,
        "capability_status": ev.capability_status,
        "classification": ev.classification,
        "anomaly_category": ev.anomaly_category,
        "anomaly_flags": flags,
        "variety_score": ev.variety_score,
        "mouse_move_count": ev.mouse_move_count,
        "mouse_click_count": ev.mouse_click_count,
        "scroll_count": ev.scroll_count,
        "keyboard_count": ev.keyboard_count,
        "window_switch_count": ev.window_switch_count,
        "stuck_touch_seconds": ev.stuck_touch_seconds,
        "stationary_pointer_seconds": ev.stationary_pointer_seconds,
        "held_key_seconds": ev.held_key_seconds,
        "repetitive_pattern_flag": ev.repetitive_pattern_flag,
        "corroborated_portal": ev.corroborated_portal,
        "explanation_status": ev.explanation_status,
        "is_offline_synced": ev.is_offline_synced,
        "created_at": ev.created_at,
    }


def _serialize_presence(p: PresenceCheck, emp: Employee | None = None) -> dict:
    return {
        "id": p.id,
        "check_uid": p.check_uid,
        "employee_id": p.employee_id,
        "employee_name": emp.name if emp else "",
        "session_id": p.session_id,
        "trigger_reason": p.trigger_reason,
        "status": p.status,
        "timeout_seconds": p.timeout_seconds,
        "prompted_at": p.prompted_at,
        "responded_at": p.responded_at,
        "cooldown_until": p.cooldown_until,
        "deferral_reason": p.deferral_reason,
        "button_x_pct": p.button_x_pct,
        "button_y_pct": p.button_y_pct,
    }


def _serialize_dispute(d: AuthenticityDispute, emp: Employee | None = None) -> dict:
    return {
        "id": d.id,
        "authenticity_event_id": d.authenticity_event_id,
        "employee_id": d.employee_id,
        "employee_name": emp.name if emp else "",
        "reason_category": d.reason_category,
        "explanation": d.explanation,
        "status": d.status,
        "reviewed_by": d.reviewed_by,
        "review_remarks": d.review_remarks,
        "created_at": d.created_at,
        "reviewed_at": d.reviewed_at,
    }


def _in_active_call_or_meeting(db: Session, employee_id: int) -> bool:
    cutoff = (datetime.now(timezone.utc) - timedelta(minutes=15)).isoformat()
    rec = db.scalar(
        select(BusinessPortalRecord)
        .where(
            BusinessPortalRecord.employee_id == employee_id,
            BusinessPortalRecord.portal_name.in_(("Caller ID", "Communication")),
            BusinessPortalRecord.created_at >= cutoff,
        )
        .limit(1)
    )
    return rec is not None


def _expire_stale_pending_checks(db: Session, employee_id: int | None = None) -> bool:
    """Auto-expire stale PENDING presence checks whose timeout_seconds + 15s grace already elapsed."""
    q = select(PresenceCheck).where(PresenceCheck.status == "PENDING")
    if employee_id is not None:
        q = q.where(PresenceCheck.employee_id == employee_id)
    stale = list(db.scalars(q))
    if not stale:
        return False
    now_dt = datetime.now(timezone.utc)
    changed = False
    for chk in stale:
        try:
            prompted_dt = datetime.fromisoformat(str(chk.prompted_at).replace("Z", "+00:00"))
            if prompted_dt.tzinfo is None:
                prompted_dt = prompted_dt.replace(tzinfo=timezone.utc)
            grace = int(chk.timeout_seconds or 75) + 15
            if now_dt > prompted_dt + timedelta(seconds=grace):
                chk.status = "TIMED_OUT"
                changed = True
        except Exception:
            continue
    if changed:
        db.flush()
    return changed


def _maybe_trigger_presence_check(db: Session, employee_id: int, session_id: int, cfg: dict, reason: str) -> PresenceCheck | None:
    _expire_stale_pending_checks(db, employee_id)
    now_dt = datetime.now(timezone.utc)
    now_str = now_dt.isoformat()

    pending = db.scalar(
        select(PresenceCheck).where(PresenceCheck.employee_id == employee_id, PresenceCheck.status == "PENDING")
    )
    if pending:
        return pending

    latest = db.scalar(
        select(PresenceCheck)
        .where(PresenceCheck.employee_id == employee_id)
        .order_by(PresenceCheck.id.desc())
        .limit(1)
    )
    if latest and latest.cooldown_until and latest.cooldown_until > now_str:
        return None

    if _in_active_call_or_meeting(db, employee_id):
        suppressed = PresenceCheck(
            check_uid=f"chk-{uuid.uuid4().hex[:12]}",
            employee_id=employee_id,
            session_id=session_id,
            trigger_reason=reason,
            status="SUPPRESSED_CALL",
            timeout_seconds=int(cfg.get("presence_timeout_sec", 75)),
            prompted_at=now_str,
            responded_at=now_str,
            cooldown_until=(now_dt + timedelta(minutes=int(cfg.get("presence_cooldown_min", 25)))).isoformat(),
            deferral_reason="Active Caller ID / Communication session",
            button_x_pct=50,
            button_y_pct=50,
            created_at=now_str,
        )
        db.add(suppressed)
        db.flush()
        return None

    chk = PresenceCheck(
        check_uid=f"chk-{uuid.uuid4().hex[:12]}",
        employee_id=employee_id,
        session_id=session_id,
        trigger_reason=reason,
        status="PENDING",
        timeout_seconds=int(cfg.get("presence_timeout_sec", 75)),
        prompted_at=now_str,
        cooldown_until=(now_dt + timedelta(minutes=int(cfg.get("presence_cooldown_min", 25)))).isoformat(),
        button_x_pct=random.randint(15, 75),
        button_y_pct=random.randint(20, 75),
        created_at=now_str,
    )
    db.add(chk)
    db.flush()
    return chk


@router.get("/config")
def read_authenticity_config(user: Employee = Depends(get_current_user), db: Session = Depends(get_db)):
    return get_authenticity_config(db)


@router.put("/config")
def update_authenticity_config(
    payload: AuthenticityConfigIn,
    user: Employee = Depends(require_roles("ADMIN")),
    db: Session = Depends(get_db),
):
    cfg = get_authenticity_config(db)
    if payload.variety_weights is not None:
        w = payload.variety_weights.model_dump()
        if sum(w.values()) != 100:
            raise HTTPException(status_code=422, detail="Input variety weights must sum to 100%.")
        cfg["variety_weights"] = w

    cfg["enabled"] = payload.enabled
    cfg["stuck_touch_threshold_sec"] = payload.stuck_touch_threshold_sec
    cfg["held_key_threshold_sec"] = payload.held_key_threshold_sec
    cfg["stationary_tolerance_px"] = payload.stationary_tolerance_px
    cfg["stationary_duration_sec"] = payload.stationary_duration_sec
    cfg["presence_timeout_sec"] = payload.presence_timeout_sec
    cfg["presence_cooldown_min"] = payload.presence_cooldown_min

    row = db.scalar(select(SystemSetting).where(SystemSetting.key == SETTING_KEY))
    serialized = json.dumps(cfg)
    if row:
        row.value_json = serialized
        row.updated_by = user.id
        row.updated_at = now_iso()
    else:
        db.add(SystemSetting(key=SETTING_KEY, value_json=serialized, updated_by=user.id, updated_at=now_iso()))

    record_audit(
        db,
        actor_id=user.id,
        action="authenticity_config_updated",
        entity_type="system_setting",
        entity_id=SETTING_KEY,
        details={"enabled": cfg["enabled"]},
    )
    db.commit()
    return cfg


@router.post("/summaries", status_code=201)
def ingest_authenticity_summary(
    payload: AuthenticitySummaryIn,
    user: Employee = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    cfg = get_authenticity_config(db)
    if not cfg.get("enabled", False):
        return {"enabled": False, "status": "feature_disabled"}

    if payload.end_time if hasattr(payload, "end_time") else False:
        pass
    if payload.window_end <= payload.window_start:
        raise HTTPException(status_code=422, detail="window_end must be after window_start")
    if payload.source_mode not in ("electron", "browser_limited"):
        raise HTTPException(status_code=422, detail="source_mode must be electron or browser_limited")

    existing = db.scalar(
        select(ActivityAuthenticityEvent).where(ActivityAuthenticityEvent.event_uid == payload.event_uid)
    )
    if existing:
        return {"status": "duplicate_ignored", "event": _serialize_event(existing, user)}

    active_session = db.scalar(
        select(WorkSession).where(WorkSession.employee_id == user.id, WorkSession.ended.is_(None))
    )
    if not active_session:
        raise HTTPException(status_code=400, detail="Activity monitoring requires an active authorized work session.")

    # Prefer system-wide Electron telemetry when browser and desktop summaries overlap
    w_start_iso = payload.window_start.astimezone(timezone.utc).isoformat()
    w_end_iso = payload.window_end.astimezone(timezone.utc).isoformat()
    if payload.source_mode == "browser_limited":
        electron_overlap = db.scalar(
            select(ActivityAuthenticityEvent).where(
                ActivityAuthenticityEvent.employee_id == user.id,
                ActivityAuthenticityEvent.source_mode == "electron",
                ActivityAuthenticityEvent.window_start <= w_end_iso,
                ActivityAuthenticityEvent.window_end >= w_start_iso,
            )
        )
        if electron_overlap:
            return {"status": "superseded_by_desktop", "event": _serialize_event(electron_overlap, user)}

    device_id = None
    if payload.device_uid:
        dev = db.scalar(select(DesktopDevice).where(DesktopDevice.device_uid == payload.device_uid))
        if dev:
            device_id = dev.id

    corroborated = find_corroborating_portal(db, user.id, payload.window_start, payload.window_end)
    result = evaluate_authenticity_window(
        mouse_move_count=payload.mouse_move_count,
        mouse_click_count=payload.mouse_click_count,
        scroll_count=payload.scroll_count,
        keyboard_count=payload.keyboard_count,
        window_switch_count=payload.window_switch_count,
        stuck_touch_seconds=payload.stuck_touch_seconds,
        stationary_pointer_seconds=payload.stationary_pointer_seconds,
        held_key_seconds=payload.held_key_seconds,
        repetitive_mouse_movement=payload.repetitive_mouse_movement,
        repeated_pointer_positions=payload.repeated_pointer_positions,
        regular_input_intervals=payload.regular_input_intervals,
        continuous_mouse_press=payload.continuous_mouse_press,
        held_keyboard_input=payload.held_keyboard_input,
        repetitive_clicking=payload.repetitive_clicking,
        sustained_pointer_low_variety=payload.sustained_pointer_low_variety,
        telemetry_complete=payload.telemetry_complete,
        source_mode=payload.source_mode,
        corroborated_portal=corroborated,
        config=cfg,
    )

    ev = ActivityAuthenticityEvent(
        event_uid=payload.event_uid,
        employee_id=user.id,
        session_id=active_session.id,
        device_id=device_id,
        window_start=w_start_iso,
        window_end=w_end_iso,
        source_mode=payload.source_mode,
        telemetry_complete=payload.telemetry_complete,
        capability_status=payload.capability_status,
        classification=result["classification"],
        anomaly_category=result["anomaly_category"],
        anomaly_flags_json=json.dumps(result["anomaly_flags"]),
        variety_score=result["variety_score"],
        mouse_move_count=payload.mouse_move_count,
        mouse_click_count=payload.mouse_click_count,
        scroll_count=payload.scroll_count,
        keyboard_count=payload.keyboard_count,
        window_switch_count=payload.window_switch_count,
        stuck_touch_seconds=payload.stuck_touch_seconds,
        stationary_pointer_seconds=payload.stationary_pointer_seconds,
        held_key_seconds=payload.held_key_seconds,
        repetitive_pattern_flag=result["repetitive_pattern_flag"],
        corroborated_portal=corroborated,
        explanation_status="NONE",
        is_offline_synced=payload.is_offline_synced,
        created_at=now_iso(),
    )
    db.add(ev)
    db.flush()

    presence_prompt = None
    if result["classification"] == "IDLE" and not corroborated:
        # IDLE already requires stationary_duration_sec (default 180s) of zero input
        presence_prompt = _maybe_trigger_presence_check(
            db, user.id, active_session.id, cfg, "SUSTAINED_IDLE"
        )
    elif result["classification"] == "SUSPICIOUS" and not corroborated:
        # Trigger presence check if sustained (2+ consecutive SUSPICIOUS windows)
        recent_susp = list(
            db.scalars(
                select(ActivityAuthenticityEvent)
                .where(
                    ActivityAuthenticityEvent.employee_id == user.id,
                    ActivityAuthenticityEvent.classification == "SUSPICIOUS",
                )
                .order_by(ActivityAuthenticityEvent.id.desc())
                .limit(2)
            )
        )
        if len(recent_susp) >= 2:
            presence_prompt = _maybe_trigger_presence_check(
                db, user.id, active_session.id, cfg, result["anomaly_category"]
            )

    db.commit()
    return {
        "enabled": True,
        "status": "recorded",
        "event": _serialize_event(ev, user),
        "presence_check": _serialize_presence(presence_prompt, user) if presence_prompt else None,
    }


@router.get("/my")
def my_authenticity_records(user: Employee = Depends(get_current_user), db: Session = Depends(get_db)):
    cfg = get_authenticity_config(db)
    if _expire_stale_pending_checks(db, user.id):
        db.commit()
    events = list(
        db.scalars(
            select(ActivityAuthenticityEvent)
            .where(ActivityAuthenticityEvent.employee_id == user.id)
            .order_by(ActivityAuthenticityEvent.id.desc())
            .limit(60)
        )
    )
    checks = list(
        db.scalars(
            select(PresenceCheck)
            .where(PresenceCheck.employee_id == user.id)
            .order_by(PresenceCheck.id.desc())
            .limit(20)
        )
    )
    disputes = list(
        db.scalars(
            select(AuthenticityDispute)
            .where(AuthenticityDispute.employee_id == user.id)
            .order_by(AuthenticityDispute.id.desc())
            .limit(20)
        )
    )
    pending_check = next((c for c in checks if c.status == "PENDING"), None)
    return {
        "enabled": cfg.get("enabled", False),
        "privacy_notice": cfg.get("privacy_notice", ""),
        "events": [_serialize_event(e, user) for e in events],
        "presence_checks": [_serialize_presence(c, user) for c in checks],
        "pending_presence_check": _serialize_presence(pending_check, user) if pending_check else None,
        "disputes": [_serialize_dispute(d, user) for d in disputes],
    }


@router.post("/presence-checks/trigger")
def trigger_presence_check(
    reason: str = "manual_verification",
    user: Employee = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    cfg = get_authenticity_config(db)
    if not cfg.get("enabled", False):
        raise HTTPException(status_code=400, detail="Activity Authenticity Detection is disabled.")
    active_session = db.scalar(
        select(WorkSession).where(WorkSession.employee_id == user.id, WorkSession.ended.is_(None))
    )
    if not active_session:
        raise HTTPException(status_code=400, detail="No active work session.")
    chk = _maybe_trigger_presence_check(db, user.id, active_session.id, cfg, reason)
    db.commit()
    return {"presence_check": _serialize_presence(chk, user) if chk else None}


@router.post("/presence-checks/{check_uid}/respond")
def respond_presence_check(
    check_uid: str,
    payload: PresenceRespondIn,
    user: Employee = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    allowed_statuses = {
        "CONFIRMED",
        "TIMED_OUT",
        "DEFERRED_MEETING",
        "DEFERRED_READING",
        "DEFERRED_ACCESSIBILITY",
        "DEFERRED_OFFLINE",
    }
    if payload.status not in allowed_statuses:
        raise HTTPException(status_code=422, detail="Invalid presence check response status.")
    chk = db.scalar(select(PresenceCheck).where(PresenceCheck.check_uid == check_uid))
    if not chk or chk.employee_id != user.id:
        raise HTTPException(status_code=404, detail="Presence check not found.")

    chk.status = payload.status
    chk.responded_at = now_iso()
    chk.deferral_reason = payload.deferral_reason
    record_audit(
        db,
        actor_id=user.id,
        action="presence_check_responded",
        entity_type="presence_check",
        entity_id=chk.check_uid,
        details={"status": payload.status},
    )
    db.commit()
    return _serialize_presence(chk, user)


@router.get("/presence-checks")
def list_presence_checks(
    employee_id: int | None = None,
    user: Employee = Depends(require_roles("ADMIN", "MANAGEMENT", "MANAGER")),
    db: Session = Depends(get_db),
):
    ids = visible_employee_ids(db, user)
    if employee_id is not None:
        assert_employee_in_scope(db, user, employee_id)
        ids = [employee_id]
    rows = list(
        db.scalars(
            select(PresenceCheck)
            .where(PresenceCheck.employee_id.in_(ids))
            .order_by(PresenceCheck.id.desc())
            .limit(100)
        )
    )
    emps = {e.id: e for e in db.scalars(select(Employee).where(Employee.id.in_(ids)))}
    return [_serialize_presence(r, emps.get(r.employee_id)) for r in rows]


@router.get("/dashboard")
def authenticity_dashboard(
    start_date: str | None = None,
    end_date: str | None = None,
    employee_id: int | None = None,
    department: str | None = None,
    classification: str | None = None,
    anomaly_category: str | None = None,
    user: Employee = Depends(require_roles("ADMIN", "MANAGEMENT")),
    db: Session = Depends(get_db),
):
    cfg = get_authenticity_config(db)
    ids = visible_employee_ids(db, user)
    emp_q = select(Employee).where(Employee.id.in_(ids), Employee.active == True)  # noqa: E712
    if employee_id is not None:
        assert_employee_in_scope(db, user, employee_id)
        emp_q = emp_q.where(Employee.id == employee_id)
    if department:
        emp_q = emp_q.where(Employee.department == department)
    employees = list(db.scalars(emp_q.order_by(Employee.id)))
    emp_map = {e.id: e for e in employees}
    scoped_ids = list(emp_map.keys()) or [-1]

    ev_q = select(ActivityAuthenticityEvent).where(ActivityAuthenticityEvent.employee_id.in_(scoped_ids))
    if start_date:
        ev_q = ev_q.where(ActivityAuthenticityEvent.window_start >= start_date)
    if end_date:
        ev_q = ev_q.where(ActivityAuthenticityEvent.window_start <= f"{end_date}T23:59:59")
    if classification:
        ev_q = ev_q.where(ActivityAuthenticityEvent.classification == classification)
    if anomaly_category:
        ev_q = ev_q.where(ActivityAuthenticityEvent.anomaly_category == anomaly_category)
    events = list(db.scalars(ev_q.order_by(ActivityAuthenticityEvent.id.desc()).limit(1000)))

    checks = list(
        db.scalars(select(PresenceCheck).where(PresenceCheck.employee_id.in_(scoped_ids)).order_by(PresenceCheck.id.desc()))
    )
    disputes = list(
        db.scalars(
            select(AuthenticityDispute)
            .where(AuthenticityDispute.employee_id.in_(scoped_ids))
            .order_by(AuthenticityDispute.id.desc())
        )
    )

    by_emp: dict[int, list[ActivityAuthenticityEvent]] = {eid: [] for eid in emp_map}
    for ev in events:
        by_emp.setdefault(ev.employee_id, []).append(ev)

    rows = []
    active_emps = 0
    idle_emps = 0
    anom_emps = 0
    unver_emps = 0
    for eid, emp in emp_map.items():
        evs = by_emp.get(eid, [])
        if anomaly_category and not evs:
            continue
        latest = evs[0].classification if evs else "UNVERIFIED"
        if classification and latest != classification:
            continue
        if latest == "ACTIVE":
            active_emps += 1
        elif latest == "IDLE":
            idle_emps += 1
        elif latest == "SUSPICIOUS":
            anom_emps += 1
        else:
            unver_emps += 1

        emp_checks = [c for c in checks if c.employee_id == eid]
        latest_chk = emp_checks[0].status if emp_checks else "NONE"
        active_min = sum(1 for e in evs if e.classification == "ACTIVE")
        idle_min = sum(1 for e in evs if e.classification == "IDLE")
        susp_min = sum(1 for e in evs if e.classification == "SUSPICIOUS")
        unver_min = sum(1 for e in evs if e.classification == "UNVERIFIED")
        anom_count = sum(1 for e in evs if e.repetitive_pattern_flag or e.anomaly_category != "NONE")

        rows.append(
            {
                "employee_id": eid,
                "employee_code": emp.employee_code or f"EMP-{eid:03d}",
                "employee_name": emp.name,
                "department": emp.department,
                "online_minutes": len(evs),
                "validated_active_minutes": active_min,
                "idle_minutes": idle_min,
                "suspicious_minutes": susp_min,
                "unverified_minutes": unver_min,
                "latest_status": latest,
                "anomaly_count": anom_count,
                "presence_status": latest_chk,
            }
        )

    anomalies = [
        _serialize_event(e, emp_map.get(e.employee_id))
        for e in events
        if e.classification == "SUSPICIOUS" or e.repetitive_pattern_flag or e.anomaly_category != "NONE"
    ][:100]

    return {
        "enabled": cfg.get("enabled", False),
        "summary": {
            "total_monitored_employees": len(employees),
            "currently_active_employees": active_emps,
            "idle_employees": idle_emps,
            "employees_with_anomalies": anom_emps,
            "unverified_employees": unver_emps,
            "presence_checks_triggered": len(checks),
            "presence_checks_completed": sum(1 for c in checks if c.status == "CONFIRMED"),
            "pending_disputes": sum(1 for d in disputes if d.status == "PENDING"),
        },
        "employees": rows,
        "anomalies": anomalies,
        "presence_checks": [_serialize_presence(c, emp_map.get(c.employee_id)) for c in checks[:50]],
        "disputes": [_serialize_dispute(d, emp_map.get(d.employee_id)) for d in disputes[:50]],
    }


@router.get("/employees/{employee_id}/report")
def employee_authenticity_report(
    employee_id: int,
    user: Employee = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    assert_employee_in_scope(db, user, employee_id)
    emp = db.get(Employee, employee_id)
    if not emp:
        raise HTTPException(status_code=404, detail="Employee not found.")

    events = list(
        db.scalars(
            select(ActivityAuthenticityEvent)
            .where(ActivityAuthenticityEvent.employee_id == employee_id)
            .order_by(ActivityAuthenticityEvent.window_start.asc())
            .limit(500)
        )
    )
    checks = list(
        db.scalars(
            select(PresenceCheck)
            .where(PresenceCheck.employee_id == employee_id)
            .order_by(PresenceCheck.id.desc())
            .limit(50)
        )
    )
    disputes = list(
        db.scalars(
            select(AuthenticityDispute)
            .where(AuthenticityDispute.employee_id == employee_id)
            .order_by(AuthenticityDispute.id.desc())
            .limit(50)
        )
    )
    portal_evidence = list(
        db.scalars(
            select(BusinessPortalRecord)
            .where(BusinessPortalRecord.employee_id == employee_id)
            .order_by(BusinessPortalRecord.id.desc())
            .limit(20)
        )
    )

    hourly: dict[str, list[float]] = {}
    for ev in events:
        hr = ev.window_start[:13] + ":00"
        hourly.setdefault(hr, []).append(ev.variety_score)
    hourly_chart = [
        {"hour": hr, "avg_variety_score": round(sum(vals) / len(vals), 1), "windows": len(vals)}
        for hr, vals in sorted(hourly.items())
    ]

    return {
        "employee": {"id": emp.id, "name": emp.name, "employee_code": emp.employee_code, "department": emp.department},
        "online_minutes": len(events),
        "validated_active_minutes": sum(1 for e in events if e.classification == "ACTIVE"),
        "idle_minutes": sum(1 for e in events if e.classification == "IDLE"),
        "suspicious_minutes": sum(1 for e in events if e.classification == "SUSPICIOUS"),
        "unverified_minutes": sum(1 for e in events if e.classification == "UNVERIFIED"),
        "timeline": [_serialize_event(e, emp) for e in reversed(events)],
        "hourly_variety_chart": hourly_chart,
        "stuck_touch_history": [_serialize_event(e, emp) for e in events if e.stuck_touch_seconds > 0],
        "stationary_pointer_history": [_serialize_event(e, emp) for e in events if e.stationary_pointer_seconds > 0],
        "repetitive_input_history": [_serialize_event(e, emp) for e in events if e.repetitive_pattern_flag],
        "presence_history": [_serialize_presence(c, emp) for c in checks],
        "work_output_evidence": [
            {"id": p.id, "portal": p.portal_name, "title": p.title, "status": p.status, "created_at": p.created_at}
            for p in portal_evidence
        ],
        "disputes": [_serialize_dispute(d, emp) for d in disputes],
    }


@router.get("/events/{event_id}")
def get_authenticity_event_detail(
    event_id: int,
    user: Employee = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ev = db.get(ActivityAuthenticityEvent, event_id)
    if not ev:
        raise HTTPException(status_code=404, detail="Activity event not found.")
    assert_employee_in_scope(db, user, ev.employee_id)
    emp = db.get(Employee, ev.employee_id)
    disputes = list(
        db.scalars(select(AuthenticityDispute).where(AuthenticityDispute.authenticity_event_id == ev.id))
    )
    checks = list(
        db.scalars(
            select(PresenceCheck)
            .where(PresenceCheck.employee_id == ev.employee_id, PresenceCheck.session_id == ev.session_id)
            .order_by(PresenceCheck.id.desc())
            .limit(3)
        )
    )
    return {
        "event": _serialize_event(ev, emp),
        "presence_checks": [_serialize_presence(c, emp) for c in checks],
        "disputes": [_serialize_dispute(d, emp) for d in disputes],
    }


@router.post("/events/{event_id}/request-explanation")
def request_employee_explanation(
    event_id: int,
    user: Employee = Depends(require_roles("ADMIN", "MANAGEMENT", "MANAGER")),
    db: Session = Depends(get_db),
):
    ev = db.get(ActivityAuthenticityEvent, event_id)
    if not ev:
        raise HTTPException(status_code=404, detail="Activity event not found.")
    assert_employee_in_scope(db, user, ev.employee_id)
    ev.explanation_status = "REQUESTED"
    db.add(
        Notification(
            employee_id=ev.employee_id,
            title="Activity Clarification Requested",
            message=f"Please provide context for your activity window starting {ev.window_start[:16]}.",
            category="authenticity",
            link_path="/approvals",
            created_at=now_iso(),
        )
    )
    record_audit(db, actor_id=user.id, action="authenticity_explanation_requested", entity_type="authenticity_event", entity_id=str(ev.id))
    db.commit()
    return {"status": "requested", "event_id": ev.id}


@router.post("/events/{event_id}/dispute", status_code=201)
def submit_authenticity_dispute(
    event_id: int,
    payload: DisputeCreateIn,
    user: Employee = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ev = db.get(ActivityAuthenticityEvent, event_id)
    if not ev or ev.employee_id != user.id:
        raise HTTPException(status_code=404, detail="Activity event not found.")
    if payload.reason_category not in ALLOWED_DISPUTE_REASONS:
        raise HTTPException(status_code=422, detail="Invalid reason category.")

    dispute = AuthenticityDispute(
        authenticity_event_id=ev.id,
        employee_id=user.id,
        reason_category=payload.reason_category,
        explanation=payload.explanation,
        status="PENDING",
        created_at=now_iso(),
    )
    ev.explanation_status = "DISPUTED"
    db.add(dispute)
    db.flush()

    # Notify Admins (and reporting manager) in the Notifications section
    notify_ids = set(db.scalars(select(Employee.id).where(Employee.active == True, Employee.role == "ADMIN")))  # noqa: E712
    if user.manager_id:
        notify_ids.add(user.manager_id)
    ts_now = now_iso()
    for target_id in notify_ids:
        if target_id == user.id:
            continue
        db.add(
            Notification(
                employee_id=target_id,
                title="Activity Explanation Submitted",
                message=f"{user.name} submitted an explanation ({payload.reason_category}): {payload.explanation[:120]}",
                category="authenticity",
                link_path="/authenticity",
                created_at=ts_now,
            )
        )

    record_audit(
        db,
        actor_id=user.id,
        action="authenticity_dispute_submitted",
        entity_type="authenticity_dispute",
        entity_id=str(dispute.id),
        details={"reason": payload.reason_category},
    )
    db.commit()
    return _serialize_dispute(dispute, user)


@router.get("/disputes")
def list_authenticity_disputes(
    user: Employee = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ids = visible_employee_ids(db, user)
    rows = list(
        db.scalars(
            select(AuthenticityDispute)
            .where(AuthenticityDispute.employee_id.in_(ids))
            .order_by(AuthenticityDispute.id.desc())
            .limit(100)
        )
    )
    emps = {e.id: e for e in db.scalars(select(Employee).where(Employee.id.in_(ids)))}
    return [_serialize_dispute(d, emps.get(d.employee_id)) for d in rows]


@router.post("/disputes/{dispute_id}/review")
def review_authenticity_dispute(
    dispute_id: int,
    payload: DisputeReviewIn,
    user: Employee = Depends(require_roles("ADMIN", "MANAGEMENT", "MANAGER")),
    db: Session = Depends(get_db),
):
    if payload.decision not in ("APPROVED", "REJECTED", "ACKNOWLEDGED"):
        raise HTTPException(status_code=422, detail="Decision must be APPROVED, REJECTED, or ACKNOWLEDGED.")
    dispute = db.get(AuthenticityDispute, dispute_id)
    if not dispute:
        raise HTTPException(status_code=404, detail="Dispute not found.")
    assert_employee_in_scope(db, user, dispute.employee_id)
    if dispute.employee_id == user.id:
        raise HTTPException(status_code=403, detail="Self-review is prohibited.")

    dispute.status = payload.decision
    dispute.reviewed_by = user.id
    dispute.review_remarks = payload.remarks
    dispute.reviewed_at = now_iso()

    ev = db.get(ActivityAuthenticityEvent, dispute.authenticity_event_id)
    emp = db.get(Employee, dispute.employee_id)
    if ev:
        ev.explanation_status = "APPROVED" if payload.decision in ("APPROVED", "ACKNOWLEDGED") else "REJECTED"
        if payload.decision in ("APPROVED", "ACKNOWLEDGED"):
            ev.classification = "ACTIVE"
        if emp:
            calculate_employee_day(db, emp, ev.window_start[:10])

    db.add(
        Notification(
            employee_id=dispute.employee_id,
            title=f"Activity Explanation {payload.decision.title()}",
            message=payload.remarks,
            category="authenticity",
            link_path="/approvals",
            created_at=now_iso(),
        )
    )
    record_audit(
        db,
        actor_id=user.id,
        action="authenticity_dispute_reviewed",
        entity_type="authenticity_dispute",
        entity_id=str(dispute.id),
        details={"decision": payload.decision},
    )
    db.commit()
    emp = db.get(Employee, dispute.employee_id)
    return _serialize_dispute(dispute, emp)
