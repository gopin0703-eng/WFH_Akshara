"""Activity Authenticity Detection engine: scoring, anomaly rules, and evidence corroboration.

Collects and processes aggregate counts, timestamps, and derived anomaly flags only.
Never stores keystrokes, passwords, clipboard, screenshots, or raw pointer trajectories.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.config import settings
from ..models.entities import BusinessPortalRecord, SystemSetting

DEFAULT_CONFIG: dict[str, Any] = {
    "enabled": settings.ACTIVITY_AUTHENTICITY_ENABLED,
    "stuck_touch_threshold_sec": 90,
    "held_key_threshold_sec": 90,
    "stationary_tolerance_px": 5,
    "stationary_duration_sec": 180,
    "presence_timeout_sec": 75,
    "presence_cooldown_min": 25,
    "variety_weights": {
        "mouse_move": 25,
        "mouse_click": 15,
        "scroll": 15,
        "keyboard": 30,
        "window_switch": 15,
    },
    "privacy_notice": (
        "Activity Authenticity Detection records only 60-second aggregate interaction counts, "
        "held-input durations, and derived anomaly indicators during authorized work sessions. "
        "Typed characters, passwords, clipboard contents, screenshots, and window titles are never recorded. "
        "Anomalies and missed presence checks are never treated as automatic proof of misconduct."
    ),
}

SETTING_KEY = "activity_authenticity_config"


def get_authenticity_config(db: Session) -> dict[str, Any]:
    """Load persisted authenticity thresholds & feature flag merged over defaults."""
    cfg = json.loads(json.dumps(DEFAULT_CONFIG))
    cfg["enabled"] = settings.ACTIVITY_AUTHENTICITY_ENABLED
    row = db.scalar(select(SystemSetting).where(SystemSetting.key == SETTING_KEY))
    if row and row.value_json:
        try:
            saved = json.loads(row.value_json)
            if isinstance(saved, dict):
                for k in (
                    "enabled",
                    "stuck_touch_threshold_sec",
                    "held_key_threshold_sec",
                    "stationary_tolerance_px",
                    "stationary_duration_sec",
                    "presence_timeout_sec",
                    "presence_cooldown_min",
                ):
                    if k in saved:
                        cfg[k] = saved[k]
                if isinstance(saved.get("variety_weights"), dict):
                    cfg["variety_weights"].update(saved["variety_weights"])
        except Exception:
            pass
    return cfg


def compute_variety_score(
    mouse_move_count: int,
    mouse_click_count: int,
    scroll_count: int,
    keyboard_count: int,
    window_switch_count: int,
    weights: dict[str, int] | None = None,
) -> float:
    """
    Compute normalized 0-100 interaction variety score for a 60-second window.

    Each dimension is capped independently so repetitive single-channel events
    cannot artificially inflate the score. Not all input types are required.
    """
    w = weights or DEFAULT_CONFIG["variety_weights"]
    # Saturation caps per 60s window
    move_norm = min(1.0, max(0, mouse_move_count) / 40.0)
    click_norm = min(1.0, max(0, mouse_click_count) / 8.0)
    scroll_norm = min(1.0, max(0, scroll_count) / 10.0)
    key_norm = min(1.0, max(0, keyboard_count) / 45.0)
    switch_norm = min(1.0, max(0, window_switch_count) / 4.0)

    raw = (
        move_norm * float(w.get("mouse_move", 25))
        + click_norm * float(w.get("mouse_click", 15))
        + scroll_norm * float(w.get("scroll", 15))
        + key_norm * float(w.get("keyboard", 30))
        + switch_norm * float(w.get("window_switch", 15))
    )
    return round(min(100.0, max(0.0, raw)), 2)


def find_corroborating_portal(db: Session, employee_id: int, window_start: datetime, window_end: datetime) -> str | None:
    """Check Workbook, Caller ID, Sprint Board, or Sale Point for independent work evidence."""
    low = (window_start - timedelta(minutes=15)).astimezone(timezone.utc).isoformat()
    high = (window_end + timedelta(minutes=5)).astimezone(timezone.utc).isoformat()
    rows = db.scalars(
        select(BusinessPortalRecord)
        .where(
            BusinessPortalRecord.employee_id == employee_id,
            BusinessPortalRecord.portal_name.in_(("Workbook", "Caller ID", "Sprint Board", "Sale Point")),
            BusinessPortalRecord.created_at >= low,
            BusinessPortalRecord.created_at <= high,
        )
        .order_by(BusinessPortalRecord.id.desc())
        .limit(1)
    )
    rec = next(iter(rows), None)
    return rec.portal_name if rec else None


def evaluate_authenticity_window(
    *,
    mouse_move_count: int,
    mouse_click_count: int,
    scroll_count: int,
    keyboard_count: int,
    window_switch_count: int,
    stuck_touch_seconds: int,
    stationary_pointer_seconds: int,
    held_key_seconds: int,
    repetitive_mouse_movement: bool = False,
    repeated_pointer_positions: bool = False,
    regular_input_intervals: bool = False,
    continuous_mouse_press: bool = False,
    held_keyboard_input: bool = False,
    repetitive_clicking: bool = False,
    sustained_pointer_low_variety: bool = False,
    telemetry_complete: bool = True,
    source_mode: str = "browser_limited",
    corroborated_portal: str | None = None,
    config: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """
    Classify a 60-second window into ACTIVE, IDLE, SUSPICIOUS, or UNVERIFIED
    while preserving anomaly flags separately.
    """
    cfg = config or DEFAULT_CONFIG
    stuck_thresh = int(cfg.get("stuck_touch_threshold_sec", 90))
    held_key_thresh = int(cfg.get("held_key_threshold_sec", 90))
    stationary_thresh = int(cfg.get("stationary_duration_sec", 180))

    variety_score = compute_variety_score(
        mouse_move_count=mouse_move_count,
        mouse_click_count=mouse_click_count,
        scroll_count=scroll_count,
        keyboard_count=keyboard_count,
        window_switch_count=window_switch_count,
        weights=cfg.get("variety_weights"),
    )

    flags: list[str] = []
    if stuck_touch_seconds >= stuck_thresh or continuous_mouse_press:
        flags.append("STUCK_TOUCH")
    if held_key_seconds >= held_key_thresh or held_keyboard_input:
        flags.append("HELD_KEY")
    if stationary_pointer_seconds >= stationary_thresh:
        flags.append("STATIONARY_POINTER")
    if repetitive_mouse_movement:
        flags.append("REPETITIVE_MOVEMENT")
    if repeated_pointer_positions:
        flags.append("REPEATED_POINTER_POSITIONS")
    if regular_input_intervals:
        flags.append("REGULAR_INPUT_INTERVALS")
    if repetitive_clicking:
        flags.append("REPETITIVE_CLICKING")
    if sustained_pointer_low_variety or (
        mouse_move_count >= 20 and mouse_click_count == 0 and scroll_count == 0 and keyboard_count == 0
    ):
        if "SUSTAINED_POINTER_LOW_VARIETY" not in flags:
            flags.append("SUSTAINED_POINTER_LOW_VARIETY")

    repetitive_pattern_flag = any(
        f in flags
        for f in (
            "STUCK_TOUCH",
            "HELD_KEY",
            "REPETITIVE_MOVEMENT",
            "REPEATED_POINTER_POSITIONS",
            "REGULAR_INPUT_INTERVALS",
            "REPETITIVE_CLICKING",
            "SUSTAINED_POINTER_LOW_VARIETY",
        )
    )

    # Filter out meaningless held-state events when computing independent meaningful total
    meaningful_interactions = (
        max(0, mouse_click_count) + max(0, scroll_count) + max(0, keyboard_count if held_key_seconds < held_key_thresh else 0)
    )
    total_any = meaningful_interactions + max(0, mouse_move_count) + max(0, window_switch_count)

    # Primary category classification
    if corroborated_portal:
        classification = "ACTIVE"
        anomaly_category = flags[0] if flags else "NONE"
    elif not telemetry_complete:
        classification = "SUSPICIOUS" if repetitive_pattern_flag else "UNVERIFIED"
        anomaly_category = flags[0] if flags else "INCOMPLETE_TELEMETRY"
    elif repetitive_pattern_flag:
        classification = "SUSPICIOUS"
        anomaly_category = flags[0]
    elif stationary_pointer_seconds >= stationary_thresh and meaningful_interactions == 0:
        classification = "IDLE"
        anomaly_category = "STATIONARY_POINTER"
    elif total_any == 0:
        if source_mode == "browser_limited":
            # Missing browser tab activity is not system-wide inactivity
            classification = "UNVERIFIED"
            anomaly_category = "LIMITED_BROWSER_VISIBILITY"
        else:
            classification = "IDLE"
            anomaly_category = "NONE"
    else:
        classification = "ACTIVE"
        anomaly_category = "NONE"

    return {
        "classification": classification,
        "anomaly_category": anomaly_category,
        "anomaly_flags": flags,
        "variety_score": variety_score,
        "repetitive_pattern_flag": repetitive_pattern_flag,
    }
