"""VLANs and routing between them: what each way of answering gives, and what the VLAN screen says about it."""
import os
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "cockpit" / "app"))
os.environ.setdefault("COCKPIT_SCAN", "0")

import config as C  # noqa: E402
import model as M  # noqa: E402
import snmp as S  # noqa: E402
import vlans as V  # noqa: E402


def bitmap(ports, size=8, first=1):
    return " ".join(f"{sum(0x80 >> j for j in range(8) if i * 8 + j + first in ports):02X}" for i in range(size))


def walker(rows):
    return lambda oid, octets=False: dict(rows.get(oid, {}))


def ports(n, extra=None):
    return dict({str(i): {"name": f"1/1/{i}", "up": True} for i in range(1, n + 1)}, **{k: {"name": v, "up": True} for k, v in (extra or {}).items()})


class Reading(unittest.TestCase):
    def test_bits(self):
        self.assertEqual(V.bits("80 01"), {1, 16})
        self.assertEqual(V.bits("60 00", 0), {1, 2})
        self.assertEqual(V.bits(bitmap({3, 24})), {3, 24})
        for junk in ("", None, "zz", "No Such Object"):
            self.assertEqual(V.bits(junk), set())

    def test_interface_names(self):
        names = {10: "SERVERS", 20: "OFFICE"}
        for name, want in (("Vl10", 10), ("vlan10", 10), ("Vlan-interface10", 10), ("Vlanif10", 10), ("irb.20", 20), ("port1.30", 30), ("VLAN 0040", 40),
                           ("office", 20), ("ge-0/0/1.0", None), ("1/1/10", None), ("port10", None), ("lo0", None), ("vlan4095", None), (None, None)):
            self.assertEqual(V.iface_vlan(name, names), want, name)

    def test_standard_switch(self):
        o = V.OID
        rows = {o["qName"]: {"10": "SERVERS", "30": "VOICE"}, o["qPvid"]: {"1": "10", "2": "10", "3": "1"},
                o["qEgress"]: {"0.10": bitmap({1, 2, 3}), "0.30": bitmap({2, 3})}, o["qUntagged"]: {"0.10": bitmap({1, 2}), "0.30": bitmap(set())},
                o["ipForwarding"]: {"": "1"}, o["ipIfIndex"]: {"192.0.2.1": "90", "127.0.0.1": "91", "198.51.100.1": "92"},
                o["ipMask"]: {"192.0.2.1": "255.255.255.0", "127.0.0.1": "255.0.0.0", "198.51.100.1": "255.255.255.128"}}
        p = ports(3, {"90": "vlan10", "92": "vlan30"})
        got = V.read(walker(rows), p, {}, {}, False)
        self.assertEqual([(p[k]["vlan"], p[k]["tagged"]) for k in "123"], [(10, []), (10, [30]), (None, [10, 30])])      # port 3: tagged only
        self.assertEqual(got["vlans"], {10: "SERVERS", 30: "VOICE"})
        self.assertTrue(got["routing"])
        self.assertEqual([(x["net"], x["vlan"]) for x in got["nets"]], [("192.0.2.0/24", 10), ("198.51.100.0/25", 30)])

    def test_bridge_ports_are_not_interfaces(self):
        rows = {V.OID["qPvid"]: {"1": "10"}}
        p = {"10101": {"name": "Gi1/0/1"}}
        V.read(walker(rows), p, {"10101": "10101"}, {"1": "10101"}, False)
        self.assertEqual(p["10101"]["vlan"], 10)

    def test_cisco(self):
        o = V.OID
        rows = {o["vtpName"]: {"1.1": "default", "1.10": "DATA", "1.20": "VOICE", "1.1002": "fddi-default"}, o["vmVlan"]: {"1": "10", "2": "20"},
                o["trunkStatus"]: {"1": "2", "2": "2", "3": "1"}, o["trunkNative"]: {"3": "1"},
                o["trunkVlans"]: {"3": " ".join(["7F"] + ["FF"] * 127)}, o["trunkVlans2k"]: {"3": " ".join(["FF"] * 128)}}
        p = ports(3)
        got = V.read(walker(rows), p, {}, {}, True)
        self.assertEqual(got["vlans"], {1: "default", 10: "DATA", 20: "VOICE"})
        self.assertEqual((p["1"]["vlan"], p["2"]["vlan"], p["3"]["vlan"], p["3"]["tagged"]), (10, 20, 1, [10, 20]))      # "all" means the ones that exist
        # small business Cisco answers the common way
        p = ports(1)
        V.read(walker({o["qPvid"]: {"1": "7"}}), p, {}, {}, True)
        self.assertEqual(p["1"]["vlan"], 7)

    def test_a_silent_or_odd_device(self):
        p = ports(2)
        self.assertEqual(V.read(walker({}), p, {}, {}, False), {"vlans": {}, "nets": [], "routing": False})
        self.assertNotIn("vlan", p["1"])
        odd = {V.OID["qName"]: {"x": "a", "99999": "b"}, V.OID["ipIfIndex"]: {"bad": "1", "192.0.2.1": "1"}, V.OID["ipMask"]: {"192.0.2.1": "nope"}}
        self.assertEqual(V.read(walker(odd), p, {}, {}, False)["nets"], [])

    def test_long_bitmaps_are_read_whole(self):
        # snmpwalk breaks long octet strings every 16 bytes, on lines that do not start with an OID
        text = '.1.3.6.1.9.10 "FF FF FF FF FF FF FF FF FF FF FF FF FF FF FF FF \n80 00 "\n.1.3.6.1.9.20 "01 "\n'
        with mock.patch.object(S, "conf_dir", return_value="/tmp"), \
                mock.patch.object(S.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, text, "")):
            got = S.walk("192.0.2.1", "c", ".1.3.6.1.9", octets=True)
        self.assertEqual(V.bits(got["10"]), set(range(1, 130)))
        self.assertEqual(V.bits(got["20"]), {8})


