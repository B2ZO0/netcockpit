"""UPS, NAS and printers read over SNMP from the profile files: simulated answers, and the files themselves."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "cockpit" / "app"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import gear as G  # noqa: E402
import snmp as S  # noqa: E402

SYS = S.OID["sysObjectID"]
SYN, APC, UPS, PRT = ".1.3.6.1.4.1.6574", ".1.3.6.1.4.1.318.1.1.1", ".1.3.6.1.2.1.33.1", ".1.3.6.1.2.1.43"


def col(oid, *vals):
    return {f"{oid}.{i}": str(v) for i, v in enumerate(vals, 1)}


NAS = {f"{SYN}.1.1.0": "1", f"{SYN}.1.3.0": "1", f"{SYN}.1.4.1.0": "1", f"{SYN}.1.2.0": "41", **col(f"{SYN}.3.1.1.2", "Volume 1", "Volume 2"), **col(f"{SYN}.3.1.1.3", 1, 11),
       **col(f"{SYN}.3.1.1.4", 500e9, 50e9), **col(f"{SYN}.3.1.1.5", 1000e9, 1000e9), **col(f"{SYN}.2.1.1.2", "Disk 1", "Disk 2"), **col(f"{SYN}.2.1.1.5", 1, 5), **col(f"{SYN}.2.1.1.6", 36, 0)}
BATTERY = {f"{APC}.4.1.1.0": "3", f"{APC}.2.1.1.0": "2", f"{APC}.2.2.4.0": "2", f"{APC}.2.2.1.0": "22", f"{APC}.2.2.3.0": "0:0:04:30.00", f"{APC}.4.2.3.0": "41"}
STANDARD = {f"{UPS}.2.1.0": "2", f"{UPS}.4.1.0": "3", f"{UPS}.2.4.0": "100", f"{UPS}.2.3.0": "38", f"{UPS}.4.4.1.5.1": "20"}
PRINTER = {f"{PRT}.5.1.1.1.1": "2", f"{PRT}.10.2.1.4.1.1": "1200", **col(f"{PRT}.11.1.1.6.1", "4E 6F 69 72 20 C3 A9 70 75 69 73 C3 A9 ", "Cyan", "Waste box"), **col(f"{PRT}.11.1.1.9.1", 3, -3, -2),
           **col(f"{PRT}.11.1.1.8.1", 100, 100, -2)}


def network(**hosts):
    """walk() for {address: answers}; anything else is silent. A switch only answers the common OIDs."""
    asked = []

    def walk(ip, cred, oid, timeout=60, tool="snmpwalk", octets=False):
        asked.append((ip, cred, tool))
        rows = hosts.get(ip)
        if rows is None or cred != "ro":
            return {}
        rows = {SYS: ".1.3.6.1.4.1.8072", **rows}
        return {"": rows[oid]} if oid in rows else {k[len(oid) + 1:]: v for k, v in rows.items() if k.startswith(oid + ".")}
    walk.asked = asked
    return walk


class Profiles(unittest.TestCase):
    def test_every_file_is_valid(self):
        folder = Path(G.__file__).parent / "profiles"
        with self.assertNoLogs("cockpit.gear", "ERROR"):
            self.assertEqual(len(G.load(folder)), len(list(folder.glob("*.yml"))))

    def test_a_wrong_file_is_named_and_skipped(self):
        good = {"name": "X", "kind": "ups", "test": UPS + ".2.1.0"}
        G.check(good)
        for bad in ({}, dict(good, kind="toaster"), dict(good, test="1.3.6; rm"), dict(good, test=".1.3"), dict(good, values=[{"key": "nope", "oid": SYS}]), dict(good, values=[{"key": "load"}]),
                    dict(good, values=[{"key": "load", "oid": SYS, "unit": "<b>"}]), dict(good, values=[{"key": "power", "oid": SYS, "states": {1: "great"}}]), dict(good, tables=[{"key": "disks"}])):
            with self.assertRaises(ValueError, msg=str(bad)):
                G.check(bad)
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "a.yml").write_text("name: X\nkind: [")
            with self.assertLogs("cockpit.gear", "ERROR") as logs:
                self.assertEqual(G.load(tmp), [])
            self.assertIn("a.yml", logs.output[0])

    def test_numbers_as_snmpwalk_writes_them(self):
        self.assertEqual([G.number(x) for x in ("97", "97 %", "onLine(2)", '"12"', "-3", "4.5", "No Such Object", "", None)], [97, 97, 2, 12, -3, 4.5, None, None, None])
        self.assertEqual([G.ticks(x) for x in ("0:0:42:00.00", "1:2:00:00.00", "(252000) 0:42:00.00", "252000", "soon", None)], [42, 1560, 42, 42, None, None])


class Reading(unittest.TestCase):
    def poll(self, addresses, creds=("ro",), **hosts):
        w = network(**hosts)
        with mock.patch.object(S, "walk", w):
            g = G.Gear(lambda: creds, lambda: addresses)
            g.poll(1000)
        return g, w

    def one(self, rows):
        return self.poll(["a"], a=rows)[0].state["devices"][0]

    def test_nas(self):
        d = self.one(NAS)
        self.assertEqual((d["kind"], d["brand"], d["level"]), ("nas", "Synology", "bad"))
        self.assertEqual([(r["name"], r["level"], r["word"], r["pct"]) for r in d["tables"]["volumes"]], [("Volume 1", "ok", "", 50), ("Volume 2", "bad", "degraded", 95)])
        self.assertEqual([(p["key"], p["name"], p["word"]) for p in d["problems"]], [("volumes", "Volume 2", "degraded"), ("disks", "Disk 2", "crashed")])

    def test_ups_on_battery(self):
        d = self.one(BATTERY)
        self.assertEqual((d["brand"], {p["key"]: p["level"] for p in d["problems"]}), ("APC", {"power": "bad", "replace": "warn", "battery": "bad", "runtime": "bad"}))
        self.assertEqual({v["key"]: v.get("value") for v in d["values"] if "value" in v}, {"battery": 22, "runtime": 4.5, "load": 41})

    def test_standard_ups_is_fine(self):
        d = self.one(STANDARD)
        self.assertEqual((d["brand"], d["level"], d["problems"]), ("UPS", "ok", []))

    def test_printer(self):
        d = self.one(PRINTER)
        rows = d["tables"]["supplies"]
        self.assertEqual([(r["name"], r.get("pct")) for r in rows], [("Noir épuisé", 3), ("Cyan", None), ("Waste box", None)])       # -3: "some left", nothing to say
        self.assertEqual([p["name"] for p in d["problems"]], ["Noir épuisé"])

    def test_a_switch_is_left_to_the_switch_reader_and_a_silent_address_costs_one_question(self):
        g, w = self.poll(["sw", "dead"], sw={S.OID["sysName"]: "SW-1"})
        self.assertEqual((g.state["devices"], g.ours("sw")), ([], False))
        self.assertEqual(sum(1 for ip, *_ in w.asked if ip == "dead"), 1)
        w.asked.clear()
        with mock.patch.object(S, "walk", w):
            g.poll(1200)
        self.assertEqual([ip for ip, *_ in w.asked], ["dead"])                  # the switch is asked again the next day only

    def test_second_account_and_only_the_declared_addresses(self):
        g, w = self.poll(["a"], creds=("other", "ro"), a=STANDARD, b=NAS)
        self.assertEqual([d["ip"] for d in g.state["devices"]], ["a"])
        self.assertEqual({ip for ip, *_ in w.asked}, {"a"})

    def test_silent_for_a_while(self):
        g, _ = self.poll(["a"], a=STANDARD)
        with mock.patch.object(S, "walk", network()):
            g.poll(1000 + 600)
            self.assertEqual([d["stale"] for d in g.state["devices"]], [True])
            g.poll(1000 + 2 * G.KEEP)
        self.assertEqual(g.state["devices"], [])

    def test_changed_for_another_device(self):
        g, _ = self.poll(["a"], a=STANDARD)
        with mock.patch.object(S, "walk", network(a=NAS)):
            g.poll(1200)
        self.assertEqual(g.state["devices"][0]["kind"], "nas")


if __name__ == "__main__":
    unittest.main()
