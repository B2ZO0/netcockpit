"""Common switches: maker, model, ports, MAC table and neighbours, each family with its own way of answering (tests/switch_answers.py)."""
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "cockpit" / "app"))
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))
import brands  # noqa: E402
import render_config  # noqa: E402
import snmp as S  # noqa: E402
import switch_answers as A  # noqa: E402


def check(case, name, d):
    """What must be read from a family, whatever the protocol version."""
    f = A.FAMILIES[name]
    case.assertIsNotNone(d, name)
    case.assertEqual(d["name"], "SW-TEST")
    case.assertEqual(brands.label(brands.identify(None, d["descr"], d["oid"])), f["label"], name)
    case.assertEqual(d["model"], f["model"], name)
    ports = {p["name"]: p for p in d["ports"]}
    case.assertEqual(len(ports), f["ports"] + f.get("extra", 0), f"{name}: {sorted(ports)}")
    case.assertEqual(ports[f["first"]]["macs"], [A.PC1], name)
    case.assertEqual(ports[f["second"]]["macs"], [A.PC2], name)
    case.assertTrue(ports[f["first"]]["up"])
    up = ports[f["uplink"]]
    case.assertIn(A.CORE, up["macs"])
    case.assertEqual(len(up["macs"]), 11, name)
    case.assertEqual([(n["name"], n["chassis_mac"], n["port"]) for n in up["neighbors"]], [("SW-CORE", A.CORE, "Gi1/0/48")], name)
    case.assertEqual(up["alias"], "uplink to core")
    if name in A.WITH_VLANS:
        case.assertEqual(d["vlans"], {1: "default", 10: "SERVERS", 20: "OFFICE"}, name)
        case.assertEqual([(ports[f[k]]["vlan"], ports[f[k]]["tagged"]) for k in ("first", "second", "uplink")], [(10, []), (20, []), (1, [10, 20])], name)
    if name == "cisco-ios":
        case.assertEqual((d["routing"], [(n["net"], n["vlan"]) for n in d["nets"]]), (True, [("192.0.2.0/24", 10)]))
    if f["cdp"]:
        ap = ports[f["second"]]["neighbors"]
        case.assertEqual([(n["proto"], n["name"], n["ip"]) for n in ap], [("CDP", "AP-CDP.example.local", "10.33.34.35")], name)


class Families(unittest.TestCase):
    def test_v2c(self):
        with mock.patch.object(S, "walk", A.walker()):
            for name in A.FAMILIES:
                with self.subTest(name):
                    check(self, name, S.poll_device("192.0.2.2", name))

    def test_v3(self):
        with mock.patch.object(S, "walk", A.walker()):
            for name in A.FAMILIES:
                with self.subTest(name):
                    d = S.poll_device("192.0.2.2", S.V3(name))
                    check(self, name, d)
                    self.assertEqual(d["version"], 3)

    def test_vlan_by_vlan_only_for_cisco(self):
        asked = []
        with mock.patch.object(S, "walk", A.walker(asked)):
            S.poll_device("192.0.2.2", "cisco-ios")
            self.assertEqual({ctx for _, ctx, _ in asked}, {"", "10", "20"})      # not VLAN 1 twice, not 1002
            asked.clear()
            S.poll_device("192.0.2.2", "mikrotik")
            self.assertEqual({ctx for _, ctx, _ in asked}, {""})

    def test_arp_with_a_printable_mac(self):
        with mock.patch.object(S, "walk", A.walker()):
            self.assertEqual(S.poll_device("192.0.2.2", "mikrotik")["arp"], {"192.0.2.50": A.CORE})


class Accounts(unittest.TestCase):
    def v3(self, **kw):
        env = {f"SNMP_V3_{k}": v for k, v in kw.items()}
        return S.v3_account(lambda k, d=None: env.get(k, d))

    def test_settings(self):
        self.assertIsNone(self.v3())
        full = self.v3(USER="ro", AUTH_PROTOCOL="sha-256", AUTH_PASSWORD="authpass1", PRIV_PROTOCOL="aes256", PRIV_PASSWORD="privpass1")
        self.assertEqual((full.auth, full.priv, full.level()), ("SHA-256", "AES-256", "authPriv"))
        self.assertEqual(self.v3(USER="ro", AUTH_PASSWORD="authpass1").level(), "authNoPriv")
        self.assertEqual(self.v3(USER="ro").level(), "noAuthNoPriv")

    def test_unusable_settings_are_said_without_the_password(self):
        for kw in ({"AUTH_PASSWORD": "short"}, {"AUTH_PROTOCOL": "ROT13", "AUTH_PASSWORD": "authpass1"}, {"PRIV_PASSWORD": "privpass1"},
                   {"AUTH_PASSWORD": "authpass1", "PRIV_PASSWORD": "privpass1", "PRIV_PROTOCOL": "x"}):
            with self.assertLogs("cockpit.snmp", "ERROR") as logs:
                self.assertIsNone(self.v3(USER="ro", **kw))
            self.assertFalse([v for v in kw.values() if v in logs.output[0] and v != "x"])

    def test_conf_file(self):
        text = S.conf_text(S.V3("ro", "SHA-256", 'p"ass\\word', "AES-256", "privpass1", "vlan-10"))
        self.assertEqual(text.splitlines(), ["defVersion 3", 'defSecurityName "ro"', "defSecurityLevel authPriv", "defAuthType SHA-256",
                                             'defAuthPassphrase "p\\"ass\\\\word"', "defPrivType AES-256", 'defPrivPassphrase "privpass1"', 'defContext "vlan-10"'])
        self.assertIsNone(S.conf_text(S.V3("ro", "SHA", "pass\nlogOption f /x")))

    def test_v3_first_then_the_community(self):
        acc = S.V3("ro")
        self.assertEqual(S.accounts({"snmp": {"v3": acc, "community": "c"}}), [acc, "c"])
        self.assertEqual(S.accounts({"snmp": {"v3": None, "community": "c"}}), ["c"])
        self.assertEqual(S.accounts({"snmp": {"community": ""}}), [])

    def test_snmp_exporter_gets_the_same_account(self):
        env = {"SNMP_V3_USER": "ro", "SNMP_V3_AUTH_PROTOCOL": "SHA-256", "SNMP_V3_AUTH_PASSWORD": "authpass1", "SNMP_V3_PRIV_PROTOCOL": "AES", "SNMP_V3_PRIV_PASSWORD": "privpass1"}
        self.assertEqual(render_config.snmp_v3(env), {"v3": {"version": 3, "username": "ro", "security_level": "authPriv", "auth_protocol": "SHA256",
                                                             "password": "authpass1", "priv_protocol": "AES", "priv_password": "privpass1"}})
        self.assertEqual(render_config.snmp_v3({}), {})
        self.assertEqual(render_config.snmp_v3(dict(env, SNMP_V3_AUTH_PASSWORD="short")), {})


if __name__ == "__main__":
    unittest.main()
