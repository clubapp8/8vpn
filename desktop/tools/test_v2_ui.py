"""V2Ray page (part 21): adding (text, clipboard, QR image), tabs, choosing, editing, subscriptions, delay test
and the reconnect request. Offscreen Qt; downloads and the test core are replaced."""
import json, os, sys, tempfile, time
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
tmp = tempfile.mkdtemp()
os.environ["APPDATA"] = os.environ["LOCALAPPDATA"] = os.environ["XDG_DATA_HOME"] = os.environ["XDG_CONFIG_HOME"] = tmp
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import core
core.DATA_DIR = tmp
core.SETTINGS_FILE = os.path.join(tmp, "settings.json")
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor, QImage, QPainter
from PyQt6.QtWidgets import QApplication
import engine_v2ray as v2
import ui_v2ray as ui
import v2_links

app = QApplication([])
a = "ss://YWVzLTEyOC1nY206cHc@127.0.0.1:1001#alpha"
b = "vless://11111111-2222-3333-4444-555555555555@example.com:443?security=tls&sni=example.com#beta"
assert v2.node_of(a) and v2.node_of(b)


def pump(until, limit=5.0):
    t = time.time()
    while not until() and time.time() - t < limit:
        app.processEvents()
        time.sleep(0.01)
    app.processEvents()
    assert until()


# ---- renaming keeps the server
import base64
vm = "vmess://" + base64.b64encode(json.dumps({"v": "2", "ps": "old", "add": "example.com", "port": "443",
                                               "id": "11111111-2222-3333-4444-555555555555"}).encode()).decode()
for x in (a, b, vm):
    y = v2.rename_link(x, "نام نو")
    assert v2.node_of(y).name == "نام نو" and v2.node_of(y).json == v2.node_of(x).json, y


class Ctl:
    phase, changes, logs = "idle", 0, []

    def v2_changed(self): self.changes += 1
    def v2_tunnel(self): return None
    def _log(self, line): self.logs.append(line)


ctl = Ctl()
page = ui.ProxySheet(None, ctl)
assert page.model.rowCount() == 0 and not page.test_btn.isEnabled() and page.tab_bar.isHidden()
assert not page.add("hello") and page.status.text() == ui.L("v2_nothing")
assert page.add(a + "\n" + b) and page.model.rowCount() == 2

# ---- choosing asks a running session to reconnect
page.pick(b)
assert page.data["selected"] == b and ctl.changes == 1
page.set_auto(True)
assert page.data["selected"] == "" and ctl.changes == 2
page.store.update(lambda d: d["delays"].update({a: 900, b: 100}))
page.reload()
page.set_auto(False)
assert page.data["selected"] == b            # the fastest
page._apply(lambda: page.store.set_sorted(True))
assert page.shown == [b, a]
page.grab()                                  # the delegate paints
for m in (page.node_menu(a), page.page_menu(), page.tab_menu()):
    assert m.actions()

# ---- editing and deleting
n = ctl.changes
new = v2.rename_link(b, "gamma")
assert page._apply(lambda: page.store.edit_link(b, new)) and page.data["selected"] == new and ctl.changes == n + 1
page.remove([new])
assert page.data["selected"] == "" and page.shown == [a]

# ---- subscriptions: tabs, a manual copy of an edited one, failure does not show the address
real_fetch = v2.fetch
v2.fetch = lambda url, tunnel=None, timeout=25: [b]
url = "https://sub.example.com/path?token=SECRET"
page.add(url)
pump(lambda: not page.hub.busy and len(page.data["subs"]) == 1)
assert not page.tab_bar.isHidden()
page.pick_tab(url)
assert page.shown == [b]
page.pick_tab(ui.TAB_MANUAL)
assert page.shown == [a]
page.pick_tab(url)
assert page.store.edit_link(b, v2.rename_link(b, "copy"))
page.reload()
assert len(page.data["manual"]) == 2 and page.data["subs"][0]["links"] == [b]
assert not page.store.edit_subscription(url, "ftp://x", "")
assert page.store.edit_subscription(url, url, "My list") and ui.sub_title(page.store.load()["subs"][0]) == "My list"
sheet = ui.SubsSheet(page, ctl)
sheet.grab()


def fail(*_a, **_k):
    raise OSError(url)


v2.fetch = fail
page.add("https://other.example.com/?token=SECRET2")
pump(lambda: not page.hub.busy)
assert page.status.text().startswith(ui.L("v2_failed")) and "SECRET" not in page.status.text()
assert not any("SECRET" in x for x in ctl.logs)
sheet.accept()
page.store.delete_subscription(url)
page.reload()
assert page.tab == ui.TAB_ALL and page.tab_bar.isHidden()
v2.fetch = real_fetch


# ---- the delay test reaches the page
class Core:
    def measure(self, nodes, stop=None):
        return {x: 42 for x, _ in nodes}


page.hub.tester.make_core = lambda: Core()
page.toggle_test()
pump(lambda: not page.hub.tester.running and page.data["delays"].get(a) == 42)

# ---- QR code from an image and from the clipboard
import zxingcpp


def qr(text):
    write = getattr(zxingcpp, "create_barcode", None)
    if write:     # zxing-cpp 3
        img = zxingcpp.write_barcode_to_image(write(text, zxingcpp.BarcodeFormat.QRCode), scale=4)
    else:
        img = zxingcpp.write_barcode(zxingcpp.BarcodeFormat.QRCode, text, 300, 300)
    m = memoryview(img)
    h, w = m.shape[:2]
    return QImage(m.tobytes(), w, h, w, QImage.Format.Format_Grayscale8).copy()


page.store.clear_all()
page.reload()
image = qr(a)
assert ui.qr_links(image) == a
assert ui.qr_links(QImage()) == ""
page.add_qr(image)
assert page.data["manual"] == [a]
blank = QImage(50, 50, QImage.Format.Format_RGB32)
blank.fill(QColor("white"))
page.add_qr(blank)
assert page.status.text() == ui.L("v2_no_qr")
page.accept()

# ---- the button on Home and in the helper, in both languages
import main
for lang in ("fa", "en"):
    core.S.d.update(language=lang, route="v2ray")
    w = main.MainWindow(core.Controller())
    w.show()
    app.processEvents()
    texts = [x.text() for x in w.home.findChildren(ui.Btn)]
    assert any(t == ui.L("v2_row", n=1, chosen=ui.L("v2_auto")) for t in texts), texts
    w.hide()

# ---- the controller only reconnects a connected session that runs the proxies
c = core.Controller()
c.v2_changed()
assert not c._v2_changed.is_set()
print("OK")
