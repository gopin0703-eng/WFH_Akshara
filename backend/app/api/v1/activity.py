"""Desktop device registration, activity batch sync, app/website usage, and privacy notices."""
from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ...core.database import get_db, now_iso
from ...models.entities import (
    ActivityEvent,
    ApplicationUsage,
    AuthorizationRecord,
    DesktopDevice,
    Employee,
    PrivacyNotice,
    ScreenshotEvent,
    SystemSetting,
    WebcamAttentionEvent,
    WebsiteCategoryEvent,
    WorkSession,
)
from ...security.audit import record_audit
from ...security.rbac import assert_employee_in_scope, get_current_user, require_roles, visible_employee_ids

router = APIRouter(tags=["Activity & Privacy"])

WEBSITE_CATEGORIES = [
    "Business applications",
    "Research and learning",
    "Recruitment",
    "Client communication",
    "Development tools",
    "Personal",
    "Unclassified",
]


class DeviceRegisterIn(BaseModel):
    device_uid: str = Field(min_length=3, max_length=120)
    hostname: str = ""
    os_name: str = "Windows"
    os_version: str = ""
    agent_version: str = "1.0.0"


class HeartbeatIn(BaseModel):
    device_uid: str
    connectivity_status: str = "ONLINE"
    monitoring_authorized: bool = False


class ActivityBatchItem(BaseModel):
    event_uid: str = Field(min_length=3, max_length=120)
    event_type: str = "heartbeat"
    start_time: datetime
    end_time: datetime
    active_seconds: int = Field(default=0, ge=0, le=86400)
    idle_seconds: int = Field(default=0, ge=0, le=86400)
    continuous_inactivity_seconds: int = Field(default=0, ge=0, le=86400)
    interaction_count: int = Field(default=0, ge=0, le=100000)
    keyboard_count: int = Field(default=0, ge=0, le=100000)
    mouse_move_count: int = Field(default=0, ge=0, le=100000)
    mouse_click_count: int = Field(default=0, ge=0, le=100000)
    scroll_count: int = Field(default=0, ge=0, le=100000)
    last_interaction_at: datetime | None = None
    is_offline_synced: bool = False
    is_simulated: bool = True
    app_name: str | None = None
    app_category: str = "business_app"
    domain: str | None = None
    website_category: str = "Unclassified"


class ActivityBatchIn(BaseModel):
    device_uid: str | None = None
    events: list[ActivityBatchItem]


class ConsentIn(BaseModel):
    feature_name: str
    authorized: bool
    notice_version: str = "1.0"


@router.get("/devices")
def list_devices(user: Employee = Depends(get_current_user), db: Session = Depends(get_db)):
    ids = visible_employee_ids(db, user)
    rows = db.scalars(select(DesktopDevice).where(DesktopDevice.employee_id.in_(ids)).order_by(DesktopDevice.id.desc()))
    return [
        {
            "id": d.id,
            "employee_id": d.employee_id,
            "device_uid": d.device_uid,
            "hostname": d.hostname,
            "os_name": d.os_name,
            "agent_version": d.agent_version,
            "last_heartbeat": d.last_heartbeat,
            "connectivity_status": d.connectivity_status,
            "monitoring_authorized": d.monitoring_authorized,
        }
        for d in rows
    ]


@router.post("/devices/register")
def register_device(payload: DeviceRegisterIn, user: Employee = Depends(get_current_user), db: Session = Depends(get_db)):
    ts = now_iso()
    dev = db.scalar(select(DesktopDevice).where(DesktopDevice.device_uid == payload.device_uid))
    if dev:
        dev.employee_id = user.id
        dev.hostname = payload.hostname
        dev.os_name = payload.os_name
        dev.os_version = payload.os_version
        dev.agent_version = payload.agent_version
        dev.last_heartbeat = ts
        dev.connectivity_status = "ONLINE"
    else:
        dev = DesktopDevice(
            employee_id=user.id,
            device_uid=payload.device_uid,
            hostname=payload.hostname,
            os_name=payload.os_name,
            os_version=payload.os_version,
            agent_version=payload.agent_version,
            last_heartbeat=ts,
            connectivity_status="ONLINE",
            monitoring_authorized=False,
            created_at=ts,
        )
        db.add(dev)
        db.flush()
    db.commit()
    return {"id": dev.id, "device_uid": dev.device_uid, "status": "registered"}


