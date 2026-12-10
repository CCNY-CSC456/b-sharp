"""REQ-OPS-008: classify the age of Radar records for the Command dashboard."""

import os
from datetime import datetime, timezone

DEFAULT_STALE_SECONDS = 15


def add_freshness(snapshot, now=None):
    """Radar's legacy timestamps are local to the shared host. Keep the original text."""
    now = now or datetime.now(timezone.utc)
    try:
        limit = int(os.environ.get("COMMAND_STALE_SECONDS", DEFAULT_STALE_SECONDS))
        if limit < 1:
            raise ValueError
    except ValueError:
        limit = DEFAULT_STALE_SECONDS

    snapshot["stale_after_seconds"] = limit
    for plane in snapshot["aircraft"]:
        try:
            recorded = datetime.fromisoformat(plane["timestamp"]).astimezone(timezone.utc)
            age = (now - recorded).total_seconds()
        except (ValueError, TypeError, OverflowError, OSError):
            age = -1
        if plane["status"] == "Parked":
            status = "parked"
        elif age < 0:
            status = "unknown"
        elif age >= limit:
            status = "old"
        else:
            status = "recent"
        plane["record_freshness"] = status
    return snapshot
