"""The tools of the map (explore.js): the path between two devices, what fails with a device, the last days replayed.
Pure calculations on the map NetCockpit already has, checked here without a page."""
import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATIC = ROOT / "cockpit" / "static"

JS = """
const fs = require("fs"), vm = require("vm"), box = { console };
vm.createContext(box);
vm.runInContext(fs.readFileSync(process.argv[1], "utf8") + ";this.lib = Explore.lib;", box);
const calls = JSON.parse(fs.readFileSync(0, "utf8"));
const plain = (k, v) => (v && v.constructor.name === "Map" ? Object.fromEntries(v) : v);
console.log(JSON.stringify(calls.map(([f, ...a]) => box.lib[f](...a)), plain));
"""


def n(id_, role, parent=None, net=None, link=None, kind=None, category="other", status="up", **kw):
    return dict(id=id_, name=id_.upper(), role=role, parent=parent, subnet=net, link=link, link_kind=kind or ("switch" if link else "lan"),
                link_bps=None, category=category, status=status, ip=None, **kw)


A, B = "10.0.10.0/24", "10.0.20.0/24"
NODES = [
    n("internet", "internet"), n("isp", "isp", "internet", kind="route"), n("fw", "firewall", "isp", A, kind="route", category="network"),
    n("site", "site", "fw", kind="site", status="net"), n("lan", "subnet", "site", A, status="net"),
    n("core", "switch", "lan", A, category="network"), n("sw1", "switch", "core", A, "1/24", category="network"), n("sw2", "switch", "core", A, "1/22", category="network"),
    n("pc1", "windows", "sw1", A, "3", category="workstations"), n("pc2", "windows", "sw1", A, "4", category="workstations"),
    n("pc3", "windows", "sw2", B, "7", category="workstations"), n("off", "windows", "sw2", B, "8", category="workstations", status="absent"),
    n("esx", "esxi", "core", A, "1/1", category="servers"), n("dc1", "vm", "esx", A, kind="vm", category="servers"), n("app", "vm", "esx", A, kind="vm", category="servers"),
    n("dc2", "dc", "sw2", A, "9", category="servers"), n("lost", "windows", "lan", A, category="workstations"),
]
ROUTERS = [{"id": "core", "nets": [{"net": A, "vlan": 10}, {"net": B, "vlan": 20}]}]


def change(**status):
    return [dict(x, status=status.get(x["id"], x["status"])) for x in NODES]


