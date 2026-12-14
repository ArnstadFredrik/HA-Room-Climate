"""Status-sensor per rom: viser hva som styrer akkurat nå.

State er en av: hjemme / borte / dag / natt / pause / override.
Pause og override vises også i attributtene (pause_til, profil, setpunkt).
"""

from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util import dt as dt_util

from .const import DOMAIN
from .coordinator import RoomClimateCoordinator

STATE_ICONS = {
    "hjemme": "mdi:home-thermometer",
    "borte": "mdi:exit-run",
    "dag": "mdi:weather-sunny",
    "natt": "mdi:weather-night",
    "pause": "mdi:timer-pause",
    "override": "mdi:hand-back-right",
}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator: RoomClimateCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([RoomStatusSensor(coordinator, entry), PauseRemainingSensor(coordinator, entry)])


class RoomStatusSensor(SensorEntity):
    """Viser aktiv profil eller pause/override-status for rommet."""

    _attr_has_entity_name = True
    _attr_translation_key = "room_status"
    _attr_should_poll = False
    _attr_unique_id = None  # settes i __init__
    _attr_device_info = None  # settes i __init__

    def __init__(self, coordinator: RoomClimateCoordinator, entry: ConfigEntry) -> None:
        self._coordinator = coordinator
        self._entry = entry
        self._attr_unique_id = f"{DOMAIN}_{entry.entry_id}_status"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, f"room_{entry.entry_id}")}
        )

    async def async_added_to_hass(self) -> None:
        self._coordinator.register_status(self)
        self.async_write_ha_state()

    @property
    def native_value(self) -> str | None:
        return self._coordinator.status_state()

    @property
    def icon(self) -> str | None:
        return STATE_ICONS.get(self.native_value or "", "mdi:thermometer")

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        c = self._coordinator
        profile = c.active_profile
        temp = c.profile_temperature(profile) if profile else None
        return {
            "profil": profile,
            "setpunkt": temp,
            "hvac_modus": c.profile_hvac_mode(profile) if profile else None,
            "pause_active": c.pause_until is not None
            and dt_util.utcnow() < c.pause_until,
            "pause_til": c.pause_until.isoformat() if c.pause_until else None,
        }


class PauseRemainingSensor(SensorEntity):
    """Gjenværende pausetid for rommet, i hele minutter (0 = ingen pause)."""

    _attr_has_entity_name = True
    _attr_translation_key = "pause_remaining"
    _attr_should_poll = False
    _attr_native_unit_of_measurement = "min"
    _attr_icon = "mdi:timer-pause-outline"
    _attr_device_info = None  # settes i __init__

    def __init__(self, coordinator: RoomClimateCoordinator, entry: ConfigEntry) -> None:
        self._coordinator = coordinator
        self._entry = entry
        self._attr_unique_id = f"{DOMAIN}_{entry.entry_id}_pause_remaining"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, f"room_{entry.entry_id}")}
        )

    async def async_added_to_hass(self) -> None:
        self._coordinator.register_status(self)
        self.async_write_ha_state()

    @property
    def native_value(self) -> int:
        return self._coordinator.pause_remaining_minutes()

    @property
    def available(self) -> bool:
        return True
