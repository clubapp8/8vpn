"""The dialogs of the full backup (Android: rememberAppBackup in AppBackup.kt). Logic: app_backup.py.

    flow = BackupFlow(win)
    flow.save(parent)                      # parts + password -> file
    flow.restore(parent, on_done=reload)   # file -> password -> parts -> apply
"""
import os
import threading

from PyQt6.QtCore import QObject, pyqtSignal
from PyQt6.QtWidgets import QFileDialog, QHBoxLayout, QLabel, QLineEdit, QPushButton

import app_backup
import core
import engine_openrung
import fx_backup
from core import S
from ui_kit import L, Sheet, SwitchRow, pal

FILTER = "8VPN backup (*.8vbk)"


def _label(text, name="sub"):
    t = QLabel(text)
    t.setObjectName(name)
    t.setWordWrap(True)
    return t


def _flat(text, fn):
    b = QPushButton(text)
    b.setObjectName("link")
    b.clicked.connect(lambda *_: fn())
    return b


def _password(placeholder):
    e = QLineEdit()
    e.setEchoMode(QLineEdit.EchoMode.Password)
    e.setPlaceholderText(placeholder)
    return e


class AskSheet(Sheet):
    """Switches for the parts and/or password fields. password: None, "new" (typed twice) or "open"."""

    def __init__(self, parent, title, parts=(), password=None, hint="", on_ok=None):
        super().__init__(parent, title, 380)
        self.mode, self.on_ok = password, on_ok
        self.chosen = {key: checked for key, _, checked in parts}
        self.rows = {}
        for key, text, checked in parts:
            self.rows[key] = SwitchRow(text, checked, lambda on, k=key: self.toggle(k, on))
            self.v.addWidget(self.rows[key])
        if hint:
            self.v.addWidget(_label(hint, "hint"))
        self.p1 = self.p2 = None
        if password:
            self.p1 = _password(L("app_backup_pass"))
            self.v.addWidget(self.p1)
            self.p1.textChanged.connect(self.check)
            self.p1.returnPressed.connect(self.submit)
        if password == "new":
            self.p2 = _password(L("app_backup_pass2"))
            self.v.addWidget(self.p2)
            self.p2.textChanged.connect(self.check)
            self.p2.returnPressed.connect(self.submit)
        h = QHBoxLayout()
        h.addStretch()
        h.addWidget(_flat(L("cancel"), self.reject))
        self.ok = _flat(L("app_backup_go"), self.submit)
        self.ok.setStyleSheet(f"QPushButton:disabled {{ color: {pal()['sub']}; }}")
        h.addWidget(self.ok)
        self.v.addLayout(h)
        self.check()

    def toggle(self, key, on):
        self.chosen[key] = bool(on)
        self.check()

    def valid(self) -> bool:
        if self.chosen and not any(self.chosen.values()):
            return False
        if self.mode == "new":
            return len(self.p1.text()) >= app_backup.MIN_PASSWORD and self.p1.text() == self.p2.text()
        return self.mode != "open" or bool(self.p1.text())

    def check(self, *_):
        self.ok.setEnabled(self.valid())

    def submit(self):
        if not self.valid():
            return
        password = self.p1.text() if self.p1 else ""
        self.accept()
        if self.on_ok:
            self.on_ok(dict(self.chosen), password)


class MessageSheet(Sheet):
    def __init__(self, parent, title, text):
        super().__init__(parent, title, 340)
        self.text = text
        self.v.addWidget(_label(text))
        h = QHBoxLayout()
        h.addStretch()
        h.addWidget(_flat(L("close"), self.accept))
        self.v.addLayout(h)


