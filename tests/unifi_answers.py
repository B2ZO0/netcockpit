"""A UniFi Network controller for the tests and the demo: answers written by hand from the field names the API is known to
use, not recordings of a real controller. Documentation addresses and invented names only.

One site: gateway (port 5) -> SW-TOP (port 1 -> SW-FLOOR) ; SW-TOP port 2 -> AP-HALL ; AP-YARD meshed on AP-HALL."""
import json
from http.server import BaseHTTPRequestHandler

GW, TOP, FLOOR, HALL, YARD = (f"00:00:5e:00:53:{x}" for x in ("01", "02", "03", "04", "05"))
PC, PRINTER, PHONE, LAPTOP, SRV, GHOST = (f"00:00:5e:00:53:{x}" for x in ("11", "12", "13", "14", "15", "16"))


def port(n, up=True, name=None, speed=1000, poe=None, uplink=False, rx=0, tx=0, **kw):
    return dict({"port_idx": n, "name": name or f"Port {n}", "up": up, "enable": True, "speed": speed if up else 0, "is_uplink": uplink,
                 "port_poe": poe is not None, "poe_power": poe or "0.00", "rx_bytes-r": rx, "tx_bytes-r": tx, "mac_table": []}, **kw)


def device(mac, kind, model, name, ip, ports=(), up=None, **kw):
    return dict({"mac": mac, "type": kind, "model": model, "name": name, "ip": ip, "adopted": True, "state": 1, "version": "7.1.26.15869",
                 "port_table": list(ports), "num_sta": 0, "x_authkey": "SECRET-AUTHKEY", "x_vwirekey": "SECRET-VWIREKEY",
                 "uplink": up or {}}, **kw)


def link(mac, port, kind="wire"):
    return {"type": kind, "uplink_mac": mac, "uplink_remote_port": port}


DEVICES = [
    device(GW, "udm", "UDMPRO", "Gateway", "203.0.113.7", [port(5), port(6, name="Reception PC"), port(9, name="WAN", uplink=True)],
           network_table=[{"ip": "192.0.2.1", "purpose": "corporate"}]),
    device(TOP, "usw", "USL24P", "SW-TOP", "192.0.2.2", [port(1, name="To floor 1"), port(2, poe="6.42"), port(3, rx=125000, tx=250000), port(4, up=False),
                                                      port(7, up=False, enable=False), port(24, uplink=True)], link(GW, 5)),
    device(FLOOR, "usw", "USL8LP", "SW-FLOOR", "192.0.2.3", [port(1, uplink=True), port(2), port(3, poe="3.1"), port(4)], link(TOP, 1)),
    device(HALL, "uap", "U6PRO", "AP-HALL", "192.0.2.4", up=link(TOP, 2), num_sta=2),
    device(YARD, "uap", "U6M", "AP-YARD", "192.0.2.5", up=link(HALL, None, "wireless"), num_sta=1),
    device("00:00:5e:00:53:0f", "usw", "USF5P", "Not adopted", "192.0.2.9", adopted=False),
]
CLIENTS = [
    {"mac": PC, "ip": "192.0.2.21", "hostname": "pc-desk", "is_wired": True, "sw_mac": FLOOR, "sw_port": 2},
    {"mac": PHONE, "ip": "192.0.2.23", "is_wired": True, "sw_mac": FLOOR, "sw_port": 3},
    {"mac": GHOST, "name": "Coffee <b>machine</b>", "is_wired": True, "sw_mac": FLOOR, "sw_port": 4},      # never seen by the scan
    {"mac": SRV, "ip": "192.0.2.25", "is_wired": True, "sw_mac": TOP, "sw_port": 3},
    {"mac": PRINTER, "ip": "192.0.2.22", "is_wired": True, "sw_mac": GW, "sw_port": 6},
    {"mac": LAPTOP, "ip": "192.0.2.24", "is_wired": False, "ap_mac": HALL, "essid": "example", "sw_mac": TOP, "sw_port": 2},
    {"mac": HALL, "ip": "192.0.2.4", "is_wired": True, "sw_mac": TOP, "sw_port": 2},                      # the access point itself
]


class Controller(BaseHTTPRequestHandler):
    """unifi_os: a gateway or CloudKey (/api/auth/login, /proxy/network) ; else the application alone (/api/login, /manage)."""
    unifi_os, password, sites, sessions, log, login_status = False, "view-only", [{"name": "default", "desc": "Head office"}], set(), [], None

    def _send(self, code, body=None, headers=()):
        raw = body if isinstance(body, bytes) else json.dumps(body if body is not None else {}).encode()
        self.send_response(code)
        for k, v in headers:
            self.send_header(k, v)
        self.send_header("Content-Type", "text/html" if isinstance(body, bytes) else "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        self.log.append(("GET", self.path))
        if self.path == "/":
            return self._send(200, b"<title>UniFi OS</title>") if self.unifi_os else self._send(302, b"", [("Location", "/manage")])
        cookie = self.headers.get("Cookie") or ""
        if not any(s in cookie for s in self.sessions):
            return self._send(401, {"meta": {"rc": "error", "msg": "api.err.LoginRequired"}, "data": []})
        path = self.path.removeprefix("/proxy/network") if self.unifi_os else self.path
        if self.unifi_os and path == self.path:
            return self._send(404)
        data = {"/api/self/sites": self.sites, "/api/s/default/stat/device": DEVICES, "/api/s/default/stat/sta": CLIENTS}.get(path)
        return self._send(200, {"meta": {"rc": "ok"}, "data": data}) if data is not None else self._send(200, {"meta": {"rc": "ok"}, "data": []})

    def do_POST(self):
        self.log.append(("POST", self.path))
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.path != ("/api/auth/login" if self.unifi_os else "/api/login"):
            return self._send(404)
        if self.login_status:
            return self._send(self.login_status, {"code": "MFA_AUTH_REQUIRED"} if self.login_status == 499 else {})
        if (body.get("username"), body.get("password")) != ("netcockpit", self.password):
            return self._send(403 if self.unifi_os else 400, {"meta": {"rc": "error", "msg": "api.err.Invalid"}, "data": []})
        s = f"session{len(self.log)}"
        self.sessions.add(s)
        self._send(200, {"meta": {"rc": "ok"}}, [("Set-Cookie", f"{'TOKEN' if self.unifi_os else 'unifises'}={s}; Path=/; HttpOnly")])

    def log_message(self, *a):
        pass
