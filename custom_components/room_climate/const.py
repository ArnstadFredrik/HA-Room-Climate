"""Konstanter for Room Climate."""

DOMAIN = "room_climate"

# Config/option-nøkler
CONF_NAME = "name"
CONF_AREA_ID = "area_id"
CONF_CLIMATE_ENTITIES = "climate_entities"
CONF_PRESENCE_ENTITY = "presence_entity"
CONF_DAYNIGHT_ENTITY = "daynight_entity"
CONF_OVERRIDE_DURATION = "override_duration"
CONF_ROOM_OVERRIDE_EXTERNAL = "room_override_external"

# Profiler
PROFILE_HOME = "home"
PROFILE_AWAY = "away"
PROFILE_DAY = "day"
PROFILE_NIGHT = "night"
PROFILE_OVERRIDE = "override"

PROFILES = (PROFILE_HOME, PROFILE_AWAY, PROFILE_DAY, PROFILE_NIGHT)

# Gyldige hvac-moduser i profilene
HVAC_MODES = ("off", "heat", "cool", "heat_cool", "auto", "fan_only", "dry")

# Presence-entity-states som betyr «borte».
# person/device_tracker: home/not_home · binary_sensor: on/off
PRESENCE_AWAY_STATES = frozenset({"not_home", "off", "away"})

# Sleep-sensor: on = natt, off = dag
SLEEP_NIGHT_STATE = "on"

# Global Store (.storage/room_climate_global): presence_entity + sleep_entity
GLOBAL_STORAGE_KEY = "room_climate_global"
GLOBAL_STORAGE_VERSION = 1

# Global override-bryter (opprettes via switch-plattformen)
OVERRIDE_ENTITY_ID = "switch.room_climate_override"
OVERRIDE_UNIQUE_ID = "room_climate_override"

DEFAULT_OVERRIDE_DURATION = 120  # minutter pause etter manuell endring
