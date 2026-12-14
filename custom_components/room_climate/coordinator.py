"""Koordinator: beregner aktiv profil per rom og utfører den mot klima-entities.

Utførelsen er dedup-is på to nivåer:
1. Kommandoer sendes bare når ønsket (modus, temperatur) skiller seg fra det
   som sist ble sendt for entiteten — minutt-ticker og gjentatte trigger-
   hendelser gir derfor ingen service-kall.
2. Før kall sjekkes entitetens faktiske tilstand, så vi aldri sender en
   identisk kommando på nytt.

Manuell endring (M3): temperatur-endring på en styrt entitet som ikke
kommer fra oss (vi husker forventet temperatur per entitet) pauser automatisk
styring for ROMMET i konfigurerbar tid. Når pausen utløper, gjenopprettes den
aktive profilen. Override-bryter per rom (eller global) stopper all styring.

Endring av PROFILtemperatur må ikke utløse pause: mens vår egen
set_temperature er på vei (vi har sendt, entiteten har ikke bekreftet ennå)
ignorerer vi avvik og aksepterer både ekko av gammel verdi og mellomtilstander.
Først når entiteten rapporterer hverken den gamle eller den nye kommanderte
verdien, teller det som manuell handling. Pausen kan nullstilles med
rommets «Nullstill pause»-knapp (cancel_pause()).
"""

from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers import device_registry, entity_registry
from homeassistant.helpers.entity_registry import RegistryEntryHider
from homeassistant.helpers.event import (
    async_call_later,
    async_track_state_change_event,
    async_track_time_interval,
)
from homeassistant.util import dt as dt_util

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
    OVERRIDE_ENTITY_ID,
    PRESENCE_AWAY_STATES,
    PROFILE_AWAY,
    PROFILE_DAY,
    PROFILE_HOME,
    PROFILE_NIGHT,
    PROFILE_OVERRIDE,
    PROFILES,
    SLEEP_NIGHT_STATE,
)

_LOGGER = logging.getLogger(__name__)

TICK_INTERVAL = timedelta(minutes=1)


