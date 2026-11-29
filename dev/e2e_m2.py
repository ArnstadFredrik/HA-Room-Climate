"""E2E-verifikasjon M2/M2b: profiler → dedup-is set_temperature, i ekte HA-instans."""
import asyncio, json, os
import aiohttp

TOKEN = os.environ.get("HA_TOKEN", "")
FAILS = []


def check(name, cond, detail=""):
    print(("OK  " if cond else "FEIL") + f" {name}" + (f" — {detail}" if detail else ""))
    if not cond:
        FAILS.append(name)


async def main():
    async with aiohttp.ClientSession() as session:
        async with session.ws_connect("http://localhost:8123/api/websocket") as ws:
            await ws.receive()
            await ws.send_json({"type": "auth", "access_token": TOKEN})
            msg = json.loads((await ws.receive()).data)
            assert msg["type"] == "auth_ok", msg.data
            mid = [0]

            async def cmd(payload):
                mid[0] += 1
                await ws.send_json({"id": mid[0], **payload})
                while True:
                    m = json.loads((await ws.receive()).data)
                    if m.get("id") == mid[0]:
                        if not m.get("success"):
                            raise RuntimeError(f"{payload}: {m.get('error')}")
                        return m

            async def state(eid):
                r = await cmd({"type": "get_states"})
                return next((s for s in r["result"] if s["entity_id"] == eid), None)

            async def call(domain, service, data):
                payload = {
                    "type": "call_service",
                    "domain": domain,
                    "service": service,
                    "target": {"entity_id": data.pop("entity_id")},
                }
                if data:
                    payload["service_data"] = data
                await cmd(payload)

            # Målrett Kjøkken-entry via entity-registry (kan være flere rom)
            ents = await cmd({"type": "config/entity_registry/list"})
            away_num = next(
                e
                for e in ents["result"]
                if e["entity_id"].startswith("number.kjokken")
                and e.get("unique_id", "").endswith("_away_temperature")
            )
            entry_id = away_num["config_entry_id"]
            numbers = {
                e["unique_id"].rsplit("_", 2)[-2]: e["entity_id"]
                for e in ents["result"]
                if e.get("config_entry_id") == entry_id
                and e["entity_id"].startswith("number.")
            }
            print("number-entiteter:", numbers)
            check("4 profil-entiteter + pause-entitet opprettet", len(numbers) == 5)

            # override_duration = 1 min via pause-entiteten (ikke options flow)
            pause_num = next(
                (
                    e["entity_id"]
                    for e in ents["result"]
                    if e.get("config_entry_id") == entry_id
                    and e.get("unique_id", "").endswith("_pause_duration")
                ),
                None,
            )
            numbers["pause"] = pause_num
            check("pause-entitet opprettet", pause_num is not None)
            await call("number", "set_value", {"entity_id": pause_num, "value": 1.0})

            async def temp():
                return (await state("climate.kjokken"))["attributes"]["temperature"]

            # 1: endre Borte til 15.0 → skal sette temperatur umiddelbart
            await call("number", "set_value", {"entity_id": numbers["away"], "value": 15.0})
            await asyncio.sleep(1.5)
            t = await temp()
            check("away-slider 15.0 → climate følger", t == 15.0, f"temp={t}")

            # 2: hjemme-presence on + sove av → dag-profil er nå basis (21.0)
            await call("input_boolean", "turn_on", {"entity_id": "input_boolean.hjemme"})
            await asyncio.sleep(1.5)
            t = await temp()
            check("dag-profil (basis) → 21.0", t == 21.0, f"temp={t}")

            # 3: natt-profil (sove on) → default 18.0
            await call("input_boolean", "turn_on", {"entity_id": "input_boolean.sove"})
            await asyncio.sleep(1.5)
            t = await temp()
            check("natt-profil → 18.0", t == 18.0, f"temp={t}")

            # 4: override-skjerming — hjemme off gir away, men override blokkerer
            await call("switch", "turn_on", {"entity_id": "switch.room_climate_override"})
            await call("input_boolean", "turn_off", {"entity_id": "input_boolean.hjemme"})
            await asyncio.sleep(1.5)
            t = await temp()
            check("override-bryter stopper styring", t == 18.0, f"temp={t}")

            # 5: override av → away-profil 15.0
            await call("switch", "turn_off", {"entity_id": "switch.room_climate_override"})
            await asyncio.sleep(1.5)
            t = await temp()
            check("override av → away 15.0", t == 15.0, f"temp={t}")

            # 6: manuell endring respekteres, og pausen utløper etter 1 min
            await call("climate", "set_temperature", {"entity_id": "climate.kjokken", "temperature": 25.0})
            await asyncio.sleep(2.5)
            t = await temp()
            check("manuell endring står (pause aktiv)", t == 25.0, f"temp={t}")
            await asyncio.sleep(70)
            t = await temp()
            check("pause utløpt → away 15.0 gjenopprettes", t == 15.0, f"temp={t}")

            # 7: rydd opp — utgangstilstand
            await call("number", "set_value", {"entity_id": numbers["away"], "value": 17.0})
            await asyncio.sleep(1)
            await call("input_boolean", "turn_off", {"entity_id": "input_boolean.sove"})
            await asyncio.sleep(1.5)
            t = await temp()
            print("utgangstilstand: noen_hjemme=off, sove=off, away-temp=17.0, climate.kjokken =", t)

asyncio.run(main())
print("RESULTAT:", "ALLE GRØNNE" if not FAILS else f"{len(FAILS)} FEIL: {FAILS}")