def switch(ip, name, plist, vlans, **kw):
    base = {"alias": "", "speed_mbps": 1000, "up": True, "macs": [], "neighbors": []}
    return dict({"ip": ip, "version": 2, "model": None, "name": name, "descr": "", "oid": "", "arp": {}, "nets": [], "routing": False, "vlans": vlans,
                 "ports": [dict(base, ifindex=str(i), name=f"p{i}", **p) for i, p in enumerate(plist, 1)]}, **kw)


def lldp(name):
    return [{"proto": "LLDP", "name": name, "chassis_mac": None, "port": "x", "ip": None, "platform": None}]


class Screen(unittest.TestCase):
    MAC = "00:00:5e:00:53:%02x"

    def build(self, *switches):
        cfg = C.load()
        cfg["sites"] = [{"name": "A", "subnets": ["192.0.2.0/25", "192.0.2.128/25"]}]
        cfg["subnet_names"] = {"192.0.2.128/25": "Offices"}
        now = 1_000_000
        dev = {ip: {"ip": ip, "mac": self.MAC % n, "vendor": None, "hostname": None, "ports": [], "netbios": None, "last_seen": now, "first_seen": now}
               for n, ip in enumerate(("192.0.2.10", "192.0.2.11", "192.0.2.12", "192.0.2.200", "192.0.2.201"), 1)}
        scan = {"devices": dev, "last_scan": now, "scan_started": now - 5, "paths": {}, "gateway": None, "subnets": ["192.0.2.0/25", "192.0.2.128/25"], "dcs": []}
        return M.build(cfg, scan, None, {"devices": list(switches)}, [], [], now=now)

    def pair(self, core_up, floor_up, core_nets=(), routing=False, floor_vlans=None):
        m = self.MAC
        core = switch("192.0.2.2", "CORE", [dict(vlan=10, tagged=[], macs=[m % 1]), dict(vlan=10, tagged=[], macs=[m % 2]), dict(neighbors=lldp("FLOOR"), **core_up)],
                      {10: "SERVERS", 20: "VLAN0020", 30: "VOICE"}, nets=list(core_nets), routing=routing)
        floor = switch("192.0.2.3", "FLOOR", [dict(vlan=20, tagged=[], macs=[m % 4]), dict(vlan=20, tagged=[30], macs=[m % 5]), dict(neighbors=lldp("CORE"), **floor_up)],
                       floor_vlans or {10: "SERVERS", 20: "VLAN0020", 30: "VOICE"})
        return V.view(self.build(core, floor))

    def test_devices_networks_and_gateways(self):
        net = [{"ip": "192.0.2.1", "net": "192.0.2.0/25", "vlan": 10, "iface": "Vl10"}, {"ip": "192.0.2.129", "net": "192.0.2.128/25", "vlan": None, "iface": "port3"}]
        d = self.pair(dict(vlan=10, tagged=[20, 30]), dict(vlan=10, tagged=[20, 30]), net, True)
        by = {v["id"]: v for v in d["vlans"]}
        self.assertEqual((by[10]["name"], by[10]["count"], by[10]["nets"][0]["gateway"]), ("SERVERS", 2, "192.0.2.1"))
        self.assertEqual((by[20]["name"], by[20]["count"], by[20]["nets"][0]["gateway"]), ("Offices", 2, "192.0.2.129"))     # a firewall port, found by its devices
        self.assertEqual([x["vlan"] for x in d["routers"][0]["nets"]], [10, 20])
        self.assertEqual(d["mismatches"], [])

    def test_a_network_without_a_known_gateway_is_said_to_be_a_guess(self):
        d = self.pair(dict(vlan=10, tagged=[20]), dict(vlan=10, tagged=[20]))
        self.assertEqual(d["routers"], [])
        self.assertEqual([(x["net"], x["guess"], x["gateway"]) for x in d["vlans"][0]["nets"]], [("192.0.2.0/25", True, None)])

    def test_links_set_differently_at_each_end(self):
        d = self.pair(dict(vlan=10, tagged=[20, 30]), dict(vlan=10, tagged=[20]))
        self.assertEqual([(x["kind"], x["vlan"], x["a"]["name"], x["b"]["name"]) for x in d["mismatches"]], [("missing", 30, "CORE", "FLOOR")])
        d = self.pair(dict(vlan=10, tagged=[20]), dict(vlan=20, tagged=[10]))
        self.assertEqual([(x["kind"], x["va"], x["vb"]) for x in d["mismatches"]], [("native", 10, 20)])
        # a VLAN the other switch does not have stops there on purpose
        d = self.pair(dict(vlan=10, tagged=[20, 30]), dict(vlan=10, tagged=[20]), floor_vlans={10: "SERVERS", 20: ""})
        self.assertEqual(d["mismatches"], [])


if __name__ == "__main__":
    unittest.main()
