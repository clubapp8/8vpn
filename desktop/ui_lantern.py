"""Lantern interface (port of LanternLocationUi.kt and LanternSettingsUi.kt): server picker, routing mode,
data bar and Settings -> Lantern. Depends only on core, engine_lantern, ui_kit, fx_locations_ui and ui_openrung."""
import datetime
import os
import threading

from PyQt6.QtCore import QObject, Qt, QTimer, pyqtSignal
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QLineEdit, QProgressBar, QVBoxLayout, QWidget

import core
import engine_lantern
import lantern_switch
from core import S
from fx_locations_ui import dialog_button, scrolling
from ui_kit import L, Btn, Chips, Sheet, SwitchRow, pal
from ui_openrung import Row, country_name


def _label(text, name="hint"):
    lab = QLabel(text)
    lab.setObjectName(name)
    lab.setWordWrap(True)
    return lab


def _get(profile, key):
    return getattr(S, f"{profile}_{key}")


def button_text(in_use=None, profile="lantern"):
    """(country code, text) of the location button: what is really in use while connected, else the choice."""
    if in_use:
        auto, cc, city = bool(in_use.get("auto")), in_use.get("country_code", "").upper(), in_use.get("city", "")
    else:
        auto = not _get(profile, "server")
        cc, city = ("", "") if auto else (_get(profile, "server_cc"), _get(profile, "server_city"))
    place = " · ".join(x for x in (country_name(cc) if cc else "", city) if x)
    if auto:
        return cc, " · ".join(x for x in (L("region_auto"), place) if x)
    return cc, place or _get(profile, "server")


def choose(put, ctl, item, profile="lantern"):
    """item None = automatic. Saves the choice and applies it to a running connection."""
    item = item or {"tag": "", "country_code": "", "city": ""}
    put(**{f"{profile}_server": item["tag"], f"{profile}_server_cc": item["country_code"],
           f"{profile}_server_city": item["city"]})
    ctl.select_lantern(item["tag"], profile)


def location_fields(add, win, put, enabled=True, profile="lantern"):
    add(_label(L("lantern_location"), "sub"))
    cc, text = button_text(win.ctl.lantern_server_in_use(profile), profile)
    row = Row(text, cc, lambda: LocationSheet(win, win.ctl, lambda item: choose(put, win.ctl, item, profile),
                                              profile).exec(),
              variant="row", chevron=True)
    row.setEnabled(enabled)
    add(row)


def routing_fields(add, put, enabled=True, profile="lantern"):
    add(_label(L("lantern_routing"), "sub"))
    smart = _get(profile, "smart")
    add(Chips([(False, L("lantern_routing_full")), (True, L("lantern_routing_smart"))], smart,
              lambda x: put(**{profile + "_smart": x}), enabled))
    add(_label(L("lantern_routing_smart_hint" if smart else "lantern_routing_full_hint")))


# ---- used-up data: alert, switching by itself and the way back (TunnelService.kt)
def switch_file() -> str:
    return os.path.join(core.DATA_DIR, "lantern_switch.json")


class QuotaSheet(Sheet):
    """The other routes as buttons (the actions of Android's notification; a tray message has none)."""

    def __init__(self, win, routes, on_pick):
        super().__init__(win, L("lantern_data_used_up"))
        self.v.addWidget(_label(L("lantern_quota_notif_text"), "sub"))
        self.buttons = {}
        for r in routes:
            b = self.buttons[r] = Btn(lantern_switch.LABELS[r], "tonal")
            b.clicked.connect(lambda _=False, r=r: (self.accept(), on_pick(r)))
            self.v.addWidget(b)
        self.v.addWidget(dialog_button(L("cancel"), self.reject))


