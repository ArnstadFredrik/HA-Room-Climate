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

        # Sett sensorer: presence = rom_i_bruk (rom i bruk → Aktiv),
        # søvn = input_boolean.sove (på = natt). Begge input_boolean.
        r = await session.post(BASE, headers=HDR, json={"handler": entry_id})
        flow = await r.json()
        assert flow["type"] == "form", flow
        r = await session.post(f"{BASE}/{flow['flow_id']}", headers=HDR,
                               json={"styring": {"presence_entity": "input_boolean.rom_i_bruk",
                                          "daynight_entity": "input_boolean.sove"}})
        res = await r.json()
        check("options lagrer input_boolean-sensorer", res.get("type") == "create_entry", str(res.get("type")))
        await asyncio.sleep(2)

        await asyncio.sleep(2)
        hjem = await session.get(
            f"{BASE.rsplit('/api', 1)[0]}/api/states/input_boolean.hjemme",
            headers={"Authorization": f"Bearer {TOKEN}"})
        print("hjemme:", (await hjem.json())["state"])

        # Robusthet: simulerings-automatiseringa toggler hjemme/sove på
        # minutt 0/30/45 — slå den av under testen.
        r = await session.post(
            f"{'http://localhost:8123'}/api/services/input_boolean/turn_off",
            headers=HDR, json={"entity_id": "input_boolean.simulering"})
        await asyncio.sleep(0.5)

        # 1: hjemme off (global borte) + rom i bruk → borte vinner
        r = await s2.post(
            f"{BASE.rsplit('/api', 1)[0]}/api/services/input_boolean/turn_off",
            headers={"Authorization": f"Bearer {TOKEN}"}, json={"entity_id": "input_boolean.hjemme"})
        r = await s2.post(
            f"{BASE.rsplit('/api', 1)[0]}/api/services/input_boolean/turn_on",
            headers={"Authorization": f"Bearer {TOKEN}"}, json={"entity_id": "input_boolean.rom_i_bruk"})
        await asyncio.sleep(2)
        check("global borte vinner over rom i bruk", await status() == "borte", await status())

        # 2: hjemme on + rom ikke i bruk + sove av → dag (basis)
        r = await s2.post(
            f"{BASE.rsplit('/api', 1)[0]}/api/services/input_boolean/turn_on",
            headers={"Authorization": f"Bearer {TOKEN}"}, json={"entity_id": "input_boolean.hjemme"})
        r = await s2.post(
            f"{BASE.rsplit('/api', 1)[0]}/api/services/input_boolean/turn_off",
            headers={"Authorization": f"Bearer {TOKEN}"}, json={"entity_id": "input_boolean.rom_i_bruk"})
        await asyncio.sleep(2)
        check("dag er basis → dag", await status() == "dag", await status())

        # 3: rom i bruk + sover → aktiv (aktiv slår ut natt)
        r = await s2.post(
            f"{BASE.rsplit('/api', 1)[0]}/api/services/input_boolean/turn_on",
            headers={"Authorization": f"Bearer {TOKEN}"}, json={"entity_id": "input_boolean.rom_i_bruk"})
        r = await s2.post(
            f"{BASE.rsplit('/api', 1)[0]}/api/services/input_boolean/turn_on",
            headers={"Authorization": f"Bearer {TOKEN}"}, json={"entity_id": "input_boolean.sove"})
        await asyncio.sleep(2)
        check("rom i bruk + sover → aktiv", await status() == "aktiv", await status())

        # 4: rom i bruk av + sover → natt
        r = await s2.post(
            f"{BASE.rsplit('/api', 1)[0]}/api/services/input_boolean/turn_off",
            headers={"Authorization": f"Bearer {TOKEN}"}, json={"entity_id": "input_boolean.rom_i_bruk"})
        await asyncio.sleep(2)
        check("ikke i bruk + sover → natt", await status() == "natt", await status())

        # 5: rom i bruk av + våken → dag
        r = await s2.post(
            f"{BASE.rsplit('/api', 1)[0]}/api/services/input_boolean/turn_off",
            headers={"Authorization": f"Bearer {TOKEN}"}, json={"entity_id": "input_boolean.sove"})
        await asyncio.sleep(2)
        check("ikke i bruk + våken → dag", await status() == "dag", await status())

        # rydd: rom i bruk av + hjemme av (ren utgangstilstand for m2/m3)
        r = await s2.post(
            f"{BASE.rsplit('/api', 1)[0]}/api/services/input_boolean/turn_off",
            headers={"Authorization": f"Bearer {TOKEN}"}, json={"entity_id": "input_boolean.rom_i_bruk"})
        r = await s2.post(
            f"{BASE.rsplit('/api', 1)[0]}/api/services/input_boolean/turn_off",
            headers={"Authorization": f"Bearer {TOKEN}"}, json={"entity_id": "input_boolean.hjemme"})
        await asyncio.sleep(1)
        check("input_boolean-sensorer i bruk for rommet", await status() in ("dag", "borte", "natt"), await status())

    await s2.close()

asyncio.run(main())
print("RESULTAT:", "ALLE GRØNNE" if not FAILS else f"{len(FAILS)} FEIL: {FAILS}")
