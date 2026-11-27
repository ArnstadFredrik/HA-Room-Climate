"""Legg til rom 'Teknisk' via ekte flow; inspiser entiteter + tilstand."""
import asyncio, json, os
import aiohttp

TOKEN = os.environ["HA_TOKEN"]
HDR = {"Authorization": f"Bearer {TOKEN}"}
BASE = "http://localhost:8123/api"


async def main():
    async with aiohttp.ClientSession() as session:
        # Finn teknisk-området
        r = await session.get(f"{BASE}/config/config_entries/flow", headers=HDR)
        # Slett eksisterende Teknisk-entries (re-kjør)
        r = await session.get(f"{BASE}/config/config_entries/entry?domain=room_climate", headers=HDR)
        for e in await r.json():
            if e["title"] == "Teknisk":
                await session.delete(f"{BASE}/config/config_entries/entry/{e['entry_id']}", headers=HDR)
        await asyncio.sleep(3)

        # start flow
        r = await session.post(f"{BASE}/config/config_entries/flow", headers=HDR, json={"handler": "room_climate"})
        flow = await r.json()
        assert flow["type"] == "form", flow
        opts = flow["data_schema"][0]["selector"]["select"]["options"]
        teknisk = next((o["value"] for o in opts if o["value"] == "teknisk"), None) or next(
            (o["value"] for o in opts if "teknisk" in o["label"].lower()), None)
        print("velger område:", teknisk)
        r = await session.post(f"{BASE}/config/config_entries/flow/{flow['flow_id']}",
                               headers=HDR, json={"name": teknisk, "climate_entities": []})
        res = await r.json()
        print("resultat:", res.get("type"), "| tittel:", res.get("title"))
        await asyncio.sleep(6)

        # Inspiser nye entiteter og tilstandene deres (ws for registry)
        async with session.ws_connect(f"{BASE.replace('http://', 'ws://').replace('/api', '')}/api/websocket") as ws:
            await ws.receive()
            await ws.send_json({"type": "auth", "access_token": TOKEN})
            msg = json.loads((await ws.receive()).data)
            assert msg["type"] == "auth_ok"
            await ws.send_json({"id": 2, "type": "config/entity_registry/list"})
            while True:
                m = json.loads((await ws.receive()).data)
                if m.get("id") == 2:
                    break
            reg = m["result"]
        entry_id = res["result"]["entry_id"] if isinstance(res.get("result"), dict) else res.get("entry_id")
        new_ents = [e for e in reg if e.get("config_entry_id") == entry_id]
        for e in new_ents:
            print("REG:", e["entity_id"], "| hidden:", e.get("hidden_by"))
        r = await session.get(f"{BASE}/states", headers=HDR)
        states = {s["entity_id"]: s for s in await r.json()}
        for e in new_ents:
            s = states.get(e["entity_id"])
            print("STATE:", e["entity_id"], "->", s["state"] if s else "FINNES IKKE I STATE MACHINE")

asyncio.run(main())
