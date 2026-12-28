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

    def _headers(self, key: str) -> dict[str, str]:
        raw = key[7:].strip() if key.lower().startswith("bearer ") else key
        return {
            "Authorization": f"Bearer {raw}",
            "X-API-Key": raw,
            "Content-Type": "application/json",
        }

    def _normalize_items(self, data: object) -> list[dict]:
        raw_list: list = []
        if isinstance(data, list):
            raw_list = data
        elif isinstance(data, dict):
            for k in ("records", "data", "items", "results", "teams", "leads", "calls", "sales", "tasks"):
                if isinstance(data.get(k), list):
                    raw_list = data[k]
                    break
            else:
                raw_list = [data]

        normalized: list[dict] = []
        default_action = self.allowed_actions[0] if self.allowed_actions else "Sync"
        for idx, item in enumerate(raw_list):
            if not isinstance(item, dict):
                continue
            ext_id = str(item.get("external_id") or item.get("id") or item.get("_id") or item.get("code") or f"{self.env_prefix.lower()}-{idx}-{uuid.uuid4().hex[:6]}")
            ref = str(item.get("reference") or item.get("record_code") or item.get("code") or item.get("id") or ext_id)[:100]
            title = str(item.get("title") or item.get("name") or item.get("team_name") or item.get("description") or f"{self.portal_name} {ref}")[:200]
            customer = str(item.get("customer_or_candidate") or item.get("customer") or item.get("client") or item.get("lead_name") or item.get("assignee") or "")[:150]
            normalized.append(
                {
                    "external_id": ext_id,
                    "action": "",
                    "record_type": str(item.get("record_type") or item.get("action") or item.get("type") or default_action)[:60],
                    "reference": ref,
                    "title": title,
                    "status": str(item.get("status") or "COMPLETED")[:40],
                    "customer_or_candidate": customer,
                    "amount": float(item.get("amount") or item.get("revenue") or 0.0),
                    "duration_minutes": int(item.get("duration_minutes") or item.get("duration") or 0),
                    "outcome": str(item.get("outcome") or "synced")[:120],
                    "description": f"{self.portal_name}: {title}",
                }
            )
        return normalized

    def push_record(self, payload: dict) -> dict:
        url, key, live = self.get_config()
        if not live:
            return {"mode": "dummy", "forwarded": False, "endpoint": url or "dummy://local"}

        headers = self._headers(key)
        try:
            resp = httpx.post(url, headers=headers, json=payload, timeout=10.0)
            if resp.status_code in (404, 405):
                resp = httpx.post(f"{url}/records", headers=headers, json=payload, timeout=10.0)
            if resp.status_code in (404, 405):
                return {"mode": "live", "forwarded": False, "note": "Remote endpoint is read-only; stored locally"}
            resp.raise_for_status()
            return {"mode": "live", "forwarded": True, "status_code": resp.status_code}
        except httpx.HTTPStatusError as exc:
            raise HTTPException(status_code=502, detail=f"{self.portal_name} API sync failed ({exc.response.status_code})")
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

        headers = self._headers(key)
        try:
            resp = httpx.get(url, params={"employee_email": employee_email}, headers=headers, timeout=15.0)
            if resp.status_code in (404, 422):
                resp = httpx.get(url, headers=headers, timeout=15.0)
            if resp.status_code == 404:
                resp = httpx.get(f"{url}/records", params={"employee_email": employee_email}, headers=headers, timeout=15.0)
            resp.raise_for_status()
            return self._normalize_items(resp.json())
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
