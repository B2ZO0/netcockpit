"""Vue Bâtiment (bêta) : chaque bâtiment dessiné étage par étage, pièce par pièce.

Un étage = un ou plusieurs switchs : les équipements branchés dessus suivent tout seuls. Sans SNMP, un étage = un réseau.
L'assistant propose les étages à partir du réseau : la salle serveurs pour le switch cœur, les serveurs et le pare-feu,
puis un étage par switch d'accès (« SW-ETAGE2 » va au 2e étage).

Une pièce (bureau, open space, salle de réunion, local technique) rassemble les équipements de son étage qui sont dans
ses réseaux ou ses plages d'adresses (« le VLAN 50, c'est l'administratif » ; « 10.10.0.10-10.10.0.40, mes serveurs ») ;
un local technique accueille de lui-même les switchs, le pare-feu et les serveurs de son étage. Ce que l'équipe change
(noms, étages, pièces, équipements déplacés) est gardé dans data/building.json, pour tout le monde.

Rien n'est jamais modifié sur le réseau : ce fichier ne décrit que le dessin."""
import ipaddress
import json
import math
import re
import threading
import time
from pathlib import Path

MAX_FLOORS = 30
MAX_TEXT = 40
MAX_SITES = 100
MAX_ITEMS = 5000            # équipements déplacés à la main et positions, par bâtiment
MAX_SWITCHES = 100          # par étage
MAX_NETS = 50               # par étage
MAX_ROOMS = 200             # par bâtiment
MAX_RULES = 50              # réseaux et plages d'adresses, par pièce
MAX_ALL_RULES = 400         # et pour tout le bâtiment : chaque équipement est comparé à chacun, à chaque lecture
UNITS = 4000                # dessin : 40 unités par mètre, 100 m au plus
MIN_ROOM = 40               # 1 m
MIN_SIZE = 200              # 5 m
LEVELS = (-5, 60)
ANGLES = (0, 90, 180, 270)
KINDS = ("servers", "offices", "mixed")
ROOM_KINDS = ("office", "open", "meeting", "tech")
OTHER = "Autres réseaux"    # nom donné par model.py aux réseaux hors des bâtiments déclarés
STRUCT = {"subnet", "site", "internet", "isp"}
SWITCHY = {"switch", "network"}
EDGE = {"firewall", "router", "gateway"}
GEAR = SWITCHY | EDGE       # leur adresse est dans un réseau de bureaux, mais ils sont dans une baie
USERS = {"workstations", "phones", "printers", "cameras", "mobile", "other"}
ACCESS_MIN = 4              # un switch qui dessert au moins 4 postes, téléphones, imprimantes… : un étage à lui
SEV = {"critical": 3, "warning": 2, "info": 1}
_CTRL = re.compile(r"[\x00-\x1f\x7f]")
_ID = re.compile(r"^[a-z0-9][a-z0-9-]{0,19}$")
_CORE = re.compile(r"core|c(?:oe|œ)ur|backbone|distrib|datacenter|serv")
_GROUND = re.compile(r"(?:^|[^a-z])(?:rdc|rez|ground|gf)(?:[^a-z]|$)")
_BASEMENT = re.compile(r"(?:^|[^a-z])(?:ss|sous-?sol|basement|bsmt)(?:[^a-z0-9]|$)")
_FLOOR = re.compile(r"(?:^|[^a-zé])(?:etage|étage|etg|floor|flr|fl|level|lvl|niveau|niv|et|e|f)[-_ .]?(\d{1,2})(?![0-9])")
_ORDINAL = re.compile(r"(?:^|[^a-z0-9])(\d{1,2})(?:er|ere|e|eme|ème|nd|rd|th)(?:[^a-z]|$)")


def floor_hint(name):
    """L'étage que le nom d'un switch annonce (« SW-ETAGE2 », « sw-floor-3 », « SW-2E », « SW-RDC »), sinon None."""
    s = str(name or "").lower()
    if _GROUND.search(s):
        return 0
    if _BASEMENT.search(s):
        return -1
    m = _FLOOR.search(s) or _ORDINAL.search(s)
    if m and int(m.group(1)) <= LEVELS[1]:
        return int(m.group(1))
    return None


