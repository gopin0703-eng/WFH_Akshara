"""Deterministic analytics observations with optional approved LLM summarization."""
from __future__ import annotations

import httpx

from ..core.config import settings


def generate_observation(
    employee_name: str,
    verified_seconds: int,
    unverified_seconds: int,
    idle_seconds: int,
    completed_tasks: int,
    total_tasks: int,
    overdue_tasks: int,
    portal_counts: dict[str, int],
) -> str:
    """Generate a grounded, non-punitive observation from recorded evidence."""
    ver_h = verified_seconds / 3600
    unv_m = round(unverified_seconds / 60)
    idle_m = round(idle_seconds / 60)
    portal_total = sum(portal_counts.values())

    parts = [
        f"{employee_name} recorded {ver_h:.2f} hours of verified productive contribution.",
        f"{completed_tasks} of {total_tasks} assigned tasks are completed ({overdue_tasks} overdue).",
    ]
    if portal_total > 0:
        details = ", ".join(f"{src}: {cnt}" for src, cnt in sorted(portal_counts.items()))
        parts.append(f"Recorded {portal_total} business portal event(s) ({details}).")
    if unv_m > 0:
        parts.append(f"{unv_m} minutes remain unverified and available for employee clarification.")
    if idle_m > 0:
        parts.append(f"{idle_m} minutes of idle time were observed.")
    return " ".join(parts)


def generate_optional_llm_summary(structured_metrics: dict) -> dict:
    """
    Optionally call an approved LLM API to summarize structured analytics,
    falling back deterministically when no API key is configured or on error.
    """
    deterministic = structured_metrics.get("observation", "")
    if not settings.LLM_API_KEY:
        return {
            "summary": deterministic,
            "source": "deterministic_fallback",
            "ai_labeled": False,
        }

    prompt = (
        "Summarize the following verified workforce productivity metrics neutrally in 2 sentences. "
        "Do not infer dishonesty, emotion, motivation, or misconduct. Cite only the provided numbers:\n"
        f"Verified hours: {structured_metrics.get('verified', 0) / 3600:.2f}, "
        f"Unverified minutes: {round(structured_metrics.get('unverified_seconds', 0) / 60)}, "
        f"Completed tasks: {structured_metrics.get('completed', 0)}/{structured_metrics.get('tasks', 0)}, "
        f"Overdue tasks: {structured_metrics.get('overdue', 0)}."
    )
    try:
        resp = httpx.post(
            f"{settings.LLM_BASE_URL}/chat/completions",
            headers={"Authorization": f"Bearer {settings.LLM_API_KEY}"},
            json={
                "model": settings.LLM_MODEL,
                "messages": [{"role": "user", "content": prompt}],
                "temperature": 0.2,
                "max_tokens": 140,
            },
            timeout=10.0,
        )
        resp.raise_for_status()
        content = resp.json()["choices"][0]["message"]["content"].strip()
        return {
            "summary": f"[AI-Assisted Summary] {content}",
            "source": "llm",
            "ai_labeled": True,
        }
    except Exception:
        return {
            "summary": deterministic,
            "source": "deterministic_fallback",
            "ai_labeled": False,
        }
