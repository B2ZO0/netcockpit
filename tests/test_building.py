"""Vue Bâtiment (bêta) : étages proposés à partir du réseau, équipements qui suivent leur switch, plan enregistré."""
import json
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "cockpit" / "app"))
import building as B  # noqa: E402
import model as M  # noqa: E402
from test_auth import load  # noqa: E402

SITE = "Siège"


class Net:
    """Petit réseau de test : add(id, rôle, parent, …) comme le construit model.py."""

    def __init__(self):
        self.nodes = {}
        self.add("internet", "internet", site=None)
        self.add("isp", "isp", "internet", site=None, kind="route")

    def add(self, nid, role, parent=None, site=SITE, status="up", ip=None, port=None, kind=None, name=None, alerts=None):
        self.nodes[nid] = {"id": nid, "name": name or nid, "role": role, "category": M.CATEGORY.get(role, "other"),
                           "status": status, "parent": parent, "link": port, "site": site, "ip": ip, "subnet": None,
                           "link_kind": kind or ("switch" if port else "lan"), "alerts": alerts or [], "new": False}
        return nid

    def pcs(self, parent, first, n, site=SITE, prefix="10.1.0"):
        return [self.add(f"pc{i}", "windows", parent, site=site, ip=f"{prefix}.{i}", port=f"1/1/{i}") for i in range(first, first + n)]

    def model(self, sites=(SITE,)):
        return SimpleNamespace(nodes=self.nodes, cfg={"sites": [{"name": s, "subnets": []} for s in sites]})


def head_office():
    """Salle serveurs (cœur, ESXi, NAS, AD, pare-feu), étage 1 (12 postes, une imprimante, un NAS de service),
    étage 2 (8 postes, une borne, un petit switch de bureau avec 2 postes), un téléphone vu seulement par son réseau."""
    n = Net()
    n.add("fw", "firewall", "isp", ip="10.1.0.254", kind="route")
    n.add("lan", "subnet", "fw", ip=None)
    n.nodes["lan"]["site"] = SITE
    n.add("core", "switch", "lan", ip="10.1.0.250", name="SW-CORE")
    n.add("esx1", "esxi", "core", ip="10.1.0.5", port="1/1/1")
    n.add("vm1", "vm", "esx1", ip="10.1.0.20", kind="vm", status="down",
          alerts=[{"name": "AgentMuet", "severity": "critical", "summary": "PRINTSRV01 n'envoie plus de données", "since": 1000.0}])
    n.add("vm2", "vm", "esx1", ip="10.1.0.21", kind="vm")
    n.add("nas1", "nas", "core", ip="10.1.0.30", port="1/1/6")
    n.add("dc1", "dc", "core", ip="10.1.0.10", port="1/1/5")
    n.add("sw1", "switch", "core", ip="10.1.0.251", port="1/1/24", name="SW-ETAGE1")
    n.pcs("sw1", 100, 12)
    n.add("prn1", "printer", "sw1", ip="10.1.0.60", port="1/1/30")
    n.add("nas2", "nas", "sw1", ip="10.1.0.31", port="1/1/31")
    n.add("sw2", "switch", "core", ip="10.1.0.252", port="1/1/23", name="SW-ETAGE2")
    n.pcs("sw2", 120, 8)
    n.add("ap1", "wifi", "sw2", ip="10.1.0.245", port="1/1/40")
    n.add("desk", "switch", "sw2", ip=None, port="1/1/41", name="SW-DESK")
    n.pcs("desk", 140, 2)
    n.add("phone1", "phone", "lan", ip="10.1.0.150")
    return n


def levels(plan):
    return [(f["level"], f["kind"], f["switches"]) for f in plan["floors"]]


class FloorNames(unittest.TestCase):
    def test_the_floor_a_switch_name_announces(self):
        cases = {"SW-ETAGE2": 2, "sw-a-floor1": 1, "SW-RDC": 0, "sw-rez-de-chaussee": 0, "SW-SS": -1, "SW-2E": 2, "SW-1ER": 1,
                 "sw-level-10": 10, "SW-ETAGE1-B": 1, "SW-F3": 3, "SW-CORE": None, "SW-L2-01": None, "SW-48P": None,
                 "SW-SSID": None, "SW-SITE-B": None, "switch": None, "": None, None: None}
        for name, level in cases.items():
            self.assertEqual(B.floor_hint(name), level, name)


