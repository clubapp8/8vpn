"""Section resets of the Settings page (Android: Settings.reset* in Models.kt and WarpStore.resetSettings).
No Qt here. A reset puts back only what its own section shows. OpenRung and Lantern keep their own reset
buttons in ui_openrung.py and ui_lantern.py."""

# section -> (title of its button, settings keys, extra line of the question)
# Not listed on purpose: tor_custom_bridges (hard to get again), fx_alert_percent (the usage alert is not
# part of the Firefox section), and the WARP device itself (warp.json is a file, not a setting).
SECTIONS = {
    "core": ("core_reset", (
        "aether_ver", "protocol", "carrier", "sni_mode", "sni_list", "scan", "noize", "ip_version",
        "quick_reconnect", "fresh_after_drop", "max_tries", "retry_delay_ms", "ping_fails", "ping_interval",
        "endpoint", "endpoint2", "upstream", "hv_mode", "hv_region", "hv_stop_after"), ""),
    "warp": ("warp_settings_reset", (
        "warp_engine", "warp_transport", "warp_endpoint", "warp_sni", "warp_fingerprint", "warp_ech",
        "warp_fragment", "warp_scan", "warp_opener", "warp_ip"), "warp_settings_reset_note"),
    "psiphon": ("psiphon_reset", ("psiphon_region", "psiphon_mode"), ""),
    "tor": ("tor_reset", ("tor_bridges",), "tor_reset_note"),
    "firefox": ("firefox_reset", (
        "fx_mode", "fx_country", "fx_transport", "fx_ip_version", "fx_fallback", "fx_ping_fails"), ""),
}
IDLE_ONLY = ("warp", "firefox")   # locked while a connection runs, as on Android


def values(section, defaults) -> dict:
    return {k: defaults[k] for k in SECTIONS[section][1]}
