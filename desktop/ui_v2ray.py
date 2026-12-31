"""V2Ray interface (port of V2rayUi.kt): the button on Home and in the handshake helper, the proxy page with its
subscription tabs, and the subscription page. Depends only on core, engine_v2ray, ui_kit and fx_locations_ui.
Proxy links and subscription addresses hold passwords and tokens: they are never written to the log."""
import os
import threading
import time
from urllib.parse import urlsplit

from PyQt6.QtCore import QAbstractListModel, QEvent, QModelIndex, QObject, QRect, QRectF, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QImage, QImageReader, QKeySequence, QPainter, QPen, QShortcut
from PyQt6.QtWidgets import (QApplication, QFileDialog, QHBoxLayout, QLabel, QLineEdit, QListView, QMenu,
                             QPlainTextEdit, QScrollArea, QStyledItemDelegate, QVBoxLayout, QWidget)

import core
import engine_v2ray
from fx_locations_ui import dialog_button, scrolling
from ui_kit import L, Btn, Card, Sheet, SwitchRow, paint_icon, pal, rtl

TAB_ALL, TAB_MANUAL = "all", "manual"
MAX_QR_SIDE = 2400
_nodes = {}     # link -> (name, kind) or None; lists from subscriptions are long


def node_info(link: str):
    if link not in _nodes:
        if len(_nodes) > 50000:
            _nodes.clear()
        n = engine_v2ray.node_of(link)
        _nodes[link] = None if n is None else (n.name, n.kind)
    return _nodes[link]


def chosen_text(data: dict) -> str:
    if not data["selected"]:
        return L("v2_auto")
    info = node_info(data["selected"])
    return info[0] if info else ""


def load_data() -> dict:
    try:
        return core.v2_store().load()
    except OSError:
        return engine_v2ray.empty()


def sub_title(sub: dict) -> str:
    try:
        host = urlsplit(sub["url"]).hostname
    except ValueError:
        host = None
    return sub["name"] or host or sub["url"]


def qr_links(image: QImage) -> str:
    """The text of every QR code in the picture, one per line ("" = none)."""
    import zxingcpp
    if image.isNull():
        return ""
    if max(image.width(), image.height()) > MAX_QR_SIDE:
        image = image.scaled(MAX_QR_SIDE, MAX_QR_SIDE, Qt.AspectRatioMode.KeepAspectRatio,
                             Qt.TransformationMode.SmoothTransformation)
    # on white with a margin: transparent pictures and tightly cropped codes would not be read
    page = QImage(image.width() + 40, image.height() + 40, QImage.Format.Format_RGB32)
    page.fill(QColor("white"))
    p = QPainter(page)
    p.drawImage(20, 20, image)
    p.end()
    gray = page.convertToFormat(QImage.Format.Format_Grayscale8)
    w, h, step = gray.width(), gray.height(), gray.bytesPerLine()
    bits = gray.constBits()
    bits.setsize(step * h)
    raw = bytes(bits)
    packed = b"".join(raw[y * step:y * step + w] for y in range(h))
    found = zxingcpp.read_barcodes(memoryview(packed).cast("B", (h, w)))
    return "\n".join(r.text for r in found if r.text)


# ------------------------------------------------------------------ home / helper button
def proxy_row(add, win, put):
    """'Proxies (N) · chosen' button; put() without arguments rebuilds the panel after the page is closed."""
    data = load_data()
    b = Btn(L("v2_row", n=len(engine_v2ray.all_links(data)), chosen=chosen_text(data)), "tonal", icon="globe")

    def open_page(*_):
        ProxySheet(win, win.ctl).exec()
        put()

    b.clicked.connect(open_page)
    add(b)
    return b


