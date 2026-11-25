"""Fjern midlertidig DEV-DEBUG-patch fra containerens data_entry_flow.py."""
p = "/usr/src/homeassistant/homeassistant/helpers/data_entry_flow.py"
src = open(p).read()
block = '''        except Exception as err:
            __import__("logging").getLogger(__name__).exception("DEV-DEBUG flow init failed: %r", err)
            raise
'''
if "DEV-DEBUG" not in src:
    print("ingen patch funnet")
else:
    assert block in src, "patch-blokk ikke funnet"
    open(p, "w").write(src.replace(block, ""))
    print("DEV-DEBUG fjernet")
