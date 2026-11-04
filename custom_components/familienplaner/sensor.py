"""Sensoren je Person: Termine heute und nächster Termin."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import dt as dt_util

from .const import CONF_PERSONS, DOMAIN
from .coordinator import FamilienplanerCoordinator
from .engine import overlaps_day, to_public


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator: FamilienplanerCoordinator = hass.data[DOMAIN][entry.entry_id]
    entities: list[_Base] = []
    for person in entry.options.get(CONF_PERSONS, []):
        entities.append(PersonTodaySensor(coordinator, entry, person))
        entities.append(PersonNextSensor(coordinator, entry, person))
    entities.append(UnassignedSensor(coordinator, entry))
    async_add_entities(entities)

    # Sensoren gelöschter Personen entfernen
    registry = er.async_get(hass)
    valid = {e.unique_id for e in entities}
    for reg_entry in er.async_entries_for_config_entry(registry, entry.entry_id):
        if reg_entry.unique_id not in valid:
            registry.async_remove(reg_entry.entity_id)


class _Base(CoordinatorEntity[FamilienplanerCoordinator], SensorEntity):
    _attr_has_entity_name = True

    def __init__(self, coordinator: FamilienplanerCoordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator)
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name="Familienplaner",
            entry_type=DeviceEntryType.SERVICE,
        )

    def _events(self) -> list[dict[str, Any]]:
        return self.coordinator.data or []


class _PersonBase(_Base):
    def __init__(
        self, coordinator: FamilienplanerCoordinator, entry: ConfigEntry, person: dict[str, Any]
    ) -> None:
        super().__init__(coordinator, entry)
        self._person_id = person["id"]
        self._attr_translation_placeholders = {"person": person["name"]}

    def _person_events(self) -> list[dict[str, Any]]:
        return [e for e in self._events() if self._person_id in e["persons"]]


class PersonTodaySensor(_PersonBase):
    _attr_translation_key = "today"
    _attr_icon = "mdi:calendar-today"

    def __init__(self, coordinator, entry, person) -> None:
        super().__init__(coordinator, entry, person)
        self._attr_unique_id = f"{entry.entry_id}_{person['id']}_today"

    def _today(self) -> list[dict[str, Any]]:
        day_start = dt_util.start_of_local_day()
        return [e for e in self._person_events() if overlaps_day(e, day_start)]

    @property
    def native_value(self) -> int:
        return len(self._today())

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {"events": [to_public(e) for e in self._today()]}


class PersonNextSensor(_PersonBase):
    _attr_translation_key = "next"
    _attr_icon = "mdi:calendar-clock"
    _attr_device_class = SensorDeviceClass.TIMESTAMP

    def __init__(self, coordinator, entry, person) -> None:
        super().__init__(coordinator, entry, person)
        self._attr_unique_id = f"{entry.entry_id}_{person['id']}_next"

    def _next(self) -> dict[str, Any] | None:
        now = dt_util.now()
        upcoming = [e for e in self._person_events() if e["start_dt"] >= now]
        return min(upcoming, key=lambda e: e["start_dt"], default=None)

    @property
    def native_value(self) -> datetime | None:
        event = self._next()
        return event["start_dt"] if event else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        event = self._next()
        if not event:
            return {}
        return {
            "summary": event["summary"],
            "location": event["location"],
            "all_day": event["all_day"],
            "end": event["end_dt"].isoformat(),
        }


class UnassignedSensor(_Base):
    _attr_translation_key = "unassigned"
    _attr_icon = "mdi:calendar-question"

    def __init__(self, coordinator, entry) -> None:
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{entry.entry_id}_unassigned"

    def _unassigned(self) -> list[dict[str, Any]]:
        now = dt_util.now()
        return [e for e in self._events() if not e["persons"] and e["end_dt"] > now]

    @property
    def native_value(self) -> int:
        return len(self._unassigned())

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {"events": [to_public(e) for e in self._unassigned()]}
