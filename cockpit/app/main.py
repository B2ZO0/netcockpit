"""NetCockpit : découverte réseau, modèle unifié, API web, métriques Prometheus."""
import csv
import hashlib
import io
import ipaddress
import json
import logging
import mimetypes
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, urlparse

import acks
import advice
import ai
import auth
import briefing
import config as C
import backups
import building
import forecast
import gear
import history
import model as M
import probes
import report
import scanner
import snmp as S
import sources as SRC
import tls
import vlans
from proxmox import Proxmox, merge_states
from unifi import Unifi
from vcenter import VCenter
from zabbix import Zabbix

logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"), format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("cockpit")

CFG = C.load()
if not CFG["sites"]:          # aucun réseau déclaré : on surveille le réseau local détecté
    _auto = scanner.local_networks()
    if _auto:
        CFG["sites"] = [{"name": "LAN", "subnets": _auto, "color": None, "auto": True}]
LOCK = threading.RLock()
RESCAN = threading.Event()
SCANNING = threading.Event()
STATE_FILE = C.DATA_DIR / "state.json"
ACKS = acks.Acks(C.DATA_DIR / "acks.json")
MUTES = acks.Mutes(C.DATA_DIR / "mutes.json")
MUTE_FOR = {"1h": 3600, "24h": 86400, "never": None}
BUILDINGS = building.Store(C.DATA_DIR / "building.json")   # étages de la vue Bâtiment, pour toute l'équipe


# ---------------------------------------------------------------- état persistant du scan

def load_state():
    try:
        st = json.loads(STATE_FILE.read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        st = {}
    for k, v in (("devices", {}), ("known_macs", {}), ("baseline_done", False), ("paths", {}), ("subnets", []),
                 ("gateway", None), ("last_scan", 0), ("scan_started", 0), ("scan_duration", 0), ("dcs", [])):
        st.setdefault(k, v)
    # Avant la 1.3, les contrôleurs de domaine trouvés par le scan servaient d'office à résoudre les noms, et la communauté
    # SNMP partait vers tout équipement réseau trouvé. Une installation mise à jour garde ce qui marchait (ces contrôleurs-là,
    # et les équipements qui répondent à la première lecture) ; ce qui apparaît ensuite attend d'être confirmé.
    st.setdefault("dns_ok", list(st["dcs"]))
    st.setdefault("snmp_ok", None if st["last_scan"] else [])
    return st


SCAN = load_state()
HTTPS = {"port": None}
SNMP_STATE = {"devices": [], "updated": 0, "errors": {}}


def save_state():
    C.DATA_DIR.mkdir(parents=True, exist_ok=True)
    tmp = STATE_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(SCAN, indent=1), encoding="utf-8")
    tmp.replace(STATE_FILE)


VC = VCenter(C.VCENTER_URL, C.VCENTER_USER, C.VCENTER_PASSWORD, C.VCENTER_VERIFY_TLS) if C.VCENTER_URL and C.VCENTER_PASSWORD else None
PVE = Proxmox(C.PROXMOX_URL, C.PROXMOX_TOKEN_ID, C.PROXMOX_TOKEN_SECRET, C.PROXMOX_VERIFY_TLS) \
    if C.PROXMOX_URL and C.PROXMOX_TOKEN_ID and C.PROXMOX_TOKEN_SECRET else None
UNF = Unifi(C.UNIFI_URL, C.UNIFI_USER, C.UNIFI_PASSWORD, C.UNIFI_SITE, C.UNIFI_VERIFY_TLS) \
    if C.UNIFI_URL and C.UNIFI_USER and C.UNIFI_PASSWORD else None

GEAR = gear.Gear(lambda: S.accounts(CFG), lambda: CFG["snmp"]["devices"])
HIST = history.History(C.DATA_DIR / "history.json")
BACKUPS = ([backups.Veeam(C.VEEAM_URL, C.VEEAM_USER, C.VEEAM_PASSWORD, C.VEEAM_VERIFY_TLS)] if C.VEEAM_URL and C.VEEAM_USER and C.VEEAM_PASSWORD else []) \
    + ([backups.PBS(C.PBS_URL, C.PBS_TOKEN_ID, C.PBS_TOKEN_SECRET, C.PBS_VERIFY_TLS)] if C.PBS_URL and C.PBS_TOKEN_ID and C.PBS_TOKEN_SECRET else []) \
    + ([backups.ProxmoxBackups(PVE)] if PVE else [])


def virt():
    """État de la virtualisation, toutes plateformes confondues (vCenter/ESXi et Proxmox VE), ou None."""
    return merge_states([x.state for x in (VC, PVE) if x])
ZBX = Zabbix(C.ZABBIX_URL, C.ZABBIX_ADMIN_PASSWORD) if C.ZABBIX_URL else None


# ---------------------------------------------------------------- données en direct

def collect_live():
    seen = SRC.prom('group by (instance, ip, os) (max_over_time(up{job=~"node|windows"}[1d]))') or []
    alive = {r["metric"].get("instance") for r in (SRC.prom('up{job=~"node|windows"} == 1') or [])}
    agents = [{"instance": r["metric"].get("instance"), "ip": r["metric"].get("ip") or None, "os": r["metric"].get("os"),
               "alive": r["metric"].get("instance") in alive} for r in seen if r["metric"].get("instance")]
    lldp = [r["metric"] for r in (SRC.prom("lldp_neighbor_info") or [])]
    icmp = SRC.prom_map('max by (instance) (probe_success{job="blackbox_icmp"})')
    tcp = SRC.prom_map('max by (instance) (probe_success{job="blackbox_tcp"})', strip_port=True)
    rtt = SRC.prom_map('max by (instance) (probe_icmp_duration_seconds{job="blackbox_icmp", phase="rtt"}) '
                       'and on (instance) (max by (instance) (probe_success{job="blackbox_icmp"}) == 1)')
    ever = SRC.prom_map('max by (instance) (max_over_time(probe_success{job="blackbox_icmp"}[1d]))')
    for ip, v in SRC.prom_map('max by (instance) (max_over_time(probe_success{job="blackbox_tcp"}[1d]))', strip_port=True).items():
        ever[ip] = max(ever.get(ip, 0), v)
    inet = SRC.prom('max(probe_success{job="blackbox_icmp", role="internet"})')
    metrics = {}
    for key, q in (("cpu", SRC.CPU), ("mem", SRC.MEM), ("disk", SRC.DISK), ("uptime", SRC.UPTIME), ("net_in", SRC.NET_IN), ("net_out", SRC.NET_OUT)):
        for inst, v in SRC.prom_map(q).items():
            metrics.setdefault(inst, {})[key] = round(v, 1)
    live = {"agents": agents, "agents_alive": alive, "lldp": lldp, "icmp": icmp, "tcp": tcp, "rtt": rtt, "ever_up": ever,
            "internet": int(float(inet[0]["value"][1])) if inet else None, "metrics": metrics, "alerts": collect_alerts()}
    if PROBES:                                   # installation légère : le cockpit sonde lui-même
        live.update(PROBES.live())
    return live


# Problèmes de matériel (gear.py) : phrases pour les notifications, dans la langue de NOTIFY_LANG. Sans le chiffre mesuré :
# une alerte par problème, pas une par pour cent perdu.
WHAT = {"power:battery": ("sur batterie, plus de courant", "on battery, no mains power"), "power:none": ("ne fournit plus de courant", "gives no power"),
        "power:bypass": ("en bypass, sans protection", "in bypass, no protection"), "power": ("défaut d'alimentation", "power fault"),
        "battery_state": ("batterie faible", "battery low"), "battery": ("batterie faible", "battery low"), "runtime": ("bientôt vide", "almost empty"),
        "load": ("trop chargé", "overloaded"), "temperature": ("trop chaud", "too hot"), "replace": ("batterie à remplacer", "battery to replace"),
        "system": ("en défaut", "faulty"), "fan": ("ventilateur en panne", "fan failure"), "volumes": ("presque plein", "almost full"),
        "volumes:degraded": ("dégradé, un disque a lâché", "degraded, a disk failed"), "volumes:crashed": ("en panne", "crashed"),
        "volumes:repairing": ("en réparation", "repairing"), "disks": ("disque en panne", "disk failed"), "supplies": ("presque vide", "almost empty")}
SUPPLY = ("supplies",)


def gear_node(mdl, d):
    return (mdl and mdl.nodes.get(mdl.gear.get(d["ip"]))) or {}


def gear_problems():
    """[(équipement, problème, gravité, phrase)]. Un toner bas n'est qu'une information."""
    i = 1 if briefing.lang() == "en" else 0
    out = []
    for d in GEAR.state["devices"]:
        for p in d["problems"]:
            say = WHAT.get(f"{p['key']}:{p['word']}") or WHAT.get(p["key"]) or ("en défaut", "faulty")
            out.append((d, p, "info" if p["key"] in SUPPLY else "critical" if p["level"] == "bad" else "warning", f"{p['name']} : {say[i]}" if p["name"] else say[i]))
    return out


def own_alerts():
    """Installation légère, sans Prometheus : les mêmes alertes que prometheus/rules/materiel.yml."""
    mdl = _cache.get("model")
    out = []
    for d, p, sev, what in gear_problems():
        n = gear_node(mdl, d)
        name = n.get("name") or d["ip"]
        out.append({"id": f"nc:gear:{d['ip']}:{p['key']}:{p['name']}", "source": "NetCockpit", "name": "ConsommableBas" if sev == "info" else "MaterielEnDefaut", "severity": sev,
                    "summary": f"{name} : {what}", "description": None, "since": None, "keys": [n.get("id") or d["ip"]], "labels": {"name": name}})
    for j in backups.problems(BACKUPS):
        out.append({"id": f"nc:backup:{j['id']}"[:200], "source": "NetCockpit", "name": "SauvegardeEnEchec", "severity": "warning", "summary": None,
                    "say": {"k": "backup." + j["result"], "name": j["name"]}, "description": j["message"] or None, "since": j["last"], "keys": [], "labels": {"name": j["name"]}})
        out[-1]["summary"] = f"Sauvegarde {j['name']} : {j['result']}"
    return out