def _natural(s):
    return [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", str(s or "").lower())]


def _net_of(n):
    """Le réseau d'un équipement : celui du modèle, sinon le /24 de son adresse."""
    if n.get("subnet"):
        return n["subnet"]
    try:
        return str(ipaddress.ip_network(f"{n.get('ip')}/24", strict=False))
    except (ValueError, TypeError):
        return None


def _rule(x):
    """Un réseau (10.10.50.0/24) ou une plage (10.10.0.10-10.10.0.40) : (texte rangé, version, début, fin), sinon None."""
    if not isinstance(x, str) or len(x) > 100:
        return None
    v = x.replace(" ", "").replace("\u2013", "-").replace("\u2014", "-")
    try:
        if "-" in v and "/" not in v:
            a, b = (ipaddress.ip_address(p) for p in v.split("-", 1))
            if a.version != b.version or int(a) > int(b):
                return None
            return f"{a}-{b}", a.version, int(a), int(b)
        net = ipaddress.ip_network(v, strict=False)
        return str(net), net.version, int(net.network_address), int(net.broadcast_address)
    except ValueError:
        return None


def _ip(n):
    try:
        a = ipaddress.ip_address(str(n.get("ip") or ""))
        return a.version, int(a)
    except ValueError:
        return None


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


# ---------------------------------------------------------------- les bâtiments et leurs équipements

def buildings(mdl, declared):
    """Les bâtiments à dessiner : les sites déclarés qui ont des équipements ; sans eux (installation toute neuve),
    les réseaux vus, sous le nom que leur donne le modèle."""
    count = {}
    for n in mdl.nodes.values():
        if n["role"] not in STRUCT and n.get("site") and n["role"] != "vm":
            count[n["site"]] = count.get(n["site"], 0) + 1
    names = [s for s in declared if count.get(s)]
    if not names:
        names = sorted((s for s in count if s), key=lambda s: (s == OTHER, _natural(s)))
    return [(s, count[s]) for s in names]


def _devices(mdl, site):
    return [n for n in mdl.nodes.values() if n.get("site") == site and n["role"] not in STRUCT and n["role"] != "vm"]


class _Site:
    """Ce qu'il faut savoir d'un bâtiment pour le ranger en étages."""

    def __init__(self, mdl, site):
        self.mdl = mdl
        self.devs = _devices(mdl, site)
        self.ids = {n["id"] for n in self.devs}
        self.switches = [n for n in self.devs if n["role"] in SWITCHY]
        self.sw_ids = {n["id"] for n in self.switches}
        self.up = {n["id"]: self.parent_switch(n) for n in self.devs}
        self.users = {}             # switch -> équipements d'utilisateurs branchés directement dessus
        for n in self.devs:
            if self.up[n["id"]] and _is_user(n):
                self.users[self.up[n["id"]]] = self.users.get(self.up[n["id"]], 0) + 1

    def serves(self, sid):
        """Un switch qui dessert au moins ACCESS_MIN équipements d'utilisateurs : il mérite son étage."""
        return self.users.get(sid, 0) >= ACCESS_MIN

    def parent_switch(self, n):
        """Le switch du bâtiment le plus proche au-dessus d'un équipement (sa prise), ou None."""
        p, seen = n.get("parent"), set()
        while p and p not in seen and len(seen) < 64:
            seen.add(p)
            if p in self.sw_ids:
                return p
            p = (self.mdl.nodes.get(p) or {}).get("parent")
        return None


def _is_infra(n):
    return n["category"] == "servers" or n["role"] in EDGE


def _is_user(n):
    return n["category"] in USERS and n["role"] not in SWITCHY


# ---------------------------------------------------------------- la proposition de l'assistant

def propose(mdl, site, nets=()):
    """Étages proposés : salle serveurs (switch cœur, serveurs, pare-feu), puis un étage par switch d'accès.
    Sans switch connu : un étage par réseau de postes. Les étages sont rangés du bas vers le haut."""
    s = _Site(mdl, site)
    if not s.devs:
        return {"floors": []}
    users = {sid: 0 for sid in s.sw_ids}
    infra = {sid: 0 for sid in s.sw_ids}
    subs = {sid: 0 for sid in s.sw_ids}
    for n in s.devs:
        up = s.up[n["id"]]
        if up is None:
            continue
        if n["role"] in SWITCHY:
            subs[up] += 1
        elif _is_infra(n):
            infra[up] += 1
        elif _is_user(n):
            users[up] += 1
    floors = []

    def floor(level, kind, infra_flag=False):
        f = next((x for x in floors if x["level"] == level), None)
        if f is None:
            f = {"id": f"f{len(floors)}", "name": None, "use": None, "kind": kind, "level": level,
                 "switches": [], "nets": [], "infra": infra_flag}
            floors.append(f)
        elif f["kind"] != kind:
            f["kind"] = "mixed"
        f["infra"] = f["infra"] or infra_flag
        return f

    by_id = {n["id"]: n for n in s.switches}
    core, access, small = [], [], []
    for sid, n in by_id.items():
        u, i = users[sid], infra[sid]
        name = str(n.get("name") or "").lower()
        if (i and i >= u) or (subs[sid] and u < ACCESS_MIN) or (_CORE.search(name) and u < 3 * ACCESS_MIN):
            core.append(sid)
        elif u >= ACCESS_MIN:
            access.append(sid)
        else:
            small.append(sid)
    # serveurs vus sans switch (site routé, pas de SNMP) : une salle serveurs seulement s'il y en a vraiment
    servers = sum(1 for n in s.devs if _is_infra(n) and n["role"] not in EDGE and s.up[n["id"]] is None)
    sw_floor = {}
    if s.switches:
        if access and (core or servers >= 2):
            hints = [h for h in (floor_hint(by_id[c]["name"]) for c in core) if h is not None and h <= 0]
            room = floor(min(hints) if hints else 0, "servers", True)
            for c in core:
                room["switches"].append(c)
                sw_floor[c] = room
        hinted = {}
        for a in access:
            h = floor_hint(by_id[a]["name"])
            if h is not None:
                hinted.setdefault(h, []).append(a)
        for h in sorted(hinted):
            f = floor(h, "offices")
            for a in sorted(hinted[h], key=lambda x: _natural(by_id[x]["name"])):
                f["switches"].append(a)
                sw_floor[a] = f
        nxt = max([f["level"] + 1 for f in floors] or [0])
        for a in sorted((a for a in access if a not in sw_floor), key=lambda x: _natural(by_id[x]["name"])):
            f = floor(nxt, "offices")
            f["switches"].append(a)
            sw_floor[a] = f
            nxt += 1
        if not floors:      # pas de switch d'accès : un seul étage, tout ensemble
            f = floor(0, "mixed", True)
            for c in core:
                f["switches"].append(c)
                sw_floor[c] = f
        # petits switchs (bureau, salle de réunion) : à l'étage de leur switch du dessus
        lowest = min(floors, key=lambda f: f["level"])
        for sid in sorted(small, key=lambda x: _natural(by_id[x]["name"])):
            p, seen = s.up.get(sid), set()
            while p and p not in sw_floor and p not in seen:
                seen.add(p)
                p = s.up.get(p)
            f = sw_floor.get(p) or next((x for x in floors if x["infra"]), lowest)
            f["switches"].append(sid)
            sw_floor[sid] = f
        if not any(f["infra"] for f in floors):
            lowest["infra"] = True
    # réseaux : ce qui n'est vu par aucun switch (téléphones et imprimantes d'un site routé…) suit son réseau
    seen_nets = {}
    for n in s.devs:
        net = _net_of(n)
        if net:
            seen_nets.setdefault(net, []).append(n)
    all_nets = list(dict.fromkeys([*nets, *sorted(seen_nets, key=_natural)]))
    if s.switches:
        for net in all_nets:
            votes = {}
            for n in seen_nets.get(net, []):
                f = _walk_floor(s, n, {sid: f["id"] for sid, f in sw_floor.items()})
                if f and _is_user(n):
                    votes[f] = votes.get(f, 0) + 1
            fid = max(votes, key=votes.get) if votes else max(floors, key=lambda f: (f["kind"] != "servers", -f["level"]))["id"]
            next(f for f in floors if f["id"] == fid)["nets"].append(net)
    else:
        office_nets = [net for net in all_nets if sum(1 for n in seen_nets.get(net, []) if n["category"] == "workstations") >= 1]
        has_infra = servers >= 2
        if len(office_nets) >= 2:
            if has_infra:
                floor(0, "servers", True)
            for net in office_nets:
                floor(len(floors), "offices")["nets"].append(net)
            rest = [net for net in all_nets if net not in office_nets]
            biggest = max((f for f in floors if f["nets"]), key=lambda f: len(seen_nets.get(f["nets"][0], [])))
            biggest["nets"].extend(rest)
        else:
            f = floor(0, "mixed" if has_infra else "offices", True)
            f["nets"].extend(all_nets)
    floors.sort(key=lambda f: f["level"])
    for i, f in enumerate(floors):
        f["id"] = f"f{i}"
    return {"floors": floors}


def _walk_floor(s, n, floor_of_switch):
    """Étage donné par la prise : le switch de l'équipement (ou lui-même s'il est un switch), en remontant.
    None : aucun switch placé au-dessus. False : un switch d'accès qui n'a pas encore d'étage (lui ou celui du dessus) ;
    ses équipements attendent qu'on le place, plutôt que d'être posés au mauvais étage."""
    if n["id"] in floor_of_switch:
        return floor_of_switch[n["id"]]
    if n["role"] in SWITCHY and s.serves(n["id"]):
        return False
    p, hops = s.up.get(n["id"]), 0
    while p and hops < 64:
        if p in floor_of_switch:
            return floor_of_switch[p]
        if s.serves(p):
            return False
        p, hops = s.up.get(p), hops + 1
    return None


def locate(mdl, site, plan):
    """{id d'équipement: (étage, pièce)} pour le plan donné (proposé ou enregistré) ; l'un ou l'autre peut être None.

    Dans l'ordre : la pièce où l'équipe l'a glissé ; sinon l'étage choisi à la main ou celui de sa prise (son switch),
    puis, dans cet étage, la pièce dont un réseau ou une plage le contient (la plus précise gagne) ; sans étage connu,
    la pièce qui le contient, où qu'elle soit ; sinon la salle serveurs, le réseau de l'étage, l'étage unique.
    Switchs, pare-feu et serveurs vont au local technique de leur étage, sauf si une plage d'adresses les envoie ailleurs ;
    un switch ou un pare-feu ne suit jamais le réseau d'un bureau (son adresse y est, pas lui)."""
    s = _Site(mdl, site)
    floors = plan.get("floors") or []
    fids = {f["id"] for f in floors}
    of_switch, of_net = {}, {}
    for f in floors:
        for sid in f.get("switches", []):
            if sid in s.sw_ids:
                of_switch.setdefault(sid, f["id"])
        for net in f.get("nets", []):
            of_net.setdefault(net, f["id"])
    infra_f = next((f["id"] for f in floors if f.get("infra")), None)
    single = floors[0]["id"] if len(floors) == 1 else None
    place = {k: v for k, v in (plan.get("place") or {}).items() if v in fids}
    rooms = [r for r in plan.get("rooms") or [] if r.get("floor") in fids]
    room_floor = {r["id"]: r["floor"] for r in rooms}
    manual = {k: v for k, v in (plan.get("room") or {}).items() if v in room_floor or v == ""}   # "" : hors des pièces
    rules, tech = [], {}
    for r in rooms:
        if r.get("kind") == "tech":
            tech.setdefault(r["floor"], r["id"])
        for x in r.get("nets") or []:
            p = _rule(x)
            if p:
                rules.append((p[3] - p[2], "-" in p[0], p[1], p[2], p[3], r))

    def match(n, fid, ranges=False):
        ip = _ip(n)
        if ip is None:
            return None
        best, only = None, ranges or n["role"] in GEAR
        for size, is_range, ver, lo, hi, r in rules:
            if (fid and r["floor"] != fid) or ver != ip[0] or not lo <= ip[1] <= hi or (only and not is_range):
                continue
            if best is None or size < best[0]:
                best = (size, r)
        return best[1] if best else None

    def room_in(n, fid):
        if n["role"] in GEAR or _is_infra(n):
            r = match(n, fid, True)
            if r:
                return r["id"]
            if tech.get(fid):
                return tech[fid]
        r = match(n, fid)
        return r["id"] if r else None

    out = {}
    for n in s.devs:
        nid = n["id"]
        if manual.get(nid):
            out[nid] = (room_floor[manual[nid]], manual[nid])
            continue
        fid = place.get(nid) or _walk_floor(s, n, of_switch)
        if fid is False:            # son switch attend qu'on lui donne un étage
            out[nid] = (None, None)
            continue
        if nid in manual:           # sorti des pièces à la main : à son étage, hors des pièces
            out[nid] = (fid or (infra_f if _is_infra(n) and infra_f else (of_net.get(_net_of(n)) or single)) or None, None)
            continue
        if fid:
            out[nid] = (fid, room_in(n, fid))
            continue
        r = match(n, None)
        if r:
            out[nid] = (r["floor"], r["id"])
            continue
        fid = infra_f if _is_infra(n) and infra_f else (of_net.get(_net_of(n)) or single)
        out[nid] = (fid or None, room_in(n, fid) if fid else None)
    return out


def assign(mdl, site, plan):
    """{id d'équipement: id d'étage ou None} pour le plan donné (proposé ou enregistré)."""
    return {k: v[0] for k, v in locate(mdl, site, plan).items()}


# ---------------------------------------------------------------- ce que reçoit l'interface

_KEEP = {"id", "name", "role", "cat", "status"}


def _lean(d):
    """Sans les champs vides : la vue est relue toutes les 20 s, et un grand bâtiment compte des milliers d'équipements."""
    return {k: v for k, v in d.items() if k in _KEEP or v not in (None, False, 0, "", [])}

def _worst(alerts):
    return max(alerts, key=lambda a: (SEV.get(a.get("severity"), 0), -(a.get("since") or 0)), default=None)


def view(mdl, site, declared, store, bps=None, now=None):
    """Le bâtiment demandé (ou le plus grand), ses étages et ses équipements, prêts à dessiner."""
    bps = bps or {}
    blds = buildings(mdl, declared)
    names = [b for b, _ in blds]
    if site not in names:
        site = max(blds, key=lambda b: b[1])[0] if blds else None
    out = {"site": site, "buildings": [], "floors": [], "rooms": [], "devices": [], "unplaced": [], "pending": [],
           "saved": False, "angle": 0, "size": None, "place": {}, "room": {}, "spot": {}, "nets": [], "netnames": {},
           "outside": [], "edge": None, "proposal": []}
    for name, _ in blds:
        saved = store.get(name)
        devs = _devices(mdl, name)
        out["buildings"].append({"name": name, "devices": len(devs), "postes": sum(1 for n in devs if n["category"] == "workstations"),
                                 "floors": len(saved["floors"]) if saved else None, "saved": bool(saved)})
    if not site:
        return out
    site_nets = next((s["subnets"] for s in getattr(mdl, "cfg", {}).get("sites", []) if s.get("name") == site), [])
    saved = store.get(site)
    plan = saved or propose(mdl, site, site_nets)
    spots = locate(mdl, site, plan)
    where = {k: v[0] for k, v in spots.items()}
    s = _Site(mdl, site)
    vms = {}
    for n in mdl.nodes.values():
        if n["role"] == "vm" and n.get("parent") in s.ids:
            vms.setdefault(n["parent"], []).append(n)
    floors = []
    for f in sorted(plan["floors"], key=lambda f: f["level"]):
        here = [n for n in s.devs if where.get(n["id"]) == f["id"]]
        floors.append(dict(f, switches=[x for x in f.get("switches", []) if x in s.sw_ids], count={
            "total": len(here), "postes": sum(1 for n in here if n["category"] == "workstations"),
            "down": sum(1 for n in here if n["status"] in ("down", "critical")),
            "warning": sum(1 for n in here if n["status"] == "warning")}))
    nets = list(dict.fromkeys([*site_nets, *sorted({_net_of(n) for n in s.devs if _net_of(n)}, key=_natural)]))
    names = (getattr(mdl, "cfg", None) or {}).get("subnet_names") or {}
    keep = saved or {}
    out.update(site=site, floors=floors, saved=bool(saved), angle=keep.get("angle", 0), size=keep.get("size"),
               rooms=keep.get("rooms", []), place=keep.get("place", {}), room=keep.get("room", {}), spot=keep.get("spot", {}),
               nets=nets, netnames={k: str(names[k])[:MAX_TEXT] for k in nets if names.get(k)})
    for n in s.devs:
        guests = vms.get(n["id"], [])
        bad = [v for v in guests if v["status"] in ("down", "critical", "warning")]
        alerts = list(n.get("alerts") or []) + [a for v in bad for a in v.get("alerts") or []]
        w = _worst(alerts)
        since = min((a["since"] for a in alerts if a.get("since")), default=None)
        down = n["status"] in ("down", "critical") or any(v["status"] in ("down", "critical") for v in bad)
        alarm = "down" if down or (w and w.get("severity") == "critical") else \
            "warning" if n["status"] == "warning" or bad or (w and w.get("severity") == "warning") else None
        out["devices"].append(_lean({
            "id": n["id"], "alarm": alarm, "name": n.get("name"), "role": n["role"], "cat": n["category"], "status": n["status"],
            "ip": n.get("ip"), "net": _net_of(n), "floor": where.get(n["id"]), "room": spots[n["id"]][1], "sw": s.up[n["id"]],
            "port": n.get("link") if n.get("link_kind") == "switch" else None, "bps": bps.get(n["id"]),
            "alerts": len(alerts), "sev": w.get("severity") if w else None, "summary": (w.get("summary") or w.get("name")) if w else None,
            "since": since, "vms": len(guests), "vms_on": sum(1 for v in guests if v["status"] not in ("off", "absent")),
            "vms_bad": [{"id": v["id"], "name": v.get("name"), "status": v["status"]} for v in bad][:8], "new": bool(n.get("new"))}))
        if n["role"] in SWITCHY:
            par = mdl.nodes.get(n.get("parent") or "")
            if par and par["id"] not in s.ids and par["role"] in SWITCHY:
                out["outside"].append({"switch": n["id"], "to": par.get("name"), "site": par.get("site"), "port": n.get("link"),
                                       "bps": bps.get(n["id"]), "status": par["status"]})
        if n["role"] in EDGE and (out["edge"] is None or n["role"] == "firewall"):
            out["edge"] = {"id": n["id"], "name": n.get("name"), "status": n["status"], "floor": where.get(n["id"])}
    out["unplaced"] = [n["id"] for n in s.devs if not where.get(n["id"])]
    placed_sw = {x for f in plan["floors"] for x in f.get("switches", [])}
    out["pending"] = [n["id"] for n in s.switches if n["id"] not in placed_sw and s.serves(n["id"])]
    inet = mdl.nodes.get("internet") or {}
    isp = next((n for n in mdl.nodes.values() if n["role"] == "isp" and n.get("latency_ms") is not None), None)
    out["internet"] = {"status": inet.get("status"), "latency_ms": (isp or inet).get("latency_ms")}
    out["proposal"] = propose(mdl, site, site_nets)["floors"] if saved else plan["floors"]
    return out


def floor_of(mdl, site, nid, store):
    """L'étage d'un équipement, pour sa fiche : seulement quand l'équipe a enregistré les étages de ce bâtiment
    (une proposition jamais vérifiée n'a pas à apparaître ailleurs que dans la vue Bâtiment)."""
    plan = store.get(site) if site else None
    if not plan:
        return None
    fid, rid = locate(mdl, site, plan).get(nid, (None, None))
    f = next((x for x in plan["floors"] if x["id"] == fid), None)
    r = next((x for x in plan.get("rooms") or [] if x["id"] == rid), None)
    return dict({k: f.get(k) for k in ("id", "level", "name", "use", "kind")}, room=r and r.get("name")) if f else None


def ids(mdl, site):
    """(switchs, équipements) d'un bâtiment : ce qu'un plan enregistré peut désigner."""
    devs = _devices(mdl, site)
    return {n["id"] for n in devs if n["role"] in SWITCHY}, {n["id"] for n in devs}


# ---------------------------------------------------------------- enregistrement

def _text(v):
    """Texte court affiché (nom d'étage, usage) ; None = texte par défaut, dans la langue de chacun ; False = refusé."""
    if v is None:
        return None
    if not isinstance(v, str):
        return False
    v = _CTRL.sub("", v).strip()
    return v[:MAX_TEXT] or None


def clean(body, switches=None, nodes=None):
    """Plan envoyé par l'interface, vérifié : (plan, None) ou (None, raison). switches / nodes : identifiants connus
    (un switch ou un équipement disparu est simplement oublié)."""
    floors = body.get("floors")
    if not isinstance(floors, list) or not 1 <= len(floors) <= MAX_FLOORS:
        return None, f"floors: 1 to {MAX_FLOORS}"
    out, ids, levels, taken = [], set(), set(), set()
    for f in floors:
        if not isinstance(f, dict):
            return None, "each floor is an object"
        fid = f.get("id")
        if not isinstance(fid, str) or not _ID.match(fid) or fid in ids:
            return None, "floor id: a-z, 0-9 and -, unique"
        ids.add(fid)
        name, use = _text(f.get("name")), _text(f.get("use"))
        if name is False or use is False:
            return None, f"name and use: text, up to {MAX_TEXT} characters"
        level = f.get("level")
        if not isinstance(level, int) or isinstance(level, bool) or not LEVELS[0] <= level <= LEVELS[1] or level in levels:
            return None, f"level: a whole number from {LEVELS[0]} to {LEVELS[1]}, one floor per level"
        levels.add(level)
        sws, nets = f.get("switches") or [], f.get("nets") or []
        if (not isinstance(sws, list) or len(sws) > MAX_SWITCHES
                or not all(isinstance(x, str) and 0 < len(x) <= 200 for x in sws)):
            return None, "switches: a list of switch ids"
        if not isinstance(nets, list) or len(nets) > MAX_NETS:
            return None, "nets: a list of networks"
        clean_nets = []
        for x in nets:
            try:
                clean_nets.append(str(ipaddress.ip_network(str(x), strict=False)) if isinstance(x, str) and len(x) <= 50 else None)
            except ValueError:
                clean_nets.append(None)
            if clean_nets[-1] is None:
                return None, "nets: networks like 10.10.1.0/24"
        if not isinstance(f.get("infra", False), bool):
            return None, "infra: true or false"
        mine = [x for x in dict.fromkeys(sws) if x not in taken and (switches is None or x in switches)]
        taken.update(mine)
        out.append({"id": fid, "name": name, "use": use, "kind": f.get("kind") if f.get("kind") in KINDS else "mixed",
                    "level": level, "switches": mine, "nets": list(dict.fromkeys(clean_nets)), "infra": f.get("infra", False)})
    place = body.get("place")
    place = {} if place is None else place
    if not isinstance(place, dict) or len(place) > MAX_ITEMS:
        return None, "place: {device id: floor id}"
    if not all(isinstance(k, str) and len(k) <= 200 and v in ids for k, v in place.items()):
        return None, "place: {device id: floor id}"
    rooms, why = _clean_rooms(body.get("rooms"), ids)
    if why:
        return None, why
    rids = {r["id"] for r in rooms}
    size = body.get("size")
    if size is not None:
        if not isinstance(size, list) or len(size) != 2 or not all(_num(v) and MIN_SIZE <= v <= UNITS for v in size):
            return None, f"size: [width, depth], each from {MIN_SIZE} to {UNITS}"
        size = [int(round(v)) for v in size]
    room = body.get("room")
    room = {} if room is None else room
    if (not isinstance(room, dict) or len(room) > MAX_ITEMS
            or not all(isinstance(k, str) and len(k) <= 200 and (v in rids or v == "") for k, v in room.items())):
        return None, "room: {device id: room id, or \"\" for outside the rooms}"
    spot = body.get("spot")
    spot = {} if spot is None else spot
    if not isinstance(spot, dict) or len(spot) > MAX_ITEMS:
        return None, "spot: {device id: [x, y, room or floor id]}"
    for k, v in spot.items():
        if (not isinstance(k, str) or len(k) > 200 or not isinstance(v, list) or len(v) != 3
                or not all(_num(c) and 0 <= c <= UNITS for c in v[:2]) or v[2] not in rids | ids):
            return None, f"spot: {{device id: [x, y, room or floor id]}}, x and y from 0 to {UNITS}"
    angle = body.get("angle", 0)
    if angle not in ANGLES or isinstance(angle, bool):
        return None, "angle: 0, 90, 180 or 270"
    known = (lambda k: True) if nodes is None else (lambda k: k in nodes)
    return {"floors": sorted(out, key=lambda f: f["level"]), "rooms": rooms, "size": size,
            "place": {k: v for k, v in place.items() if known(k)}, "room": {k: v for k, v in room.items() if known(k)},
            "spot": {k: [int(round(v[0])), int(round(v[1])), v[2]] for k, v in spot.items() if known(k)},
            "angle": angle, "at": int(time.time())}, None


def _clean_rooms(rooms, floor_ids):
    """Les pièces envoyées par l'interface : (pièces, None) ou (None, raison)."""
    rooms = [] if rooms is None else rooms
    if not isinstance(rooms, list) or len(rooms) > MAX_ROOMS:
        return None, f"rooms: up to {MAX_ROOMS}"
    out, seen = [], set()
    for r in rooms:
        if not isinstance(r, dict):
            return None, "each room is an object"
        rid = r.get("id")
        if not isinstance(rid, str) or not _ID.match(rid) or rid in seen or rid in floor_ids:
            return None, "room id: a-z, 0-9 and -, unique, not a floor id"
        seen.add(rid)
        if r.get("floor") not in floor_ids:
            return None, "room floor: one of the floors"
        name = _text(r.get("name"))
        if name is False:
            return None, f"room name: text, up to {MAX_TEXT} characters"
        if r.get("kind", "office") not in ROOM_KINDS:
            return None, "room kind: office, open, meeting or tech"
        geo = [r.get(k) for k in ("x", "y", "w", "d")]
        if not all(_num(v) for v in geo):
            return None, "room x, y, w, d: numbers"
        x, y, w, d = (int(round(v)) for v in geo)
        if not (0 <= x <= UNITS and 0 <= y <= UNITS and MIN_ROOM <= w <= UNITS and MIN_ROOM <= d <= UNITS):
            return None, f"room x, y from 0 to {UNITS}; w, d from {MIN_ROOM} to {UNITS}"
        nets = r.get("nets") or []
        if not isinstance(nets, list) or len(nets) > MAX_RULES:
            return None, f"room nets: a list of up to {MAX_RULES}"
        rules = [_rule(v) for v in nets]
        if not all(rules):
            return None, "room nets: networks like 10.10.50.0/24 or ranges like 10.10.0.10-10.10.0.40"
        out.append({"id": rid, "floor": r["floor"], "name": name, "kind": r.get("kind", "office"),
                    "x": x, "y": y, "w": w, "d": d, "nets": list(dict.fromkeys(p[0] for p in rules))})
    if sum(len(r["nets"]) for r in out) > MAX_ALL_RULES:
        return None, f"rooms: up to {MAX_ALL_RULES} networks and ranges in all"
    return out, None


class Store:
    """Les plans enregistrés, un par bâtiment, dans data/building.json."""

    def __init__(self, path):
        self.path = Path(path)
        self.lock = threading.Lock()
        self.data = {}
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            for k, v in ((raw or {}).get("sites") or {}).items() if isinstance(raw, dict) else ():
                plan, _ = clean(v) if isinstance(v, dict) else (None, None)
                if plan and isinstance(k, str):
                    plan["at"] = v.get("at") if isinstance(v.get("at"), int) else plan["at"]
                    self.data[k[:100]] = plan
        except (OSError, ValueError, AttributeError):
            pass

    def _save(self):
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps({"version": 2, "sites": self.data}, ensure_ascii=False), encoding="utf-8")
            tmp.replace(self.path)
        except OSError:
            pass

    def get(self, site):
        with self.lock:
            plan = self.data.get(site)
            return json.loads(json.dumps(plan)) if plan else None

    def put(self, site, plan):
        with self.lock:
            self.data[str(site)[:100]] = plan
            if len(self.data) > MAX_SITES:
                for k in sorted(self.data, key=lambda k: self.data[k].get("at", 0))[: len(self.data) - MAX_SITES]:
                    del self.data[k]
            self._save()

    def reset(self, site):
        with self.lock:
            if self.data.pop(site, None) is not None:
                self._save()


class Preview:
    """Le plan en cours de modification, montré sans être enregistré ; les autres bâtiments restent tels quels."""

    def __init__(self, store, site, plan):
        self.store, self.site, self.plan = store, site, plan

    def get(self, site):
        return json.loads(json.dumps(self.plan)) if site == self.site else self.store.get(site)
