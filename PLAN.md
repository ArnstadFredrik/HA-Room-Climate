# Plan: HA Climate Scheduler (arbeidstittel: `room_climate`)

Custom integration som styrer eksisterende climate-entities per rom/sone etter profil-baserte setpunkter.
**Ingen ny climate-entity** — integrasjonen er en bakgrunns-scheduler som kaller `climate.set_temperature`.

## Kjernedesign (besluttet, oppdatert)

- **Én config entry per rom/sone.** Config flow + options flow i HA-UI, ingen YAML.
- **Globale sensorer:** første oppsett spør om global hjemme/borte-sensor og global søvn-sensor. Lagres i integrasjonens egen Store (`.storage/room_climate_global`). Hvert rom kan overstyres med egne sensorer i options flow — tomt felt = arv fra global.
- **Profiler per rom (v0.4.0, ny modell):** `Borte`, `Natt`, `Aktiv` (intern nøkkel fortsatt `home`), `Dag`. Hver profil har setpunkt (`temperature`) og valgfri `hvac_mode`.
- **Aktiv profil styres av sensorene:** global hjemme/borte + søvn, pluss rommets egen presence («rom i bruk» — satte i rom-innstillingene; tom = fellesrom).
  - Global borte → `Borte` (alle rom — vinner over rom i bruk).
  - Rom i bruk → `Aktiv` (varmere enn Dag; vinner over Natt).
  - Søvn på → `Natt` (rom som er i bruk blir værende på `Aktiv`).
  - Ellers → `Dag` = basis («ikke kaldt, men ikke varmet for opphold»).
  - Prioritet: `Override` > `Borte` > `Natt` > `Aktiv` > `Dag`.
- **Klima-entities valgfritt:** velger du ingen, styres hele området (`climate.set_temperature` med `area_id`) — forutsetter at entitetene ligger i riktig område og er kjent i entity-registry (ekte integrasjoner: ja; YAML-entities må ha unique_id). Eksplisitt valgte entities overstyrer området.
- **Profilvalg (v0.4.0):** minst én av de globale sensorene kreves (presence eller søvn). Aktiv-skjerming: Aktiv er kun tilgjengelig for rom med rom-presence; Borte vises kun når global presence er satt; Natt kun når søvn-sensor er satt; Dag alltid. Skjulte profiler skjules via `RegistryEntryHider.INTEGRATION` og tas ut av dashboaret. Options-endring re-registrerer tilstands-trackerne (`async_reconfigure`).
```
Global   | Rom i bruk | Søvn | Profil
borte    |    —       |  —   | Borte
hjemme   |  på        |  —   | Aktiv (også ved søvn)
hjemme   |  av        | på   | Natt
hjemme   |  av        | av   | Dag (basis)
```
- **Dashboard (v0.4.0):** én visning per profil (subview) med alle roms setpunkter for den profilen; navigasjon fra Profiler-tiles på Innstillinger-siden.
- **Override-bryter (global):** integrasjonen lager `switch.room_climate_override` — når PÅ står all styring helt stille, ingen kommandoer uansett profil. Per-rom override kommer senere (M3).
- **Eget dashboard:** integrasjonen oppretter et Lovelace-dashboard («Room Climate») som viser rom gruppert etter etasjer (fra area/floor-registry), med termostat-kort per rom og profiloppsett. Dashboardet oppdateres når rom legges til/fjernes.

## Filstruktur

```
custom_components/room_climate/
├── manifest.json          # domain room_climate, ingen HA-core-requirements
├── const.py               # DOMAIN, profilnavn, attributtnavn
├── config_flow.py         # user-step: romnavn + entities; options-flow for alt annet
├── __init__.py            # setup/unload, Coordinator, listeners
├── coordinator.py         # beregner aktiv profil, dedupliserer kommandoer
├── schedules.py           # profil-henting fra entry.options med defaults
└── translations/no.json + en.json
tests/
└── test_core.py           # profilkalkulering, override, unload
```

## Atferdslogikk

