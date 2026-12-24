"""Idempotent 30-day historical synthetic dataset generator."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from .core.database import engine, now_iso
from .models.entities import (
    ActivityEvent,
    ApplicationUsage,
    ApprovalRequest,
    Attendance,
    BreakSession,
    BusinessEvent,
    BusinessPortalRecord,
    DailyReport,
    Department,
    Employee,
    Notification,
    ProductivitySummary,
    Project,
    Sprint,
    Subtask,
    Task,
    WorkSession,
)


def seed_history() -> None:
    """Populate 30 days of historical sessions, 500+ tasks, portal records, and reports."""
    with Session(engine) as db:
        if db.scalar(select(Task.id).limit(1)):
            return

        ts = now_iso()
        today_utc = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
        depts = {d.name: d.id for d in db.scalars(select(Department))}

        # 1. Projects & Sprints
        projects: list[Project] = []
        sprints: list[Sprint] = []
        for idx, (dname, pcode, pname) in enumerate(
            [
                ("Development", "PRJ-DEV", "Akshara Core Platform"),
                ("Sales", "PRJ-SLS", "Q4 Enterprise Pipeline"),
                ("Recruitment", "PRJ-REC", "Engineering Hiring Drive"),
                ("Operations", "PRJ-OPS", "ERP Process Automation"),
                ("Customer Support", "PRJ-SUP", "SLA Response Optimization"),
            ]
        ):
            proj = Project(
                code=pcode,
                name=pname,
                department_id=depts.get(dname),
                description=f"Fictional project for {dname}",
                status="ACTIVE",
                start_date=(today_utc - timedelta(days=30)).date().isoformat(),
                end_date=(today_utc + timedelta(days=30)).date().isoformat(),
                created_at=ts,
            )
            db.add(proj)
            projects.append(proj)
        db.flush()

        for proj in projects:
            for s_idx in (1, 2):
                sp = Sprint(
                    project_id=proj.id,
                    name=f"{proj.code} Sprint {s_idx}",
                    goal=f"Deliver milestone {s_idx}",
                    start_date=(today_utc - timedelta(days=30 if s_idx == 1 else 14)).date().isoformat(),
                    end_date=(today_utc + timedelta(days=-15 if s_idx == 1 else 14)).date().isoformat(),
                    status="COMPLETED" if s_idx == 1 else "ACTIVE",
                    created_at=ts,
                )
                db.add(sp)
                sprints.append(sp)
        db.flush()

        employees = list(db.scalars(select(Employee).where(Employee.role == "EMPLOYEE").order_by(Employee.id)))
        dept_to_proj = {p.department_id: p for p in projects}
        proj_to_sprint = {}
        for sp in sprints:
            proj_to_sprint[sp.project_id] = sp

        # 2. 500+ Tasks (11 tasks per employee = 550 tasks)
        statuses = ["COMPLETED", "COMPLETED", "COMPLETED", "IN_PROGRESS", "IN_REVIEW", "TODO", "REWORK_REQUIRED"]
        priorities = ["High", "Medium", "Low"]
        for emp_idx, emp in enumerate(employees):
            proj = dept_to_proj.get(emp.department_id, projects[0])
            sp = proj_to_sprint.get(proj.id, sprints[0])
            for t_idx in range(11):
                st = statuses[(emp_idx + t_idx) % len(statuses)]
                due = (today_utc + timedelta(days=(t_idx % 10) - 3)).date().isoformat()
                task = Task(
                    employee_id=emp.id,
                    assigned_by=emp.manager_id,
                    project_id=proj.id,
                    sprint_id=sp.id,
                    title=f"{emp.department} Deliverable #{t_idx + 1} ({emp.employee_code})",
                    description="Fictional sprint deliverable for demonstration.",
                    priority=priorities[(emp_idx + t_idx) % 3],
                    status=st,
                    due_date=due,
                    estimated_hours=4.0,
                    actual_hours=3.5 if st == "COMPLETED" else 1.5,
                    progress=100 if st == "COMPLETED" else (85 if st == "IN_REVIEW" else 40 if st == "IN_PROGRESS" else 0),
                    deliverable=f"Submitted artifact {emp.employee_code}-{t_idx + 1}" if st in ("COMPLETED", "IN_REVIEW") else "",
                    quality_rating=88 if st == "COMPLETED" else (65 if st == "REWORK_REQUIRED" else None),
                    rework_count=1 if st == "REWORK_REQUIRED" else 0,
                    created_at=ts,
                    updated_at=ts,
                )
                db.add(task)
                if t_idx < 2:
                    db.flush()
                    db.add(Subtask(task_id=task.id, title="Draft implementation", is_completed=st == "COMPLETED", created_at=ts))
                    db.add(Subtask(task_id=task.id, title="Peer verification", is_completed=st == "COMPLETED", created_at=ts))

        # 3. 30 Days of Historical Attendance, Work Sessions, Portal Events, and Summaries
        portal_map = {
            "Development": ("Sprint Board", "Deliverable submitted"),
            "Sales": ("Sale Point", "Sale conversion"),
            "Recruitment": ("ATS", "Candidate added"),
            "Operations": ("ERP", "Completed transaction"),
            "Customer Support": ("Caller ID", "Answered call"),
        }
        for emp_idx, emp in enumerate(employees):
            p_name, p_action = portal_map.get(emp.department, ("ERP", "Completed transaction"))
            # Generate 30 days for first 12 employees, and 10 days for remaining 38 to keep seed fast & rich
            days_count = 30 if emp_idx < 12 else 10
            for offset in range(1, days_count + 1):
                day_dt = today_utc - timedelta(days=offset)
                if day_dt.weekday() >= 5:
                    continue
                day_str = day_dt.date().isoformat()
                ws_start = day_dt + timedelta(hours=3, minutes=30)  # 09:00 IST
                ws_end = ws_start + timedelta(hours=8, minutes=30)  # 17:30 IST
                ws = WorkSession(
                    employee_id=emp.id,
                    started=ws_start.isoformat(),
                    ended=ws_end.isoformat(),
                    schedule_id=emp.work_schedule_id,
                    auto_closed=True,
                )
                db.add(ws)
                db.flush()

                br_start = ws_start + timedelta(hours=4)
                br_end = br_start + timedelta(minutes=30)
                db.add(BreakSession(session_id=ws.id, started=br_start.isoformat(), ended=br_end.isoformat(), break_type="Lunch"))

                # Approved app usage
                db.add(
                    ApplicationUsage(
                        event_uid=f"seed-app-{emp.id}-{day_str}",
                        employee_id=emp.id,
                        session_id=ws.id,
                        app_name="Akshara Workspace",
                        category="business_app",
                        start_time=(ws_start + timedelta(minutes=15)).isoformat(),
                        end_time=(ws_start + timedelta(hours=3)).isoformat(),
                        duration_seconds=9900,
                        is_approved=True,
                        created_at=ts,
                    )
                )

                # Granular hourly activity telemetry (counts & timestamps only; no typed content)
                if emp_idx < 5 and offset <= 3:
                    for hr_off in range(8):
                        h_start = ws_start + timedelta(hours=hr_off)
                        h_end = h_start + timedelta(hours=1)
                        idle_s = 300 if hr_off == 4 else 60
                        active_s = 3600 - idle_s
                        kb = 420 + (hr_off * 35)
                        mm = 900 + (hr_off * 40)
                        mc = 110 + (hr_off * 12)
                        sc = 65 + (hr_off * 8)
                        db.add(
                            ActivityEvent(
                                event_uid=f"seed-act-{emp.id}-{day_str}-{hr_off}",
                                employee_id=emp.id,
                                session_id=ws.id,
                                event_type="hourly_summary",
                                start_time=h_start.isoformat(),
                                end_time=h_end.isoformat(),
                                active_seconds=active_s,
                                idle_seconds=idle_s,
                                continuous_inactivity_seconds=idle_s,
                                interaction_count=kb + mm + mc + sc,
                                keyboard_count=kb,
                                mouse_move_count=mm,
                                mouse_click_count=mc,
                                scroll_count=sc,
                                last_interaction_at=(h_end - timedelta(seconds=idle_s)).isoformat(),
                                is_offline_synced=False,
                                is_simulated=True,
                                status="RECORDED",
                                created_at=ts,
                            )
                        )

                # Verified business event
                ev_start = ws_start + timedelta(hours=4, minutes=45)
                ev_end = ev_start + timedelta(hours=2)
                ext_id = f"seed-ev-{emp.id}-{day_str}"
                db.add(
                    BusinessEvent(
                        employee_id=emp.id,
                        source=p_name,
                        external_id=ext_id,
                        description=f"Fictional {p_name} {p_action} on {day_str}",
                        occurred=ev_start.isoformat(),
                        event_type=p_action,
                        business_record_id=f"REC-{emp.id}-{offset}",
                        start_time=ev_start.isoformat(),
                        end_time=ev_end.isoformat(),
                        outcome="completed",
                        verification_status="VERIFIED",
                        created_at=ts,
                    )
                )
                if offset <= 3:
                    db.add(
                        BusinessPortalRecord(
                            employee_id=emp.id,
                            portal_name=p_name,
                            record_type=p_action,
                            record_code=f"REC-{emp.id}-{offset}",
                            title=f"{p_name}: {p_action}",
                            status="COMPLETED",
                            customer_or_candidate=f"Fictional Client {offset}",
                            amount=12500.0 if p_name == "Sale Point" else 0.0,
                            duration_minutes=45,
                            created_at=ts,
                            updated_at=ts,
                        )
                    )

                db.add(
                    Attendance(
                        employee_id=emp.id,
                        work_date=day_str,
                        check_in=ws_start.isoformat(),
                        check_out=ws_end.isoformat(),
                        scheduled_minutes=480,
                        actual_work_minutes=480,
                        break_minutes=30,
                        verified_productive_minutes=360,
                        unverified_minutes=90,
                        idle_minutes=30,
                        schedule_compliance_pct=100.0,
                        status="PRESENT",
                        finalized=True,
                        created_at=ts,
                        updated_at=ts,
                    )
                )
                db.add(
                    ProductivitySummary(
                        employee_id=emp.id,
                        work_date=day_str,
                        verified_productive_seconds=21600,
                        active_business_app_seconds=5400,
                        client_engagement_seconds=3600,
                        task_execution_seconds=14400,
                        indirect_productive_seconds=3600,
                        unverified_seconds=1800,
                        idle_seconds=0,
                        approved_break_seconds=1800,
                        net_working_seconds=28800,
                        scheduled_seconds=28800,
                        schedule_compliance_pct=100.0,
                        productivity_pct=75.0,
                        contribution_score=84.5,
                        score_breakdown_json=json.dumps({"score": 84.5}),
                        deterministic_observation=f"{emp.name} recorded 6.00 hours of verified productive contribution.",
                        version=1,
                        created_at=ts,
                    )
                )
                if emp_idx < 5 and offset <= 2:
                    db.add(
                        DailyReport(
                            employee_id=emp.id,
                            report_date=day_str,
                            report_type="INDIVIDUAL_PDF",
                            file_path="",
                            status="GENERATED",
                            summary_json=json.dumps({"verified_hours": 6.0, "productive_pct": 75.0, "contribution_score": 84.5}),
                            created_at=ts,
                        )
                    )

        # 4. Sample Approval Requests & Notifications
        demo_emp = db.scalar(select(Employee).where(Employee.email == "employee@akshara.example"))
        if demo_emp:
            yest = (today_utc - timedelta(days=1)).date().isoformat()
            db.add(
                ApprovalRequest(
                    employee_id=demo_emp.id,
                    request_type="Productive-time correction",
                    target_date=yest,
                    start_time=(today_utc - timedelta(days=1) + timedelta(hours=10)).isoformat(),
                    end_time=(today_utc - timedelta(days=1) + timedelta(hours=11)).isoformat(),
                    requested_category="indirect",
                    explanation="Architecture design review offline session.",
                    status="PENDING",
                    created_at=ts,
                    updated_at=ts,
                )
            )
            db.add(
                Notification(
                    employee_id=demo_emp.id,
                    title="Welcome to Akshara Work Intelligence",
                    message="Review your monitoring notice and start your authorized work session when ready.",
                    category="info",
                    is_read=False,
                    link_path="/privacy",
                    created_at=ts,
                )
            )

        db.commit()


if __name__ == "__main__":
    seed_history()