class Switcher(QObject):
    def __init__(self, win):
        super().__init__(win)
        self.win, self.ctl = win, win.ctl
        self.queue = []          # routes still to try if the one the app chose cannot connect
        self.sheet = None
        self.pending = False     # the alert came while the window was hidden
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.check_return)
        self.timer.start(30000)

    def _tell(self, title, text):
        self.win.tray.showMessage(title, text, self.win.icon, 8000)

    def _close(self):
        self.pending = False
        if self.sheet is not None:
            self.sheet.close()
            self.sheet = None

    def _go(self, route):
        core.S.set(route=route)
        self.win.home.refresh()
        self.win.mark_dirty("settings")
        self.win.reconnect(auto=True)

    def on_quota(self, q):
        if not lantern_switch.used_up(q):
            lantern_switch.clear_alert(switch_file())
            self._close()
            return
        # events of a session that is already being left are ignored
        if self.ctl.phase in ("idle", "stopping") or self.win._restart or self.ctl.cfg().route != "lantern":
            return
        targets = lantern_switch.targets(core.S, self.ctl.lantern_other_routes())
        if targets:
            self.switch(targets)
        elif lantern_switch.alert_due(switch_file(), engine_lantern.reset_time(q.get("reset_at", ""))):
            self.pending = True
            self._tell(L("lantern_data_used_up"), L("lantern_quota_notif_text"))
            if self.win.isVisible():
                self.show_pending()

    def show_pending(self):
        if not self.pending:
            return
        self.pending = False
        self.sheet = QuotaSheet(self.win, self.ctl.lantern_other_routes(), self.pick)
        self.sheet.show()      # not exec: the connection goes on behind it

    def pick(self, route):
        """A route chosen by the person in the alert."""
        self.queue = []
        lantern_switch.forget_return(switch_file())
        self._go(route)

    def switch(self, targets):
        """Data used up, or the route picked for that reason did not connect."""
        route, self.queue = targets[0], targets[1:]
        q = engine_lantern.saved_quota(core.lantern_dir()) or {}
        lantern_switch.mark_switched(switch_file(), route, engine_lantern.reset_time(q.get("reset_at", "")))
        self._close()
        self.ctl._log(f"Lantern data is used up: switching to {lantern_switch.LABELS[route]}")
        self._tell(L("lantern_data_used_up"), L("lantern_switched_to", v=lantern_switch.LABELS[route]))
        self._go(route)

    def _take_due(self, current) -> bool:
        return lantern_switch.take_due(switch_file(), core.S, current, os.path.exists(core.LANCORE_EXE))

    def _prepare_return(self, came):
        self.queue = [came]
        self.ctl.one_attempt = True
        lantern_switch.clear_alert(switch_file())
        self.ctl._log("Lantern data was renewed: going back to Lantern")

    def check_return(self):
        """While connected on another route: the data was renewed."""
        if self.ctl.phase != "connected" or self.win._restart:
            return
        came = self.ctl.cfg().route
        if came != "lantern" and self._take_due(came):
            self._prepare_return(came)
            self._tell(L("lantern_returned_title"), L("lantern_returned_text"))
            self._go("lantern")

    def on_user(self, connecting):
        """The person pressed Connect or Disconnect."""
        self.queue = []
        self.ctl.one_attempt = False
        if connecting:     # renewed while disconnected: connect with Lantern again
            came = core.S.route
            if came != "lantern" and self._take_due(came):
                self._prepare_return(came)
                core.S.set(route="lantern")
                self.win.home.refresh()

    def on_connected(self):
        self.queue = []      # a later drop is handled as usual, not by moving on

    def on_idle(self):
        if self.queue and self.ctl.failed:
            # like "Reconnect now": the old session's thread needs a moment to end, or start() does nothing
            QTimer.singleShot(400, self._next)

    def _next(self):
        if not (self.queue and self.ctl.failed and self.ctl.phase == "idle"):
            return      # the person did something meanwhile
        if core.S.route == "lantern":       # the return did not connect: back to the route used before
            route, self.queue = self.queue[0], []
            self.ctl._log("Lantern did not connect: going back to the previous route")
            self._go(route)
        else:
            self.switch(self.queue)


