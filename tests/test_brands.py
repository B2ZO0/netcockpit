"""Marque et système d'un équipement, déduits du fabricant de la carte réseau et de SNMP."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "cockpit", "app"))
import brands as B  # noqa: E402


class Brands(unittest.TestCase):
    def test_snmp_description_wins(self):
        self.assertEqual(B.identify("Intel Corporate", "Cisco IOS Software, C2960X Software (C2960X-UNIVERSALK9-M)", None),
                         {"brand": "Cisco", "os": "IOS"})
        self.assertEqual(B.identify(None, "FortiGate-60F v7.2.5", None), {"brand": "Fortinet", "os": "FortiOS"})
        self.assertEqual(B.identify(None, "RouterOS RB4011iGS+", None), {"brand": "MikroTik", "os": "RouterOS"})
        self.assertEqual(B.label(B.identify(None, "ArubaOS-CX 10.10", None)), "Aruba · AOS-CX")

    def test_enterprise_number(self):
        self.assertEqual(B.identify(None, "", ".1.3.6.1.4.1.12356.101.1.3"), {"brand": "Fortinet"})
        self.assertEqual(B.identify(None, "", "1.3.6.1.4.1.41112.1.6"), {"brand": "Ubiquiti"})
        self.assertEqual(B.identify(None, "", ".1.3.6.1.4.1.8072.3.2.10"), {})   # Net-SNMP : pas une marque
        self.assertEqual(B.identify(None, "", "pas un oid"), {})

    def test_mac_vendor(self):
        self.assertEqual(B.identify("Hewlett Packard Enterprise", None, None), {"brand": "HPE Aruba"})
        self.assertEqual(B.identify("Synology Incorporated", None, None), {"brand": "Synology"})
        self.assertEqual(B.identify("Seiko Epson Corporation", None, None), {"brand": "Epson"})
        self.assertEqual(B.identify("Unknown maker", None, None), {})
        self.assertEqual(B.label({}), "")

    def test_nothing_known(self):
        self.assertEqual(B.identify(None, None, None), {})


if __name__ == "__main__":
    unittest.main()
