"""OpenRung interface (port of OpenRungLocationUi.kt and OpenRungSettingsUi.kt): the exit location picker
and Settings -> OpenRung. Depends only on core, engine_openrung, ui_kit and fx_locations_ui (never main.py)."""
import threading

from PyQt6.QtCore import QLocale, QObject, Qt, pyqtSignal
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QLineEdit, QVBoxLayout, QWidget

import core
import engine_openrung
from core import S
from fx_locations_ui import NAMES_FA, dialog_button, scrolling
from ui_kit import L, Btn, Chips, Icon, Sheet, flag_pixmap, pal, rtl


def country_name(cc: str, fallback: str = "") -> str:
    """'Germany  (DE)' / 'آلمان  (DE)' like the other country lists."""
    if len(cc) != 2:
        return fallback or cc
    name = NAMES_FA.get(cc) if rtl() else None
    if not name and QLocale.codeToTerritory(cc) != QLocale.Country.AnyTerritory:
        name = QLocale.territoryToString(QLocale.codeToTerritory(cc))
    return f"{name or fallback or cc}  ({cc})"


def choice_text(country: str, relay: str, relays: list) -> str:
    if not country and not relay:
        return L("region_auto")
    label = next((r["label"] for r in relays if r["id"] == relay), "") if relay else ""
    return " · ".join(x for x in (country_name(country) if country else "", label) if x) or L("or_relay")


class Row(Btn):
    """Flag + name (+ info) + check mark or chevron; used for the button and for the list."""

    def __init__(self, text, cc, on_click, selected=False, info="", variant="pick", chevron=False, indent=0):
        super().__init__("", variant, selected)
        self.setStyleSheet(f"QPushButton#{variant} {{ padding: 0; }}")
        self.setMinimumHeight(48 if variant == "row" or info else 44)
        self.clicked.connect(lambda *_: on_click())
        self.text_value = f"{text} {info}".strip()
        h = QHBoxLayout(self)
        h.setContentsMargins(12 + (0 if rtl() else indent), 6, 12 + (indent if rtl() else 0), 6)
        h.setSpacing(12)
        flag = QLabel()
        flag.setPixmap(flag_pixmap(cc if len(cc) == 2 else "", 30))
        box = QWidget()
        v = QVBoxLayout(box)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(1)
        name = QLabel(text)
        if selected:
            name.setStyleSheet(f"color:{pal()['primary']};")
        v.addWidget(name)
        parts = [flag, box, name]
        if info:
            sub = QLabel(info)
            sub.setObjectName("hint")
            v.addWidget(sub)
            parts.append(sub)
        h.addWidget(flag)
        h.addWidget(box, 1)
        end = Icon("check", 18, "primary", 2.6) if selected else \
            Icon("chev_left" if rtl() else "chev_right", 20) if chevron else None
        if end is not None:
            h.addWidget(end)
            parts.append(end)
        for w in parts:
            w.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)


def _label(text, name="hint"):
    lab = QLabel(text)
    lab.setObjectName(name)
    lab.setWordWrap(True)
    return lab


def location_fields(add, win, put, enabled=True):
    """'Exit location' button on Home and in Settings. put(**settings) saves and rebuilds."""
    add(_label(L("or_location"), "sub"))
    relays = engine_openrung.cached_relays(core.openrung_dir())

    def open_sheet():
        LocationSheet(win, win.ctl, S.or_country, S.or_relay,
                      lambda cc, rid: put(or_country=cc, or_relay=rid)).exec()

    row = Row(choice_text(S.or_country, S.or_relay, relays), S.or_country, open_sheet,
              variant="row", chevron=True)
    row.setEnabled(enabled)
    add(row)


class _Loader(QObject):
    done = pyqtSignal(bool)