def collect_alerts():
    out = []
    am = SRC.alertmanager_alerts(MUTES.silences())
    if am is None:   # repli : ALERTS de Prometheus (sans annotations)
        am = [{"labels": r["metric"], "annotations": {}, "startsAt": None, "fingerprint": None}
              for r in (SRC.prom('ALERTS{alertstate="firing"}') or [])]
    for a in am:
        lab = a.get("labels", {})
        if lab.get("alertname") in ("Watchdog", "ZabbixProbleme", briefing.ALERTNAME) or lab.get("severity") == "none":
            continue
        ann = a.get("annotations", {})
        out.append({"id": a.get("fingerprint") or lab.get("alertname"), "source": "Prometheus", "name": lab.get("alertname"),
                    "severity": lab.get("severity", "warning"), "summary": ann.get("summary") or lab.get("alertname"),
                    "description": ann.get("description"), "since": M.iso_ts(a.get("startsAt") or ""),
                    "keys": [lab.get(k) for k in ("node", "instance", "ip", "host", "esxhostname", "vmname", "vm", "entity", "datastore", "name")],
                    "labels": lab})
    if PROBES:
        out += PROBES.alerts() + own_alerts()
    if ZBX and ZBX.state["up"]:
        for p in ZBX.state["problems"]:
            out.append({"id": f"zbx:{p['eventid']}", "source": "Zabbix", "name": p["problem"], "severity": p["severity"],
                        "summary": f"{p['problem']}", "description": f"Zabbix · {p['severity_label']} · hôte {p['host']}"
                        + (" · acquitté" if p["acknowledged"] else ""), "since": p["since"], "keys": [p["host"]],
                        "labels": {"host": p["host"]}})
    return out


_cache = {"t": 0}


def briefing_inputs():
    """Ce que lit le brief du matin : les alertes en cours et les appareils du scan (copie, le scan peut tourner)."""
    with LOCK:
        devices = {ip: dict(d) for ip, d in SCAN["devices"].items()}
    return MUTES.split(collect_alerts())[0], devices   # ce qui est masqué ne revient pas dans le brief


# installation légère : pas d'Alertmanager, donc aucun canal par lequel envoyer le brief
BRIEF = briefing.Briefing(briefing_inputs, None if C.LIGHT else briefing.load_schedule())


def current(force=False):
    """Modèle + données en direct (cache 15 s)."""
    with LOCK:
        if not force and _cache.get("model") and time.time() - _cache["t"] < 15:
            return _cache["model"], _cache["live"]
        live = collect_live()
        mdl = M.build(CFG, SCAN, virt(), SNMP_STATE, live["agents"], live["lldp"], unifi=UNF and UNF.state, gear=GEAR.state["devices"])
        M.apply_live(mdl, live)
        _cache.update(t=time.time(), model=mdl, live=live)
        return mdl, live


def detected_hypervisors():
    """Hyperviseurs vus par le scan mais pas encore connectés : {"vmware": [ip...], "proxmox": [ip...]}."""
    out = {"vmware": [], "proxmox": []}
    for ip, d in (SCAN.get("devices") or {}).items():
        ports = set(d.get("ports") or [])
        if not VC and {443, 902} <= ports:
            out["vmware"].append(ip)
        elif not PVE and 8006 in ports:
            out["proxmox"].append(ip)
    return {k: sorted(v, key=lambda i: [int(x) for x in i.split(".")])[:5] for k, v in out.items()}


def features():
    return {"light": C.LIGHT, "build": C.BUILD or None,
            "vcenter": None if not VC else {"up": VC.state["up"], "error": VC.state["error"]},
            "proxmox": None if not PVE else {"up": PVE.state["up"], "error": PVE.state["error"]},
            "virt": bool(VC or PVE), "virt_detected": detected_hypervisors(),
            "zabbix": None if not ZBX else {"up": ZBX.state["up"], "error": ZBX.state["error"], "url": C.ZABBIX_PUBLIC_URL},
            "unifi": None if not UNF else {"up": UNF.state["up"], "error": UNF.state["error"]},
            "snmp": bool(S.accounts(CFG)), "ai": ai.info(), "grafana_url": C.GRAFANA_URL,
            "alertmanager_url": C.ALERTMANAGER_PUBLIC_URL,
            "sites": [s["name"] for s in CFG["sites"]], "site_word": CFG.get("site_word"),
            "auto_sites": any(s.get("auto") for s in CFG["sites"]), "last_scan": SCAN.get("last_scan"),
            "scan_duration": SCAN.get("scan_duration"), "scanning": SCANNING.is_set(), "now": time.time()}


# ---------------------------------------------------------------- vues API

def site_alerts(mdl, live, site=None, with_muted=False):
    """Alerts of one building (all of them without a filter): same list on the overview and the alerts screen.
    Muted alerts are left out (with_muted: returned apart, for the "Muted" list)."""
    shown, hidden = MUTES.split(ACKS.annotate(M.alerts_view(mdl, live["alerts"])))
    pick = (lambda xs: [a for a in xs if a.get("site") == site]) if site else (lambda xs: xs)
    return (pick(shown), pick(hidden)) if with_muted else pick(shown)


FORECAST = forecast.Forecasts(SRC, SRC.FS_LIN, SRC.FS_WIN)   # disques : une date seulement quand elle est sûre
briefing.FORECAST = FORECAST


def upcoming(mdl, site=None, http=None, vc=None):
    """Ce qui va arriver : disques qui se remplissent pour de bon (forecast.py), certificats qui expirent, stockage qui sature."""
    out = []
    by_agent = {n.get("agent"): n for n in mdl.nodes.values() if n.get("agent")}
    for f in FORECAST.get():
        n = by_agent.get(f["instance"])
        if site and (not n or n.get("site") != site):
            continue
        out.append({"kind": "disk", "node": n["id"] if n else None, "name": (n["name"] if n else f["instance"]), "what": f["volume"],
                    "days": round(f["lo"], 2), "days_hi": round(f["hi"], 2), "basis": f["basis"], "since": f["days"],
                    "per_day": round(f["per_day"]), "per_hour": round(f.get("per_hour") or 0) or None,
                    "pct": f["pct"], "spark": f["spark"]})
    for h in http or []:
        if h.get("cert_days") is not None and h["cert_days"] <= 30:
            out.append({"kind": "cert", "node": None, "name": h["name"], "what": h.get("url"), "days": h["cert_days"], "pct": None})
    for d in (vc or {}).get("datastores") or []:
        if (d.get("used_pct") or 0) >= 80:
            out.append({"kind": "datastore", "node": None, "name": d.get("name"), "what": None, "days": None, "pct": round(d["used_pct"], 1)})
    out.sort(key=lambda x: (x["days"] is None, x["days"] if x["days"] is not None else -x["pct"]))
    return out[:6]


def overview(site=None):
    mdl, live = current()
    alerts, muted = site_alerts(mdl, live, site, with_muted=True)
    servers = []
    for n in mdl.nodes.values():
        if n.get("agent") and (not site or n.get("site") == site):
            mt = n.get("metrics") or {}
            servers.append({"id": n["id"], "name": n["name"], "ip": n.get("ip"), "status": n["status"], "os": n.get("os"),
                            "cpu": mt.get("cpu"), "mem": mt.get("mem"), "disk": mt.get("disk"),
                            "net_in": mt.get("net_in"), "net_out": mt.get("net_out")})
    vc = virt()
    if vc and site:                              # le bâtiment choisi seulement ; rien à montrer s'il n'a pas d'hyperviseur
        here = M.vmware_view(mdl, vc, site)
        vc = dict(vc, hosts=here["hosts"], vms=[v for h in here["hosts"] for v in h["vms"]], datastores=here["datastores"],
                  alarms=here["alarms"]) if here["hosts"] else None
    seen_virt = detected_hypervisors()
    if site:
        seen_virt = {k: [ip for ip in ips if C.site_of(CFG, ip)[0] == site] for k, ips in seen_virt.items()}
    inet_series = SRC.prom_range('avg(probe_icmp_duration_seconds{job="blackbox_icmp", role="internet", phase="rtt"}) * 1000', hours=24)
    if PROBES:
        inet_series = [{"points": PROBES.internet_series()}]
    new = [M.public_node(n, light=True) for n in mdl.nodes.values() if n.get("new") and (not site or n.get("site") == site)]
    http_svc = services()["http"]
    return {
        "features": features(), "stats": M.stats(mdl, site), "sites": M.sites_view(mdl, CFG),
        "internet_path": M.internet_path(mdl),
        "internet_series": inet_series[0]["points"] if inet_series else [],
        "alerts": alerts[:12], "muted_count": len(muted), "alerts_count": {s: sum(1 for a in alerts if a["severity"] == s) for s in ("critical", "warning", "info")},
        "servers": servers,
        "agents": ({"total": len(live["agents"]), "alive": len(live["agents_alive"])} if not site else
                   {"total": len(servers), "alive": sum(1 for x in servers if x["status"] not in ("down", "unknown"))}),
        "virt_detected": ", ".join(f"{lab} {ip}" for lab, k in (("VMware ESXi", "vmware"), ("Proxmox", "proxmox"))
                                   for ip in seen_virt[k][:2]) or None,
        "vmware": None if not vc else {"up": vc["up"], "hosts": len(vc["hosts"]),
                                       "hosts_ok": sum(1 for h in vc["hosts"] if h["state"] == "connected"),
                                       "vms": len(vc["vms"]), "vms_on": sum(1 for v in vc["vms"] if v["power"] == "poweredOn"),
                                       "alarms": len(vc.get("alarms") or []),
                                       "datastore_max": max((d.get("used_pct") or 0 for d in vc.get("datastores") or []), default=None)},
        "zabbix": None if not ZBX else {"up": ZBX.state["up"], "problems": len(ZBX.state["problems"]) if not site else
                                           sum(1 for a in alerts + muted if a.get("source") == "Zabbix")},
        "new_devices": new, "services": http_svc,
        "upcoming": upcoming(mdl, site, http_svc, vc),
        "undeclared": undeclared(mdl),
    }


