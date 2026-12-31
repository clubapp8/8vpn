"""Backup of settings, Firefox accounts and V2Ray proxies in one password-locked file (Android: AppBackup.kt).
No Qt here; the dialogs are in app_backup_ui.py.

File: fx_backup_crypto's layout with the magic b"8VPNCF1" around the JSON
    {"format": "8vpn-backup", "version": 2,
     "prefs":   {store: {key: {"t": "b"|"i"|"l"|"s"|"set", "v": ...}}},   # Android's preference files
     "firefox": base64 of the core's account zip,
     "v2ray":   {"manual": [...], "subs": [...], "selected": "", "sorted": false},
     "desktop": {...}}                                                    # only read here; Android skips it
Settings are written under Android's names and types, so a file moves between the phone and the computer.
As on Android, the WARP device (warp.json) and the Lantern accounts are not part of it.
"""
import base64
import json

import engine_openrung
import engine_v2ray
import fx_backup_crypto as C

MAGIC = b"8VPNCF1"
FORMAT = "8vpn-backup"
MAX_BYTES = 32 * 1024 * 1024
FILE_NAME = "8vpn-backup.8vbk"
MIN_PASSWORD = C.MIN_PASSWORD


def _same(*names):
    return {n: (n, "s") for n in names}


# Android "settings": their key -> (ours, type). Keys whose name or value differs are listed one by one.
_SETTINGS = {
    **_same("language", "theme", "carrier", "scan", "noize", "perf", "upstream", "endpoint", "endpoint2", "dns"),
    "route": ("route", "route"), "protocol": ("protocol", "protocol"), "vpnMode": ("mode", "vpn"),
    "autoStart": ("autostart", "boot"), "keepAwake": ("keep_awake", "b"), "quickReconnect": ("quick_reconnect", "b"),
    "ipVersion": ("ip_version", "s"), "maxTries": ("max_tries", "i"), "retryDelayMs": ("retry_delay_ms", "i"),
    "pingFails": ("ping_fails", "i"), "pingIntervalSec": ("ping_interval", "i"), "tunMtu": ("mtu", "i"),
    "freshAfterDrop": ("fresh_after_drop", "b"), "extraArgs": ("extra_args", "s"),
    "routeBlock": ("route_block", "s"), "routeDirect": ("route_direct", "s"),
    "psiphonRegion": ("psiphon_region", "s"), "psiphonMode": ("psiphon_mode", "s"),
    "torBridges": ("tor_bridges", "s"), "torCustomBridges": ("tor_custom_bridges", "s"),
    "socksPort": ("socks_port", "i"), "httpEnabled": ("http_enabled", "b"), "httpPort": ("http_port", "i"),
    "socksShare": ("socks_share", "b"), "socksHost": ("socks_host", "s"),
    "httpShare": ("http_share", "b"), "httpHost": ("http_host", "s"),
    "shareAll": ("share_all", "b"), "shareAllHost": ("share_all_host", "s"), "shareAllPort": ("share_all_port", "i"),
    "fxMode": ("fx_mode", "s"), "fxCountry": ("fx_country", "s"), "fxTransport": ("fx_transport", "s"),
    "fxIpVersion": ("fx_ip_version", "s"), "fxFallback": ("fx_fallback", "b"), "fxPingFails": ("fx_ping_fails", "i"),
    "fxAlertPercent": ("fx_alert_percent", "i"), "exitLoc": ("exit_loc", "s"),
    "sniMode": ("sni_mode", "s"), "sniList": ("sni_list", "s"), "aetherVer": ("aether_ver", "s"),
    "hvMode": ("hv_mode", "s"), "hvRegion": ("hv_region", "s"), "hvStopAfter": ("hv_stop_after", "b"),
}
_WARP = {
    **{k: ("warp_" + k, "s") for k in ("engine", "transport", "endpoint", "sni", "fingerprint", "scan", "opener", "ip")},
    "ech": ("warp_ech", "b"), "fragment": ("warp_fragment", "b"),
}
_OPENRUNG = {"broker": ("or_broker", "s"), "prefer_ipv4": ("or_prefer_ipv4", "b"),
             "refresh_hours": ("or_refresh_hours", "i")}      # "choice" is or_country|or_relay


def _lantern(prefix):
    return {"server": (prefix + "_server", "s"), "server_cc": (prefix + "_server_cc", "s"),
            "server_city": (prefix + "_server_city", "s"), "smart_routing": (prefix + "_smart", "b"),
            "ad_block": (prefix + "_ad_block", "b"), "skip_direct": (prefix + "_skip_direct", "b")}


