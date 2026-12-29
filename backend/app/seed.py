"""Idempotent demonstration data seeder for Akshara Work Intelligence."""
from __future__ import annotations

import json
from sqlalchemy import select
from sqlalchemy.orm import Session

from .core.database import engine, now_iso
from .core.security import hash_password
from .models.entities import (
    Department,
    Employee,
    Holiday,
    KnowledgeDocument,
    PrivacyNotice,
    Role,
    ScoringPolicy,
    SystemSetting,
    WorkSchedule,
)

DEPARTMENTS = [
    ("Development", "DEV", "Software Engineering and QA"),
    ("Sales", "SALES", "Enterprise Sales and Business Development"),
    ("Recruitment", "REC", "Talent Acquisition and Staffing"),
    ("Operations", "OPS", "Business Operations and ERP Administration"),
    ("Customer Support", "SUP", "Client Success and Technical Support"),
]

SCORING_WEIGHTS = {
    "Development": (35.0, 25.0, 10.0, 10.0, 10.0, 10.0),
    "Sales": (20.0, 15.0, 25.0, 25.0, 10.0, 5.0),
    "Recruitment": (25.0, 20.0, 20.0, 20.0, 10.0, 5.0),
    "Operations": (30.0, 20.0, 25.0, 5.0, 10.0, 10.0),
    "Customer Support": (25.0, 25.0, 15.0, 20.0, 10.0, 5.0),
    "Administration": (30.0, 20.0, 15.0, 15.0, 10.0, 10.0),
}


def _seed_knowledge(db: Session, ts: str) -> None:
    if db.scalar(select(KnowledgeDocument.id).limit(1)):
        return
    db.add_all(
        [
            KnowledgeDocument(
                title="SOP: Remote Work Attendance, Breaks & Core Hours",
                category="SOP",
                source_type="seed",
                source_name="Internal Communication Seed",
                content=(
                    "1. Core Working Hours: Standard IST shift runs 09:00 to 18:00 (Monday-Friday) with a 15-minute grace period.\n"
                    "2. Session Logging: Employees must click 'Start Work Session' at shift start and 'End Session' at shift close.\n"
                    "3. Break Allowance: Up to 60 minutes of scheduled break time per day. Use 'Take Break' and 'Resume Work' so net work minutes are calculated accurately.\n"
                    "4. Time Corrections: Missed clock-ins or system outages can be submitted under Activity & Approvals for Manager review."
                ),
                summary="Standard IST shift hours, session logging rules, 60-minute break allowance, and time correction process.",
                tags="wfh,attendance,breaks,core-hours,sop",
                is_active=True,
                published_at="2026-12-01",
                created_at=ts,
                updated_at=ts,
            ),
            KnowledgeDocument(
                title="SOP: Business Portal & Workbook Record Logging",
                category="SOP",
                source_type="seed",
                source_name="Internal Communication Seed",
                content=(
                    "1. Daily Updates: Sales, Operations, and Support teams should log completed transactions in Business Portals (ERP, Sale Point, Caller ID, Sprint Board).\n"
                    "2. Evidence Provenance: Every portal record is linked to your work session and contributes to department-weighted productivity scores.\n"
                    "3. Client Confidentiality: Customer and client contact details in Workbook are restricted to Manager, Management, and Admin roles."
                ),
                summary="Guidelines for logging daily transactions in Business Portals and protecting client confidentiality.",
                tags="workbook,portals,erp,salepoint,sop",
                is_active=True,
                published_at="2026-12-10",
                created_at=ts,
                updated_at=ts,
            ),
            KnowledgeDocument(
                title="Announcement: Q4 Holiday Schedule & Year-End Release Freeze",
                category="ANNOUNCEMENT",
                source_type="seed",
                source_name="Internal Communication Seed",
                content=(
                    "Effective December 24 through January 2, Engineering will observe a production release freeze except for P1 hotfixes approved by Management. "
                    "Support teams will follow the published holiday roster. Please ensure all sprint deliverables and time correction requests are submitted before Friday 17:00 IST."
                ),
                summary="Year-end production release freeze (Dec 24 - Jan 2) and deadline for sprint deliverables and time corrections.",
                tags="announcement,holiday,release-freeze,q4",
                is_active=True,
                published_at="2026-12-23",
                created_at=ts,
                updated_at=ts,
            ),
        ]
    )
    db.commit()


