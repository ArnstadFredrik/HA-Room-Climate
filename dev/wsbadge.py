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
            await ws.send_json({"id": 2, "type": "lovelace/config", "url_path": "room-climate"})
            while True:
                m = json.loads((await ws.receive()).data)
                if m.get("id") == 2:
                    break
            for v in m["result"]["views"]:
                if v["path"] != "hjem":
                    print(v["title"], "badges:", json.dumps(v.get("badges"), ensure_ascii=False))
                    break


asyncio.run(main())