# ------------------------------------------------------------------ background work
class _Hub(QObject):
    """One for the whole program: the delay test goes on when the page is closed, and results of downloads
    reach the window's thread from here."""
    progress = pyqtSignal()
    loaded = pyqtSignal(str)       # message to show ("" = fine)

    def __init__(self, ctl):
        super().__init__()
        self.ctl = ctl
        self.busy = False
        self.loaded.connect(self._done)     # first connection: runs before the pages' slots
        self.tester = core.v2_tester(ctl._log, lambda _p: self.progress.emit())

    def download(self, work):
        """work() runs on a thread and returns the message to show."""
        if self.busy:
            return
        self.busy = True

        def run():
            try:
                message = work()
            except (OSError, ValueError) as e:
                message = f"{L('v2_failed')}: {type(e).__name__}"    # never the address: it may hold a token
            self.loaded.emit(message)

        threading.Thread(target=run, daemon=True).start()

    def _done(self, _message):
        self.busy = False

    def add_subscription(self, url, name=""):
        store, tunnel = core.v2_store(), self.ctl.v2_tunnel()
        self.download(lambda: (store.add_subscription(url, tunnel, name), "")[1])

    def update_all(self):
        store, tunnel = core.v2_store(), self.ctl.v2_tunnel()

        def work():
            ok, n = store.update_all(tunnel)
            return L("v2_updated", ok=ok, n=n)

        self.download(work)


_hub = None


def hub(ctl) -> _Hub:
    global _hub
    if _hub is None or _hub.ctl is not ctl:
        _hub = _Hub(ctl)
    return _hub


# ------------------------------------------------------------------ small dialogs
def _label(text, name="hint"):
    lab = QLabel(text)
    lab.setObjectName(name)
    lab.setWordWrap(True)
    return lab


def _buttons(sheet, *items):
    h = QHBoxLayout()
    h.addStretch()
    for text, fn in items:
        h.addWidget(dialog_button(text, fn))
    sheet.v.addLayout(h)


class ConfirmSheet(Sheet):
    def __init__(self, parent, title, question):
        super().__init__(parent, title, 340)
        self.v.addWidget(_label(question, "sub"))
        _buttons(self, (L("v2_no"), lambda *_: self.reject()), (L("v2_yes"), lambda *_: self.accept()))


class EditSheet(Sheet):
    """A name and a link or address."""

    def __init__(self, parent, title, name, link, note=""):
        super().__init__(parent, title, 380)
        self.v.addWidget(_label(L("v2_name"), "sub"))
        self.name = QLineEdit(name)
        self.v.addWidget(self.name)
        self.v.addWidget(_label(L("v2_link"), "sub"))
        self.link = QPlainTextEdit(link)
        self.link.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self.link.setFixedHeight(120)
        self.v.addWidget(self.link)
        if note:
            self.v.addWidget(_label(note))
        _buttons(self, (L("cancel"), lambda *_: self.reject()), (L("v2_save"), lambda *_: self.accept()))

    def values(self):
        return self.name.text().strip(), "".join(self.link.toPlainText().split())


# ------------------------------------------------------------------ the list
class _Model(QAbstractListModel):
    def __init__(self):
        super().__init__()
        self.links, self.delays, self.manual, self.selected = [], {}, set(), ""

    def set(self, links, data):
        self.beginResetModel()
        self.links, self.delays = links, data["delays"]
        self.manual, self.selected = set(data["manual"]), data["selected"]
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.links)

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        link = self.links[index.row()]
        if role == Qt.ItemDataRole.UserRole:
            return link
        if role == Qt.ItemDataRole.DisplayRole:
            return node_info(link)[0]
        return None


def ping_color(ms) -> QColor:
    """Green up to 800 ms, orange up to 1500 ms, red above that and for a failed test."""
    if ms is None or ms < 0 or ms > 1500:
        return QColor("#E5484D")
    return QColor("#E68A00" if ms > 800 else "#22A862")


