"""OpenRung interface (part 12): location button, picker and Settings -> OpenRung. Needs PyQt6 (offscreen)."""
import json, os, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
tmp = tempfile.mkdtemp()
os.environ["XDG_CONFIG_HOME"] = os.environ["XDG_DATA_HOME"] = os.environ["LOCALAPPDATA"] = os.environ["APPDATA"] = tmp
import core
core.DATA_DIR = tmp
core.SETTINGS_FILE = os.path.join(tmp, "settings.json")
core.ORCORE_EXE = os.path.join(tmp, "nothing")
import engine_openrung, main, ui_openrung
from PyQt6.QtWidgets import QApplication

app = QApplication.instance() or QApplication([])
S = core.S
data = core.openrung_dir()
os.makedirs(data)
with open(os.path.join(data, "relays.json"), "w") as f:
    json.dump({"custom_broker": "", "relays": [
        {"id": "r1", "label": "Alpha", "country": "Germany", "country_code": "DE", "city": "Berlin", "class": "x"},
        {"id": "r2", "label": "Beta", "country": "Netherlands", "country_code": "NL"}]}, f)
engine_openrung.add_recent(data, "NL", "gone")

win = main.MainWindow(core.Controller())
for route in ("openrung", "aether_openrung"):
    S.set(route=route)
    win.home.refresh()

picked = []
sheet = ui_openrung.LocationSheet(win, win.ctl, "", "", lambda c, r: picked.append((c, r)))
texts = lambda: [w.text_value for w in sheet.rows if isinstance(w, ui_openrung.Row)]
assert len(texts()) == 4 and not any("Alpha" in t for t in texts())      # auto, 1 recent, 2 countries
sheet.toggle("DE")
assert any("Alpha" in t and "Berlin" in t for t in texts())
sheet.search.setText("nether")
assert len(texts()) == 2
sheet.search.setText("")
next(w for w in sheet.rows if getattr(w, "text_value", "").startswith("Alpha")).click()
assert picked == [("DE", "r1")]
S.set(or_country="DE", or_relay="r1")
assert "Alpha" in ui_openrung.choice_text("DE", "r1", engine_openrung.cached_relays(data))
sheet.loaded(False)
assert not sheet.status.isHidden() and sheet.refresh_btn.isEnabled()

for lang in ("fa", "en"):
    S.set(language=lang, or_broker="https://b.example")
    win.settings.open_section("openrung")
    ui_openrung.LocationSheet(win, win.ctl, "DE", "r1", lambda c, r: None)
print("OK")