def agent_scripts():
    """Empreinte SHA-256 des scripts d'installation des agents : l'écran « Mise en route » la met dans la commande à coller, qui
    refuse de lancer un script modifié en route."""
    out = {}
    for key, name in (("linux", "linux/install.sh"), ("windows", "windows/install.ps1")):
        for base in (C.STATIC_DIR / "agents", C.STATIC_DIR.parent.parent / "agents"):
            try:
                out[key] = hashlib.sha256((base / name).read_bytes()).hexdigest()
                break
            except OSError:
                continue
    return out


def agent_token_viewable():
    """Le jeton des agents ne se montre qu'à une personne connectée avec le mot de passe : jamais sans connexion
    (COCKPIT_AUTH=off), ni depuis un réseau de confiance qui entre sans mot de passe."""
    return bool(C.AGENT_TOKEN) and auth.active()


def agent_token_answer(cookie_header):
    if not agent_token_viewable():
        return 403, {"error": "token not available here: grep AGENT_TOKEN= .env on the monitoring host"}
    if not auth.valid(auth.cookie_value(cookie_header)):
        return 403, {"error": "sign in with the cockpit password to see the agent token"}
    return 200, {"token": C.AGENT_TOKEN}


def setup_status():
    """État de la mise en route : ce qui est fait, ce qui reste, pour l'écran « Mise en route »."""
    mdl, live = current()
    devices = [n for n in mdl.nodes.values() if n.get("ip") and n["role"] not in ("site", "subnet", "internet", "isp", "group")]
    named = [n for n in devices if n.get("name") and n["name"] != n.get("ip")]
    vc = virt()
    return {
        "light": C.LIGHT,
        "sites": [{"name": s["name"], "subnets": s["subnets"]} for s in CFG["sites"]],
        "auto_sites": any(s.get("auto") for s in CFG["sites"]),
        "site_word": CFG.get("site_word"),
        "undeclared": undeclared(mdl),
        "scan": {"last": SCAN.get("last_scan"), "running": SCANNING.is_set(), "devices": len(devices)},
        "names": {"total": len(devices), "named": len(named), "dns": CFG["names"]["dns_servers"], "found": unconfirmed_dns()[:6]},
        "vmware": {"configured": bool(VC or PVE), "detected": detected_hypervisors(), "platforms": [n for n, x in (("vmware", VC), ("proxmox", PVE)) if x], "up": bool(vc and vc["up"]), "error": vc and vc.get("error"),
                   "hosts": len(vc["hosts"]) if vc else 0, "vms": len(vc["vms"]) if vc else 0},
        "agents": {"total": len(live["agents"]), "alive": len(live["agents_alive"]),
                   "silent": sorted(a["instance"] for a in live["agents"] if not a["alive"])[:10],
                   "token": C.AGENT_AUTH, "token_view": agent_token_viewable(), "scripts": agent_scripts()},
        "https": HTTPS["port"],
        "notifications": SRC.alertmanager_channels(),
        "briefing": BRIEF.status(),
        "zabbix": {"enabled": bool(ZBX), "up": bool(ZBX and ZBX.state["up"]), "error": ZBX and ZBX.state["error"]},
        "snmp": {"configured": bool(S.accounts(CFG)), "devices": len(CFG["snmp"]["devices"]),
                 "errors": len(SNMP_STATE.get("errors") or {}) if isinstance(SNMP_STATE, dict) else 0,
                 "waiting": (SNMP_STATE.get("waiting") or [])[:8]},
        "unifi": {"configured": bool(UNF), "detected": sum(1 for n in devices if "ubiquiti" in str(n.get("vendor") or "").lower()), "up": bool(UNF and UNF.state["up"]), "error": UNF and UNF.state["error"],
                  "switches": len([d for d in (UNF.state["devices"] if UNF else []) if d["kind"] == "switch"]),
                  "aps": len([d for d in (UNF.state["devices"] if UNF else []) if d["kind"] == "ap"])},
        "backups": {"sources": [{"name": s.name, "up": s.state["up"], "error": s.state["error"], "jobs": len(s.state["jobs"])} for s in BACKUPS]},
        "gear": len(GEAR.state["devices"]), "http_checks": len(CFG["http_checks"]),
        "ai": bool(ai.info()),
        "install_dir": C.INSTALL_DIR or None,
    }


def undeclared(mdl):
    """Réseaux privés où des équipements ont été vus, mais qui ne sont rattachés à aucun site/bâtiment."""
    nets = {}
    for n in mdl.nodes.values():
        ip = n.get("ip")
        if n.get("site") != "Autres réseaux" or not ip or n["role"] in ("internet", "isp"):
            continue
        try:
            a = ipaddress.ip_address(ip)
        except ValueError:
            continue
        if a.is_private and not any(a in ipaddress.ip_network(x) for x in CFG.get("ignore_networks") or []):
            k = str(ipaddress.ip_network(f"{ip}/24", strict=False))
            nets[k] = nets.get(k, 0) + 1
    return [{"subnet": k, "count": v} for k, v in sorted(nets.items(), key=lambda kv: -kv[1])][:8]


def services():
    http = []
    for h in CFG["http_checks"]:
        url = h.get("url")
        ok = SRC.prom_map(f'probe_success{{job="blackbox_http", instance="{url}"}}').get(url)
        dur = SRC.prom_map(f'probe_duration_seconds{{job="blackbox_http", instance="{url}"}}').get(url)
        cert = SRC.prom_map(f'(probe_ssl_earliest_cert_expiry{{job="blackbox_http", instance="{url}"}} - time()) / 86400').get(url)
        code = SRC.prom_map(f'probe_http_status_code{{job="blackbox_http", instance="{url}"}}').get(url)
        http.append({"name": h.get("name") or url, "url": url, "up": ok, "duration_ms": round(dur * 1000) if dur else None,
                     "cert_days": round(cert) if cert is not None else None, "code": int(code) if code else None})
    dns = []
    for d in CFG["dns_checks"]:
        ip = str(d.get("ip"))
        ok = SRC.prom_map(f'probe_success{{job="blackbox_dns", instance="{ip}"}}').get(ip)
        dur = SRC.prom_map(f'probe_duration_seconds{{job="blackbox_dns", instance="{ip}"}}').get(ip)
        dns.append({"name": d.get("name") or ip, "ip": ip, "up": ok, "duration_ms": round(dur * 1000) if dur else None})
    inet = []
    seen = PROBES.internet_targets() if PROBES else {}
    for t in CFG["internet_targets"]:
        ip = str(t["ip"])
        if PROBES:
            ok, ms = seen.get(ip, (None, None))
            inet.append({"name": t.get("name") or ip, "ip": ip, "up": ok, "latency_ms": round(ms, 1) if ms is not None else None})
            continue
        rtt = SRC.prom_map(f'probe_icmp_duration_seconds{{job="blackbox_icmp", instance="{ip}", phase="rtt"}}').get(ip)
        ok = SRC.prom_map(f'probe_success{{job="blackbox_icmp", instance="{ip}"}}').get(ip)
        inet.append({"name": t.get("name") or ip, "ip": ip, "up": ok, "latency_ms": round(rtt * 1000, 1) if rtt else None})
    return {"http": http, "dns": dns, "internet": inet, "backups": backups.view(BACKUPS), "gear": gear_view()}


def gear_view(site=None):
    mdl, _ = current()
    out = []
    for d in GEAR.state["devices"]:
        n = gear_node(mdl, d)
        out.append(dict(d, node=n.get("id"), name=n.get("name") or d["ip"], site=n.get("site")))
    return sorted(out, key=lambda d: (gear.KINDS.index(d["kind"]), -gear.LEVELS.index(d["level"]), str(d["name"]).lower()))


def advice_view(site=None):
    mdl, _ = current()
    ports = {ip: d.get("ports") for ip, d in list(SCAN["devices"].items())}
    return {"items": advice.build(mdl, CFG, ports, [s.state for s in BACKUPS], auth.active(), site)}


def plugged(mdl, n, p):
    """Où est branché un équipement : la face avant de son switch (son port en évidence) et le chemin jusqu'à Internet."""
    if not p or n.get("link_kind") != "switch" or not n.get("link"):
        return None
    ports = mdl.switch_ports.get(p["id"]) or {}
    me = ports.get(n["link"]) or {}
    t = traffic().get((p.get("ip"), n["link"])) if ports else None
    state = lambda k, q: "here" if k == n["link"] else "used" if q.get("devices") or q.get("vms") else "up" if q.get("up") else "free"
    path, q, seen = [], p, set()
    while q and q["id"] not in seen and len(path) < 6:
        seen.add(q["id"])
        if q["role"] not in ("subnet", "site"):    # le chemin physique : switchs, pare-feu, opérateur, Internet
            path.append({"id": q["id"], "name": q["name"], "role": q["role"]})
        q = mdl.nodes.get(q.get("parent") or "")
    return {"switch": p["id"], "name": p["name"], "ip": p.get("ip"), "port": n["link"], "speed_mbps": me.get("speed_mbps") or None, "poe_w": me.get("poe_w"), "vlan": vlans.of_device(mdl, n), "vlan_name": vlans.name_of(mdl, p["id"], me.get("vlan")), "tagged": me.get("tagged") or [],
            "bps": round((t.get("in") or 0) + (t.get("out") or 0)) if t else None,
            "ports": [{"name": k, "state": state(k, ports[k])} for k in sorted(ports, key=M.port_sort_key)][:96], "path": path}


