"""Explicit result ordering for verified posting and feed observation dates."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any


def _timestamp(value: Any) -> float | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.timestamp()
    except (ValueError, TypeError, OverflowError):
        return None


def sort_jobs(jobs: list[dict[str, Any]], order: str) -> list[dict[str, Any]]:
    """Sort without treating imports/observations as employer posting dates."""
    if order == "Newest verified posting":
        return sorted(jobs, key=lambda job: _timestamp(job.get("posted_at")) or float("-inf"), reverse=True)
    if order == "Recently seen in feed":
        return sorted(jobs, key=lambda job: _timestamp(job.get("last_seen_at")) or float("-inf"), reverse=True)
    return list(jobs)
