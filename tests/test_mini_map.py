"""The small map of the overview: names always at a readable size, nothing on top of anything, whatever the size of the network."""
import json
import shutil
import subprocess
import unittest
from pathlib import Path

STATIC = Path(__file__).resolve().parent.parent / "cockpit" / "static"

JS = """
const fs = require("fs"), vm = require("vm");
const any = () => new Proxy(function () {}, { get: (t, k) => (k === Symbol.toPrimitive ? () => "" : any()), apply: () => any() });
const box = { App: { COLORS: {}, esc: String, $: any(), iconUri: () => "", fmt: {}, store: { get: (k, d) => d, set() {} }, onRestyle() {}, register() {}, state: {} },
  document: { addEventListener() {}, documentElement: { dataset: {} } }, window: {}, location: { hash: "" }, history: {}, t: String, I18n: {}, console, matchMedia: () => ({ matches: false }) };
vm.createContext(box);
vm.runInContext(fs.readFileSync(process.argv[1], "utf8") + ";this.Topo = Topo;", box);
const cases = JSON.parse(fs.readFileSync(0, "utf8"));
console.log(JSON.stringify(cases.map(([nodes, w, h]) => box.Topo.miniPlan(nodes, w, h))));
"""


def network(switches, down=(), esx=2):
    n = [dict(id="i", role="internet", name="Internet", parent=None), dict(id="g", role="gateway", name="GW", parent="i"), dict(id="s", role="site", name="A", parent="g"),
         dict(id="net", role="subnet", name="LAN", parent="s"), dict(id="core", role="switch", name="CORE", parent="net")]
    n += [dict(id=f"sw{k}", role="switch", name=f"SW-{k}", parent="core") for k in range(switches)]
    n += [dict(id=f"esx{k}", role="esxi", name=f"ESX-{k}", parent="core") for k in range(esx)]
    n += [dict(id=f"pc{k}", role="windows", name=f"PC-{k}", parent=f"sw{k % max(1, switches)}") for k in range(60)]
    for x in n:
        x["status"] = "down" if x["id"] in down else "up"
    return n


@unittest.skipUnless(shutil.which("node"), "node")
class MiniMap(unittest.TestCase):
    def plans(self, *cases):
        out = subprocess.run(["node", "-e", JS, str(STATIC / "topo.js")], input=json.dumps(cases), capture_output=True, text=True, timeout=30)
        self.assertEqual(out.returncode, 0, out.stderr)
        return json.loads(out.stdout)

    def test_nothing_overlaps_and_everything_fits(self):
        sizes = [(670, 256), (330, 256), (1700, 800)]
        cases = [[network(k), w, h] for k in (0, 1, 4, 12, 60, 400) for w, h in sizes]
        for (nodes, w, h), p in zip(cases, self.plans(*cases)):
            where = f"{len(nodes)} nodes in {w}x{h}"
            at = [p["pos"][n["id"]] for n in p["nodes"]]
            self.assertGreaterEqual(p["u"], 0.85, where)
            for a in at:
                self.assertTrue(0 < a["x"] < w and 0 < a["y"] < h, where)
            for i, a in enumerate(at):
                for b in at[i + 1:]:
                    self.assertTrue(abs(a["x"] - b["x"]) > 30 or abs(a["y"] - b["y"]) >= 26, f"{where}: {a} {b}")

    def test_a_problem_is_never_hidden_in_a_group(self):
        p = self.plans([network(60, down=("sw41", "pc7")), 670, 256])[0]
        ids = {n["id"] for n in p["nodes"]}
        self.assertLessEqual({"sw41", "pc7", "sw7", "core"}, ids)
        group = next(n for n in p["nodes"] if n["id"] == "mini:core")
        shown = sum(1 for n in p["nodes"] if n["parent"] == "core" and n["role"] != "group")
        self.assertEqual(group["name"], f"+ {62 - shown}")

    def test_small_network_is_shown_whole(self):
        p = self.plans([network(3), 670, 256])[0]
        self.assertFalse([n for n in p["nodes"] if n["role"] == "group"])

    def test_loop_and_empty(self):
        loop = [dict(id="a", role="switch", name="A", parent="b", status="up"), dict(id="b", role="switch", name="B", parent="a", status="up")]
        self.assertEqual([len(p["nodes"]) for p in self.plans([loop, 600, 250], [[], 600, 250])], [0, 0])


if __name__ == "__main__":
    unittest.main()
