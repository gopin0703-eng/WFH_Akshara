"""Deterministic, mutually exclusive productive-hours calculation engine."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from ..core.database import now_iso, now_utc
from ..models.entities import (
    ActivityAuthenticityEvent,
    ActivityEvent,
    ApplicationUsage,
    ApprovalRequest,
    Attendance,
    BreakSession,
    BusinessEvent,
    DemoRecord,
    Employee,
    ProductivityInterval,
    ProductivitySummary,
    Task,
    WorkSchedule,
    WorkSession,
)
from .analytics import generate_observation
from .scoring import compute_contribution_score

CATEGORIES = [
    "verified",
    "business_app",
    "client",
    "task",
    "indirect",
    "unverified",
    "idle",
    "break",
]

PRIORITY_ORDER = [
    "break",
    "verified",
    "client",
    "task",
    "indirect",
    "business_app",
    "idle",
    "unverified",
]


def _parse_dt(val: str) -> datetime:
    dt = datetime.fromisoformat(val)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _day_bounds_utc(work_date: str, tz_name: str = "UTC") -> tuple[datetime, datetime]:
    """Return [start_utc, end_utc) for a calendar date in the given timezone."""
    try:
        tz = ZoneInfo(tz_name)
    except Exception:
        tz = timezone.utc
    local_start = datetime.fromisoformat(f"{work_date}T00:00:00").replace(tzinfo=tz)
    local_end = local_start + timedelta(days=1)
    now = now_utc()
    return local_start.astimezone(timezone.utc), min(local_end.astimezone(timezone.utc), now)


def classify_intervals(
    intervals: list[tuple[datetime, datetime, str, str]],
) -> tuple[dict[str, int], list[dict]]:
    """
    Sweep-line interval classification into mutually exclusive categories.

    Every atomic segment within a recorded work session ('unverified' base) is
    assigned to exactly one highest-priority category, preventing double counting.
    """
    points = sorted({pt for a, b, _, _ in intervals for pt in (a, b)})
    totals: dict[str, int] = {k: 0 for k in CATEGORIES}
    atomic_segments: list[dict] = []

    for a, b in zip(points, points[1:]):
        if a >= b:
            continue
        active = [(cat, expl) for x, y, cat, expl in intervals if x <= a and y >= b]
        active_cats = {cat for cat, _ in active}
        if "unverified" not in active_cats:
            # Restrict calculations strictly to authorized work-session boundaries
            continue
        chosen_cat = next(cat for cat in PRIORITY_ORDER if cat in active_cats)
        chosen_expl = next((expl for cat, expl in active if cat == chosen_cat and expl), chosen_cat)
        dur = int((b - a).total_seconds())
        if dur <= 0:
            continue
        totals[chosen_cat] += dur
        if atomic_segments and atomic_segments[-1]["category"] == chosen_cat and atomic_segments[-1]["end_time"] == a.isoformat():
            atomic_segments[-1]["end_time"] = b.isoformat()
            atomic_segments[-1]["duration_seconds"] += dur
        else:
            atomic_segments.append(
                {
                    "start_time": a.isoformat(),
                    "end_time": b.isoformat(),
                    "category": chosen_cat,
                    "duration_seconds": dur,
                    "explanation": chosen_expl,
                }
            )

    return totals, atomic_segments


def calculate_employee_day(
    db: Session,
    employee: Employee,
    work_date: str,
    persist: bool = True,
    use_employee_tz: bool = False,
) -> dict:
    """
    Compute and optionally persist the productivity breakdown, attendance
    reconciliation, contribution score, and observation for an employee on a date.
    """
    tz_name = employee.timezone if use_employee_tz else "UTC"
    lo, hi = _day_bounds_utc(work_date, tz_name)

    schedule = db.get(WorkSchedule, employee.work_schedule_id) if employee.work_schedule_id else None
    if not schedule:
        schedule = db.scalar(select(WorkSchedule).where(WorkSchedule.is_default == True))  # noqa: E712
    scheduled_seconds = (schedule.expected_net_minutes * 60) if schedule else 28800

    intervals: list[tuple[datetime, datetime, str, str]] = []

    def push(a_dt: datetime, b_dt: datetime, cat: str, expl: str) -> None:
        a_c = max(lo, a_dt)
        b_c = min(hi, b_dt)
        if a_c < b_c:
            intervals.append((a_c, b_c, cat, expl))

    sessions = list(
        db.scalars(select(WorkSession).where(WorkSession.employee_id == employee.id).order_by(WorkSession.started))
    )
    first_in: str | None = None
    last_out: str | None = None

    for ws in sessions:
        ws_start = _parse_dt(ws.started)
        ws_end = _parse_dt(ws.ended) if ws.ended else hi
        if ws_end <= lo or ws_start >= hi:
            continue
        if first_in is None:
            first_in = max(lo, ws_start).isoformat()
        last_out = min(hi, ws_end).isoformat()
        push(ws_start, ws_end, "unverified", "Authorized work session")

        for br in db.scalars(select(BreakSession).where(BreakSession.session_id == ws.id)):
            br_start = _parse_dt(br.started)
            br_end = _parse_dt(br.ended) if br.ended else hi
            push(br_start, br_end, "break", f"Approved {br.break_type} break")

    # Approved application usage
    for app in db.scalars(
        select(ApplicationUsage).where(
            ApplicationUsage.employee_id == employee.id,
            ApplicationUsage.is_approved == True,  # noqa: E712
        )
    ):
        push(_parse_dt(app.start_time), _parse_dt(app.end_time), "business_app", f"Approved app: {app.app_name}")

    # Activity events idle intervals (only idle is marked; active counts do not auto-verify)
    for act in db.scalars(select(ActivityEvent).where(ActivityEvent.employee_id == employee.id)):
        if act.idle_seconds > 0 and act.active_seconds == 0:
            push(_parse_dt(act.start_time), _parse_dt(act.end_time), "idle", "Sustained inactivity")

    # Activity Authenticity Detection windows (prefer electron over browser_limited; never alter check-in/out)
    auth_events = list(
        db.scalars(select(ActivityAuthenticityEvent).where(ActivityAuthenticityEvent.employee_id == employee.id))
    )
    electron_ranges = [
        (_parse_dt(ae.window_start), _parse_dt(ae.window_end))
        for ae in auth_events
        if ae.source_mode == "electron"
    ]
    for ae in auth_events:
        ae_s, ae_e = _parse_dt(ae.window_start), _parse_dt(ae.window_end)
        if ae_e <= lo or ae_s >= hi:
            continue
        if ae.source_mode == "browser_limited" and any(es <= ae_e and ee >= ae_s for es, ee in electron_ranges):
            continue
        if ae.classification == "IDLE":
            push(ae_s, ae_e, "idle", "Authenticity: input-idle")
        elif ae.classification == "ACTIVE" and (ae.explanation_status == "APPROVED" or ae.corroborated_portal):
            push(ae_s, ae_e, "verified", f"Authenticity corroborated ({ae.corroborated_portal or 'Human Review'})")

    # Approved business events with explicit duration
    for bev in db.scalars(
        select(BusinessEvent).where(
            BusinessEvent.employee_id == employee.id,
            BusinessEvent.verification_status == "VERIFIED",
        )
    ):
        if bev.start_time and bev.end_time:
            cat = "client" if bev.source in ("Caller ID", "Communication", "Meetings", "Email") else "verified"
            push(_parse_dt(bev.start_time), _parse_dt(bev.end_time), cat, f"{bev.source}: {bev.outcome}")

    # Approved correction/evidence requests
    for req in db.scalars(
        select(ApprovalRequest).where(
            ApprovalRequest.employee_id == employee.id,
            ApprovalRequest.status == "APPROVED",
            ApprovalRequest.target_date == work_date,
        )
    ):
        if req.start_time and req.end_time and req.requested_category in CATEGORIES[:-1]:
            push(
                _parse_dt(req.start_time),
                _parse_dt(req.end_time),
                req.requested_category,
                f"Approved {req.request_type}: {req.explanation[:80]}",
            )

    # Legacy approved demo_records evidence (backward compatibility)
    for rec in db.scalars(
        select(DemoRecord).where(DemoRecord.employee_id == employee.id, DemoRecord.kind == "evidence")
    ):
        payload = json.loads(rec.payload)
        if payload.get("approval") == "approved" and payload.get("start") and payload.get("end"):
            cat = payload.get("category", "verified")
            if cat in CATEGORIES[:-1]:
                push(_parse_dt(payload["start"]), _parse_dt(payload["end"]), cat, payload.get("description", "Approved evidence"))

    totals, atomic_segments = classify_intervals(intervals)

    verified_seconds = sum(totals[k] for k in ("verified", "client", "task", "indirect"))
    total_classified_productive = verified_seconds + totals["business_app"]
    break_seconds = totals["break"]
    net_working_seconds = sum(totals[k] for k in CATEGORIES if k != "break")
    total_session_seconds = net_working_seconds + break_seconds

    productivity_pct = round((verified_seconds / scheduled_seconds) * 100, 1) if scheduled_seconds > 0 else 0.0
    schedule_compliance_pct = round(min(100.0, (net_working_seconds / scheduled_seconds) * 100), 1) if scheduled_seconds > 0 else 0.0

    # Gather tasks and business events for scoring & observation
    tasks = list(db.scalars(select(Task).where(Task.employee_id == employee.id)))
    completed_tasks = sum(1 for t in tasks if t.status == "COMPLETED")
    overdue_tasks = sum(1 for t in tasks if t.due_date < work_date and t.status not in ("COMPLETED", "CANCELLED"))
    qualities = [t.quality_rating for t in tasks if t.quality_rating is not None]
    avg_quality = round(sum(qualities) / len(qualities), 1) if qualities else None

    day_events = [
        ev for ev in db.scalars(select(BusinessEvent).where(BusinessEvent.employee_id == employee.id))
        if ev.occurred[:10] == work_date
    ]
    portal_counts: dict[str, int] = {}
    for ev in day_events:
        portal_counts[ev.source] = portal_counts.get(ev.source, 0) + 1

    score_result = compute_contribution_score(
        db=db,
        department=employee.department,
        tasks_total=len(tasks),
        tasks_completed=completed_tasks,
        avg_quality=avg_quality,
        portal_events=day_events,
        schedule_compliance_pct=schedule_compliance_pct,
        net_working_seconds=net_working_seconds,
        verified_seconds=verified_seconds,
    )

    observation = generate_observation(
        employee_name=employee.name,
        verified_seconds=verified_seconds,
        unverified_seconds=totals["unverified"],
        idle_seconds=totals["idle"],
        completed_tasks=completed_tasks,
        total_tasks=len(tasks),
        overdue_tasks=overdue_tasks,
        portal_counts=portal_counts,
    )

    if persist:
        db.execute(
            delete(ProductivityInterval).where(
                ProductivityInterval.employee_id == employee.id,
                ProductivityInterval.work_date == work_date,
            )
        )
        ts = now_iso()
        for seg in atomic_segments:
            db.add(
                ProductivityInterval(
                    employee_id=employee.id,
                    work_date=work_date,
                    start_time=seg["start_time"],
                    end_time=seg["end_time"],
                    category=seg["category"],
                    duration_seconds=seg["duration_seconds"],
                    source_type="engine",
                    explanation=seg["explanation"],
                    is_approved=seg["category"] in ("verified", "client", "task", "indirect", "break"),
                    created_at=ts,
                )
            )

        existing_versions = list(
            db.scalars(
                select(ProductivitySummary.version)
                .where(
                    ProductivitySummary.employee_id == employee.id,
                    ProductivitySummary.work_date == work_date,
                )
                .order_by(ProductivitySummary.version.desc())
            )
        )
        next_version = (existing_versions[0] + 1) if existing_versions else 1
        db.add(
            ProductivitySummary(
                employee_id=employee.id,
                work_date=work_date,
                verified_productive_seconds=verified_seconds,
                active_business_app_seconds=totals["business_app"],
                client_engagement_seconds=totals["client"],
                task_execution_seconds=totals["task"],
                indirect_productive_seconds=totals["indirect"],
                unverified_seconds=totals["unverified"],
                idle_seconds=totals["idle"],
                approved_break_seconds=break_seconds,
                net_working_seconds=net_working_seconds,
                scheduled_seconds=scheduled_seconds,
                schedule_compliance_pct=schedule_compliance_pct,
                productivity_pct=productivity_pct,
                contribution_score=score_result["score"],
                score_breakdown_json=json.dumps(score_result),
                deterministic_observation=observation,
                ai_summary=None,
                version=next_version,
                created_at=ts,
            )
        )

        # Upsert attendance record
        att = db.scalar(
            select(Attendance).where(
                Attendance.employee_id == employee.id,
                Attendance.work_date == work_date,
            )
        )
        if not att:
            att = Attendance(
                employee_id=employee.id,
                work_date=work_date,
                created_at=ts,
            )
            db.add(att)
        att.check_in = first_in
        att.check_out = last_out
        att.scheduled_minutes = scheduled_seconds // 60
        att.actual_work_minutes = net_working_seconds // 60
        att.break_minutes = break_seconds // 60
        att.verified_productive_minutes = verified_seconds // 60
        att.unverified_minutes = totals["unverified"] // 60
        att.idle_minutes = totals["idle"] // 60
        att.overtime_minutes = max(0, (net_working_seconds - scheduled_seconds) // 60)
        att.schedule_compliance_pct = schedule_compliance_pct
        att.status = "PRESENT" if net_working_seconds > 0 else "ABSENT"
        att.updated_at = ts

    return {
        "employee_id": employee.id,
        "name": employee.name,
        "department": employee.department,
        "role": employee.role,
        "date": work_date,
        "seconds": totals,
        "total_session_seconds": total_session_seconds,
        "net_working_seconds": net_working_seconds,
        "monitored": total_session_seconds,
        "verified": verified_seconds,
        "total_classified_productive": total_classified_productive,
        "break_seconds": break_seconds,
        "unverified_seconds": totals["unverified"],
        "idle_seconds": totals["idle"],
        "scheduled_seconds": scheduled_seconds,
        "productive_pct": productivity_pct,
        "schedule_pct": schedule_compliance_pct,
        "tasks": len(tasks),
        "completed": completed_tasks,
        "overdue": overdue_tasks,
        "quality": avg_quality,
        "contribution_score": score_result["score"],
        "score_breakdown": score_result,
        "portal_counts": portal_counts,
        "observation": observation,
        "intervals": atomic_segments,
    }
