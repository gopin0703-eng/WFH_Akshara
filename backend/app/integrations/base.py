"""Reusable adapter interface for business portal integrations."""
from __future__ import annotations

import json
from abc import ABC, abstractmethod
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.database import now_iso
from ..models.entities import BusinessEvent, BusinessPortalRecord
from ..security.audit import record_audit


@dataclass
class NormalizedPortalEvent:
    """Normalized business-event payload independent of source system."""

    employee_id: int
    source_system: str
    event_type: str
    business_record_id: str
    description: str
    start_time: str | None
    end_time: str | None
    outcome: str
    quality_indicator: float | None = None
    verification_status: str = "VERIFIED"
    metadata: dict | None = None


class BusinessPortalAdapter(ABC):
    """Abstract base class so simulation adapters can be replaced by real APIs."""

    portal_name: str
    is_simulated: bool = True

    @abstractmethod
    def validate_payload(self, payload: dict) -> None:
        """Validate portal-specific fields."""

    def ingest(self, db: Session, employee_id: int, external_id: str, payload: dict) -> tuple[BusinessPortalRecord, BusinessEvent]:
        """Idempotently store a portal record and normalized business event."""
        self.validate_payload(payload)
        existing_event = db.scalar(
            select(BusinessEvent).where(
                BusinessEvent.source == self.portal_name,
                BusinessEvent.external_id == external_id,
            )
        )
        if existing_event:
            rec = db.scalar(
                select(BusinessPortalRecord).where(
                    BusinessPortalRecord.portal_name == self.portal_name,
                    BusinessPortalRecord.record_code == existing_event.business_record_id,
                )
            )
            if rec:
                return rec, existing_event

        ts = now_iso()
        record_code = str(payload.get("reference") or external_id)[:100]
        rec = BusinessPortalRecord(
            employee_id=employee_id,
            portal_name=self.portal_name,
            record_type=str(payload.get("record_type") or payload.get("action") or "Transaction")[:60],
            record_code=record_code,
            title=str(payload.get("title") or payload.get("description") or f"{self.portal_name} {record_code}")[:200],
            status=str(payload.get("status") or "COMPLETED")[:40],
            customer_or_candidate=str(payload.get("customer_or_candidate") or "")[:150],
            amount=float(payload.get("amount") or 0.0),
            duration_minutes=int(payload.get("duration_minutes") or 0),
            metadata_json=json.dumps({**payload, "simulated": self.is_simulated}),
            created_at=ts,
            updated_at=ts,
        )
        db.add(rec)
        db.flush()

        ev = BusinessEvent(
            employee_id=employee_id,
            source=self.portal_name,
            external_id=external_id,
            description=str(payload.get("description") or f"{payload.get('action', 'Activity')} ({record_code})"),
            occurred=ts,
            event_type=str(payload.get("action") or "transaction")[:60],
            business_record_id=record_code,
            start_time=payload.get("start_time"),
            end_time=payload.get("end_time"),
            outcome=str(payload.get("outcome") or "completed")[:120],
            quality_indicator=payload.get("quality_indicator"),
            verification_status="VERIFIED",
            metadata_json=json.dumps({"portal_record_id": rec.id, "simulated": self.is_simulated}),
            created_at=ts,
        )
        db.add(ev)
        record_audit(
            db,
            actor_id=employee_id,
            action="portal_event_ingested",
            entity_type="business_event",
            entity_id=external_id,
            details={"portal": self.portal_name, "simulated": self.is_simulated},
        )
        return rec, ev
