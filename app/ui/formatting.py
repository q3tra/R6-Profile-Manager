from __future__ import annotations

from datetime import datetime, timezone


def local_datetime(iso_utc: str | None) -> str:
    """'2026-12-14T18:03:00Z' -> '14/12/2026 19:03' (heure locale)."""
    if not iso_utc:
        return "—"
    try:
        moment = datetime.strptime(iso_utc, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError:
        return iso_utc
    return moment.astimezone().strftime("%d/%m/%Y %H:%M")
