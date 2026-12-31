"""WARP tab interface (port of WarpUi.kt): device registration, the quick options under the connect button
and every WARP option in Settings -> WARP."""
import os
import threading

from PyQt6.QtCore import QObject, pyqtSignal
from PyQt6.QtWidgets import QLabel, QLineEdit, QVBoxLayout, QWidget

import core
import engine_warp
from core import S
from ui_kit import L, Btn, Chips, SwitchRow


def device_file() -> str:
    return engine_warp.config_path(core.DATA_DIR)


def registered() -> bool:
    return os.path.isfile(device_file())


def needs_device() -> bool:
    """Only the Go core needs a registration made here: Aether registers its own device."""
    return core.warp_go(S) and not registered()


class Registrar(QObject):
    """One WARP registration at a time, off the UI thread (WarpStore.register)."""
    done = pyqtSignal(str)

    def __init__(self, on_change, log):
        super().__init__()
        self.busy, self.error = False, ""
        self._on_change, self._log = on_change, log
        self.done.connect(self._finish)      # emitted by the worker, delivered on the UI thread

    def start(self):
        if self.busy:
            return
        self.busy, self.error = True, ""
        self._on_change()
        threading.Thread(target=self._work, daemon=True).start()

    def _work(self):
        if not os.path.exists(core.WARPCORE_EXE):
            self.done.emit(L("core_missing"))
            return
        try:
            error = engine_warp.register(core.WARPCORE_EXE, device_file(),
                                         creationflags=core.NO_WINDOW, env=core.child_env())
        except Exception as e:  # never leave the button stuck on "Registering"
            error = str(e) or "failed"
        self.done.emit(error)

    def _finish(self, error):
        self.busy, self.error = False, error
        self._log(f"warp: register failed: {error}" if error else "warp: device registered")
        self._on_change()


def forget_device():
    try:
        os.remove(device_file())
    except FileNotFoundError:
        pass


def _label(text, name="hint"):
    lab = QLabel(text)
    lab.setObjectName(name)
    lab.setWordWrap(True)
    return lab


def _field(title, widget):
    box = QWidget()
    v = QVBoxLayout(box)
    v.setContentsMargins(0, 0, 0, 0)
    v.setSpacing(8)
    v.addWidget(_label(title, "sub"))
    v.addWidget(widget)
    return box


def register_card(add, reg, enabled=True):
    """One-time setup: shown while the Go core is chosen and there is no device yet."""
    add(_label(L("warp_noid_title"), "gtitle"))
    add(_label(L("warp_noid_text"), "sub"))
    b = Btn(L("warp_registering" if reg.busy else "warp_register"), "tonal", icon="lock")
    b.setEnabled(enabled and not reg.busy)
    b.clicked.connect(lambda *_: reg.start())
    add(b)
    if reg.error:
        add(_label(L("warp_reg_failed", e=reg.error), "err"))


def _transport(add, put, enabled):
    add(_field(L("transport"), Chips([("h2", "HTTP/2 (TCP)"), ("h3", "HTTP/3 (QUIC)"), ("auto", L("auto"))],
                                     S.warp_transport, lambda x: put(warp_transport=x), enabled)))


def _scan(add, put, enabled):
    names = ["balanced", "turbo", "thorough"] + (["off"] if S.warp_engine == "go" else ["verified", "ironclad"])
    add(_field(L("warp_scan"), Chips([(x, x.capitalize()) for x in names], S.warp_scan,
                                     lambda x: put(warp_scan=x), enabled)))


def quick_panel(add, put, open_all, enabled=True):
    """The few options under the connect button (WarpQuickPanel); the rest is in Settings."""
    if core.warp_go(S) and registered():
        add(_label(L("warp_ready")))
    _transport(add, put, enabled)
    _scan(add, put, enabled)
    b = Btn(L("warp_all_settings"), "tonal", icon="settings")
    b.clicked.connect(lambda *_: open_all())
    add(b)


def _text(add, put, title, key, hint, ok, enabled):
    """A text option that is saved only while it is empty or valid; an unfinished value is marked red."""
    e = QLineEdit(str(S.d[key]))
    e.setEnabled(enabled)

    def changed(value):
        good = ok(value.strip())
        put(**{key: value.strip() if good else ""})   # an invalid value is never used for a connection
        e.setProperty("bad", "false" if good else "true")
        e.style().unpolish(e)
        e.style().polish(e)

    e.textChanged.connect(changed)
    add(_field(title, e))
    add(_label(hint))


def settings_panel(add, put, put_quiet, reg, idle=True):
    """Every WARP option (WarpPanel). put(**kw) saves and rebuilds the page; put_quiet(**kw) only saves,
    so a text box keeps its focus while typing."""
    go = S.warp_engine == "go"
    add(_field(L("warp_engine"), Chips([("aether", L("warp_engine_aether")), ("go", "warpcore (Go)")],
                                       S.warp_engine, lambda x: put(warp_engine=x))))
    add(_label(L("warp_engine_hint")))
    if go:
        if registered():
            add(_label(L("warp_ready")))
        else:
            register_card(add, reg, idle)
    _transport(add, put, True)
    _text(add, put_quiet, L("warp_endpoint"), "warp_endpoint", L("warp_endpoint_hint"), engine_warp.endpoint_ok, True)
    _text(add, put_quiet, L("warp_sni"), "warp_sni", L("warp_sni_hint"), engine_warp.sni_ok, True)
    prints = [("chrome", "Chrome"), ("chrome-120", "Chrome 120"), ("firefox", "Firefox")]
    prints += [("safari", "Safari"), ("ios", "iOS"), ("edge", "Edge")] if go else [("semi-python", "Semi-Python")]
    add(_field(L("warp_fingerprint"), Chips(prints + [("go", "Go")], S.warp_fingerprint,
                                            lambda x: put(warp_fingerprint=x))))
    add(SwitchRow(L("warp_ech"), S.warp_ech, lambda v: put(warp_ech=bool(v))))
    if S.warp_ech:
        add(_label(L("warp_ech_hint")))
    add(SwitchRow(L("warp_fragment"), S.warp_fragment, lambda v: put(warp_fragment=bool(v))))
    _scan(add, put, True)
    openers = [("off", "Off"), ("stun", "STUN")] + ([("noise", "Noise")] if go else []) + [("quic-v2", "QUIC v2")]
    add(_field(L("warp_opener"), Chips(openers, S.warp_opener, lambda x: put(warp_opener=x))))
    add(_field(L("warp_ip"), Chips([("4", "IPv4"), ("6", "IPv6"), ("dual", "Dual")], S.warp_ip,
                                   lambda x: put(warp_ip=x))))
    if go and registered() and idle:
        def forget(*_):
            forget_device()
            put()
        b = Btn(L("warp_reset"), "tonal", icon="lock", danger=True)
        b.clicked.connect(forget)
        add(b)
    if go:
        add(_label(L("warp_tcp_only")))