def seed() -> None:
    """Seed core organization, schedules, policies, and 50+ fictional demo accounts."""
    with Session(engine) as db:
        ts = now_iso()
        _seed_knowledge(db, ts)
        if db.scalar(select(Employee.id).limit(1)):
            return

        # 1. Roles
        for rname, rdesc in [
            ("EMPLOYEE", "Standard remote employee"),
            ("MANAGER", "Team manager with review and assignment permissions"),
            ("MANAGEMENT", "Executive management with org-wide analytics"),
            ("ADMIN", "System administrator"),
        ]:
            db.add(Role(name=rname, description=rdesc))

        # 2. Departments
        dept_map: dict[str, Department] = {}
        for dname, dcode, ddesc in DEPARTMENTS:
            d = Department(name=dname, code=dcode, description=ddesc, created_at=ts)
            db.add(d)
            dept_map[dname] = d
        db.flush()

        # 3. Work Schedules
        std_sched = WorkSchedule(
            name="Akshara Standard IST (09:00-18:00)",
            working_days="Mon,Tue,Wed,Thu,Fri",
            start_time="09:00",
            end_time="18:00",
            break_allowance_minutes=60,
            expected_net_minutes=480,
            grace_period_minutes=15,
            is_flexible=False,
            is_overnight=False,
            timezone="Asia/Kolkata",
            is_default=True,
            created_at=ts,
        )
        flex_sched = WorkSchedule(
            name="Flexible Engineering Shift",
            department_id=dept_map["Development"].id,
            working_days="Mon,Tue,Wed,Thu,Fri",
            start_time="10:00",
            end_time="19:00",
            break_allowance_minutes=60,
            expected_net_minutes=480,
            grace_period_minutes=30,
            is_flexible=True,
            is_overnight=False,
            timezone="Asia/Kolkata",
            is_default=False,
            created_at=ts,
        )
        night_sched = WorkSchedule(
            name="Global Support Overnight Shift",
            department_id=dept_map["Customer Support"].id,
            working_days="Mon,Tue,Wed,Thu,Fri",
            start_time="22:00",
            end_time="06:00",
            break_allowance_minutes=45,
            expected_net_minutes=435,
            grace_period_minutes=15,
            is_flexible=False,
            is_overnight=True,
            timezone="Asia/Kolkata",
            is_default=False,
            created_at=ts,
        )
        db.add_all([std_sched, flex_sched, night_sched])
        db.flush()

        # 4. Holidays
        db.add_all(
            [
                Holiday(name="Republic Day", holiday_date="2026-01-26", is_public=True, description="National Holiday"),
                Holiday(name="Independence Day", holiday_date="2026-08-15", is_public=True, description="National Holiday"),
                Holiday(name="Gandhi Jayanti", holiday_date="2026-10-02", is_public=True, description="National Holiday"),
            ]
        )

        # 5. Scoring Policies
        for role_cat, (tw, qw, ew, cw, sw, aw) in SCORING_WEIGHTS.items():
            db.add(
                ScoringPolicy(
                    role_category=role_cat,
                    task_weight=tw,
                    quality_weight=qw,
                    erp_crm_weight=ew,
                    client_weight=cw,
                    compliance_weight=sw,
                    activity_weight=aw,
                    is_active=True,
                    updated_at=ts,
                )
            )

        # 6. Privacy Notice & System Settings
        db.add(
            PrivacyNotice(
                version="1.0",
                title="Akshara Transparent Work Monitoring & Privacy Notice",
                content=(
                    "Work-session activity collection is strictly limited to your explicitly started work session "
                    "and stops automatically at scheduled shift completion. Akshara Work Intelligence never collects "
                    "typed characters, passwords, clipboard contents, private messages, or covert audio/video. "
                    "Webcam attention signals and screenshots are disabled by default and require separate explicit authorization."
                ),
                effective_date="2026-01-01",
                is_active=True,
                created_at=ts,
            )
        )
        db.add_all(
            [
                SystemSetting(key="data_retention_days", value_json="90", description="Days before raw activity events are purged", updated_at=ts),
                SystemSetting(key="webcam_monitoring_enabled", value_json="false", description="Disabled by default; requires privacy sign-off", updated_at=ts),
                SystemSetting(key="screenshot_capture_enabled", value_json="false", description="Disabled by default; simulated workflow only", updated_at=ts),
                SystemSetting(key="report_schedule_ist", value_json=json.dumps({"hour": 18, "minute": 5}), description="Daily report generation time (IST)", updated_at=ts),
            ]
        )

        # 7. Demo Accounts + 50 Fictional Employees
        pw_hash = hash_password("DemoOnly!2026")
        admin = Employee(
            employee_code="AK-0001",
            name="Admin Demo",
            email="admin@akshara.example",
            password=pw_hash,
            role="ADMIN",
            department="Operations",
            department_id=dept_map["Operations"].id,
            designation="System Administrator",
            joining_date="2025-01-10",
            active=True,
            work_schedule_id=std_sched.id,
            timezone="Asia/Kolkata",
            created_at=ts,
            updated_at=ts,
        )
        mgmt = Employee(
            employee_code="AK-0002",
            name="Management Demo",
            email="management@akshara.example",
            password=pw_hash,
            role="MANAGEMENT",
            department="Operations",
            department_id=dept_map["Operations"].id,
            designation="VP Operations",
            joining_date="2025-01-10",
            active=True,
            work_schedule_id=std_sched.id,
            timezone="Asia/Kolkata",
            created_at=ts,
            updated_at=ts,
        )
        mgr_dev = Employee(
            employee_code="AK-0003",
            name="Manager Demo",
            email="manager@akshara.example",
            password=pw_hash,
            role="MANAGER",
            department="Development",
            department_id=dept_map["Development"].id,
            designation="Engineering Manager",
            joining_date="2025-02-01",
            active=True,
            work_schedule_id=std_sched.id,
            timezone="Asia/Kolkata",
            created_at=ts,
            updated_at=ts,
        )
        db.add_all([admin, mgmt, mgr_dev])
        db.flush()

        # Additional department managers
        dept_managers = {"Development": mgr_dev}
        for idx, dname in enumerate(["Sales", "Recruitment", "Operations", "Customer Support"], start=4):
            m = Employee(
                employee_code=f"AK-{idx:04d}",
                name=f"{dname} Lead",
                email=f"manager.{dname.lower().split()[0]}@akshara.example",
                password=pw_hash,
                role="MANAGER",
                department=dname,
                department_id=dept_map[dname].id,
                designation=f"{dname} Manager",
                joining_date="2025-02-15",
                active=True,
                work_schedule_id=std_sched.id,
                timezone="Asia/Kolkata",
                created_at=ts,
                updated_at=ts,
            )
            db.add(m)
            dept_managers[dname] = m
        db.flush()

        # Primary demo employee
        emp_demo = Employee(
            employee_code="AK-0008",
            name="Employee Demo",
            email="employee@akshara.example",
            password=pw_hash,
            role="EMPLOYEE",
            department="Development",
            department_id=dept_map["Development"].id,
            designation="Software Engineer",
            manager_id=mgr_dev.id,
            joining_date="2025-03-01",
            active=True,
            work_schedule_id=std_sched.id,
            timezone="Asia/Kolkata",
            created_at=ts,
            updated_at=ts,
        )
        db.add(emp_demo)

        dept_names = ["Development", "Sales", "Recruitment", "Operations", "Customer Support"]
        designations = {
            "Development": "Software Engineer",
            "Sales": "Business Development Executive",
            "Recruitment": "Talent Specialist",
            "Operations": "Operations Analyst",
            "Customer Support": "Support Specialist",
        }
        for i in range(49):
            dname = dept_names[i % len(dept_names)]
            db.add(
                Employee(
                    employee_code=f"AK-{i + 9:04d}",
                    name=f"Fictional Staff {i + 2:02d}",
                    email=f"demo{i + 2}@akshara.example",
                    password=pw_hash,
                    role="EMPLOYEE",
                    department=dname,
                    department_id=dept_map[dname].id,
                    designation=designations[dname],
                    manager_id=dept_managers[dname].id,
                    joining_date="2025-04-01",
                    active=True,
                    work_schedule_id=std_sched.id,
                    timezone="Asia/Kolkata",
                    created_at=ts,
                    updated_at=ts,
                )
            )

        db.commit()


if __name__ == "__main__":
    seed()