class Proposal(unittest.TestCase):
    def test_server_room_then_one_floor_per_access_switch(self):
        n = head_office()
        plan = B.propose(n.model(), SITE)
        self.assertEqual(levels(plan), [(0, "servers", ["core"]), (1, "offices", ["sw1"]), (2, "offices", ["sw2", "desk"])])
        self.assertTrue(plan["floors"][0]["infra"])
        where = B.assign(n.model(), SITE, plan)
        by_level = {f["id"]: f["level"] for f in plan["floors"]}
        lv = lambda i: by_level.get(where[i])   # noqa: E731
        self.assertEqual([lv(i) for i in ("fw", "core", "esx1", "nas1", "dc1")], [0] * 5)   # pare-feu : salle serveurs
        self.assertEqual({lv(f"pc{i}") for i in range(100, 112)}, {1})
        self.assertEqual(lv("nas2"), 1)          # un NAS branché au 1er étage y reste
        self.assertEqual({lv(i) for i in ("pc120", "ap1", "desk", "pc140", "pc141")}, {2})   # le petit switch suit le sien
        self.assertEqual(lv("phone1"), 1)        # vu seulement par son réseau : l'étage où ce réseau a le plus de postes
        self.assertNotIn("vm1", where)            # les VM sont comptées sur leur hôte, pas posées à part

    def test_switches_without_a_floor_in_their_name_go_up_in_name_order(self):
        n = Net()
        n.add("core", "switch", None, name="SW-COEUR")
        n.add("srv", "server", "core", port="1")
        n.add("b", "switch", "core", port="2", name="SW-BUREAUX")
        n.pcs("b", 10, 6)
        n.add("a", "switch", "core", port="3", name="SW-ACCUEIL")
        n.pcs("a", 30, 5)
        self.assertEqual(levels(B.propose(n.model(), SITE)), [(0, "servers", ["core"]), (1, "offices", ["a"]), (2, "offices", ["b"])])

    def test_small_office_is_one_floor(self):
        n = Net()
        n.add("sw", "switch", None, name="SW-01")
        n.pcs("sw", 10, 9)
        n.add("nas", "nas", "sw", port="20")
        n.add("fw", "firewall", "isp", ip="10.1.0.254", kind="route")
        plan = B.propose(n.model(), SITE)
        self.assertEqual(len(plan["floors"]), 1)
        self.assertEqual(plan["floors"][0]["level"], 0)
        where = B.assign(n.model(), SITE, plan)
        self.assertEqual({where[i] for i in ("sw", "pc10", "nas", "fw")}, {plan["floors"][0]["id"]})

    def test_branch_site_seen_partly_by_network(self):
        # site routé : les postes sont vus derrière le switch (NetBIOS), le reste seulement par son réseau
        n = Net()
        n.add("swb", "switch", None, site="Site B", name="SW-SITE-B", ip="10.20.0.250")
        n.pcs("swb", 100, 18, site="Site B", prefix="10.20.0")
        n.add("ap", "linux", None, site="Site B", ip="10.20.0.245")      # borne prise pour un Linux par le scan
        n.add("tel", "phone", None, site="Site B", ip="10.20.0.150")
        n.add("prn", "printer", None, site="Site B", ip="10.20.0.60")
        m = n.model(("Site B",))
        plan = B.propose(m, "Site B")
        self.assertEqual(levels(plan), [(0, "offices", ["swb"])])          # pas de « salle serveurs » pour une borne
        self.assertIn("10.20.0.0/24", plan["floors"][0]["nets"])
        self.assertEqual(set(B.assign(m, "Site B", plan).values()), {"f0"})

    def test_without_snmp_floors_come_from_networks(self):
        n = Net()
        for i in range(10, 16):
            n.add(f"a{i}", "windows", None, ip=f"10.1.1.{i}")
        for i in range(10, 14):
            n.add(f"b{i}", "windows", None, ip=f"10.1.2.{i}")
        n.add("srv1", "server", None, ip="10.1.0.10")
        n.add("srv2", "nas", None, ip="10.1.0.11")
        n.add("voip", "phone", None, ip="10.1.9.20")
        plan = B.propose(n.model(), SITE)
        self.assertEqual([(f["level"], f["kind"]) for f in plan["floors"]], [(0, "servers"), (1, "offices"), (2, "offices")])
        self.assertIn("10.1.1.0/24", plan["floors"][1]["nets"])
        self.assertIn("10.1.2.0/24", plan["floors"][2]["nets"])
        where = B.assign(n.model(), SITE, plan)
        lv = {f["id"]: f["level"] for f in plan["floors"]}
        self.assertEqual({lv[where[f"a{i}"]] for i in range(10, 16)}, {1})
        self.assertEqual({lv[where[f"b{i}"]] for i in range(10, 14)}, {2})
        self.assertEqual({lv[where["srv1"]], lv[where["srv2"]]}, {0})
        self.assertIsNotNone(where["voip"])       # réseau de téléphones : pas un étage, mais posé quelque part

    def test_one_flat_network_is_one_floor(self):
        n = Net()
        for i in range(10, 40):
            n.add(f"p{i}", "windows", None, ip=f"192.168.1.{i}")
        n.add("nas", "nas", None, ip="192.168.1.2")
        plan = B.propose(n.model(), SITE)
        self.assertEqual(len(plan["floors"]), 1)
        self.assertEqual(set(B.assign(n.model(), SITE, plan).values()), {"f0"})

    def test_empty_site(self):
        self.assertEqual(B.propose(Net().model(), SITE), {"floors": []})


