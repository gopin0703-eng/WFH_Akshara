"""Authentication, refresh token rotation, logout, and password reset endpoints."""
from __future__ import annotations

from datetime import timedelta
import os

import httpx
from fastapi import APIRouter, Cookie, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ...core.config import settings
from ...core.database import get_db, now_iso, now_utc
from ...core.security import (
    create_access_token,
    generate_refresh_token,
    hash_password,
    hash_token,
    verify_password,
)
from ...models.entities import Employee, Notification, RefreshToken
from ...security.audit import record_audit
from ...security.rate_limit import login_rate_limiter
from ...security.rbac import get_current_user

router = APIRouter(tags=["Authentication"])

REFRESH_COOKIE_NAME = "akshara_refresh_token"


def serialize_employee(e: Employee) -> dict:
    return {
        "id": e.id,
        "employee_code": e.employee_code,
        "name": e.name,
        "email": e.email,
        "role": e.role,
        "department": e.department,
        "department_id": e.department_id,
        "designation": e.designation,
        "manager_id": e.manager_id,
        "joining_date": e.joining_date,
        "active": e.active,
        "work_schedule_id": e.work_schedule_id,
        "timezone": e.timezone,
        "created_at": e.created_at,
        "updated_at": e.updated_at,
    }


class LoginRequest(BaseModel):
    email: str
    password: str


class PasswordResetRequest(BaseModel):
    current_password: str
    new_password: str = Field(min_length=12, max_length=128)


class AdminResetPasswordRequest(BaseModel):
    employee_id: int
    new_password: str = Field(min_length=12, max_length=128)


def _issue_tokens(db: Session, emp: Employee, response: Response) -> dict:
    access = create_access_token(emp.id, emp.role)
    raw_refresh = generate_refresh_token()
    expires = (now_utc() + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS)).isoformat()
    db.add(
        RefreshToken(
            employee_id=emp.id,
            token_hash=hash_token(raw_refresh),
            expires_at=expires,
            revoked=False,
            created_at=now_iso(),
        )
    )
    response.set_cookie(
        key=REFRESH_COOKIE_NAME,
        value=raw_refresh,
        httponly=True,
        samesite="lax",
        secure=settings.COOKIE_SECURE,
        max_age=settings.REFRESH_TOKEN_EXPIRE_DAYS * 86400,
    )
    return {"access_token": access, "refresh_token": raw_refresh, "token_type": "bearer", "user": serialize_employee(emp)}


def _verify_workbook_credentials(email: str, password: str) -> tuple[bool, dict | None]:
    """Verify company credentials against WORKBOOK_AUTH_URL when configured."""
    auth_url = (os.getenv("WORKBOOK_AUTH_URL") or "").strip()
    if not auth_url:
        wb_api = (os.getenv("WORKBOOK_API_URL") or "").strip()
        if wb_api and not wb_api.endswith("dummy.akshara.local") and "/api/v1/external" in wb_api:
            auth_url = f"{wb_api.split('/api/v1/external')[0]}/api/v1/auth/login"
    if not auth_url:
        return False, None
    try:
        resp = httpx.post(auth_url, json={"email": email, "password": password}, timeout=15.0)
        if resp.status_code == 200:
            body = resp.json()
            user_obj = body.get("user") or (body.get("data") or {}).get("user") if isinstance(body, dict) else None
            return True, user_obj if isinstance(user_obj, dict) else {}
        return False, None
    except Exception:
        return False, None


@router.post("/auth/login")
def login(payload: LoginRequest, request: Request, response: Response, db: Session = Depends(get_db)):
    client_ip = request.client.host if request.client else "unknown"
    login_rate_limiter.check_and_record(f"{client_ip}:{payload.email.lower()}")

    email_l = payload.email.strip().lower()
    emp = db.scalar(select(Employee).where(Employee.email == email_l))
    local_ok = bool(emp and emp.active and verify_password(emp.password, payload.password))

    if not local_ok and not email_l.endswith(".example"):
        wb_ok, wb_user = _verify_workbook_credentials(email_l, payload.password)
        if wb_ok:
            if emp and emp.active:
                emp.password = hash_password(payload.password)
                local_ok = True
            elif not emp:
                sys_role = str((wb_user or {}).get("systemRole") or "EMPLOYEE").upper()
                mapped_role = sys_role if sys_role in ("ADMIN", "MANAGEMENT", "MANAGER", "EMPLOYEE") else "EMPLOYEE"
                emp = Employee(
                    name=str((wb_user or {}).get("name") or email_l.split("@")[0])[:120],
                    email=email_l,
                    password=hash_password(payload.password),
                    role=mapped_role,
                    department=str((wb_user or {}).get("department") or "General")[:100],
                    designation=str((wb_user or {}).get("title") or "Associate")[:100],
                    active=True,
                    timezone="Asia/Kolkata",
                    created_at=now_iso(),
                    updated_at=now_iso(),
                )
                db.add(emp)
                db.flush()
                emp.employee_code = f"AK-{emp.id:04d}"
                local_ok = True

    if not emp or not emp.active or not local_ok:
        record_audit(db, actor_id=emp.id if emp else None, action="login_failed", entity_type="auth", entity_id=email_l, ip_address=client_ip)
        db.commit()
        raise HTTPException(status_code=401, detail="Invalid credentials")

    tokens = _issue_tokens(db, emp, response)
    if emp.role == "EMPLOYEE":
        db.add(
            Notification(
                employee_id=emp.id,
                title="Logged In",
                message=f"You logged in at {now_iso()[:19].replace('T', ' ')} UTC.",
                category="info",
                is_read=False,
                link_path="/",
                created_at=now_iso(),
            )
        )
    record_audit(db, actor_id=emp.id, action="login_success", entity_type="auth", entity_id=str(emp.id), ip_address=client_ip)
    db.commit()
    return tokens


