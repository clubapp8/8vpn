"""OpenRung: runs orcore, which runs its own sing-box (Android: OpenRungCore.kt).

orcore serves SOCKS5 and HTTP on one 127.0.0.1 port and prints one JSON event per line. No Qt in this module."""
import glob
import json
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
from urllib.parse import urlsplit

STOP_WAIT = 5.0      # orcore has to stop its sing-box first
CONNECT_LIMIT = 120  # seconds until "connected" (TunnelService.runOpenRung)
LIST_LIMIT = 60      # orcore "list" gives up after 45 s by itself
REFRESH_HOURS = (6, 24, 72, 168)
DEFAULT_REFRESH_HOURS = 24
MAX_RECENTS = 4


def has_ipv6() -> bool:
    """True when the PC has a route to the IPv6 internet. No packet is sent."""
    try:
        with socket.socket(socket.AF_INET6, socket.SOCK_DGRAM) as s:
            s.connect(("2606:4700:4700::1111", 443))
        return True
    except OSError:
        return False


def clean_country(v: str) -> str:
    cc = str(v or "").strip().upper()
    return cc if len(cc) == 2 and cc.isascii() and cc.isalpha() else ""


def clean_relay(v: str) -> str:
    v = str(v or "").strip()
    return v if v and len(v) <= 128 and not v.startswith("-") and v.isprintable() and " " not in v else ""


def valid_broker(url: str) -> bool:
    """Same rule as orcore: https only (plain http just for this computer). Empty = the built-in brokers."""
    u = str(url or "").strip()
    if not u:
        return True
    try:
        p = urlsplit(u)
        host = p.hostname
        p.port   # raises on a bad port
    except ValueError:
        return False
    if not host or "@" in p.netloc or any(c.isspace() for c in u):
        return False
    return p.scheme.lower() == "https" or (p.scheme.lower() == "http" and host in ("localhost", "127.0.0.1"))


def core_args(data_dir, singbox, port, upstream=None, prefer_ipv4=False, country="", relay="", broker=""):
    a = ["connect", "-data-dir", data_dir, "-sing-box", singbox, "-port", str(port)]
    if upstream:
        a += ["-upstream", upstream]
    if relay:                      # a chosen relay wins over its country (OrChoice.args)
        a += ["-relay", relay]
    elif country:
        a += ["-country", country]
    if broker:
        a += ["-broker", broker]
    if prefer_ipv4:
        a.append("-prefer-ipv4")
    return a


# ---- relay list (orcore "list", cached) and the last used exits
def _cache(data_dir):
    return os.path.join(data_dir, "relays.json")


def parse_relays(text: str) -> list:
    """[{id, label, country, country_code, city, class}]; [] when the text is not a relay list."""
    out = []
    try:
        for r in json.loads(text)["relays"]:
            rid = clean_relay(r.get("id"))
            if rid:
                item = {k: str(r.get(k) or "") for k in ("label", "country", "city", "class")}
                item.update(id=rid, country_code=str(r.get("country_code") or "").upper())
                out.append(item)
    except (ValueError, TypeError, KeyError, AttributeError):
        return []
    return out


def cached_relays(data_dir) -> list:
    try:
        with open(_cache(data_dir), "r", encoding="utf-8") as f:
            return parse_relays(f.read())
    except (OSError, UnicodeDecodeError):
        return []


def is_stale(data_dir, hours, broker="") -> bool:
    """True when there is no list, it is older than [hours], or it came from another custom broker."""
    try:
        age = time.time() - os.path.getmtime(_cache(data_dir))
        with open(_cache(data_dir), "r", encoding="utf-8") as f:
            saved = json.load(f).get("custom_broker", "")
    except (OSError, ValueError, AttributeError):
        return True
    return saved != broker or not 0 <= age < hours * 3600


def refresh_relays(exe, data_dir, broker="", upstreams=(None,), log=print, env=None, creationflags=0) -> bool:
    """Blocking. Tries each way (a SOCKS5 "host:port", or None = direct) in order. On failure the old list stays."""
    for upstream in upstreams:
        args = ["list", "-data-dir", data_dir]
        if broker:
            args += ["-broker", broker]
        if upstream:
            args += ["-upstream", upstream]
        try:
            os.makedirs(data_dir, exist_ok=True)
            r = subprocess.run([exe] + args, cwd=data_dir, capture_output=True, timeout=LIST_LIMIT,
                               env=env, creationflags=creationflags)
            out = r.stdout.decode("utf-8", "replace").splitlines()
            line = next((x for x in reversed(out) if x.startswith("{")), "")
            if parse_relays(line):
                data = json.loads(line)
                data["custom_broker"] = broker
                _write_json(_cache(data_dir), data)
                return True
            err = r.stderr.decode("utf-8", "replace").strip().splitlines()
            log(f"OpenRung: relay list failed {err[-1] if err else ''}".rstrip())
        except (OSError, subprocess.SubprocessError) as e:
            log(f"OpenRung: relay list failed ({e})")
    return False


def _write_json(path, data):
    tmp = f"{path}.{threading.get_ident()}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    os.replace(tmp, path)