def auto_switch_fields(add, win, put):
    add(SwitchRow(L("lantern_auto_switch"), S.lantern_auto_switch, lambda v: put(lantern_auto_switch=bool(v))))
    add(_label(L("lantern_auto_switch_hint")))
    if not S.lantern_auto_switch:
        return
    usable = win.ctl.lantern_other_routes()
    shown = [r for r in lantern_switch.order(S) if r in usable]
    skip = lantern_switch.skipped(S)

    def check(route, on):
        names = skip - {route} if on else skip | {route}
        put(lantern_auto_skip=",".join(sorted(names)))
    for i, route in enumerate(shown):
        row = QWidget()
        h = QHBoxLayout(row)
        h.setContentsMargins(0, 0, 0, 0)
        h.addWidget(SwitchRow(f"{i + 1}. {lantern_switch.LABELS[route]}", route not in skip,
                              lambda v, r=route: check(r, v)), 1)
        for arrow, j in (("↑", i - 1), ("↓", i + 1)):
            b = Btn(arrow, "tonal")
            b.setEnabled(0 <= j < len(shown))
            if b.isEnabled():
                b.clicked.connect(lambda _=False, a=route, c=shown[j]:
                                  put(lantern_auto_order=lantern_switch.moved(S, a, c)))
            h.addWidget(b)
        add(row)
    if all(r in skip for r in shown):
        add(_label(L("lantern_auto_switch_none"), "err"))
    add(SwitchRow(L("lantern_auto_return"), S.lantern_auto_return, lambda v: put(lantern_auto_return=bool(v))))
    add(_label(L("lantern_auto_return_hint")))


# ---- account (LanternAccountUi.kt)
class Account(QObject):
    """State of the account card. One per window and profile, so a rebuild of Settings loses neither input nor result."""
    finished = pyqtSignal(bool, str, list)

    def __init__(self, win, profile):
        super().__init__(win)
        self.win, self.profile = win, profile
        self.busy = self.failed = self.confirm_logout = self.confirm_recreate = False
        self.error, self.email, self.password = "", "", ""     # the password stays in memory only
        self.devices, self.remove = [], None
        self.finished.connect(self._done)

    def redraw(self):
        if self.win.settings.section == "lantern":
            self.win.settings.build()

    def run(self, command, remove_device=""):
        if self.busy or self.win.ctl.phase != "idle":
            return
        creds = None
        if command == "login":
            if not (self.email.strip() and self.password):
                return
            creds = {"email": self.email.strip(), "password": self.password}
            if remove_device:
                creds["remove_device"] = remove_device
        self.busy, self.failed, self.error = True, False, ""
        self.devices, self.remove = [], None
        self.confirm_logout = self.confirm_recreate = False
        ctl, profile = self.win.ctl, self.profile

        def work():
            try:
                if command == "recreate":
                    result = ctl.recreate_lantern(profile), "", []
                else:
                    result = ctl.lantern_account(command, creds, profile)
            except Exception as e:
                result = False, str(e), []
            try:
                self.finished.emit(*result)
            except RuntimeError:     # the window is gone
                pass
        threading.Thread(target=work, daemon=True).start()
        self.redraw()

    def _done(self, answered, error, devices):
        self.busy, self.failed, self.error, self.devices = False, not answered, error, devices
        if engine_lantern.saved_account(core.lantern_dir(self.profile))["email"]:
            self.password = ""
        # the allowance may be another account's now: its "used up" alert may come again
        if self.profile == "lantern" and engine_lantern.saved_quota(core.lantern_dir()) is None:
            lantern_switch.clear_alert(switch_file())
        self.win.home.refresh()
        self.redraw()


def account_of(win, profile="lantern") -> Account:
    if getattr(win, "_lantern_accounts", None) is None:
        win._lantern_accounts = {}
    if profile not in win._lantern_accounts:
        win._lantern_accounts[profile] = Account(win, profile)
    return win._lantern_accounts[profile]


