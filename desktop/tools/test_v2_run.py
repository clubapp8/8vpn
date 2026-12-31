"""V2Ray runtime (part 20): configs, automatic choice with one new delay test, the controller, and - with
SINGBOX=<path of sing-box> - a real run against a local Shadowsocks server."""
import base64, json, os, socket, subprocess, sys, tempfile, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
tmp = tempfile.mkdtemp()
os.environ["APPDATA"] = os.environ["LOCALAPPDATA"] = os.environ["XDG_DATA_HOME"] = os.environ["XDG_CONFIG_HOME"] = tmp
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import core, engine_v2ray as v2

core.DATA_DIR = tmp
core.SETTINGS_FILE = os.path.join(tmp, "settings.json")


def link(port, name, password="pw"):
    user = base64.urlsafe_b64encode(f"aes-128-gcm:{password}".encode()).decode().rstrip("=")
    return f"ss://{user}@127.0.0.1:{port}#{name}"


def snap(**kw):
    return core.Eff(core.Snapshot(dict(core.DEFAULTS, **kw)))


# ---- configs and route
a, b = link(1001, "a"), link(1002, "b")
nodes = [v2.node_of(a), v2.node_of(b)]
c, index = v2.run_config(5000, nodes)
assert c["route"]["final"] == "auto" and c["outbounds"][-1]["outbounds"] == ["n0", "n1"]
assert c["inbounds"][0]["listen"] == "127.0.0.1" and index["outbound"] == [0, 1] and "endpoints" not in c
assert v2.run_config(5000, nodes[:1])[0]["route"]["final"] == "n0"
c, _ = v2.test_config([1, 2], nodes)
assert [r["outbound"] for r in c["route"]["rules"]] == ["n0", "n1"]
s = snap(route="v2ray", socks_share=True)
assert core.mixed_port(s) and not core.http_on(s) and core.socks_bind(s) == "127.0.0.1"
assert core.helper_proxy(snap(hv_mode="v2ray")) == "v2ray"


# ---- controller: automatic mode tests again once, then tries the new choice
class Fake:
    def __init__(self):
        self.calls, self.alive = [], False

    def start(self, port, data):
        self.calls.append("start"); self.alive = True
        return True

    def stop(self): self.alive = False
    def skip_started(self): self.calls.append("skip")
    def connected(self): self.calls.append("ok")


store = core.v2_store()
store.update(lambda d: d.update(manual=[a, b]))
real = v2.probe, v2.rescan, v2.FIRST_LIMIT, v2.CONNECT_LIMIT, core.v2_core
v2.FIRST_LIMIT = v2.CONNECT_LIMIT = 0.05
fake = Fake()
state = {"tested": False}
core.v2_core = lambda log: fake
v2.rescan = lambda *x, **k: state.update(tested=True) or True
v2.probe = lambda *x, **k: 10 if state["tested"] else None
ctl = core.Controller()
ctl._sleep = lambda sec: time.sleep(0.01)
assert ctl._launch_v2ray(snap(route="v2ray")) and fake.calls == ["start", "skip", "start", "ok"], fake.calls
assert not ctl._v2_rescanned and ctl._core_dead(snap(route="v2ray", mode="proxy")) == ""
fake.alive = False
assert ctl._core_dead(snap(route="v2ray", mode="proxy")) == "r_core"
ctl._teardown()
assert ctl._v2 is None
ctl._v2_rescan_due, state["tested"], fake.calls = True, False, []
assert ctl._launch_v2ray(snap(route="v2ray")) and fake.calls == ["start", "ok"] and state["tested"]
# a hand-picked proxy is never replaced, and nothing usable is final
store.select(a)
state["tested"], fake.calls = False, []
assert not ctl._launch_v2ray(snap(route="v2ray")) and not state["tested"] and fake.calls == ["start", "skip"]
fake.start = lambda *x: False
try:
    ctl._launch_v2ray(snap(route="v2ray"))
    raise AssertionError("no error")