@router.post("/devices/heartbeat")
def device_heartbeat(payload: HeartbeatIn, user: Employee = Depends(get_current_user), db: Session = Depends(get_db)):
    dev = db.scalar(select(DesktopDevice).where(DesktopDevice.device_uid == payload.device_uid, DesktopDevice.employee_id == user.id))
    if not dev:
        raise HTTPException(status_code=404, detail="Device not registered")
    dev.last_heartbeat = now_iso()
    dev.connectivity_status = payload.connectivity_status
    dev.monitoring_authorized = payload.monitoring_authorized
    db.commit()
    return {"status": "ok", "last_heartbeat": dev.last_heartbeat}


@router.post("/activity/batch")
def ingest_activity_batch(payload: ActivityBatchIn, user: Employee = Depends(get_current_user), db: Session = Depends(get_db)):
    if user.role not in ("EMPLOYEE", "MANAGER"):
        raise HTTPException(status_code=403, detail="Activity collection is only for employees/managers")

    dev = db.scalar(select(DesktopDevice).where(DesktopDevice.device_uid == payload.device_uid)) if payload.device_uid else None
    sessions = list(db.scalars(select(WorkSession).where(WorkSession.employee_id == user.id)))
    accepted = 0
    duplicates = 0
    rejected_outside_session = 0
    ts = now_iso()

    for item in payload.events:
        if db.scalar(select(ActivityEvent).where(ActivityEvent.event_uid == item.event_uid)):
            duplicates += 1
            continue

        s_utc = item.start_time.astimezone(timezone.utc) if item.start_time.tzinfo else item.start_time.replace(tzinfo=timezone.utc)
        e_utc = item.end_time.astimezone(timezone.utc) if item.end_time.tzinfo else item.end_time.replace(tzinfo=timezone.utc)
        s_iso = s_utc.isoformat()
        e_iso = e_utc.isoformat()

        # Verify event falls within an authorized work session
        matching_ws = next(
            (
                ws
                for ws in sessions
                if ws.started <= e_iso and (ws.ended is None or ws.ended >= s_iso)
            ),
            None,
        )
        if not matching_ws:
            rejected_outside_session += 1
            continue

        total_interactions = item.interaction_count or (
            item.keyboard_count + item.mouse_move_count + item.mouse_click_count + item.scroll_count
        )
        last_int_iso = None
        if item.last_interaction_at:
            li = item.last_interaction_at
            last_int_iso = (li.astimezone(timezone.utc) if li.tzinfo else li.replace(tzinfo=timezone.utc)).isoformat()
        elif total_interactions > 0:
            last_int_iso = e_iso

        db.add(
            ActivityEvent(
                event_uid=item.event_uid,
                employee_id=user.id,
                session_id=matching_ws.id,
                device_id=dev.id if dev else None,
                event_type=item.event_type,
                start_time=s_iso,
                end_time=e_iso,
                active_seconds=item.active_seconds,
                idle_seconds=item.idle_seconds,
                continuous_inactivity_seconds=item.continuous_inactivity_seconds,
                interaction_count=total_interactions,
                keyboard_count=item.keyboard_count,
                mouse_move_count=item.mouse_move_count,
                mouse_click_count=item.mouse_click_count,
                scroll_count=item.scroll_count,
                last_interaction_at=last_int_iso,
                is_offline_synced=item.is_offline_synced,
                is_simulated=item.is_simulated,
                status="RECORDED",
                created_at=ts,
            )
        )

        if item.app_name:
            db.add(
                ApplicationUsage(
                    event_uid=f"app-{item.event_uid}",
                    employee_id=user.id,
                    session_id=matching_ws.id,
                    app_name=item.app_name,
                    category=item.app_category,
                    start_time=s_iso,
                    end_time=e_iso,
                    duration_seconds=max(0, int((e_utc - s_utc).total_seconds())),
                    is_approved=item.app_category in ("business_app", "Development tools", "Business applications"),
                    created_at=ts,
                )
            )
        if item.domain:
            cat = item.website_category if item.website_category in WEBSITE_CATEGORIES else "Unclassified"
            db.add(
                WebsiteCategoryEvent(
                    event_uid=f"web-{item.event_uid}",
                    employee_id=user.id,
                    session_id=matching_ws.id,
                    domain=item.domain,
                    category=cat,
                    start_time=s_iso,
                    end_time=e_iso,
                    duration_seconds=max(0, int((e_utc - s_utc).total_seconds())),
                    is_approved=cat != "Personal",
                    is_simulated=item.is_simulated,
                    created_at=ts,
                )
            )
        accepted += 1

    db.commit()
    return {
        "accepted": accepted,
        "duplicates": duplicates,
        "rejected_outside_session": rejected_outside_session,
    }


