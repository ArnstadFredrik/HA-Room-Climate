"""Logikktest for pause-reglene (ingen HA-instans kreves).

Kjør: python3 dev/test_pause_logic.py

Dekker:
1. Profiltemperatur endres → enhetens ekko av GAMMEL verdi utløser IKKE pause
   (regresjon: dette pauset styringen før 0.6.0).
2. Enheten bekrefter måltemp → pending-vinduet lukkes.
3. Direkte manuell endring på klima-entiteten utløser pause.
4. Manuell endring som avviker fra BÅDE gammel og ny kommandert verdi midt i
   en overføring utløser pause.
5. cancel_pause() nullstiller en aktiv pause og gjenoppretter profilen.
"""

from __future__ import annotations

import asyncio
import importlib.util
import sys
import types
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

COMPONENT_DIR = Path(__file__).resolve().parent.parent / "custom_components" / "room_climate"


def _module(name: str, **attrs) -> types.ModuleType:
    mod = types.ModuleType(name)
    mod.__dict__.update(attrs)
    sys.modules[name] = mod
    return mod


def _install_stubs() -> None:
    _module("homeassistant", __path__=[])
    _module(
        "homeassistant.core",
        HomeAssistant=type("HomeAssistant", (), {}),
        Event=dict,
        callback=lambda f: f,
    )
    _module(
        "homeassistant.config_entries",
        ConfigEntry=type("ConfigEntry", (), {}),
        ConfigEntryState=SimpleNamespace(LOADED="loaded"),
    )
    _module("homeassistant.const", STATE_UNAVAILABLE="unavailable", STATE_UNKNOWN="unknown")
    helpers = _module("homeassistant.helpers", __path__=[])
    _module(
        "homeassistant.helpers.event",
        async_call_later=lambda hass, delay, cb: (lambda: None),
        async_track_state_change_event=lambda hass, ents, cb: (lambda: None),
        async_track_time_interval=lambda hass, cb, interval: (lambda: None),
    )
    helpers.event = sys.modules["homeassistant.helpers.event"]
    helpers.device_registry = _module(
        "homeassistant.helpers.device_registry", async_get=lambda hass: None
    )
    er = _module(
        "homeassistant.helpers.entity_registry",
        async_get=lambda hass: None,
        RegistryEntryHider=SimpleNamespace(INTEGRATION="integration"),
    )
    helpers.entity_registry = er
    util = _module("homeassistant.util", __path__=[], dt=None)
    util.dt = _module(
        "homeassistant.util.dt", utcnow=lambda: datetime.now(timezone.utc)
    )


def _load_coordinator():
    pkg = types.ModuleType("room_climate")
    pkg.__path__ = [str(COMPONENT_DIR)]
    sys.modules["room_climate"] = pkg
    spec = importlib.util.spec_from_file_location(
        "room_climate.coordinator", COMPONENT_DIR / "coordinator.py"
    )
    mod = importlib.util.module_from_spec(spec)
    sys.modules["room_climate.coordinator"] = mod
    spec.loader.exec_module(mod)
    return mod


class FakeStates:
    def __init__(self) -> None:
        self._states: dict[str, SimpleNamespace] = {}

    def get(self, entity_id):
        return self._states.get(entity_id)

    def is_state(self, entity_id, state):
        st = self._states.get(entity_id)
        return st is not None and st.state == state

    def set(self, entity_id, state, attributes):
        self._states[entity_id] = SimpleNamespace(state=state, attributes=attributes)


class FakeHass:
    def __init__(self) -> None:
        self.data = {}
        self.states = FakeStates()
        self.service_calls: list[tuple] = []

    def async_create_task(self, coro):
        loop = asyncio.new_event_loop()
        try:
            loop.run_until_complete(coro)
        finally:
            loop.close()

    class _Services:
        def __init__(self, outer):
            self._outer = outer

        async def async_call(self, domain, service, data=None, blocking=False):
            self._outer.service_calls.append((domain, service, data))

    def __post_init__(self):
        pass


def _make_coordinator():
    mod = _load_coordinator()
    hass = FakeHass()
    hass.services = FakeHass._Services(hass)
    entry = SimpleNamespace(
        entry_id="room1",
        data={"name": "Stue", "climate_entities": ["climate.stue"]},
        options={},
    )
    c = mod.RoomClimateCoordinator(hass, entry)
    c.async_setup_inner = None
    return c, hass, mod


def _state_event(entity_id: str, temperature) -> SimpleNamespace:
    return SimpleNamespace(
        data={
            "entity_id": entity_id,
            "new_state": SimpleNamespace(
                state="heat", attributes={"temperature": temperature, "hvac_modes": []}
            ),
        }
    )