def _button(add, text, on_click, enabled):
    b = Btn(text, "tonal")
    b.setEnabled(enabled)
    b.clicked.connect(lambda *_: on_click())
    add(b)


def _field(add, hint, value, on_text, enabled, secret=False):
    e = QLineEdit(value)
    e.setPlaceholderText(hint)
    e.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
    if secret:
        e.setEchoMode(QLineEdit.EchoMode.Password)
    e.setEnabled(enabled)
    e.textChanged.connect(on_text)
    add(e)


def account_fields(add, win, profile="lantern"):
    st = account_of(win, profile)
    user = engine_lantern.saved_account(core.lantern_dir(profile))
    available = os.path.exists(core.LANCORE_EXE)
    idle = win.ctl.phase == "idle"
    enabled = idle and available and not st.busy
    add(_label(L("lantern_account"), "sub"))

    def ask(attr):
        setattr(st, attr, True)
        st.redraw()

    if user["email"]:
        add(_label(user["email"], "sub"))
        add(_label(L("lantern_plan_pro" if user["pro"] else "lantern_plan_free")))
        if user["pro"] and user["expires_at"] > 0:
            try:
                day = datetime.date.fromtimestamp(user["expires_at"]).isoformat()
                add(_label(L("lantern_expires", v=day)))
            except (OverflowError, OSError, ValueError):
                pass
        _button(add, L("lantern_account_refresh"), lambda: st.run("account"), enabled)
        _button(add, L("lantern_sign_out_confirm" if st.confirm_logout else "lantern_sign_out"),
                lambda: st.run("logout") if st.confirm_logout else ask("confirm_logout"), enabled)
    else:
        add(_label(L("lantern_account_hint")))

        def typed(attr, value):
            setattr(st, attr, value)
            st.remove = None     # a device chosen for other credentials
        _field(add, L("lantern_email"), st.email, lambda v: typed("email", v), enabled)
        _field(add, L("lantern_password"), st.password, lambda v: typed("password", v), enabled, secret=True)
        _button(add, L("lantern_sign_in"), lambda: st.run("login"), enabled)
        if st.devices:
            add(_label(L("lantern_device_limit"), "err"))

            def choose_device(d):
                st.remove = d
                st.redraw()
            for d in st.devices:
                _button(add, d["name"] or d["id"], lambda d=d: choose_device(d), enabled)
            if st.remove:
                name = st.remove["name"] or st.remove["id"]
                _button(add, L("lantern_device_remove", v=name),
                        lambda: st.run("login", st.remove["id"]) if st.remove else None, enabled)
    if st.busy:
        add(_label(L("lantern_account_busy")))
    if st.failed:
        why = L("lantern_account_busy") if st.error == engine_lantern.BUSY else st.error
        add(_label("\n".join(x for x in (L("lantern_account_failed"), why) if x), "err"))
    if not available:
        add(_label(L("lantern_err_missing"), "err"))
    elif not idle:
        add(_label(L("lantern_account_locked")))
    # a new anonymous account repairs a broken one; a signed-in one has to sign out first
    if not user["email"]:
        if st.confirm_recreate:
            add(_label(L("lantern_recreate_warn"), "err"))
        _button(add, L("lantern_recreate_confirm" if st.confirm_recreate else "lantern_recreate"),
                lambda: st.run("recreate") if st.confirm_recreate else ask("confirm_recreate"), enabled)


