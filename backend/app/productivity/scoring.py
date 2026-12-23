"""Configurable role-specific contribution scoring engine."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models.entities import BusinessEvent, ScoringPolicy


DEFAULT_POLICY = {
    "task_weight": 30.0,
    "quality_weight": 20.0,
    "erp_crm_weight": 15.0,
    "client_weight": 15.0,
    "compliance_weight": 10.0,
    "activity_weight": 10.0,
}


def compute_contribution_score(
    db: Session,
    department: str,
    tasks_total: int,
    tasks_completed: int,
    avg_quality: float | None,
    portal_events: list[BusinessEvent],
    schedule_compliance_pct: float,
    net_working_seconds: int,
    verified_seconds: int,
) -> dict:
    """
    Calculate an explainable, role-specific contribution score (0-100).

    Handles missing or non-applicable metrics transparently by renormalizing
    over applicable components. Returns None if insufficient evidence exists.
    """
    policy = db.scalar(
        select(ScoringPolicy).where(
            ScoringPolicy.role_category == department,
            ScoringPolicy.is_active == True,  # noqa: E712
        )
    )
    weights = {
        "task_completion": policy.task_weight if policy else DEFAULT_POLICY["task_weight"],
        "work_quality": policy.quality_weight if policy else DEFAULT_POLICY["quality_weight"],
        "erp_crm": policy.erp_crm_weight if policy else DEFAULT_POLICY["erp_crm_weight"],
        "client_outcomes": policy.client_weight if policy else DEFAULT_POLICY["client_weight"],
        "schedule_compliance": policy.compliance_weight if policy else DEFAULT_POLICY["compliance_weight"],
        "activity_evidence": policy.activity_weight if policy else DEFAULT_POLICY["activity_weight"],
    }

    components: dict[str, dict] = {}
    applicable_weight = 0.0
    weighted_sum = 0.0

    # 1. Task completion
    if tasks_total > 0:
        val = min(100.0, (tasks_completed / tasks_total) * 100.0)
        components["task_completion"] = {"score": round(val, 1), "weight": weights["task_completion"], "applicable": True}
        applicable_weight += weights["task_completion"]
        weighted_sum += val * weights["task_completion"]
    else:
        components["task_completion"] = {"score": None, "weight": weights["task_completion"], "applicable": False}

    # 2. Work quality
    if avg_quality is not None:
        val = min(100.0, max(0.0, float(avg_quality)))
        components["work_quality"] = {"score": round(val, 1), "weight": weights["work_quality"], "applicable": True}
        applicable_weight += weights["work_quality"]
        weighted_sum += val * weights["work_quality"]
    else:
        components["work_quality"] = {"score": None, "weight": weights["work_quality"], "applicable": False}

    # 3. ERP & CRM engagement
    erp_events = [e for e in portal_events if e.source in ("ERP", "Workbook", "Sale Point", "HRMS", "ATS")]
    if erp_events:
        val = min(100.0, len(erp_events) * 25.0)
        components["erp_crm"] = {"score": round(val, 1), "weight": weights["erp_crm"], "applicable": True}
        applicable_weight += weights["erp_crm"]
        weighted_sum += val * weights["erp_crm"]
    else:
        components["erp_crm"] = {"score": None, "weight": weights["erp_crm"], "applicable": False}

    # 4. Client outcomes
    client_events = [e for e in portal_events if e.source in ("Caller ID", "Communication", "Meetings", "Email")]
    if client_events:
        val = min(100.0, len(client_events) * 25.0)
        components["client_outcomes"] = {"score": round(val, 1), "weight": weights["client_outcomes"], "applicable": True}
        applicable_weight += weights["client_outcomes"]
        weighted_sum += val * weights["client_outcomes"]
    else:
        components["client_outcomes"] = {"score": None, "weight": weights["client_outcomes"], "applicable": False}

    # 5. Schedule compliance
    if net_working_seconds > 0:
        val = min(100.0, max(0.0, schedule_compliance_pct))
        components["schedule_compliance"] = {"score": round(val, 1), "weight": weights["schedule_compliance"], "applicable": True}
        applicable_weight += weights["schedule_compliance"]
        weighted_sum += val * weights["schedule_compliance"]
    else:
        components["schedule_compliance"] = {"score": None, "weight": weights["schedule_compliance"], "applicable": False}

    # 6. Verified activity evidence ratio
    if net_working_seconds > 0:
        val = min(100.0, (verified_seconds / net_working_seconds) * 100.0)
        components["activity_evidence"] = {"score": round(val, 1), "weight": weights["activity_evidence"], "applicable": True}
        applicable_weight += weights["activity_evidence"]
        weighted_sum += val * weights["activity_evidence"]
    else:
        components["activity_evidence"] = {"score": None, "weight": weights["activity_evidence"], "applicable": False}

    if applicable_weight <= 0:
        return {
            "score": None,
            "policy_role": department,
            "note": "Insufficient evidence to compute contribution score.",
            "components": components,
        }

    final_score = round(weighted_sum / applicable_weight, 1)
    return {
        "score": final_score,
        "policy_role": department,
        "note": "Decision-support indicator grounded in verified evidence; never triggers automatic disciplinary action.",
        "components": components,
    }