STORES = {
    "settings": _SETTINGS, "warp": _WARP, "openrung": _OPENRUNG,
    "lantern": {**_lantern("lantern"), "auto_switch": ("lantern_auto_switch", "b"),
                "auto_switch_order": ("lantern_auto_order", "routes"),
                "auto_switch_skip": ("lantern_auto_skip", "routes"), "auto_return": ("lantern_auto_return", "b")},
    "lantern_hs": _lantern("lantern_hs"),
}

# Settings Android has no place for (or means something else by: split tunneling lists program names here and
# package names there). They travel in "desktop" and only come back on a computer.
DESKTOP_ONLY = ("autostart", "auto_connect", "start_minimized", "hide_on_close", "system_proxy", "free_ports",
                "split_mode", "split_apps", "tun_stack")

_PROTOCOLS = {"masque": "MASQUE", "wg": "WIREGUARD", "gool": "GOOL", "gool_classic": "GOOL_CLASSIC", "mim": "MIM"}

# values the program can work with; a setting outside its list is left at the default
_ALLOWED = {
    "language": ("fa", "en"), "theme": ("dark", "light"), "carrier": ("h2", "h3"),
    "scan": ("turbo", "balanced", "thorough", "verified", "ironclad"),
    "noize": ("default", "off", "light", "firewall", "balanced", "gfw", "aggressive"),
    "ip_version": ("4", "6", "dual"), "perf": ("auto", "low", "medium", "high"), "psiphon_mode": ("auto", "cdn"),
}
# the ranges of the number boxes (a huge number from a file would not even fit into them)
_RANGES = {"max_tries": (1, 999), "retry_delay_ms": (100, 60000), "ping_fails": (1, 20), "ping_interval": (1, 60),
           "mtu": (1280, 9000), "socks_port": (1024, 65535), "http_port": (1024, 65535),
           "share_all_port": (1024, 65535), "fx_ping_fails": (1, 20), "fx_alert_percent": (0, 100),
           "or_refresh_hours": (0, 100000)}


# ------------------------------------------------------------------ writing
def _entry(kind, key, d):
    v = d[key]
    if kind == "b":
        return {"t": "b", "v": bool(v)}
    if kind == "i":
        return {"t": "i", "v": int(v)}
    if kind == "vpn":
        return {"t": "b", "v": v == "vpn"}
    if kind == "boot":      # Android: connect when the phone starts
        return {"t": "b", "v": bool(v and d["auto_connect"])}
    if kind == "route":
        v = v.upper()
    elif kind == "protocol":
        v = _PROTOCOLS[v]
    elif kind == "routes":
        v = ",".join(x.upper() for x in v.split(",") if x)
    return {"t": "s", "v": str(v)}


def settings_prefs(d: dict) -> dict:
    """The current settings as Android's preference files."""
    out = {store: {k: _entry(kind, ours, d) for k, (ours, kind) in keys.items()} for store, keys in STORES.items()}
    out["openrung"]["choice"] = {"t": "s", "v": f"{d['or_country']}|{d['or_relay']}"}
    return out


def export(d: dict, password: str, with_settings=True, firefox=None, proxies=None, recents=()) -> bytes:
    """d = the settings (core.S.d), proxies = the V2Ray store's data or None, recents = OpenRung's last exits."""
    if len(password) < MIN_PASSWORD:
        raise ValueError("password too short")
    root = {"format": FORMAT, "version": 2}
    if with_settings:
        root["prefs"] = settings_prefs(d)
        root["desktop"] = {"settings": {k: d[k] for k in DESKTOP_ONLY},
                           "openrung_recents": [list(x) for x in recents]}
    if firefox is not None:
        root["firefox"] = base64.b64encode(firefox).decode("ascii")
    if proxies is not None:
        root["v2ray"] = {"manual": proxies["manual"], "selected": proxies["selected"], "sorted": proxies["sorted"],
                         "subs": [{k: s[k] for k in ("url", "name", "updated", "links")} for s in proxies["subs"]]}
    blob = C.encrypt(json.dumps(root, ensure_ascii=False).encode("utf-8"), password, MAGIC)
    if len(blob) > MAX_BYTES:
        raise ValueError("backup too large")
    return blob


# ------------------------------------------------------------------ reading
class Content:
    """What a file holds; a part that was not saved is None."""

    def __init__(self, prefs=None, desktop=None, firefox=None, proxies=None):
        self.prefs, self.desktop, self.firefox, self.proxies = prefs, desktop or {}, firefox, proxies


