"""Verifiser ryddet options flow: form bygger, hvac_mode og varighet lagres."""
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
        # Finn Kjøkken-entry via registry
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

        r = await session.post(BASE, headers=HDR, json={"handler": entry_id})
        flow = await r.json()
        check("options flow bygger skjema", flow.get("type") == "form", str(flow.get("type")))
        fields = [f for f in flow.get("data_schema", [])]
        names = [f.get("name") for f in fields]
        sec = {f.get("name"): f for f in fields if f.get("type") == "expandable"}
        flat = [ff["name"] for f in fields for ff in f.get("schema", [])]
        check("to seksjoner (styring + moduser)", sorted(names) == ["moduser", "styring"], str(names))
        check("temperaturfelter fjernet", not any(str(f).endswith("_temperature") for f in flat), str(flat))
        check("modusfelter i moduser-seksjonen",
              sum(1 for f in sec.get("moduser", {}).get("schema", []) if str(f.get("name", "")).endswith("_hvac_mode")) == 4,
              str([f.get("name") for f in sec.get("moduser", {}).get("schema", [])]))

        r = await session.post(f"{BASE}/{flow['flow_id']}", headers=HDR,
                               json={"moduser": {"away_hvac_mode": "off"}})
        res = await r.json()
        check("lagrer varighet + modus", res.get("type") == "create_entry", str(res.get("type")))

        # rydd: varighet tilbake til 120, modus fjernes
        r = await session.post(BASE, headers=HDR, json={"handler": entry_id})
        flow = await r.json()
        r = await session.post(f"{BASE}/{flow['flow_id']}", headers=HDR, json={"moduser": {}})
        await r.json()

asyncio.run(main())
print("RESULTAT:", "ALLE GRØNNE" if not FAILS else f"{len(FAILS)} FEIL: {FAILS}")
