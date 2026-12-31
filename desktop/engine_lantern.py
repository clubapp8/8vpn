"""Lantern: runs lancore (radiance with its own built-in sing-box), Android: LanternCore.kt.

lancore serves SOCKS5 and HTTP on one 127.0.0.1 port, prints one JSON event per line and reads commands from
stdin (lancore/README.md). No Qt in this module."""
import datetime
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time

STOP_WAIT = 6.0      # lancore closes its tunnel first
CONNECT_LIMIT = 120  # seconds; longer than lancore's own 90 s, so that its error reaches the log


def clean_server(v) -> str:
    """A server tag from "locations"; "" = automatic."""
    v = str(v or "").strip()
    return v if v and len(v) <= 200 and v.isprintable() and not v.startswith("-") and v != "auto" else ""


def time_zone() -> str:
    """IANA name such as Asia/Tehran, or "" when it cannot be told (Windows has its own names)."""
    tz = os.environ.get("TZ", "").lstrip(":")
    if not tz and sys.platform.startswith("linux"):
        path = os.path.realpath("/etc/localtime")
        if "/zoneinfo/" in path:
            tz = path.split("/zoneinfo/", 1)[1]
    return tz if "/" in tz and not tz.startswith("/") else ""


def core_args(data_dir, port, server="", smart=False, ad_block=False, skip_direct=False, timezone=""):
    a = ["connect", "-data-dir", data_dir, "-port", str(port), "-routing", "smart" if smart else "full"]
    if timezone:
        a += ["-timezone", timezone]
    if ad_block:
        a.append("-ad-block")
    if skip_direct:
        a.append("-skip-direct")
    if server:
        a += ["-server", server]
    return a


class LanternCore:
    def __init__(self, exe, data_dir, log, env=None, creationflags=0):
        self.exe, self.data_dir, self.log = exe, data_dir, log
        self.env, self.creationflags = env, creationflags
        self.proc = None
        self.ready = False        # True while lancore reports "connected"
        self.failure = None       # error text of a "failed" status, e.g. a saved server that no longer exists
        self.locations = []       # [{tag, protocol, country, country_code, city}]
        self.server = None        # {tag, auto, country_code, city} of the server in use
        self.quota = None         # the last "datacap" event
        self.on_quota = None      # called with each "datacap" event, on the reader thread
        self.list_count = 0       # lists received, to wait for the answer of "locations"
        self._write = threading.Lock()

    @property
    def alive(self) -> bool:
        p = self.proc
        return p is not None and p.poll() is None

    def start(self, port, **options):
        """options: server, smart, ad_block, skip_direct (see core_args). Call once per instance."""
        stop_query()     # one user of the data folder at a time
        os.makedirs(self.data_dir, mode=0o700, exist_ok=True)
        args = core_args(self.data_dir, port, timezone=time_zone(), **options)
        self.log("exec: lancore " + " ".join(args))
        self.proc = subprocess.Popen([self.exe] + args, cwd=self.data_dir, stdin=subprocess.PIPE,
                                     stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=self.env,
                                     creationflags=self.creationflags)
        threading.Thread(target=self._pump, args=(self.proc,), daemon=True).start()

    def send(self, cmd: str, **fields) -> bool:
        """Commands on stdin, read after the connection is up: select (tag), locations."""
        p = self.proc
        if p is None or p.stdin is None:
            return False
        try:
            with self._write:
                p.stdin.write((json.dumps(dict(fields, cmd=cmd)) + "\n").encode())
                p.stdin.flush()
            return True
        except (OSError, ValueError):
            return False

    def ask_locations(self, wait=5.0) -> bool:
        before = self.list_count
        if not self.send("locations"):
            return False
        end = time.time() + wait
        while time.time() < end:
            if self.list_count != before:
                return True
            time.sleep(0.1)
        return False

    def on_line(self, line: str):
        try:
            e = json.loads(line)
            event = e["event"]
        except (ValueError, TypeError, KeyError):
            self.log(line)
            return
        if event == "status":
            status, error = e.get("status", ""), e.get("error", "")
            self.ready = status == "connected"
            if status == "failed":
                self.failure = error or "failed"
            self.log(f"Lantern: {status} {error}".rstrip())
        elif event == "proxy":
            self.log(f"Lantern: local proxy on port {e.get('port')}")
        elif event == "locations":
            if store_locations(self.data_dir, e.get("servers")):
                self.locations = clean_locations(e["servers"])
                self.list_count += 1
        elif event == "server":
            self.server = {k: e.get(k, "") for k in ("tag", "auto", "country_code", "city")}
            self.log(f"Lantern: server {self.server['country_code']} {self.server['city']}".rstrip())
        elif event == "datacap":
            self.quota = e
            store_quota(self.data_dir, e)
            if self.on_quota:
                self.on_quota(e)
            self.log("Lantern: " + line)     # as received: "no cap sent" differs from a failed request
        elif event == "error":
            self.log(f"Lantern: {e.get('error', '')}")
        else:
            self.log(line)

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
        """Linux: SIGTERM, so lancore closes its tunnel. Windows has no such signal: the process is ended.
        lancore starts no other programs."""
        p, self.proc = self.proc, None
        self.ready = False
        if p is None:
            return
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
        try:
            p.stdin.close()
        except Exception:
            pass


