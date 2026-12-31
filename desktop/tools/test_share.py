"""Share button (part 23): the shared port opens and closes during a session without touching the connection.
Real sockets on loopback; the cores are not started."""
import os, socket, sys, tempfile, threading
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
tmp = tempfile.mkdtemp()
os.environ["APPDATA"] = os.environ["LOCALAPPDATA"] = os.environ["XDG_DATA_HOME"] = os.environ["XDG_CONFIG_HOME"] = tmp
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import core
core.DATA_DIR = tmp
core.SETTINGS_FILE = os.path.join(tmp, "settings.json")
from core import S


def listener():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    s.listen(8)
    return s


def free():
    s = listener()
    p = s.getsockname()[1]
    s.close()
    return p


# a stand-in for the exit SOCKS5 port of the core: echoes what it gets
exit_srv = listener()


def echo(c):
    while True:
        d = c.recv(1024)
        if not d:
            return
        c.sendall(d)


def accept():
    while True:
        c, _ = exit_srv.accept()
        threading.Thread(target=echo, args=(c,), daemon=True).start()


threading.Thread(target=accept, daemon=True).start()
port = free()
S.set(share_all=False, share_all_host="127.0.0.1", share_all_port=port, socks_port=exit_srv.getsockname()[1],
      route="aether", free_ports=False)
core.LOCAL["host"] = "127.0.0.1"


def is_open():
    return core.port_open(port)


def round_trip():
    c = socket.create_connection(("127.0.0.1", port), timeout=3)
    c.sendall(b"\x05\x01\x00")
    assert c.recv(3) == b"\x05\x01\x00"
    return c


ctl = core.Controller()
# no session: nothing is opened
S.set(share_all=True)
assert ctl.apply_share() is None and not is_open()
S.set(share_all=False)

# a session starts; the switch was tapped after its settings were copied
s = ctl._cur = core.Eff(core.Snapshot(S.d))
S.set(share_all=True)
ctl._start_gateway(s)
assert is_open() and s.share_all
# off and on again at once, with a client connected each time
def is_cut(c) -> bool:
    try:
        return c.recv(64) == b""
    except socket.timeout:
        return False
    except OSError:
        return True


for _ in range(3):
    c = round_trip()
    S.set(share_all=False)
    assert ctl.apply_share() is None and not is_open() and not s.share_all
    assert is_cut(c), "a connected device is still served after sharing was switched off"
    c.close()
    S.set(share_all=True)
    assert ctl.apply_share() is None and is_open() and s.share_all
round_trip().close()

# a port another program holds: an error key, the session keeps running
S.set(share_all=False)
ctl.apply_share()
other = listener()
S.set(share_all=True, share_all_port=other.getsockname()[1])
assert ctl.apply_share() == "share_all_failed" and not s.share_all and not ctl._stop.is_set()
other.close()

# after the session ended the switch opens nothing
S.set(share_all_port=port)
ctl._stop_gateway()
assert ctl.apply_share() is None and not is_open()
print("share: OK")
