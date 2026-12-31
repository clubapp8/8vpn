"""Handshake helpers OpenRung / Lantern / Tor / Firefox and "stop the helper after connecting": arguments, start
order, teardown and the panel. Cores are replaced by fakes; nothing is started."""
import os, sys, tempfile
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
tmp = tempfile.mkdtemp()
os.environ["APPDATA"] = os.environ["XDG_DATA_HOME"] = os.environ["XDG_CONFIG_HOME"] = os.environ["HOME"] = tmp
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import core

core.DATA_DIR = tmp
core.SETTINGS_FILE = os.path.join(tmp, "settings.json")

def snap(**kw):
    return core.Eff(core.Snapshot(dict(core.DEFAULTS, **kw)))

# ---- arguments
for mode in ("openrung", "lantern", "tor", "firefox"):
    s = snap(hv_mode=mode, upstream="socks5://10.0.0.1:1")
    a = core.aether_args(s, False)
    assert a[a.index("--handshake-via") + 1] == f"socks5://127.0.0.1:{core.AETHER_HV_PORT}", mode
    assert "--upstream" not in a and "--psiphon-bin" not in a and "--h3" in a
    assert core.helper_proxy(s) == mode and core.inner_ports(s) == {core.AETHER_HV_PORT}
    assert core.helper_proxy(snap(hv_mode=mode, protocol="wg")) == ""
    s._b._sanitize()
    assert s.hv_mode == mode
a = core.aether_args(snap(hv_mode="psiphon", upstream="socks5://10.0.0.1:1"), False)
assert "--upstream" in a and core.helper_proxy(snap(hv_mode="psiphon")) == ""

# ---- start order, with every launcher faked
class Proc:
    def __init__(self): self.dead = False
    def poll(self): return 0 if self.dead else None

class Core:
    alive = True

def controller(fail=""):
    c, calls = core.Controller(), []
    def aether(s, fresh):
        name = "tor" if s.route == "tor_only" else "main"
        calls.append((name, s.socks_port, s.hv_mode))
        c._aether = Proc()
        return fail != name
    def run(name, attr):
        def f(s, *a):
            calls.append((name, s.socks_port) + tuple(a))
            setattr(c, attr, Core())
            return fail != name
        return f
    c._launch_aether = aether
    c._run_lantern = run("lantern", "_lantern")
    c._launch_openrung = run("openrung", "_or")
    c._launch_firefox = run("firefox", "_fx")
    c._stop_lantern = lambda: setattr(c, "_lantern", None)
    c._stop_or = lambda: setattr(c, "_or", None)
    c._stop_fx = lambda: setattr(c, "_fx", None)
    c._kill = lambda p: setattr(p, "dead", True)
    c._sleep = lambda sec: None
    return c, calls

hv = core.AETHER_HV_PORT
ATTR = {"lantern": "_lantern", "openrung": "_or", "firefox": "_fx", "tor": "_hv_tor"}
for mode, attr in ATTR.items():
    for stop_after in (False, True):
        for answers in (True, False):
            core.socks_get = lambda *a, **k: (10, "") if answers else None
            c, calls = controller()
            s = snap(hv_mode=mode, hv_stop_after=stop_after, lantern_hs_server="tag1")
            assert c._launch_core(s, False)
            assert [x[0] for x in calls] == [mode, "main"] and calls[0][1] == hv, calls
            assert calls[1][1] == s.socks_port and calls[1][2] == mode
            if mode == "lantern":
                assert calls[0][2:] == ("tag1", "lantern_hs")
            stopped = stop_after and answers
            h = getattr(c, attr)
            assert (c._hv == "") == stopped
            assert (h is None or getattr(h, "dead", False)) == stopped, (mode, stop_after, answers)
            assert not c._helper_dead()
            if not stopped:   # a helper that exits while it should run means the link is lost
                if mode == "tor":
                    h.dead = True
                else:
                    setattr(c, attr, None)
                assert c._helper_dead()
    # a helper that fails never starts the main Aether; a failing main Aether is reported
    c, calls = controller(fail=mode)
    assert not c._launch_core(snap(hv_mode=mode), False) and [x[0] for x in calls] == [mode]
    c, calls = controller(fail="main")
    assert not c._launch_core(snap(hv_mode=mode), False)
    c._teardown()
    assert c._hv == "" and c._hv_tor is None and c._aether is None and getattr(c, attr) is None

# Psiphon and off start Aether only
for mode in ("psiphon", "off"):
    c, calls = controller()
    assert c._launch_core(snap(hv_mode=mode), False) and [x[0] for x in calls] == ["main"]

# ---- panel
from PyQt6.QtWidgets import QApplication, QVBoxLayout, QWidget
app = QApplication.instance() or QApplication([])
import main
from core import S

class Win:
    ctl = core.Controller()

def panel(**kw):
    S.d.update(dict(core.DEFAULTS, **kw))
    w = QWidget()
    lay = QVBoxLayout(w)
    main.helper_fields(lay.addWidget, Win(), lambda **k: None)
    return w

titles = lambda w: [r.lab.text() for r in w.findChildren(main.SwitchRow)]
for lang in ("fa", "en"):
    for mode in core.HELPER_MODES:
        w = panel(hv_mode=mode, language=lang, tor_bridges="custom")
        assert (main.L("helper_stop_after") in titles(w)) == (mode not in ("off", "psiphon")), mode
        assert bool(w.findChildren(main.BridgeEditor)) == (mode == "tor")
        assert bool(w.findChildren(main.FxCountryRow)) == (mode == "firefox")
print("OK")
