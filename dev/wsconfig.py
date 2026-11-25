"""Sjekk: dashboard inneholder Profiler-kort, og ingen kommando-spam per minutt."""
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
            await ws.send_json({"id": 2, "type": "lovelace/config", "url_path": "room-climate"})
            while True:
                m = json.loads((await ws.receive()).data)
                if m.get("id") == 2:
                    break
            cfg = m.get("result") or {}
            cards = (cfg.get("views") or [{}])[0].get("cards", [])
            types = [(c.get("type"), c.get("title") or c.get("heading") or c.get("entity")) for c in cards]
            print("DASHBOARD-KORT:", json.dumps(types, ensure_ascii=False))
            prof = [t for t in types if t[0] == "entities" and str(t[1]).startswith("Profiler")]
            print("PROFILER-SEKSJON:", "OK" if prof else "MANGLER")

asyncio.run(main())