def settings_panel(add, win, put):
    """Settings -> Lantern, one tab per profile. Changes of routing and ad blocking apply from the next
    connection."""
    profile = getattr(win, "_lantern_tab", "lantern")

    def tab(p):
        win._lantern_tab = p
        win.settings.build()
    add(Chips([("lantern", "Lantern"), ("lantern_hs", L("lantern_tab_handshake"))], profile, tab))
    helper = profile == "lantern_hs"
    if helper:
        add(_label(L("lantern_hs_hint")))
    account_fields(add, win, profile)
    bar = UsageBar(profile)
    bar.always = True      # show the allowance whatever route is picked
    add(bar)
    bar.refresh()
    location_fields(add, win, put, True, profile)
    routing_fields(add, put, True, profile)
    if _get(profile, "smart"):   # only smart routing has direct rules
        add(SwitchRow(L("lantern_skip_direct"), _get(profile, "skip_direct"),
                      lambda v: put(**{profile + "_skip_direct": bool(v)})))
        add(_label(L("lantern_skip_direct_hint")))
    add(SwitchRow(L("lantern_ad_block"), _get(profile, "ad_block"),
                  lambda v: put(**{profile + "_ad_block": bool(v)})))
    add(_label(L("lantern_ad_block_hint")))
    if not helper:      # switching routes by itself is only for the Lantern route
        auto_switch_fields(add, win, put)
    b = Btn(L("lantern_reset"), "tonal", icon="settings")

    # the account, the chosen server and the data allowance stay (LanternCore.resetSettings)
    def reset():
        values = {f"{profile}_{k}": False for k in ("smart", "ad_block", "skip_direct")}
        if not helper:
            lantern_switch.forget_return(switch_file())
            values.update(lantern_auto_switch=False, lantern_auto_order="", lantern_auto_skip="",
                          lantern_auto_return=False)
        put(**values)
    b.clicked.connect(lambda *_: reset())
    add(b)


class _Loader(QObject):
    done = pyqtSignal(bool)


class LocationSheet(Sheet):
    """Automatic, then the servers grouped by country."""

    def __init__(self, parent, ctl, on_pick, profile="lantern"):
        super().__init__(parent, L("lantern_location"), 400)
        self.ctl, self._pick, self.profile = ctl, on_pick, profile
        self.data_dir = core.lantern_dir(profile)
        self.servers = engine_lantern.cached_locations(self.data_dir)
        self.busy = False
        self.search = QLineEdit()
        self.search.setPlaceholderText(L("search"))
        self.v.addWidget(self.search)
        self.status = _label("", "err")
        self.status.hide()
        self.v.addWidget(self.status)
        body = QWidget()
        self.bl = QVBoxLayout(body)
        self.bl.setContentsMargins(0, 0, 6, 0)
        self.bl.setSpacing(2)
        self.rows = []
        sc = scrolling(body)
        sc.setFixedHeight(340)
        self.v.addWidget(sc)
        self.search.textChanged.connect(lambda *_: self.render())
        h = QHBoxLayout()
        self.refresh_btn = dialog_button(L("or_refresh"), lambda *_: self.load())
        h.addWidget(self.refresh_btn)
        h.addStretch()
        h.addWidget(dialog_button(L("cancel"), self.reject))
        self.v.addLayout(h)
        self.loader = _Loader()
        self.loader.done.connect(self.loaded)
        self.render()
        if not self.servers:
            self.status.setText(L("lantern_list_empty"))
            self.status.show()
        # a running core is asked every time (no network request), otherwise only when there is no list
        if ctl.phase == "connected" or (ctl.phase == "idle" and not self.servers):
            self.load()

    def load(self):
        if self.busy or self.ctl.phase not in ("idle", "connected"):
            return
        self.busy = True
        self.refresh_btn.setEnabled(False)
        self.refresh_btn.setText(L("or_refreshing"))
        self.status.hide()
        loader, ctl, profile = self.loader, self.ctl, self.profile

        def work():
            try:
                ok = bool(ctl.refresh_lantern(profile))
            except Exception:
                ok = False
            try:
                loader.done.emit(ok)
            except RuntimeError:     # sheet closed before the worker finished
                pass
        threading.Thread(target=work, daemon=True).start()

    def loaded(self, ok):
        self.busy = False
        self.refresh_btn.setEnabled(True)
        self.refresh_btn.setText(L("or_refresh"))
        self.servers = engine_lantern.cached_locations(self.data_dir)
        if not ok:
            self.status.setText(L("lantern_list_failed"))
            self.status.show()
        self.render()

    def pick(self, item):
        self._pick(item)
        self.accept()

    def _add(self, w):
        self.bl.addWidget(w)
        self.rows.append(w)

    def render(self):
        while self.bl.count():
            it = self.bl.takeAt(0)
            if it.widget():
                it.widget().hide()
                it.widget().deleteLater()
        self.rows = []
        q = self.search.text().strip().lower()
        self._add(Row(L("region_auto"), "", lambda: self.pick(None), not _get(self.profile, "server")))
        groups = {}
        for s in self.servers:
            groups.setdefault(s["country_code"], []).append(s)
        names = {cc: country_name(cc, items[0]["country"]) or "?" for cc, items in groups.items()}
        for cc in sorted(groups, key=names.get):
            items = groups[cc]
            if q and q not in names[cc].lower() and q not in cc.lower():
                items = [s for s in items if q in s["city"].lower()]
            if not items:
                continue
            self._add(_label(names[cc], "sub"))
            for s in items:
                self._add(Row(s["city"] or names[cc], cc, lambda i=s: self.pick(i),
                              s["tag"] == _get(self.profile, "server"), s["protocol"]))
        self.bl.addStretch()


