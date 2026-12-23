"""Professional ReportLab PDF generator for individual and consolidated reports."""
from __future__ import annotations

from io import BytesIO
from xml.sax.saxutils import escape

from reportlab.graphics.charts.barcharts import VerticalBarChart
from reportlab.graphics.shapes import Drawing
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from ..core.database import now_iso


def _hrs(sec: int | float) -> str:
    return f"{sec / 3600:.2f} h"


def build_individual_pdf(
    report_data: dict,
    employee_info: dict,
    manager_name: str,
    tasks: list[dict],
    approved_corrections: list[dict],
    remarks: list[str],
) -> bytes:
    """Generate a complete individual daily performance PDF."""
    buf = BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, rightMargin=36, leftMargin=36, topMargin=36, bottomMargin=36)
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle("AksharaTitle", parent=styles["Title"], textColor=colors.HexColor("#0F172A"), fontSize=18)
    h2_style = ParagraphStyle("AksharaH2", parent=styles["Heading2"], textColor=colors.HexColor("#1E3A8A"), spaceBefore=10)
    normal = styles["Normal"]

    story = [
        Paragraph("Akshara Enterprises — Work Intelligence", title_style),
        Paragraph("Individual Daily Contribution & Productivity Report", styles["Heading3"]),
        Paragraph(f"Generated: {escape(now_iso())} | Report Date: {escape(report_data['date'])}", normal),
        Spacer(1, 10),
    ]

    # Employee & Attendance Summary Table
    info_rows = [
        ["Employee Name", employee_info.get("name", ""), "Employee Code", employee_info.get("employee_code") or f"EMP-{employee_info.get('id')}"],
        ["Department", employee_info.get("department", ""), "Designation", employee_info.get("designation", "Associate")],
        ["Reporting Manager", manager_name, "Timezone", employee_info.get("timezone", "Asia/Kolkata")],
        ["Scheduled Hours", _hrs(report_data["scheduled_seconds"]), "Net Working Hours", _hrs(report_data["net_working_seconds"])],
        ["Verified Productive", _hrs(report_data["verified"]), "Approved Breaks", _hrs(report_data["break_seconds"])],
        ["Productivity %", f"{report_data['productive_pct']}%", "Schedule Compliance", f"{report_data['schedule_pct']}%"],
        ["Contribution Score", str(report_data.get("contribution_score") or "Insufficient evidence"), "Quality Avg", str(report_data.get("quality") or "N/A")],
    ]
    t1 = Table(info_rows, colWidths=[110, 150, 110, 150])
    t1.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#F1F5F9")),
                ("BACKGROUND", (2, 0), (2, -1), colors.HexColor("#F1F5F9")),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
                ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
                ("FONTNAME", (2, 0), (2, -1), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 8.5),
                ("PADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    story.extend([t1, Spacer(1, 12)])

    # Time Breakdown Chart
    story.append(Paragraph("Time Classification Breakdown (Hours)", h2_style))
    secs = report_data["seconds"]
    drawing = Drawing(480, 140)
    bc = VerticalBarChart()
    bc.x = 40
    bc.y = 25
    bc.height = 95
    bc.width = 410
    cats = ["verified", "task", "client", "indirect", "business_app", "unverified", "idle", "break"]
    bc.data = [[round(secs.get(c, 0) / 3600, 2) for c in cats]]
    bc.categoryAxis.categoryNames = ["Verified", "Task", "Client", "Indirect", "App", "Unverif", "Idle", "Break"]
    bc.categoryAxis.labels.fontSize = 7.5
    bc.valueAxis.valueMin = 0
    bc.bars[0].fillColor = colors.HexColor("#2563EB")
    drawing.add(bc)
    story.extend([drawing, Spacer(1, 8)])

    # Observation
    story.append(Paragraph("Explainable Observation", h2_style))
    story.append(Paragraph(escape(report_data.get("observation", "")), normal))

    # Tasks summary
    story.append(Paragraph(f"Assigned Tasks ({len(tasks)})", h2_style))
    if tasks:
        task_rows = [["Title", "Status", "Progress", "Due Date", "Quality"]]
        for tk in tasks[:15]:
            task_rows.append(
                [
                    tk["title"][:42],
                    tk["status"],
                    f"{tk['progress']}%",
                    tk["due_date"],
                    str(tk.get("quality_rating") or "-"),
                ]
            )
        t2 = Table(task_rows, colWidths=[200, 90, 60, 85, 65])
        t2.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1E3A8A")),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
                    ("FONTSIZE", (0, 0), (-1, -1), 8),
                    ("PADDING", (0, 0), (-1, -1), 4),
                ]
            )
        )
        story.append(t2)
    else:
        story.append(Paragraph("No tasks assigned for this period.", normal))

    # Approved Corrections & Manager Remarks
    story.append(Paragraph("Approved Corrections & Manager Remarks", h2_style))
    if approved_corrections:
        for c in approved_corrections:
            story.append(Paragraph(escape(f"• {c['request_type']}: {c['explanation']}"), normal))
    else:
        story.append(Paragraph("No approved corrections on this date.", normal))

    for r in remarks:
        story.append(Paragraph(escape(f"Manager Remark: {r}"), normal))

    story.append(Spacer(1, 10))
    story.append(
        Paragraph(
            "Evidence & Privacy Notice: Unverified time is not proof of misconduct. "
            "Simulated business integrations are clearly labeled; scores are decision-support indicators only.",
            styles["Italic"],
        )
    )

    doc.build(story)
    return buf.getvalue()


