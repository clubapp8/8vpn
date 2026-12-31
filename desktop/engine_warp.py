"""WARP tab (port of WarpCore.kt and WarpAether.kt).

Two engines, as on Android: "aether" (default) runs Aether 2.5.0 with the command line ZedSecure builds for MASQUE;
"go" runs the standalone warpcore. No core.py import here: core.py imports this module.
"""
import os
import re
import subprocess

BASE_SNI = "www.chess.com"
ECH_DNS, ECH_DOMAIN = "udp://1.1.1.1", "cloudflare-ech.com"

# key -> (default, allowed values); None = free text, checked by sanitize()
OPTIONS = {
    "warp_engine": ("aether", ("aether", "go")),
    "warp_transport": ("h2", ("h2", "h3", "auto")),
    "warp_endpoint": ("", None),
    "warp_sni": ("", None),
    "warp_fingerprint": ("chrome", ("chrome", "chrome-120", "firefox", "semi-python", "safari", "ios", "edge", "go")),
    "warp_ech": (False, (False, True)),
    "warp_fragment": (False, (False, True)),
    "warp_scan": ("balanced", ("off", "turbo", "balanced", "thorough", "verified", "ironclad")),
    "warp_opener": ("off", ("off", "stun", "noise", "quic-v2")),
    "warp_ip": ("4", ("4", "6", "dual")),
}
DEFAULTS = {k: v[0] for k, v in OPTIONS.items()}

_ENDPOINT = re.compile(r"(\[[0-9A-Fa-f:.]+\]|[A-Za-z0-9.\-]+):\d{1,5}")
_NAMES = re.compile(r"[A-Za-z0-9.\-]{1,253}(\s*,\s*[A-Za-z0-9.\-]{1,253}){0,15}")

