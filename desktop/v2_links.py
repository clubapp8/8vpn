"""Share links (vless / vmess / trojan / ss / hysteria2 / hysteria / tuic / wireguard / socks / raw sing-box JSON)
to sing-box outbounds or WireGuard endpoints. A port of android-ref V2Links.kt with the same rules. No Qt."""
import base64
import json
import re
from urllib.parse import unquote


class LinkError(Exception):
    pass


class ParsedLink:
    """[json] has no tag yet. [udp]: carried over UDP, so a TCP ping means nothing for it."""

    def __init__(self, name, data, endpoint, kind, udp):
        self.name, self.json, self.endpoint, self.kind, self.udp = name, data, endpoint, kind, udp

    @property
    def proto(self) -> str:
        return self.json.get("type", "")

    @property
    def host(self) -> str:
        return self.json.get("server", "")

    @property
    def port(self) -> int:
        return self.json.get("server_port", 0)


SCHEMES = ("vless", "vmess", "trojan", "ss", "hysteria2", "hy2", "hysteria", "tuic", "wireguard", "wg",
           "socks5", "socks", "singbox")
_LINK_RE = re.compile("(?:" + "|".join(SCHEMES) + r")://[^\s\"'<>]+", re.I | re.A)

# sing-box says "Go-http-client" on WebSocket / HTTPUpgrade unless told otherwise, and some fronts drop that.
BROWSER_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
              "Chrome/131.0.0.0 Safari/537.36")
FINGERPRINTS = ("chrome", "firefox", "edge", "safari", "360", "qq", "ios", "android", "random", "randomized")


# ------------------------------------------------------------------ helpers
def b64d(text: str) -> bytes:
    s = "".join(text.split()).replace("-", "+").replace("_", "/")
    return base64.b64decode((s + "=" * ((4 - len(s) % 4) % 4)).encode("utf-8"))


def _b64s(text: str) -> str:
    return b64d(text).decode("utf-8", "replace")


def _dec(s: str) -> str:
    """Percent decoding that keeps "+"; a broken escape leaves the text as it is."""
    return s if re.search(r"%(?![0-9A-Fa-f]{2})", s) else unquote(s)


def _int(v):
    """Kotlin toIntOrNull."""
    if v is None or not re.fullmatch(r"[+-]?[0-9]{1,10}", v):
        return None
    n = int(v)
    return n if -2 ** 31 <= n < 2 ** 31 else None


def _port_ok(n) -> bool:
    return n is not None and 1 <= n <= 65535


def _truthy(v) -> bool:
    return v is not None and v.strip().lower() in ("1", "true", "yes", "on")


def _split(s, pattern) -> list:
    return [x.strip() for x in re.split(pattern, s or "", flags=re.A) if x.strip()]


def _digits(s):
    return _int("".join(c for c in s if c.isdigit())) if s is not None else None


def _first(q, *keys, default=None):
    """The first key that is present, even when its value is empty (Kotlin ?: chain)."""
    for k in keys:
        if k in q:
            return q[k]
    return default


class _Url:
    def __init__(self, link: str):
        s = link.strip()
        if "://" not in s:
            raise LinkError("unknown link type")
        scheme, rest = s.split("://", 1)
        self.scheme = scheme.lower()
        rest, sep, frag = rest.partition("#")
        self.frag = _dec(frag) if sep else ""
        rest, _, qs = rest.partition("?")
        rest = rest.partition("/")[0]
        userinfo, at, hostport = rest.rpartition("@")
        if hostport.startswith("["):
            end = hostport.find("]")
            if end < 0:
                raise LinkError("address or port is missing")
            self.host = hostport[1:end]
            self.port_raw = hostport[end + 1:].removeprefix(":")
        else:
            head, colon, tail = hostport.rpartition(":")
            self.host, self.port_raw = (head, tail) if colon else (hostport, "")
        self.user = self.password = None
        if at:
            user, colon, password = userinfo.partition(":")
            self.user = _dec(user)
            if colon:
                self.password = _dec(password)
        self.q = {}
        for part in qs.split("&"):
            if part:
                k, _, v = part.partition("=")
                self.q.setdefault(_dec(k), _dec(v))

    def host_port(self):
        p = _int(self.port_raw)
        if not self.host or not _port_ok(p):
            raise LinkError("address or port is missing")
        return self.host, p

    def secret(self) -> str:
        """The whole user info as one password."""
        return (self.user or "") + ("" if self.password is None else ":" + self.password)