@unittest.skipUnless(shutil.which("node"), "node")
class Explore(unittest.TestCase):
    def run_js(self, *calls):
        out = subprocess.run(["node", "-e", JS, str(STATIC / "explore.js")], input=json.dumps(calls), capture_output=True, text=True, timeout=30)
        self.assertEqual(out.returncode, 0, out.stderr)
        return json.loads(out.stdout)

    # ------------------------------------------------------------ path
    def test_path_on_one_switch_does_not_go_further(self):
        p = self.run_js(["path", NODES, ROUTERS, "pc1", "pc2"])[0]
        self.assertEqual([h["id"] for h in p["hops"]], ["pc1", "sw1", "pc2"])
        self.assertEqual([h["link"]["port"] for h in p["hops"][:-1]], ["3", "4"])
        self.assertIsNone(p["routed"])
        self.assertIsNone(p["broken"])

    def test_path_between_two_vlans_goes_through_their_router(self):
        same_switch = NODES + [n("pc4", "windows", "sw2", A, "10", category="workstations")]
        a, b = self.run_js(["path", NODES, ROUTERS, "pc1", "pc3"], ["path", same_switch, ROUTERS, "pc4", "pc3"])
        self.assertEqual([h["id"] for h in a["hops"]], ["pc1", "sw1", "core", "sw2", "pc3"])
        self.assertEqual([r["id"] for r in a["routed"]], ["core"])
        self.assertEqual([h["id"] for h in b["hops"]], ["pc4", "sw2", "core", "sw2", "pc3"], "two networks on one switch still climb to the router")

    def test_path_without_vlan_reading_uses_the_firewall_and_says_what_is_assumed(self):
        p = self.run_js(["path", NODES, [], "pc1", "pc3"])[0]
        self.assertIn("fw", [h["id"] for h in p["hops"]])
        self.assertFalse(p["sure"], "the link between the core switch and the firewall was not seen")
        self.assertNotIn("lan", [h["id"] for h in p["hops"]], "a network or a site is not a device")

    def test_path_stops_at_the_first_device_that_does_not_answer(self):
        p = self.run_js(["path", change(sw2="down"), ROUTERS, "pc1", "pc3"])[0]
        self.assertEqual(p["broken"]["id"], "sw2")
        self.assertIsNone(self.run_js(["path", change(sw2="critical"), ROUTERS, "pc1", "pc3"])[0]["broken"], "an alert is not an outage")

    def test_path_to_internet_and_nonsense(self):
        a, b, c = self.run_js(["path", NODES, ROUTERS, "app", "internet"], ["path", NODES, ROUTERS, "pc1", "pc1"], ["path", NODES, ROUTERS, "pc1", "nobody"])
        self.assertEqual([h["id"] for h in a["hops"]], ["app", "esx", "core", "fw", "isp", "internet"])
        self.assertIsNone(b)
        self.assertIsNone(c)

    # ------------------------------------------------------------ what if it fails
    def test_impact_counts_what_answers_now_and_nothing_else(self):
        r = self.run_js(["impact", NODES, [], ROUTERS, "sw2"])[0]
        self.assertEqual(set(r["lost"]), {"pc3", "dc2"}, "a device already absent is not cut off")
        self.assertEqual(r["dcLeft"], ["dc1"])
        self.assertFalse(r["dcAll"])

    def test_impact_of_the_core_switch(self):
        r = self.run_js(["impact", NODES, [], ROUTERS, "core"])[0]
        self.assertEqual(set(r["lost"]), {"sw1", "sw2", "pc1", "pc2", "pc3", "esx", "dc1", "app", "dc2"})
        self.assertNotIn("lost", r["lost"], "a device whose port is unknown is not counted")
        self.assertTrue(r["dcAll"])
        self.assertEqual(r["vlans"], [10, 20])
        self.assertLess(r["cut"]["sw1"], r["cut"]["pc1"], "the outage spreads outwards")

    def test_a_second_link_keeps_devices_online(self):
        extra = [{"source": "sw1", "target": "sw2"}]
        r, core = self.run_js(["impact", NODES, extra, ROUTERS, "sw2"], ["impact", NODES, [{"source": "esx", "target": "sw1"}], ROUTERS, "core"])
        self.assertEqual(set(r["lost"]), {"pc3", "dc2"})
        self.assertEqual(r["saved"], [], "the other switch never depended on this one")
        self.assertIn("esx", core["lost"], "a second link behind the same switch saves nobody")
        linked = NODES + [n("sw3", "switch", "sw1", A, "20", category="network"), n("pc9", "windows", "sw3", A, "1", category="workstations")]
        r = self.run_js(["impact", linked, [{"source": "sw3", "target": "core"}], ROUTERS, "sw1"])[0]
        self.assertEqual(set(r["lost"]), {"pc1", "pc2"})
        self.assertEqual(set(r["saved"]), {"sw3", "pc9"})

    def test_impact_of_the_internet_exit_is_not_a_local_outage(self):
        fw, leaf = self.run_js(["impact", NODES, [], ROUTERS, "fw"], ["impact", NODES, [], ROUTERS, "pc1"])
        self.assertTrue(fw["wan"])
        self.assertFalse(leaf["wan"])
        self.assertEqual(leaf["lost"], [])

    def test_weakest_points_come_first(self):
        w = self.run_js(["weakest", NODES, [], ROUTERS, 3])[0]
        self.assertEqual([x["id"] for x in w][0], "core")
        self.assertEqual(sorted((x["n"] for x in w), reverse=True), [x["n"] for x in w])
        self.assertNotIn("fw", [x["id"] for x in w])

    # ------------------------------------------------------------ replay
    def state(self, nodes, events, t, now=1000):
        return {x["id"]: x["status"] for x in self.run_js(["at", nodes, events, t, now])[0]}

    def test_replay_shows_the_outage_and_the_return(self):
        ev = [{"t": 100, "kind": "down", "node": "pc1"}, {"t": 200, "kind": "up", "node": "pc1"}, {"t": 300, "kind": "port", "node": "pc1"}]
        self.assertEqual([self.state(NODES, ev, t)["pc1"] for t in (50, 100, 150, 200, 350)], ["up", "down", "down", "up", "up"])

    def test_replay_of_an_outage_still_going_on(self):
        s = [self.state(change(app="down"), [{"t": 500, "kind": "down", "node": "app"}], t)["app"] for t in (400, 600, 1000)]
        self.assertEqual(s, ["up", "down", "down"])

    def test_replay_hides_what_had_not_arrived_yet_and_what_was_behind_a_fallen_switch(self):
        ev = [{"t": 100, "kind": "down", "node": "sw1"}, {"t": 200, "kind": "up", "node": "sw1"}, {"t": 300, "kind": "new", "node": "pc3"}]
        s = self.state(NODES, ev, 150)
        self.assertEqual((s["sw1"], s["pc1"], s["pc3"], s["esx"]), ("down", "absent", "absent", "up"))
        self.assertEqual(self.state(NODES, ev, 1000), {x["id"]: x["status"] for x in NODES}, "now is now")

    def test_replay_does_not_show_todays_alerts_in_the_past(self):
        self.assertEqual(self.state(change(esx="warning"), [], 10)["esx"], "up")


class Wiring(unittest.TestCase):
    def test_every_text_exists_in_both_languages(self):
        src = (STATIC / "explore.js").read_text()
        i18n = (STATIC / "i18n.js").read_text()
        keys = set(re.findall(r't\("(ex\.\w+)"', src)) | set(re.findall(r'"(ex\.\w+)"', src)) | {f"ex.{k}{h}" for k in ("path", "cut", "replay") for h in ("", "Hint")} | {"ex.d1", "ex.d7", "ex.d30"}
        for k in sorted(keys):
            self.assertEqual(len(re.findall(rf'"{re.escape(k)}(?:_one)?":', i18n)), 2, k)

    def test_the_building_does_not_repaint_the_glass_of_the_toolbars(self):
        css = (STATIC / "style.css").read_text()
        for rule in re.findall(r"([^{}]*\.bld[^{}]*)\{([^{}]*)\}", css):
            self.assertNotIn("--glass:", rule[1], "the bars of the Building view turned solid purple, their text unreadable")

    def test_the_installer_writes_the_version_shown_in_customize(self):
        self.assertIn("COCKPIT_BUILD=$(", (ROOT / "setup.sh").read_text())
        self.assertIn("COCKPIT_BUILD: ${COCKPIT_BUILD:-}", (ROOT / "docker-compose.yml").read_text())


if __name__ == "__main__":
    unittest.main()
