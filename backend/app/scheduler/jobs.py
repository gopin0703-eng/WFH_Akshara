"""Background scheduler and automated daily report generation orchestrator."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from apscheduler.schedulers.background import BackgroundScheduler
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.config import settings
from ..core.database import engine, now_iso, now_utc
from ..models.entities import (
    ApprovalRequest,
    BreakSession,
    DailyReport,
    Employee,
    Notification,
    ReportVersion,
    SchedulerExecutionRecord,
    Task,
    TaskReview,
    WorkSchedule,
    WorkSession,
)
from ..productivity.engine import calculate_employee_day
from ..reporting.excel_generator import build_consolidated_xlsx
from ..reporting.pdf_generator import build_consolidated_pdf, build_individual_pdf
from ..security.audit import record_audit

_scheduler = BackgroundScheduler(timezone="UTC")


def _parse_hhmm(hhmm: str) -> tuple[int, int]:
    parts = hhmm.split(":")
    return int(parts[0]), int(parts[1])


def close_expired_sessions_for_employee(db: Session, emp: Employee, force_close: bool = False) -> bool:
    """Close any open work session & break if shift end has passed or force_close=True."""
    open_ws = db.scalar(select(WorkSession).where(WorkSession.employee_id == emp.id, WorkSession.ended.is_(None)))
    if not open_ws:
        return False

    if not force_close:
        schedule = db.get(WorkSchedule, emp.work_schedule_id) if emp.work_schedule_id else None
        if not schedule:
            schedule = db.scalar(select(WorkSchedule).where(WorkSchedule.is_default == True))  # noqa: E712
        tz_name = (schedule.timezone if schedule else None) or emp.timezone or "Asia/Kolkata"
        try:
            tz = ZoneInfo(tz_name)
        except Exception:
            tz = timezone.utc
        now_local = now_utc().astimezone(tz)
        end_h, end_m = _parse_hhmm(schedule.end_time if schedule else "18:00")
        start_h, start_m = _parse_hhmm(schedule.start_time if schedule else "09:00")
        shift_end_today = now_local.replace(hour=end_h, minute=end_m, second=0, microsecond=0)
        if schedule and schedule.is_overnight and (end_h, end_m) <= (start_h, start_m):
            ws_start_local = datetime.fromisoformat(open_ws.started).astimezone(tz)
            if ws_start_local.date() == now_local.date():
                return False
        if now_local < shift_end_today:
            return False

    ts = now_iso()
    open_br = db.scalar(select(BreakSession).where(BreakSession.session_id == open_ws.id, BreakSession.ended.is_(None)))
    if open_br:
        open_br.ended = ts
    open_ws.ended = ts
    open_ws.auto_closed = True
    return True


def render_individual_pdf_bytes(db: Session, emp: Employee, report_date: str) -> tuple[bytes, dict]:
    """Compute daily analytics and render an employee's individual PDF report in memory."""
    data = calculate_employee_day(db, emp, report_date, persist=True)
    mgr = db.get(Employee, emp.manager_id) if emp.manager_id else None
    mgr_name = mgr.name if mgr else "Unassigned"

    tasks = [
        {
            "title": t.title,
            "status": t.status,
            "progress": t.progress,
            "due_date": t.due_date,
            "quality_rating": t.quality_rating,
        }
        for t in db.scalars(select(Task).where(Task.employee_id == emp.id).order_by(Task.id.desc()))
    ]
    approved_corrections = [
        {"request_type": r.request_type, "explanation": r.explanation}
        for r in db.scalars(
            select(ApprovalRequest).where(
                ApprovalRequest.employee_id == emp.id,
                ApprovalRequest.target_date == report_date,
                ApprovalRequest.status == "APPROVED",
            )
        )
    ]
    remarks = [
        tr.remarks
        for tr in db.scalars(
            select(TaskReview)
            .join(Task, Task.id == TaskReview.task_id)
            .where(Task.employee_id == emp.id)
            .order_by(TaskReview.id.desc())
            .limit(5)
        )
    ]

    pdf_bytes = build_individual_pdf(
        report_data=data,
        employee_info={
            "id": emp.id,
            "name": emp.name,
            "employee_code": emp.employee_code,
            "department": emp.department,
            "designation": emp.designation,
            "timezone": emp.timezone,
        },
        manager_name=mgr_name,
        tasks=tasks,
        approved_corrections=approved_corrections,
        remarks=remarks,
    )
    return pdf_bytes, data