def node_detail(nid):
    mdl, live = current()
    n = mdl.nodes.get(nid)
    if not n:
        return None
    d = M.public_node(n)
    d.update({k: n.get(k) for k in ("vm", "esxi", "present", "agent_os")})
    p = mdl.nodes.get(n.get("parent") or "")
    d["parent_name"] = p["name"] if p else None
    d["plugged"] = plugged(mdl, n, p)
    d["floor"] = building.floor_of(mdl, n.get("site"), nid, BUILDINGS) if n["role"] not in ("subnet", "site") else None
    d["children"] = [{"id": c["id"], "name": c["name"], "status": c["status"], "role_label": c["role_label"], "ip": c.get("ip"),
                      "link": c.get("link")} for c in mdl.nodes.values() if c.get("parent") == nid][:200]
    ip = n.get("ip")
    if probe_address(ip) and n["role"] not in ("subnet", "site"):   # une adresse venue d'une VM ou de LLDP : une vraie IP
        s = SRC.prom_range(f'max(probe_icmp_duration_seconds{{job="blackbox_icmp", instance="{ip}", phase="rtt"}}) * 1000', hours=24)
        d["latency_series"] = s[0]["points"] if s else []
        av = SRC.prom_map(f'avg_over_time(probe_success{{job="blackbox_icmp", instance="{ip}"}}[24h]) * 100')
        d["availability_24h"] = round(av[ip], 1) if ip in av else None
    if n.get("agent"):
        inst = SRC.label_value(n["agent"])   # dans les requêtes ; le nom brut sert à retrouver la série
        cpu = SRC.prom_range(f'({SRC.CPU})', hours=24)
        mem = SRC.prom_range(f'({SRC.MEM})', hours=24)
        d["cpu_series"] = next((s["points"] for s in cpu if s["labels"].get("instance") == n["agent"]), [])
        d["mem_series"] = next((s["points"] for s in mem if s["labels"].get("instance") == n["agent"]), [])
        disks = SRC.prom(f'(1 - node_filesystem_avail_bytes{{instance="{inst}", fstype!~"tmpfs|overlay|squashfs|ramfs|nsfs|fuse.*"}} '
                         f'/ node_filesystem_size_bytes{{instance="{inst}", fstype!~"tmpfs|overlay|squashfs|ramfs|nsfs|fuse.*"}}) * 100') or []
        disks += SRC.prom(f'(1 - windows_logical_disk_free_bytes{{instance="{inst}", volume!~"HarddiskVolume.*"}} '
                          f'/ windows_logical_disk_size_bytes{{instance="{inst}", volume!~"HarddiskVolume.*"}}) * 100') or []
        d["disks"] = [{"name": r["metric"].get("mountpoint") or r["metric"].get("volume"), "pct": round(float(r["value"][1]), 1)} for r in disks]
        d["logs"] = SRC.loki_logs(f'{{host="{inst}"}}', hours=12, limit=40)
        d["errors_24h"] = SRC.loki_count(f'sum(count_over_time({{host="{inst}", level=~"err|crit|alert|emerg|error|critical"}}[24h]))')
    if n["id"] in mdl.switch_ports:
        sv = M.switches_view(mdl, traffic())
        d["switch"] = next((s for s in sv["switches"] if s["id"] == nid), None)
    d["gear"] = n.get("gear")
    d["history"] = HIST.of(nid)
    d["links"] = node_links(n, features())
    return d


def node_links(n, feats):
    """Liens de la fiche d'un équipement. Les noms viennent du réseau (NetBIOS, DNS, agents) : ils sont encodés dans
    l'adresse, pour qu'un « & », un « # » ou un espace ne coupe pas le filtre de Grafana ou de Zabbix."""
    links = []
    ip = n.get("ip")
    g = feats["grafana_url"]
    if g and n.get("agent"):
        inst = quote(str(n["agent"]), safe="")
        links += [("Métriques (Grafana)", f"{g}/d/serveur?var-instance={inst}"), ("Logs (Grafana)", f"{g}/d/logs?var-host={inst}")]
    if g and ip:
        links.append(("Historique réseau", f"{g}/d/reseau?var-node={quote(str(n['id']), safe='')}"))
    if feats["zabbix"] and feats["zabbix"]["url"]:
        links.append(("Zabbix", f"{feats['zabbix']['url']}/zabbix.php?action=problem.view&filter_set=1&name={quote(str(n['name'] or ''), safe='')}"))
    if probe_address(ip) and n["role"] in ("switch", "network", "firewall", "router", "gateway", "nas", "printer", "esxi", "wifi"):
        host = f"[{ip}]" if ":" in str(ip) else ip
        links.append(("Interface web", f"https://{host}"))
    return [{"label": a, "url": b} for a, b in links]


_traffic = {"t": 0, "data": {}}


def traffic():
    if time.time() - _traffic["t"] < 30:
        return _traffic["data"]
    data = {}
    for key, q in (("in", 'rate(ifHCInOctets{job="snmp"}[5m]) * 8'), ("out", 'rate(ifHCOutOctets{job="snmp"}[5m]) * 8')):
        for r in SRC.prom(q) or []:
            k = (r["metric"].get("instance"), r["metric"].get("ifName") or r["metric"].get("ifDescr"))
            data.setdefault(k, {})[key] = float(r["value"][1])
    if UNF:
        data.update(UNF.rates())                 # UniFi donne aussi le débit de chaque port, sans SNMP
    _traffic.update(t=time.time(), data=data)
    return data


def link_traffic(g, mdl):
    """Débit (entrée + sortie, en bit/s) du port de switch de chaque lien, pour faire circuler le trafic sur la carte."""
    try:
        tr = traffic()
    except Exception:  # Prometheus absent : la carte reste sans débit
        return g
    if not tr:
        return g
    for n in g["nodes"]:
        par = mdl.nodes.get(n.get("parent")) if n.get("link_kind") == "switch" and n.get("link") else None
        t = tr.get((par.get("ip"), n["link"])) if par else None
        if t:
            n["link_bps"] = round((t.get("in") or 0) + (t.get("out") or 0))
    return g


def port_bps(mdl):
    """Débit (entrée + sortie, en bit/s) du port de switch de chaque équipement, pour faire circuler le trafic."""
    try:
        tr = traffic()
    except Exception:  # Prometheus absent : pas de débit
        return {}
    out = {}
    for n in mdl.nodes.values():
        par = mdl.nodes.get(n.get("parent") or "") if n.get("link_kind") == "switch" and n.get("link") else None
        t = tr.get((par.get("ip"), n["link"])) if par else None
        if t:
            out[n["id"]] = round((t.get("in") or 0) + (t.get("out") or 0))
    return out


def declared_sites():
    return [s["name"] for s in CFG["sites"]]


def building_view(site, store=None):
    mdl, _ = current()
    return building.view(mdl, site, declared_sites(), store or BUILDINGS, port_bps(mdl))


def building_post(body):
    """Vue Bâtiment : enregistrer les étages d'un bâtiment, les montrer sans enregistrer (preview), ou revenir à la
    proposition de l'assistant (reset). Ne décrit que le dessin : rien n'est changé sur le réseau."""
    mdl, _ = current()
    site = body.get("site")
    if not isinstance(site, str) or site not in [b for b, _ in building.buildings(mdl, declared_sites())]:
        return 400, {"error": "site: one of the buildings"}
    for k in ("reset", "preview"):
        if not isinstance(body.get(k, False), bool):
            return 400, {"error": f"{k}: true or false"}
    if body.get("reset"):
        BUILDINGS.reset(site)
        return 200, building_view(site)
    switches, nodes = building.ids(mdl, site)
    plan, why = building.clean(body, switches, nodes)
    if why:
        return 400, {"error": why}
    if body.get("preview"):
        return 200, building_view(site, building.Preview(BUILDINGS, site, plan))
    BUILDINGS.put(site, plan)
    return 200, building_view(site)


def nodegraph(hide_minor=True, site=None):
    mdl, _ = current()
    g = M.graph_view(mdl, site)
    minor = {"workstations", "phones", "printers", "mobile", "other", "cameras"}
    nodes, keep = [], set()
    colors = {"up": "#22c55e", "warning": "#f59e0b", "critical": "#ef4444", "down": "#ef4444", "off": "#475569",
              "absent": "#334155", "unknown": "#94a3b8", "net": "#3b82f6"}
    texts = {"up": "OK", "warning": "alerte", "critical": "critique", "down": "EN PANNE", "off": "éteint", "absent": "absent", "unknown": "?", "net": ""}
    for n in g["nodes"]:
        if hide_minor and n["category"] in minor and n["status"] in ("up", "absent"):
            continue
        keep.add(n["id"])
        st = n["status"]
        item = {"id": n["id"], "title": n["name"], "subTitle": n["role_label"] + (f" · {n['ip']}" if n.get("ip") else ""),
                "mainStat": f"{n['latency_ms']} ms" if n.get("latency_ms") is not None else texts.get(st, st),
                "secondaryStat": f"{len(n['alerts'])} alerte(s)" if n["alerts"] else "",
                "detail__statut": st, "detail__ip": n.get("ip") or ""}
        for s, c in colors.items():
            item[f"arc__{s}"] = 1 if st == s else 0
            item[f"arc__{s}_color"] = c
        nodes.append(item)
    edges = [{"id": f"{n['parent']}--{n['id']}", "source": n["parent"], "target": n["id"], "mainStat": n.get("link") or ""}
             for n in g["nodes"] if n.get("parent") in keep and n["id"] in keep]
    return {"nodes": nodes, "edges": edges}


# ---------------------------------------------------------------- cibles Prometheus

