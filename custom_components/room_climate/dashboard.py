"""Auto-generert Lovelace-dashboard for Room Climate.

Struktur (sections-visninger, én side per rom):
- Hovedside: alle rom som tiles (gruppert etter etasje) med navigasjon
- Én visning per rom: termostat + profilslidere
- Innstillinger: globale kontroller (override-bryter, hjemme/sove)

Lovelace eksponerer ikke sin DashboardsCollection via hass.data, men klassen
bruker samme Store-nøkkel — så vi instansierer vår egen, oppretter dashboar-
item-et, og replikerer det lovelace selv gjør i storage_dashboard_changed():
LovelaceStorage-instans i hass.data + panel-registrering i frontend.
"""

from __future__ import annotations

import logging
import unicodedata

from homeassistant.components import frontend
from homeassistant.components.lovelace import _register_panel
from homeassistant.components.lovelace import const as lovelace_const
from homeassistant.components.lovelace.dashboard import DashboardsCollection, LovelaceStorage
from homeassistant.core import HomeAssistant
from homeassistant.helpers import area_registry, device_registry, entity_registry, floor_registry

from .const import CONF_AREA_ID, CONF_CLIMATE_ENTITIES, CONF_NAME, DOMAIN, PROFILES

_LOGGER = logging.getLogger(__name__)

DASHBOARD_URL_PATH = "room-climate"
DASHBOARD_TITLE = "Room Climate"
DASHBOARD_ICON = "mdi:thermometer"

PROFILE_LABELS = {"home": "Aktiv", "away": "Borte", "day": "Dag", "night": "Natt"}
PROFILE_ICONS = {
    "home": "mdi:motion-sensor",
    "away": "mdi:exit-run",
    "day": "mdi:weather-sunny",
    "night": "mdi:weather-night",
}
PROFILE_PATHS = {p: f"profil-{p}" for p in PROFILES}

HOME_PATH = "hjem"
SETTINGS_PATH = "innstillinger"

_CONTROL_ENTITIES = (
    "switch.room_climate_override",
    "input_boolean.hjemme",
    "input_boolean.sove",
    "input_boolean.simulering",
)


def _number_entities(hass: HomeAssistant, entry_id: str) -> list[tuple[str, str]]:
    """(profil, entity-id) for rommets synlige profilslidere."""
    reg = entity_registry.async_get(hass)
    pairs = []
    for profile in PROFILES:
        eid = reg.async_get_entity_id(
            "number", DOMAIN, f"{DOMAIN}_{entry_id}_{profile}_temperature"
        )
        if eid and reg.async_get(eid).hidden_by is None:
            pairs.append((profile, eid))
    return pairs


def _room_override_entity(hass: HomeAssistant, entry_id: str) -> str:
    """Entity-id til rommets override-bryter, hvis opprettet."""
    reg = entity_registry.async_get(hass)
    return (
        reg.async_get_entity_id("switch", DOMAIN, f"{DOMAIN}_{entry_id}_override") or ""
    )


def _pause_entity(hass: HomeAssistant, entry_id: str) -> str:
    """Entity-id til rommets pause-varighet, hvis opprettet."""
    reg = entity_registry.async_get(hass)
    return (
        reg.async_get_entity_id("number", DOMAIN, f"{DOMAIN}_{entry_id}_pause_duration") or ""
    )


def _reset_pause_entity(hass: HomeAssistant, entry_id: str) -> str:
    """Entity-id til rommets nullstill-pause-knapp, hvis opprettet."""
    reg = entity_registry.async_get(hass)
    return (
        reg.async_get_entity_id("button", DOMAIN, f"{DOMAIN}_{entry_id}_reset_pause") or ""
    )


def _status_entity(hass: HomeAssistant, entry_id: str) -> str:
    """Entity-id til rommets status-sensor, hvis opprettet."""
    reg = entity_registry.async_get(hass)
    return (
        reg.async_get_entity_id("sensor", DOMAIN, f"{DOMAIN}_{entry_id}_status") or ""
    )


