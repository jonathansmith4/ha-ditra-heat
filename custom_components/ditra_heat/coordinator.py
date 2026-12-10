"""Polling coordinator for DITRA-HEAT."""

from __future__ import annotations

import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import DitraHeatApi, DitraHeatAuthError, DitraHeatConnectionError
from .const import DOMAIN, MAX_CONSECUTIVE_FAILURES, SCAN_INTERVAL

_LOGGER = logging.getLogger(__name__)

type DitraHeatConfigEntry = ConfigEntry[DitraHeatCoordinator]


class DitraHeatCoordinator(DataUpdateCoordinator[dict[str, dict[str, Any]]]):
    """Fetch all thermostats once per minute."""

    def __init__(
        self, hass: HomeAssistant, entry: DitraHeatConfigEntry, api: DitraHeatApi
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=SCAN_INTERVAL,
        )
        self.api = api
        self._failures = 0
        self._missing: dict[str, int] = {}

    async def _async_update_data(self) -> dict[str, dict[str, Any]]:
        try:
            data = await self.api.async_get_thermostats()
        except DitraHeatAuthError as err:
            # Password changed or account locked: raise a Repairs re-auth prompt.
            raise ConfigEntryAuthFailed(str(err)) from err
        except DitraHeatConnectionError as err:
            self._failures += 1
            if self.data is not None and self._failures < MAX_CONSECUTIVE_FAILURES:
                _LOGGER.warning(
                    "Schluter poll failed (%s of %s before unavailable): %s",
                    self._failures,
                    MAX_CONSECUTIVE_FAILURES,
                    err,
                )
                return self.data
            raise UpdateFailed(f"Schluter cloud error: {err}") from err

        self._failures = 0
        return self._merge_missing(data)

    def _merge_missing(
        self, data: dict[str, dict[str, Any]]
    ) -> dict[str, dict[str, Any]]:
        """Keep a thermostat that drops out of one response.

        The cloud sometimes leaves a thermostat out of a single poll. Keep its
        last record until it is missing MAX_CONSECUTIVE_FAILURES polls in a row.
        """
        for serial in data:
            self._missing.pop(serial, None)
        for serial, record in (self.data or {}).items():
            if serial in data:
                continue
            count = self._missing.get(serial, 0) + 1
            self._missing[serial] = count
            if count < MAX_CONSECUTIVE_FAILURES:
                _LOGGER.warning(
                    "Thermostat %s missing from Schluter response (%s of %s before unavailable)",
                    serial, count, MAX_CONSECUTIVE_FAILURES,
                )
                data[serial] = record
        return data
