"""The journal: what changed on the network, and nothing that did not really happen."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "cockpit" / "app"))
import history as H  # noqa: E402

T0 = 1_800_000_000
MIN, DAY = 60, 86400


def node(nid, name, ip=None, mac=None, status="up", sw=None, port=None, **kw):
    return dict({"id": nid, "name": name, "ip": ip, "mac": mac, "status": status, "role": "windows", "site": "A", "parent": sw, "link": port,
                 "link_kind": "switch" if sw else "lan"}, **kw)


SW1, SW2 = node("s1", "SW-1", "192.0.2.2", "00:00:5e:00:53:01", role="switch"), node("s2", "SW-2", "192.0.2.3", "00:00:5e:00:53:02", role="switch")


def pc(**kw):
    return node(kw.pop("nid", "ip:192.0.2.10"), "PC-1", **dict({"ip": "192.0.2.10", "mac": "00:00:5e:00:53:10", "sw": "s1", "port": "1"}, **kw))


class Journal(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "history.json"
        self.h = H.History(self.path)
        self.now = T0

    def see(self, *nodes, minutes=1, times=1):
        for _ in range(times):
            self.h.observe({n["id"]: n for n in (SW1, SW2, *nodes)}, self.now)
            self.now += minutes * MIN

    def kinds(self):
        return [e["kind"] for e in self.h.events]

    def learned(self, *nodes):
        self.see(*nodes, times=2, minutes=70)

    def test_the_first_day_is_not_a_list_of_new_devices(self):
        self.see(pc(), times=3)
        self.see(pc(), node("ip:192.0.2.11", "PC-2", "192.0.2.11", "00:00:5e:00:53:11"), times=3)      # a source that answers late
        self.assertEqual(self.kinds(), [])

    def test_a_new_device_then_many_at_once(self):
        self.learned(pc())
        new = node("ip:192.0.2.11", "PC-2", "192.0.2.11", "00:00:5e:00:53:11")
        self.see(pc(), new, times=3)
        self.assertEqual([(e["kind"], e["name"]) for e in self.h.events], [("new", "PC-2")])
        self.see(pc(), new, *[node(f"vm:{i}", f"VM-{i}", vm={"moid": f"vm-{i}"}) for i in range(40)])
        self.assertEqual((self.kinds()[-1], self.h.events[-1]["count"]), ("many", 40))
        self.see(pc(), new, node("ip:192.0.2.90", "", "192.0.2.90", "da:00:5e:00:53:11"))              # a phone with a made-up address
        self.assertEqual(self.kinds(), ["new", "many"])

    def test_outage_and_return_with_its_length(self):
        self.learned(pc())
        start = self.now
        self.see(pc(status="down"), times=5)
        self.see(pc(), times=2)
        self.assertEqual([(e["kind"], e["t"]) for e in self.h.events], [("down", start), ("up", start + 5 * MIN)])
        self.assertEqual(self.h.events[-1]["lasted"], 300)

    def test_one_lost_ping_is_not_an_outage(self):
        self.learned(pc())
        for _ in range(5):
            self.see(pc(status="down"))
            self.see(pc())
        self.assertEqual(self.kinds(), [])

    def test_a_pc_turned_off_in_the_evening_is_not_news(self):
        self.learned(pc())
        self.see(pc(status="absent"), times=30, minutes=30)
        self.see(pc(), times=3)
        self.assertEqual(self.kinds(), [])

    def test_moved_to_another_port(self):
        self.learned(pc())
        self.see(pc(sw="s2", port="7"), times=8)
        self.assertEqual([(e["kind"], e["was"], e["now"]) for e in self.h.events], [("port", ["SW-1", "1"], ["SW-2", "7"])])

    def test_a_scan_that_misses_the_switch_is_not_a_move(self):
        self.learned(pc())
        self.see(pc(sw=None, port=None), times=8)
        self.see(pc(sw="s2", port="7"), times=2)               # two minutes only
        self.see(pc(), times=8)
        self.assertEqual(self.kinds(), [])

    def test_a_renamed_switch_is_not_a_move(self):
        self.learned(pc())
        SW1["name"] = "SW-RENAMED"
        self.addCleanup(SW1.update, name="SW-1")
        self.see(pc(), times=10)
        self.assertEqual(self.kinds(), [])

    def test_new_address_same_card(self):
        self.learned(pc())
        self.see(pc(nid="ip:192.0.2.55", ip="192.0.2.55"), times=8)
        self.assertEqual([(e["kind"], e["was"], e["now"], e["node"]) for e in self.h.events], [("ip", "192.0.2.10", "192.0.2.55", "ip:192.0.2.55")])
        self.assertEqual(len(self.h.of("ip:192.0.2.55")["events"]), 1)

    def test_an_address_taken_by_another_card_is_another_device(self):
        self.learned(pc())
        self.see(node("ip:192.0.2.10", "OTHER", "192.0.2.10", "00:00:5e:00:53:77"), times=3)
        self.assertEqual([(e["kind"], e["name"]) for e in self.h.events], [("new", "OTHER")])

    def test_virtual_machine_off_and_on(self):
        vm = lambda **kw: node("vm:SRV", "SRV", vm={"moid": "vm-1"}, role="vm", **kw)
        self.learned(vm(ip="192.0.2.20"))
        self.see(vm(status="off"), times=5)                    # no address any more: still the same machine
        self.see(vm(ip="192.0.2.20"), times=5)
        self.assertEqual(self.kinds(), ["off", "on"])

    def test_gone_after_a_week_then_back(self):
        self.learned(pc())
        self.see(pc(status="absent"), times=10, minutes=1440)
        self.see(pc(), times=2)
        self.assertEqual(self.kinds(), ["gone", "back"])

    def test_a_neighbour_never_seen_alive_is_never_gone(self):
        ghost = node("sw:x", "SW-X", status="unknown", role="switch")
        self.learned(pc(), ghost)
        self.see(pc(), times=10, minutes=1440)
        self.assertEqual(self.kinds(), [])

    def test_unreachable_behind_a_fallen_switch_is_not_an_outage(self):
        self.learned(pc())
        self.see(pc(status="absent", behind={"id": "s1", "name": "SW-1"}), times=5)
        self.see(pc(), times=2)
        self.assertEqual(self.kinds(), [])

    def test_kept_across_a_restart_and_a_broken_file(self):
        self.learned(pc())
        self.see(pc(status="down"), times=5)
        self.h = H.History(self.path)
        self.see(pc(), times=2)
        self.assertEqual(self.kinds(), ["down", "up"])
        self.path.write_text('{"known": 3')
        self.assertEqual(H.History(self.path).events, [])
        self.path.write_text(json.dumps({"known": {}, "events": [1, {"t": "x", "kind": "new"}, {"t": 5, "kind": "<b>"}], "since": 1}))
        self.assertEqual(H.History(self.path).events, [])

    def test_views(self):
        self.learned(pc())
        self.see(pc(status="down"), times=5)
        self.assertEqual(self.h.view("A", now=self.now)["total"], 1)
        self.assertEqual(self.h.view("B", now=self.now)["total"], 0)
        self.assertEqual(self.h.view(days=1, now=self.now + 3 * DAY)["total"], 0)
        self.assertIsNone(self.h.of("nobody"))


if __name__ == "__main__":
    unittest.main()
