"""UniFi Network connector, against a fake controller (tests/unifi_answers.py)."""
import json
import os
import sys
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "cockpit" / "app"))
sys.path.insert(0, str(ROOT / "tests"))
os.environ.setdefault("COCKPIT_CONFIG", str(ROOT / "config" / "cockpit.example.yml"))
os.environ.setdefault("COCKPIT_DATA", tempfile.mkdtemp())

import unifi as U  # noqa: E402
import unifi_answers as A  # noqa: E402


class Base(unittest.TestCase):
    def controller(self, **kw):
        handler = type("Handler", (A.Controller,), dict({"sessions": set(), "log": []}, **kw))
        srv = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        return handler, f"http://127.0.0.1:{srv.server_port}"

    def client(self, url, password="view-only", **kw):
        return U.Unifi(url, "netcockpit", password, **kw)


class Reading(Base):
    def test_application_alone_and_unifi_os(self):
        for is_os in (False, True):
            with self.subTest(unifi_os=is_os):
                h, url = self.controller(unifi_os=is_os)
                c = self.client(url)
                c.poll()
                self.assertTrue(c.state["up"], c.state["error"])
                self.assertEqual([(d["name"], d["kind"]) for d in c.state["devices"]],
                                 [("Gateway", "gateway"), ("SW-TOP", "switch"), ("SW-FLOOR", "switch"), ("AP-HALL", "ap"), ("AP-YARD", "ap")])
                self.assertEqual(c.state["sites"], ["Head office"])
                c.poll()                                  # same session: one sign-in only
                self.assertEqual([m for m, _ in h.log].count("POST"), 1)

    def test_reads_only_and_keeps_no_key(self):
        h, url = self.controller()
        c = self.client(url)
        c.poll()
        self.assertEqual({p for m, p in h.log if m != "GET"}, {"/api/login"})
        self.assertNotIn("SECRET", json.dumps(c.state))

    def test_ports(self):
        _, url = self.controller()
        c = self.client(url)
        c.poll()
        ports = {p["n"]: p for p in c.state["devices"][1]["ports"]}
        self.assertEqual((ports[1]["alias"], ports[2]["alias"]), ("To floor 1", ""))
        self.assertEqual((ports[2]["poe"], ports[2]["poe_w"]), (True, 6.4))
        self.assertEqual((ports[4]["up"], ports[4]["speed_mbps"], ports[7]["off"]), (False, 0, True))
        self.assertEqual(c.rates()[("192.0.2.2", "Port 3")], {"in": 1000000, "out": 2000000})

    def test_expired_session_signs_in_again(self):
        h, url = self.controller()
        c = self.client(url)
        c.poll()
        h.sessions.clear()
        c.poll()
        self.assertTrue(c.state["up"])
        self.assertEqual([m for m, _ in h.log].count("POST"), 2)

    def test_one_site(self):
        _, url = self.controller(sites=[{"name": "default", "desc": "Head office"}, {"name": "ab12", "desc": "Depot"}, {"name": "../x", "desc": "Odd"}])
        c = self.client(url, site="Depot")
        c.poll()
        self.assertEqual((c.state["up"], c.state["sites"], c.state["devices"]), (True, ["Depot"], []))
        c = self.client(url, site="Nowhere")
        c.poll()
        self.assertIn("UNIFI_SITE", c.state["error"])

    def test_refused_account_is_not_tried_again_at_once(self):
        h, url = self.controller()
        c = self.client(url, "wrong-password")
        c.poll()
        c.poll()
        self.assertFalse(c.state["up"])
        self.assertIn("UNIFI_PASSWORD", c.state["error"])
        self.assertNotIn("wrong-password", c.state["error"])
        self.assertEqual([m for m, _ in h.log].count("POST"), 1)

    def test_second_factor_is_explained(self):
        _, url = self.controller(unifi_os=True, login_status=499)
        c = self.client(url)
        c.poll()
        self.assertIn("compte local", c.state["error"])

    def test_no_password_to_a_site_that_is_not_unifi(self):
        h, url = self.controller()
        h.do_GET = lambda self: self._send(200, b"<title>Something else</title>")
        c = self.client(url)
        c.bases = [url, "http://127.0.0.1:1"]             # address given without a port: several ports are tried
        c.poll()
        self.assertIn("UNIFI_URL", c.state["error"])
        self.assertNotIn("POST", [m for m, _ in h.log])

    def test_unexpected_values(self):
        for bad in ({}, {"mac": 5}, {"mac": A.TOP, "port_table": "x", "uplink": 3, "state": "?", "network_table": [1, {"ip": []}], "num_sta": None},
                    {"mac": A.TOP, "type": {"a": 1}, "name": ["x"], "port_table": [{"port_idx": True}, {"port_idx": "2", "poe_power": "n/a", "speed": {}, "up": 1}]}):
            U.read_device(bad)
        self.assertIsNone(U.read_client({"mac": "nope"}))

    def test_unreachable_keeps_the_last_known_switches(self):
        h, url = self.controller()
        c = self.client(url)
        c.poll()
        h.do_GET = lambda self: self._send(500)
        c.poll()
        self.assertFalse(c.state["up"])
        self.assertEqual(len(c.state["devices"]), 5)
        self.assertEqual(c.rates(), {})


