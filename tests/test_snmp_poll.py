"""What the cockpit keeps of a switch's SNMP answers. Run: python3 -m unittest discover -s tests"""
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "cockpit"))
from app import snmp  # noqa: E402


class CdpNeighbour(unittest.TestCase):
    ANSWERS = {
        "sysName": {"": "SW-CORE"},
        "sysDescr": {"": "Cisco IOS Software, C2960X"},
        "ifName": {"1": "Gi1/0/1", "2": "Gi1/0/2"},
        "ifOperStatus": {"1": "up", "2": "up"},
        "cdpDeviceId": {"1.1": "SW-FLOOR1.example.local", "2.1": "AP-HALL(SERIAL)"},
        "cdpDevicePort": {"1.1": "Gi0/24", "2.1": "Gi0"},
    }

    def poll(self):
        by_oid = {snmp.OID[k]: v for k, v in self.ANSWERS.items()}
        with mock.patch.object(snmp, "walk", lambda ip, community, oid, **k: dict(by_oid.get(oid, {}))):
            return snmp.poll_device("192.0.2.10", "public")

    def test_a_switch_keeps_its_own_name(self):
        self.assertEqual(self.poll()["name"], "SW-CORE")

    def test_the_neighbours_keep_theirs(self):
        names = {n["name"] for p in self.poll()["ports"] for n in p["neighbors"]}
        self.assertEqual(names, {"SW-FLOOR1.example.local", "AP-HALL"})


if __name__ == "__main__":
    unittest.main()