def read_file(path: str):
    """The file's bytes, or None when it cannot be read or is too large to be a backup."""
    try:
        with open(path, "rb") as f:
            blob = f.read(MAX_BYTES + 1)
    except OSError:
        return None
    return blob if len(blob) <= MAX_BYTES else None


def open_backup(blob: bytes, password: str):
    """Content, or None when the password is wrong or it is not such a backup."""
    try:
        plain = C.decrypt(blob, password, MAGIC)
        if plain is None:
            return None
        root = json.loads(plain.decode("utf-8"))
        if root.get("format") != FORMAT:
            return None
        prefs = root.get("prefs") if isinstance(root.get("prefs"), dict) else None
        desktop = root.get("desktop") if isinstance(root.get("desktop"), dict) else None
        firefox = base64.b64decode(root["firefox"], validate=True) if root.get("firefox") else None
        proxies = None
        v2 = root.get("v2ray")
        if isinstance(v2, dict):
            if not isinstance(v2.get("manual"), list) or not isinstance(v2.get("subs"), list):
                return None
            proxies = engine_v2ray.clean(v2)
        if prefs is None and firefox is None and proxies is None:
            return None
        return Content(prefs, desktop, firefox, proxies)
    except Exception:
        return None


def _fits(v, default) -> bool:
    return type(v) is type(default)       # bool is not accepted where a number belongs


def _value(kind, entry, default):
    """Our value of one saved entry, or None when it cannot be used."""
    if not isinstance(entry, dict):
        return None
    v = entry.get("v")
    wanted = {"b": "b", "vpn": "b", "boot": "b", "i": "i"}.get(kind, "s")
    if entry.get("t") != wanted or not _fits(v, {"b": False, "i": 0, "s": ""}[wanted]):
        return None
    if kind == "vpn":
        return "vpn" if v else "proxy"
    if kind == "route":
        return v.lower()      # Settings drops a route it does not know
    if kind == "protocol":
        return next((ours for ours, theirs in _PROTOCOLS.items() if theirs == v), None)
    if kind == "routes":
        return ",".join(x.lower() for x in v.split(",") if x)
    return v


def settings_changes(content: Content, defaults: dict) -> dict:
    """What to put into the settings. As on Android the saved parts are replaced, not merged: a setting the
    file does not have goes back to its default. Stores that are not in the file stay as they are."""
    out = {}
    for store, keys in STORES.items():
        saved = content.prefs.get(store) if content.prefs else None
        if not isinstance(saved, dict):
            continue
        for key, (ours, kind) in keys.items():
            if kind == "boot":
                # our own two switches come from "desktop"; a phone's "start at boot" turns both on
                if _value(kind, saved.get(key), None) is True:
                    out["autostart"] = out["auto_connect"] = True
                continue
            v = _value(kind, saved.get(key), defaults[ours])
            out[ours] = defaults[ours] if v is None else v
        if store == "openrung":
            choice = _value("s", saved.get("choice"), "") or "|"
            country, _, relay = choice.partition("|")
            out["or_country"] = engine_openrung.clean_country(country)
            out["or_relay"] = engine_openrung.clean_relay(relay)

    own = content.desktop.get("settings") if content.prefs else None
    if isinstance(own, dict):
        out.update({k: own[k] for k in DESKTOP_ONLY if k in own and _fits(own[k], defaults[k])})

    for k, v in list(out.items()):
        if k in _ALLOWED and v not in _ALLOWED[k]:
            out[k] = defaults[k]
        elif k in _RANGES:
            lo, hi = _RANGES[k]
            out[k] = max(lo, min(hi, v))
    if out.get("psiphon_region") and not (len(out["psiphon_region"]) == 2 and out["psiphon_region"].isalpha()):
        out["psiphon_region"] = defaults["psiphon_region"]
    return out


def recents(content: Content) -> list:
    """OpenRung's last exits, newest first; [] when the file has none."""
    out = []
    for item in content.desktop.get("openrung_recents") or []:
        if isinstance(item, list) and len(item) == 2:
            pair = engine_openrung.clean_country(str(item[0])), engine_openrung.clean_relay(str(item[1]))
            if pair != ("", ""):
                out.append(pair)
    return out


def merge_proxies(store, saved: dict):
    """Proxies and subscriptions are merged, so none is lost. store = engine_v2ray.Store."""
    def change(old):
        urls = {s["url"] for s in old["subs"]}
        old["manual"] = old["manual"] + saved["manual"]       # clean() drops the doubles
        old["subs"] = old["subs"] + [s for s in saved["subs"] if s["url"] not in urls]
        old["selected"] = old["selected"] or saved["selected"]
    return store.update(change)
