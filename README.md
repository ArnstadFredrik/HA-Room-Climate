# Room Climate

Custom integration for Home Assistant som styrer eksisterende climate-entities
per rom etter profilbaserte setpunkter: **Borte / Natt / Aktiv / Dag**.

Integrasjonen er en bakgrunns-scheduler — den lager ingen ny climate-entity,
men kaller `climate.set_temperature` på entitetene du velger per rom.

## Funksjoner

- **Én entry per rom** — velg rom fra HAs områder (med etasjer), og hvilke
  climate-entities som skal styres
- **Globale sensorer**: hjemme/borte (person eller binary_sensor) og valgfri
  søvn-sensor (på = natt) settes én gang og gjelder alle rom. Minst én av
  dem kreves
- **Rom-presence**: rom med egen presence-sensor («rom i bruk») får en
  **Aktiv**-profil som varmer rommet når det er i bruk — fellesrom
  (stue, kjøkken) lar feltet stå tomt og får Dag hele dagen
- **Profiler per rom**: Borte / Natt / Aktiv / Dag med setpunkt og valgfri
  hvac-modus — justerbare som ±-kontroller direkte i dashboaret, også samlet
  per profil (én side per profil)
- **Manuell endring respekteres**: endrer du temp på termostaten, pauser
  styringen for rommet i konfigurerbar tid (pause-entitet per rom, standard
  2 timer), deretter gjenopprettes profilen. Justering av profiltemperatur
  (slidrene her) utløser aldri pause — det er kun direkte endring på den
  styrende entiteten som gjør det, og en aktiv pause kan nullstilles når som
  helst med rommets **Nullstill pause**-knapp
- **Override-bryter per rom og global** — PÅ = null automatikk. Rom-bryteren
  kan styres av en **ekstern entitet** (switch/input_boolean/binary_sensor,
  velges i rominnstillingene): entitet på = override på, og bryteren
  speiler tilstanden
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
3. **Rominnstillinger**: rom-presence («rom i bruk» → Aktiv; tom for
   fellesrom), profilsetpunkter, hvac-modus per profil og pause-varighet
   etter manuell endring.

## Profillogikk

Prioritet: **Override > Borte > Natt > Aktiv (rom i bruk) > Dag (basis)**

| Profil | Trigges av |
|---|---|
| Borte | Global presence-sensor er off/away |
| Natt | Søvn-sensor er på |
| Aktiv | Rommets egen presence-sensor («rom i bruk») er på |
| Dag | Basis — ingen av de over |

## Utvikling

```
dev/docker-compose.yml   → HA dev-instans på localhost:8124 (live-mount)
dev/e2e_m2.py, e2e_m3.py → E2E-verifikasjon mot dev-instansen
PLAN.md                  → beslutninger og milepæler
```

## Lisens

MIT — se [LICENSE](LICENSE).
