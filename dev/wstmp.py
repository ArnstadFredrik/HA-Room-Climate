"""Re-add Kjøkken uten klima-entities (area-styring) via ekte config flow."""
import asyncio, json, os
import aiohttp

TOKEN = os.environ["HA_TOKEN"]


async def main():
    async with aiohttp.ClientSession() as session:
        async with session.ws_connect("http://localhost:8123/api/websocket") as ws:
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

            # Slett eksisterende Kjøkken-entry
            ents = await cmd({"type": "config/entity_registry/list"})
            numbers = [e for e in ents["result"] if e["entity_id"].startswith("number.kjokken")]
            old_entry = numbers[0]["config_entry_id"] if numbers else None
            if old_entry:
                await ws.send_json({"id": 100, "type": "call_service",
                                    "domain": "config", "service": "",
                                    "target": {}}) if False else None
            print(" gammel entry:", old_entry)

asyncio.run(main())
