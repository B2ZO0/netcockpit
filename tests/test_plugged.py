"""Fiche d'un équipement : où il est branché (face avant du switch, chemin physique jusqu'à Internet)."""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "cockpit" / "app"))
from test_auth import load  # noqa: E402


class Plugged(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        load(COCKPIT_AUTH="off")
        import main
        cls.main = main

    def model(self):
        nodes = {
            "internet": {"id": "internet", "name": "Internet", "role": "internet", "parent": None},
            "gw": {"id": "gw", "name": "Pare-feu", "role": "firewall", "parent": "internet"},
            "lan": {"id": "lan", "name": "LAN", "role": "subnet", "parent": "gw"},
            "sw": {"id": "sw", "name": "SW-ETAGE1", "role": "switch", "ip": "10.10.0.2", "parent": "lan"},
            "pc": {"id": "pc", "name": "PC-COMPTA-03", "role": "windows", "parent": "sw", "link": "1/1/14", "link_kind": "switch"},
            "vm": {"id": "vm", "name": "VM", "role": "vm", "parent": "pc", "link": None, "link_kind": "vm"},
        }
        ports = {"1/1/2": {"devices": [], "up": True}, "1/1/14": {"devices": ["pc"], "speed_mbps": 1000}, "1/1/10": {"devices": [], "up": False}}
        return SimpleNamespace(nodes=nodes, switch_ports={"sw": ports})

    def test_faceplate_and_physical_path(self):
        m = self.model()
        with mock.patch.object(self.main, "traffic", return_value={("10.10.0.2", "1/1/14"): {"in": 2e6, "out": 1e6}}):
            d = self.main.plugged(m, m.nodes["pc"], m.nodes["sw"])
        self.assertEqual(d["port"], "1/1/14")
        self.assertEqual([p["name"] for p in d["ports"]], ["1/1/2", "1/1/10", "1/1/14"])   # dans l'ordre des ports
        self.assertEqual({p["name"]: p["state"] for p in d["ports"]}, {"1/1/2": "up", "1/1/10": "free", "1/1/14": "here"})
        self.assertEqual([h["name"] for h in d["path"]], ["SW-ETAGE1", "Pare-feu", "Internet"])   # sans le réseau logique
        self.assertEqual((d["speed_mbps"], d["bps"]), (1000, 3000000))

    def test_not_on_a_switch(self):
        m = self.model()
        self.assertIsNone(self.main.plugged(m, m.nodes["vm"], m.nodes["pc"]))
        self.assertIsNone(self.main.plugged(m, m.nodes["gw"], None))


if __name__ == "__main__":
    unittest.main()