def _pause_remaining_entity(hass: HomeAssistant, entry_id: str) -> str:
    """Entity-id til rommets gjenværende-pausetid-sensor, hvis opprettet."""
    reg = entity_registry.async_get(hass)
    return (
        reg.async_get_entity_id("sensor", DOMAIN, f"{DOMAIN}_{entry_id}_pause_remaining") or ""
    )


def _slug(text: str) -> str:
    """URL-trygt, ascii-sluget navn («Kjøkken» → «kjokken»)."""
    replaced = (
        text.replace("æ", "ae")
        .replace("ø", "o")
        .replace("å", "a")
        .replace("Æ", "ae")
        .replace("Ø", "o")
        .replace("Å", "a")
    )
    ascii_name = unicodedata.normalize("NFKD", replaced).encode("ascii", "ignore").decode()
    slug = "".join(ch if ch.isalnum() else "-" for ch in ascii_name.lower())
    return "-".join(part for part in slug.split("-") if part) or "rom"


def _grid(*cards: list[dict]) -> dict:
    return {"type": "grid", "cards": [c for c in cards if c]}


def _climate_for_room(hass: HomeAssistant, merged: dict) -> list[str]:
    """Klima-entities for et rom: eksplisitt valgte, ellers alle i området."""
    explicit = merged.get(CONF_CLIMATE_ENTITIES) or []
    if explicit:
        return list(explicit)
    area_id = merged.get(CONF_AREA_ID, "")
    if not area_id:
        return []
    er = entity_registry.async_get(hass)
    dr = device_registry.async_get(hass)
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


