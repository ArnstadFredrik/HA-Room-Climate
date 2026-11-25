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
            v = next(v for v in m["result"]["views"] if v["path"] == "kjokken")
            for sec in v["sections"]:
                for c in sec["cards"]:
                    if c["type"] == "heading" and c.get("heading") == "Styring":
                        nxt = sec["cards"][sec["cards"].index(c) + 1]
                        print("STYRING-KORT:", json.dumps(nxt, ensure_ascii=False))


asyncio.run(main())