def _clean_path(path: str):
    """"/ws?ed=2048" -> ("/ws", 2048)."""
    p = path or "/"
    if "?" not in p:
        return p, 0
    base, query = p.split("?", 1)
    ed, keep = 0, []
    for part in query.split("&"):
        if re.fullmatch(r"ed=[0-9]+", part):
            ed = int(part[3:])
        elif part:
            keep.append(part)
    return (base + "?" + "&".join(keep) if keep else base), ed


def _transport(net, host, path: str, service: str, header_type: str):
    net = ("tcp" if net is None else net).strip().lower()
    host = (host or "").strip()
    hosts = _split(host, r"[,\s]+")
    if net in ("", "tcp", "raw"):
        return {"type": "http", "host": hosts, "path": path or "/"} if header_type.lower() == "http" else None
    if net in ("ws", "websocket"):
        p, ed = _clean_path(path)
        headers = {"User-Agent": BROWSER_UA}
        if host:
            headers["Host"] = host
        t = {"type": "ws", "path": p, "headers": headers}
        if ed > 0:
            t["max_early_data"] = ed
            t["early_data_header_name"] = "Sec-WebSocket-Protocol"
        return t
    if net == "grpc":
        return {"type": "grpc", "service_name": service or path.lstrip("/")}
    if net in ("h2", "http"):
        return {"type": "http", "host": hosts, "path": path or "/"}
    if net == "httpupgrade":
        return {"type": "httpupgrade", "host": host, "path": path or "/", "headers": {"User-Agent": BROWSER_UA}}
    if net in ("xhttp", "splithttp"):
        raise LinkError("xhttp is not supported by sing-box")
    if net in ("kcp", "mkcp"):
        raise LinkError("mKCP is not supported by sing-box")
    if net == "quic":
        raise LinkError("the QUIC transport is not supported by sing-box")
    raise LinkError(f"unsupported transport: {net}")


def _fingerprint(fp):
    f = (fp or "").strip().lower()
    if f in ("", "none"):
        return None
    if f.startswith("randomized"):
        return "randomized"
    return f if f in FINGERPRINTS else "chrome"


def _tls(security, sni, alpn, fp, insecure: bool, fallback_name: str = "", pbk: str = "", sid: str = ""):
    sec = (security or "").strip().lower()
    if sec in ("", "none"):
        return None
    t = {"enabled": True}
    name = (sni or "").strip() or fallback_name.strip()
    if name:
        t["server_name"] = name
    if insecure:
        t["insecure"] = True
    protocols = _split(alpn, r"[,;]")
    if protocols:
        t["alpn"] = protocols
    f = _fingerprint(fp)
    if sec == "reality":
        if not pbk:
            raise LinkError("reality needs a public key (pbk)")
        t["reality"] = {"enabled": True, "public_key": pbk, "short_id": sid}
        t["utls"] = {"enabled": True, "fingerprint": f or "chrome"}
    elif f is not None:
        t["utls"] = {"enabled": True, "fingerprint": f}
    return t


def _fix_alpn(out: dict, net: str):
    """WebSocket and HTTPUpgrade only speak HTTP/1.1: an offered h2 would make the upgrade fail."""
    if net.strip().lower() not in ("ws", "websocket", "httpupgrade"):
        return
    t = out.get("tls")
    if t and "alpn" in t:
        t["alpn"] = [a for a in t["alpn"] if a != "h2"] or ["http/1.1"]


def _apply_net_tls(out: dict, q: dict, default_security: str, fallback_host: str):
    """Transport + TLS of vless, new style vmess and trojan links. Returns (network, has TLS)."""
    net = _first(q, "type", "net", default="tcp")
    host = q.get("host", "")
    tr = _transport(net, host, q.get("path", ""), _first(q, "serviceName", "service_name", default=""),
                    q.get("headerType", ""))
    if tr is not None:
        out["transport"] = tr
    t = _tls(q.get("security", default_security), _first(q, "sni", "peer"), q.get("alpn"), q.get("fp"),
             _truthy(_first(q, "allowInsecure", "insecure")), host or fallback_host, q.get("pbk", ""), q.get("sid", ""))
    if t is not None:
        out["tls"] = t
    _fix_alpn(out, net)
    return net.lower(), t is not None


