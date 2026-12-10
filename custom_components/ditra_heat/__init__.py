"""Schluter DITRA-HEAT-E-WiFi integration with automatic re-login."""

from __future__ import annotations

from homeassistant.const import CONF_PASSWORD, CONF_USERNAME, Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryNotReady
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import DitraHeatApi, DitraHeatAuthError, DitraHeatConnectionError
from .coordinator import DitraHeatConfigEntry, DitraHeatCoordinator

PLATFORMS = [Platform.CLIMATE]


async def async_setup_entry(hass: HomeAssistant, entry: DitraHeatConfigEntry) -> bool:
    """Set up from a config entry."""
    api = DitraHeatApi(
        async_get_clientsession(hass),
        entry.data[CONF_USERNAME],
        entry.data[CONF_PASSWORD],
    )
    try:
        await api.async_login()
    except DitraHeatAuthError as err:
        raise ConfigEntryAuthFailed(str(err)) from err
    except DitraHeatConnectionError as err:
        # HA retries setup with backoff, so a cloud outage at boot self-heals.
        raise ConfigEntryNotReady(str(err)) from err

    coordinator = DitraHeatCoordinator(hass, entry, api)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: DitraHeatConfigEntry) -> bool:
    """Unload a config entry."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
