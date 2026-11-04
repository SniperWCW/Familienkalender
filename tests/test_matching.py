"""Tests für die Regel-Engine (ohne Home Assistant)."""

import importlib.util
from pathlib import Path

import pytest

_PATH = (
    Path(__file__).parent.parent / "custom_components" / "familienplaner" / "matching.py"
)
_spec = importlib.util.spec_from_file_location("fp_matching", _PATH)
matching = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(matching)

PERSONS = {"papa", "mama", "kind", "familie"}


def ev(summary="", location="", description="", calendar="calendar.familie"):
    return {
        "summary": summary,
        "location": location,
        "description": description,
        "calendar": calendar,
    }


def rule(field, operator, pattern, persons, **kw):
    return {"field": field, "operator": operator, "pattern": pattern, "persons": persons, **kw}


def test_contains_is_case_insensitive_by_default():
    r = rule("summary", "contains", "kita", ["kind"])
    assert matching.rule_matches(r, ev("Elternabend KITA"))
    assert not matching.rule_matches(r, ev("Schule"))


def test_case_sensitive():
    r = rule("summary", "contains", "Kita", ["kind"], case_sensitive=True)
    assert matching.rule_matches(r, ev("Kita Fest"))
    assert not matching.rule_matches(r, ev("kita fest"))


def test_equals_and_starts_with():
    assert matching.rule_matches(rule("summary", "equals", "Zahnarzt", ["mama"]), ev("zahnarzt"))
    assert not matching.rule_matches(rule("summary", "equals", "Zahnarzt", ["mama"]), ev("Zahnarzt Termin"))
    assert matching.rule_matches(rule("summary", "starts_with", "Celonis", ["papa"]), ev("Celonis Workshop"))
    assert not matching.rule_matches(rule("summary", "starts_with", "Celonis", ["papa"]), ev("Mein Celonis"))


def test_regex_and_invalid_regex():
    assert matching.rule_matches(rule("summary", "regex", r"^(Kita|Schule)\b", ["kind"]), ev("Schule Ausflug"))
    assert not matching.rule_matches(rule("summary", "regex", "(", ["kind"]), ev("(irgendwas"))
    assert not matching.validate_pattern("regex", "(")
    assert matching.validate_pattern("regex", "a+")
    assert not matching.validate_pattern("contains", "")


def test_other_fields():
    assert matching.rule_matches(rule("location", "contains", "Turnhalle", ["kind"]), ev("Turnen", location="Turnhalle Nord"))
    assert matching.rule_matches(rule("description", "contains", "#familie", ["familie"]), ev("Egal", description="Bitte #Familie"))
    assert matching.rule_matches(rule("calendar", "equals", "calendar.kita", ["kind"]), ev("X", calendar="calendar.kita"))


def test_unknown_field_and_empty_pattern_never_match():
    assert not matching.rule_matches(rule("unknown", "contains", "x", ["kind"]), ev("x"))
    assert not matching.rule_matches(rule("summary", "contains", "", ["kind"]), ev("x"))


def test_multi_unions_all_matching_rules():
    rules = [
        rule("summary", "contains", "Kita", ["kind"]),
        rule("summary", "contains", "abholen", ["papa"]),
    ]
    assert matching.assign_persons(ev("Kita abholen"), rules, PERSONS) == ["kind", "papa"]


def test_single_mode_first_match_wins():
    rules = [
        rule("summary", "contains", "Kita", ["kind"]),
        rule("summary", "contains", "abholen", ["papa"]),
    ]
    assert matching.assign_persons(ev("Kita abholen"), rules, PERSONS, multi=False) == ["kind"]


def test_unknown_persons_are_ignored():
    rules = [rule("summary", "contains", "x", ["geloescht", "mama"])]
    assert matching.assign_persons(ev("x"), rules, PERSONS) == ["mama"]
    assert matching.assign_persons(ev("x"), [rule("summary", "contains", "x", ["geloescht"])], PERSONS) == []


def test_no_duplicates():
    rules = [
        rule("summary", "contains", "a", ["papa"]),
        rule("summary", "contains", "b", ["papa", "mama"]),
    ]
    assert matching.assign_persons(ev("ab"), rules, PERSONS) == ["papa", "mama"]


@pytest.mark.parametrize(
    "fallback,expected",
    [("unassigned", []), ("familie", ["familie"]), ("geloescht", [])],
)
def test_fallback(fallback, expected):
    assert matching.assign_persons(ev("Unbekannt"), [], PERSONS, fallback=fallback) == expected
