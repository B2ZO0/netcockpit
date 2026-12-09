"""The draw.io export (beta): valid XML, every edge joins two drawn devices, names from the network stay plain text."""
import json
import shutil
import subprocess
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

JS = Path(__file__).resolve().parent.parent / "cockpit" / "static" / "drawio.js"
NODE = shutil.which("node")


def build(nodes, edges, name="NetCockpit"):
    script = f"const D = require({json.dumps(str(JS))}); process.stdout.write(D.build({json.dumps(nodes)}, {json.dumps(edges)}, {json.dumps(name)}));"
    return subprocess.run([NODE, "-e", script], capture_output=True, text=True, check=True, timeout=30).stdout


@unittest.skipUnless(NODE, "node is not installed")
class DrawIO(unittest.TestCase):
    NODES = [
        {"id": "internet", "label": "Internet", "role": "internet", "color": "#35d07f", "x": 0, "y": 0},
        {"id": "sw:1", "label": "SW-CORE\n10.10.0.2", "role": "switch", "color": "#35d07f", "x": 200, "y": 120},
        {"id": "pc:7", "label": "<img src=x onerror=alert(1)> & \"pc\"", "role": "windows", "color": "red;fillColor=#000", "x": 400, "y": 240},
    ]
    EDGES = [
        {"source": "internet", "target": "sw:1", "label": "Gi1/0/1", "kind": "seen"},
        {"source": "sw:1", "target": "pc:7", "label": "", "kind": "lan"},
        {"source": "sw:1", "target": "gone", "label": "", "kind": "lan"},      # its device is not drawn: no edge
    ]

    def test_valid_file_with_every_device_and_link(self):
        root = ET.fromstring(build(self.NODES, self.EDGES, "NetCockpit Site A"))
        self.assertEqual(root.tag, "mxfile")
        self.assertEqual(root.find("diagram").get("name"), "NetCockpit Site A")
        cells = root.findall(".//mxCell")
        vertices = {c.get("id"): c for c in cells if c.get("vertex") == "1"}
        edges = [c for c in cells if c.get("edge") == "1"]
        self.assertEqual(len(vertices), 3)
        self.assertEqual(len(edges), 2)
        for e in edges:
            self.assertIn(e.get("source"), vertices)
            self.assertIn(e.get("target"), vertices)
        self.assertIn("dashed=1", edges[1].get("style"))              # attached to the network, dashed as on screen
        sw = next(c for c in vertices.values() if c.get("value").startswith("SW-CORE"))
        self.assertEqual(sw.get("value"), "SW-CORE\n10.10.0.2")      # two lines in draw.io
        geo = sw.find("mxGeometry")
        self.assertEqual((geo.get("x"), geo.get("y")), ("125", "92"))   # same place as on the map (centre → corner)

    def test_neighbours_do_not_overlap(self):
        # the map puts icons 80 px apart; 150 px boxes on the same row are spread out instead of covering each other
        row = [{"id": f"pc{i}", "label": f"PC{i}", "role": "windows", "color": "#35d07f", "x": i * 80, "y": 300} for i in range(5)]
        root = ET.fromstring(build(row, []))
        xs = sorted(float(c.find("mxGeometry").get("x")) for c in root.findall(".//mxCell") if c.get("vertex") == "1")
        self.assertTrue(all(b - a >= 150 for a, b in zip(xs, xs[1:])), xs)

    def test_names_from_the_network_stay_text(self):
        out = build(self.NODES, self.EDGES)
        root = ET.fromstring(out)
        pc = next(c for c in root.findall(".//mxCell") if c.get("vertex") == "1" and "pc" in c.get("value"))
        self.assertEqual(pc.get("value"), '<img src=x onerror=alert(1)> & "pc"')   # kept as typed, as text
        self.assertIn("html=0", pc.get("style"))                                   # draw.io does not read it as HTML
        self.assertNotIn("fillColor=#000", pc.get("style"))                        # nothing enters the style but a colour
        self.assertNotIn("<img", out)


if __name__ == "__main__":
    unittest.main()