class _Delegate(QStyledItemDelegate):
    """Painted, not widgets: a subscription can hold thousands of proxies."""
    HEIGHT, BUTTON = 62, 36

    def __init__(self, view, on_menu, on_delete):
        super().__init__(view)
        self.on_menu, self.on_delete = on_menu, on_delete

    def sizeHint(self, option, index):
        return QSize(100, self.HEIGHT)

    def _button(self, card: QRect, slot: int) -> QRect:
        x = card.left() + 6 + slot * self.BUTTON if rtl() else card.right() - 6 - (slot + 1) * self.BUTTON
        return QRect(x, card.center().y() - self.BUTTON // 2, self.BUTTON, self.BUTTON)

    def paint(self, p, option, index):
        model, link = index.model(), index.data(Qt.ItemDataRole.UserRole)
        c = pal()
        card = option.rect.adjusted(1, 3, -6, -3)
        picked = link == model.selected
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(QColor(c["primary"] if picked else c["border"]), 1))
        p.setBrush(QColor(c["card2"]))
        p.drawRoundedRect(QRectF(card), 14, 14)

        manual = link in model.manual
        used = (2 if manual else 1) * self.BUTTON + (26 if picked else 0) + 12
        text = card.adjusted(used, 0, -12, 0) if rtl() else card.adjusted(12, 0, -used, 0)
        name, kind = node_info(link)
        side = Qt.AlignmentFlag.AlignRight if rtl() else Qt.AlignmentFlag.AlignLeft
        flags = int(side | Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignAbsolute)
        p.setFont(option.font)
        p.setPen(QColor(c["primary"] if picked else c["text"]))
        line = QRect(text.left(), text.top() + 6, text.width(), 24)
        p.drawText(line, flags, p.fontMetrics().elidedText(name, Qt.TextElideMode.ElideRight, line.width()))

        small = QFont(option.font)
        small.setPixelSize(12)
        p.setFont(small)
        ms = model.delays.get(link)
        ping = "" if ms is None else L("v2_failed_mark") if ms < 0 else f"\u2066{ms} ms\u2069"
        second = QRect(text.left(), text.top() + 30, text.width(), 20)
        p.setPen(QColor(c["sub"]))
        kind = p.fontMetrics().elidedText(kind, Qt.TextElideMode.ElideRight, max(second.width() - 70, 40))
        p.drawText(second, flags, kind)
        if ping:
            shift = p.fontMetrics().horizontalAdvance(kind) + 10
            small.setBold(True)
            p.setFont(small)
            p.setPen(ping_color(ms))
            p.drawText(second.adjusted(0, 0, -shift, 0) if rtl() else second.adjusted(shift, 0, 0, 0), flags, ping)

        more = self._button(card, 0)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(c["sub"]))
        for dx in (-6, 0, 6):
            p.drawEllipse(QRectF(more.center().x() + dx - 1.5, more.center().y() - 1.5, 3.5, 3.5))
        if manual:
            paint_icon(p, "trash", QRectF(self._button(card, 1)).adjusted(9, 9, -9, -9), QColor("#E5484D"), 1.8)
        if picked:
            r = self._button(card, 2 if manual else 1)
            paint_icon(p, "check", QRectF(r).adjusted(10, 10, -10, -10), QColor(c["primary"]), 2.6)
        p.restore()

    def editorEvent(self, event, model, option, index):
        if event.type() == QEvent.Type.MouseButtonRelease and event.button() == Qt.MouseButton.LeftButton:
            card = option.rect.adjusted(1, 3, -6, -3)
            link, pos = index.data(Qt.ItemDataRole.UserRole), event.position().toPoint()
            if self._button(card, 0).contains(pos):
                self.on_menu(link, event.globalPosition().toPoint())
                return True
            if link in model.manual and self._button(card, 1).contains(pos):
                self.on_delete(link)
                return True
        return False