# ------------------------------------------------------------------ parsers
# each returns (name, outbound, network, has TLS, is endpoint)
def _vless(link):
    u = _Url(link)
    host, port = u.host_port()
    if u.q.get("encryption", "none") not in ("", "none"):
        raise LinkError("vless encryption is not supported")
    out = {"type": "vless", "server": host, "server_port": port, "uuid": u.user or "", "packet_encoding": "xudp"}
    if u.q.get("flow", "").startswith("xtls-rprx-vision"):
        out["flow"] = "xtls-rprx-vision"
    net, tls = _apply_net_tls(out, u.q, "", "")
    return u.frag, out, net, tls, False


def _trojan(link):
    u = _Url(link)
    host, port = u.host_port()
    out = {"type": "trojan", "server": host, "server_port": port, "password": u.secret()}
    net, tls = _apply_net_tls(out, u.q, "tls", host)
    return u.frag, out, net, tls, False


def _json_text(v) -> str:
    """A value of a vmess JSON as text ("" when missing or null)."""
    if v is None:
        return ""
    if isinstance(v, str):
        return "" if v == "null" else v
    return json.dumps(v)


def _vmess(link):
    raw = link[len("vmess://"):]
    if "@" in raw.split("#")[0].split("?")[0]:   # new style: vmess://uuid@host:port?...
        u = _Url(link)
        host, port = u.host_port()
        out = {"type": "vmess", "server": host, "server_port": port, "uuid": u.user or "",
               "security": u.q.get("encryption") or "auto", "alter_id": _int(u.q.get("aid")) or 0,
               "packet_encoding": "xudp"}
        net, tls = _apply_net_tls(out, u.q, "", "")
        return u.frag, out, net, tls, False
    d = json.loads(_b64s(raw.split("#")[0]))
    if not isinstance(d, dict):
        raise LinkError("bad link: not a JSON object")

    def s(k):
        return _json_text(d.get(k))

    host, port = s("add").strip(), _int(s("port").strip()) or 0
    if not host or not _port_ok(port):
        raise LinkError("address or port is missing")
    out = {"type": "vmess", "server": host, "server_port": port, "uuid": s("id"), "security": s("scy") or "auto",
           "alter_id": _int(s("aid")) or 0, "packet_encoding": "xudp"}
    net = s("net") or "tcp"
    h = s("host")
    tr = _transport(net, h, s("path"), s("path") if net == "grpc" else "", s("type"))
    if tr is not None:
        out["transport"] = tr
    t = _tls(s("tls"), s("sni") or s("peer"), s("alpn"), s("fp"),
             _truthy(s("allowInsecure") or s("allowinsecure")), h)
    if t is not None:
        out["tls"] = t
    _fix_alpn(out, net)
    return s("ps"), out, net.lower(), t is not None, False


def _shadowsocks(link):
    body, sep, frag = link[len("ss://"):].partition("#")
    name = _dec(frag) if sep else ""
    body, _, qs = body.partition("?")
    body = body.rstrip("/")
    if "@" in body:
        userinfo, _, hostport = body.rpartition("@")
        userinfo = _dec(userinfo)
        ui = userinfo if ":" in userinfo else _b64s(userinfo)
    else:
        ui, at, hostport = _b64s(_dec(body)).rpartition("@")
        if not at:
            raise LinkError("bad shadowsocks link")
    if ":" not in ui:
        raise LinkError("bad shadowsocks user info")
    method, password = ui.split(":", 1)
    if hostport.startswith("["):
        host = hostport[1:].split("]")[0]
        port_s = hostport.partition("]")[2].lstrip(":") if "]" in hostport else hostport.lstrip(":")
    else:
        host, _, port_s = hostport.rpartition(":")
    port = _int(port_s)
    if not host or not _port_ok(port):
        raise LinkError("address or port is missing")
    out = {"type": "shadowsocks", "server": host, "server_port": port, "method": method, "password": password}
    plugin = next((_dec(p[7:]) for p in qs.split("&") if p.startswith("plugin=")), "")
    if plugin:
        pname, _, opts = plugin.partition(";")
        if pname in ("simple-obfs", "obfs"):
            pname = "obfs-local"
        if pname not in ("obfs-local", "v2ray-plugin"):
            raise LinkError(f"unsupported ss plugin: {pname}")
        out["plugin"] = pname
        out["plugin_opts"] = opts
    return name, out, "tcp", False, False


