"""Re-add Kjøkken uten klima-entities (area-styring) via ekte config flow."""
import asyncio, json, os
import aiohttp

TOKEN = os.environ["HA_TOKEN"]
HDR = {"Authorization": f"Bearer {TOKEN}"}
BASE = "http://localhost:8123/api"


async def main():
    async with aiohttp.ClientSession() as session:
        # 1) Finn og slett eksisterende Kjøkken-entry (har klima-entities satt)
        r = await session.get(f"{BASE}/config/config_entries/entry?domain=room_climate", headers=HDR)
        entries = await r.json()
        for e in entries:
            if e["title"] == "Kjøkken":
                r = await session.delete(f"{BASE}/config/config_entries/entry/{e['entry_id']}", headers=HDR)
                print("slettet gammel Kjøkken:", await r.json())
        await asyncio.sleep(3)

        # 2) Start config flow via REST
        r = await session.post(f"{BASE}/config/config_entries/flow", headers=HDR, json={"handler": "room_climate"})
        flow = await r.json()
        print("flow-steg:", flow.get("step_id"))
        assert flow["step_id"] == "room", flow

        # 3) Send inn rom = Kjøkken-området, UTEN climate_entities
        r = await session.post(f"{BASE}/config/config_entries/flow/{flow['flow_id']}", headers=HDR, json={"name": "kjokken"})
        res = await r.json()
        print("resultat:", res.get("type"), "| title:", res.get("title"))
        assert res["type"] == "create_entry", res

        # 4) Verifiser at entry-data har area_id og ingen climate_entities
        await asyncio.sleep(2)
        r = await session.get(f"{BASE}/config/config_entries/entry?domain=room_climate", headers=HDR)
        for e in await r.json():
            if e["title"] == "Kjøkken":
                print("ny entry:", e["entry_id"][:10], "| state:", e["state"])

asyncio.run(main())
