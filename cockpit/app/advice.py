"""Points à corriger, tirés de ce que NetCockpit sait déjà : aucun test d'intrusion, aucun mot de passe essayé, rien de plus
envoyé sur le réseau. Telnet ouvert, administration sans HTTPS, systèmes sans mises à jour de sécurité, communauté SNMP
par défaut, VLAN mal réglés entre deux switchs, VM dans aucune sauvegarde, cockpit sans mot de passe."""
import re
import time
from datetime import date

import vlans

ADMIN = ("switch", "network", "firewall", "router", "gateway", "wifi", "nas", "ups")
SOON = 365
# Fin des mises à jour de sécurité publiées par l'éditeur (hors contrats payants). Le premier qui correspond.
ENDS = [(re.compile(rx, re.I), name, date(*d)) for rx, name, d in (
    (r"windows server 2003", "Windows Server 2003", (2015, 7, 14)),
    (r"windows server 2008", "Windows Server 2008", (2020, 1, 14)),
    (r"windows server 2012", "Windows Server 2012", (2023, 10, 10)),
    (r"windows server 2016", "Windows Server 2016", (2027, 1, 12)),
    (r"windows xp", "Windows XP", (2014, 4, 8)),
    (r"windows 7\b", "Windows 7", (2020, 1, 14)),
    (r"windows 8(?:\.1)?\b", "Windows 8.1", (2023, 1, 10)),
    (r"windows 10\b(?!.*(?:ltsc|ltsb|iot))", "Windows 10", (2025, 10, 14)),
    (r"esxi 5\.", "ESXi 5", (2018, 9, 19)),
    (r"esxi 6\.0", "ESXi 6.0", (2020, 3, 12)),
    (r"esxi 6\.", "ESXi 6.5 / 6.7", (2022, 10, 15)),
    (r"esxi 7\.", "ESXi 7.0", (2025, 10, 2)),
    (r"esxi 8\.", "ESXi 8.0", (2027, 10, 11)),
    (r"proxmox ve 6", "Proxmox VE 6", (2022, 9, 30)),
    (r"proxmox ve 7", "Proxmox VE 7", (2024, 7, 31)),
    (r"proxmox ve 8", "Proxmox VE 8", (2026, 8, 31)),
    (r"debian.*\b8\b", "Debian 8", (2020, 6, 30)),
    (r"debian.*\b9\b", "Debian 9", (2022, 6, 30)),
    (r"debian.*\b10\b", "Debian 10", (2024, 6, 30)),
    (r"debian.*\b11\b", "Debian 11", (2026, 8, 31)),
    (r"ubuntu.*\b16\.04", "Ubuntu 16.04", (2021, 4, 30)),
    (r"ubuntu.*\b18\.04", "Ubuntu 18.04", (2023, 5, 31)),
    (r"ubuntu.*\b20\.04", "Ubuntu 20.04", (2025, 5, 31)),
    (r"centos.*\b6\b", "CentOS 6", (2020, 11, 30)),
    (r"centos.*\b7\b", "CentOS 7", (2024, 6, 30)),
    (r"centos.*\b8\b", "CentOS 8", (2021, 12, 31)),
)]
# « Windows Server 2016 or later », « Windows 10 / Server 2016-2019 » : l'hyperviseur dit une famille, pas une version
VAGUE = re.compile(r"or later|ou ultérieur| / |2016-2019", re.I)
ORDER = {"warn": 0, "info": 1}


def end_of(os_name):
    """(nom, date de fin) du système, ou None si on ne sait pas."""
    s = str(os_name or "")
    if not s or VAGUE.search(s):
        return None
    return next(((name, end) for rx, name, end in ENDS if rx.search(s)), None)


def build(m, cfg, ports, backups=(), password=True, site=None, now=None):
    """ports : {ip: ports ouverts vus au scan}. Rend la liste des points, les plus importants d'abord."""
    today = date.fromtimestamp(now or time.time())
    nodes = [n for n in m.nodes.values() if n["role"] not in ("subnet", "site", "internet", "isp") and (not site or n.get("site") == site)]
    who = lambda n, what="": {"id": n["id"], "name": n["name"], "ip": n.get("ip"), "role": n["role"], "what": what}
    items = []

    def add(kind, level, devices, **kw):
        if devices:
            items.append(dict({"id": kind + (f":{kw['name']}" if kw.get("name") else ""), "kind": kind, "level": level, "count": len(devices), "devices": devices[:100]}, **kw))
    live = [n for n in nodes if n.get("ip") and n.get("status") not in ("absent", "off")]
    open_ = lambda n: set(ports.get(n["ip"]) or ())
    add("telnet", "warn", [who(n) for n in live if 23 in open_(n)])
    add("http", "info", [who(n) for n in live if n["role"] in ADMIN and 80 in open_(n) and not open_(n) & {443, 8443}])
    ends = {}
    for n in nodes:
        if n.get("status") in ("absent", "off"):
            continue
        e = end_of((n.get("esxi") or {}).get("version") or n.get("os"))
        if e and (e[1] - today).days <= SOON:
            ends.setdefault(e, []).append(who(n))
    for (name, end), devs in ends.items():
        left = (end - today).days
        add("ended" if left < 0 else "ending", "warn" if left < 0 else "info", devs, name=name, date=end.isoformat(), days=left)
    if not site:
        word = str(cfg["snmp"].get("community") or "").lower()
        if word in ("public", "private"):
            items.append({"id": "community", "kind": "community", "level": "warn", "count": 1, "devices": [], "name": word})
        if not password:
            items.append({"id": "password", "kind": "password", "level": "warn", "count": 1, "devices": []})
    vl = vlans.view(m, site)
    add("vlan", "warn", [{"id": x["a"]["id"], "name": f"{x['a']['name']} ↔ {x['b']['name']}", "ip": None, "role": "switch",
                          "what": f"VLAN {x['vlan']}" if x["kind"] == "missing" else f"VLAN {x['va']} / {x['vb']}"} for x in vl["mismatches"]])
    by_vm = {str((n.get("vm") or {}).get("vmid")): n for n in nodes if (n.get("vm") or {}).get("platform") == "proxmox"}
    add("nobackup", "warn", [who(by_vm[u["id"]]) for s in backups for u in s["unprotected"] if u["id"] in by_vm])
    items.sort(key=lambda i: (ORDER[i["level"]], -i["count"], i["id"]))
    return items