def write_json_atomic(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, indent=1, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


PREFERRED_PORTS = [22, 443, 3389, 445, 53, 80, 8443, 902, 8006]


TARGETS_LOCK = threading.Lock()


def write_targets():
    """Le scan et la lecture des hyperviseurs l'appellent chacun de leur côté : un seul à la fois, sinon l'un enlève à l'autre le
    fichier qu'il est en train d'écrire."""
    with TARGETS_LOCK:
        _write_targets()


def _write_targets():
    mdl, _ = current(force=True)
    icmp, tcp = [], []
    watch_ports = {str(w.get("ip")): w.get("port") for w in CFG["watch"] if w.get("port")}
    for n in mdl.nodes.values():
        ip = n.get("ip")
        if not probe_address(ip) or n["role"] in ("subnet", "site", "internet"):
            continue
        labels = {"node": n["id"], "name": n["name"] or ip, "role": n["role"], "site": n.get("site") or "",
                  "subnet": n.get("subnet") or "", "critical": str(n["critical"]).lower(),
                  "alert": str(n["alert"] and n["role"] != "isp").lower(), "behind": M.uplink_of(mdl, n)}
        icmp.append({"targets": [ip], "labels": labels})
        port = watch_ports.get(ip) or next((p for p in PREFERRED_PORTS if p in (n.get("ports") or [])), None)
        if port and n["alert"]:
            tcp.append({"targets": [f"{ip}:{port}"], "labels": labels})
    for t in CFG["internet_targets"]:
        icmp.append({"targets": [str(t["ip"])], "labels": {"node": "internet", "name": t.get("name") or str(t["ip"]),
                                                           "role": "internet", "critical": "true", "alert": "false"}})
    http = [{"targets": [h["url"]], "labels": {"name": h.get("name") or h["url"]}} for h in CFG["http_checks"] if h.get("url")]
    dns = [{"targets": [str(d["ip"])], "labels": {"name": d.get("name") or str(d["ip"])}} for d in CFG["dns_checks"] if d.get("ip")]
    snmp_t = [{"targets": [d["ip"]], "labels": dict({"name": d["name"]}, **({"__param_auth": "v3"} if d.get("version") == 3 else {}))}
              for d in SNMP_STATE["devices"]]
    for name, data in (("icmp", icmp), ("tcp", tcp), ("http", http), ("dns", dns), ("snmp", snmp_t)):
        write_json_atomic(C.TARGETS_DIR / f"{name}.json", data)
    log.info("cibles : %d ping, %d TCP, %d HTTP, %d DNS, %d SNMP", len(icmp), len(tcp), len(http), len(dns), len(snmp_t))


def probe_targets():
    """Ce que sonde l'installation légère : tout équipement qui a une adresse, plus les cibles Internet de la configuration."""
    mdl, _ = current()
    out = [{"ip": n["ip"], "node": n["id"], "name": n["name"] or n["ip"], "role": n["role"], "critical": n["critical"],
            "alert": bool(n["alert"] and n["role"] != "isp" and n.get("vm_power") in (None, "poweredOn"))}
           for n in mdl.nodes.values() if ipv4(n.get("ip")) and n["role"] not in ("subnet", "site", "internet")]
    have = {t["ip"] for t in out}
    return out + [{"ip": str(t["ip"]), "node": "internet", "name": t.get("name") or str(t["ip"]), "role": "internet",
                   "critical": True, "alert": False}
                  for t in CFG["internet_targets"] if ipv4(t["ip"]) and str(t["ip"]) not in have]


PROBES = probes.Probes(C.DATA_DIR / "probes.json", probe_targets) if C.LIGHT else None


# ---------------------------------------------------------------- scan

def name_servers():
    """DNS auxquels on demande le nom des équipements : ceux de la configuration. Un contrôleur de domaine seulement vu par
    le scan n'en fait pas partie : n'importe quelle machine peut ouvrir ces trois ports pour se faire donner la liste des
    adresses du réseau et répondre de faux noms."""
    return CFG["names"]["dns_servers"] or SCAN.get("dns_ok") or []


def unconfirmed_dns():
    """Contrôleurs de domaine vus mais pas utilisés, à confirmer dans l'assistant (écran « Mise en route »)."""
    return [ip for ip in SCAN.get("dcs") or [] if ip not in name_servers()]


def step(label, fn, default):
    """Une étape du scan qui échoue (réponse illisible, outil absent) laisse les autres se faire."""
    try:
        return fn()
    except Exception:
        log.exception("scan : %s", label)
        return default


def do_scan():
    scfg = CFG["scan"]
    enabled = scfg.get("enabled", True) if C.SCAN_OVERRIDE is None else C.SCAN_OVERRIDE == "1"
    t0 = time.time()
    SCANNING.set()
    try:
        subnets = C.all_subnets(CFG) or scanner.local_networks()
        dns_servers = name_servers()
        gateway = scanner.default_gateway()
        found = {}
        if enabled:
            for s in subnets:
                log.info("scan de %s ...", s)
                found.update(step(f"ping {s}", lambda: scanner.ping_sweep(s, scfg["exclude"], dns_servers), {}))
            if found:
                log.info("%d équipements actifs : ports ...", len(found))
                for ip, p in step("ports", lambda: scanner.port_scan(found.keys(), scfg["ports"]), {}).items():
                    if ip in found:
                        found[ip]["ports"] = p
                if scfg.get("netbios", True):
                    log.info("noms NetBIOS ...")
                    for ip, nb in step("NetBIOS", lambda: scanner.netbios_scan(found.keys()), {}).items():
                        if ip not in found:
                            continue
                        found[ip]["netbios"] = nb["netbios"]
                        if nb.get("mac") and not found[ip].get("mac"):
                            found[ip]["mac"] = nb["mac"]
                            found[ip]["netbios_vendor"] = nb.get("vendor")
            dcs = sorted(ip for ip, r in found.items() if {53, 88, 389} <= set(r.get("ports") or []))
            missing = [ip for ip, r in found.items() if not r.get("hostname")]
            if missing and dns_servers:
                for ip, name in step("DNS", lambda: scanner.reverse_dns(missing, dns_servers), {}).items():
                    found[ip]["hostname"] = name
        else:
            dcs = SCAN.get("dcs") or []
        paths = {t: step("traceroute", lambda: scanner.traceroute(t), []) for t in CFG["traceroute_targets"]}
        if VC:
            step("CDP/LLDP", VC.network_links, None)
        step("SNMP", poll_snmp, None)
        now = time.time()
        with LOCK:
            baseline = SCAN["baseline_done"]
            for ip, rec in found.items():
                old = SCAN["devices"].get(ip, {})
                key = rec.get("mac") or f"ip:{ip}"
                is_new = False
                if key not in SCAN["known_macs"]:
                    SCAN["known_macs"][key] = now
                    is_new = baseline
                # une adresse reprise par un autre équipement (autre MAC) ne garde rien de l'ancien : ni son nom, ni sa date
                same = not rec.get("mac") or not old.get("mac") or rec["mac"] == old["mac"]
                for k in ("hostname", "netbios", "mac", "vendor", "netbios_vendor"):
                    if same and not rec.get(k) and old.get(k):
                        rec[k] = old[k]
                if same and not rec.get("ports") and old.get("ports"):
                    rec["ports"] = old["ports"]
                rec.update(first_seen=old.get("first_seen", now) if same else now, last_seen=now,
                           new_since=now if is_new else old.get("new_since") if same else None)
                SCAN["devices"][ip] = rec
            for ip in [ip for ip, d in SCAN["devices"].items() if now - d.get("last_seen", 0) > M.RETAIN_SECONDS]:
                del SCAN["devices"][ip]
            for d in SCAN["devices"].values():
                d["new"] = bool(d.get("new_since") and now - d["new_since"] < 86400)
            SCAN.update(subnets=subnets, gateway=gateway, paths=paths, last_scan=now, scan_started=t0,
                        scan_duration=round(now - t0, 1), baseline_done=baseline or enabled, dcs=dcs)
            save_state()
        log.info("scan terminé en %.0f s : %d actifs, %d connus, DC : %s", now - t0, len(found), len(SCAN["devices"]), dcs or "-")
    finally:
        SCANNING.clear()
    write_targets()


NETWORK_ROLES = ("network", "firewall", "wifi")
SNMP_MAX = 250


def lan_address(ip):
    """Une adresse IPv4 d'un réseau déclaré, ou au moins privée : la communauté ne part jamais vers Internet."""
    return ipv4(ip) and (C.site_of(CFG, str(ip))[0] is not None or scanner.is_private(str(ip)))


def snmp_expected():
    """Équipements à qui la communauté SNMP peut être envoyée : ceux de la configuration (snmp.devices, et les équipements
    réseau de watch), et avec try_discovered, les switchs que d'autres équipements annoncent en LLDP/CDP (ESXi, serveurs
    Linux, switchs déjà lus) et ceux qui ont déjà répondu. Jamais une machine seulement vue par le scan : il suffirait
    d'ouvrir le port 161 pour recevoir la communauté."""
    out = list(dict.fromkeys(CFG["snmp"]["devices"]))
    if not CFG["snmp"].get("try_discovered"):
        return out
    more = [str(w.get("ip")) for w in CFG["watch"] if w.get("role") in ("switch", "network", "firewall", "router", "gateway", "wifi")]
    more += [link.get("switch_ip") for link in (VC.state.get("links") if VC else None) or []]
    more += [r["metric"].get("mgmt_ip") for r in SRC.prom("lldp_neighbor_info") or []]
    more += SCAN.get("snmp_ok") or []
    return out + [ip for ip in dict.fromkeys(more) if ip and ip not in out and lan_address(ip)]


def snmp_neighbors(d):
    """Voisins LLDP/CDP d'un switch qui a répondu : seulement ceux que le scan voit comme équipements réseau (pas un téléphone
    ni un serveur branché dessus)."""
    by_mac = {r.get("mac"): ip for ip, r in list(SCAN["devices"].items()) if r.get("mac")}
    out = []
    for p in d["ports"]:
        for n in p["neighbors"]:
            ip = n.get("ip") or by_mac.get(n.get("chassis_mac"))
            if ip in SCAN["devices"] and lan_address(ip) and scanner.classify(SCAN["devices"][ip]) in NETWORK_ROLES + ("device",):
                out.append(ip)
    return out


def poll_snmp():
    creds = S.accounts(CFG)
    if not creds:
        return
    if time.time() - GEAR.state["updated"] > 90:
        GEAR.poll()                              # un onduleur, un NAS ou une imprimante déclarés ne sont pas des switchs
    targets = [ip for ip in snmp_expected() if not GEAR.ours(ip)]
    seen = [ip for ip, d in list(SCAN["devices"].items()) if scanner.classify(d) in NETWORK_ROLES]
    first = CFG["snmp"].get("try_discovered") and SCAN.get("snmp_ok") is None      # mise à jour : une dernière fois comme avant
    if first:
        targets += [ip for ip in seen if ip not in targets]
    devices, errors = [], {}
    for ip in targets:                           # s'allonge en route : les voisins LLDP/CDP de ceux qui répondent
        if len(devices) + len(errors) >= SNMP_MAX:
            break
        try:
            # le compte qui a répondu la dernière fois d'abord : la communauté ne repart pas vers un équipement passé en v3
            last = SNMP_STATE.setdefault("version", {}).get(ip)
            d = None
            for c in sorted(creds, key=lambda c: (3 if isinstance(c, S.V3) else 2) != last) if last else creds:
                d = S.poll_device(ip, c)
                if d:
                    SNMP_STATE["version"][ip] = d.get("version", 2)
                    break
            if d:
                devices.append(d)
                if CFG["snmp"].get("try_discovered"):
                    targets += [n for n in snmp_neighbors(d) if n not in targets]
            else:
                errors[ip] = "pas de réponse SNMP"
        except Exception as e:
            errors[ip] = str(e)[:150]
    if CFG["snmp"].get("try_discovered"):
        SCAN["snmp_ok"] = sorted(set(SCAN.get("snmp_ok") or []) | {d["ip"] for d in devices})[:SNMP_MAX]
        if first:                                # ceux qui n'ont jamais répondu ne sont pas en erreur : ils attendent d'être déclarés
            errors = {ip: e for ip, e in errors.items() if ip in snmp_expected()}
    asked = {d["ip"] for d in devices} | set(errors)
    SNMP_STATE.update(devices=devices, errors=errors, updated=time.time(),
                      waiting=[ip for ip in seen if ip not in asked | {d["ip"] for d in (UNF.state["devices"] if UNF else [])}])
    log.info("SNMP : %d équipement(s) lus, %d en erreur", len(devices), len(errors))


def scan_loop():
    while True:
        try:
            do_scan()
        except Exception:
            log.exception("échec du scan")
        RESCAN.wait(max(5, int(CFG["scan"].get("interval_minutes", 30))) * 60)
        RESCAN.clear()


def vcenter_loop():
    while True:
        for src in (VC, PVE, UNF):
            if src:
                src.poll()
        try:
            write_targets()
        except Exception:
            log.exception("écriture des cibles")
        time.sleep(120)


def gear_loop():
    """Onduleurs, NAS et imprimantes : toutes les 2 minutes, une coupure de courant n'attend pas le prochain scan."""
    while True:
        time.sleep(120)
        try:
            if S.accounts(CFG):
                GEAR.poll()
        except Exception:
            log.exception("lecture du matériel")


def backups_loop():
    time.sleep(5)
    while True:
        waiting = False
        for s in BACKUPS:
            if isinstance(s, backups.ProxmoxBackups) and not PVE.state["updated"]:
                waiting = True                   # la liste des VM arrive avec la première lecture de Proxmox
                continue
            s.poll()
        time.sleep(10 if waiting else 300)


def history_loop():
    while True:
        time.sleep(60)
        try:
            if SCAN.get("last_scan"):
                HIST.observe(current()[0].nodes)
        except Exception:
            log.exception("historique")


def zabbix_loop():
    last_conf = last_sync = 0
    while True:
        if time.time() - last_conf > 6 * 3600 or not ZBX.state["configured"]:
            try:
                ZBX.configure(CFG, snmp_expected())
                last_conf = time.time()
            except Exception as e:
                log.warning("configuration Zabbix impossible pour l'instant : %s", e)
                ZBX.token = None
        if ZBX.state["configured"] and SCAN.get("last_scan") and time.time() - last_sync > 1800:
            try:
                mdl, _ = current()
                ZBX.sync_hosts(list(mdl.nodes.values()))
                last_sync = time.time()
            except Exception as e:
                log.warning("synchronisation Zabbix : %s", e)
                ZBX.token = None
        ZBX.poll()
        time.sleep(60)


# ---------------------------------------------------------------- métriques

def _esc(v):
    return str(v if v is not None else "").replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ")


def _line(name, labels, value):
    lab = ",".join(f'{k}="{_esc(v)}"' for k, v in labels.items())
    return f"{name}{{{lab}}} {value}" if lab else f"{name} {value}"


def metrics_text():
    out = [_line("cockpit_last_scan_timestamp_seconds", {}, SCAN.get("last_scan") or 0),
           _line("cockpit_scan_duration_seconds", {}, SCAN.get("scan_duration") or 0)]
    mdl, _ = current()
    per = {}
    for n in mdl.nodes.values():
        if n["role"] in ("subnet", "site", "internet"):
            continue
        per[(n.get("site") or "", n.get("subnet") or "")] = per.get((n.get("site") or "", n.get("subnet") or ""), 0) + 1
        if n.get("ip"):
            out.append(_line("cockpit_device_info", {"ip": n["ip"], "name": n["name"], "mac": n.get("mac"), "vendor": n.get("vendor"),
                                                     "dns": n.get("dns"), "netbios": n.get("netbios"), "role": n["role_label"],
                                                     "site": n.get("site"), "subnet": n.get("subnet"), "os": n.get("os")}, 1))
        if n.get("new") and n.get("ip"):
            dev = SCAN["devices"].get(n["ip"], {})
            out.append(_line("cockpit_device_first_seen_timestamp_seconds",
                             {"ip": n["ip"], "mac": n.get("mac"), "vendor": n.get("vendor") or "inconnu",
                              "hostname": n["name"], "site": n.get("site")}, dev.get("new_since") or 0))
        val = {"up": 1, "warning": 1, "critical": 1, "down": 0, "off": 0, "absent": 0}.get(n["status"], -1)
        out.append(_line("cockpit_node_up", {"node": n["id"], "name": n["name"], "role": n["role"], "status": n["status"],
                                            "site": n.get("site"), "critical": str(n["critical"]).lower()}, val))
    for (site, subnet), c in per.items():
        out.append(_line("cockpit_devices", {"site": site, "subnet": subnet}, c))
    for k, v in M.stats(mdl).items():
        out.append(_line("cockpit_nodes", {"status": k}, v))
    if VC or PVE:
        st = virt()
        out.append(_line("cockpit_vmware_up", {"error": st.get("error")}, 1 if st["up"] else 0))
        if st["up"]:
            for h in st["hosts"]:
                lab = {"host": h["name"], "cluster": h.get("cluster") or ""}
                out.append(_line("cockpit_vmware_host_connected", dict(lab, state=h["state"]), 1 if h["state"] == "connected" else 0))
                out.append(_line("cockpit_vmware_host_maintenance", lab, 1 if h["maintenance"] else 0))
                if h.get("cpu_pct") is not None:
                    out.append(_line("cockpit_vmware_host_cpu_percent", lab, h["cpu_pct"]))
                if h.get("mem_pct") is not None:
                    out.append(_line("cockpit_vmware_host_mem_percent", lab, h["mem_pct"]))
            for v in st["vms"]:
                lab = {"vm": v["name"], "host": v.get("host") or ""}
                out.append(_line("cockpit_vmware_vm_powered_on", lab, 1 if v["power"] == "poweredOn" else 0))
                if v.get("cpu_pct") is not None and v["power"] == "poweredOn":
                    out.append(_line("cockpit_vmware_vm_cpu_percent", lab, v["cpu_pct"]))
                if v.get("mem_pct") is not None and v["power"] == "poweredOn":
                    out.append(_line("cockpit_vmware_vm_mem_percent", lab, v["mem_pct"]))
            for d in st.get("datastores") or []:
                lab = {"datastore": d["name"]}
                if d.get("used_pct") is not None:
                    out.append(_line("cockpit_vmware_datastore_used_percent", lab, d["used_pct"]))
                    out.append(_line("cockpit_vmware_datastore_free_bytes", lab, d["free_gb"] * 1073741824))
            seen = set()
            for a in st["alarms"]:
                if (a["entity"], a["alarm"]) in seen:
                    continue
                seen.add((a["entity"], a["alarm"]))
                out.append(_line("cockpit_vmware_alarm", {"entity": a["entity"], "alarm": a["alarm"], "status": a["status"]}, 1))
    if UNF:
        out.append(_line("cockpit_unifi_up", {"error": UNF.state["error"]}, 1 if UNF.state["up"] else 0))
    for d, p, sev, what in gear_problems():
        n = gear_node(mdl, d)
        out.append(_line("cockpit_gear_problem", {"node": n.get("id"), "name": n.get("name") or d["ip"], "kind": d["kind"], "what": what, "level": sev}, 1))
    for d in GEAR.state["devices"]:
        n = gear_node(mdl, d)
        for v in d["values"]:
            if v.get("value") is not None:
                out.append(_line("cockpit_gear_value", {"node": n.get("id"), "name": n.get("name") or d["ip"], "key": v["key"], "unit": v["unit"]}, v["value"]))
    names = set()
    for s in BACKUPS:
        out.append(_line("cockpit_backup_source_up", {"source": s.name, "error": s.state["error"]}, 1 if s.state["up"] else 0))
        for j in s.state["jobs"]:
            if (s.name, j["name"], j["target"]) in names:
                continue
            names.add((s.name, j["name"], j["target"]))
            out.append(_line("cockpit_backup_problem", {"source": s.name, "name": j["name"], "target": j["target"], "result": j["result"]}, backups.LEVEL.get(j["result"], 0)))
            if j["last"]:
                out.append(_line("cockpit_backup_last_timestamp_seconds", {"source": s.name, "name": j["name"], "target": j["target"]}, round(j["last"])))
    if ZBX:
        out.append(_line("cockpit_zabbix_up", {}, 1 if ZBX.state["up"] else 0))
        for p in ZBX.state["problems"]:
            out.append(_line("cockpit_zabbix_problem", {"host": p["host"], "problem": p["problem"], "severity": p["severity"],
                                                       "priority": p["priority"]}, 1))
    if S.accounts(CFG):
        out.append(_line("cockpit_snmp_devices", {}, len(SNMP_STATE["devices"])))
    return "\n".join(out) + "\n"


# ---------------------------------------------------------------- HTTP

def csv_cell(value):
    """Texte d'une cellule du CSV. Les noms viennent du réseau (NetBIOS, DNS, agents) : une valeur qui commencerait
    par = + - @ ou une tabulation deviendrait une formule dans Excel ou LibreOffice, elle est précédée d'une apostrophe."""
    text = str(value or "")
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


def probe_address(value):
    """Une adresse IP, et rien d'autre, devient une cible de sonde (les IP d'agents ou de LLDP viennent du réseau)."""
    try:
        ipaddress.ip_address(str(value))
        return bool(value)
    except ValueError:
        return False


def ipv4(value):
    return probe_address(value) and ":" not in str(value)      # nmap ne mélange pas IPv4 et IPv6 dans une même sonde


def inventory_csv():
    mdl, _ = current()
    rows = M.inventory(mdl)
    buf = io.StringIO()
    cols = ["status", "name", "dns", "netbios", "ip", "mac", "vendor", "type", "site", "subnet", "switch", "port", "vlan", "os", "sources"]
    w = csv.writer(buf, delimiter=";")
    w.writerow(["État", "Nom", "DNS", "NetBIOS", "IP", "MAC", "Constructeur", "Type", "Site", "Réseau", "Switch", "Port", "VLAN", "OS", "Vu par"])
    for r in rows:
        w.writerow([csv_cell(r.get(c)) for c in cols])
    return "\ufeff" + buf.getvalue()


CSP = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
       "font-src 'self'; connect-src 'self'; frame-ancestors 'self'; base-uri 'none'; form-action 'self'; object-src 'none'")