class SavedPlan(unittest.TestCase):
    def plan(self, n):
        p = B.propose(n.model(), SITE)
        return B.clean(p)[0]

    def test_a_new_access_switch_waits_to_be_placed(self):
        n = head_office()
        plan = self.plan(n)
        n.add("sw3", "switch", "core", port="1/1/22", name="SW-ANNEXE")
        n.pcs("sw3", 200, 6)
        n.add("tiny", "switch", "sw1", port="1/1/45", name="SW-REUNION")
        n.pcs("tiny", 300, 2)
        store = mock.Mock(get=lambda s: json.loads(json.dumps(plan)))
        v = B.view(n.model(), SITE, [SITE], store)
        self.assertEqual(v["pending"], ["sw3"])
        self.assertTrue({"sw3", "pc200", "pc205"} <= set(v["unplaced"]))   # pas posés au mauvais étage
        dev = {d["id"]: d for d in v["devices"]}
        self.assertEqual(dev["pc300"]["floor"], dev["sw1"]["floor"])       # le petit switch suit celui du dessus

    def test_a_device_moved_by_hand_stays_where_it_was_put(self):
        n = head_office()
        plan = self.plan(n)
        plan["place"] = {"pc100": "f2", "fw": "f1"}
        where = B.assign(n.model(), SITE, plan)
        self.assertEqual((where["pc100"], where["fw"], where["pc101"]), ("f2", "f1", "f1"))

    def test_view_counts_and_problems(self):
        n = head_office()
        n.nodes["pc105"]["status"] = "down"
        n.nodes["pc105"]["alerts"] = [{"name": "EquipementInjoignable", "severity": "warning", "summary": "pc105 ne répond plus", "since": 500.0}]
        v = B.view(n.model(), SITE, [SITE], mock.Mock(get=lambda s: None), {"pc105": 1200})
        self.assertFalse(v["saved"])
        f = {x["level"]: x for x in v["floors"]}
        self.assertEqual((f[1]["count"]["postes"], f[1]["count"]["down"], f[2]["count"]["postes"]), (12, 1, 10))
        dev = {d["id"]: d for d in v["devices"]}
        self.assertEqual((dev["pc105"]["alarm"], dev["pc105"]["since"], dev["pc105"]["bps"], dev["pc105"]["port"]), ("down", 500.0, 1200, "1/1/105"))
        esx = dev["esx1"]
        self.assertEqual((esx["vms"], esx["alarm"], esx["vms_bad"][0]["id"]), (2, "down", "vm1"))   # une VM en panne : son hôte le montre
        self.assertEqual(esx["summary"], "PRINTSRV01 n'envoie plus de données")
        self.assertIsNone(dev["pc106"].get("alarm"))
        self.assertEqual(v["edge"]["id"], "fw")
        self.assertEqual([b["name"] for b in v["buildings"]], [SITE])
        self.assertEqual(v["proposal"], [{k: x[k] for k in x if k != "count"} for x in v["floors"]])

    def test_link_to_another_building(self):
        n = head_office()
        n.add("swb", "switch", "core", site="Site B", port="1/1/22", name="SW-SITE-B")
        n.pcs("swb", 400, 5, site="Site B")
        v = B.view(n.model((SITE, "Site B")), "Site B", [SITE, "Site B"], mock.Mock(get=lambda s: None), {"swb": 4e8})
        self.assertEqual(v["site"], "Site B")
        self.assertEqual(v["outside"], [{"switch": "swb", "to": "SW-CORE", "site": SITE, "port": "1/1/22", "bps": 4e8, "status": "up"}])

    def test_unknown_building_falls_back_to_the_biggest(self):
        n = head_office()
        n.add("x", "windows", None, site="Annexe", ip="10.9.0.1")
        v = B.view(n.model((SITE, "Annexe")), "nope", [SITE, "Annexe"], mock.Mock(get=lambda s: None))
        self.assertEqual(v["site"], SITE)


