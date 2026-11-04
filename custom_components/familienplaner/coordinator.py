"""Koordinator: holt regelmäßig die anstehenden Termine für die Sensoren."""

from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util import dt as dt_util

from .const import DOMAIN, SENSOR_DAYS_AHEAD, UPDATE_INTERVAL_MINUTES
from .engine import async_fetch_events

_LOGGER = logging.getLogger(__name__)


class FamilienplanerCoordinator(DataUpdateCoordinator[list[dict[str, Any]]]):
    """Lädt Termine von heute 00:00 bis in die nahe Zukunft."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        super().__init__(
            hass,
            logger=_LOGGER,
            name=DOMAIN,
            config_entry=entry,
            update_interval=timedelta(minutes=UPDATE_INTERVAL_MINUTES),
        )
        self.entry = entry

    @property
    def options(self) -> dict[str, Any]:
        return dict(self.entry.options)

    async def _async_update_data(self) -> list[dict[str, Any]]:
        start = dt_util.start_of_local_day()
        end = start + timedelta(days=SENSOR_DAYS_AHEAD)
        return await async_fetch_events(self.hass, self.options, start, end)