# TLS ClientHello presets of the MASQUE carrier on Aether (generated from WarpAether.kt).
PRESETS = {
    "chrome": [
        '--tls-ciphers',
        'ALL:!aPSK:!ECDSA+SHA1:!3DES',
        '--tls-groups',
        'X25519MLKEM768:X25519:P-256:P-384',
        '--tls-sigalgs',
        'mldsa44:mldsa65:mldsa87:ecdsa_secp256r1_sha256:rsa_pss_rsae_sha256:rsa_pkcs1_sha256:ecdsa_secp384r1_sha384:rsa_pss_rsae_sha384:rsa_pkcs1_sha384:rsa_pss_rsae_sha512:rsa_pkcs1_sha512',
        '--tls-cert-compression',
        'brotli',
        '--tls-alps',
        'new',
        '--tls-trust-anchors',
        '44947.2.1:44947.2.6:44947.2.13:44947.2.14:44947.2.15:44947.2.18:44947.2.19:44947.2.20:52580.200109.1.7:52580.200109.1.8:52580.200109.1.9:52580.200109.1.10:52580.200109.1.11:52580.200109.1.12:52580.200109.1.13:52580.200109.1.18:52580.200109.1.19:11129.9.1:11129.9.4:11129.9.5:11129.9.6:11129.9.7:11129.9.8:11129.9.10:11129.9.11:11129.9.12:11129.9.13:11129.9.15',
        '--tls-server-padding',
        '6000',
        '--enable-grease-sigalgs',
        '--enable-ech-grease',
    ],
    "chrome-120": [
        '--tls-ciphers',
        'ALL:!aPSK:!ECDSA+SHA1:!3DES',
        '--tls-groups',
        'X25519:P-256:P-384',
        '--tls-sigalgs',
        'ecdsa_secp256r1_sha256:rsa_pss_rsae_sha256:rsa_pkcs1_sha256:ecdsa_secp384r1_sha384:rsa_pss_rsae_sha384:rsa_pkcs1_sha384:rsa_pss_rsae_sha512:rsa_pkcs1_sha512',
        '--tls-cert-compression',
        'brotli',
        '--tls-alps',
        'old',
        '--enable-ech-grease',
    ],
    "firefox": [
        '--tls-ciphers',
        'ECDHE-ECDSA-AES128-GCM-SHA256:ECDHE-RSA-AES128-GCM-SHA256:ECDHE-ECDSA-CHACHA20-POLY1305:ECDHE-RSA-CHACHA20-POLY1305:ECDHE-ECDSA-AES256-GCM-SHA384:ECDHE-RSA-AES256-GCM-SHA384:ECDHE-RSA-AES128-SHA:ECDHE-RSA-AES256-SHA:AES128-GCM-SHA256:AES256-GCM-SHA384:AES128-SHA:AES256-SHA',
        '--tls13-ciphers',
        'TLS_AES_128_GCM_SHA256:TLS_CHACHA20_POLY1305_SHA256:TLS_AES_256_GCM_SHA384',
        '--tls-groups',
        'X25519MLKEM768:X25519:P-256:P-384:P-521',
        '--tls-key-shares',
        'X25519MLKEM768:X25519:P-256',
        '--tls-sigalgs',
        'ecdsa_secp256r1_sha256:ecdsa_secp384r1_sha384:ecdsa_secp521r1_sha512:rsa_pss_rsae_sha256:rsa_pss_rsae_sha384:rsa_pss_rsae_sha512:rsa_pkcs1_sha256:rsa_pkcs1_sha384:rsa_pkcs1_sha512:ecdsa_sha1:rsa_pkcs1_sha1',
        '--tls-cert-compression',
        'zlib:brotli:zstd',
        '--disable-grease',
        '--enable-ech-grease',
        '--disable-session-ticket',
        '--disable-extension-permutation',
    ],
    "semi-python": [
        '--tls-ciphers',
        'ECDHE-ECDSA-AES256-GCM-SHA384:ECDHE-RSA-AES256-GCM-SHA384:ECDHE-ECDSA-AES128-GCM-SHA256:ECDHE-RSA-AES128-GCM-SHA256:ECDHE-ECDSA-CHACHA20-POLY1305:ECDHE-RSA-CHACHA20-POLY1305:ECDHE-ECDSA-AES256-SHA:ECDHE-RSA-AES256-SHA:ECDHE-ECDSA-AES128-SHA256:ECDHE-RSA-AES128-SHA256',
        '--tls13-ciphers',
        'TLS_AES_256_GCM_SHA384:TLS_CHACHA20_POLY1305_SHA256:TLS_AES_128_GCM_SHA256',
        '--tls-groups',
        'X25519MLKEM768:X25519:P-256:P-384:P-521',
        '--tls-sigalgs',
        'mldsa65:mldsa87:mldsa44:ecdsa_secp256r1_sha256:ecdsa_secp384r1_sha384:ecdsa_secp521r1_sha512:ed25519:rsa_pss_rsae_sha256:rsa_pss_rsae_sha384:rsa_pss_rsae_sha512:rsa_pkcs1_sha256:rsa_pkcs1_sha384:rsa_pkcs1_sha512',
        '--disable-grease',
        '--disable-ocsp-stapling',
        '--disable-sct',
        '--disable-extension-permutation',
    ],
    "go": [
        '--tls-ciphers',
        'ECDHE-ECDSA-AES128-GCM-SHA256:ECDHE-RSA-AES128-GCM-SHA256:ECDHE-ECDSA-AES256-GCM-SHA384:ECDHE-RSA-AES256-GCM-SHA384:ECDHE-ECDSA-CHACHA20-POLY1305:ECDHE-RSA-CHACHA20-POLY1305:ECDHE-ECDSA-AES128-SHA:ECDHE-RSA-AES128-SHA:ECDHE-ECDSA-AES256-SHA:ECDHE-RSA-AES256-SHA',
        '--tls-groups',
        'X25519MLKEM768:X25519:P-256:P-384:P-521',
        '--tls-sigalgs',
        'mldsa44:mldsa65:mldsa87:rsa_pss_rsae_sha256:ecdsa_secp256r1_sha256:ed25519:rsa_pss_rsae_sha384:rsa_pss_rsae_sha512:rsa_pkcs1_sha256:rsa_pkcs1_sha384:rsa_pkcs1_sha512:ecdsa_secp384r1_sha384:ecdsa_secp521r1_sha512',
        '--disable-grease',
        '--disable-session-ticket',
        '--disable-extension-permutation',
    ],
}