def _quic_tls(sni, insecure: bool, alpn, pattern=r"[,;]") -> dict:
    t = {"enabled": True}
    if sni:
        t["server_name"] = sni
    if insecure:
        t["insecure"] = True
    protocols = _split(alpn, pattern)
    if protocols:
        t["alpn"] = protocols
    return t


def _hysteria2(link):
    u = _Url(link)
    q = u.q
    # hysteria2://pw@host:443,5000-6000?...  (port hopping)
    ports = [p.strip() for p in u.port_raw.split(",") if p.strip()]
    first = _int(next((p for p in ports if p.isdigit()), None))
    if first is None and ports:
        first = _int(ports[0].split("-")[0])
    ranges = [p.replace("-", ":") for p in ports if "-" in p]
    ranges += [p.strip().replace("-", ":") for p in q.get("mport", "").split(",") if p.strip()]
    if not u.host or not _port_ok(first):
        raise LinkError("address or port is missing")
    tls = _quic_tls(_first(q, "sni", "peer"), _truthy(_first(q, "insecure", "allowInsecure")), q.get("alpn"))
    out = {"type": "hysteria2", "server": u.host, "server_port": first, "password": u.secret(), "tls": tls}
    if ranges:
        out["server_ports"] = ranges
    if q.get("obfs") == "salamander":
        out["obfs"] = {"type": "salamander", "password": q.get("obfs-password", "")}
    for key, target in (("up", "up_mbps"), ("down", "down_mbps")):
        n = _digits(q.get(key))
        if n is not None:
            out[target] = n
    return u.frag, out, "quic", True, False


def _hysteria1(link):
    u = _Url(link)
    host, port = u.host_port()
    q = u.q
    tls = _quic_tls(_first(q, "peer", "sni"), _truthy(q.get("insecure")), q.get("alpn"))
    up, down = _int(q.get("upmbps")), _int(q.get("downmbps"))
    out = {"type": "hysteria", "server": host, "server_port": port, "tls": tls,
           "up_mbps": 100 if up is None else up, "down_mbps": 100 if down is None else down}
    auth = _first(q, "auth", default=u.user)
    if auth:
        out["auth_str"] = auth
    if q.get("obfsParam"):
        out["obfs"] = q["obfsParam"]
    return u.frag, out, "quic", True, False


def _tuic(link):
    u = _Url(link)
    host, port = u.host_port()
    q = u.q
    tls = _quic_tls(q.get("sni"), _truthy(_first(q, "allow_insecure", "insecure", "allowInsecure")),
                    q.get("alpn"), ",")
    out = {"type": "tuic", "server": host, "server_port": port, "uuid": u.user or "",
           "password": u.password or "", "congestion_control": q.get("congestion_control", "bbr"), "tls": tls}
    if q.get("udp_relay_mode"):
        out["udp_relay_mode"] = q["udp_relay_mode"]
    return u.frag, out, "quic", True, False


def _wireguard(link):
    u = _Url(link)
    host, port = u.host_port()
    q = u.q
    private = u.user if u.user is not None else _first(q, "privatekey", "secretKey", default="")
    public = _first(q, "publickey", "publicKey", "peer_public_key", default="")
    if not private or not public:
        raise LinkError("wireguard needs a private and a public key")
    address = [a if "/" in a else a + ("/128" if ":" in a else "/32")
               for a in _split(_first(q, "address", "ip"), r"[,\s]+")]
    peer = {"address": host, "port": port, "public_key": public, "allowed_ips": ["0.0.0.0/0", "::/0"]}
    psk = _first(q, "presharedkey", "preSharedKey")
    if psk:
        peer["pre_shared_key"] = psk
    reserved = [n for n in (_int(x) for x in _split(q.get("reserved"), r"[,\s]+")) if n is not None]
    if len(reserved) == 3:
        peer["reserved"] = reserved
    mtu = _int(q.get("mtu"))
    out = {"type": "wireguard", "address": address or ["172.16.0.2/32"], "private_key": private,
           "peers": [peer], "mtu": 1280 if mtu is None else mtu}
    return u.frag, out, "udp", False, True


