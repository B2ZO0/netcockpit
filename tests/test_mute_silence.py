"""Mute also stops the notifications: one Alertmanager silence per muted alert, ended with it. And the building filter."""
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

APP = Path(__file__).resolve().parent.parent / "cockpit" / "app"
sys.path.insert(0, str(APP))
import acks  # noqa: E402
import config as C  # noqa: E402
import model as M  # noqa: E402
import sources as SRC  # noqa: E402


class FakeAlertmanager(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _json(self, obj, code=200):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        self._json([{"labels": {"alertname": "A"}, "status": {"silencedBy": []}}, {"labels": {"alertname": "B"}, "status": {"silencedBy": ["mine-0001"]}},
                    {"labels": {"alertname": "C"}, "status": {"silencedBy": ["someone-else"]}}, {"labels": {"alertname": "D"}, "status": {"silencedBy": ["mine-0001", "someone-else"]}}])

    def do_POST(self):
        self.server.posted.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
        self._json({"silenceID": self.server.answer})

    def do_DELETE(self):
        self.server.deleted.append(self.path)
        self._json({})


class Silences(unittest.TestCase):
    def setUp(self):
        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), FakeAlertmanager)
        self.srv.posted, self.srv.deleted, self.srv.answer = [], [], "11112222-3333-4444"
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        p = mock.patch.object(C, "ALERTMANAGER_URL", f"http://127.0.0.1:{self.srv.server_port}")
        p.start()
        self.addCleanup(p.stop)
        self.addCleanup(self.srv.server_close)
        self.addCleanup(self.srv.shutdown)

    def test_every_label_is_matched_exactly(self):
        sid = SRC.silence({"alertname": "X", "name": "SRV.*", "severity": "warning", "empty": ""}, 1_900_000_000, "Léa")
        self.assertEqual(sid, "11112222-3333-4444")
        body = self.srv.posted[0]
        self.assertEqual({m["name"]: m["value"] for m in body["matchers"]}, {"alertname": "X", "name": "SRV.*", "severity": "warning"})
        self.assertTrue(all(m["isEqual"] and not m["isRegex"] for m in body["matchers"]))
        self.assertEqual((body["endsAt"], body["createdBy"]), ("2030-03-17T17:46:40Z", "Léa"))

    def test_never_a_silence_for_everything(self):
        self.assertIsNone(SRC.silence({}, None, "Léa"))
        self.assertIsNone(SRC.silence({"severity": "warning"}, None, "Léa"))
        self.assertEqual(self.srv.posted, [])

    def test_an_odd_identifier_is_refused(self):
        self.srv.answer = "../../x"
        self.assertIsNone(SRC.silence({"alertname": "X"}, None, "Léa"))
        self.assertFalse(SRC.unsilence("../../x"))
        self.assertEqual(self.srv.deleted, [])

    def test_muted_alerts_stay_listed_others_silences_do_not(self):
        names = lambda own: [a["labels"]["alertname"] for a in SRC.alertmanager_alerts(own)]
        self.assertEqual(names({"mine-0001"}), ["A", "B"])

    def test_alertmanager_gone(self):
        with mock.patch.object(C, "ALERTMANAGER_URL", "http://127.0.0.1:9"):
            self.assertIsNone(SRC.silence({"alertname": "X"}, None, "Léa"))
            self.assertFalse(SRC.unsilence("11112222-3333"))


class Mutes(unittest.TestCase):
    def test_the_silence_is_remembered_with_the_mute(self):
        with tempfile.TemporaryDirectory() as tmp:
            m = acks.Mutes(Path(tmp) / "m.json")
            m.mute("fp", "Léa", 3600, "warning", now=1000)
            self.assertEqual(m.silences(), set())
            m.link("fp", "11112222-3333")
            again = acks.Mutes(Path(tmp) / "m.json")
            self.assertEqual(again.silences(), {"11112222-3333"})
            self.assertTrue(again.split([{"id": "fp", "severity": "warning"}], now=1010)[1][0]["muted"]["quiet"])
            again.split([], now=9999)            # over: the silence ended at the same time
            self.assertEqual(again.silences(), set())


# The mute action of the cockpit itself, Alertmanager replaced by a list
ACTION = """
import json, main
calls = []
main.SRC.silence = lambda lab, until, by: calls.append(["silence", lab, until is None, by]) or "sid-%08d" % len(calls)
main.SRC.unsilence = lambda sid: calls.append(["end", sid]) or True
prom = {"id": "fp", "source": "Prometheus", "severity": "warning", "name": "X", "labels": {"alertname": "X", "node": "n", "severity": "warning", "__name__": "ALERTS", "alertstate": "firing"}}
zbx = {"id": "zbx:1", "source": "Zabbix", "severity": "critical", "name": "Disk full", "labels": {"host": "SRV"}}
for a in (prom, zbx):
    main.MUTES.mute(a["id"], "Lea", None, a["severity"])
    main.quiet_mute(a)
old = main.MUTES.silence_of("fp")
main.MUTES.mute("fp", "Lea", 3600, "warning")
main.quiet_mute(prom, old)
main.C.LIGHT = True
print(json.dumps({"calls": calls, "light": main.quiet_mute(prom), "ids": sorted(main.MUTES.silences())}))
"""