class Rooms(unittest.TestCase):
    """Une pièce rassemble les équipements de son étage qui sont dans ses réseaux ou ses plages d'adresses."""

    def plan(self, n, rooms, **kw):
        p = B.clean(B.propose(n.model(), SITE))[0]
        p["rooms"] = rooms
        p.update(kw)
        return p

    def room(self, rid, floor, nets=(), kind="office"):
        return {"id": rid, "floor": floor, "name": rid, "kind": kind, "x": 0, "y": 0, "w": 400, "d": 280, "nets": list(nets)}

    def test_network_and_range_the_most_precise_wins(self):
        n = head_office()
        plan = self.plan(n, [self.room("admin", "f1", ["10.1.0.0/24"]), self.room("compta", "f1", ["10.1.0.100-10.1.0.103"])])
        at = B.locate(n.model(), SITE, plan)
        self.assertEqual((at["pc100"], at["pc103"], at["pc104"], at["prn1"]), (("f1", "compta"), ("f1", "compta"), ("f1", "admin"), ("f1", "admin")))
        self.assertEqual(at["pc120"], ("f2", None))                # étage 2 : la pièce de l'étage 1 ne le prend pas
        self.assertEqual(at["sw1"], ("f1", None))                  # un switch n'est pas dans le bureau de son réseau

    def test_the_technical_room_takes_switches_firewall_and_servers(self):
        n = head_office()
        plan = self.plan(n, [self.room("lt", "f0", kind="tech"), self.room("baie1", "f1", kind="tech"), self.room("open1", "f1", ["10.1.0.0/24"])])
        at = B.locate(n.model(), SITE, plan)
        self.assertEqual({at[x] for x in ("core", "fw", "esx1", "dc1", "nas1")}, {("f0", "lt")})
        self.assertEqual((at["sw1"], at["nas2"], at["pc100"]), (("f1", "baie1"), ("f1", "baie1"), ("f1", "open1")))   # un serveur reste au local technique
        plan["rooms"][2]["nets"] = ["10.1.0.31-10.1.0.31", "10.1.0.250-10.1.0.252"]
        at = B.locate(n.model(), SITE, plan)
        self.assertEqual((at["nas2"], at["sw1"]), (("f1", "open1"), ("f1", "open1")))   # une plage est explicite : même un switch la suit
        plan["rooms"] = [plan["rooms"][0], self.room("open1", "f1", ["10.1.0.0/24"])]
        self.assertEqual(B.locate(n.model(), SITE, plan)["nas2"], ("f1", "open1"))     # pas de local technique à l'étage : son réseau

    def test_without_a_known_floor_the_room_brings_its_floor(self):
        n = head_office()
        plan = self.plan(n, [self.room("voip", "f2", ["10.1.0.150-10.1.0.159"])])
        self.assertEqual(B.locate(n.model(), SITE, plan)["phone1"], ("f2", "voip"))      # vu seulement par son réseau
        plan["place"] = {"phone1": "f1"}
        self.assertEqual(B.locate(n.model(), SITE, plan)["phone1"], ("f1", None))        # l'étage choisi à la main reste

    def test_dragged_into_a_room_by_hand(self):
        n = head_office()
        plan = self.plan(n, [self.room("dir", "f2"), self.room("gone", "f9")], room={"pc100": "dir", "pc101": "gone"})
        at = B.locate(n.model(), SITE, plan)
        self.assertEqual((at["pc100"], at["pc101"]), (("f2", "dir"), ("f1", None)))     # une pièce d'un étage disparu : oubliée
        self.assertEqual(B.assign(n.model(), SITE, plan)["pc100"], "f2")
        plan["rooms"].append(self.room("open1", "f1", ["10.1.0.0/24"]))
        plan["room"] = {"pc102": "", "phone1": ""}                                       # sorti de sa pièce à la main
        at = B.locate(n.model(), SITE, plan)
        self.assertEqual((at["pc102"], at["pc103"], at["phone1"]), (("f1", None), ("f1", "open1"), ("f1", None)))   # sans prise : le réseau de l'étage
        self.assertEqual(B.clean(dict(plan, rooms=[self.room("dir", "f2")], room={"pc1": ""}))[0]["room"], {"pc1": ""})

    def test_the_view_sends_rooms_and_each_device_its_room_and_network(self):
        n = head_office()
        n.nodes["lan"]["subnet"] = "10.1.0.0/24"
        for x in n.nodes.values():
            x["subnet"] = "10.1.0.0/24" if x.get("ip") else None
        plan = self.plan(n, [self.room("compta", "f1", ["10.1.0.100-10.1.0.103"])], size=[960, 640], spot={"pc100": [40, 40, "compta"]})
        mdl = n.model()
        mdl.cfg["subnet_names"] = {"10.1.0.0/24": "LAN du siège", "10.9.0.0/24": "ailleurs"}
        v = B.view(mdl, SITE, [SITE], mock.Mock(get=lambda s: plan))
        dev = {d["id"]: d for d in v["devices"]}
        self.assertEqual((dev["pc100"]["room"], dev["pc100"]["net"], dev.get("pc104", {}).get("room")), ("compta", "10.1.0.0/24", None))
        self.assertEqual((v["rooms"][0]["name"], v["size"], v["spot"], v["netnames"]), ("compta", [960, 640], {"pc100": [40, 40, "compta"]}, {"10.1.0.0/24": "LAN du siège"}))