class LocationSheet(Sheet):
    """Automatic, the recent exits, then countries; a country opens into "any relay" and its relays."""

    def __init__(self, parent, ctl, country, relay, on_pick):
        super().__init__(parent, L("or_location"), 400)
        self.ctl, self.current, self._pick = ctl, (country, relay), on_pick
        self.data_dir = core.openrung_dir()
        self.relays = engine_openrung.cached_relays(self.data_dir)
        self.expanded = country or None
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
        self.refresh_btn = dialog_button(L("or_refresh"), lambda *_: self.load(True))
        h.addWidget(self.refresh_btn)
        h.addStretch()
        h.addWidget(dialog_button(L("cancel"), self.reject))
        self.v.addLayout(h)

        self.loader = _Loader()
        self.loader.done.connect(self.loaded)
        self.render()
        self.load(False)

    def load(self, force):
        cf = core.cfg() if self.ctl.phase != "idle" else S
        if self.busy or (not force and not engine_openrung.is_stale(self.data_dir, S.or_refresh_hours, S.or_broker)):
            return
        self.busy = True
        self.refresh_btn.setEnabled(False)
        self.refresh_btn.setText(L("or_refreshing"))
        self.status.hide()
        settings, ways = core.Snapshot(dict(cf.d, or_broker=S.or_broker)), self.ctl.openrung_ways()
        loader = self.loader

        def work():
            try:
                ok = self.ctl.refresh_openrung(settings, ways)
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
        self.relays = engine_openrung.cached_relays(self.data_dir)
        if not ok:
            self.status.setText(L("or_list_failed"))
            self.status.show()
        self.render()

    def pick(self, country, relay):
        self._pick(country, relay)
        self.accept()

    def toggle(self, cc):
        self.expanded = None if self.expanded == cc else cc
        self.render()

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
        self._add(Row(L("region_auto"), "", lambda: self.pick("", ""), self.current == ("", "")))

        if not q:
            shown = []
            for cc, rid in engine_openrung.recents(self.data_dir):
                relay = next((r for r in self.relays if r["id"] == rid), None)
                if rid and relay is None:
                    rid = ""          # a relay that has left the list is offered as its country
                if (cc or rid) and (cc, rid) not in shown:
                    shown.append((cc, rid))
            if shown:
                self._add(_label(L("or_recents"), "sub"))
                for cc, rid in shown:
                    self._add(Row(choice_text(cc, rid, self.relays), cc,
                                  lambda c=cc, r=rid: self.pick(c, r), (cc, rid) == self.current))

        groups = {}
        for r in self.relays:
            groups.setdefault(r["country_code"], []).append(r)
        names = {cc: country_name(cc, items[0]["country"]) for cc, items in groups.items()}
        found = [cc for cc in groups if not q or q in names[cc].lower() or q in cc.lower()
                 or q in groups[cc][0]["country"].lower()]
        if found:
            self._add(_label(L("or_countries"), "sub"))
        for cc in sorted(found, key=names.get):
            items = groups[cc]
            self._add(Row(f"{names[cc] or '?'}  · {len(items)}", cc, lambda c=cc: self.toggle(c),
                          len(cc) == 2 and self.current == (cc, ""), chevron=True))
            if self.expanded != cc:
                continue
            if len(cc) == 2:
                self._add(Row(L("or_any_relay"), cc, lambda c=cc: self.pick(c, ""), indent=24))
            for r in items:
                info = " · ".join(x for x in (r["city"], r["class"]) if x)
                country = engine_openrung.clean_country(cc)
                self._add(Row(r["label"] or r["id"][:8], cc, lambda c=country, i=r["id"]: self.pick(c, i),
                              r["id"] == self.current[1], info, indent=24))
        self.bl.addStretch()


def settings_panel(add, win, put, put_quiet):
    """Settings -> OpenRung. put(**kw) saves and rebuilds; put_quiet(**kw) keeps the text box focused."""
    location_fields(add, win, put)
    add(_label(L("or_broker"), "sub"))
    broker = QLineEdit(S.or_broker)
    broker.setPlaceholderText("https://")
    add(broker)
    hint = _label(L("or_broker_hint"))
    add(hint)

    def changed(value):
        good = engine_openrung.valid_broker(value)
        put_quiet(or_broker=value.strip() if good else "")   # an unfinished address is never used
        broker.setProperty("bad", "false" if good else "true")
        broker.style().unpolish(broker)
        broker.style().polish(broker)
        hint.setText(L("or_broker_hint" if good else "or_broker_invalid"))

    broker.textChanged.connect(changed)
    add(_label(L("or_ip"), "sub"))
    add(Chips([(False, L("auto")), (True, L("or_ip_v4"))], S.or_prefer_ipv4, lambda x: put(or_prefer_ipv4=x)))
    add(_label(L("or_ip_hint")))
    add(_label(L("or_interval"), "sub"))
    add(Chips([(h, L(f"or_interval_{h}")) for h in engine_openrung.REFRESH_HOURS], S.or_refresh_hours,
              lambda x: put(or_refresh_hours=x)))
    b = Btn(L("or_reset"), "tonal", icon="settings")
    # the chosen location and the recents stay (OpenRungRelays.resetSettings)
    b.clicked.connect(lambda *_: put(or_broker="", or_prefer_ipv4=False,
                                     or_refresh_hours=engine_openrung.DEFAULT_REFRESH_HOURS))
    add(b)
