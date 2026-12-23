"""Report listing, individual & consolidated PDF/Excel downloads, and admin trigger."""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from ...core.database import get_db, now_utc
from ...models.entities import DailyReport, Employee, ReportVersion
from ...productivity.engine import calculate_employee_day
from ...reporting.excel_generator import build_consolidated_xlsx
from ...reporting.pdf_generator import build_consolidated_pdf
from ...scheduler.jobs import generate_individual_report, run_daily_report_cycle
from ...security.rbac import assert_employee_in_scope, get_current_user, require_roles, visible_employees

router = APIRouter(tags=["Reports"])


class TriggerDailyIn(BaseModel):
    report_date: str | None = None
    force_close_sessions: bool = True
    force_regenerate: bool = True


@router.get("/reports")
def list_reports(
    report_date: str | None = None,
    user: Employee = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    q = select(DailyReport).order_by(DailyReport.report_date.desc(), DailyReport.id.desc())
    if report_date:
        q = q.where(DailyReport.report_date == report_date)

    visible_ids = {p.id for p in visible_employees(db, user)}
    rows = []
    for rep in db.scalars(q.limit(200)):
        if rep.employee_id is None and user.role not in ("MANAGEMENT", "ADMIN"):
            continue
        if rep.employee_id is not None and rep.employee_id not in visible_ids:
            continue
        versions = list(db.scalars(select(ReportVersion).where(ReportVersion.report_id == rep.id).order_by(ReportVersion.version_number.desc())))
        emp = db.get(Employee, rep.employee_id) if rep.employee_id else None
        rows.append(
            {
                "id": rep.id,
                "employee_id": rep.employee_id,
                "employee_name": emp.name if emp else "Organisation Consolidated",
                "report_date": rep.report_date,
                "report_type": rep.report_type,
                "status": rep.status,
                "summary": json.loads(rep.summary_json or "{}"),
                "created_at": rep.created_at,
                "versions": [
                    {"version": v.version_number, "trigger": v.trigger_source, "created_at": v.created_at}
                    for v in versions
                ],
            }
        )
    return rows


@router.post("/reports/trigger-daily")
def trigger_daily_reports(
    payload: TriggerDailyIn,
    user: Employee = Depends(require_roles("ADMIN")),
    db: Session = Depends(get_db),
):
    """Admin-only demonstration trigger for end-of-day closeout and report generation."""
    target_date = payload.report_date or str(now_utc().date())
    return run_daily_report_cycle(
        db=db,
        report_date=target_date,
        trigger_source="admin_demo_trigger",
        actor_id=user.id,
        force_close_sessions=payload.force_close_sessions,
        force_regenerate=payload.force_regenerate,
    )


@router.get("/reports/daily/{employee_id}")
def download_individual_daily_pdf(
    employee_id: int,
    day: date | None = None,
    user: Employee = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    assert_employee_in_scope(db, user, employee_id)
    emp = db.get(Employee, employee_id)
    if not emp:
        raise HTTPException(status_code=404, detail="Employee not found")
    target_day = str(day or now_utc().date())

    rep = db.scalar(
        select(DailyReport).where(
            DailyReport.employee_id == employee_id,
            DailyReport.report_date == target_day,
            DailyReport.report_type == "INDIVIDUAL_PDF",
        )
    )
    if not rep or not rep.file_path or not Path(rep.file_path).exists():
        rep = generate_individual_report(db, emp, target_day, trigger_source="on_demand", actor_id=user.id)
        db.commit()

    content = Path(rep.file_path).read_bytes()
    return Response(
        content,
        media_type="application/pdf",
        headers={"Content-Disposition": f"attachment; filename=akshara-daily-{employee_id}-{target_day}.pdf"},
    )


@router.get("/reports/{fmt}")
def download_consolidated_report(
    fmt: str,
    day: date | None = None,
    department: str | None = None,
    user: Employee = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    target_day = str(day or now_utc().date())
    people = [p for p in visible_employees(db, user) if p.role in ("EMPLOYEE", "MANAGER")]
    if department:
        people = [p for p in people if p.department.lower() == department.lower()]

    rows = [calculate_employee_day(db, p, target_day, persist=False) for p in people]
    dept_agg: dict[str, list[dict]] = {}
    for r in rows:
        dept_agg.setdefault(r["department"], []).append(r)

    dept_summary = [
        {
            "department": d,
            "employees": len(drows),
            "verified_hours": sum(x["verified"] for x in drows) / 3600,
            "unverified_hours": sum(x["unverified_seconds"] for x in drows) / 3600,
            "avg_productivity_pct": sum(x["productive_pct"] for x in drows) / max(1, len(drows)),
        }
        for d, drows in sorted(dept_agg.items())
    ]

    if fmt == "xlsx":
        data = build_consolidated_xlsx(target_day, rows, dept_summary)
        mime = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    elif fmt == "pdf":
        data = build_consolidated_pdf(target_day, rows, dept_summary)
        mime = "application/pdf"
    else:
        raise HTTPException(status_code=404, detail="Unknown report format")

    return Response(
        data,
        media_type=mime,
        headers={"Content-Disposition": f"attachment; filename=akshara-report-{target_day}.{fmt}"},
    )
