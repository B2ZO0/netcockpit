"""Rapport de compatibilité (./setup.sh --report) : ce que NetCockpit a reconnu, prêt à coller dans un ticket public.

Seulement des marques, des versions et des nombres. Ni adresse, ni nom de machine, de réseau ou de bâtiment, ni texte libre venu
d'un équipement : une description SNMP peut contenir un nom ou un lieu, elle n'est jamais recopiée, seule la marque reconnue l'est."""
import json
import os
import re
import sys
import urllib.request
from collections import Counter

import brands

NET_ROLES = ("switch", "network", "firewall", "router", "gateway", "wifi")
KIND = {"switch": "switch", "network": "switch", "firewall": "firewall", "router": "router", "gateway": "router", "wifi": "access point",
        "nas": "NAS", "printer": "printer", "camera": "camera", "phone": "phone"}
VERSION = re.compile(r"(?:VMware )?(ESXi|vCenter(?: Server)?|Proxmox VE|pve-manager)[ /]v?(\d+(?:\.\d+){0,3})", re.I)


def version_of(text):
    """« VMware ESXi 8.0.3 build-24022510 » -> « ESXi 8.0.3 ». Rien d'autre n'est recopié."""
    m = VERSION.search(str(text or ""))
    return f"{m.group(1)} {m.group(2)}" if m else None


def collect(mdl, virt, snmp_devices, feats, light=False):
    """Données du rapport, depuis le modèle du cockpit."""
    hyp = Counter(version_of(h.get("version")) or ("Proxmox VE" if h.get("source") == "proxmox" else "unknown version") for h in (virt or {}).get("hosts") or [])
    read = {d["ip"]: d for d in snmp_devices or []}
    gear = {}
    for n in mdl.nodes.values():
        kind = KIND.get(n["role"])
        if not kind:
            continue
        d = read.get(n.get("ip")) if n["role"] in NET_ROLES else None
        info = brands.identify(n.get("vendor"), d and d.get("descr"), d and d.get("oid"))
        g = gear.setdefault((kind, brands.label(info) or "unknown brand"), Counter())
        g["seen"] += 1
        if d:
            g["snmp"] += 1
            g["ports"] += len(d["ports"])
            g["neighbours"] += sum(len(p["neighbors"]) for p in d["ports"])
            g["macs"] += sum(len(p["macs"]) for p in d["ports"])
    agents = Counter("Windows" if "win" in str(n.get("agent_os") or n.get("os") or "").lower() else "Linux" for n in mdl.nodes.values() if n.get("agent"))
    return {"light": light, "devices": sum(1 for n in mdl.nodes.values() if n["role"] not in ("subnet", "site", "internet", "isp")),
            "networks": sum(1 for n in mdl.nodes.values() if n["role"] == "subnet"),
            "hypervisors": dict(hyp), "vms": len((virt or {}).get("vms") or []), "virt_up": (virt or {}).get("up"),
            "gear": [dict(v, kind=k, brand=b) for (k, b), v in sorted(gear.items(), key=lambda x: (x[0][0] not in ("switch", "firewall", "router"), x[0]))],
            "agents": dict(agents), "zabbix": bool(feats.get("zabbix")), "snmp": bool(feats.get("snmp")), "unifi": bool(feats.get("unifi")), "unifi_up": bool((feats.get("unifi") or {}).get("up")) if isinstance(feats.get("unifi"), dict) else True, "ai": bool(feats.get("ai"))}


def markdown(d, host):
    """host : lignes « clé: valeur » données par setup.sh (version, système, Docker, mémoire)."""
    yes = lambda v: "yes" if v else "no"
    out = ["### NetCockpit compatibility report", "", "Brands, versions and counts only: no address, no name.", ""]
    out += [f"- {k}: {v}" for k, v in host]
    out.append(f"- Install: {'light' if d['light'] else 'full'} · Zabbix: {yes(d['zabbix'])} · SNMP: {yes(d['snmp'])} · UniFi: {yes(d.get('unifi')) + ('' if d.get('unifi_up', True) or not d.get('unifi') else ' (not connected)')} · AI: {yes(d['ai'])}")
    out.append(f"- Network: {d['devices']} devices in {d['networks']} networks")
    if d["hypervisors"]:
        out.append("- Hypervisors: " + ", ".join(f"{n} × {v}" for v, n in sorted(d["hypervisors"].items())) + f" · {d['vms']} VMs" + ("" if d["virt_up"] else " · connection in error"))
    if d["agents"]:
        out.append("- Agents: " + ", ".join(f"{n} {v}" for v, n in sorted(d["agents"].items())))
    if d["gear"]:
        out += ["", "| Kind | Brand and system | Seen | Read over SNMP | Ports | Neighbours | MAC addresses |", "|---|---|---|---|---|---|---|"]
        out += [f"| {g['kind']} | {g['brand']} | {g['seen']} | {g.get('snmp', 0)} | {g.get('ports', 0)} | {g.get('neighbours', 0)} | {g.get('macs', 0)} |" for g in d["gear"]]
    return "\n".join(out) + "\n"


def main():
    host = [tuple(a.split("=", 1)) for a in sys.argv[1:] if "=" in a]
    req = urllib.request.Request(f"http://127.0.0.1:{os.environ.get('COCKPIT_PORT', '8088')}/api/report",
                                 headers={"Authorization": f"Bearer {os.environ.get('COCKPIT_METRICS_KEY', '')}"})
    with urllib.request.urlopen(req, timeout=30) as r:  # nosec B310 - the cockpit itself, on this machine
        print(markdown(json.load(r), host))


if __name__ == "__main__":
    main()
