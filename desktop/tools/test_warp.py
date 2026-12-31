"""WARP tab (part 8): settings, arguments of both engines, TCP-only TUN rule, and the controller with a fake warpcore."""
import os, re, socket, stat, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
tmp = tempfile.mkdtemp()
os.environ["XDG_CONFIG_HOME"] = os.environ["XDG_DATA_HOME"] = os.environ["LOCALAPPDATA"] = tmp
import core, engine_warp

core.DATA_DIR = tmp
core._pt_bin = lambda n: os.path.join(tmp, n)

def snap(**kw):
    return core.Snapshot(dict(core.DEFAULTS, route="warp", **kw))

def after(a, flag):
    return a[a.index(flag) + 1]

def aether(**kw):
    s = core.Eff(snap(**kw))
    s.over(**engine_warp.aether_overrides(s, core.sni_names))
    return core.aether_args(s, False)

# defaults, as on Android: Aether 2.5.0, MASQUE over HTTP/2, www.chess.com, Chrome preset
a = aether(aether_ver="2.8.8", protocol="wg", hv_mode="psiphon", sni_mode="auto", scan="turbo")
assert after(a, "--protocol") == "masque" and "--h2" in a and after(a, "--masque-sni") == "www.chess.com"
assert after(a, "--scan") == "balanced" and "--handshake-via" not in a and "--psiphon" not in a
assert "identity250" not in " ".join(a) and "aether250" in after(a, "--config") and "--tls-ciphers" in a
assert "--ech" not in a and "--fragment" not in a and "--opener" not in a
a = aether(warp_transport="h3", warp_opener="quic-v2", warp_fragment=True, warp_ech=True, warp_sni="a.com, b.com",
           extra_args="--foo")
assert "--h3" in a and after(a, "--opener") == "quic-v2" and "--fragment" not in a and after(a, "--ech") == "auto"
assert after(a, "--masque-sni") == "a.com,b.com" and "--foo" in a
assert "--masque-sni" not in aether(warp_sni="auto")

# the presets are the ones in the Android source (when the reference tree is next to desktop/)
kt = os.path.join(os.path.dirname(__file__), "..", "..", "android-ref", "app", "src", "main", "java", "app", "vpn8", "WarpAether.kt")
if os.path.isfile(kt):
    src = open(kt, encoding="utf-8").read()
    for name, flags in engine_warp.PRESETS.items():
        for value in flags:
            if not value.startswith("--") and len(value) < 40:
                assert value in src.replace('" +\n', "").replace(" ", "") or value.split(":")[0] in src, (name, value)

# warpcore command line
a = engine_warp.core_args(snap(), "c.json", "127.0.0.1:1819")
assert after(a, "--http") == "h2" and after(a, "--scan") == "balanced" and "--ip" not in a and "--http-proxy" not in a
a = engine_warp.core_args(snap(warp_scan="ironclad", warp_ip="dual", warp_endpoint="1.2.3.4:443"), "c", "b", "h:1")
assert after(a, "--scan") == "thorough" and after(a, "--ip") == "dual" and after(a, "--http-proxy") == "h:1"
assert after(a, "--endpoint") == "1.2.3.4:443"

s = snap(warp_engine="x", warp_sni="bad name!", warp_endpoint="nohost", warp_ip="7")
s._sanitize()
assert (s.warp_engine, s.warp_sni, s.warp_endpoint, s.warp_ip) == ("aether", "", "", "4")
assert core.active_label(snap()) == "WARP · Aether · MASQUE" and core.active_label(snap(warp_engine="go")) == "WARP · MASQUE"

def udp_rejects(route):
    rules = core.singbox_config(core.Snapshot(dict(core.DEFAULTS, route=route)))["route"]["rules"]
    return sum(1 for r in rules if r == {"network": "udp", "action": "reject"})

assert udp_rejects("warp") == 1 and udp_rejects("aether") == 0 and udp_rejects("tor_only") == 1

# controller + fake warpcore (needs a script that can be executed directly, so not on Windows)
if os.name != "nt":
    fake = os.path.join(tmp, "warpcore")
    with open(fake, "w") as f:
        f.write(f"""#!{sys.executable}
import socket, sys, time
if sys.argv[1] == "register":
    open(sys.argv[3], "w").write("{{}}"); sys.exit(0)
h, p = sys.argv[sys.argv.index("--bind") + 1].rsplit(":", 1)
s = socket.socket(); s.bind((h, int(p))); s.listen()
print("WARPCORE_READY", flush=True)
time.sleep(60)
""")
    os.chmod(fake, 0o755)
    core.WARPCORE_EXE = fake
    x = socket.socket(); x.bind(("127.0.0.1", 0)); port = x.getsockname()[1]; x.close()
    c = core.Controller()
    s = snap(warp_engine="go", mode="proxy", system_proxy=False, socks_port=port, free_ports=False)
    try:
        c._bring_up(s, False); raise AssertionError("must ask for registration")
    except core.Fatal as e:
        assert str(e) == "warp_err_no_identity"
    cfg = engine_warp.config_path(tmp)
    assert engine_warp.register(fake, cfg) == "" and os.path.isfile(cfg)
    assert c._bring_up(s, False) and c._core_dead(s) == ""
    c._aether.kill(); c._aether.wait()
    assert c._core_dead(s) == "r_core"
    c._aether = None

# default engine goes through the Aether launcher with the overrides
c = core.Controller()
seen = []
c._launch_aether = lambda inner, fresh: seen.append((inner.route, inner.aether_ver, inner.protocol)) or True
assert c._launch_core(snap(aether_ver="2.8.8"), False) and seen == [("aether", "2.5.0", "masque")]
print("OK")
