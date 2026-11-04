"""Konstanten für den Familienplaner."""

from __future__ import annotations

DOMAIN = "familienplaner"
VERSION = "0.1.0"

CONF_PERSONS = "persons"
CONF_CALENDARS = "calendars"
CONF_RULES = "rules"
CONF_FALLBACK = "fallback"
CONF_MULTI = "multi"

FALLBACK_UNASSIGNED = "unassigned"

FIELDS = ["summary", "location", "description", "calendar"]
OPERATORS = ["contains", "equals", "starts_with", "regex"]

DEFAULT_COLORS = [
    "#2F6FDE",
    "#E8782B",
    "#1E9E7A",
    "#7A52D6",
    "#C2255C",
    "#B08900",
    "#0E8FA8",
    "#6B7280",
]

FRONTEND_BASE_URL = "/familienplaner_static"
FRONTEND_CARD_FILE = "familienplaner-card.js"

UPDATE_INTERVAL_MINUTES = 5
SENSOR_DAYS_AHEAD = 14
MAX_WS_RANGE_DAYS = 62
