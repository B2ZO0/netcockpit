"""Networks seen but that are not a building: set in the assistant, no longer flagged as undeclared."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "cockpit" / "app"))
os.environ.setdefault("COCKPIT_AUTH", "off")


class Assistant(unittest.TestCase):
    def run_assistant(self, answers, start=None):
        import configure
        with tempfile.TemporaryDirectory() as tmp:
            cfg, env = Path(tmp) / "cockpit.yml", Path(tmp) / ".env"
            if start is not None:
                cfg.write_text(yaml.safe_dump(start), encoding="utf-8")

            def reply(prompt=""):
                for key, value in answers.items():
                    if key in prompt:
                        return value
                return ""
            det = {"nets": ["192.0.2.0/24"], "gw": "192.0.2.1", "dns": ["192.0.2.10"]}
            with mock.patch.object(configure, "CONFIG", cfg), mock.patch.object(configure, "ENVF", env), \
                 mock.patch.object(configure, "detect", return_value=det), \
                 mock.patch.object(configure, "find_hypervisors", return_value={"vmware": [], "proxmox": []}), \
                 mock.patch("sys.stdin", SimpleNamespace(isatty=lambda: True)), \
                 mock.patch("builtins.input", side_effect=reply), mock.patch("builtins.print"), \
                 mock.patch.object(sys, "argv", ["configure.py", "--lang", "en"]):
                self.assertEqual(configure.main(), 0)
            return yaml.safe_load(cfg.read_text(encoding="utf-8"))

    def test_networks_to_ignore_are_saved(self):
        out = self.run_assistant({"Networks to ignore": "192.168.20.0/24, 10.100.18.0", "Save": "y"})
        self.assertEqual(out["ignore_networks"], ["192.168.20.0/24", "10.100.18.0/24"])

    def test_current_list_is_kept_with_enter(self):
        start = {"sites": [{"name": "Building 1", "subnets": ["192.0.2.0/24"]}], "ignore_networks": ["192.168.20.0/24"]}
        out = self.run_assistant({"Save": "y"}, start=start)
        self.assertEqual(out["ignore_networks"], ["192.168.20.0/24"])

    def test_no_key_when_nothing_is_ignored(self):
        self.assertNotIn("ignore_networks", self.run_assistant({"Save": "y"}))


class Undeclared(unittest.TestCase):
    def test_ignored_network_is_not_flagged(self):
        import main
        node = lambda ip: {"ip": ip, "site": "Autres réseaux", "role": "server"}   # noqa: E731
        mdl = SimpleNamespace(nodes={"a": node("192.168.20.2"), "b": node("10.100.18.71"), "c": node("172.16.5.9")})
        with mock.patch.dict(main.CFG, {"ignore_networks": ["192.168.20.0/24", "10.100.18.0/24"]}):
            self.assertEqual([u["subnet"] for u in main.undeclared(mdl)], ["172.16.5.0/24"])
        with mock.patch.dict(main.CFG, {"ignore_networks": []}):
            self.assertEqual(len(main.undeclared(mdl)), 3)

    def test_config_reads_and_checks_the_list(self):
        import config as C
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "cockpit.yml"
            p.write_text("ignore_networks: [192.168.20.0/24, 10.100.18.5, not-a-network]\n", encoding="utf-8")
            with mock.patch.object(C, "CONFIG_PATH", p):
                self.assertEqual(C.load()["ignore_networks"], ["192.168.20.0/24", "10.100.18.5/32"])


if __name__ == "__main__":
    unittest.main()


class PrivateNetworksOnly(unittest.TestCase):
    """NetCockpit watches your own internal network: a public range is not scanned unless explicitly allowed."""

    def load(self, text, allow=None):
        import config as C
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "cockpit.yml"
            p.write_text(text, encoding="utf-8")
            env = {"COCKPIT_ALLOW_PUBLIC_SCAN": allow} if allow else {}
            with mock.patch.object(C, "CONFIG_PATH", p), mock.patch.dict(os.environ, env, clear=False):
                if not allow:
                    os.environ.pop("COCKPIT_ALLOW_PUBLIC_SCAN", None)
                return C.all_subnets(C.load())

    def test_public_network_is_dropped(self):
        nets = self.load("sites: [{name: HQ, subnets: [192.168.1.0/24, 8.8.8.0/24, 10.0.0.0/16]}]\nscan: {subnets: [1.2.3.0/24]}\n")
        self.assertEqual(nets, ["192.168.1.0/24", "10.0.0.0/16"])

    def test_explicit_opt_in_keeps_it(self):
        nets = self.load("sites: [{name: HQ, subnets: [8.8.8.0/24]}]\n", allow="1")
        self.assertEqual(nets, ["8.8.8.0/24"])

    def test_assistant_warns(self):
        import configure
        s = configure.T["en"] if hasattr(configure, "T") else None
        with mock.patch("builtins.print") as pr:
            out, _ = configure.parse_nets("192.168.1.0, 8.8.8.0/24", s or configure.STR["en"])
        self.assertEqual(out, ["192.168.1.0/24", "8.8.8.0/24"])
        self.assertTrue(any("public network" in str(c) for c in pr.call_args_list))

    def test_public_addresses_still_watched_one_by_one(self):
        # the public IP of your own firewall or VPN: watched, pinged, on the Internet path; only network sweeps are private
        import config as C
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "cockpit.yml"
            p.write_text("watch: [{name: VPN, ip: 198.51.100.7, role: firewall, port: 443}]\n"
                         "internet_targets: [{name: ISP, ip: 203.0.113.1}]\nhttp_checks: [{name: Site, url: 'https://www.example.com'}]\n",
                         encoding="utf-8")
            with mock.patch.object(C, "CONFIG_PATH", p):
                cfg = C.load()
        self.assertEqual(cfg["watch"][0]["ip"], "198.51.100.7")
        self.assertEqual(cfg["internet_targets"][0]["ip"], "203.0.113.1")
        self.assertEqual(len(cfg["http_checks"]), 1)
