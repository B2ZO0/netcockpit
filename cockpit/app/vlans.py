"""VLAN et inter-VLAN, lus en SNMP sur les switchs, routeurs et pare-feu (lecture seule).

- read()  : ce qu'un équipement dit de ses VLAN (nom, port sans étiquette, ports étiquetés) et de ses adresses de routage ;
- view()  : l'écran « VLAN » : chaque VLAN, son réseau, sa passerelle, où il passe, et les liaisons mal réglées des deux côtés.

Le routage dit par où deux réseaux se parlent, pas ce que le pare-feu laisse passer : ses règles ne se lisent pas en SNMP."""
import ipaddress
import re
from collections import Counter

OID = {
    "qName": ".1.3.6.1.2.1.17.7.1.4.3.1.1",
    "qEgress": ".1.3.6.1.2.1.17.7.1.4.2.1.4",             # état courant : index temps.VLAN
    "qUntagged": ".1.3.6.1.2.1.17.7.1.4.2.1.5",
    "qStaticEgress": ".1.3.6.1.2.1.17.7.1.4.3.1.2",       # réglage : index VLAN
    "qStaticUntagged": ".1.3.6.1.2.1.17.7.1.4.3.1.4",
    "qPvid": ".1.3.6.1.2.1.17.7.1.4.5.1.1",
    "vtpName": ".1.3.6.1.4.1.9.9.46.1.3.1.1.4",
    "vmVlan": ".1.3.6.1.4.1.9.9.68.1.2.2.1.2",
    "trunkStatus": ".1.3.6.1.4.1.9.9.46.1.6.1.1.14",
    "trunkNative": ".1.3.6.1.4.1.9.9.46.1.6.1.1.5",
    "trunkVlans": ".1.3.6.1.4.1.9.9.46.1.6.1.1.4",
    "trunkVlans2k": ".1.3.6.1.4.1.9.9.46.1.6.1.1.17",
    "trunkVlans3k": ".1.3.6.1.4.1.9.9.46.1.6.1.1.18",
    "trunkVlans4k": ".1.3.6.1.4.1.9.9.46.1.6.1.1.19",
    "ipForwarding": ".1.3.6.1.2.1.4.1.0",
    "ipIfIndex": ".1.3.6.1.2.1.4.20.1.2",
    "ipMask": ".1.3.6.1.2.1.4.20.1.3",
}
GEAR = ("switch", "network", "firewall", "router", "gateway")
MAX_VLANS = 512
# « Vl10 », « vlan10 », « Vlan-interface10 », « irb.10 », « port1.10 », « bond0.20 »
IFACE = re.compile(r"^(?:vl(?:an)?(?:if)?[-_ ]?(?:interface)?[-_ ]?|irb\.|[a-z][\w/-]*[._])0*(\d{1,4})$", re.I)


def vid(v):
    v = str(v).strip()
    n = int(v) if v.isdigit() and len(v) < 6 else 0
    return n if 0 < n < 4095 else None


def bits(hexa, first=1):
    """« 80 01 » -> {1, 16} : une liste de ports (ou de VLAN, first=0) où chaque bit est un numéro, le plus fort d'abord."""
    raw = [x for x in re.split(r"[\s:]+", str(hexa or "").strip()) if re.fullmatch(r"[0-9A-Fa-f]{2}", x)]
    return {i * 8 + j + first for i, x in enumerate(raw[:1024]) for j in range(8) if int(x, 16) & (0x80 >> j)}


def iface_vlan(name, names):
    """VLAN d'une interface de routage : son numéro dans le nom, sinon le VLAN qui porte ce nom (HPE Aruba)."""
    m = IFACE.match(str(name or "").strip())
    if m and vid(m[1]):
        return int(m[1])
    return next((v for v, n in names.items() if n and n.lower() == str(name or "").strip().lower()), None)


def _cisco(walk):
    names = {vid(k.split(".")[-1]): v for k, v in walk(OID["vtpName"]).items()}
    names = {v: n for v, n in names.items() if v and not 1002 <= v <= 1005}
    if not names:
        return {}, {}, {}
    untagged, tagged = {i: vid(v) for i, v in walk(OID["vmVlan"]).items() if vid(v)}, {}
    trunks = [i for i, v in walk(OID["trunkStatus"]).items() if v.startswith(("1", "trunking"))]
    if trunks:
        native = walk(OID["trunkNative"])
        allowed = [(walk(OID[k], octets=True), n * 1024) for n, k in enumerate(("trunkVlans", "trunkVlans2k", "trunkVlans3k", "trunkVlans4k"))]
        for i in trunks:
            carried = set().union(*(bits(t.get(i), base) for t, base in allowed)) & set(names)       # « tous » par défaut : ceux qui existent
            untagged[i] = vid(native.get(i, "")) or 1
            tagged[i] = carried - {untagged[i]}
    return names, untagged, tagged


