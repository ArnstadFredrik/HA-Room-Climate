"""Room Climate: profilbasert temperaturstyring per rom.

Globale sensorer (hjemme/borte + søvn) lagres i egen Store og kan overstyres
per rom. Eget Lovelace-dashboard genereres/oppdateres automatisk.
"""

from __future__ import annotations

import logging

from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import (
    DeviceEntry,
    async_get as async_get_device_registry,
)
from homeassistant.helpers.entity_registry import (
    EVENT_ENTITY_REGISTRY_UPDATED,
    async_get as async_get_entity_registry,
)
from homeassistant.helpers.storage import Store

from . import dashboard as room_dashboard
from .const import (
    DOMAIN,
    GLOBAL_STORAGE_KEY,
    GLOBAL_STORAGE_VERSION,
    OVERRIDE_ENTITY_ID,
    OVERRIDE_UNIQUE_ID,
)
from .coordinator import RoomClimateCoordinator

_LOGGER = logging.getLogger(__name__)

PLATFORMS: list[Platform] = [Platform.SWITCH, Platform.NUMBER, Platform.SENSOR, Platform.BUTTON]


async def async_remove_config_entry_device(
    hass: HomeAssistant, config_entry: ConfigEntry, device_entry: DeviceEntry
) -> bool:
    """Tillat fjerning av devices fra integrasjonssiden (UI «Slett»)."""
    return True


async def _async_load_global(hass: HomeAssistant) -> dict:
    store = Store(hass, GLOBAL_STORAGE_VERSION, GLOBAL_STORAGE_KEY)
    data = await store.async_load() or {}
    hass.data.setdefault(DOMAIN, {})["global"] = data
    return data


async def _async_save_global(hass: HomeAssistant, data: dict) -> None:
    store = Store(hass, GLOBAL_STORAGE_VERSION, GLOBAL_STORAGE_KEY)
    await store.async_save(data)
    hass.data.setdefault(DOMAIN, {})["global"] = data


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    hass.data.setdefault(DOMAIN, {})
    if "global" not in hass.data[DOMAIN]:
        await _async_load_global(hass)
    # Én device per rom-entry (HA 2026-modellen kobler device til én entry).
    # Rommets fremtidige entiteter (profilsetpunkter osv.) knyttes hit.
    async_get_device_registry(hass).async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={(DOMAIN, f"room_{entry.entry_id}")},
        name=entry.title,
        manufacturer="room_climate",
        model="Room Climate-rom",
    )
    coordinator = RoomClimateCoordinator(hass, entry)
    await coordinator.async_setup()
    hass.data[DOMAIN][entry.entry_id] = coordinator
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    coordinator.sync_profile_visibility()
    await room_dashboard.async_update_dashboard(hass)

    @callback
    def _async_switch_removed(event) -> None:
        """Gjenskap bryteren hvis entry-en som hostet den ble slettet."""
        if event.data.get("action") != "remove":
            return
        if event.data.get("entity_id") != OVERRIDE_ENTITY_ID:
            return
        if async_get_entity_registry(hass).async_get_entity_id(
            "switch", DOMAIN, OVERRIDE_UNIQUE_ID
        ):
            return  # flyttet eller deaktivert — ingen domino-reload
        # Bryteren er borte for godt: la en gjenværende entry ta over hostingen
        hass.data[DOMAIN]["override_switch_added"] = False
        for other in hass.config_entries.async_entries(DOMAIN):
            if other.state is ConfigEntryState.LOADED:
                hass.async_create_task(hass.config_entries.async_reload(other.entry_id))
                return

    entry.async_on_unload(
        hass.bus.async_listen(EVENT_ENTITY_REGISTRY_UPDATED, _async_switch_removed)
    )
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        coordinator = hass.data.pop(entry.entry_id, None)
        if coordinator is not None:
            await coordinator.async_shutdown()
        await room_dashboard.async_update_dashboard(hass)
    return unload_ok


async def _async_update_listener(hass: HomeAssistant, entry: ConfigEntry) -> None:
    coordinator = hass.data[DOMAIN].get(entry.entry_id)
    if coordinator is not None:
        # Sensorvalg kan ha endret seg — registrer trackere på nytt slik at
        # nye/andre presence- og søvn-entiteter faktisk overvåkes.
        await coordinator.async_reconfigure()
        coordinator.sync_profile_visibility()
    await room_dashboard.async_update_dashboard(hass)
