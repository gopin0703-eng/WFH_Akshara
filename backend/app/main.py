"""FastAPI application entrypoint, lifespan scheduler, CORS, and API router registration."""
from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from .api.v1 import (
    activity,
    admin,
    approvals,
    attendance,
    auth,
    authenticity,
    chat,
    employees,
    knowledge,
    notifications,
    portals,
    productivity,
    reports,
    schedules,
    tasks,
)
from .core.config import settings
from .core.database import Base, engine
from .scheduler.jobs import start_scheduler, stop_scheduler


@asynccontextmanager
async def lifespan(app: FastAPI):
    import os
    if os.getenv("VERCEL") != "1":
        start_scheduler()
    try:
        yield
    finally:
        if os.getenv("VERCEL") != "1":
            stop_scheduler()


app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    lifespan=lifespan,
    docs_url="/docs",
    redoc_url="/redoc",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)


@app.get("/health")
def health():
    return {
        "status": "ok",
        "app": settings.APP_NAME,
        "version": settings.APP_VERSION,
        "demo_mode": settings.DEMO_MODE,
        "monitoring": False,
    }


@app.get("/ready")
def ready():
    with engine.connect() as conn:
        conn.execute(text("SELECT 1"))
    return {"status": "ready"}


for router_mod in (
    auth,
    chat,
    employees,
    schedules,
    attendance,
    activity,
    tasks,
    portals,
    productivity,
    approvals,
    reports,
    notifications,
    knowledge,
    admin,
    authenticity,
):
    app.include_router(router_mod.router, prefix=settings.API_PREFIX)

# Backward-compatible export for tests that import Base/engine from app.main
__all__ = ["app", "Base", "engine"]