@router.get("/activity/events")
def list_activity_events(user: Employee = Depends(get_current_user), db: Session = Depends(get_db)):
    ids = visible_employee_ids(db, user)
    rows = db.scalars(select(ActivityEvent).where(ActivityEvent.employee_id.in_(ids)).order_by(ActivityEvent.id.desc()).limit(200))
    return [
        {
            "id": a.id,
            "event_uid": a.event_uid,
            "employee_id": a.employee_id,
            "event_type": a.event_type,
            "start_time": a.start_time,
            "end_time": a.end_time,
            "active_seconds": a.active_seconds,
            "idle_seconds": a.idle_seconds,
            "continuous_inactivity_seconds": a.continuous_inactivity_seconds,
            "interaction_count": a.interaction_count,
            "keyboard_count": a.keyboard_count,
            "mouse_move_count": a.mouse_move_count,
            "mouse_click_count": a.mouse_click_count,
            "scroll_count": a.scroll_count,
            "last_interaction_at": a.last_interaction_at,
            "is_offline_synced": a.is_offline_synced,
            "is_simulated": a.is_simulated,
        }
        for a in rows
    ]


@router.get("/activity/hourly-distribution")
def hourly_activity_distribution(
    day: str | None = None,
    employee_id: int | None = None,
    user: Employee = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Return 24-hour activity distribution, interaction frequencies, and inactivity metrics."""
    from ...core.database import now_utc

    target_id = employee_id or user.id
    assert_employee_in_scope(db, user, target_id)
    target_day = day or str(now_utc().date())

    buckets = {
        h: {
            "hour": f"{h:02d}:00",
            "active_seconds": 0,
            "idle_seconds": 0,
            "max_continuous_inactivity_seconds": 0,
            "keyboard_count": 0,
            "mouse_move_count": 0,
            "mouse_click_count": 0,
            "scroll_count": 0,
            "total_interactions": 0,
        }
        for h in range(24)
    }

    last_interaction_at: str | None = None
    max_inactivity = 0
    total_active = 0
    total_idle = 0

    rows = db.scalars(
        select(ActivityEvent)
        .where(ActivityEvent.employee_id == target_id)
        .order_by(ActivityEvent.start_time.asc())
    )
    for a in rows:
        if not a.start_time.startswith(target_day):
            continue
        try:
            hr = datetime.fromisoformat(a.start_time).hour
        except Exception:
            hr = 0
        b = buckets[hr]
        b["active_seconds"] += a.active_seconds
        b["idle_seconds"] += a.idle_seconds
        b["max_continuous_inactivity_seconds"] = max(b["max_continuous_inactivity_seconds"], a.continuous_inactivity_seconds)
        b["keyboard_count"] += a.keyboard_count
        b["mouse_move_count"] += a.mouse_move_count
        b["mouse_click_count"] += a.mouse_click_count
        b["scroll_count"] += a.scroll_count
        b["total_interactions"] += a.interaction_count

        total_active += a.active_seconds
        total_idle += a.idle_seconds
        max_inactivity = max(max_inactivity, a.continuous_inactivity_seconds)
        if a.last_interaction_at and (last_interaction_at is None or a.last_interaction_at > last_interaction_at):
            last_interaction_at = a.last_interaction_at

    return {
        "employee_id": target_id,
        "date": target_day,
        "last_interaction_at": last_interaction_at,
        "max_continuous_inactivity_seconds": max_inactivity,
        "total_active_seconds": total_active,
        "total_idle_seconds": total_idle,
        "hours": [buckets[h] for h in range(24)],
    }


@router.get("/applications")
def list_applications(user: Employee = Depends(get_current_user), db: Session = Depends(get_db)):
    ids = visible_employee_ids(db, user)
    rows = db.scalars(select(ApplicationUsage).where(ApplicationUsage.employee_id.in_(ids)).order_by(ApplicationUsage.id.desc()).limit(200))
    return [
        {
            "id": a.id,
            "employee_id": a.employee_id,
            "app_name": a.app_name,
            "category": a.category,
            "start_time": a.start_time,
            "end_time": a.end_time,
            "duration_seconds": a.duration_seconds,
            "is_approved": a.is_approved,
        }
        for a in rows
    ]


@router.get("/websites")
def list_websites(user: Employee = Depends(get_current_user), db: Session = Depends(get_db)):
    ids = visible_employee_ids(db, user)
    rows = db.scalars(select(WebsiteCategoryEvent).where(WebsiteCategoryEvent.employee_id.in_(ids)).order_by(WebsiteCategoryEvent.id.desc()).limit(200))
    return [
        {
            "id": w.id,
            "employee_id": w.employee_id,
            "domain": w.domain,
            "category": w.category,
            "start_time": w.start_time,
            "end_time": w.end_time,
            "duration_seconds": w.duration_seconds,
            "is_approved": w.is_approved,
            "is_simulated": w.is_simulated,
        }
        for w in rows
    ]


@router.get("/privacy/notice")
def get_privacy_notice(user: Employee = Depends(get_current_user), db: Session = Depends(get_db)):
    notice = db.scalar(select(PrivacyNotice).where(PrivacyNotice.is_active == True).order_by(PrivacyNotice.id.desc()))  # noqa: E712
    consents = list(db.scalars(select(AuthorizationRecord).where(AuthorizationRecord.employee_id == user.id)))
    return {
        "notice": {
            "version": notice.version if notice else "1.0",
            "title": notice.title if notice else "Akshara Transparent Work Monitoring Notice",
            "content": notice.content if notice else (
                "Monitoring operates strictly during your explicitly started work session and stops at shift completion. "
                "No typed characters, passwords, clipboard contents, private messages, or covert audio/video are collected. "
                "Webcam attention signals and screenshots are disabled by default and require separate explicit authorization."
            ),
            "effective_date": notice.effective_date if notice else "2026-01-01",
        },
        "authorizations": [
            {
                "feature_name": c.feature_name,
                "authorized": c.authorized,
                "notice_version": c.notice_version,
                "consented_at": c.consented_at,
            }
            for c in consents
        ],
    }


@router.post("/privacy/consent")
def record_consent(payload: ConsentIn, user: Employee = Depends(get_current_user), db: Session = Depends(get_db)):
    ts = now_iso()
    rec = db.scalar(
        select(AuthorizationRecord).where(
            AuthorizationRecord.employee_id == user.id,
            AuthorizationRecord.feature_name == payload.feature_name,
        )
    )
    if rec:
        rec.authorized = payload.authorized
        rec.notice_version = payload.notice_version
        rec.consented_at = ts
        rec.revoked_at = None if payload.authorized else ts
    else:
        rec = AuthorizationRecord(
            employee_id=user.id,
            feature_name=payload.feature_name,
            authorized=payload.authorized,
            notice_version=payload.notice_version,
            consented_at=ts,
        )
        db.add(rec)
    record_audit(db, actor_id=user.id, action="privacy_consent_updated", entity_type="authorization", entity_id=payload.feature_name, details={"authorized": payload.authorized})
    db.commit()
    return {"feature_name": rec.feature_name, "authorized": rec.authorized}


def _get_screenshot_settings(db: Session) -> tuple[int, int]:
    import json

    interval = 30
    retention = 30
    s_int = db.scalar(select(SystemSetting).where(SystemSetting.key == "screenshot_interval_minutes"))
    if s_int:
        try:
            interval = int(json.loads(s_int.value_json))
        except Exception:
            pass
    s_ret = db.scalar(select(SystemSetting).where(SystemSetting.key == "screenshot_retention_days"))
    if s_ret:
        try:
            retention = int(json.loads(s_ret.value_json))
        except Exception:
            pass
    return interval, retention


class ScreenshotConfigIn(BaseModel):
    interval_minutes: int = Field(ge=5, le=240)
    retention_days: int = Field(default=30, ge=1, le=365)


@router.post("/privacy/screenshot-config")
def update_screenshot_config(
    payload: ScreenshotConfigIn,
    user: Employee = Depends(require_roles("ADMIN", "MANAGEMENT")),
    db: Session = Depends(get_db),
):
    """Allow only ADMIN or MANAGEMENT to set the org-wide screenshot timer and retention."""
    import json

    ts = now_iso()
    for key, val, desc in [
        ("screenshot_interval_minutes", payload.interval_minutes, "Org-wide disclosed screenshot interval in minutes"),
        ("screenshot_retention_days", payload.retention_days, "Org-wide screenshot retention in days"),
    ]:
        row = db.scalar(select(SystemSetting).where(SystemSetting.key == key))
        if row:
            row.value_json = json.dumps(val)
            row.updated_by = user.id
            row.updated_at = ts
        else:
            db.add(
                SystemSetting(
                    key=key,
                    value_json=json.dumps(val),
                    description=desc,
                    updated_by=user.id,
                    updated_at=ts,
                )
            )
    record_audit(
        db,
        actor_id=user.id,
        action="screenshot_config_updated",
        entity_type="system_setting",
        entity_id="screenshot_timer",
        details={"interval_minutes": payload.interval_minutes, "retention_days": payload.retention_days},
    )
    db.commit()
    return {"interval_minutes": payload.interval_minutes, "retention_days": payload.retention_days}


@router.get("/privacy/monitoring-options")
def monitoring_options(user: Employee = Depends(get_current_user), db: Session = Depends(get_db)):
    """Explicitly report optional webcam/screenshot status (disabled by default, simulated only)."""
    webcam_auth = db.scalar(
        select(AuthorizationRecord).where(
            AuthorizationRecord.employee_id == user.id,
            AuthorizationRecord.feature_name == "webcam_attention",
        )
    )
    screen_auth = db.scalar(
        select(AuthorizationRecord).where(
            AuthorizationRecord.employee_id == user.id,
            AuthorizationRecord.feature_name == "screenshot_verification",
        )
    )
    interval_minutes, retention_days = _get_screenshot_settings(db)
    return {
        "webcam_attention": {
            "enabled": bool(webcam_auth and webcam_auth.authorized),
            "default_enabled": False,
            "mode": "simulated_supporting_indicator",
            "facial_recognition": False,
            "emotion_detection": False,
            "raw_video_retained": False,
            "note": "Disabled by default; requires explicit employee notice and consent. Supporting indicator only — never triggers automatic penalties.",
        },
        "screenshot_verification": {
            "enabled": bool(screen_auth and screen_auth.authorized),
            "default_enabled": False,
            "mode": "simulated_disclosed_capture",
            "continuous_recording": False,
            "interval_minutes": interval_minutes,
            "retention_days": retention_days,
            "sensitive_redaction": True,
            "note": "Disabled by default; limited disclosed captures only with retention limits and access audit trail.",
        },
    }


class WebcamSignalIn(BaseModel):
    event_uid: str | None = None
    face_present: bool = True
    face_visible: bool = True
    screen_facing_gaze: bool = True
    workstation_absent: bool = False
    is_simulated: bool = True


@router.post("/activity/webcam-signals", status_code=201)
def record_webcam_signal(
    payload: WebcamSignalIn,
    user: Employee = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Record a supporting-only webcam attention signal after explicit employee consent."""
    import uuid

    consent = db.scalar(
        select(AuthorizationRecord).where(
            AuthorizationRecord.employee_id == user.id,
            AuthorizationRecord.feature_name == "webcam_attention",
            AuthorizationRecord.authorized == True,  # noqa: E712
        )
    )
    if not consent:
        raise HTTPException(
            status_code=403,
            detail="Optional webcam attention signals require explicit employee notice and consent first.",
        )

    open_ws = db.scalar(select(WorkSession).where(WorkSession.employee_id == user.id, WorkSession.ended.is_(None)))
    if not open_ws:
        raise HTTPException(status_code=409, detail="Webcam signals can only be recorded during an active authorized work session.")

    uid = payload.event_uid or f"cam-{uuid.uuid4()}"
    if db.scalar(select(WebcamAttentionEvent).where(WebcamAttentionEvent.event_uid == uid)):
        return {"status": "duplicate", "event_uid": uid}

    ev = WebcamAttentionEvent(
        event_uid=uid,
        employee_id=user.id,
        session_id=open_ws.id,
        face_present=payload.face_present,
        face_visible=payload.face_visible,
        screen_facing_gaze=payload.screen_facing_gaze,
        workstation_absent=payload.workstation_absent,
        is_simulated=payload.is_simulated,
        supporting_indicator_only=True,
        recorded_at=now_iso(),
    )
    db.add(ev)
    db.commit()
    return {
        "id": ev.id,
        "event_uid": ev.event_uid,
        "face_present": ev.face_present,
        "face_visible": ev.face_visible,
        "screen_facing_gaze": ev.screen_facing_gaze,
        "workstation_absent": ev.workstation_absent,
        "supporting_indicator_only": True,
        "recorded_at": ev.recorded_at,
    }


@router.get("/activity/webcam-signals")
def list_webcam_signals(user: Employee = Depends(get_current_user), db: Session = Depends(get_db)):
    ids = visible_employee_ids(db, user)
    rows = list(
        db.scalars(
            select(WebcamAttentionEvent)
            .where(WebcamAttentionEvent.employee_id.in_(ids))
            .order_by(WebcamAttentionEvent.id.desc())
            .limit(100)
        )
    )
    return {
        "supporting_indicator_note": "Gaze and face signals are supporting indicators only, never an independent basis for automatic productivity penalties. No video, facial identity, or emotion is stored.",
        "events": [
            {
                "id": r.id,
                "employee_id": r.employee_id,
                "face_present": r.face_present,
                "face_visible": r.face_visible,
                "screen_facing_gaze": r.screen_facing_gaze,
                "workstation_absent": r.workstation_absent,
                "is_simulated": r.is_simulated,
                "recorded_at": r.recorded_at,
            }
            for r in rows
        ],
    }


class ScreenshotCaptureIn(BaseModel):
    event_uid: str | None = None
    trigger_type: str = "configurable_interval"
    interval_minutes: int = Field(default=30, ge=5, le=240)
    sensitive_redaction_applied: bool = True
    retention_days: int = Field(default=30, ge=1, le=365)
    summary_label: str = "Simulated disclosed workspace capture (sensitive areas redacted)"
    is_simulated: bool = True


@router.post("/activity/screenshots", status_code=201)
def record_screenshot_event(
    payload: ScreenshotCaptureIn,
    user: Employee = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Record a disclosed, retention-bound screenshot verification event after consent."""
    import uuid
    from datetime import timedelta
    from ...core.database import now_utc

    if payload.trigger_type not in ("configurable_interval", "review_trigger"):
        raise HTTPException(status_code=422, detail="trigger_type must be configurable_interval or review_trigger")

    consent = db.scalar(
        select(AuthorizationRecord).where(
            AuthorizationRecord.employee_id == user.id,
            AuthorizationRecord.feature_name == "screenshot_verification",
            AuthorizationRecord.authorized == True,  # noqa: E712
        )
    )
    if not consent:
        raise HTTPException(
            status_code=403,
            detail="Disclosed screenshot verification requires explicit employee authorization first.",
        )

    open_ws = db.scalar(select(WorkSession).where(WorkSession.employee_id == user.id, WorkSession.ended.is_(None)))
    if not open_ws:
        raise HTTPException(status_code=409, detail="Screenshots can only be captured during an active authorized work session.")

    uid = payload.event_uid or f"scr-{uuid.uuid4()}"
    cfg_interval, cfg_retention = _get_screenshot_settings(db)
    use_interval = cfg_interval if payload.interval_minutes == 30 else payload.interval_minutes
    use_retention = cfg_retention if payload.retention_days == 30 else payload.retention_days
    now_dt = now_utc()
    expires = (now_dt + timedelta(days=use_retention)).isoformat()
    ev = ScreenshotEvent(
        event_uid=uid,
        employee_id=user.id,
        session_id=open_ws.id,
        trigger_type=payload.trigger_type,
        interval_minutes=use_interval,
        sensitive_redaction_applied=payload.sensitive_redaction_applied,
        retention_days=use_retention,
        expires_at=expires,
        is_simulated=payload.is_simulated,
        summary_label=payload.summary_label[:200],
        captured_at=now_dt.isoformat(),
    )
    db.add(ev)
    db.flush()
    record_audit(
        db,
        actor_id=user.id,
        action="screenshot_captured",
        entity_type="screenshot_event",
        entity_id=str(ev.id),
        details={"trigger_type": ev.trigger_type, "retention_days": ev.retention_days, "redacted": ev.sensitive_redaction_applied},
    )
    db.commit()
    return {
        "id": ev.id,
        "event_uid": ev.event_uid,
        "trigger_type": ev.trigger_type,
        "interval_minutes": ev.interval_minutes,
        "sensitive_redaction_applied": ev.sensitive_redaction_applied,
        "retention_days": ev.retention_days,
        "expires_at": ev.expires_at,
        "is_simulated": ev.is_simulated,
        "captured_at": ev.captured_at,
    }


@router.get("/activity/screenshots")
def list_screenshot_events(user: Employee = Depends(get_current_user), db: Session = Depends(get_db)):
    """List restricted-scope screenshot verification events and log an audit trail of access."""
    ids = visible_employee_ids(db, user)
    rows = list(
        db.scalars(
            select(ScreenshotEvent)
            .where(ScreenshotEvent.employee_id.in_(ids))
            .order_by(ScreenshotEvent.id.desc())
            .limit(100)
        )
    )
    record_audit(
        db,
        actor_id=user.id,
        action="screenshot_records_accessed",
        entity_type="screenshot_event",
        entity_id=f"count:{len(rows)}",
        details={"role": user.role},
    )
    db.commit()
    return {
        "policy_note": "No continuous screen recording. Limited disclosed captures with sensitive-info redaction, defined retention, and access audit logging.",
        "events": [
            {
                "id": r.id,
                "employee_id": r.employee_id,
                "trigger_type": r.trigger_type,
                "interval_minutes": r.interval_minutes,
                "sensitive_redaction_applied": r.sensitive_redaction_applied,
                "retention_days": r.retention_days,
                "expires_at": r.expires_at,
                "is_simulated": r.is_simulated,
                "summary_label": r.summary_label,
                "captured_at": r.captured_at,
            }
            for r in rows
        ],
    }
