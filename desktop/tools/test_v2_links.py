"""Share link -> sing-box conversion (v2_links.py, port of V2Links.kt). With SINGBOX=<path to sing-box> every
converted node is also run through "sing-box check"."""
import base64, json, os, subprocess, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import v2_links as V

def b64(s):
    return base64.b64encode(s.encode()).decode()

UUID = "b831381d-6324-4d53-ad4f-8cda48b30811"
KEY = base64.urlsafe_b64encode(bytes(range(32))).decode().rstrip("=")     # reality public key
WG = "yAnz5TF%2BlXXJte14tji3zlMNq%2BhfTlbEkaV4sIE9a2g%3D"                 # a 32-byte key, percent encoded
made = []

def p(link):
    n = V.parse(link)
    made.append(n)
    return n

def bad(link, text):
    try:
        V.parse(link)
    except V.LinkError as e:
        assert text in str(e), (link, str(e))
    else:
        raise AssertionError("accepted: " + link)

# vless
n = p(f"vless://{UUID}@a.example:443?security=reality&pbk={KEY}&sid=0123abcd&sni=www.example.com&flow=xtls-rprx-vision-udp443#My%20node+1")
assert (n.name, n.kind, n.host, n.port, n.udp) == ("My node+1", "vless+reality", "a.example", 443, False)
assert n.json["flow"] == "xtls-rprx-vision" and n.json["tls"]["utls"]["fingerprint"] == "chrome"
assert n.json["tls"]["reality"] == {"enabled": True, "public_key": KEY, "short_id": "0123abcd"}
n = p(f"vless://{UUID}@[2001:db8::1]:8443?type=ws&security=tls&host=cdn.example&path=%2Fws%3Fed%3D2048%26x%3D1&alpn=h2%2Chttp%2F1.1&fp=weird&allowInsecure=1")
assert n.host == "2001:db8::1" and n.name == "2001:db8::1:8443" and n.kind == "vless/ws+tls"
tr = n.json["transport"]
assert tr["path"] == "/ws?x=1" and tr["max_early_data"] == 2048 and tr["headers"]["Host"] == "cdn.example"
assert n.json["tls"]["alpn"] == ["http/1.1"] and n.json["tls"]["server_name"] == "cdn.example"
assert n.json["tls"]["utls"]["fingerprint"] == "chrome" and n.json["tls"]["insecure"] is True
n = p(f"vless://{UUID}@a.example:443?type=grpc&serviceName=svc&security=tls&sni=s.example")
assert n.json["transport"] == {"type": "grpc", "service_name": "svc"}
assert p(f"vless://{UUID}@a.example:80?type=httpupgrade&host=h.example").json["transport"]["host"] == "h.example"
assert p(f"vless://{UUID}@a.example:80?headerType=http&host=a.com,b.com").json["transport"]["host"] == ["a.com", "b.com"]
for net, text in (("xhttp", "xhttp"), ("kcp", "mKCP"), ("quic", "QUIC"), ("foo", "unsupported transport")):
    bad(f"vless://{UUID}@a.example:443?type={net}", text)
bad(f"vless://{UUID}@a.example:443?security=reality", "pbk")
bad(f"vless://{UUID}@a.example:443?encryption=mlkem", "encryption")
bad(f"vless://{UUID}@a.example", "address or port")
bad(f"vless://{UUID}@a.example:70000", "address or port")

# vmess: base64 JSON (numbers or strings) and the new URL form
n = p("vmess://" + b64(json.dumps({"ps": "نود ۱", "add": "v.example", "port": 443, "id": UUID, "aid": "0", "net": "ws",
                                   "host": "h.example", "path": "/p", "tls": "tls"})))
assert (n.name, n.kind, n.port) == ("نود ۱", "vmess/ws+tls", 443) and n.json["security"] == "auto"
n = p("vmess://" + b64(json.dumps({"add": "v.example", "port": "80", "id": UUID, "net": "grpc", "path": "gs", "tls": ""})))
assert n.json["transport"]["service_name"] == "gs" and "tls" not in n.json
assert p(f"vmess://{UUID}@v.example:443?encryption=zero&security=tls").json["security"] == "zero"
bad("vmess://!!!notbase64", "bad link")
bad("vmess://" + b64("[1]"), "not a JSON object")

