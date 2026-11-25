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
            views = m["result"]["views"]
            print("VISNINGER:", [(v["title"], v["type"], v["path"]) for v in views])
            for v in views:
                secs = v.get("sections", [])
                cards = [c["type"] for sec in secs for c in sec.get("cards", [])]
                print(f"  {v['title']}: {len(secs)} seksjoner, kort: {cards}")
            tile = next(
                (
                    c
                    for v in views
                    if v["path"] == "hjem"
                    for sec in v["sections"]
                    for c in sec["cards"]
                    if c["type"] == "tile"
                ),
                None,
            )
            print("TILE:", json.dumps(tile, ensure_ascii=False))


asyncio.run(main())
