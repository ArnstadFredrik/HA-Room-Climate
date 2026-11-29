"""Config flow for Room Climate: globale sensorer + én entry per rom."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant import config_entries, data_entry_flow
from homeassistant.core import callback
from homeassistant.helpers import area_registry, floor_registry, selector

from . import _async_load_global, _async_save_global
from .const import (
    CONF_AREA_ID,
    CONF_CLIMATE_ENTITIES,
    CONF_DAYNIGHT_ENTITY,
    CONF_NAME,
    CONF_OVERRIDE_DURATION,
    CONF_PRESENCE_ENTITY,
    CONF_ROOM_OVERRIDE_EXTERNAL,
    DEFAULT_OVERRIDE_DURATION,
    DOMAIN,
    HVAC_MODES,
    PROFILES,
)


def _profile_keys(profile: str) -> tuple[str, str]:
    return f"{profile}_temperature", f"{profile}_hvac_mode"


class RoomClimateConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Først globale sensorer (én gang), deretter ett rom per entry."""

    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None):
        if DOMAIN not in self.hass.data or "global" not in self.hass.data[DOMAIN]:
            await _async_load_global(self.hass)
        if not self.hass.data[DOMAIN].get("global", {}).get(CONF_PRESENCE_ENTITY):
            return await self.async_step_global()
        return await self.async_step_room(user_input)

    async def async_step_global(self, user_input: dict[str, Any] | None = None):
        """Globale sensorer — minst én kreves, gjelder alle rom som standard."""
        schema = vol.Schema(
            {
                vol.Optional(CONF_PRESENCE_ENTITY): selector.EntitySelector(
                    selector.EntitySelectorConfig(
                        domain=["person", "binary_sensor", "input_boolean"]
                    )
                ),
                vol.Optional(CONF_DAYNIGHT_ENTITY): selector.EntitySelector(
                    selector.EntitySelectorConfig(domain=["binary_sensor", "input_boolean"])
                ),
            }
        )
        if user_input is not None:
            if not user_input.get(CONF_PRESENCE_ENTITY) and not user_input.get(CONF_DAYNIGHT_ENTITY):
                return self.async_show_form(
                    step_id="global",
                    data_schema=schema,
                    errors={"base": "need_one_sensor"},
                )
            await _async_save_global(self.hass, user_input)
            return await self.async_step_room(None)
        return self.async_show_form(step_id="global", data_schema=schema)

    async def async_step_room(self, user_input: dict[str, Any] | None = None):
        errors: dict[str, str] = {}
        if user_input is not None:
            # Verdien kan være et area-id (fra dropdown) eller fritekst
            area = None
            area_id = user_input.get(CONF_NAME)
            if area_id:
                area = area_registry.async_get(self.hass).async_get_area(area_id)
            if area is not None:
                user_input[CONF_AREA_ID] = area.id
                user_input[CONF_NAME] = area.name
            return self.async_create_entry(title=user_input[CONF_NAME], data=user_input)

        schema = vol.Schema(
            {
                vol.Required(CONF_NAME): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=self._area_options(),
                        custom_value=True,
                        mode=selector.SelectSelectorMode.DROPDOWN,
                    )
                ),
                vol.Optional(CONF_CLIMATE_ENTITIES): selector.EntitySelector(
                    selector.EntitySelectorConfig(domain="climate", multiple=True)
                ),
            }
        )
        return self.async_show_form(step_id="room", data_schema=schema, errors=errors)

    @callback
    def _area_options(self) -> list:
        """Områder fra HA area-registry, med etasje i parentes."""
        areas = area_registry.async_get(self.hass).async_list_areas()
        floors = floor_registry.async_get(self.hass)
        options = []
        for area in sorted(areas, key=lambda a: a.name):
            floor = floors.async_get_floor(area.floor_id) if area.floor_id else None
            label = f"{area.name} ({floor.name})" if floor else area.name
            options.append(selector.SelectOptionDict(value=area.id, label=label))
        return options

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return RoomClimateOptionsFlow()


class RoomClimateOptionsFlow(config_entries.OptionsFlow):
    """Rominnstillinger i to seksjoner: sensorer/overprøving og moduser.

    NB: `config_entry` er auto-levert egenskap i moderne HA — aldri tildelt
    i __init__ (skill-lesson: 500 i options-flow ellers).
    Tom sensor = arv fra global oppsett.
    Seksjonene (data_entry_flow.section) valger flate nøkler igjen i
    create_entry — entry.options forblir flatt.
    """

    SENSOR_KEYS = (
        CONF_CLIMATE_ENTITIES,
        CONF_PRESENCE_ENTITY,
        CONF_DAYNIGHT_ENTITY,
        CONF_ROOM_OVERRIDE_EXTERNAL,
    )
    MODE_KEYS = tuple(f"{p}_hvac_mode" for p in PROFILES)

    async def async_step_init(self, user_input: dict[str, Any] | None = None):
        if user_input is not None:
            # Seksjonert skjema → nested input; lagre flatt så options-formatet
            # og resten av integrasjonen er uendret.
            flat: dict[str, Any] = {}
            for section_name in ("styring", "moduser"):
                flat.update(user_input.get(section_name) or {})
            return self.async_create_entry(title="", data=flat)

        current = {**self.config_entry.data, **self.config_entry.options}
        schema = self._build_schema()
        return self.async_show_form(
            step_id="init",
            data_schema=schema,
        )

    def _suggested(self) -> dict[str, Any]:
        """Nested suggested_values til add_suggested_values_to_schema."""
        current = {**self.config_entry.data, **self.config_entry.options}
        return {
            "styring": {k: current.get(k) for k in self.SENSOR_KEYS if k in current},
            "moduser": {k: current.get(k) for k in self.MODE_KEYS if k in current},
        }

    @callback
    def _build_schema(self) -> vol.Schema:
        schema = vol.Schema(
            {
                vol.Optional("styring"): data_entry_flow.section(
                    vol.Schema(
                        {
                            vol.Optional(CONF_CLIMATE_ENTITIES): selector.EntitySelector(
                                selector.EntitySelectorConfig(domain="climate", multiple=True)
                            ),
                            vol.Optional(CONF_PRESENCE_ENTITY): selector.EntitySelector(
                                selector.EntitySelectorConfig(
                                    domain=["person", "binary_sensor", "input_boolean"]
                                )
                            ),
                            vol.Optional(CONF_DAYNIGHT_ENTITY): selector.EntitySelector(
                                selector.EntitySelectorConfig(
                                    domain=["binary_sensor", "input_boolean"]
                                )
                            ),
                            vol.Optional(CONF_ROOM_OVERRIDE_EXTERNAL): selector.EntitySelector(
                                selector.EntitySelectorConfig(
                                    domain=["switch", "input_boolean", "binary_sensor"]
                                )
                            ),
                        }
                    )
                ),
                vol.Optional("moduser"): data_entry_flow.section(
                    vol.Schema(
                        {
                            vol.Optional(f"{profile}_hvac_mode"): selector.SelectSelector(
                                selector.SelectSelectorConfig(
                                    options=list(HVAC_MODES),
                                    mode=selector.SelectSelectorMode.DROPDOWN,
                                )
                            )
                            for profile in PROFILES
                        }
                    )
                ),
            }
        )
        return self.add_suggested_values_to_schema(schema, self._suggested())