LOCATE_JS = r"""
const vm = require("vm"), fs = require("fs");
const [file, dataFile] = process.argv.slice(1);
const nop = () => {};
const sandbox = {
  App: { esc: String, $: () => null, $$: () => [], fmt: {}, store: { get: (k, d) => d, set: nop }, roleIcon: () => "", onRestyle: nop, nm: (x) => x, LABELS: {} },
  I18n: { locale: "fr", lang: "fr", name: (x) => x }, t: (k) => k, matchMedia: () => ({ matches: false }),
  ResizeObserver: function () { this.observe = nop; this.disconnect = nop; }, document: { addEventListener: nop, getElementById: () => null },
};
const ctx = vm.createContext(sandbox);
vm.runInContext(fs.readFileSync(file, "utf8") + "\n;this.Building = Building;", ctx);
const { view, plan } = JSON.parse(fs.readFileSync(dataFile, "utf8"));
const out = {};
for (const [id, w] of sandbox.Building.lib.locate(view, plan)) out[id] = [w.floor, w.room];
console.log(JSON.stringify(out));
"""


@unittest.skipUnless(shutil.which("node"), "node not installed")
class SameRulesInTheBrowser(unittest.TestCase):
    """Le plan se modifie dans le navigateur sans attendre le serveur : building.js range chaque équipement comme building.py."""

    def test_the_browser_places_every_device_like_the_server(self):
        n = head_office()
        plan = B.clean(B.propose(n.model(), SITE))[0]
        n.add("sw3", "switch", "core", port="1/1/22", name="SW-ANNEXE")       # arrivé après : un switch d'accès en attente d'étage
        n.pcs("sw3", 200, 5)
        n.add("phone2", "phone", "lan", ip="10.1.0.151")
        n.add("srv9", "server", "lan", ip="10.1.0.40")
        for x in n.nodes.values():
            x["subnet"] = "10.1.0.0/24" if x.get("ip") else None
        room = lambda rid, fl, nets, kind="office": {"id": rid, "floor": fl, "name": rid, "kind": kind, "x": 0, "y": 0, "w": 400, "d": 280, "nets": nets}
        plan["rooms"] = [room("lt", "f0", [], "tech"), room("baie1", "f1", [], "tech"), room("admin", "f1", ["10.1.0.0/24"]),
                         room("compta", "f1", ["10.1.0.100-10.1.0.103", "10.1.0.31-10.1.0.31"]), room("open2", "f2", ["10.1.0.0/25"]),
                         room("voip", "f2", ["10.1.0.150-10.1.0.159"]), room("gone", "f9", ["10.1.0.0/16"])]
        plan["room"] = {"pc104": "open2", "pc105": "", "pc121": "", "nope": "admin"}
        plan["place"] = {"pc106": "f2", "phone1": "f1"}
        view = B.view(n.model(), SITE, [SITE], mock.Mock(get=lambda s: plan))
        server = {k: list(v) for k, v in B.locate(n.model(), SITE, plan).items()}
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
            json.dump({"view": view, "plan": plan}, f)
        js = Path(__file__).resolve().parent.parent / "cockpit" / "static" / "building.js"
        out = subprocess.run(["node", "-e", LOCATE_JS, str(js), f.name], capture_output=True, text=True, timeout=30)
        Path(f.name).unlink()
        self.assertEqual(out.returncode, 0, out.stderr[-800:])
        browser = json.loads(out.stdout)
        self.assertEqual(browser, server)
        self.assertEqual((server["pc100"], server["pc104"], server["pc105"], server["nas2"], server["phone2"], server["pc200"]),
                         (["f1", "compta"], ["f2", "open2"], ["f1", None], ["f1", "compta"], ["f2", "voip"], [None, None]))


