"""Config- und Options-Flow: Personen, Kalender, Regeln, Verhalten."""

from __future__ import annotations

import copy
import uuid
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import callback
from homeassistant.helpers import selector
from homeassistant.util import slugify

from .const import (
    CONF_CALENDARS,
    CONF_FALLBACK,
    CONF_MULTI,
    CONF_PERSONS,
    CONF_RULES,
    DEFAULT_COLORS,
    DOMAIN,
    FALLBACK_UNASSIGNED,
    FIELDS,
    OPERATORS,
)
from .matching import validate_pattern


def _hex_to_rgb(value: str) -> list[int]:
    value = value.lstrip("#")
    if len(value) == 3:
        value = "".join(c * 2 for c in value)
    try:
        return [int(value[i : i + 2], 16) for i in (0, 2, 4)]
    except ValueError:
        return [107, 114, 128]


def _rgb_to_hex(rgb: list[int]) -> str:
    r, g, b = (max(0, min(255, int(c))) for c in rgb)
    return f"#{r:02X}{g:02X}{b:02X}"


def _calendar_selector() -> selector.EntitySelector:
    return selector.EntitySelector(
        selector.EntitySelectorConfig(domain="calendar", multiple=True)
    )


class FamilienplanerConfigFlow(ConfigFlow, domain=DOMAIN):
    """Einrichtung: nur die Kalender werden abgefragt, der Rest folgt in den Optionen."""

    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if self._async_current_entries():
            return self.async_abort(reason="single_instance_allowed")

        if user_input is not None:
            return self.async_create_entry(
                title="Familienplaner",
                data={},
                options={
                    CONF_CALENDARS: user_input.get(CONF_CALENDARS, []),
                    CONF_PERSONS: [],
                    CONF_RULES: [],
                    CONF_FALLBACK: FALLBACK_UNASSIGNED,
                    CONF_MULTI: True,
                },
            )

        schema = vol.Schema(
            {vol.Optional(CONF_CALENDARS, default=[]): _calendar_selector()}
        )
        return self.async_show_form(step_id="user", data_schema=schema)

    @staticmethod
    @callback
    def async_get_options_flow(config_entry) -> OptionsFlow:
        return FamilienplanerOptionsFlow()


