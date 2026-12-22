"""A switch falls: what is behind it is unreachable, not down. One cause, one alert."""
import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "cockpit" / "app"))
os.environ.setdefault("COCKPIT_SCAN", "0")
import config as C  # noqa: E402
import model as M  # noqa: E402

CORE, FLOOR, SRV, CAM, ELSE = "ip:192.0.2.1", "ip:192.0.2.2", "ip:192.0.2.10", "ip:192.0.2.11", "ip:192.0.2.12"


def network(**critical):
    m = M.Model(C.load())
    for nid, role in ((CORE, "switch"), (FLOOR, "switch"), (SRV, "server"), (CAM, "camera"), (ELSE, "server")):
        m.node(nid, ip=nid[3:], role=role, name=nid, alert=True, critical=critical.get(role, False), present=False)
    for nid, parent in ((FLOOR, CORE), (SRV, FLOOR), (CAM, FLOOR), (ELSE, CORE)):
        m.set_parent(nid, parent, label="1", kind="switch")
    return m


def live(m, down, alerts=()):
    ips = [n["ip"] for n in m.nodes.values() if n.get("ip")]
    out = {"icmp": {ip: 0 if f"ip:{ip}" in down else 1 for ip in ips}, "tcp": {}, "rtt": {}, "ever_up": {ip: 1 for ip in ips}, "agents_alive": [], "internet": 1,
           "alerts": [{"id": f"{k}{n}", "name": n, "severity": "warning", "summary": n, "keys": [k]} for k, n in alerts]}
    M.apply_live(m, out)
    return out


class Behind(unittest.TestCase):
    def test_one_cause_one_alert(self):
        m = network()
        out = live(m, {FLOOR, SRV, CAM}, [(FLOOR, "EquipementInjoignable"), (SRV, "EquipementInjoignable"), (SRV, "AgentMuet"), (SRV, "DisquePlein"), (CAM, "EquipementInjoignable")])
        self.assertEqual([m.nodes[x]["status"] for x in (CORE, FLOOR, SRV, CAM, ELSE)], ["up", "down", "absent", "absent", "up"])
        self.assertEqual([(a["node"], a["name"], a.get("cuts")) for a in out["alerts"]], [(FLOOR, "EquipementInjoignable", 2), (SRV, "DisquePlein", None)])
        self.assertEqual(M.public_node(m.nodes[SRV])["behind"], {"id": FLOOR, "name": FLOOR})
        self.assertEqual(M.stats(m)["down"], 1)

    def test_the_first_fallen_switch_is_the_cause(self):
        m = network()
        out = live(m, {CORE, FLOOR, SRV, CAM, ELSE}, [(x, "EquipementInjoignable") for x in (CORE, FLOOR, SRV, CAM, ELSE)])
        self.assertEqual([(a["node"], a["cuts"]) for a in out["alerts"]], [(CORE, 4)])
        self.assertEqual({m.nodes[x]["behind"]["id"] for x in (FLOOR, SRV, CAM, ELSE)}, {CORE})

    def test_nothing_is_hidden_behind_a_switch_that_works(self):
        m = network()
        out = live(m, {SRV}, [(SRV, "EquipementInjoignable")])
        self.assertEqual((m.nodes[SRV]["status"], len(out["alerts"])), ("down", 1))

    def test_what_still_answers_stays_up_and_a_critical_device_keeps_its_alert(self):
        m = network(server=True)
        out = live(m, {FLOOR, SRV}, [(SRV, "EquipementCritiqueInjoignable")])
        self.assertEqual((m.nodes[CAM]["status"], m.nodes[SRV]["status"], len(out["alerts"])), ("up", "down", 1))

    def test_label_of_the_probes(self):
        m = network()
        self.assertEqual([M.uplink_of(m, m.nodes[x]) for x in (CORE, FLOOR, SRV)], ["", CORE, FLOOR])


if __name__ == "__main__":
    unittest.main()
