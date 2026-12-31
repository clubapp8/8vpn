"""Home core tabs: Android order, two rows, cores that are not built yet stay hidden."""
import os, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
tmp = tempfile.mkdtemp()
os.environ["XDG_CONFIG_HOME"] = os.environ["XDG_DATA_HOME"] = os.environ["LOCALAPPDATA"] = tmp
import core, main
from PyQt6.QtWidgets import QApplication

app = QApplication([])
assert main.home_tab_rows() == [["aether", "psiphon", "tor", "warp"], ["firefox", "openrung", "lantern", "v2ray"]]
picked = []
t = main.HomeTabs(picked.append)
t.set_items("aether", True, "2.5.0")
assert [list(r.btns) for r in t.rows] == main.home_tab_rows()
assert t.rows[0].btns["aether"].below == "v2.5.0" and t.rows[0].btns["tor"].below == ""
t.rows[1].btns["firefox"].click()
assert picked == ["firefox"]
t.set_items("tor", False, "2.8.8")
assert t.rows[0].btns["aether"].below == "v2.8.8" and not t.rows[0].btns["psiphon"].isEnabled()
for fam in {r.family for r in core.ROUTES.values()}:
    assert core.ROUTES[main.FAMILY_ROUTE[fam]].family == fam
print("OK")