class FamilienplanerOptionsFlow(OptionsFlow):
    """Menügeführte Verwaltung. Jede Änderung wird sofort gespeichert."""

    def __init__(self) -> None:
        self._edit_person_id: str | None = None

    # --- Helfer -------------------------------------------------------------

    def _opts(self) -> dict[str, Any]:
        opts = copy.deepcopy(dict(self.config_entry.options))
        opts.setdefault(CONF_PERSONS, [])
        opts.setdefault(CONF_CALENDARS, [])
        opts.setdefault(CONF_RULES, [])
        opts.setdefault(CONF_FALLBACK, FALLBACK_UNASSIGNED)
        opts.setdefault(CONF_MULTI, True)
        return opts

    def _commit(self, opts: dict[str, Any]) -> None:
        self.hass.config_entries.async_update_entry(self.config_entry, options=opts)

    def _de(self) -> bool:
        return str(self.hass.config.language).startswith("de")

    def _person_names(self, opts: dict[str, Any]) -> dict[str, str]:
        return {p["id"]: p["name"] for p in opts[CONF_PERSONS]}

    def _person_options(self, opts: dict[str, Any]) -> list[dict[str, str]]:
        return [{"value": p["id"], "label": p["name"]} for p in opts[CONF_PERSONS]]

    def _describe_rule(self, rule: dict[str, Any], names: dict[str, str]) -> str:
        field_labels = {
            "summary": "Betreff" if self._de() else "Title",
            "location": "Ort" if self._de() else "Location",
            "description": "Beschreibung" if self._de() else "Description",
            "calendar": "Kalender" if self._de() else "Calendar",
        }
        op_labels = {
            "contains": "enthält" if self._de() else "contains",
            "equals": "ist" if self._de() else "equals",
            "starts_with": "beginnt mit" if self._de() else "starts with",
            "regex": "Regex" if self._de() else "regex",
        }
        who = ", ".join(names.get(pid, "?") for pid in rule.get("persons", []))
        return (
            f"{field_labels.get(rule['field'], rule['field'])} "
            f"{op_labels.get(rule['operator'], rule['operator'])} "
            f"„{rule['pattern']}“ → {who}"
        )

    def _single_select(self, options: list[dict[str, str]]) -> selector.SelectSelector:
        return selector.SelectSelector(
            selector.SelectSelectorConfig(
                options=options, mode=selector.SelectSelectorMode.DROPDOWN
            )
        )

    # --- Hauptmenü ------------------------------------------------------------

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return self.async_show_menu(
            step_id="init",
            menu_options=["persons", "calendars", "rules", "settings", "finish"],
        )

    async def async_step_finish(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return self.async_create_entry(title="", data=self._opts())

    # --- Personen -------------------------------------------------------------

    async def async_step_persons(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        opts = self._opts()
        names = ", ".join(p["name"] for p in opts[CONF_PERSONS]) or "–"
        return self.async_show_menu(
            step_id="persons",
            menu_options=["add_person", "edit_person", "delete_person", "init"],
            description_placeholders={"persons": names},
        )

    async def async_step_add_person(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        opts = self._opts()
        errors: dict[str, str] = {}

        if user_input is not None:
            name = user_input["name"].strip()
            if not name:
                errors["name"] = "name_required"
            elif any(p["name"].casefold() == name.casefold() for p in opts[CONF_PERSONS]):
                errors["name"] = "name_exists"
            else:
                existing = {p["id"] for p in opts[CONF_PERSONS]}
                base = slugify(name) or "person"
                pid, n = base, 2
                while pid in existing:
                    pid, n = f"{base}_{n}", n + 1
                opts[CONF_PERSONS].append(
                    {"id": pid, "name": name, "color": _rgb_to_hex(user_input["color"])}
                )
                self._commit(opts)
                return await self.async_step_persons()

        default_color = DEFAULT_COLORS[len(opts[CONF_PERSONS]) % len(DEFAULT_COLORS)]
        schema = vol.Schema(
            {
                vol.Required("name"): selector.TextSelector(),
                vol.Required("color", default=_hex_to_rgb(default_color)): selector.ColorRGBSelector(),
            }
        )
        if user_input is not None:
            schema = self.add_suggested_values_to_schema(schema, user_input)
        return self.async_show_form(step_id="add_person", data_schema=schema, errors=errors)

    async def async_step_edit_person(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        opts = self._opts()
        if not opts[CONF_PERSONS]:
            return await self.async_step_persons()
        if user_input is not None:
            self._edit_person_id = user_input["person"]
            return await self.async_step_edit_person_form()
        schema = vol.Schema(
            {vol.Required("person"): self._single_select(self._person_options(opts))}
        )
        return self.async_show_form(step_id="edit_person", data_schema=schema)

    async def async_step_edit_person_form(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        opts = self._opts()
        person = next((p for p in opts[CONF_PERSONS] if p["id"] == self._edit_person_id), None)
        if person is None:
            return await self.async_step_persons()
        errors: dict[str, str] = {}

        if user_input is not None:
            name = user_input["name"].strip()
            if not name:
                errors["name"] = "name_required"
            elif any(
                p["id"] != person["id"] and p["name"].casefold() == name.casefold()
                for p in opts[CONF_PERSONS]
            ):
                errors["name"] = "name_exists"
            else:
                person["name"] = name
                person["color"] = _rgb_to_hex(user_input["color"])
                self._commit(opts)
                return await self.async_step_persons()

        schema = vol.Schema(
            {
                vol.Required("name", default=person["name"]): selector.TextSelector(),
                vol.Required("color", default=_hex_to_rgb(person["color"])): selector.ColorRGBSelector(),
            }
        )
        return self.async_show_form(step_id="edit_person_form", data_schema=schema, errors=errors)

    async def async_step_delete_person(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        opts = self._opts()
        if not opts[CONF_PERSONS]:
            return await self.async_step_persons()
        if user_input is not None:
            pid = user_input["person"]
            opts[CONF_PERSONS] = [p for p in opts[CONF_PERSONS] if p["id"] != pid]
            for rule in opts[CONF_RULES]:
                rule["persons"] = [x for x in rule.get("persons", []) if x != pid]
            opts[CONF_RULES] = [r for r in opts[CONF_RULES] if r["persons"]]
            if opts[CONF_FALLBACK] == pid:
                opts[CONF_FALLBACK] = FALLBACK_UNASSIGNED
            self._commit(opts)
            return await self.async_step_persons()
        schema = vol.Schema(
            {vol.Required("person"): self._single_select(self._person_options(opts))}
        )
        return self.async_show_form(step_id="delete_person", data_schema=schema)

    # --- Kalender -------------------------------------------------------------

    async def async_step_calendars(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        opts = self._opts()
        if user_input is not None:
            opts[CONF_CALENDARS] = user_input.get(CONF_CALENDARS, [])
            self._commit(opts)
            return await self.async_step_init()
        schema = vol.Schema(
            {vol.Optional(CONF_CALENDARS, default=opts[CONF_CALENDARS]): _calendar_selector()}
        )
        return self.async_show_form(step_id="calendars", data_schema=schema)

    # --- Regeln ---------------------------------------------------------------

    async def async_step_rules(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        opts = self._opts()
        names = self._person_names(opts)
        overview = "\n".join(
            f"{i}. {self._describe_rule(r, names)}" for i, r in enumerate(opts[CONF_RULES], 1)
        ) or "–"
        return self.async_show_menu(
            step_id="rules",
            menu_options=["add_rule", "delete_rule", "move_rule", "init"],
            description_placeholders={"rules": overview},
        )

    async def async_step_add_rule(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        opts = self._opts()
        if not opts[CONF_PERSONS]:
            return await self.async_step_persons()
        errors: dict[str, str] = {}

        if user_input is not None:
            pattern = user_input["pattern"].strip()
            if not validate_pattern(user_input["operator"], pattern):
                errors["pattern"] = "invalid_pattern"
            elif not user_input["persons"]:
                errors["persons"] = "persons_required"
            else:
                opts[CONF_RULES].append(
                    {
                        "id": uuid.uuid4().hex[:8],
                        "field": user_input["field"],
                        "operator": user_input["operator"],
                        "pattern": pattern,
                        "persons": user_input["persons"],
                        "case_sensitive": user_input.get("case_sensitive", False),
                    }
                )
                self._commit(opts)
                return await self.async_step_rules()

        schema = vol.Schema(
            {
                vol.Required("field", default="summary"): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=FIELDS,
                        translation_key="rule_field",
                        mode=selector.SelectSelectorMode.DROPDOWN,
                    )
                ),
                vol.Required("operator", default="contains"): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=OPERATORS,
                        translation_key="rule_operator",
                        mode=selector.SelectSelectorMode.DROPDOWN,
                    )
                ),
                vol.Required("pattern"): selector.TextSelector(),
                vol.Required("persons"): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=self._person_options(opts),
                        multiple=True,
                        mode=selector.SelectSelectorMode.LIST,
                    )
                ),
                vol.Optional("case_sensitive", default=False): selector.BooleanSelector(),
            }
        )
        if user_input is not None:
            schema = self.add_suggested_values_to_schema(schema, user_input)
        return self.async_show_form(step_id="add_rule", data_schema=schema, errors=errors)

    def _rule_select_schema(self, opts: dict[str, Any]) -> vol.Schema:
        names = self._person_names(opts)
        options = [
            {"value": r["id"], "label": f"{i}. {self._describe_rule(r, names)}"}
            for i, r in enumerate(opts[CONF_RULES], 1)
        ]
        return vol.Schema({vol.Required("rule"): self._single_select(options)})

    async def async_step_delete_rule(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        opts = self._opts()
        if not opts[CONF_RULES]:
            return await self.async_step_rules()
        if user_input is not None:
            opts[CONF_RULES] = [r for r in opts[CONF_RULES] if r["id"] != user_input["rule"]]
            self._commit(opts)
            return await self.async_step_rules()
        return self.async_show_form(step_id="delete_rule", data_schema=self._rule_select_schema(opts))

    async def async_step_move_rule(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        opts = self._opts()
        if len(opts[CONF_RULES]) < 2:
            return await self.async_step_rules()
        if user_input is not None:
            rules = opts[CONF_RULES]
            idx = next((i for i, r in enumerate(rules) if r["id"] == user_input["rule"]), None)
            if idx is not None:
                rules.insert(0, rules.pop(idx))
                self._commit(opts)
            return await self.async_step_rules()
        return self.async_show_form(step_id="move_rule", data_schema=self._rule_select_schema(opts))

    # --- Verhalten ------------------------------------------------------------

    async def async_step_settings(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        opts = self._opts()
        if user_input is not None:
            opts[CONF_FALLBACK] = user_input[CONF_FALLBACK]
            opts[CONF_MULTI] = user_input[CONF_MULTI]
            self._commit(opts)
            return await self.async_step_init()

        unassigned_label = "Nicht zugeordnet anzeigen" if self._de() else "Show as unassigned"
        fallback_options = [{"value": FALLBACK_UNASSIGNED, "label": unassigned_label}] + [
            {"value": p["id"], "label": p["name"]} for p in opts[CONF_PERSONS]
        ]
        current = opts[CONF_FALLBACK]
        if current not in {o["value"] for o in fallback_options}:
            current = FALLBACK_UNASSIGNED
        schema = vol.Schema(
            {
                vol.Required(CONF_FALLBACK, default=current): self._single_select(fallback_options),
                vol.Required(CONF_MULTI, default=opts[CONF_MULTI]): selector.BooleanSelector(),
            }
        )
        return self.async_show_form(step_id="settings", data_schema=schema)
