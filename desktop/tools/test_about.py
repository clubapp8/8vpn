"""About page (part 25): it builds in both languages, and the versions and credits match the build."""
import os, re, sys, tempfile
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
tmp = tempfile.mkdtemp()
os.environ["APPDATA"] = os.environ["LOCALAPPDATA"] = os.environ["XDG_DATA_HOME"] = os.environ["XDG_CONFIG_HOME"] = tmp
ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, ROOT)
import core
core.DATA_DIR = tmp
core.SETTINGS_FILE = os.path.join(tmp, "settings.json")
from PyQt6.QtWidgets import QApplication, QLabel
import main

for wf in ("windows", "linux"):
    # CI moves desktop/ to the repository root; in the source tree .github/ is one level above it
    gh = os.path.join(ROOT, ".github")
    if not os.path.isdir(gh):
        gh = os.path.join(ROOT, "..", ".github")
    with open(os.path.join(gh, "workflows", wf + ".yml"), encoding="utf-8") as f:
        assert re.search(r'FXCORE_VERSION: "([^"]+)"', f.read()).group(1) == core.FXCORE_VERSION, wf

app = QApplication([])
win = main.MainWindow(core.Controller())
for lang in ("en", "fa"):
    core.S.set(language=lang)
    win.about.build()
    text = "\n".join(x.text() for x in win.about.findChildren(QLabel))
    for wanted in (core.VERSION, core.FXCORE_VERSION, "2.5.0 / 2.8.8", "quic-go", "radiance", "openrung", "zxing-cpp"):
        assert wanted in text, (lang, wanted)
    licence = main.L("license_text")
    assert all(x in licence for x in ("radiance", "connectcore", "quic-go", "zxing-cpp")), lang
print("about OK")