def generate_individual_report(
    db: Session,
    emp: Employee,
    report_date: str,
    trigger_source: str = "scheduler",
    actor_id: int | None = None,
    force_regenerate: bool = False,
) -> DailyReport:
    """Generate (or regenerate) an individual daily PDF report idempotently."""
    existing = db.scalar(
        select(DailyReport).where(
            DailyReport.employee_id == emp.id,
            DailyReport.report_date == report_date,
            DailyReport.report_type == "INDIVIDUAL_PDF",
        )
    )
    if existing and not force_regenerate:
        return existing

    pdf_bytes, data = render_individual_pdf_bytes(db, emp, report_date)

    try:
        out_dir = settings.REPORTS_DIR / report_date
        out_dir.mkdir(parents=True, exist_ok=True)
    except OSError:
        out_dir = Path("/tmp/generated_reports") / report_date
        out_dir.mkdir(parents=True, exist_ok=True)
    ts = now_iso()

    if existing:
        existing_versions = list(
            db.scalars(
                select(ReportVersion.version_number)
                .where(ReportVersion.report_id == existing.id)
                .order_by(ReportVersion.version_number.desc())
            )
        )
        ver = (existing_versions[0] + 1) if existing_versions else 1
        file_path = out_dir / f"emp_{emp.id}_v{ver}.pdf"
        file_path.write_bytes(pdf_bytes)
        existing.file_path = str(file_path)
        existing.status = "GENERATED"
        existing.summary_json = json.dumps(
            {
                "verified_hours": round(data["verified"] / 3600, 2),
                "productive_pct": data["productive_pct"],
                "contribution_score": data["contribution_score"],
            }
        )
        report = existing
    else:
        ver = 1
        file_path = out_dir / f"emp_{emp.id}_v1.pdf"
        file_path.write_bytes(pdf_bytes)
        report = DailyReport(
            employee_id=emp.id,
            report_date=report_date,
            report_type="INDIVIDUAL_PDF",
            file_path=str(file_path),
            status="GENERATED",
            summary_json=json.dumps(
                {
                    "verified_hours": round(data["verified"] / 3600, 2),
                    "productive_pct": data["productive_pct"],
                    "contribution_score": data["contribution_score"],
                }
            ),
            created_at=ts,
        )
        db.add(report)
        db.flush()

    db.add(
        ReportVersion(
            report_id=report.id,
            version_number=ver,
            generated_by=actor_id,
            trigger_source=trigger_source,
            file_path=str(file_path),
            created_at=ts,
        )
    )
    db.add(
        Notification(
            employee_id=emp.id,
            title="Daily Performance Report Ready",
            message=f"Your daily report for {report_date} (v{ver}) has been generated.",
            category="report",
            is_read=False,
            link_path="/reports",
            created_at=ts,
        )
    )
    return report