class DeviceSheet(unittest.TestCase):
    def test_floor_shows_only_once_the_team_saved_the_floors(self):
        n = head_office()
        self.assertIsNone(B.floor_of(n.model(), SITE, "pc100", mock.Mock(get=lambda s: None)))
        plan = B.clean(B.propose(n.model(), SITE))[0]
        plan["floors"][1]["use"] = "Accueil"
        store = mock.Mock(get=lambda s: plan if s == SITE else None)
        self.assertEqual(B.floor_of(n.model(), SITE, "pc100", store), {"id": "f1", "level": 1, "name": None, "use": "Accueil", "kind": "offices", "room": None})
        plan["rooms"] = [{"id": "r0", "floor": "f1", "name": "Comptabilité", "kind": "office", "x": 0, "y": 0, "w": 200, "d": 200, "nets": ["10.1.0.100-10.1.0.103"]}]
        self.assertEqual(B.floor_of(n.model(), SITE, "pc100", store)["room"], "Comptabilité")
        self.assertIsNone(B.floor_of(n.model(), SITE, "vm1", store))          # une VM : son hôte a l'étage
        self.assertIsNone(B.floor_of(n.model(), None, "pc100", store))


class Clean(unittest.TestCase):
    def room(self, **kw):
        r = {"id": "r0", "floor": "f0", "name": "Administratif", "kind": "office", "x": 0, "y": 0, "w": 400, "d": 280, "nets": ["10.1.50.7/24"]}
        r.update(kw)
        return r

    def floor(self, **kw):
        f = {"id": "f0", "name": "Étage 1", "use": "Bureaux", "level": 1, "switches": ["sw1"], "nets": ["10.1.0.0/24"], "infra": False}
        f.update(kw)
        return f

    def test_a_good_plan(self):
        plan, why = B.clean({"floors": [self.floor(), self.floor(id="f1", level=0, switches=["core", "sw1"], name="\x1bRDC\n" + "x" * 80)],
                             "place": {"pc1": "f1"}, "pos": {"pc1": [0.25, 1]}, "angle": 90,
                             "rooms": [self.room(), self.room(id="r1", floor="f1", kind="tech", name=None, nets=["10.1.0.10 - 10.1.0.40"], x=12.4)],
                             "size": [960.4, 640], "room": {"pc1": "r1"}, "spot": {"pc1": [40.2, 60, "r1"], "sw1": [10, 10, "f0"]}},
                            {"sw1", "core"}, {"pc1", "sw1", "core"})
        self.assertIsNone(why)
        self.assertEqual([f["id"] for f in plan["floors"]], ["f1", "f0"])          # du bas vers le haut
        self.assertEqual(plan["floors"][0]["switches"], ["core"])                   # un switch n'est qu'à un étage :
        self.assertEqual(plan["floors"][1]["switches"], ["sw1"])                    # le premier qui le nomme
        self.assertEqual(plan["floors"][0]["name"], "RDC" + "x" * 37)             # sans caractères de contrôle, 40 au plus
        self.assertEqual((plan["place"], plan["angle"], "pos" in plan), ({"pc1": "f1"}, 90, False))   # l'ancien « pos » est oublié
        self.assertEqual(plan["rooms"][0], self.room(nets=["10.1.50.0/24"]))                       # réseau rangé
        self.assertEqual((plan["rooms"][1]["nets"], plan["rooms"][1]["x"], plan["rooms"][1]["name"]), (["10.1.0.10-10.1.0.40"], 12, None))
        self.assertEqual((plan["size"], plan["room"], plan["spot"]), ([960, 640], {"pc1": "r1"}, {"pc1": [40, 60, "r1"], "sw1": [10, 10, "f0"]}))

    def test_unknown_switches_and_devices_are_forgotten(self):
        plan, why = B.clean({"floors": [self.floor(switches=["gone", "sw1"])], "place": {"gone": "f0"}, "rooms": [self.room()],
                             "room": {"gone": "r0"}, "spot": {"gone": [0, 0, "f0"]}}, {"sw1"}, {"sw1"})
        self.assertIsNone(why)
        self.assertEqual((plan["floors"][0]["switches"], plan["place"], plan["room"], plan["spot"]), (["sw1"], {}, {}, {}))

    def test_bad_plans_are_refused(self):
        bad = [{}, {"floors": []}, {"floors": "x"}, {"floors": [self.floor()] * 31},
               {"floors": [self.floor(id="F 1")]}, {"floors": [self.floor(), self.floor()]},
               {"floors": [self.floor(), self.floor(id="f1")]},                          # deux étages au même niveau
               {"floors": [self.floor(level=99)]}, {"floors": [self.floor(level="1")]}, {"floors": [self.floor(level=True)]},
               {"floors": [self.floor(name=12)]}, {"floors": [self.floor(switches="sw1")]}, {"floors": [self.floor(switches=[1])]},
               {"floors": [self.floor(nets=["pas un réseau"])]}, {"floors": [self.floor(nets=[{"a": 1}])]}, {"floors": [self.floor(infra="yes")]},
               {"floors": [self.floor()], "place": {"pc1": "f9"}}, {"floors": [self.floor()], "place": []},
               {"floors": [self.floor()], "angle": 45}, {"floors": [self.floor()], "angle": True},
               {"floors": [self.floor()], "rooms": "x"}, {"floors": [self.floor()], "rooms": [self.room()] * 2},
               {"floors": [self.floor()], "rooms": [self.room(id="f0")]}, {"floors": [self.floor()], "rooms": [self.room(id="R 0")]},
               {"floors": [self.floor()], "rooms": [self.room(floor="f9")]}, {"floors": [self.floor()], "rooms": [self.room(kind="garage")]},
               {"floors": [self.floor()], "rooms": [self.room(name=3)]}, {"floors": [self.floor()], "rooms": [self.room(w=10)]},
               {"floors": [self.floor()], "rooms": [self.room(x=-1)]}, {"floors": [self.floor()], "rooms": [self.room(d=5000)]},
               {"floors": [self.floor()], "rooms": [self.room(x="0")]}, {"floors": [self.floor()], "rooms": [self.room(y=float("nan"))]},
               {"floors": [self.floor()], "rooms": [self.room(nets=["10.1.0.40-10.1.0.10"])]},
               {"floors": [self.floor()], "rooms": [self.room(nets=["10.1.0.1-::1"])]}, {"floors": [self.floor()], "rooms": [self.room(nets="10.1.0.0/24")]},
               {"floors": [self.floor()], "rooms": [self.room()] + [self.room(id=f"r{i}") for i in range(1, 202)]},
               {"floors": [self.floor()], "rooms": [self.room(id=f"r{i}", nets=[f"10.{i}.{j}.0/24" for j in range(50)]) for i in range(9)]},
               {"floors": [self.floor()], "size": [100, 640]}, {"floors": [self.floor()], "size": [960]}, {"floors": [self.floor()], "size": "big"},
               {"floors": [self.floor()], "rooms": [self.room()], "room": {"pc1": "r9"}}, {"floors": [self.floor()], "room": []},
               {"floors": [self.floor()], "spot": {"pc1": [0, 0, "r9"]}}, {"floors": [self.floor()], "spot": {"pc1": [0, 0]}},
               {"floors": [self.floor()], "spot": {"pc1": [5000, 0, "f0"]}}, {"floors": [self.floor()], "spot": {"pc1": [True, 0, "f0"]}},
               {"floors": [self.floor()], "spot": {f"d{i}": [0, 0, "f0"] for i in range(5001)}}]
        for body in bad:
            plan, why = B.clean(body)
            self.assertIsNone(plan, str(body)[:120])
            self.assertTrue(why)


