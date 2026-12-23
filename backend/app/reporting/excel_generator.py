"""Structured OpenPyXL Excel workbook generator for management reports."""
from __future__ import annotations

from io import BytesIO

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill


def build_consolidated_xlsx(report_date: str, rows: list[dict], dept_summary: list[dict]) -> bytes:
    """Generate a multi-sheet formatted Excel workbook."""
    wb = Workbook()
    header_fill = PatternFill(start_color="1E3A8A", end_color="1E3A8A", fill_type="solid")
    header_font = Font(color="FFFFFF", bold=True)

    # Sheet 1: Executive Summary
    ws_exec = wb.active
    ws_exec.title = "Executive Summary"
    ws_exec.append(["Akshara Enterprises — Consolidated Management Report", report_date])
    ws_exec.append(["Metric", "Value"])
    total_emp = len(rows)
    checked_in = sum(1 for r in rows if r["net_working_seconds"] > 0)
    with_verified = sum(1 for r in rows if r["verified"] > 0)
    missing_ev = sum(1 for r in rows if r["net_working_seconds"] > 0 and r["verified"] == 0)
    ws_exec.append(["Total Employees", total_emp])
    ws_exec.append(["Checked In", checked_in])
    ws_exec.append(["With Verified Contributions", with_verified])
    ws_exec.append(["Missing Evidence Indicators", missing_ev])

    # Sheet 2: Employee Breakdown
    ws_emp = wb.create_sheet("Employee Breakdown")
    headers = [
        "Employee ID",
        "Employee Name",
        "Department",
        "Date",
        "Net Working (h)",
        "Verified Productive (h)",
        "Task Execution (h)",
        "Client Engagement (h)",
        "Indirect Productive (h)",
        "Active Business App (h)",
        "Unverified (h)",
        "Idle (h)",
        "Approved Break (h)",
        "Productivity %",
        "Schedule Compliance %",
        "Tasks Total",
        "Tasks Completed",
        "Overdue Tasks",
        "Quality Avg",
        "Contribution Score",
        "Observation",
    ]
    ws_emp.append(headers)
    for col_idx in range(1, len(headers) + 1):
        cell = ws_emp.cell(row=1, column=col_idx)
        cell.fill = header_fill
        cell.font = header_font

    for r in rows:
        s = r["seconds"]
        ws_emp.append(
            [
                r["employee_id"],
                r["name"],
                r["department"],
                r["date"],
                round(r["net_working_seconds"] / 3600, 2),
                round(r["verified"] / 3600, 2),
                round(s.get("task", 0) / 3600, 2),
                round(s.get("client", 0) / 3600, 2),
                round(s.get("indirect", 0) / 3600, 2),
                round(s.get("business_app", 0) / 3600, 2),
                round(s.get("unverified", 0) / 3600, 2),
                round(s.get("idle", 0) / 3600, 2),
                round(s.get("break", 0) / 3600, 2),
                r["productive_pct"],
                r["schedule_pct"],
                r["tasks"],
                r["completed"],
                r["overdue"],
                r.get("quality"),
                r.get("contribution_score"),
                r["observation"],
            ]
        )
    ws_emp.auto_filter.ref = f"A1:U{max(2, len(rows) + 1)}"

    # Sheet 3: Department Summary
    ws_dept = wb.create_sheet("Department Summary")
    dept_headers = ["Department", "Employees", "Verified Hours", "Unverified Hours", "Avg Productivity %"]
    ws_dept.append(dept_headers)
    for col_idx in range(1, len(dept_headers) + 1):
        cell = ws_dept.cell(row=1, column=col_idx)
        cell.fill = header_fill
        cell.font = header_font
    for d in dept_summary:
        ws_dept.append(
            [
                d["department"],
                d["employees"],
                round(d["verified_hours"], 2),
                round(d["unverified_hours"], 2),
                round(d["avg_productivity_pct"], 1),
            ]
        )
    ws_dept.auto_filter.ref = f"A1:E{max(2, len(dept_summary) + 1)}"

    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()
