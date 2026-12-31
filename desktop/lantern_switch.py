"""When Lantern's data is used up (Android: LanternQuotaAlert.kt, LanternAutoSwitch.kt): the order of the other
routes, the way back to Lantern and the once-per-period alert. No Qt here; `s` is core.Settings."""
import json
import os
import time

ROUTES = ("openrung", "warp", "psiphon_only")     # default order
LABELS = {"openrung": "OpenRung", "warp": "WARP", "psiphon_only": "Psiphon"}
DAY = 86400
AFTER_RESET = 120     # seconds after the reset, so that the new data is really there


def used_up(q) -> bool:
    return bool(q) and (q.get("exhausted") is True or (q.get("enabled") is True and q.get("bytes_left") == 0))


def _names(text):
    return [x for x in str(text or "").split(",") if x in ROUTES]


def order(s) -> list:
    """All routes in the chosen order, also unchecked and unusable ones."""
    return list(dict.fromkeys(_names(s.lantern_auto_order) + list(ROUTES)))


def skipped(s) -> set:
    return set(_names(s.lantern_auto_skip))


def targets(s, usable) -> list:
    """Routes to try now, first one first; empty when the switch is off."""
    if not s.lantern_auto_switch:
        return []
    return [r for r in order(s) if r in usable and r not in skipped(s)]


def moved(s, a, b) -> str:
    """The new order string with the routes a and b swapped (a hidden route keeps its place)."""
    return ",".join(b if r == a else a if r == b else r for r in order(s))


# ---- what has to survive a restart of the app; kept outside the lantern folder, which "reset account" deletes
def _load(path) -> dict:
    try:
        with open(path, "r", encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _save(path, d):
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(d, f)
    except OSError:
        pass


def _time(d, key) -> float:
    v = d.get(key)
    return v if isinstance(v, (int, float)) else 0


def mark_switched(path, route, reset_at, now=None):
    """The app (not the person) left Lantern for `route`. A return time still ahead is kept, so moving on to
    the next route does not push it further."""
    now = time.time() if now is None else now
    d = _load(path)
    kept = _time(d, "return_at")
    if kept <= now:
        kept = (reset_at if reset_at and reset_at > now else now + DAY) + AFTER_RESET
    d.update(return_from=route, return_at=kept)
    _save(path, d)


def forget_return(path):
    d = _load(path)
    if d.pop("return_from", None) is not None:
        d.pop("return_at", None)
        _save(path, d)


def take_due(path, s, current, available, now=None) -> bool:
    """True, once, when it is time to go back to Lantern from `current`. Another route than the one the app
    chose means the person chose since then: the return is forgotten."""
    d = _load(path)
    came = d.get("return_from")
    if not came:
        return False
    if came != current or not available:
        forget_return(path)
        return False
    now = time.time() if now is None else now
    if not (s.lantern_auto_switch and s.lantern_auto_return) or now < _time(d, "return_at"):
        return False
    forget_return(path)
    return True


def alert_due(path, reset_at, now=None) -> bool:
    """True once per data period."""
    now = time.time() if now is None else now
    d = _load(path)
    if now < _time(d, "alert_until"):
        return False
    d["alert_until"] = reset_at if reset_at and reset_at > now else now + DAY
    _save(path, d)
    return True


def clear_alert(path):
    d = _load(path)
    if d.pop("alert_until", None) is not None:
        _save(path, d)
