import asyncio, json, os
import aiohttp

TOKEN = os.environ.get("HA_TOKEN", "")

async def main():
    async with aiohttp.ClientSession() as session:
        async with session.ws_connect("http://localhost:8123/api/websocket") as ws:
            await ws.receive()  # auth_required
            await ws.send_json({"type": "auth", "access_token": TOKEN})
            msg = await ws.receive()
            assert json.loads(msg.data)["type"] == "auth_ok", msg.data

            async def cmd(i, payload):
                await ws.send_json({"id": i, **payload})
                while True:
                    m = json.loads((await ws.receive()).data)
                    if m.get("id") == i:
                        return m

            devs = await cmd(2, {"type": "config/device_registry/list"})
            if "result" not in devs:
                print("RAW device response:", json.dumps(devs)[:300])
                return
            rc = [
                d
                for d in devs["result"]
                if d.get("identifiers")
                and d["identifiers"][0][0] == "room_climate"
            ]
            print("DEVICES:", [(d["name_by_user"] or d["name"], d["disabled_by"]) for d in rc])

            ents = await cmd(3, {"type": "config/entity_registry/list"})
            rc_ent = [e for e in ents["result"] if e.get("platform") == "room_climate"]
            print("ENTITIES:", [(e["entity_id"], "device-ok" if e.get("device_id") else "INGEN DEVICE") for e in rc_ent])

            dash = await cmd(4, {"type": "lovelace/dashboards/list"})
            print("DASHBOARDS:", [(d["url_path"], d["title"]) for d in dash["result"]])

asyncio.run(main())
