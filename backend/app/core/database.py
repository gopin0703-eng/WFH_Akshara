"""Database engine, session dependency, and concurrency helpers."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Generator

from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import DeclarativeBase, Session

from .config import settings


def _make_engine(url: str):
    kwargs = {"pool_pre_ping": True}
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
    return create_engine(url, **kwargs)


engine = _make_engine(settings.DATABASE_URL)


class Base(DeclarativeBase):
    """Base declarative class for all ORM models."""


def get_db() -> Generator[Session, None, None]:
    """Yield a SQLAlchemy session per request."""
    with Session(engine) as session:
        yield session


def now_utc() -> datetime:
    """Return current UTC datetime."""
    return datetime.now(timezone.utc)


def now_iso() -> str:
    """Return current UTC ISO-8601 timestamp string."""
    return now_utc().isoformat()


def lock_employee(session: Session, employee_id: int) -> None:
    """Acquire a row-level or transaction write lock for an employee."""
    if settings.DATABASE_URL.startswith("sqlite"):
        session.execute(text("BEGIN IMMEDIATE"))
    else:
        from ..models.entities import Employee

        session.execute(select(Employee).where(Employee.id == employee_id).with_for_update())
