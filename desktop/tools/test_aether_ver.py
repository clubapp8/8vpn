"""aether_ver: defaults, migration of existing installs, per-version folders and arguments."""
import json, os, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import core

tmp = tempfile.mkdtemp()
core.DATA_DIR = tmp
core.SETTINGS_FILE = os.path.join(tmp, "settings.json")

assert core.Settings().aether_ver == "2.5.0"                       # new install
with open(core.SETTINGS_FILE, "w") as f:
    json.dump({"schema": 7, "language": "en"}, f)
assert core.Settings().aether_ver == "2.5.0"                       # existing install moves to 2.5.0 once
with open(core.SETTINGS_FILE, "w") as f:
    json.dump({"schema": 9, "aether_ver": "2.8.8"}, f)
assert core.Settings().aether_ver == "2.8.8"                       # a later choice of 2.8.8 stays
with open(core.SETTINGS_FILE, "w") as f:
    json.dump({"schema": 8, "aether_ver": "9"}, f)
assert core.Settings().aether_ver == "2.5.0"                       # invalid value

def args(ver, **kw):
    d = dict(core.DEFAULTS, aether_ver=ver, **kw)
    return core.aether_args(core.Snapshot(d), False)

def after(a, flag):
    return a[a.index(flag) + 1]

for ver, folder in (("2.5.0", "aether250"), ("2.8.8", "aether")):
    a = args(ver, route="aether_tor")
    assert after(a, "--config") == os.path.join(tmp, folder, "aether.toml")
    assert after(a, "--tor-dir") == os.path.join(tmp, folder, "tor")
    assert after(args(ver, route="psiphon_only"), "--psiphon-dir") == os.path.join(tmp, folder, "psiphon")
    assert core.aether_exe(core.Snapshot({"aether_ver": ver})).endswith(folder + core.EXE)

two = dict(sni_mode="custom", sni_list="a.com, b.com")
assert after(args("2.5.0", **two), "--masque-sni") == "a.com,b.com"
assert "--masque-sni-list" not in args("2.5.0", **two)
assert after(args("2.8.8", **two), "--masque-sni-list") == "a.com,b.com"
assert after(args("2.5.0", sni_mode="base"), "--masque-sni") == "www.cloudflare.com"
assert after(args("2.8.8", sni_mode="base"), "--masque-sni") == "base"

# the saved account is restored per version only
os.makedirs(os.path.join(tmp, "aether"))
open(os.path.join(tmp, "aether", "aether.toml"), "w").close()
core.identity_backup()
os.remove(os.path.join(tmp, "aether", "aether.toml"))
assert not core.identity_restore("2.5.0") and core.identity_restore("2.8.8")
print("OK")
