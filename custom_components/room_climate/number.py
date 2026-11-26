"""Number-entiteter for profilsetpunkter per rom.

Fire per rom (Hjemme/Borte/Dag/Natt), justerbare direkte fra dashboaret.
Verdiene gjenopprettes over omstarter (RestoreEntity) og seedes første gang
fra options-verdiene, med fornuftige defaults hvis options er tomme.
"""

from __future__ import annotations

from typing import Any

from homeassistant.components.number import (
    NumberDeviceClass,
    NumberEntity,
    NumberMode,
)
from homeassistant.components.number.entity import RestoreNumber
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import (
    CONF_OVERRIDE_DURATION,
    DEFAULT_OVERRIDE_DURATION,
    DOMAIN,
    PROFILES,
)
from .coordinator import RoomClimateCoordinator

PROFILE_ICONS = {
    "home": "mdi:home-thermometer",
    "away": "mdi:exit-run",
    "day": "mdi:weather-sunny",
    "night": "mdi:weather-night",
}
DEFAULT_TEMPS = {"home": 21.0, "away": 17.0, "day": 21.0, "night": 18.0}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator: RoomClimateCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        [*(ProfileTemperatureNumber(coordinator, entry, p) for p in PROFILES),
         PauseDurationNumber(coordinator, entry)]
    )


class ProfileTemperatureNumber(RestoreNumber):
    """Justerbart setpunkt for én profil på ett rom."""

    _attr_has_entity_name = True
    _attr_device_class = NumberDeviceClass.TEMPERATURE
    _attr_native_min_value = 5.0
    _attr_native_max_value = 30.0
    _attr_native_step = 0.5
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS
    _attr_mode = NumberMode.SLIDER
    _attr_should_poll = False

    def __init__(
        self, coordinator: RoomClimateCoordinator, entry: ConfigEntry, profile: str
    ) -> None:
        self._coordinator = coordinator
        self._entry = entry
        self._profile = profile
        self._attr_unique_id = f"{DOMAIN}_{entry.entry_id}_{profile}_temperature"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, f"room_{entry.entry_id}")}
        )
        self._attr_translation_key = f"profile_{profile}"
        self._attr_icon = PROFILE_ICONS[profile]

    async def async_added_to_hass(self) -> None:
        self._coordinator.register_number(self._profile, self)

        restored = await self.async_get_last_number_data()
        options: dict[str, Any] = {**self._entry.data, **self._entry.options}
        fallback = options.get(f"{self._profile}_temperature")
        if restored is not None and restored.native_value is not None:
            self._attr_native_value = restored.native_value
        elif fallback is not None:
            try:
                self._attr_native_value = float(fallback)
            except (TypeError, ValueError):
                self._attr_native_value = DEFAULT_TEMPS[self._profile]
        else:
            self._attr_native_value = DEFAULT_TEMPS[self._profile]

        self.async_write_ha_state()
        # Seedede/gjenopprettede verdier skal gjenspeiles umiddelbart
        self._coordinator.recalculate()

    async def async_set_native_value(self, value: float) -> None:
        self._attr_native_value = value
        self.async_write_ha_state()
        self._coordinator.recalculate()


class PauseDurationNumber(RestoreNumber):
    """Pause-varighet i minutter etter manuell endring, pr rom."""

    _attr_has_entity_name = True
    _attr_translation_key = "pause_duration"
    _attr_native_min_value = 0.0
    _attr_native_max_value = 1440.0
    _attr_native_step = 1.0
    _attr_native_unit_of_measurement = "min"
    _attr_mode = NumberMode.BOX
    _attr_should_poll = False
    _attr_icon = "mdi:timer"

    def __init__(self, coordinator: RoomClimateCoordinator, entry: ConfigEntry) -> None:
        self._coordinator = coordinator
        self._entry = entry
        self._attr_unique_id = f"{DOMAIN}_{entry.entry_id}_pause_duration"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, f"room_{entry.entry_id}")}
        )

    async def async_added_to_hass(self) -> None:
        self._coordinator.register_number("pause", self)
        restored = await self.async_get_last_number_data()
        if restored is not None and restored.native_value is not None:
            self._attr_native_value = restored.native_value
        else:
            self._attr_native_value = float(self._entry.options.get(
                CONF_OVERRIDE_DURATION, DEFAULT_OVERRIDE_DURATION
            ))
        self.async_write_ha_state()

    async def async_set_native_value(self, value: float) -> None:
        self._attr_native_value = value
        self.async_write_ha_state()
