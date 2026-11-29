"""Probe: dump relevante states + options for å forklare natt-profil."""
import json, os, asyncio
import aiohttp

TOKEN = os.environ["HA_TOKEN"]
HDR = {"Authorization": f"Bearer {TOKEN}"}

async def main():
    out = {}
    async with aiohttp.ClientSession() as s:
        async with s.ws_connect("ws://localhost:8123/api/websocket") as ws:
            await ws.receive()
            await ws.send_json({"type": "auth", "access_token": TOKEN})
            await ws.receive()
            for i, (t, p) in enumerate([
                ("config/entity_registry/list", None),
                ("config/config_entries/list", None),
            ], start=10):
                await ws.send_json({"id": i, "type": t})
                while True:
                    m = json.loads((await ws.receive()).data)
                    if m.get("id") == i:
                        break
                if m.get("success"):
                    out[t] = m["result"]
        async with s.get("http://localhost:8123/api/states", headers=HDR) as r:
            states = {x["entity_id"]: x for x in await r.json()}
        for eid in ("input_boolean.hjemme", "input_boolean.sove", "input_boolean.rom_i_bruk",
                    "binary_sensor.noen_hjemme", "binary_sensor.sove", "sensor.kjokken_status",
                    "climate.kjokken"):
            x = states.get(eid)
            out[eid] = {"state": x["state"], "attrs": {k: v for k, v in x["attributes"].items()
                        if k in ("friendly_name", "profil", "profil_navn", "rom")} if x else None}
        status = states["sensor.kjokken_status"]
        print("status:", status["state"], json.dumps(status["attributes"], ensure_ascii=False))
        ents = {e["entity_id"]: e for e in out["config/entity_registry/list"]}
        kjokken = next(e for e in out["config/entity_registry/list"]
                       if e["entity_id"].startswith("number.kjokken")
                       and str(e.get("unique_id", "")).endswith("_away_temperature"))
        eid = kjokken["config_entry_id"]
        # (options-dump hopper over — ikke kritisk for reproduksjonen)
        for k in ("input_boolean.rom_i_bruk", "input_boolean.sove", "input_boolean.hjemme",
                  "binary_sensor.noen_hjemme", "binary_sensor.sove"):
            x = states.get(k)
            print(k, "->", x["state"] if x else "MANGLER")

        async def tog(eid, svc):
            domain = eid.split(".")[0]
            async with s.post(f"http://localhost:8123/api/services/{domain}/{svc}",
                              headers=HDR, json={"entity_id": eid}) as r:
                await r.read()
            await asyncio.sleep(2)

        async def stat():
            async with s.get("http://localhost:8123/api/states/sensor.kjokken_status", headers=HDR) as r:
                return (await r.json())["state"]

        print("--- sekvens: rom on -> rom off (global hjemme on) ---")
        await tog("input_boolean.hjemme", "turn_on")
        print("etter hjemme on:", await stat())
        await tog("input_boolean.rom_i_bruk", "turn_on")
        print("etter rom on:", await stat())
        await tog("input_boolean.rom_i_bruk", "turn_off")
        print("etter rom off (sove=off):", await stat())
        await tog("input_boolean.hjemme", "turn_off")
        print("utgang:", await stat())

asyncio.run(main())
