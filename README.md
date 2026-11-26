# Room Climate

Custom integration for Home Assistant som styrer eksisterende climate-entities
per rom etter profilbaserte setpunkter: **Hjemme / Borte / Dag / Natt**.

Integrasjonen er en bakgrunns-scheduler — den lager ingen ny climate-entity,
men kaller `climate.set_temperature` på entitetene du velger per rom.

## Funksjoner

- **Én entry per rom** — velg rom fra HAs områder (med etasjer), og hvilke
  climate-entities som skal styres
- **Globale sensorer**: hjemme/borte (person eller binary_sensor) og valgfri
  søvn-sensor (på = natt) settes én gang og gjelder alle rom
- **Per-rom overstyring** av begge sensorer ved behov
- **Profiler per rom**: Hjemme / Borte / Dag / Natt med setpunkt og valgfri
  hvac-modus — justerbare som sliders direkte i dashboaret
- **Manuell endring respekteres**: endrer du temp på termostaten, pauser
  styringen for rommet i konfigurerbar tid (pause-entitet per rom, standard
  2 timer), deretter gjenopprettes profilen
- **Override-bryter per rom og global** — PÅ = null automatikk
- **Auto-generert dashbord** (sections): hovedside med alle rom, én side per
  rom (termostat + +/- kontroller for profilene) og innstillinger-side
- Ingen spam av enheter: kommandoer sendes kun ved faktisk endring

## Installasjon (HACS)

1. Legg repoet til som custom repository i HACS (kategori: Integration)
2. Installer «Room Climate» og restart Home Assistant
3. *Innstillinger → Enheter & tjenester → Legg til integrasjon* → «Room Climate»

Alternativt: kopier `custom_components/room_climate/` til
`<config>/custom_components/` og restart.

## Oppsett

1. **Globale sensorer** (første gangs oppsett): hjemme/borte-sensor og valgfri
   søvn-sensor. Lagres globalt og gjelder alle rom.
2. **Rom**: velg område (eller skriv inn navn) og climate-entities. Flere
   rom = gjenta.
3. **Rominnstillinger**: profilsetpunkter, hvac-modus per profil,
   sensor-override per rom og pause-varighet etter manuell endring.

## Profillogikk

Prioritet: **Override > Borte > Natt/Dag > Hjemme**

| Profil | Trigges av |
|---|---|
| Borte | Presence-sensor er away/off |
| Natt | Søvn-sensor er på |
| Dag | Søvn-sensor er av |
| Hjemme | ingen søvn-sensor valgt |

## Utvikling

```
dev/docker-compose.yml   → HA dev-instans på localhost:8124 (live-mount)
dev/e2e_m2.py, e2e_m3.py → E2E-verifikasjon mot dev-instansen
PLAN.md                  → beslutninger og milepæler
```

## Lisens

MIT — se [LICENSE](LICENSE).
