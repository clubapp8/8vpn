"""V2Ray storage and subscriptions (engine_v2ray.py), against a local HTTP server and a local SOCKS5 proxy."""
import base64, json, os, select, socket, socketserver, struct, sys, tempfile, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import engine_v2ray as E

A, B, C = "trojan://p@a.example:443#a", "trojan://p@b.example:443#b", "trojan://p@c.example:443#c"
pages = {"/plain": f"{A}\n{B}\n", "/b64": base64.b64encode(f"{B}\n{C}".encode()).decode(), "/empty": "nothing"}
seen = []

class Web(BaseHTTPRequestHandler):
    def do_GET(self):
        seen.append((self.path, self.headers["User-Agent"]))
        if self.path in ("/moved", "/tofile", "/toftp"):
            self.send_response(302)
            self.send_header("Location", {"/moved": "/plain", "/tofile": "file:///etc/hostname",
                                          "/toftp": "ftp://127.0.0.1:1/x"}[self.path])
            return self.end_headers()
        body = pages.get(self.path)
        self.send_response(200 if body else 404)
        self.end_headers()
        self.wfile.write((body or "").encode())
    def log_message(self, *a): pass

via_socks = []

class Socks(socketserver.BaseRequestHandler):
    def handle(self):
        c = self.request
        c.recv(3); c.sendall(b"\x05\x00")
        head = c.recv(5)
        host = c.recv(head[4]).decode()
        port = struct.unpack(">H", c.recv(2))[0]
        via_socks.append(host)
        with socket.create_connection(("127.0.0.1", port)) as up:
            c.sendall(b"\x05\x00\x00\x01" + b"\x00" * 6)
            while True:
                for s in select.select([c, up], [], [], 5)[0] or [None]:
                    data = s.recv(65536) if s else b""
                    if not data:
                        return
                    (up if s is c else c).sendall(data)

def serve(cls, handler):
    srv = cls(("127.0.0.1", 0), handler)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv.server_address[1]

web = f"http://127.0.0.1:{serve(ThreadingHTTPServer, Web)}"
socks = ("127.0.0.1", serve(socketserver.ThreadingTCPServer, Socks))

def fails(fn, *a):
    try:
        fn(*a)
    except (OSError, ValueError):
        return True
    return False

# ---- download
assert E.fetch(web + "/plain") == [A, B] and seen[-1] == ("/plain", E.USER_AGENT) and not via_socks
assert E.fetch(web + "/b64", socks) == [B, C] and via_socks
assert E.fetch(web + "/moved") == [A, B]
assert E.fetch(web + "/plain", ("127.0.0.1", 1)) == [A, B]        # dead tunnel: straight out
for path in ("/empty", "/missing", "/tofile", "/toftp"):
    assert fails(E.fetch, web + path), path
assert fails(E.fetch, "file:///etc/hostname") and fails(E.fetch, "ftp://x/y")

# ---- storage
folder = tempfile.mkdtemp()
log = []
st = E.Store(folder, log.append)
assert st.load() == E.empty() and not os.path.exists(st.path)
assert st.add_links(f"{A} junk vless://broken {A}") == 1 and st.add_links("nothing") == 0
assert st.add_subscription(web + "/b64", name="two") == 2 and st.add_subscription(web + "/b64") == 2
d = st.load()
assert len(d["subs"]) == 1 and d["subs"][0]["name"] == "two" and E.all_links(d) == [A, B, C]
d["manual"].append("x")
assert st.load()["manual"] == [A]                                   # load() hands out copies

st.select(C)
st.update(lambda d: d.update(delays={C: 50, A: -1, "gone": 3}))
assert st.load()["selected"] == C and st.load()["delays"] == {C: 50, A: -1}
assert E.Store(folder).load() == st.load()                          # survives a restart
assert st.remove([C]) == 1
assert st.load()["selected"] == "" and st.load()["delays"] == {A: -1}
assert st.remove(["not there"]) == 0

same = "trojan://p@a.example:443#other-name"
st.add_links(same)
st.select(same)
assert st.remove_duplicates() == 1 and st.load()["manual"] == [same]

# updates: only what is older than a day or from the future; failures keep the old proxies
assert st.refresh_stale() == 0
for stamp in (E.now_ms() - E.MAX_AGE_MS - 1000, E.now_ms() + 3600_000, 0):
    st.update(lambda d: d["subs"][0].update(updated=stamp, links=[A]))
    assert st.refresh_stale(socks) == 1 and st.load()["subs"][0]["links"] == [B, C]
pages["/b64"] = "nothing"
assert st.update_all() == (0, 1) and st.load()["subs"][0]["links"] == [B, C]
assert log[-1] == "V2Ray: a subscription could not be updated" and not any(web in x for x in log)
st.delete_subscription(web + "/b64")
assert st.load()["subs"] == []

# a damaged file is kept aside, never silently overwritten
with open(st.path, "w") as f:
    f.write("{broken")
st2 = E.Store(folder)
assert st2.load() == E.empty()
st2.add_links(B)
assert open(st.path + ".bad").read() == "{broken" and st2.load()["manual"] == [B]
assert E.clean({"subs": [1, {"url": 5}, {"url": "u", "links": "x", "updated": True}], "sorted": 1})["subs"] == \
    [{"url": "u", "links": [], "updated": 0, "name": ""}]

# many writers at once lose nothing
ts = [threading.Thread(target=st2.add_links, args=(f"trojan://p@h{i}:1",)) for i in range(30)]
[t.start() for t in ts]; [t.join() for t in ts]
assert len(st2.load()["manual"]) == 31

# ---- automatic choice
links = [str(i) for i in range(40)]
assert E.auto(links, {}) == links[:20]
delays = {str(i): 100 - i for i in range(12)}
delays["12"] = -1
assert E.auto(links, delays) == [str(i) for i in range(11, 3, -1)] + links[13:17]
assert E.auto(["a", "b"], {}, {"a"}) == ["b"] and E.auto(["a"], {}, {"a"}) == ["a"]
assert E.auto(["a"], {"a": -1}) == ["a"] and E.auto([], {}) == []
assert sorted([None, -1, 5], key=E.rank) == [5, None, -1]
print("OK")