class Map(Base):
    def build(self, snmp=None, vc=None, overrides=None, lldp=()):
        import config as C
        import model as M
        _, url = self.controller()
        c = self.client(url)
        c.poll()
        cfg = C.load()
        cfg["sites"], cfg["overrides"], cfg["watch"] = [{"name": "Head office", "subnets": ["192.0.2.0/24"]}], overrides or {}, []
        macs = {1: None, 2: A.TOP, 4: A.HALL, 21: A.PC, 22: A.PRINTER, 23: None, 24: A.LAPTOP, 25: A.SRV}
        scan = {"last_scan": 1000, "gateway": "192.0.2.1",
                "devices": {f"192.0.2.{i}": {"last_seen": 1000, "ports": [], "mac": m, "vendor": "Ubiquiti Inc" if i in (2, 4) else None} for i, m in macs.items()}}
        mdl = M.build(cfg, scan, vc, {"devices": snmp or []}, [], list(lldp), now=1000, unifi=c.state)
        M.apply_live(mdl, {"icmp": {}, "tcp": {}, "rtt": {}, "ever_up": {}, "agents_alive": set(), "metrics": {}, "alerts": [], "internet": 1})
        return M, mdl

    def test_tree(self):
        _, m = self.build()
        at = lambda i: m.nodes[f"ip:192.0.2.{i}"]
        self.assertEqual((at(2)["name"], at(2)["role"], at(2)["brand"]), ("SW-TOP", "switch", "Ubiquiti · UniFi"))
        self.assertEqual((at(3)["parent"], at(3)["link"]), ("ip:192.0.2.2", "Port 1"))         # unknown to the scan, still on the map
        self.assertEqual((at(4)["parent"], at(4)["link"], at(4)["role"]), ("ip:192.0.2.2", "Port 2", "wifi"))
        self.assertEqual((at(5)["parent"], at(5)["link_kind"]), ("ip:192.0.2.4", "wifi"))      # meshed access point
        self.assertEqual((at(21)["parent"], at(21)["link"]), ("ip:192.0.2.3", "Port 2"))
        self.assertEqual((at(23)["parent"], at(23)["mac"]), ("ip:192.0.2.3", A.PHONE))         # found by address, MAC learnt
        self.assertEqual((at(24)["parent"], at(24)["link"]), ("ip:192.0.2.4", "Wi-Fi"))
        self.assertEqual((at(25)["parent"], at(25)["link"]), ("ip:192.0.2.2", "Port 3"))
        self.assertTrue(at(2)["parent"].startswith("net:"))
        self.assertEqual(at(22)["parent"][:4], "net:")                                         # on the gateway: stays under its network
        self.assertEqual(at(1)["parent"], "internet")
        self.assertNotIn("ip:203.0.113.7", m.nodes)                                            # the public address is not one more device
        self.assertEqual(at(3)["status"], "up")

    def test_switches_screen(self):
        M, m = self.build()
        v = {s["name"]: s for s in M.switches_view(m, {("192.0.2.2", "Port 3"): {"in": 5, "out": 6}})["switches"]}
        self.assertEqual(set(v), {"SW-TOP", "SW-FLOOR", "Gateway"})
        top = {p["name"]: p for p in v["SW-TOP"]["ports"]}
        self.assertEqual((top["Port 2"]["poe_w"], top["Port 3"]["in_bps"], top["Port 7"]["off"]), (6.4, 5, True))
        self.assertEqual([d["name"] for d in top["Port 24"]["devices"]], ["Gateway"])
        floor = {p["name"]: p for p in v["SW-FLOOR"]["ports"]}
        self.assertEqual((floor["Port 4"]["others"], floor["Port 4"]["devices"]), (["Coffee <b>machine</b>"], []))
        gw = {p["name"]: p for p in v["Gateway"]["ports"]}
        self.assertEqual([d["ip"] for d in gw["Port 6"]["devices"]], ["192.0.2.22"])
        self.assertTrue(v["SW-TOP"]["unifi"])

    def test_same_switch_also_read_over_snmp_and_seen_by_a_server(self):
        snmp = [{"name": "SW-TOP", "ip": "192.0.2.2", "descr": "USW", "oid": "", "arp": {},
                 "ports": [{"name": "0/3", "alias": "", "up": True, "speed_mbps": 1000, "macs": [A.SRV], "neighbors": []}]}]
        lldp = [{"instance": "srv", "ip": "192.0.2.25", "chassis_name": "SW-TOP", "mgmt_ip": "192.0.2.2", "port_id": "0/3", "protocol": "LLDP", "interface": "eth0"}]
        M, m = self.build(snmp=snmp, lldp=lldp)
        top = next(s for s in M.switches_view(m, {})["switches"] if s["name"] == "SW-TOP")
        ports = {p["name"]: p for p in top["ports"]}
        self.assertNotIn("0/3", ports)
        self.assertEqual([d["ip"] for d in ports["Port 3"]["devices"]], ["192.0.2.25"])
        self.assertEqual(ports["Port 3"]["via"], ["LLDP (eth0)", "UniFi"])

    def test_wifi_client_seen_by_another_switch_stays_on_its_access_point(self):
        snmp = [{"name": "SW-OTHER", "ip": "192.0.2.50", "descr": "", "oid": "", "arp": {},
                 "ports": [{"name": "Gi0/1", "alias": "", "up": True, "speed_mbps": 1000, "macs": [A.LAPTOP], "neighbors": []}]}]
        _, m = self.build(snmp=snmp)
        self.assertEqual(m.nodes["ip:192.0.2.24"]["parent"], "ip:192.0.2.4")
        self.assertFalse([e for e in m.extra_edges if e["target"] == "ip:192.0.2.24"])

    def test_names_and_types_chosen_by_hand_win(self):
        _, m = self.build(overrides={"192.0.2.2": {"name": "Core", "role": "network"}})
        self.assertEqual((m.nodes["ip:192.0.2.2"]["name"], m.nodes["ip:192.0.2.2"]["role"]), ("Core", "network"))

    def test_without_unifi_nothing_changes(self):
        import config as C
        import model as M
        m = M.build(C.load(), {"last_scan": 1000, "devices": {}}, None, {}, [], [], now=1000)
        self.assertFalse(m.switch_ports)


if __name__ == "__main__":
    unittest.main()