# ------------------------------------------------------------------ the proxy page
class ProxySheet(Sheet):
    def __init__(self, parent, ctl):
        super().__init__(parent, L("v2_title"), 400)
        self.ctl, self.hub, self.store = ctl, hub(ctl), core.v2_store()
        self.tab, self.shown, self.data = TAB_ALL, [], engine_v2ray.empty()

        def row(*widgets):
            h = QHBoxLayout()
            h.setSpacing(8)
            for w in widgets:
                h.addWidget(w, 1)
            self.v.addLayout(h)

        def tonal(text, icon, fn):
            b = Btn(text, "tonal", icon=icon)
            b.clicked.connect(lambda *_: fn())
            return b

        self.v.setSpacing(8)
        self.qr_btn = tonal(L("v2_scan"), "code", self.from_image)
        self.test_btn = tonal(L("v2_test"), "bolt", self.toggle_test)
        row(self.qr_btn, self.test_btn)
        self.subs_btn = tonal(L("v2_subs"), "refresh", self.open_subs)
        self.menu_btn = tonal(L("v2_menu"), "settings", lambda: self.menu_at(self.page_menu(), self.menu_btn))
        row(self.subs_btn, self.menu_btn)
        self.backup_btn = tonal(L("app_backup_short_save"), "copy", self.save_backup)
        self.restore_btn = tonal(L("app_backup_short_restore"), "refresh", self.restore_backup)
        row(self.backup_btn, self.restore_btn)

        self.auto_box = QVBoxLayout()
        self.v.addLayout(self.auto_box)
        self.auto_row = None
        self.v.addWidget(_label(L("v2_auto_hint")))

        self.input = QPlainTextEdit()
        self.input.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self.input.setPlaceholderText("vless:// · vmess:// · https://…")
        self.input.setFixedHeight(56)
        self.v.addWidget(self.input)
        self.add_btn = tonal(L("v2_add_btn"), "check", lambda: self.add(self.input.toPlainText()))
        self.paste_btn = tonal(L("v2_paste"), "copy", self.paste)
        row(self.add_btn, self.paste_btn)
        self.status = _label("")
        self.v.addWidget(self.status)

        tabs = QWidget()
        self.tabs = QHBoxLayout(tabs)
        self.tabs.setContentsMargins(0, 0, 0, 0)
        self.tabs.setSpacing(6)
        self.tab_scroll = QScrollArea()
        self.tab_scroll.setWidgetResizable(True)
        self.tab_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.tab_scroll.setFixedHeight(48)
        self.tab_scroll.setWidget(tabs)
        self.tab_more = dialog_button("⋯", lambda *_: self.menu_at(self.tab_menu(), self.tab_more))
        self.tab_bar = QWidget()
        h = QHBoxLayout(self.tab_bar)
        h.setContentsMargins(0, 0, 0, 0)
        h.addWidget(self.tab_scroll, 1)
        h.addWidget(self.tab_more)
        self.v.addWidget(self.tab_bar)

        self.model = _Model()
        self.list = QListView()
        self.list.setModel(self.model)
        self.list.setItemDelegate(_Delegate(self.list, self.node_menu_at, lambda x: self.remove([x], quiet=True)))
        self.list.setUniformItemSizes(True)
        self.list.setVerticalScrollMode(QListView.ScrollMode.ScrollPerPixel)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.setStyleSheet("QListView { background: transparent; border: none; }")
        self.list.setFixedHeight(self.list_height())
        self.list.clicked.connect(lambda i: self.pick(i.data(Qt.ItemDataRole.UserRole)))
        self.list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self.context_menu)
        self.v.addWidget(self.list)
        QShortcut(QKeySequence(QKeySequence.StandardKey.Paste), self.list, self.paste,
                  context=Qt.ShortcutContext.WidgetShortcut)
        _buttons(self, (L("close"), lambda *_: self.accept()))

        self.hub.progress.connect(self.reload)
        self.hub.loaded.connect(self.on_loaded)
        self.finished.connect(self.detach)
        self.reload()

    @staticmethod
    def list_height() -> int:
        screen = QApplication.primaryScreen()
        h = screen.availableGeometry().height() if screen else 800
        return max(130, min(300, h - 610))    # the whole page stays on a small screen

    def detach(self, *_):
        for signal, slot in ((self.hub.progress, self.reload), (self.hub.loaded, self.on_loaded)):
            try:
                signal.disconnect(slot)
            except TypeError:
                pass

    # ---- rendering
    def reload(self):
        self.data = d = load_data()
        urls = [s["url"] for s in d["subs"]]
        if not (self.tab in urls or (self.tab == TAB_MANUAL and d["manual"])):
            self.tab = TAB_ALL        # a subscription that is gone, or an empty "manual" tab
        if self.tab == TAB_ALL:
            links = engine_v2ray.all_links(d)
        elif self.tab == TAB_MANUAL:
            links = d["manual"]
        else:
            links = next(s["links"] for s in d["subs"] if s["url"] == self.tab)
        links = [x for x in links if node_info(x)]
        if d["sorted"]:
            links = sorted(links, key=lambda x: engine_v2ray.rank(d["delays"].get(x)))
        self.shown = links
        pos = self.list.verticalScrollBar().value()
        self.model.set(links, d)
        self.list.doItemsLayout()
        self.list.verticalScrollBar().setValue(pos)

        if self.auto_row is None or self.auto_value != (not d["selected"]):
            if self.auto_row is not None:
                self.auto_row.hide()
                self.auto_row.deleteLater()
            self.auto_value = not d["selected"]
            self.auto_row = SwitchRow(L("v2_auto"), self.auto_value, self.set_auto)
            self.auto_box.addWidget(self.auto_row)

        self.render_tabs()
        running, progress = self.hub.tester.running, self.hub.tester.progress
        self.test_btn.setText(L("v2_test_stop" if running else "v2_test"))
        self.test_btn.setEnabled(running or bool(links))
        busy = self.hub.busy
        for w in (self.qr_btn, self.add_btn, self.paste_btn):
            w.setEnabled(not busy)
        if busy:
            self.status.setText(L("v2_loading"))
        elif running and progress:
            self.status.setText(L("v2_testing", done=progress[0], n=progress[1]))
        elif self.status.text().startswith(L("v2_testing", done=0, n=0).split("0")[0]):
            self.status.setText("")

    def render_tabs(self):
        d = self.data
        items = [(TAB_ALL, f"{L('v2_all')} ({len(engine_v2ray.all_links(d))})")]
        if d["manual"]:
            items.append((TAB_MANUAL, f"{L('v2_manual')} ({len(d['manual'])})"))
        items += [(s["url"], f"{sub_title(s)[:24]} ({len(s['links'])})") for s in d["subs"]]
        self.tab_bar.setVisible(bool(d["subs"]))
        while self.tabs.count():
            w = self.tabs.takeAt(0).widget()
            if w:
                w.hide()
                w.deleteLater()
        for key, text in items:
            b = Btn(text, "chip", key == self.tab)
            b.clicked.connect(lambda _=False, k=key: self.pick_tab(k))
            b.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            b.customContextMenuRequested.connect(
                lambda _p, k=key, w=b: (self.pick_tab(k), self.menu_at(self.tab_menu(), self.tab_more)))
            self.tabs.addWidget(b)
        self.tabs.addStretch()

    def pick_tab(self, key):
        self.tab = key
        self.reload()

    def say(self, text):
        self.status.setText(text)

    def on_loaded(self, message):
        self.reload()
        self.say(message)

    # ---- changes
    def changed(self, before: str):
        """After a change to the store: a new choice reconnects a running session."""
        self.reload()
        if self.data["selected"] != before:
            self.ctl.v2_changed()

    def _apply(self, action):
        """Runs a change of the store; a disk error is shown, not raised."""
        before = self.data["selected"]
        try:
            result = action()
        except OSError as e:
            self.say(str(e.strerror or type(e).__name__))
            return None
        self.changed(before)
        return result

    def pick(self, link):
        self._apply(lambda: self.store.select(link))

    def set_auto(self, on):
        self._apply(lambda: self.store.set_auto(on))

    def add(self, text) -> bool:
        text = text.strip()
        self.say("")
        if engine_v2ray.is_url(text) and len(text.split()) == 1:
            self.input.clear()
            self.hub.add_subscription(text)
            self.reload()
            return True
        if not any(node_info(x) for x in engine_v2ray.v2_links.extract(text)):
            self.say(L("v2_nothing"))
            return False
        self._apply(lambda: self.store.add_links(text))
        self.input.clear()
        return True

    def paste(self):
        cb = QApplication.clipboard()
        if cb.text().strip():
            self.add(cb.text())
        elif not cb.image().isNull():        # a screenshot of a QR code
            self.add_qr(cb.image())
        else:
            self.say(L("v2_nothing"))

    def add_qr(self, image):
        try:
            text = qr_links(image)
        except (ImportError, ValueError, RuntimeError, TypeError) as e:
            self.ctl._log(f"V2Ray: the QR code could not be read: {type(e).__name__}")
            text = ""
        if not text or not self.add(text):
            self.say(L("v2_no_qr"))

    def from_image(self):
        path, _ = QFileDialog.getOpenFileName(self, L("v2_scan"), os.path.expanduser("~"),
                                              f"{L('v2_images')} (*.png *.jpg *.jpeg *.bmp *.gif *.webp)")
        if path:
            reader = QImageReader(path)
            reader.setAutoTransform(True)
            self.add_qr(reader.read())

    def remove(self, links, quiet=False):
        n = self._apply(lambda: self.store.remove(links))
        if n is not None and not quiet:
            self.say(L("v2_removed", n=n))

    def remove_duplicates(self):
        n = self._apply(self.store.remove_duplicates)
        if n is not None:
            self.say(L("v2_removed", n=n))

    def remove_all(self):
        if ConfirmSheet(self, L("v2_remove_all"), L("v2_remove_all_ask")).exec():
            self.hub.tester.stop()
            self._apply(self.store.clear_all)

    def toggle_test(self, links=None):
        t = self.hub.tester
        if t.running:
            t.stop()
        else:
            t.start(list(links if links is not None else self.shown))
        self.reload()

    def copy(self, text):
        QApplication.clipboard().setText(text)
        self.say(L("v2_copied"))

    def edit_node(self, link):
        old_name = node_info(link)[0]
        note = "" if link in self.data["manual"] else L("v2_edit_copy_hint")
        sheet = EditSheet(self, L("v2_edit"), old_name, link, note)
        if not sheet.exec():
            return
        name, new = sheet.values()
        if name and name != old_name:
            new = engine_v2ray.rename_link(new, name)
        if self._apply(lambda: self.store.edit_link(link, new)) is False:
            self.say(L("v2_nothing"))

    # ---- the app's backup (also in Settings -> Backup)
    def save_backup(self):
        self.parentWidget().backup.save(self)

    def restore_backup(self):
        self.parentWidget().backup.restore(self, on_done=self.reload)

    # ---- subscriptions of one tab / the subscription page
    def open_subs(self):
        before = self.data["selected"]
        SubsSheet(self, self.ctl).exec()
        self.changed(before)

    def update_sub(self, sub):
        self.hub.add_subscription(sub["url"])
        self.reload()

    # ---- menus
    def _menu(self, entries) -> QMenu:
        m = QMenu(self)
        for text, fn, enabled in entries:
            a = m.addAction(text)
            a.setEnabled(enabled)
            a.triggered.connect(lambda _=False, f=fn: f())
        return m

    @staticmethod
    def menu_at(menu, widget):
        menu.exec(widget.mapToGlobal(widget.rect().bottomLeft()))

    def node_menu(self, link) -> QMenu:
        idle = not self.hub.tester.running
        return self._menu([
            (L("v2_test_one"), lambda: self.toggle_test([link]), idle),
            (L("v2_copy"), lambda: self.copy(link), True),
            (L("v2_edit"), lambda: self.edit_node(link), True),
            (L("v2_delete"), lambda: self.remove([link], quiet=True), True)])

    def node_menu_at(self, link, pos):
        self.node_menu(link).exec(pos)

    def context_menu(self, pos):
        i = self.list.indexAt(pos)
        if i.isValid():
            self.node_menu_at(i.data(Qt.ItemDataRole.UserRole), self.list.viewport().mapToGlobal(pos))

    def page_menu(self) -> QMenu:
        idle, free = not self.hub.tester.running, not self.hub.busy
        failed = [k for k, v in self.data["delays"].items() if v < 0]
        m = self._menu([
            (L("v2_update_all"), self.update_all, free),
            (L("v2_sort"), lambda: self._apply(lambda: self.store.set_sorted(not self.data["sorted"])), True),
            (L("v2_remove_failed"), lambda: self.remove(failed), idle),
            (L("v2_remove_dup"), self.remove_duplicates, idle),
            (L("v2_remove_all"), self.remove_all, True)])
        sort = m.actions()[1]
        sort.setCheckable(True)
        sort.setChecked(self.data["sorted"])
        return m

    def update_all(self):
        if not self.data["subs"]:
            self.say(L("v2_no_subs"))
            return
        self.hub.update_all()
        self.reload()

    def tab_menu(self) -> QMenu:
        sub = next((s for s in self.data["subs"] if s["url"] == self.tab), None)
        entries = [(L("v2_test"), self.toggle_test, not self.hub.tester.running and bool(self.shown))]
        if sub:
            entries += [(L("v2_update"), lambda: self.update_sub(sub), not self.hub.busy),
                        (L("v2_copy"), lambda: self.copy(sub["url"]), True),
                        (L("v2_edit"), lambda: self.edit_sub(sub), True),
                        (L("v2_delete"), lambda: self.delete_sub(sub), True)]
        else:
            if self.tab == TAB_ALL:
                entries.append((L("v2_update_all"), self.update_all, not self.hub.busy))
            entries.append((L("v2_copy"), lambda: self.copy("\n".join(self.shown)), bool(self.shown)))
        return self._menu(entries)

    def edit_sub(self, sub, parent=None):
        sheet = EditSheet(parent or self, L("v2_edit"), sub["name"], sub["url"])
        if not sheet.exec():
            return
        name, url = sheet.values()
        ok = self._apply(lambda: self.store.edit_subscription(sub["url"], url, name))
        if ok is False:
            self.say(L("v2_nothing"))
        elif ok and url != sub["url"]:
            self.tab = url
            self.hub.add_subscription(url)
            self.reload()

    def delete_sub(self, sub, parent=None):
        if ConfirmSheet(parent or self, sub_title(sub), L("v2_sub_delete_ask")).exec():
            self._apply(lambda: self.store.delete_subscription(sub["url"]))