class Storage(unittest.TestCase):
    def test_kept_across_restarts_and_reset(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "building.json"
            s = B.Store(path)
            plan, _ = B.clean({"floors": [{"id": "f0", "level": 0, "name": "RDC"}], "angle": 180})
            s.put(SITE, plan)
            again = B.Store(path)
            self.assertEqual(again.get(SITE)["floors"][0]["name"], "RDC")
            self.assertEqual(again.get(SITE)["angle"], 180)
            again.get(SITE)["floors"].clear()                                    # une copie : le plan gardé ne bouge pas
            self.assertEqual(len(again.get(SITE)["floors"]), 1)
            again.reset(SITE)
            self.assertIsNone(B.Store(path).get(SITE))

    def test_a_damaged_file_is_ignored(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "building.json"
            for content in ("{", "[]", '{"sites": []}', '{"sites": {"A": {"floors": "x"}, "B": 3}}'):
                path.write_text(content, encoding="utf-8")
                self.assertIsNone(B.Store(path).get("A"))
            path.write_text(json.dumps({"sites": {"A": {"floors": [{"id": "f0", "level": 0}]}, "B": {"floors": []}}}), encoding="utf-8")
            s = B.Store(path)
            self.assertIsNotNone(s.get("A"))
            self.assertIsNone(s.get("B"))


class Api(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.auth = load()                  # connexion obligatoire
        import main
        cls.main = main
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), main.Handler)
        cls.port = cls.srv.server_address[1]
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()
        load(COCKPIT_AUTH="off")

    def call(self, method, path, body=None, cookie=None, origin=None):
        headers = {"Content-Type": "application/json", **({"Cookie": cookie} if cookie else {}), **({"Origin": origin} if origin else {})}
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}", method=method, headers=headers,
                                     data=json.dumps(body).encode() if body is not None else None)
        try:
            with urllib.request.urlopen(req, timeout=5) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, None

    def test_read_preview_save_and_reset(self):
        n = head_office()
        with tempfile.TemporaryDirectory() as d, mock.patch.object(self.main, "BUILDINGS", B.Store(Path(d) / "b.json")), \
                mock.patch.object(self.main, "current", return_value=(n.model(), {"alerts": []})), \
                mock.patch.object(self.main, "declared_sites", return_value=[SITE]), \
                mock.patch.object(self.main, "traffic", return_value={}):
            self.assertEqual(self.call("GET", "/api/building")[0], 401)
            self.assertEqual(self.call("POST", "/api/building", {"site": SITE, "reset": True})[0], 401)
            cookie = f"{self.auth.COOKIE}={self.auth._sign(int(time.time()) + 3613)}"
            code, v = self.call("GET", "/api/building", cookie=cookie)
            self.assertEqual((code, v["site"], v["saved"], len(v["floors"])), (200, SITE, False, 3))
            plan = {"site": SITE, "floors": [dict(f, name="Direction" if f["level"] == 2 else f["name"]) for f in v["proposal"]],
                    "place": {"pc100": "f2"}, "angle": 270}
            code, p = self.call("POST", "/api/building", dict(plan, preview=True), cookie)
            self.assertEqual((code, next(d["floor"] for d in p["devices"] if d["id"] == "pc100")), (200, "f2"))
            self.assertIsNone(self.main.BUILDINGS.get(SITE))                     # un aperçu n'enregistre rien
            self.assertEqual(self.call("POST", "/api/building", plan, cookie, origin="http://evil.example")[0], 403)
            self.assertEqual(self.call("POST", "/api/building", dict(plan, site="Ailleurs"), cookie)[0], 400)
            self.assertEqual(self.call("POST", "/api/building", dict(plan, floors=[]), cookie)[0], 400)
            self.assertEqual(self.call("POST", "/api/building", dict(plan, preview="yes"), cookie)[0], 400)
            code, s = self.call("POST", "/api/building", plan, cookie)
            self.assertEqual((code, s["saved"], s["angle"], s["floors"][2]["name"]), (200, True, 270, "Direction"))
            self.assertEqual(self.call("GET", "/api/building", cookie=cookie)[1]["floors"][2]["name"], "Direction")
            code, r = self.call("POST", "/api/building", {"site": SITE, "reset": True}, cookie)
            self.assertEqual((code, r["saved"]), (200, False))

    def test_trusted_wall_screen_reads_but_does_not_change_the_building(self):
        n = head_office()
        old = self.auth.TRUSTED
        self.auth.TRUSTED = self.auth._networks("127.0.0.1/32")
        try:
            with mock.patch.object(self.main, "current", return_value=(n.model(), {"alerts": []})), \
                    mock.patch.object(self.main, "declared_sites", return_value=[SITE]), \
                    mock.patch.object(self.main, "traffic", return_value={}):
                self.assertEqual(self.call("GET", "/api/building")[0], 200)
                self.assertEqual(self.call("POST", "/api/building", {"site": SITE, "reset": True})[0], 401)
        finally:
            self.auth.TRUSTED = old


if __name__ == "__main__":
    unittest.main()