def resolve(country: str, relay: str, relays: list):
    """The saved choice, narrowed to its country when the chosen relay has left the list."""
    if relay and relays and not any(r["id"] == relay for r in relays):
        relay = ""
    return country, relay


def recents(data_dir) -> list:
    """[(country, relay)], newest first."""
    try:
        with open(os.path.join(data_dir, "recents.json"), "r", encoding="utf-8") as f:
            raw = json.load(f)
        items = [(clean_country(c), clean_relay(r)) for c, r in raw]
    except (OSError, ValueError, TypeError):
        return []
    return [x for x in items if x != ("", "")][:MAX_RECENTS]


def add_recent(data_dir, country, relay):
    if not country and not relay:
        return
    items = [(country, relay)] + [x for x in recents(data_dir) if x != (country, relay)]
    try:
        os.makedirs(data_dir, exist_ok=True)
        _write_json(os.path.join(data_dir, "recents.json"), items[:MAX_RECENTS])
    except OSError:
        pass


def clean_configs(data_dir):
    """A config left by a killed run holds relay credentials."""
    for path in glob.glob(os.path.join(glob.escape(data_dir), "singbox-*.json")):
        try:
            os.remove(path)
        except OSError:
            pass


def singbox_for(singbox, data_dir, log=print) -> str:
    """Linux: the app's sing-box may carry file capabilities (for the TUN). Such a process hides its program from
    the TUN's process rules, so its relay connection would loop back into the TUN. orcore gets a plain copy
    under the same name; other systems use the program itself."""
    if not sys.platform.startswith("linux"):
        return singbox
    try:
        os.getxattr(singbox, "security.capability")
    except (OSError, AttributeError):
        return singbox
    copy = os.path.join(data_dir, "sing-box")
    try:
        shutil.copyfile(singbox, copy)   # data only: the capabilities are not copied
        os.chmod(copy, 0o755)
    except OSError as e:
        log(f"OpenRung: could not copy sing-box ({e})")
        return singbox
    return copy


def log_line(line: str) -> str:
    """sing-box logs every connection at info level: only its warnings and errors are kept."""
    if " INFO " in line and ("inbound/" in line or "outbound/" in line or "connection" in line):
        return ""
    return line


class OpenRungCore:
    def __init__(self, exe, singbox, data_dir, log, env=None, creationflags=0):
        self.exe, self.singbox, self.data_dir, self.log = exe, singbox, data_dir, log
        self.env, self.creationflags = env, creationflags
        self.proc = None
        self.ready = False      # True while orcore reports "connected"

    @property
    def alive(self) -> bool:
        p = self.proc
        return p is not None and p.poll() is None

    def start(self, port, upstream=None, prefer_ipv4=False, country="", relay="", broker=""):
        os.makedirs(self.data_dir, exist_ok=True)
        clean_configs(self.data_dir)
        singbox = singbox_for(self.singbox, self.data_dir, self.log)
        args = core_args(self.data_dir, singbox, port, upstream, prefer_ipv4, country, relay, broker)
        self.log("exec: orcore " + " ".join(args))
        self.proc = subprocess.Popen([self.exe] + args, cwd=self.data_dir, stdout=subprocess.PIPE,
                                     stderr=subprocess.STDOUT, env=self.env, creationflags=self.creationflags)
        threading.Thread(target=self._pump, args=(self.proc,), daemon=True).start()

    def on_line(self, line: str):
        try:
            e = json.loads(line)
            event = e["event"]
        except (ValueError, TypeError, KeyError):
            self.log(line)
            return
        if event == "status":
            status = e.get("status", "")
            self.ready = status == "connected"
            detail = " · ".join(x for x in (e.get("relay"), e.get("error")) if x)
            self.log(f"OpenRung: {status} {detail}".rstrip())
        elif event == "log":
            self.log(log_line(e.get("line", "")))
        elif event == "proxy":
            self.log(f"OpenRung: local proxy on port {e.get('port')}")

    def _pump(self, proc):
        try:
            for raw in iter(proc.stdout.readline, b""):
                if proc is not self.proc:
                    break
                self.on_line(raw.decode("utf-8", "replace").rstrip("\r\n"))
        except Exception:
            pass
        if proc is self.proc:
            self.ready = False

    def stop(self):
        """Linux: SIGTERM, so orcore stops sing-box itself. Windows has no such signal: ending orcore also ends
        its sing-box (orcore keeps it in a kill-on-close job)."""
        p, self.proc = self.proc, None
        self.ready = False
        if p is None:
            return
        kids = []
        try:
            import psutil
            kids = psutil.Process(p.pid).children(recursive=True)
        except Exception:
            pass
        try:
            if p.poll() is None:
                if os.name != "nt":
                    p.terminate()
                    try:
                        p.wait(STOP_WAIT)
                    except subprocess.TimeoutExpired:
                        p.kill()
                else:
                    p.kill()
                p.wait(2)
        except Exception:
            pass
        for k in kids:
            try:
                k.kill()
            except Exception:
                pass
        clean_configs(self.data_dir)
