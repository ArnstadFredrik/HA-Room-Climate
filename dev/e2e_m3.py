"""E2E-verifikasjon M3: pause ved manuell endring + override per rom."""
import asyncio, json, os
import aiohttp

TOKEN = os.environ["HA_TOKEN"]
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
            assert msg["type"] == "auth_ok"
            mid = [0]

            async def cmd(payload):
                mid[0] += 1
                await ws.send_json({"id": mid[0], **payload})
                while True:
                    m = json.loads((await ws.receive()).data)
                    if m.get("id") == mid[0]:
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

            r = await session.get(
                "http://localhost:8123/api/config/config_entries/entry?domain=room_climate",
                headers={"Authorization": f"Bearer {TOKEN}"},
            )
            ents = await cmd({"type": "config/entity_registry/list"})
            # Finn room_climate-entry-en som eier Kjøkkenets profilslidere
            number = next(
                e
                for e in ents["result"]
                if e["entity_id"].startswith("number.kjokken")
                and e.get("unique_id", "").endswith("_home_temperature")
            )
            entry_id = number["config_entry_id"]
            room_ov = next(
                e["entity_id"]
                for e in ents["result"]
                if e.get("config_entry_id") == entry_id
                and e["entity_id"].startswith("switch.")
                and e["unique_id"].endswith("_override")
            )

            # --- A: override_duration = 1 min via ekte options flow (REST) ---
            hdr = {"Authorization": f"Bearer {TOKEN}"}
            base = "http://localhost:8123/api/config/config_entries/options/flow"
            r = await session.post(base, headers=hdr, json={"handler": entry_id})
            flow = await r.json()
            assert flow["type"] == "form", flow
            r = await session.post(f"{base}/{flow['flow_id']}", headers=hdr, json={"override_duration": 1})
            res = await r.json()
            check("options flow: override_duration=1", res.get("type") == "create_entry", str(res)[:120])

            async def temp():
                return (await state("climate.kjokken"))["attributes"]["temperature"]

            # --- B: utgangstilstand — borte-profil (noen hjemme = off) ---
            await call("input_boolean", "turn_off", {"entity_id": "input_boolean.hjemme"})
            await call("input_boolean", "turn_off", {"entity_id": "input_boolean.sove"})
            await asyncio.sleep(2)
            t = await temp()
            check("utgang: away-profil 17.0", t == 17.0, f"temp={t}")

            # --- C: manuell endring → pause, ingen gjenoppretting ---
            await call("climate", "set_temperature", {"entity_id": "climate.kjokken", "temperature": 25.0})
            await asyncio.sleep(3)
            t = await temp()
            check("manuell 25.0 står (pause aktiv)", t == 25.0, f"temp={t}")

            # --- D: pause utløper etter 1 min → profilen gjenopprettes ---
            await asyncio.sleep(70)
            t = await temp()
            check("pause utløpt → tilbake til 17.0", t == 17.0, f"temp={t}")

            # --- E: per-rom override blokkerer profilendring ---
            await call("switch", "turn_on", {"entity_id": room_ov})
            await call("input_boolean", "turn_on", {"entity_id": "input_boolean.hjemme"})
            await asyncio.sleep(3)
            t = await temp()
            check("rom-override blokkerer hjemme-profil", t == 17.0, f"temp={t}")

            # --- F: rom-override av → hjemme-profil 21.0 ---
            await call("switch", "turn_off", {"entity_id": room_ov})
            await asyncio.sleep(3)
            t = await temp()
            check("rom-override av → hjemme 21.0", t == 21.0, f"temp={t}")

            # --- G: rydd opp — utgangstilstand ---
            await call("input_boolean", "turn_off", {"entity_id": "input_boolean.hjemme"})
            await asyncio.sleep(2)
            r = await session.post(base, headers=hdr, json={"handler": entry_id})
            flow = await r.json()
            r = await session.post(f"{base}/{flow['flow_id']}", headers=hdr, json={"override_duration": 120})
            t = await temp()
            print("utgangstilstand: hjemme=off, override_duration=120, temp =", t)

asyncio.run(main())
print("RESULTAT:", "ALLE GRØNNE" if not FAILS else f"{len(FAILS)} FEIL: {FAILS}")
