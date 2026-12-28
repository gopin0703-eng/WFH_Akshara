"""Business portal adapters (simulated + env-var-configured external enterprise APIs)."""
from __future__ import annotations

import os
import uuid

import httpx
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


class ConfigurableExternalPortalAdapter(GenericSimulatedPortalAdapter):
    """
    Adapter that reads enterprise API URL & key from environment variables
    (e.g., WORKBOOK_API_URL / WORKBOOK_API_KEY) so real credentials are never
    committed to Git. Falls back to a safe dummy API mode when dummy/unset.
    """

    def __init__(self, portal_name: str, allowed_actions: list[str], env_prefix: str) -> None:
        super().__init__(portal_name, allowed_actions)
        self.env_prefix = env_prefix

    def get_config(self) -> tuple[str, str, bool]:
        url = os.getenv(f"{self.env_prefix}_API_URL", "").strip().rstrip("/")
        key = os.getenv(f"{self.env_prefix}_API_KEY", "").strip()
        is_dummy = (not url) or ("dummy.akshara.local" in url) or (not key) or key.startswith("dummy-")
        return url, key, not is_dummy

    @property
    def mode(self) -> str:
        _, _, live = self.get_config()
        return "live" if live else "dummy"

    def push_record(self, payload: dict) -> dict:
        url, key, live = self.get_config()
        if not live:
            return {"mode": "dummy", "forwarded": False, "endpoint": url or "dummy://local"}

        try:
            resp = httpx.post(
                f"{url}/records",
                headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
                json=payload,
                timeout=10.0,
            )
            resp.raise_for_status()
            return {"mode": "live", "forwarded": True, "status_code": resp.status_code}
        except Exception as exc:
            raise HTTPException(status_code=502, detail=f"{self.portal_name} API sync failed: {exc}")

    def pull_records(self, employee_email: str) -> list[dict]:
        url, key, live = self.get_config()
        if not live:
            return [
                {
                    "external_id": f"dummy-{self.env_prefix.lower()}-{uuid.uuid4().hex[:8]}",
                    "action": self.allowed_actions[0],
                    "reference": f"{self.env_prefix[:3]}-DUMMY-01",
                    "title": f"Dummy {self.portal_name} sync record",
                    "outcome": "completed",
                    "duration_minutes": 20,
                    "status": "COMPLETED",
                }
            ]

        try:
            resp = httpx.get(
                f"{url}/records",
                params={"employee_email": employee_email},
                headers={"Authorization": f"Bearer {key}"},
                timeout=10.0,
            )
            resp.raise_for_status()
            data = resp.json()
            return data if isinstance(data, list) else data.get("records", [])
        except Exception as exc:
            raise HTTPException(status_code=502, detail=f"{self.portal_name} API pull failed: {exc}")


PORTAL_ADAPTERS: dict[str, BusinessPortalAdapter] = {
    "ERP": GenericSimulatedPortalAdapter(
        "ERP",
        ["Create record", "Update record", "Approval", "Completed transaction", "Error"],
    ),
    "Workbook": ConfigurableExternalPortalAdapter(
        "Workbook",
        ["Lead created", "Lead updated", "Follow-up", "Customer updated", "Error", "Rework"],
        "WORKBOOK",
    ),
    "Caller ID": ConfigurableExternalPortalAdapter(
        "Caller ID",
        ["Outgoing call", "Answered call", "Missed call", "Follow-up call"],
        "CALLER_ID",
    ),
    "Sale Point": ConfigurableExternalPortalAdapter(
        "Sale Point",
        ["Sales entry", "Sale conversion", "Target update", "Pending entry"],
        "SALE_POINT",
    ),
    "Employee Portal": GenericSimulatedPortalAdapter(
        "Employee Portal",
        ["Profile update", "Leave request", "Correction request", "Report download"],
    ),
    "Sprint Board": ConfigurableExternalPortalAdapter(
        "Sprint Board",
        ["Task started", "Deliverable submitted", "Code review", "Sprint update"],
        "SPRINT_BOARD",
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
