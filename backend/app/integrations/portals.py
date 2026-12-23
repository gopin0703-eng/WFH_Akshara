"""Simulated business portal adapters for Akshara internal systems."""
from __future__ import annotations

from fastapi import HTTPException

from .base import BusinessPortalAdapter


class GenericSimulatedPortalAdapter(BusinessPortalAdapter):
    """Configurable adapter for simulated Akshara business portals."""

    def __init__(self, portal_name: str, allowed_actions: list[str]) -> None:
        self.portal_name = portal_name
        self.allowed_actions = allowed_actions
        self.is_simulated = True

    def validate_payload(self, payload: dict) -> None:
        action = payload.get("action", "")
        if self.allowed_actions and action and action not in self.allowed_actions:
            raise HTTPException(
                status_code=422,
                detail=f"Unsupported action '{action}' for {self.portal_name}",
            )


PORTAL_ADAPTERS: dict[str, BusinessPortalAdapter] = {
    "ERP": GenericSimulatedPortalAdapter(
        "ERP",
        ["Create record", "Update record", "Approval", "Completed transaction", "Error"],
    ),
    "Workbook": GenericSimulatedPortalAdapter(
        "Workbook",
        ["Lead created", "Lead updated", "Follow-up", "Customer updated", "Error", "Rework"],
    ),
    "Caller ID": GenericSimulatedPortalAdapter(
        "Caller ID",
        ["Outgoing call", "Answered call", "Missed call", "Follow-up call"],
    ),
    "Sale Point": GenericSimulatedPortalAdapter(
        "Sale Point",
        ["Sales entry", "Sale conversion", "Target update", "Pending entry"],
    ),
    "Employee Portal": GenericSimulatedPortalAdapter(
        "Employee Portal",
        ["Profile update", "Leave request", "Correction request", "Report download"],
    ),
    "Sprint Board": GenericSimulatedPortalAdapter(
        "Sprint Board",
        ["Task started", "Deliverable submitted", "Code review", "Sprint update"],
    ),
    "HRMS": GenericSimulatedPortalAdapter(
        "HRMS",
        ["Candidate added", "Interview scheduled", "Candidate follow-up", "Offer processed"],
    ),
    "ATS": GenericSimulatedPortalAdapter(
        "ATS",
        ["Resume screened", "Pipeline updated", "Interview feedback", "Hiring summary"],
    ),
    "Communication": GenericSimulatedPortalAdapter(
        "Communication",
        ["Client meeting", "Email sent", "Business message", "Follow-up"],
    ),
}


def get_portal_adapter(portal_name: str) -> BusinessPortalAdapter:
    """Return the registered adapter for a portal or raise 422."""
    adapter = PORTAL_ADAPTERS.get(portal_name)
    if not adapter:
        raise HTTPException(status_code=422, detail=f"Unknown business portal: {portal_name}")
    return adapter
