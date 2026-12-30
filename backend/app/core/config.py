"""Application configuration loaded from environment variables."""
from __future__ import annotations

import os
import secrets
from pathlib import Path


def _parse_origins(raw: str | None) -> list[str]:
    if not raw:
        return [
            "http://localhost:5173",
            "http://127.0.0.1:5173",
            "http://localhost:5174",
            "http://127.0.0.1:5174",
        ]
    return [item.strip() for item in raw.split(",") if item.strip()]


class Settings:
    """Central runtime settings."""

    APP_NAME: str = "Akshara Work Intelligence"
    APP_VERSION: str = "1.0.0"
    API_PREFIX: str = "/api/v1"

    DATABASE_URL: str = os.getenv("DATABASE_URL", "sqlite:///./sandbox.db")
    JWT_SECRET: str = os.getenv("JWT_SECRET") or secrets.token_hex(32)
    JWT_ALGORITHM: str = "HS256"
    JWT_ISSUER: str = "akshara"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = int(os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", "60"))
    REFRESH_TOKEN_EXPIRE_DAYS: int = int(os.getenv("REFRESH_TOKEN_EXPIRE_DAYS", "7"))

    CORS_ORIGINS: list[str] = _parse_origins(os.getenv("CORS_ORIGINS"))
    COOKIE_SECURE: bool = os.getenv("COOKIE_SECURE", "true" if os.getenv("VERCEL") == "1" else "false").lower() == "true"

    REPORTS_DIR: Path = Path(
        os.getenv(
            "REPORTS_DIR",
            "/tmp/generated_reports" if os.getenv("VERCEL") == "1" else str(Path(__file__).resolve().parents[2] / "generated_reports"),
        )
    )
    DEFAULT_TIMEZONE: str = os.getenv("DEFAULT_TIMEZONE", "Asia/Kolkata")
    DEMO_MODE: bool = os.getenv("DEMO_MODE", "true").lower() == "true"

    LLM_API_KEY: str | None = os.getenv("LLM_API_KEY") or None
    LLM_MODEL: str = os.getenv("LLM_MODEL", "gpt-4o-mini")
    LLM_BASE_URL: str = os.getenv("LLM_BASE_URL", "https://api.openai.com/v1")

    AKSHARA_DOCS_API_BASE_URL: str | None = os.getenv("AKSHARA_DOCS_API_BASE_URL") or None
    AKSHARA_DOCS_API_KEY: str | None = os.getenv("AKSHARA_DOCS_API_KEY") or None
    AKSHARA_DOCS_CACHE_TTL_SEC: int = int(os.getenv("AKSHARA_DOCS_CACHE_TTL_SEC", "600"))

    ACTIVITY_AUTHENTICITY_ENABLED: bool = os.getenv("ACTIVITY_AUTHENTICITY_ENABLED", "false").lower() == "true"

    LOGIN_RATE_LIMIT_MAX: int = int(os.getenv("LOGIN_RATE_LIMIT_MAX", "20"))
    LOGIN_RATE_LIMIT_WINDOW_SEC: int = int(os.getenv("LOGIN_RATE_LIMIT_WINDOW_SEC", "60"))


settings = Settings()
settings.REPORTS_DIR.mkdir(parents=True, exist_ok=True)