class Action(unittest.TestCase):
    def test_prometheus_and_zabbix_alerts(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = dict(os.environ, COCKPIT_CONFIG=f"{tmp}/none.yml", COCKPIT_DATA_DIR=tmp, COCKPIT_TARGETS_DIR=tmp, PYTHONPATH=str(APP))
            p = subprocess.run([sys.executable, "-c", ACTION], capture_output=True, text=True, env=env, timeout=60)
        self.assertEqual(p.returncode, 0, p.stderr)
        d = json.loads(p.stdout)
        self.assertEqual(d["calls"], [
            ["silence", {"alertname": "X", "node": "n", "severity": "warning"}, True, "Lea"],
            ["silence", {"alertname": "ZabbixProbleme", "host": "SRV", "problem": "Disk full", "severity": "critical"}, True, "Lea"],
            ["silence", {"alertname": "X", "node": "n", "severity": "warning"}, False, "Lea"],
            ["end", "sid-00000001"]])                        # muted again for another time: one silence left, not two
        self.assertIsNone(d["light"])
        self.assertEqual(d["ids"], ["sid-00000002", "sid-00000003"])


class BuildingFilter(unittest.TestCase):
    def setUp(self):
        self.m = M.Model({"sites": [], "scan": {}, "names": {}, "overrides": {}, "subnet_names": {}})
        host = lambda n: {"name": n, "state": "connected"}
        vm = lambda n, h: {"name": n, "host": h, "power": "poweredOn", "ips": []}
        self.vc = {"up": True, "hosts": [host("esx-a"), host("esx-b")], "vms": [vm("vm-a", "esx-a"), vm("vm-b", "esx-b"), vm("vm-a-on-b", "esx-b")],
                   "datastores": [{"name": "ds-a", "used_pct": 50, "hosts": ["esx-a"]}, {"name": "ds-b", "used_pct": 60, "hosts": ["esx-b"]},
                                  {"name": "ds-both", "used_pct": 70, "hosts": ["esx-a", "esx-b"]}],
                   "alarms": [{"entity": "esx-b", "alarm": "Memory"}, {"entity": "vm-a", "alarm": "CPU"}]}
        place = {"esx-a": "A", "esx-b": "B", "vm-a": "A", "vm-b": "B", "vm-a-on-b": "A"}
        for h in self.vc["hosts"]:
            self.m.node("esx:" + h["name"], name=h["name"], role="esxi", site=place[h["name"]], esxi=h)
        for v in self.vc["vms"]:
            self.m.node("vm:" + v["name"], name=v["name"], role="vm", site=place[v["name"]], vm=v)
        for i, s in (("sw:a", "A"), ("sw:b", "B")):
            self.m.node(i, name=i, role="switch", site=s)
            self.m.switch_ports[i] = {}
        for n in self.m.nodes.values():
            n.setdefault("status", "up")
            n["status"], n["role_label"] = "up", n["role"]

    def look(self, site):
        d = M.vmware_view(self.m, self.vc, site)
        return ({h["name"]: [v["name"] for v in h["vms"]] for h in d["hosts"]}, [x["name"] for x in d["datastores"]], [a["entity"] for a in d["alarms"]])

    def test_virtualization(self):
        self.assertEqual(self.look("B"), ({"esx-b": ["vm-a-on-b", "vm-b"]}, ["ds-both", "ds-b"], ["esx-b"]))
        hosts, stores, alarms = self.look("A")
        self.assertEqual(hosts, {"esx-a": ["vm-a"], "esx-b": ["vm-a-on-b"]})      # its VM hosted in the other building shows too, alone
        self.assertIn("vm-a", alarms)
        self.assertEqual(self.look("C"), ({}, [], []))
        everything = M.vmware_view(self.m, self.vc)
        self.assertEqual((len(everything["hosts"]), len(everything["datastores"]), len(everything["alarms"])), (2, 3, 2))
        self.assertNotIn("_key", json.dumps(everything))

    def test_switches(self):
        self.assertEqual([s["id"] for s in M.switches_view(self.m, {}, "A")["switches"]], ["sw:a"])
        self.assertEqual(len(M.switches_view(self.m, {})["switches"]), 2)


if __name__ == "__main__":
    unittest.main()
