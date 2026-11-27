"""Rydd tomme "Room Climate Override"-orphan-devices (identifiers room_climate:override)."""
import asyncio, json, os
import aiohttp

TOKEN = os.environ["HA_TOKEN"]


async def main():
    async with aiohttp.ClientSession() as s:
        async with s.ws_connect("http://localhost:8123/api/websocket") as ws:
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

            devs = (await cmd({"type": "config/device_registry/list"}))["result"]
            for d in devs:
                ids = d.get("identifiers") or []
                if ids and ids[0] == ["room_climate", "override"]:
                    r = await cmd({"type": "config/device_registry/remove",
                                   "device_id": d["id"]})
                    ok = r.get("success", False)
                    print("fjernet", d["id"][:10], "->", "OK" if ok else r.get("error"))

asyncio.run(main())