# trojan: TLS is the default, SNI falls back to the address
n = p("trojan://pa%3Ass:word@t.example:443")
assert n.json["password"] == "pa:ss:word" and n.json["tls"]["server_name"] == "t.example" and n.kind == "trojan+tls"
assert "tls" not in p("trojan://pw@t.example:443?security=none").json

# shadowsocks: the three link shapes and plugins
for link in ("ss://" + b64("aes-256-gcm:secret").rstrip("=") + "@s.example:8388#n",
             "ss://" + b64("aes-256-gcm:secret@s.example:8388") + "#n",
             "ss://aes-256-gcm:secret@s.example:8388/#n"):
    n = p(link)
    assert (n.json["method"], n.json["password"], n.host, n.port, n.name) == ("aes-256-gcm", "secret", "s.example", 8388, "n")
n = p("ss://" + b64("aes-256-gcm:secret") + "@s.example:8388?plugin=simple-obfs%3Bobfs%3Dhttp")
assert n.json["plugin"] == "obfs-local" and n.json["plugin_opts"] == "obfs=http"
bad("ss://aes-256-gcm:x@s.example:1?plugin=kcptun", "unsupported ss plugin")
bad("ss://" + b64("nothing"), "bad shadowsocks")

# QUIC family and WireGuard
n = p("hy2://pw@h.example:443,5000-6000?sni=x.example&obfs=salamander&obfs-password=o&up=50%20mbps&mport=7000-7100")
assert n.udp and n.port == 443 and n.json["server_ports"] == ["5000:6000", "7000:7100"] and n.json["up_mbps"] == 50
assert p("hysteria2://pw@h.example:5000-6000").port == 5000
n = p("hysteria://h.example:443?auth=a&peer=x.example&obfsParam=z")
assert (n.json["auth_str"], n.json["up_mbps"], n.json["obfs"]) == ("a", 100, "z")
n = p(f"tuic://{UUID}:pw@u.example:443?alpn=h3&sni=x.example&udp_relay_mode=native")
assert n.udp and n.json["congestion_control"] == "bbr" and n.json["password"] == "pw"
n = p(f"wg://{WG}@w.example:51820?publickey={WG}&address=10.0.0.2,fd00::2&reserved=1,2,3&mtu=1300")
assert n.endpoint and n.udp and n.name == "w.example:51820" and n.json["mtu"] == 1300
assert n.json["address"] == ["10.0.0.2/32", "fd00::2/128"] and n.json["peers"][0]["reserved"] == [1, 2, 3]
bad("wireguard://k@w.example:1", "private and a public key")

# socks and raw JSON
assert p("socks://" + b64("u:p") + "@x.example:1080").json["username"] == "u"
assert p("socks5://u:p%40@x.example:1080").json["password"] == "p@"
link = V.json_to_link('{"type":"trojan","tag":"z","name":"raw","server":"t.example","server_port":443,"password":"p","tls":{"enabled":true}}')
n = p(link)
assert (n.name, n.kind) == ("raw", "trojan+tls") and "tag" not in n.json and "name" not in n.json
assert V.json_to_link("hello") is None and V.json_to_link('{"a":1}') is None
bad("singbox://" + b64('{"type":"direct"}'), "address or port")
bad("http://example.com", "unknown link type")
bad("plain text", "unknown link type")

# extract: from text, from a base64 subscription body, without repeats
text = "a: trojan://p@h:1, then <ss://abc@h:2> and trojan://p@h:1; VLESS://u@h:3#x"
assert V.extract(text) == ["trojan://p@h:1", "ss://abc@h:2", "VLESS://u@h:3#x"]
assert V.extract(b64("trojan://p@h:1\nhy2://p@h:2\n")) == ["trojan://p@h:1", "hy2://p@h:2"]
assert V.extract("nothing here") == [] and V.extract("") == []

# every converted node must be a config sing-box accepts
exe = os.environ.get("SINGBOX")
if exe:
    for i, n in enumerate(made):
        cfg = {"outbounds": [{"type": "direct", "tag": "direct"}]}
        cfg.setdefault("endpoints" if n.endpoint else "outbounds", []).append(dict(n.json, tag="node"))
        f = os.path.join(tempfile.mkdtemp(), "c.json")
        with open(f, "w", encoding="utf-8") as fh:
            json.dump(cfg, fh)
        r = subprocess.run([exe, "check", "-c", f], capture_output=True, text=True)
        assert r.returncode == 0, (n.kind, n.name, r.stderr.strip()[-300:])
    print(f"sing-box check: {len(made)} nodes accepted")
print("OK")