def main() -> None:
    _install_stubs()
    c, hass, mod = _make_coordinator()
    now = datetime.now(timezone.utc)
    ok = []

    def check(label: str, cond: bool) -> None:
        ok.append(cond)
        print(("PASS" if cond else "FAIL"), "-", label)

    # Basis: entitet på 21.0, profilen Dag settes til 21.5 → sendes
    hass.states.set("climate.stue", "heat", {"temperature": 21.0})
    c.number_entities["day"] = SimpleNamespace(native_value=21.5)
    c.number_entities["pause"] = SimpleNamespace(native_value=120)
    c._apply_profile(mod.PROFILE_DAY)
    check("initial apply sendte set_temperature", len(hass.service_calls) == 1)
    check("expected_temp satt til 21.5", c.expected_temp["climate.stue"] == 21.5)
    # Enheten bekrefter 21.5 (første gang — uten tidligere forventning)
    c._sensor_changed(_state_event("climate.stue", 21.5))
    check("første bekreftelse lukket pending-vinduet", "climate.stue" not in c.pending_apply)

    # 1) Profiltemperatur endres til 22.0 → ekko av gammel verdi = ingen pause
    c.number_entities["day"] = SimpleNamespace(native_value=22.0)
    c.recalculate()
    check("profil-endring sendte ny set_temperature", len(hass.service_calls) == 2)
    check("pending_apply registrert (22.0, 21.5)", c.pending_apply.get("climate.stue") == (22.0, 21.5))
    c._sensor_changed(_state_event("climate.stue", 21.5))  # ekko av gammel verdi
    check("ekko av gammel temp utløste IKKE pause", c.pause_until is None)
    check("pending fortsatt åpen etter ekko", "climate.stue" in c.pending_apply)
    # overgangstilstand uten endret temp-rapport (samme ekko igjen)
    c._sensor_changed(_state_event("climate.stue", 21.5))
    check("gjentatt ekko — fortsatt ingen pause", c.pause_until is None)

    # 2) Enheten bekrefter 22.0 → pending lukkes
    c._sensor_changed(_state_event("climate.stue", 22.0))
    check("bekreftelse lukket pending-vinduet", "climate.stue" not in c.pending_apply)

    # 3) Direkte manuell endring på termostaten → pause
    c._sensor_changed(_state_event("climate.stue", 19.5))
    check("manuell endring utløste pause", c.pause_until is not None)
    check("status er pause", c.status_state() == "pause")
    pause_val = c.pause_until
    # 3b) Gjenværende pausetid
    remaining = c.pause_remaining_minutes()
    check("gjenværende pausetid > 0 under pause", remaining > 0)
    check(
        "gjenværende pausetid er ~pause-varigheten (120 min)",
        119 <= remaining <= 120,
    )
    # 3c) Regresjon: state-endringer under pause skal IKKE restarte/forlenge
    c._sensor_changed(_state_event("climate.stue", 19.5))
    check(
        "attributt-oppdatering under pause (samme temp) endrer ikke pause_until",
        c.pause_until == pause_val,
    )
    c._sensor_changed(_state_event("climate.stue", 21.0))
    check(
        "ny manuell temp under pause forlenger ikke pausen",
        c.pause_until == pause_val,
    )
    check("gjenværende pausetid uendret etter hendelser under pause", c.pause_remaining_minutes() == remaining)

    # 5) cancel_pause() nullstiller og gjenoppretter profilen
    calls_before = len(hass.service_calls)
    did = c.cancel_pause()
    check("cancel_pause returnerte True", did is True)
    check("pause_until nullstilt", c.pause_until is None)
    check("gjenværende pausetid = 0 etter nullstilling", c.pause_remaining_minutes() == 0)
    check("cancel_pause uten pause returnerer False", c.cancel_pause() is False)
    check("cancel_pause gjenopprettet profilen", len(hass.service_calls) == calls_before + 1)
    check("status er ikke lenger pause", c.status_state() == "dag")

    # 4) Manuell endring midt i en overføring (verdi ≠ gammel og ≠ ny)
    c.number_entities["day"] = SimpleNamespace(native_value=23.0)
    c.recalculate()
    check("overføring pågår (pending)", "climate.stue" in c.pending_apply)
    c._sensor_changed(_state_event("climate.stue", 25.0))
    check("fremmed verdi midt i overføring utløste pause", c.pause_until is not None)
    check("pending lukket etter manuell pause", "climate.stue" not in c.pending_apply)

    # Opprydding: uten hverken pending eller forventning skal ingenting pause
    c.cancel_pause()
    c.pending_apply.clear()
    c.expected_temp.clear()
    c._sensor_changed(_state_event("climate.stue", 26.0))
    check("ingen forventning → ingen pause", c.pause_until is None)

    print()
    if all(ok):
        print(f"ALLE {len(ok)} SJEKKER BESTÅTT")
        return
    raise SystemExit(1)


if __name__ == "__main__":
    main()