1. **Triggere:** time-pattern (minuttvis sjekk, billig), `state_changed` på presence- og dag/natt-entity, options-update.
2. **Kommandoutførelse:** hent aktiv profil → hvis `temperature` skiller seg fra entitys nåværende setpunkt (fra `climate.get_temperatures`/attributter), kall `set_temperature` — **kun ved faktisk endring** (ingen spam av enheter).
3. **Manuell override (viktig):** lytt på `state_changed` for temperature-attributtet på styrt entity. Endring som *ikke* kommer fra oss (vi timestamp-er egne kommandoer) pauser scheduler for det rommet i konfigurerbar tid (default 2 timer, kan slås av). Timers ryddes i `async_unload_entry`.
4. **Borte:** valgfri `hvac_mode` per profil (`off`/`eco`-setpunkt). Ved retur gjennopprettes modus + setpunkt.
5. **Utilgjengelige entities:** skip med warn-log, ingen crash; state settes til å reflektere feil.

## Options flow (per entry)

- Climate-entities (multi-select), presence-entity, dag/natt-entity (valgfri)
- Setpunkt + hvac_mode for hver av de fire profilene
- Override-varighet (slider/tid)

## Utvikling og testing (etter prøvd oppskrift fra skill)

- **Dev-instans:** `dev/docker-compose.yml` med `ghcr.io/home-assistant/home-assistant:stable`, `custom_components/room_climate` mountet live → `docker compose restart` ved Python-endring. Aldri test mot produksjons-forekomsten på homeassistant.local. `dev-config/` git-ignores.
- **Enhetstester:** `pytest-homeassistant-custom-component` installert UTEN egen `homeassistant`-pakke (den pinner egen HA-versjon). `asyncio_mode = auto`. Test: profilkalkulering (borte>dag>natt-prioritet), override-pause, dedup (ingen kall ved uendret setpunkt), unload rydder listeners/timers, config/options-flow bootstrapper uten 500 (representer skill-lesson).
- **Verifisering før «ferdig»:** ekte Docker-instans med to klima-entities (climate.demo eller mock), skift presence-sensor, observer at set_temperature skjer ved profilskifte og *ikke* ellers.

## Milepæler

1. **M1 – Skelett:** ✅ manifest, config flow (global sensorer + rom via områder), device-per-rom, override-bryter, auto-dashboard.
2. **M2 – Scheduler-kjerne:** ✅ profilkalkulering, triggere, dedup-is `set_temperature` (tobasert: sist-sendt + faktisk tilstand). E2E-verifisert i dev-instans (7/7 grønne i dev/e2e_m2.py).
2b. **M2b – Profiljustering via number-entities:** ✅ fire `number.<rom>_<profil>_temperatur` per rom (slider 5–30 °C, steg 0.5, RestoreNumber), seedet fra options/defaults. Dashboaret har «Profiler»-seksjon per rom. `hvac_mode` per profil + override-varighet forblir i options flow.
3. **M3 – Override per rom:** ✅ manuell-endring-deteksjon (temp ≠ forventet fra siste kommando) → pause-timer per rom med konfigurerbar varighet (0 = av); ved utløp tømmes dedup-markøren og profilen gjenopprettes. Per-rom override-bryter (`switch.<rom>_override`) i tillegg til global bryter; begge vises på romsidene («Styring»-seksjon). E2E-verifisert (6/6 i dev/e2e_m3.py, inkl. ekte options flow).
4. **M4 – Polish:** norske/engelske oversettelser, ikoner, README, valgfri release/pakking.
5. **M5 – Prediktiv oppvarming (lang sikt):** basert på historikk over hjemme/borte-status, lær når rommet pleier å bli varmt igjen og start oppvarming litt *før* status skifter borte→hjemme. Bruk HAs eksisterende historikk-API (recorder) i stedet for egen database; treningsdata = presence-logg, mål = oppvarmingstid per rom. Kan starte med enkel heuristikk (glidende snitt av oppvarmingstid per tid på døgnet) før evt. mer avansert modell.

## Beslutninger fra bruker (etter første plan)

- `Borte` trigges kun av én valgt presence-sensor (person eller binary_sensor) som indikerer «noen hjemme» — ikke schedule-entities. Flere sensorer kan gruppes i HA om nødvendig.
- Override er en global bryter som overstyrer **all** styring (levert i M1); per-rom override er fremtidig (M3).
- Prediktiv oppvarming er på veikartet (M5, lang sikt).
