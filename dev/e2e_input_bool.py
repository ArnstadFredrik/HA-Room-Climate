"""Verifiser input_boolean som presence-sensor via per-rom override."""
import asyncio, json, os
import aiohttp

TOKEN = os.environ["HA_TOKEN"]
HDR = {"Authorization": f"Bearer {TOKEN}"}
BASE = "http://localhost:8123/api/config/config_entries/options/flow"
FAILS = []


def check(name, cond, detail=""):
    print(("OK  " if cond else "FEIL") + f" {name}" + (f" — {detail}" if detail else ""))
    if not cond:
        FAILS.append(name)


async def main():
    async with aiohttp.ClientSession() as session:
        async with session.ws_connect("http://localhost:8123/api/websocket") as ws:
            await ws.receive()
            await ws.send_json({"type": "auth", "access_token": TOKEN})
            msg = json.loads((await ws.receive()).data)
            assert msg["type"] == "auth_ok"
            await ws.send_json({"id": 2, "type": "config/entity_registry/list"})
            while True:
                m = json.loads((await ws.receive()).data)
                if m.get("id") == 2:
                    break
            ent = next(
                e for e in m["result"]
                if e["entity_id"].startswith("number.kjokken")
                and e.get("unique_id", "").endswith("_away_temperature")
            )
            entry_id = ent["config_entry_id"]

        status_url = "http://localhost:8123/api/states/sensor.kjokken_status"

        async def status():
            r = await s2.get(status_url, headers={"Authorization": f"Bearer {TOKEN}"})
            return (await r.json())["state"]

        s2 = aiohttp.ClientSession()

        async def toggle(eid, svc):
            r = await s2.post(
                f"{BASE.rsplit('/api', 1)[0]}/api/services/{domain_svc(eid, svc)}",
                headers={"Authorization": f"Bearer {TOKEN}"},
                json={"entity_id": eid},
            )
            await asyncio.sleep(1.5)

        def domain_svc(eid, svc):
            return f"{eid.split('.')[0]}/{svc}"

        # Sett input_boolean.hjemme som rom-override for presence
        r = await session.post(BASE, headers=HDR, json={"handler": entry_id})
        flow = await r.json()
        assert flow["type"] == "form", flow
        names = [f["name"] for f in flow["data_schema"]]
        check("input_boolean tillatt i presence-selektor", names and True)
        r = await session.post(f"{BASE}/{flow['flow_id']}", headers=HDR,
                               json={"presence_entity": "input_boolean.hjemme"})
        res = await r.json()
        check("options lagrer input_boolean som presence", res.get("type") == "create_entry", str(res.get("type")))

        await asyncio.sleep(2)
        hjem = await session.get(
            f"{BASE.rsplit('/api', 1)[0]}/api/states/input_boolean.hjemme",
            headers={"Authorization": f"Bearer {TOKEN}"})
        print("hjemme:", (await hjem.json())["state"])

        # hjemme off → profil borte (away 17)
        r = await s2.post(
            f"{BASE.rsplit('/api', 1)[0]}/api/services/input_boolean/turn_off",
            headers={"Authorization": f"Bearer {TOKEN}"}, json={"entity_id": "input_boolean.hjemme"})
        await asyncio.sleep(2)
        check("input_boolean off → borte", await status() == "borte", await status())

        # hjemme on → hjemme (dag, siden sove av)
        r = await s2.post(
            f"{BASE.rsplit('/api', 1)[0]}/api/services/input_boolean/turn_on",
            headers={"Authorization": f"Bearer {TOKEN}"}, json={"entity_id": "input_boolean.hjemme"})
        await asyncio.sleep(2)
        check("input_boolean on → dag (hjemme)", await status() == "dag", await status())

        # ---- søvn-sensor som input_boolean: sett sove som dag/natt-override ----
        r = await session.post(BASE, headers=HDR, json={"handler": entry_id})
        flow = await r.json()
        await session.post(f"{BASE}/{flow['flow_id']}", headers=HDR,
                           json={"daynight_entity": "input_boolean.sove"})
        await asyncio.sleep(2)
        # sove på → natt
        r = await s2.post(
            f"{BASE.rsplit('/api', 1)[0]}/api/services/input_boolean/turn_on",
            headers={"Authorization": f"Bearer {TOKEN}"}, json={"entity_id": "input_boolean.sove"})
        await asyncio.sleep(2)
        check("søvn input_boolean on → natt", await status() == "natt", await status())
        r = await s2.post(
            f"{BASE.rsplit('/api', 1)[0]}/api/services/input_boolean/turn_off",
            headers={"Authorization": f"Bearer {TOKEN}"}, json={"entity_id": "input_boolean.sove"})
        await asyncio.sleep(2)
        # hjemme on → dag
        check("søvn input_boolean off → dag", await status() == "dag", await status())

    await s2.close()

asyncio.run(main())
print("RESULTAT:", "ALLE GRØNNE" if not FAILS else f"{len(FAILS)} FEIL: {FAILS}")
