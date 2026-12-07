"""Knapp per rom: nullstill en aktiv pause.

Pausen settes automatisk etter manuell temperatur-endring og løper ut
etter pause-varigheten. Knappen gjør det mulig å gjenopprette den aktive
profilen umiddelbart, uten å vente ut pausen.
"""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .coordinator import RoomClimateCoordinator


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator: RoomClimateCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([ResetPauseButton(coordinator, entry)])


class ResetPauseButton(ButtonEntity):
    """Nullstill pause: gjenopprett den aktive profilen med en gang."""

    _attr_has_entity_name = True
    _attr_translation_key = "reset_pause"
    _attr_should_poll = False
    _attr_icon = "mdi:timer-refresh-outline"

    def __init__(self, coordinator: RoomClimateCoordinator, entry: ConfigEntry) -> None:
        self._coordinator = coordinator
        self._entry = entry
        self._attr_unique_id = f"{DOMAIN}_{entry.entry_id}_reset_pause"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, f"room_{entry.entry_id}")}
        )

    async def async_press(self) -> None:
        self._coordinator.cancel_pause()