class BackupFlow(QObject):
    done = pyqtSignal(object, object)     # (what to call, result) from the worker thread

    def __init__(self, win):
        super().__init__(win)
        self.win, self.ctl = win, win.ctl
        self.busy = False
        self._wait = None
        self._anchor = None
        self.done.connect(self._deliver)

    # ------------------------------------------------------------ plumbing
    def parent_widget(self):
        a = self._anchor
        try:
            return a if a is not None and a.isVisible() else self.win
        except RuntimeError:       # the page it was opened from has been rebuilt
            return self.win

    def say(self, *keys_or_texts):
        MessageSheet(self.parent_widget(), L("sec_backup"), "\n".join(keys_or_texts)).exec()

    def _run(self, work, then):
        """work() on a thread (PBKDF2 and the Firefox core take time), then(result or None) on the window's."""
        self.busy = True
        self._wait = Sheet(self.parent_widget(), L("sec_backup"), 300)
        self._wait.v.addWidget(_label(L("app_backup_wait")))
        self._wait.show()

        def job():
            try:
                result = work()
            except Exception as e:
                self.ctl._log(f"backup: {type(e).__name__}")      # never the content
                result = None
            self.done.emit(then, result)
        threading.Thread(target=job, daemon=True).start()

    def _deliver(self, then, result):
        self.busy = False
        if self._wait is not None:
            self._wait.close()
            self._wait.deleteLater()
            self._wait = None
        then(result)

    def _with_firefox(self, block):
        return core.Fx.with_api(block, log=self.ctl._log)

    # ------------------------------------------------------------ back up
    def save(self, anchor=None):
        if self.busy:
            return
        self._anchor = anchor
        parts = (("cfg", L("settings"), True), ("fx", "Firefox", core.Fx.has_account), ("v2", "V2Ray", True))
        AskSheet(self.parent_widget(), L("app_backup_pass_title"), parts, "new",
                 L("app_backup_pass_rule"), self._export).exec()

    def _export(self, parts, password):
        # everything that belongs to this thread is read here
        d = dict(S.d)
        try:
            proxies = core.v2_store().load() if parts["v2"] else None
        except OSError:
            return self.say(L("app_backup_failed"))
        recents = engine_openrung.recents(core.openrung_dir())

        def work():
            firefox = None
            if parts["fx"]:
                firefox = self._with_firefox(lambda c: c.backup_export())
                if not firefox:
                    return "fx", b""
                firefox = fx_backup.portable_zip(firefox)
            return "ok", app_backup.export(d, password, parts["cfg"], firefox, proxies, recents)
        self._run(work, self._write)

    def _write(self, result):
        if result is None:
            return self.say(L("app_backup_failed"))
        status, blob = result
        if status == "fx":
            return self.say(L("app_backup_fx_failed"))
        path, _ = QFileDialog.getSaveFileName(self.parent_widget(), L("app_backup_save"), app_backup.FILE_NAME, FILTER)
        if not path:
            return
        tmp = path + ".tmp"
        try:
            with open(tmp, "wb") as f:
                f.write(blob)
            os.replace(tmp, path)
        except OSError:
            return self.say(L("app_backup_failed"))
        self.say(L("app_backup_saved"))

    # ------------------------------------------------------------ restore
    def restore(self, anchor=None, on_done=None):
        if self.busy:
            return
        self._anchor = anchor
        path, _ = QFileDialog.getOpenFileName(self.parent_widget(), L("app_backup_restore"), "",
                                              FILTER + ";;* (*)")
        if not path:
            return
        blob = app_backup.read_file(path)
        if blob is None:
            return self.say(L("app_backup_failed"))

        def unlock(_parts, password):
            self._run(lambda: app_backup.open_backup(blob, password), lambda c: self._ask(c, on_done))
        AskSheet(self.parent_widget(), L("app_backup_pass_title"), password="open", on_ok=unlock).exec()

    def _ask(self, content, on_done):
        if content is None:
            return self.say(L("app_backup_wrong"))
        parts = []
        if content.prefs is not None:
            parts.append(("cfg", L("settings"), True))
        if content.firefox is not None:
            parts.append(("fx", "Firefox", True))
        if content.proxies is not None:
            n = len(set(content.proxies["manual"] + [x for s in content.proxies["subs"] for x in s["links"]]))
            parts.append(("v2", f"V2Ray ({n})", True))
        AskSheet(self.parent_widget(), L("app_backup_ask"), parts, None, L("app_backup_text"),
                 lambda chosen, _p: self.apply(content, chosen, on_done)).exec()

    def apply(self, content, chosen, on_done=None):
        done = []          # (i18n key, values): put into words at the end, in the restored language
        reload = False
        if chosen.get("cfg") and content.prefs is not None:
            if self.ctl.phase != "idle":
                done.append(("app_backup_connected", {}))
            else:
                reload = self._apply_settings(content)
                done.append(("app_backup_cfg_done" if reload else "app_backup_cfg_failed", {}))
        if chosen.get("v2") and content.proxies is not None:
            try:
                store = core.v2_store()
                before = store.load()["selected"]
                if app_backup.merge_proxies(store, content.proxies)["selected"] != before:
                    self.ctl.v2_changed()
                done.append(("app_backup_v2_done", {}))
            except OSError:
                done.append(("app_backup_v2_failed", {}))

        def finish():
            if reload:
                self.win.refresh()
            else:
                self.win.home.refresh()
            if on_done:
                try:
                    on_done()
                except RuntimeError:     # that page is gone
                    pass
            if done:
                self.say(*[L(key, **values) for key, values in done])

        if not (chosen.get("fx") and content.firefox is not None):
            return finish()
        archive = fx_backup.portable_zip(content.firefox)

        def imported(r):
            if r is not None and r.ok:
                done.append(("fx_backup_imported", {"added": r.added, "updated": r.updated}))
                self.win.fx_svc.refresh()
            else:
                done.append(("app_backup_fx_failed", {}))
            finish()
        self._run(lambda: self._with_firefox(lambda c: fx_backup.restore_backup(c, archive)), imported)

    def _apply_settings(self, content) -> bool:
        try:
            autostart = S.autostart
            S.set(**app_backup.settings_changes(content, core.DEFAULTS))
        except Exception as e:
            self.ctl._log(f"backup: settings not restored ({type(e).__name__})")
            return False
        if S.autostart != autostart:
            try:
                core.set_autostart(S.autostart)
            except Exception as e:
                self.ctl._log(f"autostart: {e}")
        recents = app_backup.recents(content)
        for country, relay in reversed(recents):
            engine_openrung.add_recent(core.openrung_dir(), country, relay)
        return True
