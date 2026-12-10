"""Climate entity for DITRA-HEAT thermostats."""

from __future__ import annotations

import logging
from typing import Any

from homeassistant.components.climate import (
    ClimateEntity,
    ClimateEntityFeature,
    HVACAction,
    HVACMode,
)
from homeassistant.const import ATTR_TEMPERATURE, PRECISION_HALVES, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .api import DitraHeatError
from .const import DOMAIN
from .coordinator import DitraHeatConfigEntry, DitraHeatCoordinator

_LOGGER = logging.getLogger(__name__)


def _c(raw: Any) -> float | None:
    """API reports hundredths of a degree C. Round to 0.5 C like py-schluter."""
    if raw is None:
        return None
    return round((float(raw) / 100) * 2) / 2


async def async_setup_entry(
    hass: HomeAssistant,
    entry: DitraHeatConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add one climate entity per thermostat."""
    coordinator = entry.runtime_data
    async_add_entities(
        DitraHeatThermostat(coordinator, serial) for serial in coordinator.data
    )


class DitraHeatThermostat(CoordinatorEntity[DitraHeatCoordinator], ClimateEntity):
    """A DITRA-HEAT-E-WiFi floor thermostat."""

    _attr_has_entity_name = True
    _attr_name = None
    _attr_hvac_mode = HVACMode.HEAT
    _attr_hvac_modes = [HVACMode.HEAT]
    _attr_supported_features = ClimateEntityFeature.TARGET_TEMPERATURE
    _attr_native_temperature_unit = UnitOfTemperature.CELSIUS
    _attr_precision = PRECISION_HALVES
    _attr_target_temperature_step = 0.5

    def __init__(self, coordinator: DitraHeatCoordinator, serial: str) -> None:
        super().__init__(coordinator)
        self._serial = serial
        self._attr_unique_id = serial
        record = coordinator.data[serial]
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, serial)},
            name=record.get("Room") or f"DITRA-HEAT {serial}",
            manufacturer="Schluter",
            model="DITRA-HEAT-E-WiFi",
            serial_number=serial,
            sw_version=str(record.get("SWVersion") or ""),
        )

    @property
    def _record(self) -> dict[str, Any] | None:
        return (self.coordinator.data or {}).get(self._serial)

    @property
    def available(self) -> bool:
        rec = self._record
        return super().available and rec is not None and rec.get("Online", True) is not False

    @property
    def native_current_temperature(self) -> float | None:
        return _c(self._record.get("Temperature")) if self._record else None

    @property
    def native_target_temperature(self) -> float | None:
        return _c(self._record.get("SetPointTemp")) if self._record else None

    @property
    def min_temp(self) -> float:
        val = _c(self._record.get("MinTemp")) if self._record else None
        return val if val is not None else 5.0

    @property
    def max_temp(self) -> float:
        val = _c(self._record.get("MaxTemp")) if self._record else None
        return val if val is not None else 40.0

    @property
    def hvac_action(self) -> HVACAction | None:
        if not self._record:
            return None
        return HVACAction.HEATING if self._record.get("Heating") else HVACAction.IDLE

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        rec = self._record or {}
        return {
            "load_measured_watt": rec.get("LoadMeasuredWatt"),
            "kwh_charge": rec.get("KwhCharge"),
            "manual_temperature": _c(rec.get("ManualTemperature")),
            "regulation_mode": rec.get("RegulationMode"),
            "online": rec.get("Online"),
        }

    async def async_set_hvac_mode(self, hvac_mode: HVACMode) -> None:
        """Heat is the only mode."""

    async def async_set_temperature(self, **kwargs: Any) -> None:
        temp = kwargs.get(ATTR_TEMPERATURE)
        if temp is None:
            return
        try:
            ok = await self.coordinator.api.async_set_temperature(self._serial, temp)
        except DitraHeatError as err:
            raise HomeAssistantError(f"Could not set floor temperature: {err}") from err
        if not ok:
            raise HomeAssistantError("Schluter cloud did not accept the new temperature")
        await self.coordinator.async_request_refresh()
