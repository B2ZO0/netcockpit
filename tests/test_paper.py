"""The diagram for paper: valid SVG pages, nothing lost between two pages, nothing outside the paper, names as plain text."""
import json
import re
import shutil
import subprocess
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

JS = Path(__file__).resolve().parent.parent / "cockpit" / "static" / "paper.js"
NODE = shutil.which("node")
SVG = "{http://www.w3.org/2000/svg}"
RUN = """
const P = require(%s), g = JSON.parse(require("fs").readFileSync(0, "utf8"));
const t = (k, v) => k + (v ? " " + Object.values(v).join("/") : "");
const pages = P.pages({ nodes: g.nodes }, { t, icon: () => '<path d="M3 3h18"/>', org: g.org, date: "2026-12-16", site: g.site, sites: g.sites });
process.stdout.write(JSON.stringify({ pages, file: pages.length ? P.file(pages) : "" }));
"""


def node(i, parent, role="windows", site="A", **kw):
    cat = {"switch": "network", "firewall": "network", "subnet": "network", "esxi": "servers", "vm": "servers"}.get(role, "workstations")
    return dict({"id": i, "name": i, "ip": None, "role": role, "category": cat, "parent": parent, "link": None, "link_kind": "lan", "site": site}, **kw)


def network(devices=10, site="A"):
    out = [node("internet", None, "internet", None), node("isp", "internet", "isp", None), node("FW", "isp", "firewall", site, ip="192.0.2.1"),
           node("site:" + site, "FW", "site", site), node("net:" + site, "site:" + site, "subnet", site, subnet="192.0.2.0/24"),
           node("SW1", "net:" + site, "switch", site, ip="192.0.2.2"), node("SW2", "SW1", "switch", site, ip="192.0.2.3", link="Gi1/0/48", link_kind="switch")]
    for k in range(devices):
        out.append(node(f"PC-{k:04d}", "SW2", site=site, ip=f"10.10.{k // 250}.{k % 250 + 1}", link=f"Gi1/0/{k % 48 + 1}", link_kind="switch"))
    return out


@unittest.skipUnless(NODE, "node is not installed")
class Paper(unittest.TestCase):
    def run_js(self, nodes, site="", sites=("A", "B"), org=""):
        p = subprocess.run([NODE, "-e", RUN % json.dumps(str(JS))], input=json.dumps({"nodes": nodes, "site": site, "sites": sites, "org": org}),
                           capture_output=True, text=True, timeout=60)
        self.assertEqual(p.returncode, 0, p.stderr)
        return json.loads(p.stdout)

    def texts(self, page):
        return [t.text or "" for t in ET.fromstring(page["svg"]).iter(SVG + "text")]

    def inside(self, page):
        root = ET.fromstring(page["svg"])
        for r in root.iter(SVG + "rect"):
            x, y, w, h = (float(r.get(k) or 0) for k in ("x", "y", "width", "height"))
            self.assertTrue(x >= 0 and y >= 0 and x + w <= 1123.1 and y + h <= 794.1, (page["title"], x, y, w, h))
            if h < 700:
                self.assertLessEqual(y + h, 794 - 36 - 20, f"{page['title']}: over the foot of the page")
        for t in root.iter(SVG + "text"):
            self.assertTrue(0 <= float(t.get("x")) <= 1123 and 0 <= float(t.get("y")) <= 794, t.text)

    def test_overview_then_one_page_per_building(self):
        b = [node("net:B", "FW", "subnet", "B", subnet="198.51.100.0/24"), node("PRN", "net:B", "printer", "B")]
        d = self.run_js(network() + b, org="Example & Co")
        self.assertEqual([p["title"] for p in d["pages"]], ["pa.all", "A", "B"])
        self.assertIn("Example & Co", self.texts(d["pages"][0]))
        self.assertIn("192.0.2.0/24", " ".join(self.texts(d["pages"][0])))
        self.assertEqual([p["title"] for p in self.run_js(network() + b, site="B")["pages"]], ["B"])
        for p in d["pages"]:
            self.inside(p)
        ET.fromstring(d["file"])

    def test_every_device_is_printed_once_however_many(self):
        for n in (1, 47, 400, 1500):
            d = self.run_js(network(n), site="A")
            names = [t for p in d["pages"] for t in self.texts(p) if t.startswith("PC-")]
            self.assertEqual(sorted(names), [f"PC-{k:04d}" for k in range(n)], n)
            for p in d["pages"]:
                self.inside(p)
        self.assertGreater(len(d["pages"]), 3)
        self.assertIn("SW2", self.texts(d["pages"][2]))                     # each page recalls where it hangs
        self.assertIn("pa.again", self.texts(d["pages"][2]))

    def test_deep_and_looping_trees(self):
        deep, parent = network(0), "SW2"
        for k in range(14):
            deep.append(node(f"L{k}", parent, "switch", ip=f"192.0.2.{20 + k}"))
            parent = f"L{k}"
        deep.append(node("LAST", parent))
        loop = [node("X", "Y", "switch"), node("Y", "X", "switch"), node("Z", "Y")]
        d = self.run_js(deep, site="A")
        shown = [t for p in d["pages"] for t in self.texts(p)]
        self.assertTrue({"L13", "LAST"} <= set(shown))
        for p in d["pages"]:
            self.inside(p)
        self.run_js(network(2) + loop, site="A")                            # must end

    def test_a_vm_without_building_stays_with_its_host(self):
        nodes = network(0) + [node("ESX", "SW2", "esxi"), node("OFF-VM", "ESX", "vm", None)]
        self.assertIn("OFF-VM", " ".join(t for p in self.run_js(nodes)["pages"] for t in self.texts(p)))

    def test_a_switch_of_another_building_is_named_not_detailed(self):
        nodes = network(0) + [node("SW-B", "SW1", "switch", "B", ip="198.51.100.2"), node("PC-B", "SW-B", site="B")]
        a = self.texts(next(p for p in self.run_js(nodes)["pages"] if p["title"] == "A"))
        self.assertIn("SW-B", a)
        self.assertNotIn("PC-B", a)

    def test_names_stay_text(self):
        bad = ['<script>alert(1)</script>', '"><image href="http://x"/>', "a\u0001b\ud800c", "x" * 400, "&amp;"]
        nodes = network(0) + [node(f"n{i}", "SW1", name=b) for i, b in enumerate(bad[:2] + ["ab", "x" * 400, "&amp;"])]
        d = self.run_js(nodes, org=bad[0])
        for p in d["pages"]:
            tags = {e.tag.replace(SVG, "") for e in ET.fromstring(p["svg"]).iter()}
            self.assertLessEqual(tags, {"svg", "g", "rect", "path", "text"})
            self.inside(p)
        self.assertIn("&amp;", self.texts(d["pages"][1]))

    def test_nothing_discovered_yet(self):
        self.assertEqual(self.run_js([])["pages"], [])
        self.assertFalse(re.search(r"NaN|undefined|null", self.run_js(network(3))["file"]))


if __name__ == "__main__":
    unittest.main()