def data_size(n: int) -> str:
    return f"{n / 1073741824:.2f} GB" if n >= 1073741824 else f"{max(n, 0) / 1048576:.0f} MB"


class UsageBar(QWidget):
    """The data allowance as one bar: used on the left, total on the right in every language. Shows the last
    known value while disconnected; hidden on other routes and when Lantern sends no cap."""

    def __init__(self, profile="lantern"):
        super().__init__()
        self.profile = profile
        self.always = False
        v = QVBoxLayout(self)
        v.setContentsMargins(20, 2, 20, 2)
        v.setSpacing(4)
        self.box = QWidget()
        self.box.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        b = QVBoxLayout(self.box)
        b.setContentsMargins(0, 0, 0, 0)
        b.setSpacing(4)
        self.bar = QProgressBar()
        self.bar.setRange(0, 1000)
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(6)
        b.addWidget(self.bar)
        h = QHBoxLayout()
        self.used, self.total = _label(""), _label("")
        h.addWidget(self.used)
        h.addStretch()
        h.addWidget(self.total)
        b.addLayout(h)
        v.addWidget(self.box)
        self.spent = _label(L("lantern_data_used_up"), "err")
        self.spent.setAlignment(Qt.AlignmentFlag.AlignCenter)
        v.addWidget(self.spent)
        self.hide()
        self.timer = QTimer(self)      # the running core writes new values; an ended period disappears
        self.timer.timeout.connect(self.refresh)
        self.timer.start(3000)

    def refresh(self):
        # the route's bar (Home) is hidden on other routes; the helper's is only placed where it belongs
        wanted = self.profile != "lantern" or core.uses_lantern(core.cfg()) or self.always
        q = engine_lantern.saved_quota(core.lantern_dir(self.profile)) if wanted else None
        if q is None:
            self.hide()
            return
        spent = q.get("exhausted") or q.get("bytes_left") == 0
        total, left = q.get("bytes_allotted"), q.get("bytes_left")
        used = total if spent else None if total is None or left is None else max(total - left, 0)
        show_bar = bool(total) and used is not None
        self.box.setVisible(show_bar)
        if show_bar:
            color = pal()["danger" if spent else "primary"]
            self.bar.setStyleSheet(f"QProgressBar {{ border: none; border-radius: 3px; background: {pal()['card2']}; }}"
                                   f"QProgressBar::chunk {{ border-radius: 3px; background: {color}; }}")
            self.bar.setValue(min(1000, int(used * 1000 / total)))
            self.used.setText(L("lantern_usage_used", v=data_size(used)))
            self.total.setText(L("lantern_usage_total", v=data_size(total)))
        self.spent.setText(L("lantern_data_used_up"))
        self.spent.setVisible(bool(spent))
        self.setVisible(show_bar or bool(spent))
