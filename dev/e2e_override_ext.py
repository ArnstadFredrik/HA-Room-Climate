"""E2E: ekstern override-entitet (options room_override_external)."""
import asyncio, json, os
import aiohttp

TOKEN = os.environ["HA_TOKEN"]
HDR = {"Authorization": f"Bearer {TOKEN}"}
FLOW = "http://localhost:8123/api/config/config_entries/options/flow"
FAILS = []


def check(name, cond, detail=""):
    print(("OK  " if cond else "FEIL") + f" {name}" + (f" — {detail}" if detail else ""))
    if not cond:
        FAILS.append(name)


async def main():
    async with aiohttp.ClientSession(headers=HDR) as s:
        async with s.ws_connect("ws://localhost:8123/api/websocket") as ws:
            await ws.receive()
            await ws.send_json({"type": "auth", "access_token": TOKEN})
            await ws.receive()
            await ws.send_json({"id": 2, "type": "config/entity_registry/list"})
            while True:
                m = json.loads((await ws.receive()).data)
                if m.get("id") == 2:
                    break
            ent = next(e for e in m["result"]
                       if e["entity_id"].startswith("number.kjokken")
                       and str(e.get("unique_id", "")).endswith("_away_temperature"))
            entry_id = ent["config_entry_id"]

        ext = "input_boolean.ext_override"
        ov_switch = "switch.kjokken_override"
        status_eid = "sensor.kjokken_status"

        async def state(eid):
            async with s.get(f"http://localhost:8123/api/states/{eid}") as r:
                return (await r.json())["state"]

        async def tog(eid, svc):
            async with s.post(f"http://localhost:8123/api/services/{eid.split('.')[0]}/{svc}",
                              json={"entity_id": eid}) as r:
                await r.read()
            await asyncio.sleep(2)

        # Full options-dict (options erstatter HELE diction)
        async def options(data):
            r = await s.post(FLOW, json={"handler": entry_id})
            flow = await r.json()
            r = await s.post(f"{FLOW}/{flow['flow_id']}", json=data)
            res = await r.json()
            check(f"options: {list(data.keys())}", res.get("type") == "create_entry", str(res.get("errors", "")))
            await asyncio.sleep(2)

        await options({"styring": {"presence_entity": "input_boolean.rom_i_bruk",
                                  "daynight_entity": "input_boolean.sove",
                                  "room_override_external": ext}})

        # 1: baseline — ingenting overstyrer → borte
        check("utgang borte", await state(status_eid) == "borte", await state(status_eid))

        # 2: ekstern på → override
        await tog(ext, "turn_on")
        check("ekstern på → override", await state(status_eid) == "override", await state(status_eid))
        check("bryteren speiler ekstern (på)", await state(ov_switch) == "on", await state(ov_switch))

        # 3: ekstern av → tilbake til borte
        await tog(ext, "turn_off")
        check("ekstern av → borte", await state(status_eid) == "borte", await state(status_eid))
        check("bryteren av igjen", await state(ov_switch) == "off", await state(ov_switch))

        # 4: rombryteren på → override
        await tog(ov_switch, "turn_on")
        check("bryter på → override", await state(status_eid) == "override")
        # 5: bryter av + ekstern på → fortsatt override (aggregat)
        await tog(ext, "turn_on")
        st = await state(ov_switch)
        await tog(ov_switch, "turn_off")
        check("ekstern på + bryter avsatt → fortsatt override",
              await state(status_eid) == "override", await state(status_eid))
        check("bryteren viser på (ekstern styrer)", await state(ov_switch) == "on")
        await tog(ext, "turn_off")
        check("ekstern og bryter av → borte", await state(status_eid) == "borte")

asyncio.run(main())
print("RESULTAT:", "ALLE GRØNNE" if not FAILS else f"{len(FAILS)} FEIL: {FAILS}")
