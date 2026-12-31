"""Section resets and "All ... settings" (part 22). The reset logic needs no Qt; the page part runs with
offscreen Qt and is reported as skipped where PyQt6 is missing."""
import os, sys, tempfile
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
tmp = tempfile.mkdtemp()
os.environ["APPDATA"] = os.environ["LOCALAPPDATA"] = os.environ["XDG_DATA_HOME"] = os.environ["XDG_CONFIG_HOME"] = tmp
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import core
core.DATA_DIR = tmp
core.SETTINGS_FILE = os.path.join(tmp, "settings.json")
import i18n
import settings_reset as sr

# every key exists, has its text, and is in one section only
keys = [k for _t, ks, _n in sr.SECTIONS.values() for k in ks]
assert len(keys) == len(set(keys)) and set(keys) <= set(core.DEFAULTS)
assert {k for k in core.DEFAULTS if k.startswith("warp_")} == set(sr.SECTIONS["warp"][1])
for title, _ks, note in sr.SECTIONS.values():
    for k in (title, note, "reset_section_warn", "reset_done", "core_all_settings"):
        assert not k or (k in i18n.T["en"] and k in i18n.T["fa"]), k

# a reset puts back its own keys and nothing else
CHANGED = {"protocol": "wg", "aether_ver": "2.8.8", "max_tries": 9, "warp_engine": "go", "warp_scan": "turbo",
           "psiphon_region": "NL", "psiphon_mode": "cdn", "tor_bridges": "custom",
           "tor_custom_bridges": "obfs4 1.2.3.4:443 x", "fx_transport": "h3", "fx_alert_percent": 50,
           "language": "en", "socks_port": 2000, "route": "tor_only", "or_broker": "https://example.com"}
for section, (_t, ks, _n) in sr.SECTIONS.items():
    s = core.Settings()
    s.set(**CHANGED)
    before = dict(s.d)
    s.set(**sr.values(section, core.DEFAULTS))
    for k in before:
        assert s.d[k] == (core.DEFAULTS[k] if k in ks else before[k]), (section, k)
    assert core.Settings().d == s.d, section      # saved
print("reset logic: OK")

try:
    from PyQt6.QtWidgets import QApplication
except ImportError:
    print("page part: SKIPPED (no PyQt6)")
    sys.exit(0)
app = QApplication([])
import main
from core import S


class Ctl:
    phase = "idle"


class Home:
    def refresh(self): pass


class Win:
    ctl, home = Ctl(), Home()
    warp_reg = None      # only read by the register card, which needs engine "go" (never shown below)
    def open_about(self): pass
    def go_home(self): pass


page = main.SettingsPage(Win())
for section in sr.SECTIONS:
    S.set(warp_engine="aether")
    page.open_section(section)
    S.set(**CHANGED)
    page.reset_section(section)
    assert all(S.d[k] == core.DEFAULTS[k] for k in sr.SECTIONS[section][1]), section
    assert page._note == main.L("reset_done")
    page.close_section()
    assert page._note == ""
Ctl.phase = "connected"
for section in sr.IDLE_ONLY:
    S.set(**CHANGED)
    before = dict(S.d)
    page.reset_section(section)
    assert S.d == before, section
print("page part: OK")
