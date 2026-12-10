"""Le même poste vu à plusieurs adresses (bail DHCP changé) : seule l'adresse active reste."""
import copy
import os
import sys
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "cockpit", "app"))
sys.path.insert(0, os.path.join(ROOT, "tests"))
os.environ.setdefault("COCKPIT_SCAN", "0")

import config as C  # noqa: E402
import model as M  # noqa: E402

NOW = 1_000_000
SCAN_START = NOW - 300
DAY = 86400


def dev(seen, first=None, **kw):
    return dict({"last_seen": seen, "first_seen": first or seen - 10 * DAY, "ports": [135, 445]}, **kw)


def build(devices, cfg=None):
    scan = {"last_scan": NOW, "scan_started": SCAN_START, "devices": devices}
    mdl = M.build(cfg or C.load(), scan, None, {}, [], [], now=NOW)
    return {n["ip"]: n for n in mdl.nodes.values() if n.get("ip") in devices}   # seulement ce que le scan a vu ici


class SamePcSeveralAddresses(unittest.TestCase):
    def test_a_new_dhcp_lease_keeps_only_the_active_address(self):
        ips = build({"192.0.2.23": dev(NOW - 2 * DAY, first=NOW - 40 * DAY, mac="3c:52:82:00:64:17", netbios="PC-COMPTA-03"),
                     "192.0.2.47": dev(NOW - 60, first=NOW - 2 * DAY, mac="3c:52:82:00:64:17", netbios="PC-COMPTA-03", new=True),
                     "192.0.2.50": dev(NOW - 3 * DAY, mac="3c:52:82:00:99:01", netbios="PC-ACCUEIL")})
        self.assertNotIn("192.0.2.23", ips)
        pc = ips["192.0.2.47"]
        self.assertEqual((pc["name"], pc["first_seen"], bool(pc.get("new"))), ("PC-COMPTA-03", NOW - 40 * DAY, False))   # déjà connu
        self.assertIn("192.0.2.50", ips)                                   # un autre poste éteint reste là, absent

    def test_without_mac_the_netbios_or_dns_name_tells(self):
        ips = build({"198.51.100.10": dev(NOW - DAY, netbios="PC-RH-01"), "198.51.100.77": dev(NOW - 30, netbios="PC-RH-01"),
                     "198.51.100.11": dev(NOW - DAY, hostname="pc-it-02.example.local"),
                     "198.51.100.78": dev(NOW - 30, hostname="pc-it-02.example.local.")})
        self.assertEqual(sorted(ips), ["198.51.100.77", "198.51.100.78"])

    def test_two_active_addresses_both_stay(self):
        ips = build({"192.0.2.5": dev(NOW - 30, mac="00:50:56:aa:bb:cc", hostname="srv-files"),
                     "192.0.2.6": dev(NOW - 20, mac="00:50:56:aa:bb:cc", hostname="srv-files")})
        self.assertEqual(sorted(ips), ["192.0.2.5", "192.0.2.6"])

    def test_switched_off_pc_keeps_its_latest_address(self):
        ips = build({"192.0.2.30": dev(NOW - 5 * DAY, mac="3c:52:82:00:00:30"), "192.0.2.31": dev(NOW - 2 * DAY, mac="3c:52:82:00:00:30"),
                     "192.0.2.32": dev(NOW - 6 * DAY, mac="3c:52:82:00:00:30")})
        self.assertEqual(sorted(ips), ["192.0.2.31"])
        self.assertFalse(ips["192.0.2.31"]["present"])                    # éteint : il restera « absent », une seule fois

    def test_a_router_mac_does_not_make_twins(self):
        # proxy ARP : toutes les adresses d'un réseau routé répondent avec la MAC du routeur
        router = "00:09:0f:aa:00:01"
        ips = build({"203.0.113.10": dev(NOW - 10, mac=router), "203.0.113.11": dev(NOW - 10, mac=router),
                     "203.0.113.12": dev(NOW - 10, mac=router), "203.0.113.40": dev(NOW - 2 * DAY, mac=router)})
        self.assertIn("203.0.113.40", ips)                                 # éteint, mais pas le jumeau d'un autre

    def test_same_name_in_two_buildings_are_two_pcs(self):
        cfg = copy.deepcopy(C.load())
        cfg["sites"] = [{"name": "Siège", "subnets": ["192.0.2.0/24"]}, {"name": "Agence", "subnets": ["198.51.100.0/24"]}]
        ips = build({"192.0.2.60": dev(NOW - DAY, netbios="PC-ACCUEIL"), "198.51.100.60": dev(NOW - 30, netbios="PC-ACCUEIL")}, cfg)
        self.assertEqual(sorted(ips), ["192.0.2.60", "198.51.100.60"])

    def test_a_vm_with_two_addresses_shows_once(self):
        scan = {"last_scan": NOW, "scan_started": SCAN_START,
                "devices": {"192.0.2.20": dev(NOW - 30, mac="00:50:56:00:00:20"), "192.0.2.21": dev(NOW - 30, mac="00:50:56:00:00:20")}}
        vc = {"up": True, "hosts": [{"name": "esx1.example.local", "ips": ["192.0.2.5"]}], "datastores": [], "alarms": [], "links": [],
              "vms": [{"name": "FILESRV01", "host": "esx1.example.local", "ips": ["192.0.2.20", "192.0.2.21"], "power": "poweredOn", "macs": ["00:50:56:00:00:20"]}]}
        mdl = M.build(C.load(), scan, vc, {}, [], [], now=NOW)
        vm = [n for n in mdl.nodes.values() if n.get("ip") in ("192.0.2.20", "192.0.2.21")]
        self.assertEqual([(n["role"], n["ip"]) for n in vm], [("vm", "192.0.2.20")])
        self.assertEqual(vm[0]["details"]["autres IP"], "192.0.2.21")

    def test_generic_names_do_not_join(self):
        ips = build({"192.0.2.70": dev(NOW - DAY, hostname="localhost"), "192.0.2.71": dev(NOW - 30, hostname="localhost"),
                     "192.0.2.72": dev(NOW - DAY, netbios="192.0.2.72"), "192.0.2.73": dev(NOW - 30, hostname="192-0-2-73")})
        self.assertEqual(sorted(ips), ["192.0.2.70", "192.0.2.71", "192.0.2.72", "192.0.2.73"])



