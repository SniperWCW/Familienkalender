"""Termine aus Kalender-Entitäten laden und Personen zuordnen."""

from __future__ import annotations

import asyncio
import hashlib
import logging
from datetime import date, datetime, timedelta
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from .const import (
    CONF_CALENDARS,
    CONF_FALLBACK,
    CONF_MULTI,
    CONF_PERSONS,
    CONF_RULES,
    FALLBACK_UNASSIGNED,
)
from .matching import assign_persons

_LOGGER = logging.getLogger(__name__)


def _parse(value: Any) -> datetime | date | None:
    """Wandelt Kalenderwerte (str/date/datetime) in date oder lokales datetime."""
    if isinstance(value, datetime):
        return dt_util.as_local(value) if value.tzinfo else value.replace(
            tzinfo=dt_util.get_default_time_zone()
        )
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        parsed = dt_util.parse_datetime(value)
        if parsed is not None:
            return _parse(parsed)
        return dt_util.parse_date(value)
    return None


def normalize_event(raw: dict[str, Any], calendar: str) -> dict[str, Any] | None:
    """Vereinheitlicht einen Roh-Termin. ``end_dt`` ist exklusiv."""
    start = _parse(raw.get("start"))
    if start is None:
        return None
    end = _parse(raw.get("end"))

    tz = dt_util.get_default_time_zone()
    if isinstance(start, datetime):
        all_day = False
        start_dt = start
        end_dt = end if isinstance(end, datetime) else start + timedelta(hours=1)
        if end_dt <= start_dt:
            end_dt = start_dt + timedelta(minutes=30)
    else:
        all_day = True
        end_date = end if isinstance(end, date) and not isinstance(end, datetime) else start + timedelta(days=1)
        if end_date <= start:
            end_date = start + timedelta(days=1)
        start_dt = datetime(start.year, start.month, start.day, tzinfo=tz)
        end_dt = datetime(end_date.year, end_date.month, end_date.day, tzinfo=tz)

    summary = str(raw.get("summary") or "").strip()
    uid = hashlib.sha1(
        f"{calendar}|{start_dt.isoformat()}|{summary}".encode()
    ).hexdigest()[:12]

    return {
        "id": uid,
        "summary": summary,
        "description": str(raw.get("description") or ""),
        "location": str(raw.get("location") or ""),
        "calendar": calendar,
        "all_day": all_day,
        "start_dt": start_dt,
        "end_dt": end_dt,
        "persons": [],
    }


async def _fetch_one(
    hass: HomeAssistant, entity_id: str, start: datetime, end: datetime
) -> list[dict[str, Any]]:
    try:
        response = await hass.services.async_call(
            "calendar",
            "get_events",
            {"entity_id": entity_id, "start_date_time": start, "end_date_time": end},
            blocking=True,
            return_response=True,
        )
    except Exception as err:  # noqa: BLE001 - ein defekter Kalender darf nicht alles stoppen
        _LOGGER.warning("Kalender %s konnte nicht gelesen werden: %s", entity_id, err)
        return []

    raw_events = (response or {}).get(entity_id, {}).get("events", [])
    events = []
    for raw in raw_events:
        event = normalize_event(raw, entity_id)
        if event is not None:
            events.append(event)
    return events


async def async_fetch_events(
    hass: HomeAssistant, options: dict[str, Any], start: datetime, end: datetime
) -> list[dict[str, Any]]:
    """Alle Termine der konfigurierten Kalender im Zeitraum, mit Zuordnung."""
    calendars: list[str] = options.get(CONF_CALENDARS, [])
    if not calendars:
        return []

    results = await asyncio.gather(
        *(_fetch_one(hass, entity_id, start, end) for entity_id in calendars)
    )
    events = [event for chunk in results for event in chunk]

    person_ids = {p["id"] for p in options.get(CONF_PERSONS, [])}
    rules = options.get(CONF_RULES, [])
    fallback = options.get(CONF_FALLBACK, FALLBACK_UNASSIGNED)
    multi = options.get(CONF_MULTI, True)
    for event in events:
        event["persons"] = assign_persons(event, rules, person_ids, fallback, multi)

    events.sort(key=lambda e: (e["start_dt"], e["summary"]))
    return events


def to_public(event: dict[str, Any]) -> dict[str, Any]:
    """JSON-Darstellung für die Karte. Ganztägig: Datum, Ende inklusiv."""
    if event["all_day"]:
        start = event["start_dt"].date().isoformat()
        end = (event["end_dt"] - timedelta(days=1)).date().isoformat()
    else:
        start = event["start_dt"].isoformat()
        end = event["end_dt"].isoformat()
    return {
        "id": event["id"],
        "summary": event["summary"],
        "location": event["location"],
        "calendar": event["calendar"],
        "all_day": event["all_day"],
        "start": start,
        "end": end,
        "persons": event["persons"],
    }


def overlaps_day(event: dict[str, Any], day_start: datetime) -> bool:
    """Überschneidet der Termin den Kalendertag ab ``day_start``?"""
    day_end = day_start + timedelta(days=1)
    return event["start_dt"] < day_end and event["end_dt"] > day_start