def _standard(walk):
    """Q-BRIDGE (802.1Q), la méthode commune ; les ports y sont des numéros de port du pont."""
    names = {vid(k): v for k, v in walk(OID["qName"]).items() if vid(k)}
    pvid = {b: vid(v) for b, v in walk(OID["qPvid"]).items() if vid(v)}
    member, plain = {}, {}
    for now, fixed, into in (("qEgress", "qStaticEgress", member), ("qUntagged", "qStaticUntagged", plain)):
        rows = walk(OID[now], octets=True) or walk(OID[fixed], octets=True)
        for k, v in rows.items():
            n = vid(k.split(".")[-1])
            if n:
                for b in bits(v):
                    into.setdefault(str(b), set()).add(n)
    untagged, tagged = {}, {}
    for b in set(pvid) | set(member):
        inside, bare = member.get(b), plain.get(b, set())
        p = pvid.get(b)
        if inside is None:
            if not member and p:                             # le switch ne donne pas la liste des ports : le VLAN du port seulement
                untagged[b] = p
            continue
        own = p if p in bare else min(bare) if bare else None
        if own:
            untagged[b] = own
        if inside - bare:
            tagged[b] = inside - bare
    for n in set(untagged.values()).union(*tagged.values()):
        names.setdefault(n, "")
    return names, untagged, tagged


def read(walk, ports, phys, base, cisco):
    """walk(oid, octets=False). ports, phys, base : ceux de snmp.poll_device. Complète chaque port (vlan, tagged) et rend
    {"vlans": {numéro: nom}, "routing": bool, "nets": [{ip, net, vlan, iface}]}."""
    names, untagged, tagged = _cisco(walk) if cisco else ({}, {}, {})
    if not names:
        names, u, g = _standard(walk)
        where = lambda b: base.get(b, b)
        untagged, tagged = {where(b): v for b, v in u.items()}, {where(b): v for b, v in g.items()}
    for i in set(untagged) | set(tagged):
        p = ports.get(phys.get(i, i))
        if p:
            p["vlan"], p["tagged"] = untagged.get(i), sorted(tagged.get(i, ()))[:MAX_VLANS]
    nets = []
    masks = walk(OID["ipMask"])
    for ip, i in walk(OID["ipIfIndex"]).items():
        try:
            net = ipaddress.IPv4Interface(f"{ip}/{masks[ip]}").network
        except (KeyError, ValueError):
            continue
        if net.prefixlen in (0, 32) or net.is_loopback or net.is_link_local:
            continue
        name = (ports.get(i) or {}).get("name")
        nets.append({"ip": ip, "net": str(net), "vlan": iface_vlan(name, names), "iface": name})
    names = {v: str(n)[:40] for v, n in sorted(names.items())[:MAX_VLANS]}
    return {"vlans": names, "nets": nets[:MAX_VLANS], "routing": walk(OID["ipForwarding"]).get("", "").startswith(("1", "forwarding"))}


# ---------------------------------------------------------------- vue

def port_vlans(p):
    return ({p["vlan"]} if p.get("vlan") else set()) | set(p.get("tagged") or ())


def of_device(m, n):
    """VLAN d'un équipement : celui du port où il est branché. Rien derrière un petit switch non géré ou un port étiqueté."""
    if n.get("link_kind") != "switch" or n["role"] in GEAR:
        return None
    p = (m.switch_ports.get(n.get("parent")) or {}).get(n.get("link")) or {}
    return p.get("vlan")


def name_of(m, sid, v):
    """Nom donné à ce VLAN par ce switch."""
    return next((d["vlans"].get(v) for s, d in getattr(m, "vlan_sources", ()) if s == sid and d.get("vlans")), None) or None


def links(m, read_ids):
    """Liaisons entre deux switchs qui donnent leurs VLAN, avec un seul port de chaque côté (un agrégat ne se compare pas ainsi)."""
    ends = {}
    for sid in read_ids:
        for name, p in m.switch_ports.get(sid, {}).items():
            for other in p["devices"]:
                if other in read_ids and other != sid:
                    ends.setdefault((sid, other), []).append((name, p))
    for (a, b), pa in ends.items():
        pb = ends.get((b, a))
        if a < b and pb and len(pa) == len(pb) == 1:
            yield a, pa[0], b, pb[0]