@router.post("/auth/refresh")
def refresh_session(
    response: Response,
    refresh_token: str | None = Cookie(default=None, alias=REFRESH_COOKIE_NAME),
    body_token: dict | None = None,
    db: Session = Depends(get_db),
):
    raw = refresh_token or (body_token.get("refresh_token") if body_token else None)
    if not raw:
        raise HTTPException(status_code=401, detail="Missing refresh token")

    hashed = hash_token(raw)
    stored = db.scalar(select(RefreshToken).where(RefreshToken.token_hash == hashed))
    if not stored or stored.revoked or stored.expires_at <= now_iso():
        raise HTTPException(status_code=401, detail="Invalid or expired refresh token")

    emp = db.get(Employee, stored.employee_id)
    if not emp or not emp.active:
        raise HTTPException(status_code=401, detail="Account inactive")

    stored.revoked = True
    new_tokens = _issue_tokens(db, emp, response)
    stored.replaced_by_hash = hash_token(new_tokens["refresh_token"])
    db.commit()
    return new_tokens


@router.post("/auth/logout")
def logout(
    response: Response,
    user: Employee = Depends(get_current_user),
    refresh_token: str | None = Cookie(default=None, alias=REFRESH_COOKIE_NAME),
    db: Session = Depends(get_db),
):
    if refresh_token:
        stored = db.scalar(select(RefreshToken).where(RefreshToken.token_hash == hash_token(refresh_token)))
        if stored:
            stored.revoked = True
    for tok in db.scalars(select(RefreshToken).where(RefreshToken.employee_id == user.id, RefreshToken.revoked == False)):  # noqa: E712
        tok.revoked = True
    if user.role == "EMPLOYEE":
        db.add(
            Notification(
                employee_id=user.id,
                title="Logged Out",
                message=f"You logged out at {now_iso()[:19].replace('T', ' ')} UTC.",
                category="info",
                is_read=False,
                link_path="/",
                created_at=now_iso(),
            )
        )
    record_audit(db, actor_id=user.id, action="logout", entity_type="auth", entity_id=str(user.id))
    db.commit()
    response.delete_cookie(REFRESH_COOKIE_NAME)
    return {"status": "logged_out"}


@router.post("/auth/reset-password")
def reset_own_password(payload: PasswordResetRequest, user: Employee = Depends(get_current_user), db: Session = Depends(get_db)):
    if not verify_password(user.password, payload.current_password):
        raise HTTPException(status_code=400, detail="Current password is incorrect")
    user.password = hash_password(payload.new_password)
    user.updated_at = now_iso()
    for tok in db.scalars(select(RefreshToken).where(RefreshToken.employee_id == user.id, RefreshToken.revoked == False)):  # noqa: E712
        tok.revoked = True
    record_audit(db, actor_id=user.id, action="password_reset", entity_type="employee", entity_id=str(user.id))
    db.commit()
    return {"status": "password_updated"}


@router.post("/auth/admin-reset-password")
def admin_reset_password(payload: AdminResetPasswordRequest, user: Employee = Depends(get_current_user), db: Session = Depends(get_db)):
    if user.role != "ADMIN":
        raise HTTPException(status_code=403, detail="Admin only")
    target = db.get(Employee, payload.employee_id)
    if not target:
        raise HTTPException(status_code=404, detail="Employee not found")
    target.password = hash_password(payload.new_password)
    target.updated_at = now_iso()
    for tok in db.scalars(select(RefreshToken).where(RefreshToken.employee_id == target.id, RefreshToken.revoked == False)):  # noqa: E712
        tok.revoked = True
    record_audit(db, actor_id=user.id, action="admin_password_reset", entity_type="employee", entity_id=str(target.id))
    db.commit()
    return {"status": "password_reset"}


@router.get("/me")
def me(user: Employee = Depends(get_current_user)):
    return serialize_employee(user)
