import asyncio, json, os
import aiohttp

TOKEN = os.environ.get("HA_TOKEN", "")

async def main():
    async with aiohttp.ClientSession() as session:
        async with session.ws_connect("http://localhost:8123/api/websocket") as ws:
            await ws.receive()
            await ws.send_json({"type": "auth", "access_token": TOKEN})
            msg = await ws.receive()
            assert json.loads(msg.data)["type"] == "auth_ok", msg.data

            async def cmd(i, payload):
                await ws.send_json({"id": i, **payload})
                while True:
                    m = json.loads((await ws.receive()).data)
                    if m.get("id") == i:
                        return m

            lst = await cmd(2, {"type": "lovelace/dashboards/list"})
            item = next((d for d in lst["result"] if d["url_path"] == "room-climate"), None)
            if item is None:
                print("fant ikke room-climate i dashboards-listen")
                return
            print("sletter dashboard-item:", item["id"], item["url_path"])
            res = await cmd(3, {"type": "lovelace/dashboards/delete", "dashboard_id": item["id"]})
            print("delete-resultat:", res.get("success"), res.get("error"))

asyncio.run(main())