def endpoint_ok(v: str) -> bool:
    return not v or bool(_ENDPOINT.fullmatch(v))


def sni_ok(v: str) -> bool:
    return not v or bool(_NAMES.fullmatch(v))


def sanitize(d: dict):
    """Puts a missing or unusable saved value back to its default (in place)."""
    for k, (default, allowed) in OPTIONS.items():
        if not isinstance(d.get(k), type(default)) or (allowed is not None and d[k] not in allowed):
            d[k] = default
    d["warp_endpoint"] = d["warp_endpoint"].strip()
    d["warp_sni"] = d["warp_sni"].strip()
    if not endpoint_ok(d["warp_endpoint"]):
        d["warp_endpoint"] = ""
    if not sni_ok(d["warp_sni"]):
        d["warp_sni"] = ""


def aether_overrides(s, sni_names) -> dict:
    """The WARP tab's choices laid over the general settings (WarpAether.settings). Unlike Android, the
    SOCKS sharing and HTTP proxy settings stay: on the desktop the system proxy needs the HTTP listener."""
    h2 = s.warp_transport != "h3"      # "auto" means HTTP/2 here: QUIC is blocked on many networks
    typed = s.warp_sni.strip()
    names = sni_names(typed)
    if typed.lower() == "auto":
        mode, names_list = "auto", s.sni_list
    else:
        mode, names_list = "custom", ",".join(names) if names else BASE_SNI
    flags = ["--fragment"] if h2 and s.warp_fragment else []
    if s.warp_ech:
        flags += ["--ech", "auto", "--ech-dns", ECH_DNS, "--ech-domain", ECH_DOMAIN]
    flags += PRESETS.get(s.warp_fingerprint, PRESETS["chrome"])
    if not h2 and s.warp_opener in ("stun", "quic-v2"):
        flags += ["--opener", s.warp_opener]
    scan = s.warp_scan if s.warp_scan != "off" else "balanced"
    return dict(route="aether", protocol="masque", carrier="h2" if h2 else "h3", scan=scan,
                sni_mode=mode, sni_list=names_list, endpoint=s.warp_endpoint, ip_version=s.warp_ip,
                extra_args=" ".join(x for x in [s.extra_args.strip()] + flags if x),
                hv_mode="off", aether_ver="2.5.0")


def config_path(data_dir: str) -> str:
    """The registered device of the Go core (holds its private key)."""
    return os.path.join(data_dir, "warp", "warp.json")


def core_args(s, cfg_path: str, bind: str, http_bind: str = "") -> list:
    """warpcore command line (WarpCore.start)."""
    a = ["--config", cfg_path, "--bind", bind]
    if http_bind:
        a += ["--http-proxy", http_bind]
    if s.warp_endpoint:
        a += ["--endpoint", s.warp_endpoint]
    if s.warp_sni:
        a += ["--sni", s.warp_sni]
    a += ["--http", s.warp_transport, "--fingerprint", s.warp_fingerprint]
    if s.warp_ech:
        a.append("--ech")
    if s.warp_fragment:
        a.append("--fragment")
    a += ["--scan", "thorough" if s.warp_scan in ("verified", "ironclad") else s.warp_scan]
    if s.warp_opener != "off":
        a += ["--opener", s.warp_opener]
    if s.warp_ip != "4":
        a += ["--ip", s.warp_ip]
    return a


def register(exe: str, cfg_path: str, **popen) -> str:
    """Makes a new WARP device (one HTTPS call to Cloudflare). Returns "" when saved, else the problem.
    The old file is replaced only after a successful registration."""
    folder = os.path.dirname(cfg_path)
    tmp = cfg_path + ".new"
    try:
        os.makedirs(folder, exist_ok=True)
        if os.path.exists(tmp):
            os.remove(tmp)
        p = subprocess.run([exe, "register", "--out", tmp], cwd=folder, timeout=40,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, **popen)
        if p.returncode != 0 or not os.path.isfile(tmp):
            lines = p.stdout.decode("utf-8", "replace").strip().splitlines()
            return lines[-1][:200] if lines else "failed"
        os.replace(tmp, cfg_path)
        return ""
    except subprocess.TimeoutExpired:
        return "timeout"
    except OSError as e:
        return str(e)
