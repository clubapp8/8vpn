"""V2Ray proxies and subscriptions: storage, downloading, the automatic choice, running sing-box with them and the
delay test (port of V2Store, V2Pick, V2Subs, V2rayCore and V2Tester of the Android app). No Qt. The stored keys are those of AppBackup.kt, so a backup can carry them over.
Subscription addresses often hold a private token: they are never written to the log."""
import base64
import http.client
import json
import os
import re
import shutil
import socket
import ssl
import struct
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request

import v2_links

MAX_AGE_MS = 24 * 60 * 60 * 1000
MAX_BYTES = 8 * 1024 * 1024
USER_AGENT = "v2rayN/7.0"
AUTO_SIZE, UNTESTED_SIZE = 8, 20


def now_ms() -> int:
    return int(time.time() * 1000)


def _unique(items) -> list:
    return list(dict.fromkeys(items))


def node_of(link: str):
    """ParsedLink, or None for a link that cannot be used."""
    try:
        return v2_links.parse(link)
    except v2_links.LinkError:
        return None


def rename_link(link: str, name: str) -> str:
    """[link] under another name: vmess (old style) and JSON outbounds keep it inside, the others after "#"."""
    scheme, _, rest = link.partition("://")
    scheme = scheme.lower()
    if scheme == "vmess" and "@" not in rest.split("#")[0].split("?")[0]:
        field = "ps"
    elif scheme == "singbox":
        field = "name"
    else:
        return link.split("#")[0] + "#" + urllib.parse.quote(name, safe="_-!.~'()*")
    try:
        o = json.loads(v2_links.b64d(rest.split("#")[0]).decode("utf-8"))
        o[field] = name
        raw = json.dumps(o, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    except (ValueError, TypeError, v2_links.LinkError):
        return link
    if scheme == "singbox":
        return "singbox://" + base64.urlsafe_b64encode(raw).decode().rstrip("=")
    return f"{scheme}://" + base64.b64encode(raw).decode()


# ------------------------------------------------------------------ automatic choice
def auto(links: list, delays: dict, skip=()) -> list:
    """The few proxies automatic mode hands to sing-box, so that it stays light."""
    pool = [x for x in links if x not in skip] or list(links)
    good = sorted((x for x in pool if delays.get(x, -1) >= 0), key=delays.get)[:AUTO_SIZE]
    untested = [x for x in pool if x not in delays]
    if not good:
        return (untested or pool)[:UNTESTED_SIZE]
    return good + untested[:AUTO_SIZE // 2]


def rank(delay) -> int:
    """Sort key: tested (fastest first), then untested, then failed."""
    if delay is None:
        return 2 ** 31 - 2
    return 2 ** 31 - 1 if delay < 0 else delay


# ------------------------------------------------------------------ download
def _read(sock, n: int) -> bytes:
    data = b""
    while len(data) < n:
        chunk = sock.recv(n - len(data))
        if not chunk:
            raise OSError("the tunnel closed the connection")
        data += chunk
    return data


def _socks_open(proxy, host: str, port: int, timeout: float):
    """A TCP connection to host:port through the SOCKS5 proxy; the name is resolved by the proxy."""
    s = socket.create_connection(proxy, timeout=timeout)
    try:
        s.sendall(b"\x05\x01\x00")
        if _read(s, 2) != b"\x05\x00":
            raise OSError("SOCKS5 refused")
        name = host.encode("idna")
        s.sendall(b"\x05\x01\x00\x03" + bytes([len(name)]) + name + struct.pack(">H", port))
        head = _read(s, 4)
        if head[1] != 0:
            raise OSError(f"SOCKS5 error {head[1]}")
        _read(s, {1: 4, 4: 16}.get(head[3]) or _read(s, 1)[0])
        _read(s, 2)
        return s
    except BaseException:
        s.close()
        raise


def _opener(tunnel):
    """urllib that goes through the SOCKS5 [tunnel], or straight out when it is None. http and https only."""
    class Http(http.client.HTTPConnection):
        def connect(self):
            self.sock = _socks_open(tunnel, self.host, self.port, self.timeout)

    class Https(http.client.HTTPSConnection):
        def connect(self):
            raw = _socks_open(tunnel, self.host, self.port, self.timeout)
            self.sock = ssl.create_default_context().wrap_socket(raw, server_hostname=self.host)

    class HttpHandler(urllib.request.HTTPHandler):
        def http_open(self, req):
            return self.do_open(Http if tunnel else http.client.HTTPConnection, req)

    class HttpsHandler(urllib.request.HTTPSHandler):
        def https_open(self, req):
            return self.do_open(Https if tunnel else http.client.HTTPSConnection, req)

    # built by hand: build_opener would add the file:, ftp: and system proxy handlers
    opener = urllib.request.OpenerDirector()
    for h in (HttpHandler(), HttpsHandler(), urllib.request.HTTPRedirectHandler(),
              urllib.request.HTTPDefaultErrorHandler(), urllib.request.HTTPErrorProcessor()):
        opener.add_handler(h)
    return opener


def _download(url: str, tunnel, timeout: float) -> list:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    response = _opener(tunnel).open(req, timeout=timeout)
    if response is None:   # a redirect led to something that is neither http nor https
        raise OSError("unsupported address")
    with response:
        body = bytearray()
        while len(body) < MAX_BYTES:
            chunk = response.read(16 * 1024)
            if not chunk:
                break
            body += chunk
    links = v2_links.extract(bytes(body).decode("utf-8", "replace"))
    if not links:
        raise OSError("no proxies found")
    return links


def is_url(text: str) -> bool:
    return text.strip().lower().startswith(("http://", "https://"))


def fetch(url: str, tunnel=None, timeout: float = 25.0) -> list:
    """The links of a subscription (plain or base64): through the SOCKS5 [tunnel] = (host, port) when there is
    one, and directly if that fails. Blocking. Raises OSError / ValueError."""
    url = url.strip()
    if not is_url(url):
        raise ValueError("not an http(s) address")
    if tunnel:
        try:
            return _download(url, tunnel, timeout)
        except (OSError, ValueError, http.client.HTTPException):
            pass
    try:
        return _download(url, None, timeout)
    except http.client.HTTPException as e:
        raise OSError(f"bad answer from the server ({type(e).__name__})") from e


# ------------------------------------------------------------------ storage
def empty() -> dict:
    return {"manual": [], "subs": [], "selected": "", "delays": {}, "sorted": False}


def all_links(data: dict) -> list:
    return _unique(data["manual"] + [x for sub in data["subs"] for x in sub["links"]])


def _strings(v) -> list:
    return [x for x in v if isinstance(x, str) and x] if isinstance(v, list) else []


def _number(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def clean(raw) -> dict:
    """A well formed V2Data from anything that was read."""
    d = empty()
    if not isinstance(raw, dict):
        return d
    d["manual"] = _unique(_strings(raw.get("manual")))
    seen = set()
    for sub in raw.get("subs") if isinstance(raw.get("subs"), list) else []:
        url = sub.get("url") if isinstance(sub, dict) else None
        if not isinstance(url, str) or not url or url in seen:
            continue
        seen.add(url)
        updated, name = sub.get("updated"), sub.get("name")
        d["subs"].append({"url": url, "links": _strings(sub.get("links")),
                          "updated": updated if _number(updated) else 0,
                          "name": name if isinstance(name, str) else ""})
    known = set(all_links(d))
    selected = raw.get("selected")
    d["selected"] = selected if isinstance(selected, str) and selected in known else ""   # gone = not selected
    delays = raw.get("delays")
    if isinstance(delays, dict):   # results of proxies that are gone are dropped with them
        d["delays"] = {k: v for k, v in delays.items() if k in known and _number(v)}
    d["sorted"] = raw.get("sorted") is True
    return d


class Store:
    """<data_dir>/data.json. Every change goes through update(), which is safe between threads."""

    def __init__(self, data_dir: str, log=lambda m: None):
        self.path = os.path.join(data_dir, "data.json")
        self.log = log
        self._lock = threading.RLock()
        self._data = None

    def _load(self) -> dict:
        if self._data is None:
            try:
                with open(self.path, encoding="utf-8") as f:
                    self._data = clean(json.load(f))
            except FileNotFoundError:
                self._data = empty()
            except (ValueError, RecursionError):
                # damaged: kept aside, so that the next save does not destroy the only copy
                os.replace(self.path, self.path + ".bad")
                self.log("V2Ray: the saved proxy list could not be read; it was kept as data.json.bad")
                self._data = empty()
        return self._data

    def load(self) -> dict:
        """A copy. A file that cannot be opened right now raises OSError and stays as it is."""
        with self._lock:
            return clean(self._load())

    def update(self, change) -> dict:
        """change(data) edits the copy it gets (or returns a new dict)."""
        with self._lock:
            d = self.load()
            d = clean(change(d) or d)
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(d, f, ensure_ascii=False)
            os.replace(tmp, self.path)
            self._data = d
            return clean(d)

    # ---- proxies
    def add_links(self, text: str) -> int:
        """Adds every usable link in [text] to the manual list; returns how many are new."""
        links = [x for x in v2_links.extract(text) if node_of(x)]
        if not links:
            return 0
        before = len(self.load()["manual"])
        d = self.update(lambda d: d.update(manual=d["manual"] + links))
        return len(d["manual"]) - before

    def select(self, link: str):
        """"" = automatic."""
        self.update(lambda d: d.update(selected=link))

    def set_auto(self, auto_on: bool):
        """Off = keep one proxy: the fastest tested one, else the first."""
        def change(d):
            usable = [x for x in all_links(d) if node_of(x)]
            d["selected"] = "" if auto_on or not usable else min(usable, key=lambda x: rank(d["delays"].get(x)))
        self.update(change)

    def edit_link(self, old: str, link: str) -> bool:
        """An edited proxy of a subscription is kept as a manual copy: an update would undo the change."""
        link = link.strip()
        if node_of(link) is None:
            return False

        def change(d):
            manual = d["manual"]
            d["manual"] = [link if x == old else x for x in manual] if old in manual else manual + [link]
            if d["selected"] == old:
                d["selected"] = link

        self.update(change)
        return True

    def edit_subscription(self, old_url: str, url: str, name: str) -> bool:
        """False for an address that is not http(s) or belongs to another subscription. No download."""
        url = url.strip()
        with self._lock:
            if not is_url(url) or (url != old_url and any(s["url"] == url for s in self.load()["subs"])):
                return False

            def change(d):
                for sub in d["subs"]:
                    if sub["url"] == old_url:
                        sub.update(url=url, name=name.strip())

            self.update(change)
            return True

    def clear_all(self):
        self.update(lambda d: dict(empty(), sorted=d["sorted"]))

    def set_sorted(self, value: bool):
        self.update(lambda d: d.update(sorted=bool(value)))

    def remove(self, links) -> int:
        links = set(links)
        before = len(all_links(self.load()))

        def change(d):
            d["manual"] = [x for x in d["manual"] if x not in links]
            for sub in d["subs"]:
                sub["links"] = [x for x in sub["links"] if x not in links]

        return before - len(all_links(self.update(change)))

    def remove_duplicates(self) -> int:
        """Same server settings under another name; the one picked by hand is kept."""
        with self._lock:
            d, seen, extra = self.load(), set(), []
            for link in sorted(all_links(d), key=lambda x: x != d["selected"]):
                node = node_of(link)
                if node is None:
                    continue
                key = json.dumps(node.json, sort_keys=True)
                if key in seen:
                    extra.append(link)
                seen.add(key)
            return self.remove(extra) if extra else 0

    # ---- subscriptions
    def add_subscription(self, url: str, tunnel=None, name: str = "") -> int:
        """Downloads and saves; an address that is already there is updated. Returns the number of proxies."""
        url = url.strip()
        links = fetch(url, tunnel)

        def change(d):
            for sub in d["subs"]:
                if sub["url"] == url:
                    sub.update(links=links, updated=now_ms())
                    return
            d["subs"].append({"url": url, "links": links, "updated": now_ms(), "name": name})

        self.update(change)
        return len(links)

    def delete_subscription(self, url: str):
        self.update(lambda d: d.update(subs=[s for s in d["subs"] if s["url"] != url]))

    def _refresh(self, urls: list, tunnel) -> int:
        ok = 0
        for url in urls:
            try:
                links = fetch(url, tunnel)
            except (OSError, ValueError):   # it keeps its old proxies
                self.log("V2Ray: a subscription could not be updated")
                continue

            def change(d, url=url, links=links):   # one deleted in the meantime stays deleted
                for sub in d["subs"]:
                    if sub["url"] == url:
                        sub.update(links=links, updated=now_ms())

            self.update(change)
            self.log(f"V2Ray: subscription updated ({len(links)} proxies)")
            ok += 1
        return ok

    def update_all(self, tunnel=None):
        """(updated, total)."""
        urls = [s["url"] for s in self.load()["subs"]]
        return self._refresh(urls, tunnel), len(urls)

    def refresh_stale(self, tunnel=None) -> int:
        """Updates what is older than a day. A time in the future means the clock was changed: stale too."""
        now = now_ms()
        return self._refresh([s["url"] for s in self.load()["subs"] if not 0 <= now - s["updated"] < MAX_AGE_MS],
                             tunnel)


# ------------------------------------------------------------------ sing-box
TEST_HOST, TEST_PORT, TEST_PATH = "cp.cloudflare.com", 80, "/generate_204"
TEST_URL = "https://cp.cloudflare.com/generate_204"
TEST_TIMEOUT = 6.0
TEST_BATCH = 12
CONNECT_LIMIT = 60.0      # seconds to wait for the first answer through the proxies
FIRST_LIMIT = 25.0        # shorter when a new delay test can still follow
CHECK_TIMEOUT = 20

_skip = set()             # proxies that did not connect since the last working connection (memory only)
_measure_lock = threading.Lock()


def singbox_for(singbox: str, data_dir: str, log=print) -> str:
    """Linux: a sing-box with file capabilities (for the TUN) hides its program from the TUN's process rules, so
    its traffic would loop back into the TUN. The proxies then run on a plain copy of the same name."""
    if not sys.platform.startswith("linux"):
        return singbox
    try:
        os.getxattr(singbox, "security.capability")
    except (OSError, AttributeError):
        return singbox
    copy = os.path.join(data_dir, "sing-box")
    try:
        src = os.stat(singbox)
        try:
            dst = os.stat(copy)
            if (dst.st_size, dst.st_mtime_ns) == (src.st_size, src.st_mtime_ns):
                return copy
        except OSError:
            pass
        tmp = copy + ".tmp"
        shutil.copyfile(singbox, tmp)          # data only: the capabilities are not copied
        os.chmod(tmp, 0o755)
        os.utime(tmp, ns=(src.st_atime_ns, src.st_mtime_ns))
        os.replace(tmp, copy)                  # works while the old copy is running
    except OSError as e:
        log(f"V2Ray: could not copy sing-box ({e})")
        return singbox
    return copy


def probe(port: int, timeout: float = TEST_TIMEOUT):
    """One real request through the local SOCKS5 [port]: milliseconds, or None."""
    t0 = time.perf_counter()
    try:
        with _socks_open(("127.0.0.1", port), TEST_HOST, TEST_PORT, timeout) as s:
            s.sendall(f"GET {TEST_PATH} HTTP/1.1\r\nHost: {TEST_HOST}\r\nConnection: close\r\n\r\n".encode())
            head = _read(s, 12)
    except (OSError, ValueError):
        return None
    if not head.startswith(b"HTTP/") or head[9:10] not in (b"2", b"3"):
        return None
    return int((time.perf_counter() - t0) * 1000)


def _sections(nodes: list):
    """(outbounds, endpoints, tags, index): the servers tagged n0, n1, …; index says which node sits where."""
    outbounds, endpoints, tags = [], [], []
    index = {"outbound": [], "endpoint": []}
    for i, node in enumerate(nodes):
        o = dict(node.json, tag=f"n{i}")
        section = "endpoint" if node.endpoint else "outbound"
        (endpoints if node.endpoint else outbounds).append(o)
        index[section].append(i)
        tags.append(f"n{i}")
    return outbounds, endpoints, tags, index


def _config(outbounds, endpoints, inbounds, route) -> dict:
    config = {
        "log": {"level": "warn"},
        # Server names go to a public resolver, not the system one: under the TUN that would loop.
        "dns": {"servers": [{"type": "udp", "tag": "dns", "server": "1.1.1.1"}]},
        "inbounds": inbounds,
        "outbounds": outbounds,
        "route": dict(route, default_domain_resolver="dns"),
    }
    if endpoints:
        config["endpoints"] = endpoints
    return config


def _mixed(tag: str, port: int) -> dict:
    return {"type": "mixed", "tag": tag, "listen": "127.0.0.1", "listen_port": port}


def run_config(port: int, nodes: list):
    """(config, index) of the connection: one mixed port; several nodes are chosen by urltest."""
    outbounds, endpoints, tags, index = _sections(nodes)
    if len(nodes) > 1:
        outbounds.append({"type": "urltest", "tag": "auto", "outbounds": tags, "url": TEST_URL, "interval": "5m"})
    final = "auto" if len(nodes) > 1 else "n0"
    return _config(outbounds, endpoints, [_mixed("in", port)], {"final": final}), index


def test_config(ports: list, nodes: list):
    """(config, index) of the delay test: one local port per node."""
    outbounds, endpoints, _, index = _sections(nodes)
    inbounds = [_mixed(f"in{i}", ports[i]) for i in range(len(nodes))]
    rules = [{"inbound": f"in{i}", "outbound": f"n{i}"} for i in range(len(nodes))]
    return _config(outbounds, endpoints, inbounds, {"rules": rules, "final": "n0"}), index


class V2rayCore:
    """sing-box as a local SOCKS5 + HTTP proxy built from the user's proxies."""

    def __init__(self, singbox: str, data_dir: str, log=lambda m: None, env=None, creationflags=0):
        self.singbox, self.data_dir, self.log = singbox, data_dir, log
        self.env, self.creationflags = env, creationflags
        self.config = os.path.join(data_dir, "config.json")
        self.proc = None
        self.started = []
        self._exe = None

    @property
    def alive(self) -> bool:
        p = self.proc
        return p is not None and p.poll() is None

    def _args(self, command: str, path: str) -> list:
        if self._exe is None:
            self._exe = singbox_for(self.singbox, self.data_dir, self.log)
        return [self._exe, "--disable-color", command, "-c", path]

    def _popen(self, path: str):
        return subprocess.Popen(self._args("run", path), cwd=self.data_dir, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, env=self.env, creationflags=self.creationflags)

    def _write(self, path: str, config: dict):
        # the config holds the proxies' passwords: readable by this user only, deleted after use
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(config, f, ensure_ascii=False)

    def _prepare(self, path: str, nodes: list, build) -> bool:
        """Writes [path] until sing-box accepts it: one entry it refuses would stop the whole config, so that one
        is dropped from [nodes] = [(link, ParsedLink)]. False when nothing usable is left."""
        for _ in range(25):
            if not nodes:
                break
            config, index = build([n for _, n in nodes])
            self._write(path, config)
            r = subprocess.run(self._args("check", path), cwd=self.data_dir, stdout=subprocess.PIPE,
                               stderr=subprocess.STDOUT, env=self.env, creationflags=self.creationflags,
                               timeout=CHECK_TIMEOUT)
            if r.returncode == 0:
                return True
            out = r.stdout.decode("utf-8", "replace")
            m = re.search(r"(outbound|endpoint)s?\[(\d+)\]", out)
            places = index[m.group(1)] if m else []
            if not m or int(m.group(2)) >= len(places):
                self.log(f"V2Ray: config refused: {out[-300:].strip()}")
                return False
            bad = places[int(m.group(2))]
            self.log(f"V2Ray: skipped a proxy that sing-box does not accept ({nodes[bad][1].kind})")
            del nodes[bad]
        return False

    def start(self, port: int, data: dict) -> bool:
        """Starts the chosen proxy, or the best few with automatic choice. False when none is usable.
        Raises OSError / subprocess.SubprocessError when sing-box cannot be run."""
        self.stop()
        os.makedirs(self.data_dir, exist_ok=True)
        links = [data["selected"]] if data["selected"] else auto(all_links(data), data["delays"], set(_skip))
        nodes = [(x, node_of(x)) for x in links]
        nodes = [(x, n) for x, n in nodes if n is not None]
        if not self._prepare(self.config, nodes, lambda ns: run_config(port, ns)):
            self._delete(self.config)
            return False
        self.started = [x for x, _ in nodes]
        self.log("V2Ray: " + (nodes[0][1].kind if len(nodes) == 1 else f"automatic choice among {len(nodes)} proxies"))
        self.proc = self._popen(self.config)
        threading.Thread(target=self._pump, args=(self.proc,), daemon=True).start()
        return True

    def _pump(self, proc):
        try:
            for raw in iter(proc.stdout.readline, b""):
                line = raw.decode("utf-8", "replace").rstrip("\r\n")
                if line and proc is self.proc:
                    self.log(f"V2Ray: {line}")
        except Exception:
            pass

    def skip_started(self):
        """The proxies of this start did not connect: automatic mode takes other ones next time."""
        _skip.update(self.started)

    def connected(self):
        _skip.clear()

    @staticmethod
    def forget_skipped():
        _skip.clear()

    @staticmethod
    def _delete(path: str):
        try:
            os.remove(path)
        except OSError:
            pass

    @staticmethod
    def _end(p):
        try:
            if p.poll() is None:
                p.terminate()
                try:
                    p.wait(2)
                except subprocess.TimeoutExpired:
                    p.kill()
                    p.wait(2)
        except Exception:
            pass

    def stop(self):
        p, self.proc = self.proc, None
        if p is not None:
            self._end(p)
        self._delete(self.config)

    def measure(self, batch: list, stop=None):
        """Sends one real request through each of [batch] = [(link, ParsedLink)] with one short-lived sing-box.
        {link: ms, -1 = failed}; None when the test core could not run or was stopped. Blocking."""
        stopped = stop.is_set if stop is not None else (lambda: False)
        with _measure_lock:
            path = os.path.join(self.data_dir, "test.json")
            nodes, proc = list(batch), None
            failed = {x: -1 for x, _ in batch}
            try:
                os.makedirs(self.data_dir, exist_ok=True)
                sockets = [socket.socket() for _ in batch]   # ports the system says are free right now
                for s in sockets:
                    s.bind(("127.0.0.1", 0))
                ports = [s.getsockname()[1] for s in sockets]
                for s in sockets:
                    s.close()
                if not self._prepare(path, nodes, lambda ns: test_config(ports, ns)):
                    return failed
                proc = self._popen(path)
                threading.Thread(target=lambda p=proc: p.stdout.read(), daemon=True).start()
                up = False
                for _ in range(50):
                    try:
                        socket.create_connection(("127.0.0.1", ports[0]), timeout=0.4).close()
                        up = True
                    except OSError:
                        pass
                    if up or proc.poll() is not None or stopped():
                        break
                    time.sleep(0.1)
                if not up:
                    return None
                result = {}

                def one(i, link):
                    ms = probe(ports[i])
                    result[link] = -1 if ms is None else ms

                threads = [threading.Thread(target=one, args=(i, x), daemon=True) for i, (x, _) in enumerate(nodes)]
                for t in threads:
                    t.start()
                for t in threads:
                    while t.is_alive() and not stopped():
                        t.join(0.2)
                # killed from outside (a connection was started): these results mean nothing
                if stopped() or proc.poll() is not None:
                    return None
                return {**failed, **result}            # entries sing-box refused count as failed
            finally:
                if proc is not None:
                    self._end(proc)
                self._delete(path)


def _nodes(links) -> list:
    return [(x, n) for x, n in ((x, node_of(x)) for x in links) if n is not None]


def rescan(core: V2rayCore, store: Store, stop=None) -> bool:
    """The automatic mode's own test while connecting: stops as soon as enough proxies answer. When none answers
    (usually no internet) the earlier results are left alone."""
    nodes, results = _nodes(all_links(store.load())), {}
    for i in range(0, len(nodes), TEST_BATCH):
        part = core.measure(nodes[i:i + TEST_BATCH], stop)
        if part is None:
            break
        results.update(part)
        if sum(v >= 0 for v in results.values()) >= AUTO_SIZE:
            break
    if not any(v >= 0 for v in results.values()):
        return False

    def change(d):   # older "good" results of proxies not tested now are not to be trusted any more
        d["delays"] = {**{k: v for k, v in d["delays"].items() if v < 0}, **results}

    store.update(change)
    core.forget_skipped()
    return True


class Tester:
    """Delay test of all proxies, on demand only. It goes on when the page is closed (the page of part 21)."""

    def __init__(self, make_core, store: Store, log=lambda m: None, on_progress=lambda p: None):
        self.make_core, self.store, self.log, self.on_progress = make_core, store, log, on_progress
        self.progress = None                 # None = idle, else (tested, total)
        self._thread = None
        self._stop = threading.Event()
        self._lock = threading.Lock()

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self, only=None) -> bool:
        with self._lock:
            if self.running:
                return False
            self._stop = threading.Event()
            self._thread = threading.Thread(target=self._run, args=(only, self._stop), daemon=True)
            self._thread.start()
            return True

    def stop(self):
        self._stop.set()

    def wait(self, timeout=None):
        if self._thread is not None:
            self._thread.join(timeout)

    def _report(self, value):
        self.progress = value
        self.on_progress(value)

    def _run(self, only, stop):
        try:
            core = self.make_core()
            nodes = _nodes(_unique(only) if only is not None else all_links(self.store.load()))
            self._report((0, len(nodes)))
            for i in range(0, len(nodes), TEST_BATCH):
                result = core.measure(nodes[i:i + TEST_BATCH], stop)
                if result is None or stop.is_set():
                    break
                self.store.update(lambda d, r=result: d["delays"].update(r))
                self._report((min(i + TEST_BATCH, len(nodes)), len(nodes)))
        except Exception as e:
            self.log(f"V2Ray: test failed: {type(e).__name__}: {e}")
        finally:
            self._report(None)
