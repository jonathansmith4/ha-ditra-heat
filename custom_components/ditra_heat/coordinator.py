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
        return data