class SubsSheet(Sheet):
    """The subscription page: add, update, copy, edit, delete."""

    def __init__(self, page: ProxySheet, ctl):
        super().__init__(page, L("v2_subs"), 400)
        self.page, self.hub = page, page.hub
        self.add_btn = Btn(L("v2_sub_add"), "tonal", icon="check")
        self.add_btn.clicked.connect(lambda *_: self.add())
        self.all_btn = Btn(L("v2_update_all"), "tonal", icon="refresh")
        self.all_btn.clicked.connect(lambda *_: self.update_all())
        self.v.addWidget(self.add_btn)
        self.v.addWidget(self.all_btn)
        self.status = _label("")
        self.v.addWidget(self.status)
        body = QWidget()
        self.bl = QVBoxLayout(body)
        self.bl.setContentsMargins(0, 0, 6, 0)
        self.bl.setSpacing(8)
        sc = scrolling(body)
        sc.setFixedHeight(page.list_height() + 80)
        self.v.addWidget(sc)
        _buttons(self, (L("close"), lambda *_: self.accept()))
        self.hub.loaded.connect(self.on_loaded)
        self.finished.connect(self.detach)
        self.render()

    def detach(self, *_):
        try:
            self.hub.loaded.disconnect(self.on_loaded)
        except TypeError:
            pass

    def on_loaded(self, message):
        self.render()
        self.status.setText(message)

    def render(self):
        while self.bl.count():
            w = self.bl.takeAt(0).widget()
            if w:
                w.hide()
                w.deleteLater()
        self.subs = load_data()["subs"]
        busy = self.hub.busy
        self.add_btn.setEnabled(not busy)
        self.all_btn.setEnabled(not busy and bool(self.subs))
        self.status.setText(L("v2_loading") if busy else "" if self.subs else L("v2_no_subs"))
        for sub in self.subs:
            card = Card()
            v = QVBoxLayout(card)
            v.setContentsMargins(12, 10, 12, 8)
            v.setSpacing(4)
            v.addWidget(QLabel(sub_title(sub)[:40]))
            url = _label(sub["url"] if len(sub["url"]) <= 46 else sub["url"][:45] + "…")
            url.setWordWrap(False)
            url.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
            v.addWidget(url)
            when = ""
            if sub["updated"] > 0:
                when = time.strftime(" · %Y-%m-%d %H:%M", time.localtime(sub["updated"] / 1000))
            v.addWidget(_label(L("v2_sub_count", n=len(sub["links"])) + when))
            h = QHBoxLayout()
            for key, fn in (("v2_update", self.update_one), ("v2_copy", self.copy),
                            ("v2_edit", self.edit), ("v2_delete", self.delete)):
                b = dialog_button(L(key), lambda _=False, f=fn, x=sub: f(x))
                b.setEnabled(not busy or key == "v2_copy")
                h.addWidget(b)
            h.addStretch()
            v.addLayout(h)
            self.bl.addWidget(card)
        self.bl.addStretch()

    def add(self):
        sheet = EditSheet(self, L("v2_sub_add"), "", "")
        if not sheet.exec():
            return
        name, url = sheet.values()
        if not engine_v2ray.is_url(url):
            self.status.setText(L("v2_nothing"))
            return
        self.hub.add_subscription(url, name)
        self.render()

    def update_all(self):
        self.hub.update_all()
        self.render()

    def update_one(self, sub):
        self.hub.add_subscription(sub["url"])
        self.render()

    def copy(self, sub):
        QApplication.clipboard().setText(sub["url"])
        self.status.setText(L("v2_copied"))

    def edit(self, sub):
        self.page.edit_sub(sub, self)
        self.render()

    def delete(self, sub):
        self.page.delete_sub(sub, self)
        self.render()
