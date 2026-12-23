"""Role-based access control, team isolation, and resource authorization."""
from __future__ import annotations

from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
import jwt
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.database import get_db
from ..core.security import decode_access_token
from ..models.entities import Employee

bearer = HTTPBearer(auto_error=False)


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: Session = Depends(get_db),
) -> Employee:
    """Resolve and validate the authenticated active employee from JWT."""
    if not credentials:
        raise HTTPException(status_code=401, detail="Authentication required")
    try:
        claims = decode_access_token(credentials.credentials)
        emp_id = int(claims["sub"])
    except (ValueError, KeyError, jwt.InvalidTokenError):
        raise HTTPException(status_code=401, detail="Invalid or expired session")

    emp = db.get(Employee, emp_id)
    if not emp or not emp.active:
        raise HTTPException(status_code=401, detail="Account inactive or not found")
    return emp


def require_roles(*allowed_roles: str):
    """Dependency factory enforcing one of the allowed roles."""

    def _checker(user: Employee = Depends(get_current_user)) -> Employee:
        if user.role not in allowed_roles:
            raise HTTPException(status_code=403, detail=f"Requires role: {', '.join(allowed_roles)}")
        return user

    return _checker


def visible_employees(db: Session, user: Employee) -> list[Employee]:
    """Return employees visible to the current user according to RBAC isolation."""
    q = select(Employee)
    if user.role == "EMPLOYEE":
        q = q.where(Employee.id == user.id)
    elif user.role == "MANAGER":
        q = q.where((Employee.manager_id == user.id) | (Employee.id == user.id))
    return list(db.scalars(q.order_by(Employee.id)))


def visible_employee_ids(db: Session, user: Employee) -> list[int]:
    """Return IDs of employees visible to the current user."""
    return [e.id for e in visible_employees(db, user)]


def assert_employee_in_scope(db: Session, user: Employee, target_employee_id: int) -> None:
    """Raise 403 if target_employee_id is outside the current user's authorized scope."""
    if target_employee_id not in visible_employee_ids(db, user):
        raise HTTPException(status_code=403, detail="Employee is outside your authorized scope")
