"""Global override-bryter: PÅ = all automatisk styring er av."""

from __future__ import annotations

from homeassistant.components.switch import SwitchDeviceClass, SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback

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
    if hass.data[DOMAIN].get("override_switch_added"):
        entities: list[SwitchEntity] = []
    else:
        hass.data[DOMAIN]["override_switch_added"] = True
        entities = [RoomClimateOverrideSwitch(entry)]
    # Per-rom override-bryter (M3) — én per entry
    entities.append(RoomOverrideSwitch(entry))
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
    """Per-rom override: PÅ = ingen automatisk styring av dette rommet."""

    _attr_has_entity_name = True
    _attr_translation_key = "room_override"
    _attr_should_poll = False
    _attr_device_class = SwitchDeviceClass.SWITCH
    _attr_icon = "mdi:hand-back-right"

    def __init__(self, entry: ConfigEntry) -> None:
        self._entry = entry
        self._attr_unique_id = f"{DOMAIN}_{entry.entry_id}_override"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, f"room_{entry.entry_id}")}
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