# ---- server list and data allowance kept for the window (LanternCore.kt: cached, storeQuota, savedQuota)
# Own file names: the folder is also lancore's data dir.
LIST_LIMIT = 75      # seconds for "lancore locations"
_query = None        # the running "lancore locations", ended before a connect uses the same folder
_query_lock = threading.Lock()


def _read_json(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def _write_json(path, data):
    tmp = f"{path}.{threading.get_ident()}.tmp"
    try:
        os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
        os.replace(tmp, path)
    except OSError:
        pass


def clean_locations(servers) -> list:
    out = []
    for s in servers if isinstance(servers, list) else []:
        if isinstance(s, dict) and clean_server(s.get("tag")):
            item = {k: str(s.get(k) or "") for k in ("protocol", "country", "city")}
            item.update(tag=clean_server(s["tag"]), country_code=str(s.get("country_code") or "").upper())
            out.append(item)
    return out


def cached_locations(data_dir) -> list:
    return clean_locations(_read_json(os.path.join(data_dir, "app_locations.json")))


def store_locations(data_dir, servers) -> bool:
    """Keeps a non-empty list; False when there was nothing to keep."""
    items = clean_locations(servers)
    if items:
        _write_json(os.path.join(data_dir, "app_locations.json"), items)
    return bool(items)


def reset_time(text):
    try:
        t = str(text).replace("Z", "+00:00")
        t = re.sub(r"(\.\d{6})\d+", r"\1", t)     # Go sends nanoseconds
        d = datetime.datetime.fromisoformat(t)
        return d.timestamp() if d.tzinfo else None
    except ValueError:
        return None


def saved_quota(data_dir, now=None):
    """The allowance of the current period, or None. A value ends at its reset time, or a day after it was
    saved when there is no reset time (or one that had already passed when the value arrived)."""
    q = _read_json(os.path.join(data_dir, "app_quota.json"))
    if not isinstance(q, dict) or not isinstance(q.get("saved_at"), (int, float)):
        return None
    now = time.time() if now is None else now
    reset = reset_time(q["reset_at"]) if q.get("reset_at") else None
    end = reset if reset is not None and reset > q["saved_at"] else q["saved_at"] + 86400
    return q if now < end else None


def store_quota(data_dir, event, now=None):
    """Keeps a "datacap" event. No cap (for example Pro) removes the saved value."""
    path = os.path.join(data_dir, "app_quota.json")
    q = {"enabled": event.get("enabled") is True, "exhausted": event.get("exhausted") is True}
    for k in ("bytes_left", "bytes_allotted"):
        if isinstance(event.get(k), int):
            q[k] = max(event[k], 0)
    if event.get("reset_at"):
        q["reset_at"] = str(event["reset_at"])
    now = time.time() if now is None else now
    if q["exhausted"]:     # may come without numbers: keep the ones of the same period
        old = saved_quota(data_dir, now) or {}
        q["bytes_left"] = 0
        for k in ("bytes_allotted", "reset_at"):
            if k not in q and k in old:
                q[k] = old[k]
    if not q["enabled"] and not q["exhausted"]:
        try:
            os.remove(path)
        except OSError:
            pass
        return
    q["saved_at"] = now
    _write_json(path, q)


def stop_query():
    """Ends a running "locations" or account command and waits until it has let go of the folder."""
    p = _query
    if p is not None:
        try:
            p.kill()
            p.wait(2)
        except Exception:
            pass
    if _query_lock.acquire(timeout=5):
        _query_lock.release()


# ---- the user's own account (LanternAccount.kt). Same folder as "connect": only while disconnected.
ACCOUNT_LIMIT = 110    # seconds; longer than lancore's own 90 s
BUSY = "busy"          # another lancore command still uses the folder


def saved_account(data_dir) -> dict:
    """{email ("" = not signed in), pro, expires_at (Unix seconds, 0 = unknown)}. No password is kept."""
    a = _read_json(os.path.join(data_dir, "app_account.json"))
    a = a if isinstance(a, dict) else {}
    expires = a.get("expires_at")
    return {"email": str(a.get("email") or ""), "pro": a.get("pro") is True,
            "expires_at": expires if isinstance(expires, int) else 0}


def forget_account_data(data_dir):
    """The server list and the data allowance belong to the account and its plan."""
    for name in ("app_locations.json", "app_quota.json"):
        try:
            os.remove(os.path.join(data_dir, name))
        except OSError:
            pass


def store_account(data_dir, command, event):
    old = saved_account(data_dir)
    logged_in = event.get("logged_in") is True
    new = {"email": str(event.get("email") or "") if logged_in else "", "pro": event.get("pro") is True,
           "expires_at": event.get("expires_at") if isinstance(event.get("expires_at"), int) else 0}
    _write_json(os.path.join(data_dir, "app_account.json"), new)
    if command != "account" or new["email"] != old["email"] or new["pro"] != old["pro"]:
        forget_account_data(data_dir)


def run_account(exe, data_dir, command, creds=None, log=print, env=None, creationflags=0):
    """Blocking "account", "login" or "logout". creds (email, password, remove_device) goes to stdin only.
    Returns (answered, error text, devices of a "device_limit" answer)."""
    global _query
    if not _query_lock.acquire(blocking=False):
        return False, BUSY, []
    timer, answered, error, devices = None, False, "", []
    try:
        os.makedirs(data_dir, mode=0o700, exist_ok=True)
        _query = p = subprocess.Popen(
            [exe, command, "-data-dir", data_dir], cwd=data_dir,
            stdin=subprocess.PIPE if creds else subprocess.DEVNULL, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, env=env, creationflags=creationflags)
        timer = threading.Timer(ACCOUNT_LIMIT, p.kill)
        timer.daemon = True
        timer.start()
        if creds:
            try:
                p.stdin.write((json.dumps(creds) + "\n").encode())
                p.stdin.close()
            except (OSError, ValueError):
                pass        # it has already ended; what it printed says why
        for raw in iter(p.stdout.readline, b""):
            try:
                e = json.loads(raw.decode("utf-8", "replace"))
                event = e["event"]
                if event == "account":
                    store_account(data_dir, command, e)
                    answered = True
                elif event == "device_limit":
                    devices = [{"id": str(d.get("id") or ""), "name": str(d.get("name") or "")}
                               for d in e.get("devices") or [] if d.get("id")]
                    answered = True
                elif event in ("error", "status") and e.get("error"):
                    error = str(e["error"])     # "error" is not fatal, a missing answer is
            except (ValueError, TypeError, KeyError, AttributeError):
                pass
        p.wait(5)
    except (OSError, subprocess.SubprocessError) as ex:
        error = str(ex)
    finally:
        if timer:
            timer.cancel()
        _query = None
        _query_lock.release()
    if error:
        log(f"Lantern account: {error}")
    return answered, error, devices


def recreate(data_dir) -> bool:
    """Deletes lancore's data folder (anonymous user and device ID); the next run makes new ones. Refused
    while signed in: deleting does not unlink the device on the server."""
    if saved_account(data_dir)["email"] or not _query_lock.acquire(blocking=False):
        return False
    try:
        if os.path.isdir(data_dir):
            shutil.rmtree(data_dir)
        return True
    except OSError:
        return False
    finally:
        _query_lock.release()


def fetch_locations(exe, data_dir, log=print, env=None, creationflags=0) -> bool:
    """Blocking "lancore locations". Never while "connect" uses the same folder."""
    global _query
    if not _query_lock.acquire(blocking=False):
        return False
    timer = None
    try:
        os.makedirs(data_dir, mode=0o700, exist_ok=True)
        _query = p = subprocess.Popen([exe, "locations", "-data-dir", data_dir], cwd=data_dir,
                                      stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                      env=env, creationflags=creationflags)
        timer = threading.Timer(LIST_LIMIT, p.kill)
        timer.daemon = True
        timer.start()
        ok = False
        for raw in iter(p.stdout.readline, b""):
            try:
                e = json.loads(raw.decode("utf-8", "replace"))
                if e["event"] == "locations":
                    ok = store_locations(data_dir, e.get("servers")) or ok
                elif e["event"] == "status" and e.get("status") == "failed":
                    log(f"Lantern: server list failed {e.get('error', '')}")
            except (ValueError, TypeError, KeyError, AttributeError):
                pass
        p.wait(5)
        return ok
    except (OSError, subprocess.SubprocessError) as e:
        log(f"Lantern: server list failed ({e})")
        return False
    finally:
        if timer:
            timer.cancel()
        _query = None
        _query_lock.release()