def build_consolidated_pdf(report_date: str, rows: list[dict], dept_summary: list[dict]) -> bytes:
    """Generate a consolidated management PDF report."""
    buf = BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, rightMargin=30, leftMargin=30, topMargin=30, bottomMargin=30)
    styles = getSampleStyleSheet()
    story = [
        Paragraph("Akshara Enterprises — Consolidated Management Report", styles["Title"]),
        Paragraph(f"Reporting Date: {escape(report_date)} | Generated: {escape(now_iso())}", styles["Normal"]),
        Spacer(1, 10),
    ]

    total_emp = len(rows)
    checked_in = sum(1 for r in rows if r["net_working_seconds"] > 0)
    with_verified = sum(1 for r in rows if r["verified"] > 0)
    story.append(
        Paragraph(
            f"Total Employees: {total_emp} | Checked In: {checked_in} | With Verified Contributions: {with_verified}",
            styles["Heading3"],
        )
    )
    story.append(Spacer(1, 8))

    # Department Summary
    story.append(Paragraph("Department Summary", styles["Heading2"]))
    dept_table = [["Department", "Employees", "Verified (h)", "Unverified (h)", "Avg Productivity %"]]
    for d in dept_summary:
        dept_table.append(
            [
                d["department"],
                str(d["employees"]),
                f"{d['verified_hours']:.2f}",
                f"{d['unverified_hours']:.2f}",
                f"{d['avg_productivity_pct']:.1f}%",
            ]
        )
    t_dept = Table(dept_table, colWidths=[140, 80, 95, 95, 110])
    t_dept.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0F172A")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
                ("FONTSIZE", (0, 0), (-1, -1), 8.5),
                ("PADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    story.extend([t_dept, Spacer(1, 12)])

    # Employee Breakdown
    story.append(Paragraph("Employee Contribution Summary", styles["Heading2"]))
    emp_table = [["Employee", "Department", "Net (h)", "Verified (h)", "Unverif (h)", "Tasks", "Score"]]
    for r in rows[:60]:
        emp_table.append(
            [
                r["name"][:24],
                r["department"][:16],
                f"{r['net_working_seconds'] / 3600:.2f}",
                f"{r['verified'] / 3600:.2f}",
                f"{r['unverified_seconds'] / 3600:.2f}",
                f"{r['completed']}/{r['tasks']}",
                str(r.get("contribution_score") or "-"),
            ]
        )
    t_emp = Table(emp_table, colWidths=[125, 95, 55, 65, 65, 55, 55])
    t_emp.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1E3A8A")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
                ("FONTSIZE", (0, 0), (-1, -1), 8),
                ("PADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    story.append(t_emp)
    doc.build(story)
    return buf.getvalue()
