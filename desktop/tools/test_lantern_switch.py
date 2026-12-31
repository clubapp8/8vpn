"""Lantern data used up: order, alert, automatic switch, failure and return. PyQt6 offscreen, no cores."""
import os, sys, tempfile, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
tmp = tempfile.mkdtemp()
os.environ["XDG_CONFIG_HOME"] = os.environ["XDG_DATA_HOME"] = os.environ["LOCALAPPDATA"] = os.environ["APPDATA"] = tmp
import core
core.DATA_DIR = tmp
core.SETTINGS_FILE = os.path.join(tmp, "settings.json")
core.LANCORE_EXE = __file__          # "available"; nothing is started
import lantern_switch as ls, main, ui_lantern
from PyQt6.QtWidgets import QApplication

app = QApplication.instance() or QApplication([])
S, path = core.S, ui_lantern.switch_file()
all_routes = ["openrung", "warp", "psiphon_only"]

assert ls.used_up({"exhausted": True}) and ls.used_up({"enabled": True, "bytes_left": 0})
assert not ls.used_up({"enabled": True, "bytes_left": 1}) and not ls.used_up({"enabled": False})
assert ls.targets(S, all_routes) == []                       # off by default
S.set(lantern_auto_switch=True, lantern_auto_order="warp,x", lantern_auto_skip="psiphon_only")
assert ls.order(S) == ["warp", "openrung", "psiphon_only"] and ls.targets(S, all_routes) == ["warp", "openrung"]
assert ls.moved(S, "warp", "openrung") == "openrung,warp,psiphon_only"
assert ls.alert_due(path, 500, 100) and not ls.alert_due(path, 500, 499) and ls.alert_due(path, None, 500)
ls.clear_alert(path)

S.set(lantern_auto_return=True)
ls.mark_switched(path, "openrung", 1000, 10)
ls.mark_switched(path, "warp", 9000, 20)                     # the first return time stays
assert not ls.take_due(path, S, "warp", True, 1000) and ls.take_due(path, S, "warp", True, 1120)
assert not ls.take_due(path, S, "warp", True, 9999)          # only once
ls.mark_switched(path, "warp", None, 10)
assert not ls.take_due(path, S, "aether", True, 10 ** 9) and not ls.take_due(path, S, "warp", True, 10 ** 9)

# the window's part, with a controller that only records what happens
ctl = core.Controller()
win = main.MainWindow(ctl)
sw, events = win.switcher, []


def start():
    events.append(("start", S.route, ctl.one_attempt))
    ctl.failed = False
    ctl._cur, ctl.phase = core.Snapshot(S.d), "connecting"


def stop():
    events.append(("stop",))
    ctl.phase = "stopping"


ctl.start, ctl.stop = start, stop
ctl.lantern_other_routes = lambda: list(all_routes)
S.set(route="lantern", mode="proxy", lantern_auto_order="", lantern_auto_skip="")


def settle():
    """The old session ends; the app starts the next one."""
    ctl.phase = "idle"
    n = len(events)
    win.on_status("idle")
    end = time.time() + 3
    while len(events) == n and time.time() < end:
        app.processEvents()
        time.sleep(0.02)


used = {"event": "datacap", "enabled": True, "exhausted": True}
win.toggle()
ctl.phase = "connected"
ctl.lantern_quota.emit(used)
assert S.route == "openrung" and events[-1] == ("stop",) and sw.queue == ["warp", "psiphon_only"]
ctl.lantern_quota.emit(used)                                  # repeated while leaving: ignored
assert S.route == "openrung"
settle()
assert events[-1] == ("start", "openrung", False)
ctl.failed = True                                             # it cannot connect: the next one
settle()
assert S.route == "warp" and events[-1][:2] == ("start", "warp") and sw.queue == ["psiphon_only"]
ctl.phase = "connected"
win.on_status("connected")
assert sw.queue == []

# the data is renewed while connected on the other route; Lantern fails once, then back
ls._save(path, {"return_from": "warp", "return_at": 1})
sw.check_return()
assert S.route == "lantern" and sw.queue == ["warp"] and events[-1] == ("stop",)
ctl.failed = False
settle()
assert events[-1] == ("start", "lantern", True)
ctl.one_attempt, ctl.failed = False, True
settle()
assert events[-1][:2] == ("start", "warp") and sw.queue == []

# renewed while disconnected: Connect goes to Lantern
ctl.phase, ctl.failed = "idle", False
ls._save(path, {"return_from": "warp", "return_at": 1})
win.toggle()
assert events[-1] == ("start", "lantern", True)
win.toggle()                                                  # the person disconnects
assert sw.queue == []

# switch off: an alert with buttons, once per period
S.set(lantern_auto_switch=False, route="lantern", language="en")
ctl.phase = "idle"
ls.clear_alert(path)
win.toggle()
ctl.phase = "connected"
win.show()
ctl.lantern_quota.emit(used)
assert sw.sheet is not None and sorted(sw.sheet.buttons) == sorted(all_routes) and S.route == "lantern"
sw.sheet.buttons["psiphon_only"].click()
assert S.route == "psiphon_only" and events[-1] == ("stop",)
settle()
assert events[-1][:2] == ("start", "psiphon_only")

S.set(route="lantern", lantern_auto_switch=True)
ctl.phase = "idle"
for lang in ("fa", "en"):
    S.set(language=lang)
    win.settings.open_section("lantern")
S.set(lantern_auto_skip=",".join(all_routes))
win.settings.build()
print("OK")
