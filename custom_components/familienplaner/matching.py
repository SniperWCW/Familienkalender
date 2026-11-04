"""Regel-Engine: ordnet Kalendertermine Personen zu.

Dieses Modul hat bewusst keine Home-Assistant-Abhängigkeiten, damit es
isoliert getestet werden kann.
"""

from __future__ import annotations

import re
from typing import Any, Iterable

FIELDS = ("summary", "location", "description", "calendar")
OPERATORS = ("contains", "equals", "starts_with", "regex")


def _field_text(event: dict[str, Any], field: str) -> str:
    """Text eines Termin-Feldes (leer, wenn nicht vorhanden)."""
    if field not in FIELDS:
        return ""
    value = event.get(field)
    return value if isinstance(value, str) else ""


def validate_pattern(operator: str, pattern: str) -> bool:
    """Prüft, ob ein Muster für den Operator gültig ist."""
    if not pattern:
        return False
    if operator == "regex":
        try:
            re.compile(pattern)
        except re.error:
            return False
    return True


def rule_matches(rule: dict[str, Any], event: dict[str, Any]) -> bool:
    """Trifft die Regel auf den Termin zu?"""
    pattern = rule.get("pattern") or ""
    if not pattern:
        return False
    operator = rule.get("operator", "contains")
    case_sensitive = bool(rule.get("case_sensitive", False))
    text = _field_text(event, rule.get("field", "summary"))

    if operator == "regex":
        flags = 0 if case_sensitive else re.IGNORECASE
        try:
            return re.search(pattern, text, flags) is not None
        except re.error:
            return False

    if not case_sensitive:
        text = text.casefold()
        pattern = pattern.casefold()

    if operator == "equals":
        return text == pattern
    if operator == "starts_with":
        return text.startswith(pattern)
    return pattern in text  # contains


def assign_persons(
    event: dict[str, Any],
    rules: Iterable[dict[str, Any]],
    valid_person_ids: set[str],
    fallback: str = "unassigned",
    multi: bool = True,
) -> list[str]:
    """Liefert die Personen-IDs für einen Termin.

    multi=True: Vereinigung aller passenden Regeln.
    multi=False: nur die erste passende Regel (Reihenfolge = Priorität).
    Passt keine Regel, greift ``fallback`` (Personen-ID oder "unassigned").
    """
    result: list[str] = []
    for rule in rules:
        if not rule_matches(rule, event):
            continue
        for pid in rule.get("persons", []):
            if pid in valid_person_ids and pid not in result:
                result.append(pid)
        if result and not multi:
            return result
    if result:
        return result
    if fallback in valid_person_ids:
        return [fallback]
    return []