FORWARD_HEADERS = ("X-Forwarded-For", "Forwarded", "X-Real-IP", "X-Forwarded-Proto", "X-Forwarded-Host")
# Le nom demandé n'est pas l'un de ceux du cockpit (voir auth.known_host). Le nom reçu n'est jamais recopié dans la page.
UNKNOWN_HOST = ("NetCockpit only answers under its own names without a password: open it by its IP address, "
                "or add this name to COCKPIT_HOSTNAMES in .env, then run ./setup.sh")
UNKNOWN_HOST_PAGE = ("<!DOCTYPE html><html><head><meta charset=\"utf-8\"><title>NetCockpit</title></head>"
                     "<body style=\"font-family:sans-serif;max-width:640px;margin:60px auto;line-height:1.5\">"
                     "<h1>NetCockpit</h1>"
                     "<p>NetCockpit ne s'ouvre sans mot de passe que sous ses propres noms : ouvre-le par son adresse IP, "
                     "ou ajoute ce nom à <code>COCKPIT_HOSTNAMES</code> dans <code>.env</code>, puis relance "
                     "<code>./setup.sh</code>.</p>"
                     "<p>NetCockpit only opens without a password under its own names: open it by its IP address, "
                     "or add this name to <code>COCKPIT_HOSTNAMES</code> in <code>.env</code>, then run "
                     "<code>./setup.sh</code>.</p></body></html>")
