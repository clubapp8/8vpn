"""WARP interface (part 9): home card, quick options, Settings -> WARP and registration. Needs PyQt6 (offscreen)."""
import os, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
tmp = tempfile.mkdtemp()
os.environ["XDG_CONFIG_HOME"] = os.environ["XDG_DATA_HOME"] = os.environ["LOCALAPPDATA"] = os.environ["APPDATA"] = tmp
import core
core.DATA_DIR = tmp
core.SETTINGS_FILE = os.path.join(tmp, "settings.json")
import main, ui_warp
from PyQt6.QtWidgets import QApplication

app = QApplication.instance() or QApplication([])
S = core.S
S.set(route="aether")
win = main.MainWindow(core.Controller())
win.home.set_family("warp")
assert S.route == "warp" and not ui_warp.needs_device()     # Aether engine: nothing to register
win.home.open_warp_settings()
assert win.settings.section == "warp"
S.set(warp_engine="go")
assert ui_warp.needs_device()
for engine in ("go", "aether"):
    S.set(warp_engine=engine, warp_ech=True)
    win.home.refresh()
    win.settings.build()

# the connect button registers first, and does not start a connection
S.set(warp_engine="go")
started = []
win.warp_reg.start = lambda: started.append(1)
win.toggle()
assert started == [1] and win.ctl.phase == "idle"
del win.warp_reg.start

# registration with a missing core ends with an error and a usable button
core.WARPCORE_EXE = os.path.join(tmp, "nothing")
win.warp_reg._work()
QApplication.processEvents()
assert not win.warp_reg.busy and win.warp_reg.error

os.makedirs(os.path.dirname(ui_warp.device_file()), exist_ok=True)
with open(ui_warp.device_file(), "w") as f:
    f.write("{}")
assert not ui_warp.needs_device()
win.home.refresh()
win.settings.build()
ui_warp.forget_device()
ui_warp.forget_device()
assert ui_warp.needs_device()
print("OK")
