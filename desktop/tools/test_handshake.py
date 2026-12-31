"""Handshake helper (--handshake-via) and exit country filter (--exit-loc): arguments and settings."""
import os, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import core

tmp = tempfile.mkdtemp()
core.DATA_DIR = tmp
core._pt_bin = lambda n: os.path.join(tmp, n)

def snap(**kw):
    return core.Snapshot(dict(core.DEFAULTS, **kw))

def args(**kw):
    return core.aether_args(snap(**kw), False)

def after(a, flag):
    return a[a.index(flag) + 1]

a = args(hv_mode="psiphon", hv_region="NL", carrier="h2", ip_version="6")
assert after(a, "--handshake-via") == "NL" and "--h3" in a and "--h2" not in a and "-4" in a
assert "--psiphon-bin" in a and "--psiphon-dir" in a and "--psiphon" not in a and "--exit-loc" not in a
for off in (dict(aether_ver="2.8.8"), dict(protocol="wg"), dict(protocol="gool_classic"),
            dict(route="aether_tor"), dict(route="psiphon_only"), dict(hv_mode="off")):
    assert "--handshake-via" not in args(**dict({"hv_mode": "psiphon"}, **off)), off
for proto in ("gool", "mim"):
    assert "--handshake-via" in args(hv_mode="psiphon", protocol=proto)

for route in ("aether_psiphon", "aether_tor"):
    for ver in ("2.5.0", "2.8.8"):
        assert after(args(route=route, aether_ver=ver, exit_loc="!IR"), "--exit-loc") == "!IR"
for route in ("aether", "psiphon_only", "tor_only"):
    assert "--exit-loc" not in args(route=route, exit_loc="!IR")

assert core.clean_exit_loc("de, nl") == "DE,NL" and core.clean_exit_loc("!ir") == "!IR"
assert core.clean_exit_loc("Iran") == "" and core.clean_exit_loc("!") == ""
s = snap(hv_mode="bogus", hv_region="x1", exit_loc="zzz")
s._sanitize()
assert (s.hv_mode, s.hv_region, s.exit_loc) == ("off", "DE", "")
print("OK")
