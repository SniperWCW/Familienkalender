"""Familienplaner – Familienkalender mit Personen-Zuordnung für Home Assistant."""

from __future__ import annotations

import logging
import uuid
from datetime import timedelta
from pathlib import Path
from typing import Any

import voluptuous as vol

from homeassistant.components import websocket_api
from homeassistant.components.frontend import add_extra_js_url
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.start import async_at_started
from homeassistant.helpers.typing import ConfigType
from homeassistant.util import dt as dt_util

from .const import (
    CONF_PERSONS,
    CONF_RULES,
    DOMAIN,
    FIELDS,
    FRONTEND_BASE_URL,
    FRONTEND_CARD_FILE,
    MAX_WS_RANGE_DAYS,
    OPERATORS,
    VERSION,
)
from .coordinator import FamilienplanerCoordinator
from .engine import async_fetch_events, to_public
from .matching import validate_pattern

_LOGGER = logging.getLogger(__name__)

PLATFORMS = ["sensor"]
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Karte ausliefern und WebSocket-Befehle registrieren (einmalig)."""
    frontend_dir = Path(__file__).parent / "frontend"
    await hass.http.async_register_static_paths(
        [StaticPathConfig(FRONTEND_BASE_URL, str(frontend_dir), cache_headers=False)]
    )
    add_extra_js_url(hass, f"{FRONTEND_BASE_URL}/{FRONTEND_CARD_FILE}?v={VERSION}")

    websocket_api.async_register_command(hass, ws_events)
    websocket_api.async_register_command(hass, ws_add_rule)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    coordinator = FamilienplanerCoordinator(hass, entry)
    await coordinator.async_config_entry_first_refresh()
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator

    # Beim Start sind Kalender oft noch nicht bereit -> nach dem Start nochmal laden.
    async def _refresh_after_start(_hass: HomeAssistant) -> None:
        await coordinator.async_request_refresh()

    entry.async_on_unload(async_at_started(hass, _refresh_after_start))

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_reload_entry))
    return True


async def _async_reload_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        hass.data[DOMAIN].pop(entry.entry_id, None)
    return unloaded


def _get_coordinator(hass: HomeAssistant) -> FamilienplanerCoordinator | None:
    coordinators = hass.data.get(DOMAIN, {})
    return next(iter(coordinators.values()), None)


def _public_person(person: dict[str, Any]) -> dict[str, Any]:
    name = person.get("name", "")
    return {
        "id": person["id"],
        "name": name,
        "color": person.get("color", "#6B7280"),
        "initial": name[:1].upper(),
    }


@websocket_api.websocket_command(
    {
        vol.Required("type"): "familienplaner/events",
        vol.Required("start"): cv.string,
        vol.Required("end"): cv.string,
    }
)
@websocket_api.async_response
async def ws_events(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Termine im Zeitraum inkl. Personen-Zuordnung (für die Karte)."""
    coordinator = _get_coordinator(hass)
    if coordinator is None:
        connection.send_error(msg["id"], "not_configured", "Familienplaner ist nicht eingerichtet")
        return

    start = dt_util.parse_datetime(msg["start"])
    end = dt_util.parse_datetime(msg["end"])
    if start is None or end is None or end <= start:
        connection.send_error(msg["id"], "invalid_range", "Ungültiger Zeitraum")
        return
    if end - start > timedelta(days=MAX_WS_RANGE_DAYS):
        connection.send_error(msg["id"], "range_too_large", "Zeitraum zu groß")
        return

    options = coordinator.options
    events = await async_fetch_events(hass, options, start, end)
    connection.send_result(
        msg["id"],
        {
            "persons": [_public_person(p) for p in options.get(CONF_PERSONS, [])],
            "events": [to_public(e) for e in events],
        },
    )


@websocket_api.require_admin
@websocket_api.websocket_command(
    {
        vol.Required("type"): "familienplaner/add_rule",
        vol.Required("field"): vol.In(FIELDS),
        vol.Required("operator"): vol.In(OPERATORS),
        vol.Required("pattern"): cv.string,
        vol.Required("persons"): vol.All(cv.ensure_list, [cv.string], vol.Length(min=1)),
        vol.Optional("case_sensitive", default=False): cv.boolean,
    }
)
@callback
def ws_add_rule(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Neue Regel an erster Stelle einfügen (z. B. Schnellzuordnung in der Karte)."""
    coordinator = _get_coordinator(hass)
    if coordinator is None:
        connection.send_error(msg["id"], "not_configured", "Familienplaner ist nicht eingerichtet")
        return

    entry = coordinator.entry
    options = dict(entry.options)
    valid_ids = {p["id"] for p in options.get(CONF_PERSONS, [])}
    if not msg["persons"] or any(pid not in valid_ids for pid in msg["persons"]):
        connection.send_error(msg["id"], "unknown_person", "Unbekannte Person")
        return
    if not validate_pattern(msg["operator"], msg["pattern"]):
        connection.send_error(msg["id"], "invalid_pattern", "Ungültiges Muster")
        return

    rule = {
        "id": uuid.uuid4().hex[:8],
        "field": msg["field"],
        "operator": msg["operator"],
        "pattern": msg["pattern"],
        "persons": list(msg["persons"]),
        "case_sensitive": msg["case_sensitive"],
    }
    options[CONF_RULES] = [rule, *options.get(CONF_RULES, [])]
    hass.config_entries.async_update_entry(entry, options=options)
    connection.send_result(msg["id"], {"rule_id": rule["id"]})