except core.Fatal as e:
    assert str(e) == "v2_err_empty"

# ---- helper: V2Ray on the helper port, then Aether
seen = []
ctl._launch_v2ray = lambda s: seen.append(("v2", s.socks_port)) or True
ctl._launch_aether = lambda s, fresh: seen.append(("aether", s.socks_port)) or True
assert ctl._launch_with_helper(snap(hv_mode="v2ray"), False)
assert seen == [("v2", core.AETHER_HV_PORT), ("aether", core.DEFAULTS["socks_port"])] and ctl._hv == "v2ray"
ctl._stop_helper()
v2.probe, v2.rescan, v2.FIRST_LIMIT, v2.CONNECT_LIMIT, core.v2_core = real

# ---- real sing-box
SINGBOX = os.environ.get("SINGBOX")
if not SINGBOX:
    print("OK (no SINGBOX: the real run was skipped)")
    sys.exit(0)


class H(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(204); self.end_headers()

    def log_message(self, *x): pass


def free():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


web = ThreadingHTTPServer(("127.0.0.1", 0), H)
threading.Thread(target=web.serve_forever, daemon=True).start()
v2.TEST_HOST, v2.TEST_PORT = "127.0.0.1", web.server_address[1]
v2.TEST_URL = f"http://127.0.0.1:{v2.TEST_PORT}/generate_204"
v2.TEST_TIMEOUT = 3.0
ss_port = free()
cfg = os.path.join(tmp, "server.json")
with open(cfg, "w") as f:
    json.dump({"log": {"level": "error"}, "inbounds": [{"type": "shadowsocks", "listen": "127.0.0.1",
               "listen_port": ss_port, "method": "aes-128-gcm", "password": "pw"}],
               "outbounds": [{"type": "direct"}]}, f)
server = subprocess.Popen([SINGBOX, "run", "-c", cfg], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
logs = []
box = v2.V2rayCore(SINGBOX, os.path.join(tmp, "real"), logs.append)
try:
    time.sleep(1)
    good, dead = link(ss_port, "good"), link(free(), "dead")
    refused = "ss://" + base64.urlsafe_b64encode(b"nope:pw").decode() + "@127.0.0.1:9#refused"
    batch = [(x, v2.node_of(x)) for x in (good, dead, refused) if v2.node_of(x)]
    result = box.measure(batch)
    assert result[good] >= 0 and result[dead] == -1, (result, logs)
    if refused in result:
        assert result[refused] == -1
    assert not os.path.exists(os.path.join(tmp, "real", "test.json"))

    port = free()
    assert box.start(port, v2.clean({"manual": [dead, good]})), logs
    ok = False
    for _ in range(40):
        ok = v2.probe(port, 3) is not None
        if ok:
            break
        time.sleep(0.5)
    assert ok, logs
    assert os.stat(box.config).st_mode & 0o77 == 0 or os.name == "nt"
    box.stop()
    assert not box.alive and not os.path.exists(box.config)

    st = v2.Store(os.path.join(tmp, "real"))
    st.update(lambda d: d.update(manual=[dead, good], delays={dead: 5}))
    assert v2.rescan(box, st) and st.load()["delays"][good] >= 0 and st.load()["delays"][dead] == -1

    steps = []
    t = v2.Tester(lambda: box, st, logs.append, steps.append)
    assert t.start()
    t.wait(30)
    assert steps == [(0, 2), (2, 2), None], (steps, logs)

    # the whole controller path, automatic mode
    core.SINGBOX_EXE = SINGBOX
    core.v2_store().update(lambda d: d.update(manual=[dead, good], selected=""))
    ctl = core.Controller()
    port = free()
    assert ctl._launch_v2ray(snap(route="v2ray", socks_port=port)), logs
    ctl._stop_v2()
    print("OK (with the real sing-box)")
finally:
    box.stop()
    server.kill()
    web.shutdown()
