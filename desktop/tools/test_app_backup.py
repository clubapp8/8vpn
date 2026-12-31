"""Full backup (part 24): the file layout, Android's key names and types, restoring and merging."""
import json, os, sys, tempfile
tmp = tempfile.mkdtemp()
os.environ["APPDATA"] = os.environ["LOCALAPPDATA"] = os.environ["XDG_DATA_HOME"] = os.environ["XDG_CONFIG_HOME"] = tmp
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import core
core.DATA_DIR = tmp
core.SETTINGS_FILE = os.path.join(tmp, "settings.json")
import app_backup as B
import engine_v2ray
import fx_backup_crypto as C

D = core.DEFAULTS

# every setting is either written under Android's name or kept for the computer
mapped = {ours for keys in B.STORES.values() for ours, _ in keys.values()} | {"or_country", "or_relay"}
assert not set(D) - mapped - set(B.DESKTOP_ONLY) - {"schema"}, set(D) - mapped - set(B.DESKTOP_ONLY)
assert mapped <= set(D)


def changed():
    d = dict(D)
    d.update(language="en", theme="light", mode="proxy", route="aether_openrung", protocol="wg", max_tries=7,
             socks_port=2080, warp_engine="go", warp_ech=True, or_country="DE", or_relay="r1", or_refresh_hours=6,
             lantern_auto_switch=True, lantern_auto_order="warp,openrung,psiphon_only", lantern_hs_server="tag-1",
             autostart=True, auto_connect=True, split_mode="include", split_apps="chrome.exe", hide_on_close=True)
    return d


proxies = engine_v2ray.clean({"manual": ["ss://a"], "selected": "ss://b", "sorted": True, "delays": {"ss://a": 5},
                              "subs": [{"url": "https://x/s", "name": "n", "updated": 5, "links": ["ss://b"]}]})
blob = B.export(changed(), "secret1", True, b"PK\x03\x04zip", proxies, [("DE", "r1"), ("NL", "")])
assert blob.startswith(b"8VPNCF1") and not C.is_encrypted(blob)      # not taken for a Firefox-only backup
assert B.open_backup(blob, "wrong12") is None
assert B.open_backup(blob[:-1], "secret1") is None
assert B.open_backup(C.encrypt(b"PK\x03\x04zip", "secret1"), "secret1") is None
for bad in (b'[]', b'{"format":"other"}', b'{"format":"8vpn-backup"}', b'{"format":"8vpn-backup","v2ray":{}}'):
    assert B.open_backup(C.encrypt(bad, "secret1", B.MAGIC), "secret1") is None, bad
try:
    B.export(dict(D), "123")
    raise SystemExit("a short password was accepted")
except ValueError:
    pass

c = B.open_backup(blob, "secret1")
assert c.firefox == b"PK\x03\x04zip"
assert c.proxies["manual"] == ["ss://a"] and c.proxies["selected"] == "ss://b" and c.proxies["delays"] == {}
assert B.recents(c) == [("DE", "r1"), ("NL", "")]

# Android's names, types and enum spellings
p = c.prefs
assert set(p) == {"settings", "warp", "openrung", "lantern", "lantern_hs"}
s = p["settings"]
assert s["route"] == {"t": "s", "v": "AETHER_OPENRUNG"} and s["protocol"] == {"t": "s", "v": "WIREGUARD"}
assert s["vpnMode"] == {"t": "b", "v": False} and s["autoStart"] == {"t": "b", "v": True}
assert s["maxTries"] == {"t": "i", "v": 7} and "splitMode" not in s and "schema" not in s
assert p["openrung"]["choice"] == {"t": "s", "v": "DE|r1"}
assert p["openrung"]["refresh_hours"] == {"t": "i", "v": 6}
assert p["lantern"]["auto_switch_order"]["v"] == "WARP,OPENRUNG,PSIPHON_ONLY"
assert p["lantern_hs"]["server"]["v"] == "tag-1" and "auto_switch" not in p["lantern_hs"]

# computer -> computer: everything comes back
back = B.settings_changes(c, D)
want = changed()
assert {k: back[k] for k in back if back[k] != want[k]} == {}
assert set(back) == set(D) - {"schema"}

# only the parts that were chosen are written
c = B.open_backup(B.export(dict(D), "secret1", False, None, proxies), "secret1")
assert c.prefs is None and c.firefox is None and B.settings_changes(c, D) == {}


def phone(prefs, desktop=None):
    root = {"format": B.FORMAT, "version": 2, "prefs": prefs}
    return B.open_backup(C.encrypt(json.dumps(root).encode(), "secret1", B.MAGIC), "secret1")


# a phone's file: saved parts replace ours, other stores and our own switches stay
e = lambda t, v: {"t": t, "v": v}
got = B.settings_changes(phone({"settings": {
    "route": e("s", "PSIPHON_ONLY"), "protocol": e("s", "GOOL"), "autoStart": e("b", False),
    "splitMode": e("s", "include"), "splitApps": e("set", ["org.telegram.messenger"]),
    "tunEngine": e("s", "hev"), "dynamicColor": e("b", True)}}), D)
assert got["route"] == "psiphon_only" and got["protocol"] == "gool" and got["scan"] == D["scan"]
for k in B.DESKTOP_ONLY + ("warp_engine", "or_country", "lantern_server"):
    assert k not in got, k

# wrong types and unusable values fall back to the default; huge numbers are bounded
got = B.settings_changes(phone({"settings": {
    "maxTries": e("s", "9"), "pingFails": e("i", True), "tunMtu": e("i", 10 ** 12), "scan": e("s", "zzz"),
    "protocol": e("s", "NOPE"), "language": "fa", "psiphonRegion": e("s", "../..")},
    "openrung": {"choice": e("s", "zzzz|-bad"), "refresh_hours": e("i", 6)}}), D)
assert got["max_tries"] == D["max_tries"] and got["ping_fails"] == D["ping_fails"] and got["mtu"] == 9000
assert got["scan"] == D["scan"] and got["protocol"] == D["protocol"] and got["language"] == D["language"]
assert got["psiphon_region"] == D["psiphon_region"] and got["or_country"] == "" and got["or_relay"] == ""
S = core.Settings()
S.set(**got)
assert S.route == "aether"

# V2Ray proxies are merged, none is lost
store = engine_v2ray.Store(os.path.join(tmp, "v"))
store.update(lambda d: dict(d, manual=["ss://mine"], selected="ss://mine",
                            subs=[{"url": "https://x/s", "name": "mine", "updated": 1, "links": ["ss://c"]}]))
incoming = dict(proxies, subs=proxies["subs"] + [{"url": "https://y/s", "name": "", "updated": 2, "links": ["ss://d"]}])
m = B.merge_proxies(store, incoming)
assert m["manual"] == ["ss://mine", "ss://a"] and m["selected"] == "ss://mine"
assert [(x["url"], x["name"]) for x in m["subs"]] == [("https://x/s", "mine"), ("https://y/s", "")]
assert B.merge_proxies(store, incoming) == m

path = os.path.join(tmp, "f")
open(path, "wb").write(blob)
assert B.read_file(path) == blob and B.read_file(path + "no") is None
print("app backup OK")