MAX_BODY = 1_000_000


def quiet_mute(alert, old=None):
    """« Masquer » coupe aussi Telegram, Discord et l'e-mail : un silence Alertmanager de la même durée.
    True si les notifications se taisent, False si Alertmanager n'a pas répondu, None s'il n'y en a pas (installation légère)."""
    if C.LIGHT:
        return None
    lab = dict(alert.get("labels") or {})
    if alert.get("source") == "Zabbix":       # ces problèmes passent par la règle ZabbixProbleme (prometheus/rules/zabbix-snmp.yml)
        lab = {"alertname": "ZabbixProbleme", "host": lab.get("host"), "problem": alert.get("name"), "severity": alert.get("severity")}
    lab = {k: v for k, v in lab.items() if k not in ("__name__", "alertstate")}
    m = MUTES.info(alert["id"]) or {}
    sid = SRC.silence(lab, m.get("until"), m.get("by"))
    if sid:
        MUTES.link(alert["id"], sid)
    if old:
        SRC.unsilence(old)                    # masquée à nouveau, pour une autre durée : l'ancien silence ne sert plus
    _cache["t"] = 0
    return bool(sid)


class Handler(BaseHTTPRequestHandler):
    server_version = "cockpit/2.0"
    timeout = 30   # a silent client frees its thread after 30 s instead of holding it forever

    def log_message(self, fmt, *args):
        log.debug("%s - %s", self.address_string(), fmt % args)

    def _send(self, code, body, ctype="application/json; charset=utf-8", headers=None):
        if isinstance(body, (dict, list)):
            body = json.dumps(body, ensure_ascii=False, default=str)
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "SAMEORIGIN")
        self.send_header("Referrer-Policy", "same-origin")
        # Scripts only from the cockpit itself: an injected <script> or onclick= cannot run.
        self.send_header("Content-Security-Policy", CSP)
        self.send_header("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        try:
            self.end_headers()
            self.wfile.write(body)
        except ConnectionError:              # page fermée avant la fin de la réponse : rien à signaler, plus rien à envoyer
            self.close_connection = True

    def _gate(self, path, write=False):
        """True si la requête peut continuer ; sinon la réponse (401 ou page de connexion) est envoyée.
        write : la requête agit (POST) ; un réseau de confiance n'en dispense pas de la connexion (voir auth.allowed)."""
        # Le contrôle se fait sur le chemin tel qu'il est écrit : un segment « . » ou « .. » ferait qu'un chemin public
        # (/agents/, /login…) désigne en réalité un autre fichier. Aucun lien de l'interface n'en contient.
        if any(seg in (".", "..") for seg in path.split("/")):
            self._send(400, {"error": "bad path"})
            return False
        forwarded = any(self.headers.get(h) for h in FORWARD_HEADERS)
        host = self.headers.get("Host")
        if auth.allowed(path, self.client_address[0], self.headers.get("Cookie"), forwarded,
                        self.headers.get("Authorization"), write=write, host=host):
            return True
        api = path.startswith("/api/") or path == "/metrics"
        if not auth.active() and not auth.misconfigured() and not auth.known_host(host):
            # Sans mot de passe, il n'y a pas de page de connexion où se rabattre : on dit quoi faire.
            if api:
                self._send(421, {"error": UNKNOWN_HOST})
            else:
                self._send(421, UNKNOWN_HOST_PAGE, "text/html; charset=utf-8")
            return False
        if api:
            self._send(401, {"error": "login required"})
        else:
            self._send(302, b"", "text/plain", {"Location": "/login"})
        return False

    def do_GET(self):
        url = urlparse(self.path)
        if not self._gate(url.path):
            return
        if url.path in ("/login", "/login/"):
            return self._send(200, (C.STATIC_DIR / "login.html").read_bytes(), "text/html; charset=utf-8",
                              {"Cache-Control": "no-store"})
        if url.path == "/api/auth":
            return self._send(200, {"required": auth.active(), "misconfigured": auth.misconfigured()})
        qs = {k: v[0] for k, v in parse_qs(url.query).items()}
        site = qs.get("site") or None
        try:
            p = url.path
            if p == "/api/overview":
                return self._send(200, overview(site))
            if p == "/api/graph":
                mdl, _ = current()
                return self._send(200, dict(link_traffic(M.graph_view(mdl, site), mdl), features=features(), stats=M.stats(mdl, site)))
            if p == "/api/inventory":
                mdl, _ = current()
                return self._send(200, {"rows": M.inventory(mdl), "features": features()})
            if p == "/api/inventory.csv":
                return self._send(200, inventory_csv(), "text/csv; charset=utf-8",
                                  {"Content-Disposition": 'attachment; filename="inventaire-reseau.csv"'})
            if p == "/api/vmware":
                mdl, _ = current()
                return self._send(200, M.vmware_view(mdl, virt(), site))
            if p == "/api/switches":
                mdl, _ = current()
                v = M.switches_view(mdl, traffic(), site)
                v["unifi"] = features()["unifi"]
                v["snmp"] = {"configured": bool(S.accounts(CFG)), "errors": SNMP_STATE["errors"], "waiting": SNMP_STATE.get("waiting") or []}
                return self._send(200, v)
            if p == "/api/vlans":
                mdl, _ = current()
                return self._send(200, dict(vlans.view(mdl, site), snmp=bool(S.accounts(CFG))))
            if p == "/api/history":
                days = qs.get("days", "30")
                return self._send(200, HIST.view(site, int(days) if days.isdigit() and 0 < int(days) <= 180 else 30))
            if p == "/api/advice":
                return self._send(200, advice_view(site))
            if p == "/api/alerts":
                mdl, live = current()
                shown, muted = site_alerts(mdl, live, site, with_muted=True)
                return self._send(200, {"alerts": shown, "muted": muted, "features": features()})
            if p == "/api/report":
                mdl, _ = current()
                return self._send(200, report.collect(mdl, virt(), SNMP_STATE["devices"], features(), C.LIGHT))
            if p == "/api/services":
                return self._send(200, services())
            if p == "/api/node":
                d = node_detail(qs.get("id", ""))
                return self._send(200, d) if d else self._send(404, {"error": "équipement introuvable"})
            if p == "/api/setup":
                return self._send(200, setup_status())
            if p == "/api/agent-token":
                code, body = agent_token_answer(self.headers.get("Cookie"))
                return self._send(code, body, headers={"Cache-Control": "no-store"})
            if p == "/api/briefing":
                title, body = BRIEF.build()
                return self._send(200, {"title": title, "body": body}, headers={"Cache-Control": "no-store"})
            if p == "/api/features":
                return self._send(200, features())
            if p == "/api/building":
                return self._send(200, building_view(site))
            if p == "/api/nodegraph":
                return self._send(200, nodegraph(qs.get("hide_devices", "1") == "1", site))
            if p == "/metrics":
                return self._send(200, metrics_text(), "text/plain; version=0.0.4; charset=utf-8")
            if p in ("/health", "/-/healthy"):
                return self._send(200, {"ok": True})
            path = "index.html" if p in ("/", "") else p.lstrip("/")
            f = (C.STATIC_DIR / path).resolve()
            if C.STATIC_DIR in f.parents and f.is_file():
                ctype = mimetypes.guess_type(f.name)[0] or "application/octet-stream"
                if ctype.startswith("text/") or ctype.endswith("javascript"):
                    ctype += "; charset=utf-8"
                return self._send(200, f.read_bytes(), ctype, {"Cache-Control": "no-cache"})
            return self._send(404, {"error": "introuvable"})
        except BrokenPipeError:
            pass
        except Exception:
            # Le détail reste dans le journal : un message d'exception peut contenir une adresse interne, un chemin ou
            # l'URL d'une source avec son identifiant, et l'écran mural lit l'API sans connexion.
            log.exception("erreur HTTP %s", self.path)
            return self._send(500, {"error": "internal error, see the cockpit log"})

    def _same_origin(self):
        """A browser sends Origin on POST: refuse requests started by another site (CSRF),
        including on trusted networks where no login is asked."""
        origin = self.headers.get("Origin")
        if origin is None:          # not a browser (curl, scripts): nothing to forge
            return True
        if origin == "null":        # sandboxed page or file:// : never the cockpit itself
            return False
        # Behind a reverse proxy, Host is often rewritten (nginx sends its upstream name by default):
        # the browser's own Sec-Fetch-Site header, which no web page can set, then says it is the same origin.
        if (self.headers.get("Sec-Fetch-Site") or "").lower() == "same-origin":
            return True
        return urlparse(origin).netloc.lower() == (self.headers.get("Host") or "").lower()

    def do_POST(self):
        url = urlparse(self.path)
        if not self._same_origin():
            return self._send(403, {"error": "cross-site request refused"})
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = -1
        if length < 0:
            return self._send(400, {"error": "bad Content-Length"})
        # Nothing is read from a client that is not allowed in (except to sign in or out).
        if url.path not in ("/api/login", "/api/logout") and not self._gate(url.path, write=True):
            return
        try:
            body = json.loads(self.rfile.read(min(length, MAX_BODY)) or b"{}") if length else {}
        except (ValueError, RecursionError):
            body = {}
        if not isinstance(body, dict):
            body = {}
        if url.path == "/api/login":
            if auth.misconfigured():
                return self._send(503, {"error": "no password set: run ./setup.sh"})
            who = auth.client_ip(self.client_address[0], self.headers.get_all("X-Forwarded-For"))
            ok, wait = auth.check_password(who, str(body.get("password") or ""))
            if wait:
                return self._send(429, {"error": "too many attempts", "retry_after": wait})
            if not ok:
                log.warning("connexion refusée depuis %s", who)
                return self._send(401, {"error": "wrong password"})
            token, age = auth.new_session()
            # En HTTPS, direct ou derrière un reverse proxy, le cookie ne doit jamais repartir en clair.
            direct = getattr(self.server, "tls", False)
            secure = "; Secure" if direct or (self.headers.get("X-Forwarded-Proto") or "").lower() == "https" else ""
            return self._send(200, {"ok": True}, headers={
                "Set-Cookie": f"{auth.COOKIE_TLS if direct else auth.COOKIE}={token}; Max-Age={age}; Path=/; HttpOnly; SameSite=Lax{secure}"})
        if url.path == "/api/logout":
            cookies = self.headers.get("Cookie")
            for _ in range(2):                   # la session HTTPS, puis celle du port 8088 si ce navigateur a les deux
                auth.revoke(auth.cookie_value(cookies))
                cookies = (cookies or "").replace(auth.COOKIE_TLS + "=", "_=")
            direct = getattr(self.server, "tls", False)
            name, secure = (auth.COOKIE_TLS, "; Secure") if direct else (auth.COOKIE, "")
            return self._send(200, {"ok": True}, headers={"Set-Cookie": f"{name}=; Max-Age=0; Path=/; HttpOnly; SameSite=Lax{secure}"})
        try:
            if url.path == "/api/rescan":
                RESCAN.set()
                return self._send(202, {"ok": True})
            if url.path == "/api/ack":
                aid = body.get("id")
                if not isinstance(aid, str) or not aid or len(aid) > 200:
                    return self._send(400, {"error": "id must be text"})
                if body.get("release"):
                    ACKS.release(aid)
                    return self._send(200, {"ok": True})
                if not ACKS.take(aid, body.get("by") if isinstance(body.get("by"), str) else ""):
                    return self._send(400, {"error": "a first name is needed"})
                return self._send(200, {"ok": True})
            if url.path == "/api/mute":
                aid = body.get("id")
                if not isinstance(aid, str) or not aid or len(aid) > 200:
                    return self._send(400, {"error": "id must be text"})
                if body.get("unmute"):
                    sid = MUTES.silence_of(aid)
                    MUTES.unmute(aid)
                    quiet = bool(sid) and not SRC.unsilence(sid)
                    _cache["t"] = 0
                    return self._send(200, {"ok": True, "quiet": quiet})
                dur = body.get("for")
                if isinstance(dur, str) and dur in MUTE_FOR:
                    seconds = MUTE_FOR[dur]
                elif isinstance(dur, int) and not isinstance(dur, bool):
                    seconds = dur * 60          # durée au choix, en minutes
                else:
                    return self._send(400, {"error": "for: 1h, 24h, never or a number of minutes"})
                mdl, live = current()
                alert = next((a for a in live["alerts"] if a.get("id") == aid), None)
                if not alert:
                    return self._send(404, {"error": "this alert is over"})
                by = body.get("by") if isinstance(body.get("by"), str) else ""
                old = MUTES.silence_of(aid)
                if not MUTES.mute(aid, by, seconds, alert.get("severity")):
                    return self._send(400, {"error": "a first name and a duration from 1 minute to 90 days are needed"})
                return self._send(200, {"ok": True, "quiet": quiet_mute(alert, old)})
            if url.path == "/api/building":
                code, out = building_post(body)
                return self._send(code, out)
            if url.path == "/api/briefing/send":
                ok = BRIEF.send_now()
                if ok is None:
                    return self._send(429, {"error": "one briefing per minute"})
                return self._send(200, {"ok": True}) if ok else self._send(502, {"error": "Alertmanager did not take the briefing"})
            if url.path == "/api/ai/explain":
                if not isinstance(body.get("id", ""), str):
                    return self._send(400, {"error": "id must be text"})
                d = node_detail(body.get("id", ""))
                if not d:
                    return self._send(404, {"error": "équipement introuvable"})
                return self._send(200, ai.explain_node(d, "en" if body.get("lang") == "en" else "fr"))
            if url.path == "/api/ai/summary":
                mdl, live = current()
                return self._send(200, ai.summarize(overview(), M.alerts_view(mdl, live["alerts"]), "en" if body.get("lang") == "en" else "fr"))
            return self._send(404, {"error": "introuvable"})
        except Exception:
            log.exception("erreur HTTP POST %s", self.path)
            return self._send(500, {"error": "internal error, see the cockpit log"})


def main():
    log.info("cockpit démarré sur le port %d · sites : %s · vCenter : %s · Zabbix : %s · SNMP : %s · IA : %s",
             C.PORT, ", ".join(s["name"] for s in CFG["sites"]) or "auto", " + ".join(n for n, x in (("vCenter", VC), ("Proxmox", PVE)) if x) or "non",
             "oui" if ZBX else "non", "oui" if S.accounts(CFG) else "non", (ai.info() or {}).get("provider", "non"))
    if auth.misconfigured():
        log.error("connexion activée mais COCKPIT_PASSWORD est vide : l'interface reste fermée. Lance ./setup.sh")
    elif not auth.active():
        log.warning("interface SANS mot de passe (COCKPIT_AUTH=off) : toute personne du réseau peut la consulter")
    elif not auth.METRICS_KEY:
        log.warning("pas de COCKPIT_METRICS_KEY : /metrics répond à tous les conteneurs Docker de la machine. Lance ./setup.sh")
    C.TARGETS_DIR.mkdir(parents=True, exist_ok=True)
    try:
        write_targets()
    except Exception:
        log.exception("écriture initiale des cibles")
    threading.Thread(target=scan_loop, daemon=True, name="scan").start()
    if PROBES:
        log.info("installation légère : cockpit, scan et carte ; une sonde par minute (./setup.sh --full pour tout ajouter)")
        threading.Thread(target=PROBES.loop, daemon=True, name="probes").start()
    else:
        FORECAST.get()                               # first disk forecast in the background
    if VC or PVE or UNF:
        threading.Thread(target=vcenter_loop, daemon=True, name="vcenter").start()
    threading.Thread(target=history_loop, daemon=True, name="history").start()
    if CFG["snmp"]["devices"]:
        threading.Thread(target=gear_loop, daemon=True, name="gear").start()
    if BACKUPS:
        threading.Thread(target=backups_loop, daemon=True, name="backups").start()
    if ZBX:
        threading.Thread(target=zabbix_loop, daemon=True, name="zabbix").start()
    if BRIEF.schedule:
        log.info("brief du matin : %s, jours %s", BRIEF.schedule.label(), ",".join(map(str, sorted(BRIEF.schedule.days))))
        threading.Thread(target=BRIEF.loop, daemon=True, name="briefing").start()
    names = ["localhost", "127.0.0.1", *sorted(auth.own_names()), auth.host_name(C.ENV("COCKPIT_PUBLIC_URL", "")) or "", *scanner.own_addresses()]
    HTTPS["port"] = tls.start(tls.port(C.ENV("COCKPIT_HTTPS_PORT", "8443")), Handler, C.DATA_DIR / "tls", [n for n in names if n])
    ThreadingHTTPServer(("0.0.0.0", C.PORT), Handler).serve_forever()  # nosec B104 - runs in its container, published by docker-compose


if __name__ == "__main__":
    main()