def run_daily_report_cycle(
    db: Session,
    report_date: str,
    trigger_source: str = "scheduler",
    actor_id: int | None = None,
    force_close_sessions: bool = False,
    force_regenerate: bool = False,
) -> dict:
    """Execute the end-of-day closeout and daily report generation cycle."""
    exec_rec = SchedulerExecutionRecord(
        job_name="daily_report_cycle",
        run_date=report_date,
        status="RUNNING",
        records_processed=0,
        started_at=now_iso(),
    )
    db.add(exec_rec)
    db.flush()

    processed = 0
    closed_sessions = 0
    try:
        employees = list(
            db.scalars(
                select(Employee).where(
                    Employee.active == True,  # noqa: E712
                    Employee.role.in_(["EMPLOYEE", "MANAGER"]),
                )
            )
        )
        all_rows = []
        dept_agg: dict[str, list[dict]] = {}

        for emp in employees:
            if close_expired_sessions_for_employee(db, emp, force_close=force_close_sessions):
                closed_sessions += 1
            generate_individual_report(
                db,
                emp,
                report_date,
                trigger_source=trigger_source,
                actor_id=actor_id,
                force_regenerate=force_regenerate,
            )
            row = calculate_employee_day(db, emp, report_date, persist=False)
            all_rows.append(row)
            dept_agg.setdefault(emp.department, []).append(row)
            processed += 1

        dept_summary = []
        for dept_name, drows in sorted(dept_agg.items()):
            dept_summary.append(
                {
                    "department": dept_name,
                    "employees": len(drows),
                    "verified_hours": sum(r["verified"] for r in drows) / 3600,
                    "unverified_hours": sum(r["unverified_seconds"] for r in drows) / 3600,
                    "avg_productivity_pct": sum(r["productive_pct"] for r in drows) / max(1, len(drows)),
                }
            )

        # Generate consolidated PDF and XLSX
        out_dir = settings.REPORTS_DIR / report_date
        out_dir.mkdir(parents=True, exist_ok=True)
        cons_pdf = build_consolidated_pdf(report_date, all_rows, dept_summary)
        cons_xlsx = build_consolidated_xlsx(report_date, all_rows, dept_summary)

        pdf_path = out_dir / "consolidated_management.pdf"
        xlsx_path = out_dir / "consolidated_management.xlsx"
        pdf_path.write_bytes(cons_pdf)
        xlsx_path.write_bytes(cons_xlsx)

        for rtype, fpath in [("CONSOLIDATED_PDF", pdf_path), ("CONSOLIDATED_XLSX", xlsx_path)]:
            existing_cons = db.scalar(
                select(DailyReport).where(
                    DailyReport.employee_id.is_(None),
                    DailyReport.report_date == report_date,
                    DailyReport.report_type == rtype,
                )
            )
            if existing_cons:
                existing_cons.file_path = str(fpath)
                existing_cons.status = "GENERATED"
            else:
                db.add(
                    DailyReport(
                        employee_id=None,
                        report_date=report_date,
                        report_type=rtype,
                        file_path=str(fpath),
                        status="GENERATED",
                        summary_json=json.dumps({"employees": len(all_rows)}),
                        created_at=now_iso(),
                    )
                )

        exec_rec.status = "COMPLETED"
        exec_rec.records_processed = processed
        exec_rec.finished_at = now_iso()
        record_audit(
            db,
            actor_id=actor_id,
            action="daily_report_cycle_completed",
            entity_type="scheduler",
            entity_id=report_date,
            details={"processed": processed, "closed_sessions": closed_sessions, "trigger": trigger_source},
        )
        db.commit()
        return {
            "status": "COMPLETED",
            "report_date": report_date,
            "processed": processed,
            "closed_sessions": closed_sessions,
        }
    except Exception as exc:
        exec_rec.status = "FAILED"
        exec_rec.error_message = str(exc)
        exec_rec.finished_at = now_iso()
        db.commit()
        raise


def _scheduled_tick() -> None:
    """Periodic background job checking shift completion and daily report generation."""
    with Session(engine) as db:
        today_str = now_utc().strftime("%Y-%m-%d")
        # Close any sessions past their scheduled shift end
        for emp in db.scalars(select(Employee).where(Employee.active == True, Employee.role.in_(["EMPLOYEE", "MANAGER"]))):  # noqa: E712
            close_expired_sessions_for_employee(db, emp, force_close=False)
        db.commit()

        # Check if today's automated cycle has already completed
        already = db.scalar(
            select(SchedulerExecutionRecord).where(
                SchedulerExecutionRecord.job_name == "daily_report_cycle",
                SchedulerExecutionRecord.run_date == today_str,
                SchedulerExecutionRecord.status == "COMPLETED",
            )
        )
        # Run automatically after 18:05 Asia/Kolkata (12:35 UTC)
        now_ist = now_utc().astimezone(ZoneInfo("Asia/Kolkata"))
        if not already and (now_ist.hour > 18 or (now_ist.hour == 18 and now_ist.minute >= 5)):
            run_daily_report_cycle(db, today_str, trigger_source="scheduler")


def start_scheduler() -> None:
    """Start APScheduler safely (idempotent)."""
    if not _scheduler.running:
        _scheduler.add_job(_scheduled_tick, "interval", minutes=5, id="akshara_daily_tick", replace_existing=True)
        _scheduler.start()


def stop_scheduler() -> None:
    """Stop APScheduler on shutdown."""
    if _scheduler.running:
        _scheduler.shutdown(wait=False)