def mismatches(m, read_ids, known):
    out = []
    for a, (na, pa), b, (nb, pb) in links(m, read_ids):
        va, vb = port_vlans(pa), port_vlans(pb)
        if not va or not vb:
            continue
        side = lambda s, name: {"id": s, "name": m.nodes[s]["name"], "port": name}
        if pa.get("vlan") and pb.get("vlan") and pa["vlan"] != pb["vlan"]:
            out.append({"kind": "native", "a": side(a, na), "b": side(b, nb), "va": pa["vlan"], "vb": pb["vlan"]})
        for v in sorted(va ^ vb):
            if v in (pa.get("vlan"), pb.get("vlan")) or v not in known[a] or v not in known[b]:
                continue                                     # un VLAN que l'autre switch ne connaît pas s'arrête là exprès
            on, off = ((a, na), (b, nb)) if v in va else ((b, nb), (a, na))
            out.append({"kind": "missing", "vlan": v, "a": side(*on), "b": side(*off)})
    return out[:50]


def view(m, site=None):
    """Tout l'écran VLAN, à partir des équipements déjà lus (m.vlan_sources : [(nœud, lecture SNMP)])."""
    src = [(sid, d) for sid, d in m.vlan_sources if sid in m.nodes and (d.get("vlans") or d.get("nets"))]
    known = {sid: set(d.get("vlans") or ()) for sid, d in src}
    here = [(sid, d) for sid, d in src if not site or m.nodes[sid].get("site") == site]
    names_of = m.cfg.get("subnet_names") or {}
    info = {}

    def get(v):
        return info.setdefault(v, {"id": v, "names": Counter(), "switches": [], "nets": {}, "devices": {}, "seen": Counter()})
    for sid, d in here:
        ports = m.switch_ports.get(sid, {})
        for v, name in (d.get("vlans") or {}).items():
            access = [n for n, p in ports.items() if p.get("vlan") == v]
            tagged = [n for n, p in ports.items() if v in (p.get("tagged") or ())]
            e = get(int(v))
            if name and not re.fullmatch(r"vlan[ _-]?0*\d+", name, re.I):
                e["names"][name] += 1
            e["switches"].append({"id": sid, "name": m.nodes[sid]["name"], "access": len(access), "used": sum(1 for n in access if ports[n].get("up")), "tagged": tagged[:12]})
    for n in m.nodes.values():
        v = of_device(m, n)
        if v in info and (not site or n.get("site") == site):
            info[v]["devices"][n["id"]] = n
            if n.get("subnet"):
                info[v]["seen"][n["subnet"]] += 1
    routers = []
    for sid, d in here:
        n = m.nodes[sid]
        nets = [dict(x) for x in d.get("nets") or []]
        for x in nets:
            if x["vlan"] is None:                            # port de pare-feu sans numéro : le VLAN dont les appareils sont de ce réseau
                x["vlan"] = next((v for v, e in info.items() if e["seen"] and e["seen"].most_common(1)[0][0] == x["net"]), None)
        if d.get("routing") and len({x["net"] for x in nets}) > 1:
            routers.append({"id": sid, "name": n["name"], "ip": n.get("ip"), "role": n["role"], "status": n.get("status"),
                            "nets": [dict(x, name=names_of.get(x["net"])) for x in nets]})
            for x in nets:
                if x["vlan"]:
                    get(x["vlan"])["nets"][x["net"]] = {"net": x["net"], "gateway": x["ip"], "router": sid, "guess": False}
    out = []
    for v, e in sorted(info.items()):
        if not e["nets"] and e["seen"]:                      # passerelle non lue : le réseau de la plupart des appareils
            net, k = e["seen"].most_common(1)[0]
            if k >= 2 and k >= 0.6 * sum(e["seen"].values()):
                e["nets"][net] = {"net": net, "gateway": None, "router": None, "guess": True}
        nets = list(e["nets"].values())
        name = e["names"].most_common(1)[0][0] if e["names"] else next((names_of[x["net"]] for x in nets if names_of.get(x["net"])), "")
        devs = sorted(e["devices"].values(), key=lambda n: (n["category"], str(n["name"]).lower()))
        out.append({"id": v, "name": name, "nets": nets, "switches": e["switches"], "count": len(devs),
                    "down": sum(1 for n in devs if n.get("status") in ("down", "critical")),
                    "devices": [{"id": n["id"], "name": n["name"], "ip": n.get("ip"), "role": n["role"], "status": n.get("status")} for n in devs[:200]]})
    bad = [x for x in mismatches(m, set(known), known) if not site or site in (m.nodes[x["a"]["id"]].get("site"), m.nodes[x["b"]["id"]].get("site"))]
    return {"vlans": out, "routers": routers, "mismatches": bad, "read": len(here)}