class RoomClimateCoordinator:
    """Én instans per rom-entry."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.entry = entry
        self.active_profile: str | None = None
        self.number_entities: dict[str, Any] = {}
        self._status_entities: list = []
        self.last_applied: dict[str, tuple[str | None, float | None]] = {}
        self.expected_temp: dict[str, float | None] = {}
        # Pågående profil-endring per entitet: (ønsket temp, forrige temp).
        # Ekko/mellomtilstander i dette vinduet er vår egen endring — ikke pause.
        self.pending_apply: dict[str, tuple[float | None, float | None]] = {}
        self.pause_until: Any = None
        self._pause_unsub: Any = None
        self._unsub: list = []
        self._unsub_state: Any = None
        self.override_switches: list = []
        # Manuell override pr rom (bryteren skriver hit — aldri egen state).
        self.room_override_manual: bool = False

    async def async_setup(self) -> None:
        self._unsub.append(async_track_time_interval(self.hass, self._tick, TICK_INTERVAL))
        self._track_state(self._track_entities())
        self.recalculate()

    def _track_entities(self) -> list[str]:
        """Alle entiteter som skal utløse rekalkulering (dedupet)."""
        global_conf = self._global()
        track_entities = [OVERRIDE_ENTITY_ID, self.room_override_entity()]
        for entity_id in (
            self.room_presence_entity(),
            global_conf.get(CONF_PRESENCE_ENTITY, ""),
            self.sleep_entity(),
            global_conf.get(CONF_DAYNIGHT_ENTITY, ""),
            self.external_override_entity(),
            *self.target_entities(),
        ):
            if entity_id:
                track_entities.append(entity_id)
        return list(dict.fromkeys(track_entities))

    def _track_state(self, entities: list[str]) -> None:
        if entities:
            self._unsub_state = async_track_state_change_event(
                self.hass, entities, self._sensor_changed
            )

    async def async_reconfigure(self) -> None:
        """Registrer tilstands-trackere på nytt etter options-endring."""
        if self._unsub_state is not None:
            self._unsub_state()
            self._unsub_state = None
        self._track_state(self._track_entities())
        self.recalculate()
        # Override-bryteren kan nå speile en annen ekstern entitet.
        for sw in self.override_switches:
            sw.async_reconfigure()

    def register_override_switch(self, switch: Any) -> None:
        """RoomOverrideSwitch meldes på for oppdatering ved reconfigure."""
        if switch not in self.override_switches:
            self.override_switches.append(switch)

    def register_number(self, profile: str, entity: Any) -> None:
        self.number_entities[profile] = entity

    def register_status(self, entity: Any) -> None:
        self._status_entities.append(entity)

    def status_state(self) -> str:
        """Norsk status: hjemme/borte/dag/natt/pause/override."""
        if self.override_active():
            return "override"
        if self.pause_until is not None and dt_util.utcnow() < self.pause_until:
            return "pause"
        return {
            PROFILE_HOME: "aktiv",
            PROFILE_AWAY: "borte",
            PROFILE_DAY: "dag",
            PROFILE_NIGHT: "natt",
        }.get(self.active_profile, "ukjent")

    def _notify_status(self) -> None:
        for entity in self._status_entities:
            entity.async_write_ha_state()

    def _options(self) -> dict[str, Any]:
        return {**self.entry.data, **self.entry.options}

    def _global(self) -> dict[str, Any]:
        return self.hass.data.get(DOMAIN, {}).get("global", {})

    def global_presence_entity(self) -> str:
        """Global hjemme/borte-sensor (fra fellesoppsettet)."""
        return self._global().get(CONF_PRESENCE_ENTITY, "")

    def room_presence_entity(self) -> str:
        """Rommets egen presence-sensor («rom i bruk» → Aktiv). Ikke arvet."""
        return self._options().get(CONF_PRESENCE_ENTITY, "")

    def presence_entity(self) -> str:
        """Kompatibilitet: rom-override har forrang, ellers global."""
        return self.room_presence_entity() or self.global_presence_entity()

    def sleep_entity(self) -> str:
        """Rom-override har forrang, ellers global søvn-sensor."""
        return self._options().get(CONF_DAYNIGHT_ENTITY) or self._global().get(
            CONF_DAYNIGHT_ENTITY, ""
        )

    def room_override_entity(self) -> str:
        """Entitets-id til dette rommets override-bryter, hvis opprettet."""
        reg = entity_registry.async_get(self.hass)
        return (
            reg.async_get_entity_id("switch", DOMAIN, f"{DOMAIN}_{self.entry.entry_id}_override")
            or ""
        )

    def external_override_entity(self) -> str:
        """Ekstern entitet som styrer rommets override (valgfri)."""
        return self._options().get(CONF_ROOM_OVERRIDE_EXTERNAL) or ""

    def room_override_on(self) -> bool:
        """Rommets override: manuell bryter-flagg ELLER ekstern entitet på."""
        if self.room_override_manual:
            return True
        ext = self.external_override_entity()
        if ext:
            st = self.hass.states.get(ext)
            if st is not None and st.state == "on":
                return True
        return False

    def target_entities(self) -> list[str]:
        """Entitetene styringen gjelder (brukes for tilstandssjekk/dedup).

        Eksplisitte klima-entities har forrang; ellers alle climate-entities
        i rommets område (direkte eller via enhet).
        """
        explicit = self._options().get(CONF_CLIMATE_ENTITIES) or []
        if explicit:
            return list(explicit)
        area_id = self._options().get(CONF_AREA_ID, "")
        if not area_id:
            return []
        er = entity_registry.async_get(self.hass)
        dr = device_registry.async_get(self.hass)
        out = []
        for ent in er.entities.values():
            if ent.domain != "climate" or ent.disabled_by:
                continue
            in_area = ent.area_id == area_id
            if not in_area and ent.device_id:
                dev = dr.async_get(ent.device_id)
                in_area = dev is not None and dev.area_id == area_id
            if in_area:
                out.append(ent.entity_id)
        return sorted(out)

    def target_service_data(self) -> dict[str, Any]:
        """Mål for service-kall: entiteter eksplisitt, ellers hele området."""
        explicit = self._options().get(CONF_CLIMATE_ENTITIES) or []
        if explicit:
            return {"entity_id": list(explicit)}
        area_id = self._options().get(CONF_AREA_ID, "")
        if area_id:
            return {"area_id": area_id}
        return {}

    def sync_profile_visibility(self) -> None:
        """Skjul setpunkt-entiteter for profiler som ikke er i bruk for rommet.

        Aktiv krever rom-egen presence-sensor («rom i bruk»); Borte krever
        global hjemme/borte-sensor; Natt krever søvn-sensor; Dag er alltid
        base og alltid synlig.
        """
        reg = entity_registry.async_get(self.hass)
        available = {
            PROFILE_HOME: bool(self.room_presence_entity()),
            PROFILE_AWAY: bool(self.global_presence_entity()),
            PROFILE_NIGHT: bool(self.sleep_entity()),
            PROFILE_DAY: True,
        }
        for profile in PROFILES:
            eid = reg.async_get_entity_id(
                "number", DOMAIN, f"{DOMAIN}_{self.entry.entry_id}_{profile}_temperature"
            )
            if not eid:
                continue
            desired = None if available[profile] else RegistryEntryHider.INTEGRATION
            if reg.async_get(eid).hidden_by != desired:
                reg.async_update_entity(eid, hidden_by=desired)

    def override_active(self) -> bool:
        """Global bryter ELLER dette rommets override (bryter/ekstern)."""
        if self.hass.states.is_state(OVERRIDE_ENTITY_ID, "on"):
            return True
        return self.room_override_on()

    def pause_minutes(self) -> int:
        """Pause-varighet fra number-entitet, ellers options/standard."""
        number = self.number_entities.get("pause")
        if number is not None and number.native_value is not None:
            return int(number.native_value)
        try:
            return int(self._options().get(CONF_OVERRIDE_DURATION, DEFAULT_OVERRIDE_DURATION))
        except (TypeError, ValueError):
            return DEFAULT_OVERRIDE_DURATION

    def pause_remaining_minutes(self) -> int:
        """Gjenværende pausetid i hele minutter (0 når ingen pause er aktiv)."""
        if self.pause_until is None:
            return 0
        rest = (self.pause_until - dt_util.utcnow()).total_seconds()
        if rest <= 0:
            return 0
        return int(rest // 60) + (1 if rest % 60 else 0)

    def profile_temperature(self, profile: str) -> float | None:
        """Setpunkt fra number-entitet, ellers options-verdi (fallback)."""
        number = self.number_entities.get(profile)
        if number is not None and number.native_value is not None:
            return float(number.native_value)
        fallback = self._options().get(f"{profile}_temperature")
        if fallback is None:
            return None
        try:
            return float(fallback)
        except (TypeError, ValueError):
            return None

    def profile_hvac_mode(self, profile: str) -> str | None:
        return self._options().get(f"{profile}_hvac_mode") or None

    @callback
    def _sensor_changed(self, event: Event) -> None:
        entity_id = event.data.get("entity_id")
        new_state = event.data.get("new_state")
        if new_state is None:
            return

        # Pause aktiv? Rommet er under manuell kontroll — alle temp-rapporter
        # nå er del av den manuelle styringen (også reine attributt-opp-
        # dateringer som current_temperature/hvac_action) og må verken
        # forlenge eller restarte pausen.
        if self.pause_until is not None and dt_util.utcnow() < self.pause_until:
            return

        # Pågående profil-endring? Alt entiteten rapporterer frem til den
        # bekrefter måltemperaturen, er vår egen endring — aldri pause.
        if entity_id in self.pending_apply:
            target, previous = self.pending_apply[entity_id]
            new_temp = new_state.attributes.get("temperature")
            if new_temp is not None and new_temp == target:
                self.pending_apply.pop(entity_id, None)
                self.recalculate()
            elif previous is not None and new_temp is not None and new_temp != previous:
                # Hverken gammel eller ny kommandert verdi — en reell manuell
                # endring mens overføringen pågikk.
                self.pending_apply.pop(entity_id, None)
                self._start_pause(entity_id, new_temp)
            # Ellers: ekko av gammel verdi / overgangstilstand — ignorer
            return

        # Manuell endring? Temperatur på styrt entitet avviker fra det vi
        # sist sendte → pauser styring for rommet.
        if entity_id in self.expected_temp:
            new_temp = new_state.attributes.get("temperature")
            expected = self.expected_temp.get(entity_id)
            if expected is not None and new_temp is not None and new_temp != expected:
                self._start_pause(entity_id, new_temp)
                return

        self.recalculate()

    @callback
    def _start_pause(self, entity_id: str, manual_temp: Any) -> None:
        minutes = self.pause_minutes()
        if minutes <= 0:
            return  # 0 = pause-funksjonen er av
        if self.pause_until is not None and dt_util.utcnow() < self.pause_until:
            return  # allerede i pause — aldri restart nedtellingen
        if self._pause_unsub is not None:
            self._pause_unsub()
            self._pause_unsub = None
        self.pause_until = dt_util.utcnow() + timedelta(minutes=minutes)
        self._notify_status()
        room = self._options().get(CONF_NAME, self.entry.entry_id)
        _LOGGER.info(
            "%s: manuell endring av %s til %s — pauser styring i %s min",
            room,
            entity_id,
            manual_temp,
            minutes,
        )
        self._pause_unsub = async_call_later(
            self.hass, timedelta(minutes=minutes), self._pause_expired
        )

    @callback
    def _pause_expired(self, _now) -> None:
        self._pause_unsub = None
        self.pause_until = None
        self.pending_apply.clear()
        # Tøm også «forventet temp» — den peker på verdien fra før pausen,
        # og den manuelle verdien entiteten fortsatt rapporterer ville ellers
        # blitt tolket som ny manuell endring (kappløp rett etter utløp).
        self.expected_temp.clear()
        # Tøm «sist sendt» så profilen gjenopprettes selv om ønsket er likt
        # det som var sist sendt før den manuelle endringen.
        self.last_applied.clear()
        _LOGGER.info(
            "%s: pause utløpt — gjenoppretter aktiv profil",
            self._options().get(CONF_NAME, self.entry.entry_id),
        )
        self.recalculate()

    @callback
    def cancel_pause(self) -> bool:
        """Nullstill en aktiv pause — profilen gjenopprettes umiddelbart."""
        if self.pause_until is None or dt_util.utcnow() >= self.pause_until:
            return False
        if self._pause_unsub is not None:
            self._pause_unsub()
            self._pause_unsub = None
        self.pause_until = None
        self.pending_apply.clear()
        self.expected_temp.clear()  # samme kappløp-vern som ved pause-utløp
        # Tøm «sist sendt» så profilen gjenopprettes selv om ønsket er likt
        # det som ble satt før pausen.
        self.last_applied.clear()
        _LOGGER.info(
            "%s: pause nullstilt — gjenoppretter aktiv profil",
            self._options().get(CONF_NAME, self.entry.entry_id),
        )
        self.recalculate()
        return True

    @callback
    def _tick(self, now) -> None:
        self.recalculate()

    @callback
    def recalculate(self) -> None:
        profile = self._compute_profile()
        if profile != self.active_profile:
            _LOGGER.info(
                "%s: aktiv profil er nå %s",
                self._options().get(CONF_NAME, self.entry.entry_id),
                profile,
            )
            self.active_profile = profile

        if profile == PROFILE_OVERRIDE:
            self._notify_status()
            return
        if self.pause_until is not None and dt_util.utcnow() < self.pause_until:
            self._notify_status()
            return  # manuell pause — styringen står

        self._apply_profile(profile)
        self._notify_status()

    @callback
    def _apply_profile(self, profile: str) -> None:
        options = self._options()
        temp = self.profile_temperature(profile)
        mode = self.profile_hvac_mode(profile)
        room = options.get(CONF_NAME, self.entry.entry_id)
        service_target = self.target_service_data()
        if not service_target:
            _LOGGER.warning(
                "%s: ingen klima-entities og ikke koblet til et område — ingenting å styre",
                room,
            )
            return
        entities = self.target_entities()

        for entity_id in entities:
            state = self.hass.states.get(entity_id)
            if state is None or state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
                _LOGGER.warning("%s: %s er utilgjengelig — hopper over", room, entity_id)
                continue

            desired = (mode, temp)
            if self.last_applied.get(entity_id) == desired:
                continue  # profil/setpunkt uendret — aldri krangel med manuelle endringer

            data: dict[str, Any] = {"entity_id": entity_id}
            if temp is not None and state.attributes.get("temperature") != temp:
                data["temperature"] = temp
            if mode and state.state != mode:
                data["hvac_mode"] = mode

            self.last_applied[entity_id] = desired
            previous = self.expected_temp.get(entity_id)
            # Husk hva vi forventer at entiteten rapporterer, slik at vår egen
            # state-endring ikke tolkes som manuell handling.
            self.expected_temp[entity_id] = temp
            if len(data) > 1:
                if "temperature" in data:
                    # Vår egen profil-endring er på vei: ignorer ekko- og
                    # mellomtilstander frem til målet er bekreftet.
                    self.pending_apply[entity_id] = (temp, previous)
                _LOGGER.info(
                    "%s: setter %s → temp=%s modus=%s",
                    room,
                    entity_id,
                    temp,
                    mode,
                )
                self.hass.async_create_task(
                    self.hass.services.async_call(
                        "climate", "set_temperature", {**service_target, **data}, blocking=False
                    )
                )

    def _compute_profile(self) -> str:
        """Prioritet: override > borte > natt > aktiv > dag.

        - Borte: global hjemme/borte-sensor på «borte» (alle rom).
        - Natt: søvn-sensor PÅ (alle rom med søvn-sensor).
        - Aktiv: rommets egen presence-sensor utløst (rom i bruk).
        - Dag: basis ellers — «ikke kaldt, men ikke varmet for opphold».
        """
        if self.override_active():
            return PROFILE_OVERRIDE

        if self.global_presence_entity():
            glob = self.hass.states.get(self.global_presence_entity())
            if glob is not None and glob.state in PRESENCE_AWAY_STATES:
                return PROFILE_AWAY

        room_pres = self.hass.states.get(self.room_presence_entity()) if self.room_presence_entity() else None
        if room_pres is not None and room_pres.state == SLEEP_NIGHT_STATE:
            # rom i bruk (on/home) slår ut Natt og Dag
            return PROFILE_HOME

        if self.sleep_entity():
            sleep = self.hass.states.get(self.sleep_entity())
            if sleep is not None and sleep.state == SLEEP_NIGHT_STATE:
                return PROFILE_NIGHT

        return PROFILE_DAY

    async def async_shutdown(self) -> None:
        if self._pause_unsub is not None:
            self._pause_unsub()
            self._pause_unsub = None
        if self._unsub_state is not None:
            self._unsub_state()
            self._unsub_state = None
        for unsub in self._unsub:
            unsub()
        self._unsub.clear()
