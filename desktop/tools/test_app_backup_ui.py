"""Full backup dialogs (part 24): save to a file and restore it, in the real window with offscreen Qt.
The file pickers, the dialogs' exec and the Firefox core are replaced."""
import json, os, sys, tempfile, time
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
tmp = tempfile.mkdtemp()
os.environ["APPDATA"] = os.environ["LOCALAPPDATA"] = os.environ["XDG_DATA_HOME"] = os.environ["XDG_CONFIG_HOME"] = tmp
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import core
core.DATA_DIR = tmp
core.SETTINGS_FILE = os.path.join(tmp, "settings.json")
core.set_autostart = lambda on: None
from PyQt6.QtWidgets import QApplication, QFileDialog
import app_backup, app_backup_ui as ui, engine_openrung, main, ui_v2ray

app = QApplication([])
S = core.S
win = main.MainWindow(core.Controller())
path = os.path.join(tmp, "b.8vbk")
QFileDialog.getSaveFileName = lambda *a, **k: (path, "")
QFileDialog.getOpenFileName = lambda *a, **k: (path, "")

said, script = [], []
ui.MessageSheet.exec = lambda self: said.append(self.text)


def answer(self):
    """Plays the person: flips switches, types the password, presses Continue."""
    flips, password = script.pop(0)
    for key in flips:
        self.toggle(key, not self.chosen[key])
    for field in (self.p1, self.p2):
        if field is not None:
            field.setText(password)
    assert self.valid() and self.ok.isEnabled()
    self.submit()


ui.AskSheet.exec = answer


def wait():
    t = time.time()
    while win.backup.busy and time.time() - t < 30:
        app.processEvents()
        time.sleep(0.01)
    app.processEvents()
    assert not win.backup.busy


class Fx:
    has_account = True
    archive = b"PK\x05\x06" + bytes(18)
    taken = []

    def with_api(self, block, log=None):
        fx = self

        class Core:
            def backup_export(self):
                return fx.archive

            def backup_import(self, z):
                fx.taken.append(z)
                return type("R", (), {"ok": True, "added": 1, "updated": 0, "error": ""})()
        return block(Core())


core.Fx = Fx()
win.fx_svc.refresh = lambda: None

# a short or different password, or no part at all, cannot be confirmed
a = ui.AskSheet(win, "t", (("cfg", "c", True),), "new")
a.p1.setText("12345"); a.p2.setText("12345"); assert not a.ok.isEnabled()
a.p1.setText("123456"); assert not a.ok.isEnabled()
a.p2.setText("123456"); assert a.ok.isEnabled()
a.toggle("cfg", False); assert not a.ok.isEnabled()

# save everything
S.set(language="en", route="psiphon_only", max_tries=9)
store = core.v2_store()
store.add_links("ss://YWVzLTEyOC1nY206cHc@127.0.0.1:1001#alpha")
engine_openrung.add_recent(core.openrung_dir(), "DE", "")
script.append(([], "secret1"))
win.backup.save(); wait()
assert said[-1] == main.L("app_backup_saved") and os.path.exists(path) and not os.path.exists(path + ".tmp")
c = app_backup.open_backup(app_backup.read_file(path), "secret1")
assert c.firefox == Fx.archive and c.prefs["settings"]["maxTries"]["v"] == 9 and len(c.proxies["manual"]) == 1

# wrong password
script.append(([], "nope"))
win.backup.restore(); wait()
assert said[-1] == main.L("app_backup_wrong")

# restore everything into changed settings
S.set(language="fa", route="aether", max_tries=2)
store.clear_all()
os.remove(os.path.join(core.openrung_dir(), "recents.json"))
reloaded = []
script.extend([([], "secret1"), ([], "")])
win.backup.restore(on_done=lambda: reloaded.append(1)); wait(); wait()
assert S.language == "en" and S.route == "psiphon_only" and S.max_tries == 9 and reloaded
assert len(store.load()["manual"]) == 1 and Fx.taken == [Fx.archive]
assert engine_openrung.recents(core.openrung_dir()) == [("DE", "")]
assert said[-1].splitlines()[0] == main.L("app_backup_cfg_done") and main.L("app_backup_v2_done") in said[-1]

# while connected the settings are left alone; the rest is restored
S.set(max_tries=2)
win.ctl.phase = "connected"
win.ctl.v2_changed = lambda: None
script.extend([([], "secret1"), (["fx"], "")])
win.backup.restore(); wait()
assert S.max_tries == 2 and said[-1].splitlines()[0] == main.L("app_backup_connected") and len(Fx.taken) == 1
win.ctl.phase = "idle"

# the Firefox core does not answer: nothing is written
os.remove(path)
core.Fx.with_api = lambda block, log=None: None
script.append(([], "secret1"))
win.backup.save(); wait()
assert said[-1] == main.L("app_backup_fx_failed") and not os.path.exists(path)

# both entry points build: Settings -> Backup and the V2Ray page
win.open_settings()
win.settings.open_section("backup")
page = ui_v2ray.ProxySheet(win, win.ctl)
assert page.backup_btn.text() and page.restore_btn.text()
print("app backup ui OK")
