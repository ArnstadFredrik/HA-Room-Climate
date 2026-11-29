"""Global override-bryter: PÅ = all automatisk styring er av."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchDeviceClass, SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.event import async_track_state_change_event

from .coordinator import RoomClimateCoordinator
from .const import DOMAIN, OVERRIDE_UNIQUE_ID


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Bryteren er global — opprett bare én gang per økt, uansett antall rom."""
    # Flagg i hass.data (per oppstart): hindrer duplikat når flere entries
    # forwarder samme plattform. Nullstilles i slette-lytteren i __init__
    # slik at en gjenværende entry tar over hostingen ved entry-sletting.
    hass.data.setdefault(DOMAIN, {})
    coordinator = hass.data[DOMAIN].get(entry.entry_id)
    if coordinator is None:
        # Defensive: coordinator er alltid satt opp før platform-forwarding.
        coordinator = RoomClimateCoordinator(hass, entry)
    if hass.data[DOMAIN].get("override_switch_added"):
        entities: list[SwitchEntity] = []
    else:
        hass.data[DOMAIN]["override_switch_added"] = True
        entities = [RoomClimateOverrideSwitch(entry)]
    # Per-rom override-bryter (M3) — én per entry
    entities.append(RoomOverrideSwitch(entry, coordinator))
    async_add_entities(entities)


class RoomClimateOverrideSwitch(SwitchEntity):
    """Global bryter som står all styring (alle rom) når den er PÅ."""

    _attr_unique_id = OVERRIDE_UNIQUE_ID
    _attr_translation_key = "global_override"
    _attr_should_poll = False
    _attr_device_class = SwitchDeviceClass.SWITCH
    _attr_icon = "mdi:hand-back-right"

    def __init__(self, entry: ConfigEntry) -> None:
        # Device-kopi per eier-entry (HA 2026 kobler device til ét entry og
        # slår ikke sammen identiske identifikatorer på tvers av entries).
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, f"global_override_{entry.entry_id}")},
            name="Room Climate Override",
            manufacturer="room_climate",
            model="Global styringsbryter",
        )
        self._is_on = False

    @property
    def is_on(self) -> bool:
        return self._is_on

    @callback
    def async_turn_on(self, **kwargs) -> None:
        self._is_on = True
        self.async_write_ha_state()

    @callback
    def async_turn_off(self, **kwargs) -> None:
        self._is_on = False
        self.async_write_ha_state()


class RoomOverrideSwitch(SwitchEntity):
    """Per-rom override: PÅ = ingen automatisk styring av dette rommet.

    PÅ-speiles også fra en valgfri ekstern entitet (options
    `room_override_external`) — bryteren viser aggregat-tilstanden;
    egne PÅ/AV-flipper den interne flagget.
    """

    _attr_has_entity_name = True
    _attr_translation_key = "room_override"
    _attr_should_poll = False
    _attr_device_class = SwitchDeviceClass.SWITCH
    _attr_icon = "mdi:hand-back-right"

    def __init__(self, entry: ConfigEntry, coordinator: Any) -> None:
        self._entry = entry
        self.coordinator = coordinator
        self._attr_unique_id = f"{DOMAIN}_{entry.entry_id}_override"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, f"room_{entry.entry_id}")}
        )
        self._is_on = False
        self._ext_unsub: Any = None

    @property
    def is_on(self) -> bool:
        # Egen flagg ELLER ekstern entitet på
        return self._is_on or self.coordinator.room_override_on()

    @callback
    def async_turn_on(self, **kwargs) -> None:
        self.coordinator.room_override_manual = True
        self.async_write_ha_state()

    @callback
    def async_turn_off(self, **kwargs) -> None:
        self.coordinator.room_override_manual = False
        self.async_write_ha_state()

    @callback
    def _ext_changed(self, _event: Event) -> None:
        # Ekstern entitet endret seg — bryteren (og styringen via koordinator-
        # tracker) følger. is_on_endring videreføres av recalculate.
        self.async_write_ha_state()

    def _sync_ext_tracking(self) -> None:
        if self._ext_unsub is not None:
            self._ext_unsub()
            self._ext_unsub = None
        ext = self.coordinator.external_override_entity()
        if ext:
            self._ext_unsub = async_track_state_change_event(
                self.hass, [ext], self._ext_changed
            )

    def async_reconfigure(self) -> None:
        """Kalt fra koordinatoren ved options-endring (ny/annet entitetsvalg)."""
        self._sync_ext_tracking()
        self.async_write_ha_state()

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.coordinator.register_override_switch(self)
        self._sync_ext_tracking()

    async def async_will_remove_from_hass(self) -> None:
        if self._ext_unsub is not None:
            self._ext_unsub()
            self._ext_unsub = None
        await super().async_will_remove_from_hass()