def _build_views(hass: HomeAssistant) -> list[dict]:
    """Bygg hovedside + én sections-visning per rom + innstillinger."""
    entries = [e for e in hass.config_entries.async_entries(DOMAIN) if not e.disabled_by]
    areas = area_registry.async_get(hass)
    floors = floor_registry.async_get(hass)

    rooms: list[dict] = []
    for entry in entries:
        merged = {**entry.data, **entry.options}
        area_id = merged.get(CONF_AREA_ID, "")
        area = areas.async_get_area(area_id) if area_id else None
        floor_name = ""
        if area is not None and area.floor_id:
            floor = floors.async_get_floor(area.floor_id)
            floor_name = floor.name if floor else ""
        rooms.append(
            {
                "name": merged.get(CONF_NAME, entry.title),
                "path": _slug(merged.get(CONF_NAME, entry.title)),
                "floor": floor_name,
                "climate": _climate_for_room(hass, merged),
                "numbers": _number_entities(hass, entry.entry_id),  # [(profil, eid), ...]
                "override": _room_override_entity(hass, entry.entry_id),
                "pause": _pause_entity(hass, entry.entry_id),
                "reset_pause": _reset_pause_entity(hass, entry.entry_id),
                "pause_remaining": _pause_remaining_entity(hass, entry.entry_id),
                "status": _status_entity(hass, entry.entry_id),
            }
        )
    rooms.sort(key=lambda r: r["name"])
    floors_sorted = sorted({r["floor"] for r in rooms}, key=lambda f: (f == "", f.lower()))

    # Unike visningsstier (duplikatnavn: «Barnerom-2», «Barnerom-3» osv.)
    used_paths: set[str] = set()
    for room in rooms:
        base = room["path"] or "rom"
        room["path"] = base
        n = 2
        while room["path"] in used_paths:
            room["path"] = f"{base}-{n}"
            n += 1
        used_paths.add(room["path"])

    # --- Hovedside: tiles per rom, gruppert etter etasje ---
    home_sections: list[dict] = []
    for floor_name in floors_sorted:
        tiles = [
            {
                "type": "tile",
                "entity": room["climate"][0],
                "name": room["name"],
                "vertical": True,
                "tap_action": {
                    "action": "navigate",
                    "navigation_path": f"/{DASHBOARD_URL_PATH}/{room['path']}",
                },
            }
            for room in rooms
            if room["floor"] == floor_name and room["climate"]
        ]
        if tiles:
            home_sections.append(
                _grid({"type": "heading", "heading": floor_name or "Andre rom"})
                if floor_name
                else _grid(),
            )
            # heading må inn i samme grid — legg heading først i griden
            if floor_name:
                home_sections[-1] = _grid(
                    {"type": "heading", "heading": floor_name}, *tiles
                )
            else:
                home_sections[-1] = _grid(*tiles)
    if not home_sections:
        home_sections.append(
            _grid({"type": "heading", "heading": "Ingen rom konfigurert ennå"})
        )

    home_view = {
        "type": "sections",
        "title": "Hjem",
        "path": HOME_PATH,
        "max_columns": 2,
        "sections": home_sections,
    }

    # --- Én visning per rom (tilbake som liten badge øverst) ---
    room_views: list[dict] = []
    for room in rooms:
        sections: list[dict] = []
        thermostats = [
            {"type": "thermostat", "entity": ce}
            for ce in room["climate"]
            if hass.states.get(ce) is not None
        ]
        if thermostats:
            sections.append(_grid({"type": "heading", "heading": "Temperatur"}, *thermostats))
        if room.get("numbers"):
            # Kort-tittelen er kun profilnavnet; kun synlige profiler medtas.
            sections.append(
                {
                    "type": "grid",
                    "columns": 2,
                    "cards": [
                        {"type": "heading", "heading": "Profiler"},
                        *[
                            {
                                "type": "tile",
                                "entity": eid,
                                "name": PROFILE_LABELS[profile],
                                "features": [{"type": "numeric-input", "style": "buttons"}],
                            }
                            for profile, eid in room["numbers"]
                        ],
                    ],
                }
            )
        if room.get("override") or room.get("pause") or room.get("status") or room.get("reset_pause") or room.get("pause_remaining"):
            styring = []
            if room.get("status"):
                styring.append(
                    {"type": "tile", "entity": room["status"], "name": "Status"}
                )
            if room.get("override"):
                styring.append(
                    {"type": "tile", "entity": room["override"], "name": "Override"}
                )
            if room.get("pause"):
                styring.append(
                    {
                        "type": "tile",
                        "entity": room["pause"],
                        "name": "Pause varighet",
                        "features": [{"type": "numeric-input", "style": "buttons"}],
                    }
                )
            if room.get("pause_remaining"):
                styring.append(
                    {
                        "type": "tile",
                        "entity": room["pause_remaining"],
                        "name": "Gjenværende pausetid",
                    }
                )
            if room.get("reset_pause"):
                styring.append(
                    {
                        "type": "tile",
                        "entity": room["reset_pause"],
                        "name": "Nullstill pause",
                    }
                )
            sections.append(
                _grid({"type": "heading", "heading": "Styring"}, *styring)
            )
        if room.get("climate"):
            sections.append(
                _grid(
                    {"type": "heading", "heading": "Historie"},
                    {
                        "type": "history-graph",
                        "entities": room["climate"],
                        "hours_to_show": 24,
                    },
                )
            )
        room_views.append(
            {
                "type": "sections",
                "title": room["name"],
                "path": room["path"],
                "max_columns": 1,
                "badges": [
                    {
                        "type": "shortcut",
                        "label": "Tilbake",
                        "icon": "mdi:arrow-left",
                        "tap_action": {
                            "action": "navigate",
                            "navigation_path": f"/{DASHBOARD_URL_PATH}/{HOME_PATH}",
                        },
                    }
                ],
                "sections": sections
                or [_grid({"type": "heading", "heading": "Ingen entiteter"})],
            }
        )

    # --- Én visning per profil (subview) ---
    profile_views: list[dict] = []
    for profile in PROFILES:
        tiles = []
        for room in rooms:
            eid = next((eid for p, eid in room["numbers"] if p == profile), None)
            if eid:
                tiles.append(
                    {
                        "type": "tile",
                        "entity": eid,
                        "name": room["name"],
                        "features": [{"type": "numeric-input", "style": "buttons"}],
                    }
                )
        profile_views.append(
            {
                "type": "sections",
                "title": f"Profil – {PROFILE_LABELS[profile]}",
                "path": PROFILE_PATHS[profile],
                "subview": True,
                "max_columns": 2,
                "badges": [
                    {
                        "type": "shortcut",
                        "label": "Tilbake",
                        "icon": "mdi:arrow-left",
                        "tap_action": {
                            "action": "navigate",
                            "navigation_path": f"/{DASHBOARD_URL_PATH}/{SETTINGS_PATH}",
                        },
                    }
                ],
                "sections": [
                    _grid(
                        {"type": "heading", "heading": f"Setpunkt – {PROFILE_LABELS[profile]}"},
                        *tiles,
                    )
                ]
                if tiles
                else [_grid({"type": "heading", "heading": "Ingen rom bruker denne profilen"})],
            }
        )

    # --- Innstillinger ---
    control = [eid for eid in _CONTROL_ENTITIES if hass.states.get(eid) is not None]
    settings_sections = []
    if control:
        settings_sections.append(
            _grid(
                {"type": "heading", "heading": "Global styring"},
                {"type": "entities", "entities": control},
            )
        )
    settings_sections.append(
        _grid(
            {"type": "heading", "heading": "Profiler"},
            *[
                {
                    # shortcut-kort (ikke tile): tile krever entity og viser
                    # «Konfigurasjonsfeil» for rene navigasjonsknapper.
                    "type": "shortcut",
                    "label": PROFILE_LABELS[profile],
                    "icon": PROFILE_ICONS[profile],
                    "vertical": True,
                    "tap_action": {
                        "action": "navigate",
                        "navigation_path": f"/{DASHBOARD_URL_PATH}/{PROFILE_PATHS[profile]}",
                    },
                }
                for profile in PROFILES
            ],
        )
    )
    settings_view = {
        "type": "sections",
        "title": "Innstillinger",
        "path": SETTINGS_PATH,
        "max_columns": 1,
        "sections": settings_sections
        or [_grid({"type": "heading", "heading": "Ingen globale innstillinger"})],
    }

    return [home_view, *room_views, *profile_views, settings_view]