def _socks(link):
    u = _Url(link)
    host, port = u.host_port()
    out = {"type": "socks", "server": host, "server_port": port, "version": "5"}
    if u.user is not None:
        user, password = u.user, u.password or ""
        if u.password is None:
            try:
                d = _b64s(u.user)
            except ValueError:
                d = ""
            if ":" in d:
                user, password = d.split(":", 1)
        out["username"], out["password"] = user, password
    return u.frag, out, "tcp", False, False


def _peer(out: dict) -> dict:
    peers = out.get("peers")
    return peers[0] if isinstance(peers, list) and peers and isinstance(peers[0], dict) else {}


def _raw_json(link):
    """A raw sing-box outbound pasted as JSON, kept as singbox://<base64>."""
    o = json.loads(_b64s(link[len("singbox://"):]))
    if not isinstance(o, dict) or not o.get("type"):
        raise LinkError("the JSON has no outbound type")
    o.pop("tag", None)
    endpoint = o["type"] == "wireguard" and "peers" in o
    if not endpoint and not (o.get("server") or _peer(o).get("address")):
        raise LinkError("address or port is missing")
    name = o.pop("name", "")
    return str(name), o, "json", "tls" in o, endpoint


def json_to_link(text: str):
    """Wraps pasted outbound JSON into a link, or None when the text is not such JSON."""
    try:
        o = json.loads(text.strip())
        if not isinstance(o, dict) or not o.get("type"):
            return None
        data = json.dumps(o, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    except (ValueError, RecursionError):
        return None
    return "singbox://" + base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


_PARSERS = {"vless": _vless, "vmess": _vmess, "trojan": _trojan, "ss": _shadowsocks, "hysteria2": _hysteria2,
            "hy2": _hysteria2, "hysteria": _hysteria1, "tuic": _tuic, "wireguard": _wireguard, "wg": _wireguard,
            "socks5": _socks, "socks": _socks, "singbox": _raw_json}


# ------------------------------------------------------------------ public API
def parse(link: str) -> ParsedLink:
    """Raises LinkError for anything that cannot be used."""
    link = link.strip()
    parser = _PARSERS.get(link.split("://", 1)[0].lower() if "://" in link else "")
    if parser is None:
        raise LinkError("unknown link type")
    try:
        name, out, net, has_tls, endpoint = parser(link)
        kind_type = str(out.get("type", ""))
        host = out.get("server") or _peer(out).get("address", "")
        port = out["server_port"] if "server_port" in out else _peer(out).get("port", 0)
        name = name.strip() or (f"{host}:{port}" if host else kind_type)
        kind = kind_type + ("" if net in ("tcp", "quic", "udp", "json") else "/" + net)
        if has_tls and kind_type in ("vless", "vmess", "trojan"):
            kind += "+tls"
        tls = out.get("tls")
        if isinstance(tls, dict) and "reality" in tls:
            kind = kind.replace("+tls", "+reality")
    except LinkError:
        raise
    except Exception as e:
        raise LinkError(f"bad link: {e}") from e
    return ParsedLink(name, out, endpoint, kind, kind_type in ("hysteria2", "hysteria", "tuic", "wireguard"))


def extract(text: str) -> list:
    """Every share link inside [text], each once; a base64 subscription body is decoded first."""
    t = text.strip()
    if t and not _LINK_RE.search(t[:2000]):
        try:
            d = _b64s(t)
            if _LINK_RE.search(d):
                t = d
        except ValueError:
            pass
    return list(dict.fromkeys(m.group(0).rstrip(",;") for m in _LINK_RE.finditer(t)))
