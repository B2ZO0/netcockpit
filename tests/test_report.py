"""./setup.sh --report: brands, versions and counts, never an address, a name or free text from a device."""
import json
import re
import sys
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "cockpit" / "app"))
import auth  # noqa: E402
import model as M  # noqa: E402
import report as R  # noqa: E402

SECRETS = ["SW-SECRET", "Paris office", "192.0.2.2", "esx-secret", "SRV-HR", "Secret LAN", "10.10.0.0/24", "HQ", "00:00:5e:00:53:01"]


class Report(unittest.TestCase):
    def data(self):
        m = M.Model({"sites": [], "scan": {}, "names": {}, "overrides": {}, "subnet_names": {}})
        m.node("net:1", name="Secret LAN", role="subnet", subnet="10.10.0.0/24", site="HQ")
        m.node("sw", name="SW-SECRET", role="switch", ip="192.0.2.2", mac="00:00:5e:00:53:01", site="HQ")
        m.node("sw2", name="SW-SECRET-2", role="network", ip="192.0.2.3", vendor="Cisco Systems (Paris office)")
        m.node("srv", name="SRV-HR", role="server", agent="SRV-HR", agent_os="windows")
        m.node("odd", name="x", role="nas", vendor="SRV-HR home made")
        virt = {"up": True, "vms": [{}, {}], "hosts": [{"name": "esx-secret", "version": "VMware ESXi 8.0.3 build-24022510"},
                                                       {"name": "pve-secret", "version": "Proxmox VE 8.4.1"}, {"version": "esx-secret 192.0.2.2"}]}
        snmp = [{"ip": "192.0.2.2", "descr": "Cisco IOS Software, SW-SECRET, Paris office", "oid": ".1.3.6.1.4.1.9.1.1",
                 "ports": [{"macs": ["a", "b"], "neighbors": [{"name": "SW-SECRET-2"}]}, {"macs": [], "neighbors": []}]}]
        return R.collect(m, virt, snmp, {"zabbix": None, "snmp": True, "ai": None})

    def test_what_it_says(self):
        text = R.markdown(self.data(), [("Version", "v1.3.0")])
        self.assertIn("- Version: v1.3.0", text)
        self.assertIn("1 × ESXi 8.0.3", text)
        self.assertIn("1 × Proxmox VE 8.4.1", text)
        self.assertIn("1 × unknown version", text)
        self.assertIn("| switch | Cisco · IOS | 1 | 1 | 2 | 1 | 2 |", text)
        self.assertIn("| switch | Cisco | 1 | 0 | 0 | 0 | 0 |", text)
        self.assertIn("1 Windows", text)

    def test_what_it_never_says(self):
        text = json.dumps(self.data()) + R.markdown(self.data(), [])
        for s in SECRETS:
            self.assertNotIn(s, text)
        self.assertIsNone(re.search(r"\d+\.\d+\.\d+\.\d+(?!\.)", text))

    def test_read_with_the_machine_key_or_a_session_only(self):
        self.assertIn("/api/report", auth.MACHINE_PATHS)
        self.assertFalse(auth.is_public("/api/report"))

    def test_issue_form(self):
        form = yaml.safe_load((ROOT / ".github" / "ISSUE_TEMPLATE" / "works.yml").read_text(encoding="utf-8"))
        self.assertEqual([b["id"] for b in form["body"] if b["type"] != "markdown"], ["what", "result", "report", "notes"])
        self.assertIn("template=works.yml", (ROOT / "setup.sh").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