class ReusedAddress(unittest.TestCase):
    """Une adresse reprise par un autre équipement (bail DHCP donné à un téléphone) : il ne garde rien de l'ancien."""

    def test_the_new_device_does_not_inherit_the_old_name(self):
        from test_auth import load
        load(COCKPIT_AUTH="off")
        import main
        old = {"ip": "192.0.2.40", "mac": "3c:52:82:00:00:40", "netbios": "PC-OLD", "hostname": "pc-old.example.local", "ports": [445],
               "first_seen": 1000, "last_seen": 2000}
        mine = {"ip": "192.0.2.41", "mac": "3c:52:82:00:00:41", "netbios": "PC-SAME", "hostname": "pc-same.example.local", "ports": [445],
                "first_seen": 1000, "last_seen": 2000}
        found = {"192.0.2.40": {"ip": "192.0.2.40", "mac": "80:5e:c0:00:00:01", "vendor": "Yealink", "hostname": None, "ports": [], "netbios": None},
                 "192.0.2.41": {"ip": "192.0.2.41", "mac": "3c:52:82:00:00:41", "vendor": None, "hostname": None, "ports": [], "netbios": None}}
        state = {"devices": {"192.0.2.40": dict(old), "192.0.2.41": dict(mine)}, "known_macs": {}, "baseline_done": True}
        with mock.patch.dict(main.SCAN, state), mock.patch.object(main.scanner, "ping_sweep", return_value=found), \
                mock.patch.object(main.scanner, "port_scan", return_value={}), mock.patch.object(main.scanner, "netbios_scan", return_value={}), \
                mock.patch.object(main.scanner, "reverse_dns", return_value={}), mock.patch.object(main.scanner, "traceroute", return_value=[]), \
                mock.patch.object(main.scanner, "default_gateway", return_value=None), mock.patch.object(main, "poll_snmp"), \
                mock.patch.object(main, "save_state"), mock.patch.object(main, "write_targets"), mock.patch.object(main, "VC", None), \
                mock.patch.object(main.C, "all_subnets", return_value=["192.0.2.0/24"]), mock.patch.object(main.C, "SCAN_OVERRIDE", "1"):
            main.do_scan()
            phone, pc = dict(main.SCAN["devices"]["192.0.2.40"]), dict(main.SCAN["devices"]["192.0.2.41"])
        self.assertEqual((phone.get("netbios"), phone.get("hostname"), phone["mac"]), (None, None, "80:5e:c0:00:00:01"))
        self.assertGreater(phone["first_seen"], 2000)
        self.assertEqual((pc["netbios"], pc["hostname"], pc["first_seen"]), ("PC-SAME", "pc-same.example.local", 1000))   # même poste : il garde tout


if __name__ == "__main__":
    unittest.main()