async def async_update_dashboard(hass: HomeAssistant) -> None:
    """Opprett (ved behov) og oppdater Room Climate-dashboardet, idempotent."""
    lovelace_data = hass.data.get(lovelace_const.LOVELACE_DATA)
    if lovelace_data is None:
        _LOGGER.warning("Lovelace ikke lastet — hopper over dashboard-oppdatering")
        return

    store = lovelace_data.dashboards.get(DASHBOARD_URL_PATH)
    if store is None:
        collection = DashboardsCollection(hass)
        await collection.async_load()
        item = {
            "url_path": DASHBOARD_URL_PATH,
            "title": DASHBOARD_TITLE,
            "icon": DASHBOARD_ICON,
            "show_in_sidebar": True,
            "require_admin": False,
            "mode": lovelace_const.MODE_STORAGE,
            "allow_single_word": False,
        }
        try:
            created = await collection.async_create_item(item)
        except Exception as err:  # noqa: BLE001 — rapporter, ikke krasj setup
            _LOGGER.warning("Kunne ikke opprette Room Climate-dashboard: %s", err)
            return
        # Replikerer lovelace sin storage_dashboard_changed(CHANGE_ADDED):
        store = LovelaceStorage(hass, created)
        lovelace_data.dashboards[DASHBOARD_URL_PATH] = store
        _register_panel(hass, DASHBOARD_URL_PATH, lovelace_const.MODE_STORAGE, created, False)

    try:
        await store.async_save({"views": _build_views(hass)})
    except Exception as err:  # noqa: BLE001
        _LOGGER.warning("Kunne ikke oppdatere Room Climate-dashboard: %s", err)
