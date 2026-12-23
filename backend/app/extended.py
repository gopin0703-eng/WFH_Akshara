"""Backward-compatible re-exports for legacy sandbox tests."""
from __future__ import annotations

from .models.entities import DemoRecord as Record
from .productivity.engine import CATEGORIES, classify_intervals


def classify(intervals):
    """Legacy wrapper returning only category totals."""
    mapped = [(a, b, c, c) for a, b, c in intervals]
    totals, _ = classify_intervals(mapped)
    return totals
