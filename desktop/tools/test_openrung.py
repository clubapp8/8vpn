"""OpenRung: command line, events, settings per route, and the controller with a fake orcore."""
import os, sys, tempfile, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
tmp = tempfile.mkdtemp()
os.environ["XDG_CONFIG_HOME"] = os.environ["XDG_DATA_HOME"] = os.environ["LOCALAPPDATA"] = tmp
import core, engine_openrung as eo

a = eo.core_args("d", "sb", 1819)
assert a == ["connect", "-data-dir", "d", "-sing-box", "sb", "-port", "1819"]
assert eo.core_args("d", "sb", 1, "127.0.0.1:1823", True)[-3:] == ["-upstream", "127.0.0.1:1823", "-prefer-ipv4"]

lines = []
c = eo.OpenRungCore("x", "y", tmp, lines.append)
c.on_line('{"event":"status","status":"connected","relay":"DE 1"}')
assert c.ready and lines[-1] == "OpenRung: connected DE 1"
c.on_line('{"event":"status","status":"connecting"}')
assert not c.ready
c.on_line("orcore: boom")
assert lines[-1] == "orcore: boom"
assert eo.log_line("+0000 INFO inbound/mixed[in]: connection") == "" and eo.log_line("ERROR x") == "ERROR x"
open(os.path.join(tmp, "singbox-1.json"), "w").close()
eo.clean_configs(tmp)
assert not os.path.exists(os.path.join(tmp, "singbox-1.json"))

def snap(**kw):
    return core.Snapshot(dict(core.DEFAULTS, **kw))

# exit choice and settings on the command line
assert eo.core_args("d", "sb", 1, country="DE")[-2:] == ["-country", "DE"]
a = eo.core_args("d", "sb", 1, country="DE", relay="r1", broker="https://b.example")
assert a[-4:] == ["-relay", "r1", "-broker", "https://b.example"] and "-country" not in a
assert eo.valid_broker("") and eo.valid_broker("https://b.example/x") and eo.valid_broker("http://127.0.0.1:8")
for bad in ("b.example", "http://b.example", "https://u@b.example", "https://", "https://a b", "https://h:x"):
    assert not eo.valid_broker(bad), bad
S = core.S
S.set(or_country=" de ", or_relay="-bad", or_broker="nope", or_refresh_hours=5)
assert (S.or_country, S.or_relay, S.or_broker, S.or_refresh_hours) == ("DE", "", "", 24)
S.set(or_country="")

# relay list cache, fallback to the country, recents
text = '{"relays":[{"id":"r1","label":"A","country":"Germany","country_code":"de","city":"B","class":"x"}]}'
relays = eo.parse_relays(text)
assert relays[0]["country_code"] == "DE" and eo.parse_relays("{}") == [] and eo.parse_relays("x") == []
assert eo.resolve("DE", "r1", relays) == ("DE", "r1") and eo.resolve("DE", "gone", relays) == ("DE", "")
assert eo.resolve("DE", "r1", []) == ("DE", "r1")
rd = os.path.join(tmp, "rec")
for cc in ("DE", "NL", "FR", "US", "SE", "NL"):
    eo.add_recent(rd, cc, "")
eo.add_recent(rd, "", "")
assert eo.recents(rd) == [("NL", ""), ("SE", ""), ("US", ""), ("FR", "")]
assert eo.is_stale(rd, 24)

for route in ("openrung", "aether_openrung"):
    s = snap(route=route, socks_share=True, http_share=True, mode="proxy", system_proxy=True)
    assert core.socks_bind(s) == "127.0.0.1" and not core.http_on(s) and core.exit_port(s) == s.socks_port
    assert [r[0] for r in core.share_entries(s)] == ["socks", "http"]
    assert core.singbox_config(s)["dns"]["servers"][0]["type"] == "https"
assert core.inner_ports(snap(route="aether_openrung")) == {core.AETHER_FX_PORT}
assert core.inner_ports(snap(route="openrung")) == set()
assert "orcore" + core.EXE in core.CORE_PROCS and "orcore" + core.EXE in core.HELPER_PROCS

# controller + fake orcore (needs a script that can be executed directly, so not on Windows)
if os.name != "nt":
    fake = os.path.join(tmp, "orcore")
    with open(fake, "w") as f:
        f.write(f"""#!{sys.executable}
import json, os, signal, socket, sys, time
a = sys.argv
d = a[a.index("-data-dir") + 1]
port = int(a[a.index("-port") + 1]) if "-port" in a else 0
if "connect" in a: open(os.path.join(d, "singbox-fake.json"), "w").close()   # "list" writes no config
l = socket.socket(); l.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1); l.bind(("127.0.0.1", port)); l.listen(8)
if "list" in a:
    if "-upstream" in a: sys.exit(1)          # the first way fails, the direct one works
    print('{{"relays":[{{"id":"r1","label":"A","country":"Germany","country_code":"DE"}}]}}'); sys.exit(0)
if "-relay" in a:
    print(json.dumps(dict(event="status", status="failed", error="down")), flush=True); sys.exit(1)
signal.signal(signal.SIGTERM, lambda *x: (open(os.path.join(d, "term"), "w").close(), sys.exit(0)))
print(json.dumps(dict(event="status", status="connected", relay="fake")), flush=True)
time.sleep(30)
""")
    os.chmod(fake, 0o755)
    sb = os.path.join(tmp, "sing-box")
    open(sb, "w").close()
    core.ORCORE_EXE, core.SINGBOX_EXE = fake, sb
    data = os.path.join(core.DATA_DIR, "openrung")
    ctl = core.Controller()
    s = core.Eff(snap(route="openrung", mode="proxy", system_proxy=False, socks_port=18199, free_ports=False))
    assert ctl._bring_up(s, False) and ctl._or.ready and ctl._core_dead(s) == ""
    ctl._teardown()
    assert ctl._or is None and os.path.exists(os.path.join(data, "term"))
    assert not os.path.exists(os.path.join(data, "singbox-fake.json"))
    assert ctl._core_dead(s) == "r_core"

    # list: every way is tried; the cache remembers which broker it came from
    assert eo.refresh_relays(fake, rd, "", ("127.0.0.1:1", None), lambda m: None)
    assert eo.cached_relays(rd)[0]["id"] == "r1" and not eo.is_stale(rd, 6) and eo.is_stale(rd, 6, "https://other")

    # a chosen relay that is down falls back to its country; the choice itself is kept
    ctl.logs.clear()
    s = core.Eff(snap(route="openrung", mode="proxy", system_proxy=False, socks_port=18197, or_country="DE",
                      or_relay="r1"))
    assert ctl._launch_openrung(s) and ctl._or.ready
    assert any("-relay r1" in x for x in ctl.logs) and any("-country DE" in x for x in ctl.logs)
    assert eo.recents(data) == [("DE", "r1")]
    ctl._stop_or()

    # aether_openrung: Aether (faked) first, then orcore with it as upstream
    calls = []
    class Alive:
        def poll(self): return None
    def fake_aether(inner, fresh):
        calls.append((inner.route, inner.socks_port))
        ctl._aether = Alive()
        return True
    ctl._launch_aether = fake_aether
    s = core.Eff(snap(route="aether_openrung", mode="proxy", system_proxy=False, socks_port=18198))
    assert ctl._launch_core(s, False) and calls == [("aether", core.AETHER_FX_PORT)]
    assert any("-upstream 127.0.0.1:%d" % core.AETHER_FX_PORT in x for x in ctl.logs)
    ctl._stop_or()
    ctl._aether = None
print("OK")
