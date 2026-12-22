"""« To improve »: only what is sure, nothing guessed."""
import os
import sys
import time
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "cockpit" / "app"))
os.environ.setdefault("COCKPIT_SCAN", "0")
import advice as A  # noqa: E402
import config as C  # noqa: E402
import model as M  # noqa: E402

NOW = time.mktime(date(2026, 12, 22).timetuple()) + 43200


class Advice(unittest.TestCase):
    def run_(self, nodes, ports=None, site=None, community="", **kw):
        m = M.Model(C.load())
        for i, (role, extra) in enumerate(nodes):
            m.node(f"n{i}", ip=f"192.0.2.{i + 1}", name=f"N{i}", role=role, site=extra.pop("site", "A"))
            m.nodes[f"n{i}"].update({"status": "up", **extra})
        cfg = {"snmp": {"community": community}}
        return {i["id"]: i for i in A.build(m, cfg, {f"192.0.2.{k + 1}": v for k, v in (ports or {}).items()}, site=site, now=NOW, **kw)}

    def test_end_of_support(self):
        for text, want in (("Microsoft Windows Server 2012 R2 Standard", "Windows Server 2012"), ("Windows Server 2016 Standard", "Windows Server 2016"), ("Windows 10 Pro", "Windows 10"),
                           ("VMware ESXi 7.0.3 build-1", "ESXi 7.0"), ("Debian GNU/Linux 10 (buster)", "Debian 10"), ("Ubuntu 20.04.6 LTS", "Ubuntu 20.04"), ("CentOS Linux 7 (Core)", "CentOS 7"),
                           ("Proxmox VE 7.4-3", "Proxmox VE 7")):
            self.assertEqual((A.end_of(text) or [None])[0], want, text)
        # a family, a paid edition, something still supported far ahead, or nothing at all
        for text in ("Microsoft Windows Server 2016 or later (64-bit)", "Windows 10 / Server 2016-2019", "Windows 10 Enterprise LTSC 2021", "Debian GNU/Linux 12", "Ubuntu 24.04", "Windows 11 Pro", "", None):
            self.assertIsNone(A.end_of(text), text)

    def test_ended_ending_and_not_yet(self):
        got = self.run_([("server", {"os": "Windows Server 2012 R2"}), ("server", {"os": "Windows Server 2016"}), ("server", {"os": "Windows Server 2019"}), ("server", {"os": "Windows Server 2008", "status": "off"})])
        self.assertEqual({k: (v["level"], v["days"]) for k, v in got.items()}, {"ended:Windows Server 2012": ("warn", -1169), "ending:Windows Server 2016": ("info", 21)})

    def test_ports(self):
        got = self.run_([("switch", {}), ("switch", {}), ("windows", {}), ("switch", {"status": "absent"})], {0: [23, 80], 1: [80, 443], 2: [80], 3: [23]})
        self.assertEqual({k: [d["id"] for d in v["devices"]] for k, v in got.items()}, {"telnet": ["n0"], "http": ["n0"]})

    def test_settings(self):
        self.assertEqual(set(self.run_([], community="public", password=False)), {"community", "password"})
        self.assertEqual(self.run_([], community="public", password=False, site="A"), {})
        self.assertEqual(self.run_([], community="k3y"), {})

    def test_virtual_machines_in_no_backup_and_building(self):
        vm = {"vm": {"platform": "proxmox", "vmid": 104}}
        got = self.run_([("vm", dict(vm)), ("vm", {})], backups=[{"unprotected": [{"id": "104", "name": "x"}, {"id": "999", "name": "gone"}]}])
        self.assertEqual([d["id"] for d in got["nobackup"]["devices"]], ["n0"])
        self.assertEqual(self.run_([("switch", {"site": "B"})], {0: [23]}, site="A"), {})


if __name__ == "__main__":
    unittest.main()
