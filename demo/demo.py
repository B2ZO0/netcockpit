"""NetCockpit demo: a fully simulated two-site network (no real scan, no credentials needed).

    docker compose -f docker-compose.demo.yml up --build      -> http://localhost:8088
    or:  pip install pyyaml requests && python demo/demo.py

Everything (nmap, vCenter, SNMP, Zabbix, Prometheus, Alertmanager, Loki, AI) is simulated in-process.
All names and IP addresses are fictitious (RFC 1918 / RFC 5737 documentation ranges)."""
import json, math, os, random, re, sys, tempfile, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

random.seed(7)
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
APP = next(p for p in (os.environ.get("COCKPIT_APP_DIR"), "/app/app", os.path.join(ROOT, "cockpit", "app")) if p and os.path.isdir(p))
CONFIG_SRC = next(p for p in ("/config/cockpit.example.yml", os.path.join(ROOT, "config", "cockpit.example.yml")) if os.path.isfile(p))
WORK = tempfile.mkdtemp(prefix="netcockpit-demo-")
LIGHT = os.environ.get("DEMO_LIGHT") == "1"   # the light install (./setup.sh --light): no metrics, logs, Zabbix or agents
WITH_SNMP = os.environ.get("DEMO_SNMP", "1") == "1"
PORT = os.environ.get("COCKPIT_PORT", "8088")
FAKE = "http://127.0.0.1:19090"
# DEMO_AUTH=on (with COCKPIT_PASSWORD): the demo asks for the password, as a real install (used by CI)
# Sample data only: the demo opens under any name (a real install only does under its own names, see auth.known_host)
os.environ.setdefault("COCKPIT_HOSTNAMES", "*")
os.environ.setdefault("COCKPIT_HTTPS_PORT", "0")
os.environ.update(COCKPIT_AUTH=os.environ.get("DEMO_AUTH", "off"), COCKPIT_PORT=PORT, COCKPIT_CONFIG=f"{WORK}/cockpit.yml", COCKPIT_TARGETS_DIR=f"{WORK}/targets",
                  COCKPIT_DATA_DIR=f"{WORK}/data", PROMETHEUS_URL=FAKE, ALERTMANAGER_URL=FAKE, LOKI_URL=FAKE,
                  GRAFANA_PUBLIC_URL="http://localhost:3000", ZABBIX_URL=FAKE, ZABBIX_PUBLIC_URL="http://localhost:8081",
                  ZABBIX_ADMIN_PASSWORD="demo-password", ZABBIX_GRAFANA_PASSWORD="demo",
                  VCENTER_URL="https://vcenter.example.local/sdk", VCENTER_USER="readonly@vsphere.local", VCENTER_PASSWORD="demo",
                  AI_PROVIDER="openai", AI_BASE_URL=FAKE + "/v1", AI_MODEL="demo-model")
if LIGHT:
    os.environ.update(INSTALL_MODE="light", GRAFANA_PUBLIC_URL="", ZABBIX_URL="", ZABBIX_PUBLIC_URL="")
cfg = open(CONFIG_SRC, encoding="utf-8").read()
if WITH_SNMP:
    cfg = cfg.replace('community: ""          # or', 'community: "demo"      # or').replace(
        "devices: []            # IPs", "devices: [10.10.0.250, 10.10.0.251, 10.10.0.252, 10.20.0.250, 10.10.0.30, 10.10.0.60, 10.10.0.62]   # IPs")
cfg = cfg.replace("http_checks:\n", 'http_checks:\n  - { name: Intranet, url: "https://intranet.example.local" }\n  - { name: Public website, url: "https://www.example.com" }\n')
open(f"{WORK}/cockpit.yml", "w", encoding="utf-8").write(cfg)

sys.path.insert(0, APP)
import scanner, snmp

DEV = {}   # ip -> rec
def mac(i, j, pre="3c:52:82"): return f"{pre}:{i:02x}:{j:02x}:{random.randint(0,255):02x}"
def add(ip, vendor, ports, dns=None, nb=None, pre="00:11:22", local=True):
    DEV[ip] = {"ip": ip, "mac": mac(int(ip.split('.')[2]), int(ip.split('.')[3]), pre) if local else None,
               "vendor": vendor if local else None, "hostname": f"{dns}.example.local" if dns else None, "ports": ports,
               "netbios": nb, "_vendor": vendor, "_mac_pre": pre}

# Bâtiment 1 (local, ARP => MAC/constructeur)
add("10.10.0.254", "Fortinet", [22, 443], pre="00:09:0f")
add("10.10.0.10", "VMware", [53, 88, 135, 389, 445, 3389], "dc01", "DC01", "00:50:56")
add("10.10.0.11", "Hewlett Packard", [53, 88, 135, 389, 445, 3389], "dc02", "DC02", "94:57:a5")
for i, n in ((5, "esx01"), (6, "esx02")):
    add(f"10.10.0.{i}", "Dell Inc.", [22, 80, 443, 902], n, None, "b0:26:28")
add("10.10.0.7", "VMware", [22, 443], "vcenter", None, "00:50:56")
add("10.10.0.30", "Synology Incorporated", [22, 80, 443, 445, 5000], "nas01", "NAS01", "00:11:32")
add("10.10.0.62", "American Power Conversion", [80, 443], "ups-rack", None, "00:c0:b7")
add("10.10.0.31", "Hewlett Packard", [22, 135, 445, 3389], "srv-backup", "BACKUP01", "94:57:a5")
add("10.10.0.250", "Aruba, a Hewlett Packard Enterprise Company", [22, 23, 80, 443], None, None, "88:3a:30")
add("10.10.0.251", "Aruba, a Hewlett Packard Enterprise Company", [22, 80, 443], None, None, "88:3a:30")
add("10.10.0.252", "Aruba, a Hewlett Packard Enterprise Company", [22, 80, 443], None, None, "88:3a:30")
add("10.10.0.245", "Ubiquiti Inc", [22, 443], None, None, "fc:ec:da")
add("10.10.0.246", "Ubiquiti Inc", [22, 443], None, None, "fc:ec:da")
add("10.10.0.60", "Kyocera Display", [80, 443, 9100], "prn-ground", None, "00:17:c8")
add("10.10.0.61", "Ricoh Company", [80, 443, 9100], "prn-finance", None, "00:26:73")
VMS = [("FILESRV01", "10.10.0.20", "esx01", "Microsoft Windows Server 2022 (64-bit)", 4, 16),
       ("APPSRV01", "10.10.0.21", "esx02", "Microsoft Windows Server 2022 (64-bit)", 8, 32),
       ("RDS01", "10.10.0.22", "esx02", "Microsoft Windows Server 2022 (64-bit)", 8, 48),
       ("SQL01", "10.10.0.23", "esx01", "Microsoft Windows Server 2019 (64-bit)", 8, 64),
       ("PRINTSRV01", "10.10.0.24", "esx02", "Microsoft Windows Server 2019 (64-bit)", 2, 8),
       ("glpi", "10.10.0.41", "esx01", "Debian GNU/Linux 12 (64-bit)", 2, 4),
       ("web01", "10.10.0.40", "esx02", "Ubuntu Linux (64-bit)", 2, 4),
       ("monitoring", "10.10.0.50", "esx01", "Debian GNU/Linux 12 (64-bit)", 4, 8),
       ("DC01", "10.10.0.10", "esx01", "Microsoft Windows Server 2022 (64-bit)", 2, 8),
       ("vcenter", "10.10.0.7", "esx01", "Other 3.x or later Linux (64-bit)", 4, 19),
       ("LEGACY-2012", "10.10.0.25", "esx02", "Microsoft Windows Server 2012 (64-bit)", 2, 8)]
for n, ip, h, o, c, r in VMS:
    if n in ("DC01", "vcenter", "LEGACY-2012"):
        continue
    w = "Windows" in o
    add(ip, "VMware", [135, 445, 3389] if w else [22, 80, 443], n.lower(), n if w else None, "00:50:56")
PCS1 = list(range(100, 124))
for i in PCS1:
    add(f"10.10.0.{i}", random.choice(["Dell Inc.", "Lenovo", "HP Inc."]), [135, 445], f"pc-{i:03d}", f"PC-A-{i:03d}", "3c:52:82")
for i in range(150, 156):
    add(f"10.10.0.{i}", "Yealink Network Technology", [80], None, None, "80:5e:c0")
# Bâtiment 2 (routé : pas de MAC par ARP ; NetBIOS donne nom + MAC des Windows)
add("10.20.0.250", "Aruba", [22, 80, 443], None, None, "88:3a:30", local=False)
add("10.20.0.245", "Ubiquiti", [22, 443], None, None, "fc:ec:da", local=False)
add("10.20.0.60", "Brother", [80, 9100], "prn-siteb", None, "00:80:77", local=False)
PCS2 = list(range(100, 118))
for i in PCS2:
    add(f"10.20.0.{i}", "Dell", [135, 445], f"pcb-{i:03d}", f"PC-B-{i:03d}", "3c:52:82", local=False)
for i in range(150, 154):
    add(f"10.20.0.{i}", "Yealink", [80], None, None, "80:5e:c0", local=False)
# Building 2 annex: a UniFi switch and the laptops and phones on its access point (UniFi Network controller below)
add("10.20.0.251", "Ubiquiti", [22, 443], None, None, "fc:ec:da", local=False)
for i, (v, n) in enumerate((("Intel Corporate", "laptop-sales"), ("Intel Corporate", "laptop-hr"), ("Apple", "phone-guest"))):
    add(f"10.20.0.{200 + i}", v, [], n, None, "3c:06:30", local=False)
ABSENT = {"10.10.0.117", "10.10.0.121", "10.20.0.111", "10.20.0.115", "10.10.0.153"}   # PC éteints
DOWN = {"10.10.0.24"}  # PRINTSRV01 en panne
SWITCH_DOWN = os.environ.get("DEMO_SWITCH_DOWN") == "1"   # the switch of floor 2 falls, with everything behind it
LATE = {"10.20.0.153"}  # téléphone branché après le premier scan : « nouvel équipement », comme l'alerte
NB_MAC = {ip: mac(int(ip.split('.')[2]), int(ip.split('.')[3]), "3c:52:82") for ip, d in DEV.items() if d["netbios"]}
for ip, d in DEV.items():
    if d["mac"] is None and d["netbios"]:
        pass

SWEEPS = [0]
def ping_sweep(subnet, exclude=(), dns_servers=()):
    pre = subnet.rsplit(".", 1)[0]
    out = {}
    SWEEPS[0] += 1
    first = SWEEPS[0] <= 2
    for ip, d in DEV.items():
        if first and ip in LATE:
            continue
        if ip.rsplit(".", 1)[0] == pre and (first or (ip not in ABSENT and ip not in DOWN)):
            out[ip] = {"ip": ip, "mac": d["mac"], "vendor": d["vendor"], "hostname": d["hostname"] if dns_servers else None,
                       "ports": [], "netbios": None}
    return out
scanner.ping_sweep = ping_sweep
ROUNDS = [0]
def reachable(ips, ping_only=False, chunk=256):   # light install only: everyone answers the first round, then PRINTSRV01 stops
    ROUNDS[0] += not ping_only
    return {ip: round(random.uniform(6, 9) if ping_only else random.uniform(0.2, 2), 2) for ip in ips
            if ping_only or ((ip in DEV or ip == "203.0.113.1") and (ROUNDS[0] < 2 or (ip not in ABSENT and ip not in DOWN)))}
scanner.reachable = reachable
scanner.port_scan = lambda ips, ports, chunk=64: {ip: DEV[ip]["ports"] for ip in ips}
scanner.netbios_scan = lambda ips, chunk=128: {ip: {"netbios": DEV[ip]["netbios"], "mac": NB_MAC.get(ip), "vendor": DEV[ip]["_vendor"]}
                                               for ip in ips if DEV[ip]["netbios"]}
scanner.reverse_dns = lambda ips, srv: {ip: DEV[ip]["hostname"] for ip in ips if DEV[ip]["hostname"]}
scanner.traceroute = lambda t, max_hops=20: ["10.10.0.254", "203.0.113.1"]
scanner.default_gateway = lambda: "10.10.0.254"

def macof(ip):
    return DEV[ip]["mac"] or NB_MAC.get(ip)

# ---------- SNMP simulé
SW = {"10.10.0.250": {"name": "SW-CORE", "n": 24}, "10.10.0.251": {"name": "SW-A-FLOOR1", "n": 48},
      "10.10.0.252": {"name": "SW-A-FLOOR2", "n": 24}, "10.20.0.250": {"name": "SW-SITE-B", "n": 48}}
# Site A on three levels: server room, then one switch per floor (the building view proposes them on its own)
PLUG = {"10.10.0.250": {1: "10.10.0.5", 2: "10.10.0.5", 3: "10.10.0.6", 4: "10.10.0.6", 5: "10.10.0.11",
                          6: "10.10.0.30", 7: "10.10.0.31", 20: "10.10.0.245"},
        "10.10.0.251": {**{k: f"10.10.0.{100 + k - 1}" for k in range(1, 15)}, 30: "10.10.0.60",
                          **{32 + k: f"10.10.0.{150 + k}" for k in range(4)}, 40: "10.10.0.246"},
        "10.10.0.252": {**{k: f"10.10.0.{114 + k - 1}" for k in range(1, 11)}, 20: "10.10.0.61", 13: "10.10.0.154", 14: "10.10.0.155"},
        "10.20.0.250": {**{k: f"10.20.0.{100 + k - 1}" for k in range(1, 15)}, 30: "10.20.0.60",
                           **{32 + k: f"10.20.0.{150 + k}" for k in range(4)}}}
UPL = {"10.10.0.250": {24: ("SW-A-FLOOR1", "1/1/48"), 21: ("SW-A-FLOOR2", "1/1/24"), 22: ("SW-SITE-B", "1/1/48"), 23: ("FW-EDGE", "port1")},
       "10.10.0.251": {48: ("SW-CORE", "1/1/24")}, "10.10.0.252": {24: ("SW-CORE", "1/1/21")}, "10.20.0.250": {48: ("SW-CORE", "1/1/22"), 47: ("SW-B-ANNEX", "8")}}
VLANS = {10: "SITE-A", 20: "SITE-B", 30: "VOICE", 40: "GUEST-WIFI", 99: "MANAGEMENT"}
GATEWAYS = {10: "10.10.0.250", 20: "10.20.0.254", 30: "10.10.30.254", 40: "10.10.40.254", 99: "10.10.99.254"}
if SWITCH_DOWN:
    DOWN |= {"10.10.0.252", *PLUG["10.10.0.252"].values()}
def home_vlan(ip, port=0): return 20 if ip.startswith("10.20.") and port not in UPL[ip] else 10     # links between switches: 10 untagged
def tagged_vlans(ip, port):
    if port in UPL[ip]:          # between switches: every VLAN, but someone forgot the guest Wi-Fi at the other end of the Site B link
        return set(VLANS) - {home_vlan(ip, port)} - ({40} if ip == "10.20.0.250" and port == 48 else set())
    plugged = PLUG[ip].get(port, "")
    return {30} if 150 <= int(plugged.split(".")[-1] or 0) < 160 else {40, 99} if plugged.endswith((".245", ".246")) else set()
def _col(oid, vals): return {f"{oid}.{i}": str(v) for i, v in enumerate(vals, 1)}
SYN, APC, PRT = ".1.3.6.1.4.1.6574", ".1.3.6.1.4.1.318.1.1.1", ".1.3.6.1.2.1.43"
GEAR = {
    "10.10.0.30": {f"{SYN}.1.1.0": "1", f"{SYN}.1.3.0": "1", f"{SYN}.1.4.1.0": "1", f"{SYN}.1.2.0": "43",
                   **_col(f"{SYN}.3.1.1.2", ["Volume 1", "Volume 2"]), **_col(f"{SYN}.3.1.1.3", [1, 1]), **_col(f"{SYN}.3.1.1.4", [5.1e12, 1.02e12]), **_col(f"{SYN}.3.1.1.5", [16e12, 8e12]),
                   **_col(f"{SYN}.2.1.1.2", [f"Disk {k}" for k in range(1, 7)]), **_col(f"{SYN}.2.1.1.5", [1] * 6), **_col(f"{SYN}.2.1.1.6", [36, 37, 37, 38, 36, 35])},
    "10.10.0.62": {f"{APC}.4.1.1.0": "2", f"{APC}.2.1.1.0": "2", f"{APC}.2.2.4.0": "1", f"{APC}.2.2.1.0": "100", f"{APC}.2.2.3.0": "0:0:42:00.00", f"{APC}.4.2.3.0": "34", f"{APC}.2.2.2.0": "26"},
    "10.10.0.60": {f"{PRT}.5.1.1.1.1": "3", f"{PRT}.10.2.1.4.1.1": "48213", **_col(f"{PRT}.11.1.1.6.1", ["Black Toner", "Cyan Toner", "Magenta Toner", "Yellow Toner"]),
                   **_col(f"{PRT}.11.1.1.9.1", [62, 7, 41, 55]), **_col(f"{PRT}.11.1.1.8.1", [100] * 4)},
}
def fake_walk(ip, community, oid, timeout=60, tool="snmpwalk", octets=False):
    if ip in GEAR:
        g = dict(GEAR[ip], **{snmp.OID["sysObjectID"]: ".1.3.6.1.4.1.8072.3.2.10"})
        return {"": g[oid]} if oid in g else {k[len(oid) + 1:]: v for k, v in g.items() if k.startswith(oid + ".")}
    if ip not in SW:
        return {}
    sw = SW[ip]; n = sw["n"]
    O = snmp.OID
    if oid == O["sysName"]: return {"": sw["name"]}
    if oid == O["sysDescr"]: return {"": "Aruba JL075A 3810M-16SFP+-2-slot Switch, revision KB.16.10"}
    if oid == O["ifName"]:
        return {**{str(k): f"1/1/{k}" for k in range(1, n + 1)}, **({str(1000 + v): f"vlan{v}" for v in GATEWAYS} if ip == "10.10.0.250" else {})}
    if oid == O["ifType"]: return {str(1000 + v): "136" for v in GATEWAYS} if ip == "10.10.0.250" else {}
    if oid == O["ifAlias"]: return {str(k): ("UPLINK" if k in UPL[ip] else "") for k in range(1, n + 1)}
    if oid == O["ifHighSpeed"]: return {str(k): ("10000" if k in UPL[ip] else "1000") for k in range(1, n + 1)}
    if oid == O["ifOperStatus"]: return {str(k): ("1" if k in UPL[ip] or (k in PLUG[ip] and PLUG[ip][k] not in ABSENT) else "2") for k in range(1, n + 1)}
    if oid == O["basePortIfIndex"]: return {str(k): str(k) for k in range(1, n + 1)}
    if oid == O["qFdbPort"]:
        out = {}
        for port, dip in PLUG[ip].items():
            m = macof(dip)
            if m: out["1." + ".".join(str(int(x, 16)) for x in m.split(":"))] = str(port)
        for port in UPL[ip]:
            for j in range(12):
                out[f"1.2.0.0.{port}.{j}.1"] = str(port)
        # VMs derrière les ESXi
        if ip == "10.10.0.250":
            for k, (nm, vip, h, *_ ) in enumerate(VMS):
                out[f"1.0.80.86.16.{k}.9"] = "1" if h == "esx01" else "3"
            for j in range(8):
                out[f"1.0.80.86.17.{j}.9"] = "1"
        return out
    V = snmp.vlans.OID
    if oid == V["qName"]: return {str(v): n for v, n in VLANS.items()}
    if oid == V["qPvid"]: return {str(k): str(home_vlan(ip, k)) for k in range(1, sw["n"] + 1)}
    if oid in (V["qEgress"], V["qUntagged"]):
        out = {}
        for v in VLANS:
            inside = {k for k in range(1, sw["n"] + 1) if v == home_vlan(ip, k) or (oid == V["qEgress"] and v in tagged_vlans(ip, k))}
            out[f"0.{v}"] = " ".join(f"{sum(0x80 >> j for j in range(8) if i * 8 + j + 1 in inside):02X}" for i in range(8))
        return out
    if ip == "10.10.0.250":      # the core switch routes between the VLANs
        if oid == V["ipForwarding"]: return {"": "1"}
        if oid == V["ipIfIndex"]: return {a: str(1000 + v) for v, a in GATEWAYS.items()}
        if oid == V["ipMask"]: return {a: "255.255.255.0" for a in GATEWAYS.values()}
    if oid == O["lldpLocPortId"]: return {str(k): f"1/1/{k}" for k in range(1, n + 1)}
    if oid == O["lldpRemSysName"]: return {f"0.{p}.1": v[0] for p, v in UPL[ip].items()}
    if oid == O["lldpRemPortId"]: return {f"0.{p}.1": v[1] for p, v in UPL[ip].items()}
    return {}
if WITH_SNMP:
    snmp.walk = fake_walk

# ---------- faux vCenter
class FakeVC:
    def __init__(s):
        hosts = []
        for i, n in ((5, "esx01"), (6, "esx02")):
            hosts.append({"moid": f"host-{i}", "name": f"{n}.example.local", "ips": [f"10.10.0.{i}"], "state": "connected",
                          "maintenance": False, "power": "poweredOn", "health": "green" if n == "esx01" else "yellow",
                          "model": "Dell Inc. PowerEdge R750", "version": "VMware ESXi 8.0.3 build-24022510", "cluster": "CL-PROD",
                          "cores": 32, "cpu_mhz_total": 32 * 2900, "cpu_mhz_used": int(32 * 2900 * (0.31 if n == "esx01" else 0.58)),
                          "cpu_pct": 31.0 if n == "esx01" else 58.4, "mem_gb": 512.0, "mem_used_gb": 301.5 if n == "esx01" else 452.3,
                          "mem_pct": 58.9 if n == "esx01" else 88.3, "uptime_s": 86400 * 41})
        vms = []
        for k, (nm, ip, h, o, c, r) in enumerate(VMS):
            on = nm != "LEGACY-2012"
            vms.append({"moid": f"vm-{k}", "name": nm, "ips": [ip] if on else [], "macs": [f"00:50:56:10:{k:02x}:09"],
                        "power": "poweredOn" if on else "poweredOff", "host": f"{h}.example.local", "hostname": nm.lower(), "os": o,
                        "tools": "guestToolsRunning" if on else "guestToolsNotRunning", "health": "green", "vcpu": c, "mem_gb": float(r),
                        "cpu_pct": round(random.uniform(3, 70), 1) if on else None, "mem_pct": round(random.uniform(30, 92), 1) if on else None,
                        "disk_gb": round(random.uniform(60, 900), 1), "uptime_s": 86400 * random.randint(1, 60) if on else None})
        s.state = {"up": True, "error": "", "updated": time.time(), "links": [], "hosts": hosts, "vms": vms,
                   "datastores": [{"name": "DS-SSD-01", "type": "VMFS", "accessible": True, "capacity_gb": 3840, "free_gb": 1210, "used_pct": 68.5, "hosts": ["esx01.example.local", "esx02.example.local"]},
                                  {"name": "DS-SSD-02", "type": "VMFS", "accessible": True, "capacity_gb": 3840, "free_gb": 420, "used_pct": 89.1, "hosts": ["esx01.example.local", "esx02.example.local"]},
                                  {"name": "NAS01-NFS", "type": "NFS", "accessible": True, "capacity_gb": 16000, "free_gb": 9800, "used_pct": 38.8, "hosts": ["esx01.example.local"]}],
                   "alarms": [{"entity": "esx02.example.local", "alarm": "Host memory usage", "status": "yellow", "acknowledged": False}]}
    def poll(s): return s.state
    def network_links(s):
        L = []
        for i, n, ports in ((5, "esx01", ["1/1/1", "1/1/2"]), (6, "esx02", ["1/1/3", "1/1/4"])):
            for k, p in enumerate(ports):
                L.append({"host": f"{n}.example.local", "host_ips": [f"10.10.0.{i}"], "nic": f"vmnic{k}", "proto": "LLDP",
                          "switch": "SW-CORE", "port": p, "switch_ip": "10.10.0.250", "platform": "Aruba JL075A 3810M"})
        s.state["links"] = L
        return L

AGENTS = [("FILESRV01", "10.10.0.20", "windows"), ("APPSRV01", "10.10.0.21", "windows"), ("RDS01", "10.10.0.22", "windows"),
          ("SQL01", "10.10.0.23", "windows"), ("PRINTSRV01", "10.10.0.24", "windows"), ("DC01", "10.10.0.10", "windows"),
          ("DC02", "10.10.0.11", "windows"), ("BACKUP01", "10.10.0.31", "windows"), ("glpi", "10.10.0.41", "linux"),
          ("web01", "10.10.0.40", "linux"), ("monitoring", "10.10.0.50", "linux")]
MET = {a[0]: {"cpu": round(random.uniform(4, 60), 1), "mem": round(random.uniform(35, 85), 1), "disk": round(random.uniform(30, 80), 1),
              "uptime": 86400 * random.randint(2, 50)} for a in AGENTS}
for m in MET.values(): m["net_in"] = round(random.uniform(0.2, 40) * 1e6); m["net_out"] = round(random.uniform(0.1, 15) * 1e6)
MET["FILESRV01"]["net_out"] = 312e6; MET["BACKUP01"]["net_in"] = 284e6
MET["FILESRV01"]["disk"] = 93.4; MET["RDS01"]["cpu"] = 87.2; MET["SQL01"]["mem"] = 91.5
MET["BACKUP01"]["disk"] = 79.2; MET["SQL01"]["disk"] = 69.0; MET["APPSRV01"]["disk"] = 67.0
NOW = time.time()
ago = lambda minutes: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(NOW - minutes * 60))
AM = [
  {"labels": {"alertname": "AgentMuet", "severity": "critical", "instance": "PRINTSRV01", "os": "windows"}, "annotations": {"summary": "PRINTSRV01 stopped sending data", "description": "Server off, crashed, or the Alloy agent is stopped."}, "startsAt": ago(38), "fingerprint": "a1"},
  {"labels": {"alertname": "EquipementInjoignable", "severity": "warning", "node": "ip:10.10.0.24", "name": "PRINTSRV01", "role": "vm"}, "annotations": {"summary": "PRINTSRV01 (vm) does not answer ping"}, "startsAt": ago(37), "fingerprint": "a2"},
  {"labels": {"alertname": "DisquePleinWindows", "severity": "warning", "instance": "FILESRV01", "volume": "D:"}, "annotations": {"summary": "Disk D: is 93% full on FILESRV01"}, "startsAt": ago(190), "fingerprint": "a3"},
  {"labels": {"alertname": "CertificatExpireBientot", "severity": "warning", "instance": "https://intranet.example.local", "name": "Intranet"}, "annotations": {"summary": "Intranet certificate expires in 9 days"}, "startsAt": ago(1500), "fingerprint": "a4"},
  {"labels": {"alertname": "NouvelEquipementSurLeReseau", "severity": "info", "ip": "10.20.0.153", "vendor": "Yealink"}, "annotations": {"summary": "New device on the network: 10.20.0.153 (Yealink)"}, "startsAt": ago(25), "fingerprint": "a5"},
  {"labels": {"alertname": "SauvegardeEnEchec", "severity": "warning", "name": "File server", "source": "Veeam", "target": "Repo-NAS"}, "annotations": {"summary": "The backup File server failed", "description": "Veeam · Repo-NAS"}, "startsAt": ago(1170), "fingerprint": "a6"},
  {"labels": {"alertname": "Watchdog", "severity": "none"}, "annotations": {}, "startsAt": ago(600), "fingerprint": "w"},
]
if SWITCH_DOWN:
    for _k, (_ip, _n, _r) in enumerate((("10.10.0.252", "SW-A-FLOOR2", "switch"), ("10.10.0.61", "prn-floor2", "printer"))):
        AM.append({"labels": {"alertname": "EquipementInjoignable", "severity": "warning", "node": f"ip:{_ip}", "name": _n, "role": _r},
                   "annotations": {"summary": f"{_n} ({_r}) does not answer ping"}, "startsAt": ago(6), "fingerprint": f"s{_k}"})
if os.environ.get("DEMO_LANG") == "fr":   # as NetCockpit's own French rules word them (prometheus/rules)
    FR_TEXT = {"SauvegardeEnEchec": {"summary": "La sauvegarde File server a échoué", "description": "Veeam · Repo-NAS"},
               "AgentMuet": {"summary": "PRINTSRV01 n'envoie plus de données", "description": "Serveur éteint, planté, ou agent Alloy arrêté."},
               "EquipementInjoignable": {"summary": "PRINTSRV01 (vm) ne répond plus"},
               "DisquePleinWindows": {"summary": "Disque D: plein à 93 % sur FILESRV01"},
               "CertificatExpireBientot": {"summary": "Certificat de Intranet expire dans 9 jours"},
               "NouvelEquipementSurLeReseau": {"summary": "Nouvel équipement détecté : 10.20.0.153 (Yealink)"}}
    for _a in AM:
        if _a["fingerprint"].startswith("s"):    # DEMO_SWITCH_DOWN
            _a["annotations"] = {"summary": _a["annotations"]["summary"].replace("does not answer ping", "ne répond plus")}
            continue
        _a["annotations"] = FR_TEXT.get(_a["labels"]["alertname"], _a["annotations"])
ZPROB = [{"triggerid": "1", "description": "Datastore DS-SSD-02: Free space is low (less than 15%)", "priority": "3", "lastchange": str(int(NOW - 7200)),
          "hosts": [{"host": "vcenter", "name": "vCenter"}], "lastEvent": {"eventid": "901", "acknowledged": "0", "clock": str(int(NOW - 7200))}},
         {"triggerid": "2", "description": "esx02.example.local: Hypervisor memory utilization is high (over 85%)", "priority": "2", "lastchange": str(int(NOW - 3600)),
          "hosts": [{"host": "esx02", "name": "esx02.example.local"}], "lastEvent": {"eventid": "902", "acknowledged": "1", "clock": str(int(NOW - 3600))}}]

def targets(name):
    try:
        return json.load(open(os.path.join(os.environ["COCKPIT_TARGETS_DIR"], f"{name}.json")))
    except Exception:
        return []

def vec(rows): return {"status": "success", "data": {"resultType": "vector", "result": [{"metric": m, "value": [time.time(), str(v)]} for m, v in rows]}}
def mat(rows): return {"status": "success", "data": {"resultType": "matrix", "result": [{"metric": m, "values": v} for m, v in rows]}}
def series(base, amp, start, end, step):
    t = start; out = []
    while t <= end:
        out.append([t, str(round(max(0, base + amp * math.sin(t / 3600) + random.uniform(-amp / 3, amp / 3)), 3))]); t += step
    return out

# « Ça va arriver » : 14 days of free space, hourly, the way real disks behave.
# Only three of them really fill up; the others look scary on a straight line and must get no date.
TB = 1e12
def _vol(i, ip, o): return ["C:", "D:"] if o == "windows" else ["/", "/var"]
DISK_SIZE = {("FILESRV01", "D:"): 4 * TB, ("BACKUP01", "D:"): 8 * TB, ("SQL01", "D:"): 1 * TB}
def used_at(inst, vol, t):
    """% used at time t (seconds)."""
    d = (NOW - t) / 86400                      # days before now
    hod = time.localtime(t).tm_hour
    r = random.Random(f"{inst}{vol}{int(t // 3600)}")
    jitter = r.uniform(-0.12, 0.12)
    if (inst, vol) == ("FILESRV01", "D:"):     # file share: a little fuller every day, a bit faster lately
        return MET[inst]["disk"] - (1.3 * d if d < 3 else 3.9 + 1.05 * (d - 3)) + jitter
    if (inst, vol) == ("BACKUP01", "D:"):      # nightly backup from 01:00 to 04:00, the old copy deleted after; grows 0.9 %/day
        base = 79.2 - 0.9 * d
        return base + (7.5 * (hod - 0) / 3 if 1 <= hod < 4 else 0) + jitter
    if (inst, vol) == ("SQL01", "D:"):         # flat for 10 days, then a new job writes 3.5 % a day
        return 55.0 + (3.5 * (4 - d) if d < 4 else 0) + jitter
    if (inst, vol) == ("web01", "/var"):       # logs: 2 % a day, rotated every Sunday night
        return 48.0 + 2.0 * ((t / 86400 + 3) % 7) + jitter
    if (inst, vol) == ("APPSRV01", "D:"):      # someone copied 150 GB three days ago
        return 52.0 + (15.0 if d < 3 else 0) + jitter
    if vol in ("C:", "/"):
        return 61.2 + jitter
    return MET.get(inst, {}).get("disk", 40.0) + r.uniform(-0.8, 0.8)

def prom_query(q):
    if "node_filesystem_size_bytes{" in q and "windows_logical_disk_size_bytes{" in q and "_avail_bytes" not in q:
        return vec([({"instance": i, ("volume" if o == "windows" else "mountpoint"): v}, DISK_SIZE.get((i, v), 500e9))
                    for i, ip, o in AGENTS for v in _vol(i, ip, o)])
    if q.startswith("(probe_ssl_earliest_cert_expiry") and "instance=" not in q: return vec([])
    icmp_ips = [t["targets"][0] for t in targets("icmp")]
    tcp_t = [t["targets"][0] for t in targets("tcp")]
    def up_ip(ip): return 0 if ip in ABSENT or ip in DOWN else 1
    if "max_over_time(up{" in q: return vec([({"instance": i, "ip": ip, "os": o}, 1) for i, ip, o in AGENTS])
    if q.startswith("up{"): return vec([({"instance": i, "ip": ip, "os": o}, 1) for i, ip, o in AGENTS if ip not in DOWN])
    if q == "lldp_neighbor_info": return vec([({"instance": "monitoring", "ip": "10.10.0.50", "interface": "ens192", "chassis_name": "esx01", "port_id": "vmnic0", "protocol": "LLDP"}, 1)][:0])
    if "max_over_time(probe_success{job=\"blackbox_icmp\"}" in q: return vec([({"instance": ip}, 0 if ip in ABSENT and ip.endswith(("117", "115")) else 1) for ip in icmp_ips])
    if "max_over_time(probe_success{job=\"blackbox_tcp\"}" in q: return vec([({"instance": t}, 1) for t in tcp_t])
    if 'probe_icmp_duration_seconds{job="blackbox_icmp", phase="rtt"}) and on' in q:
        return vec([({"instance": ip}, (0.018 if ip == "203.0.113.1" else 0.009 if ip in ("1.1.1.1", "8.8.8.8") else 0.0007 if ip.startswith("10.10.0.") else 0.0031)) for ip in icmp_ips if up_ip(ip)])
    if 'max by (instance) (probe_success{job="blackbox_icmp"})' in q: return vec([({"instance": ip}, up_ip(ip)) for ip in icmp_ips])
    if 'max by (instance) (probe_success{job="blackbox_tcp"})' in q: return vec([({"instance": t}, up_ip(t.split(":")[0])) for t in tcp_t])
    if 'role="internet"' in q: return vec([({}, 1)])
    if "node_network_receive_bytes_total" in q or "node_network_transmit_bytes_total" in q:
        k = "net_in" if "receive" in q else "net_out"
        return vec([({"instance": i}, MET[i][k]) for i, ip, o in AGENTS if ip not in DOWN])
    for key, name in (("node_cpu_seconds_total", "cpu"), ("MemAvailable", "mem"), ("node_filesystem_avail", "disk"), ("boot_time", "uptime")):
        if key in q and "instance=" not in q:
            return vec([({"instance": i}, MET[i][name]) for i, ip, o in AGENTS if ip not in DOWN])
    if "instance=" in q and ("node_filesystem" in q or "windows_logical_disk" in q):
        inst = re.search(r'instance="([^"]+)"', q).group(1)
        if "windows_logical_disk" in q and dict((a[0], a[2]) for a in AGENTS).get(inst) == "windows":
            return vec([({"instance": inst, "volume": "C:"}, 61.2), ({"instance": inst, "volume": "D:"}, MET[inst]["disk"])])
        if "node_filesystem" in q and dict((a[0], a[2]) for a in AGENTS).get(inst) == "linux":
            return vec([({"instance": inst, "mountpoint": "/"}, MET[inst]["disk"]), ({"instance": inst, "mountpoint": "/var"}, 41.0)])
        return vec([])
    if "avg_over_time(probe_success" in q:
        ip = re.search(r'instance="([^"]+)"', q).group(1); return vec([({"instance": ip}, 0 if ip in DOWN else 99.7)])
    m = re.search(r'job="blackbox_http", instance="([^"]+)"', q)
    if m:
        url = m.group(1)
        if q.startswith("probe_success"): return vec([({"instance": url}, 1)])
        if q.startswith("probe_duration"): return vec([({"instance": url}, 0.182 if "intranet" in url else 0.341)])
        if "cert_expiry" in q: return vec([({"instance": url}, 9 if "intranet" in url else 74)])
        if "status_code" in q: return vec([({"instance": url}, 200)])
    m = re.search(r'job="blackbox_dns", instance="([^"]+)"', q)
    if m:
        return vec([({"instance": m.group(1)}, 1 if q.startswith("probe_success") else 0.004)])
    m = re.search(r'job="blackbox_icmp", instance="([^"]+)", phase="rtt"', q)
    if m: return vec([({"instance": m.group(1)}, 0.009)])
    m = re.search(r'probe_success\{job="blackbox_icmp", instance="([^"]+)"\}', q)
    if m: return vec([({"instance": m.group(1)}, 1)])
    if "ifHCInOctets" in q or "ifHCOutOctets" in q:
        rows = []
        for ip, ports in PLUG.items():
            for p in list(ports) + list(UPL[ip]):
                rows.append(({"instance": ip, "ifName": f"1/1/{p}"}, random.uniform(2e5, 4e8) if p in UPL[ip] else random.uniform(1e3, 8e7)))
        return vec(rows)
    return vec([])

def prom_range(q, start, end, step):
    if "node_filesystem_avail_bytes{" in q and "windows_logical_disk_free_bytes{" in q:
        rows = []
        for i, ip, o in AGENTS:
            for v in _vol(i, ip, o):
                size = DISK_SIZE.get((i, v), 500e9)
                pts = [[t, str(round(size * (1 - min(used_at(i, v, t), 100) / 100)))] for t in range(int(start), int(end) + 1, int(step))]
                rows.append(({"instance": i, ("volume" if o == "windows" else "mountpoint"): v}, pts))
        return mat(rows)
    if q.startswith("ALERTS{"):   # morning briefing: what went down overnight and came back
        def ep(labels, *spans):
            return (dict(labels, alertstate="firing"), [[t, "1"] for a, b in spans for t in range(int(NOW - a * 60), int(NOW - b * 60) + 1, int(step))])
        return mat([ep({"alertname": "InternetCoupe", "severity": "critical"}, (372, 361)),
                    ep({"alertname": "EquipementInjoignable", "name": "SW-SITE-B", "severity": "warning"}, (610, 604), (250, 241))])
    if "role=\"internet\"" in q: return mat([({}, series(9, 3, start, end, step))])
    if "probe_icmp_duration" in q: return mat([({}, series(0.8, 0.4, start, end, step))])
    if "node_cpu" in q: return mat([({"instance": i}, series(MET[i]["cpu"], 12, start, end, step)) for i, *_ in AGENTS])
    if "MemAvailable" in q: return mat([({"instance": i}, series(MET[i]["mem"], 4, start, end, step)) for i, *_ in AGENTS])
    return mat([])

LOGS = ["Le service Spouleur d'impression s'est arrêté de façon inattendue.", "The Windows Update service entered the running state.",
        "Échec de la connexion de l'utilisateur EXAMPLE\\intern : mot de passe incorrect.", "Disk D: reached 93% capacity.",
        "The time service is now synchronizing the system time with the time source DC01.example.local."]

CALLS = []
SILENCES = {}   # Alertmanager silences set by "Mute": id -> matchers
class Fake(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def _j(self, obj, code=200):
        b = json.dumps(obj).encode(); self.send_response(code); self.send_header("Content-Type", "application/json"); self.end_headers(); self.wfile.write(b)
    def do_GET(self):
        u = urlparse(self.path); qs = {k: v[0] for k, v in parse_qs(u.query).items()}
        if u.path == "/api/v1/query": return self._j(prom_query(qs.get("query", "")))
        if u.path == "/api/v1/query_range": return self._j(prom_range(qs["query"], float(qs["start"]), float(qs["end"]), float(qs["step"])))
        if u.path == "/api/v2/alerts":
            rows = [dict(a, status={"state": "active", "silencedBy": [i for i, m in SILENCES.items() if all(a["labels"].get(x["name"]) == x["value"] for x in m)]}) for a in AM]
            return self._j([a for a in rows if qs.get("silenced") != "false" or not a["status"]["silencedBy"]])
        if u.path == "/api/v2/status":   # notification channels, as Alertmanager shows them (secrets masked)
            return self._j({"config": {"original": "receivers:\n- name: notifications\n  telegram_configs:\n  - bot_token: <secret>\n    chat_id: -1001234567890\n"}})
        if u.path == "/loki/api/v1/query_range":
            vals = [[str(int((NOW - k * 600) * 1e9)), LOGS[k % len(LOGS)]] for k in range(12)]
            return self._j({"data": {"result": [{"stream": {"host": "x", "level": "error", "source": "Service Control Manager"}, "values": vals}]}})
        if u.path == "/loki/api/v1/query": return self._j({"data": {"result": [{"value": [0, "14"]}]}})
        if u.path == "/calls": return self._j(CALLS)
        self._j({}, 404)
    def do_POST(self):
        u = urlparse(self.path)
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        if u.path == "/api/v2/alerts":   # the morning briefing, handed to "Alertmanager": nothing leaves the demo
            CALLS.append(("alertmanager", body)); return self._j({})
        if u.path == "/api/v2/silences":
            sid = f"demo-silence-{len(SILENCES) + 1}"; SILENCES[sid] = body.get("matchers") or []
            return self._j({"silenceID": sid})
        if u.path == "/v1/chat/completions":
            en = "English" in json.dumps(body.get("messages", []))
            txt = ("### Diagnosis\nPRINTSRV01 no longer answers ping **and** its agent went silent at the same time, while vCenter still sees it powered on: "
                   "the VM is most likely **frozen** (guest OS hung) or its network adapter is disconnected.\n\n### Checks\n"
                   "1. Open the VM console in vCenter (`esx02`) and see whether Windows responds.\n"
                   "2. Check that the network adapter is **connected** in the VM settings.\n"
                   "3. The logs show *Print Spooler stopped* just before: restart the `Spooler` service if the VM answers.\n"
                   "4. Otherwise: `Restart Guest OS`, then a hard reset if needed.\n\n### Impact\nPrinting is blocked on both sites.") if en else (
                   "### Diagnostic\nPRINTSRV01 ne répond plus au ping **et** son agent s'est tu au même moment, alors que vCenter le voit allumé : "
                   "la VM est probablement **figée** (OS planté) ou sa carte réseau est déconnectée.\n\n### Vérifications\n"
                   "1. Ouvrir la console de la VM dans vCenter (`esx02`) et vérifier si Windows répond.\n"
                   "2. Vérifier que la carte réseau est **connectée** dans les paramètres de la VM.\n"
                   "3. Les logs montrent *Spouleur d'impression arrêté* juste avant : redémarrer le service `Spooler` si la VM répond.\n"
                   "4. Sinon : redémarrage de l'invité (`Restart Guest OS`), puis arrêt forcé si besoin.\n\n### Impact\nL'impression est bloquée sur les deux sites.")
            msgs = json.dumps(body.get("messages", []), ensure_ascii=False)
            if "Analyse cet" in msgs and "PRINTSRV01" not in msgs:
                txt = fake_explain(body, en)   # any other device: an answer about THAT device, built from its data
            return self._j({"choices": [{"message": {"content": txt}}]})
        if u.path == "/api_jsonrpc.php":
            m = body["method"]; p = body.get("params") or {}
            CALLS.append((m, p))
            R = {"apiinfo.version": "7.0.22", "user.login": "tok", "user.get": [{"userid": "1"}], "host.get": [],
                 "hostinterface.update": {}, "usermacro.get": [], "usermacro.createglobal": {}, "hostgroup.get": [{"groupid": "5"}],
                 "hostgroup.create": {"groupids": ["9"]}, "template.get": [{"templateid": "100"}], "host.create": {"hostids": ["1"]},
                 "usergroup.get": [], "usergroup.create": {"usrgrpids": ["7"]}, "role.get": [{"roleid": "1"}],
                 "user.create": {"userids": ["3"]}, "user.update": {}, "drule.get": [], "drule.create": {"druleids": ["4"]},
                 "action.get": [], "action.create": {}, "trigger.get": ZPROB}
            if m == "user.login" and p.get("password") not in ("demo-password",):
                return self._j({"jsonrpc": "2.0", "error": {"message": "Incorrect", "data": "login"}, "id": body["id"]})
            return self._j({"jsonrpc": "2.0", "result": R.get(m, {}), "id": body["id"]})
        self._j({}, 404)
    def do_DELETE(self):
        SILENCES.pop(urlparse(self.path).path.rsplit("/", 1)[-1], None); self._j({})

def fake_explain(body, en):
    """Demo only: a plausible AI answer built from the device's own monitoring data (no AI is called)."""
    text = next((m.get("content", "") for m in body.get("messages", []) if m.get("role") == "user"), "")
    try:
        d = json.loads(text.split("```json", 1)[1].split("```", 1)[0])
    except Exception:
        d = {}
    name = d.get("name") or "?"
    alerts = [a.get("summary") or a.get("name") for a in (d.get("alertes") or []) if isinstance(a, dict)]
    m = d.get("metrics") or {}
    usage = ", ".join(f"{k.upper()} {v:.0f} %" for k, v in m.items() if k in ("cpu", "mem", "disk") and isinstance(v, (int, float)))
    disk = isinstance(m.get("disk"), (int, float)) and m["disk"] >= 85
    if en:
        out = f"### Diagnosis\n**{name}** is {d.get('status') or 'unknown'}" + (f" ({usage})" if usage else "") + "."
        out += ("\n\nOpen alerts: " + "; ".join(alerts) + ".") if alerts else "\n\nNo open alert: quick health check below."
        out += "\n\n### Checks\n" + ("1. Find what fills the disk (`WinDirStat`, `du -sh /*`), old logs and backups first.\n2. Clean up or extend the volume before 95 %.\n" if disk else "1. Compare with its usual load in Grafana over 7 days.\n2. Check the latest error lines in its logs.\n")
        return out + "\n*Online demo: this answer is pre-written from the simulated data.*"
    out = f"### Diagnostic\n**{name}** est {'en alerte' if alerts else 'en bon état'}" + (f" ({usage})" if usage else "") + "."
    out += ("\n\nAlertes en cours : " + " ; ".join(alerts) + ".") if alerts else "\n\nAucune alerte en cours : bilan rapide ci-dessous."
    out += "\n\n### Vérifications\n" + ("1. Trouver ce qui remplit le disque (`WinDirStat`, `du -sh /*`), d'abord les vieux logs et sauvegardes.\n2. Nettoyer ou agrandir le volume avant 95 %.\n" if disk else "1. Comparer avec sa charge habituelle dans Grafana sur 7 jours.\n2. Regarder les dernières erreurs dans ses logs.\n")
    return out + "\n*Démo en ligne : cette réponse est préparée à partir des données simulées.*"


threading.Thread(target=ThreadingHTTPServer(("127.0.0.1", 19090), Fake).serve_forever, daemon=True).start()
print(f"NetCockpit demo: http://localhost:{PORT}  (simulated network, nothing is scanned)", flush=True)
import main
main.VC = FakeVC()


# ---------- simulated UniFi Network controller: one switch, three access points
class FakeUnifi:
    def __init__(s):
        import unifi
        port = lambda n, up=True, poe=None, rx=0, tx=0, **kw: dict({"port_idx": n, "name": f"Port {n}", "up": up, "speed": 1000 if up else 0, "enable": True,
                                                                   "port_poe": n < 8, "poe_power": poe or 0, "rx_bytes-r": rx, "tx_bytes-r": tx}, **kw)
        dev = lambda ip, kind, model, name, up=None, **kw: dict({"mac": uni_mac(ip), "ip": ip, "type": kind, "model": model, "name": name, "adopted": True,
                                                                "state": 1, "version": "7.1.26", "uplink": up or {}}, **kw)
        annex = uni_mac("10.20.0.251")
        devices = [dev("10.20.0.251", "usw", "USL8LP", "SW-B-ANNEX", port_table=[
            port(1, rx=90e3, tx=410e3), port(2, rx=12e3, tx=66e3), port(3, rx=4e3, tx=21e3), port(4, rx=3e3, tx=9e3), port(5, poe="7.83", rx=520e3, tx=1.9e6, name="Wi-Fi annex"),
            port(6), port(7, up=False), port(8, rx=2.3e6, tx=610e3, is_uplink=True)]),
            dev("10.20.0.245", "uap", "U6PRO", "AP-B-ANNEX", {"type": "wire", "uplink_mac": annex, "uplink_remote_port": 5}, num_sta=3),
            dev("10.10.0.245", "uap", "U6PRO", "AP-A-HALL", num_sta=0), dev("10.10.0.246", "uap", "U6LR", "AP-A-FLOOR1", num_sta=0)]
        clients = [{"mac": uni_mac(f"10.20.0.{114 + k}"), "ip": f"10.20.0.{114 + k}", "is_wired": True, "sw_mac": annex, "sw_port": k + 1} for k in range(4)]
        clients += [{"mac": uni_mac(f"10.20.0.{200 + k}"), "ip": f"10.20.0.{200 + k}", "is_wired": False, "ap_mac": uni_mac("10.20.0.245")} for k in range(3)]
        clients.append({"mac": "00:00:5e:00:53:20", "name": "Badge reader", "is_wired": True, "sw_mac": annex, "sw_port": 6})
        s.state = {"up": True, "error": None, "updated": time.time(), "sites": ["Default"], "devices": [unifi.read_device(d) for d in devices],
                   "clients": [unifi.read_client(c) for c in clients]}
        s.rates = lambda: unifi.Unifi.rates(s)
    def poll(s): return s.state


def uni_mac(ip):
    d = DEV.get(ip) or {}
    return macof(ip) if d and macof(ip) else f"{d.get('_mac_pre', 'fc:ec:da')}:" + ":".join(f"{int(x):02x}" for x in ip.split(".")[1:])


if WITH_SNMP:
    main.UNF = FakeUnifi()


# ---------- simulated Veeam: last night's jobs, one of them failed
class FakeVeeam(main.backups.Veeam):
    def __init__(s):
        super().__init__("https://veeam.example.local", "EXAMPLE/netcockpit", "demo")
    def _get(s, path):
        night = time.mktime(time.localtime(time.time())[:3] + (0, 0, 0, 0, 0, -1)) - 3600 * 2      # 22:00 the day before
        iso = lambda t: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))
        J = [("Servers - daily", "VSphereBackup", "Success", 0, 9, "Repo-NAS", 412e9), ("SQL01 - every 4 h", "VSphereBackup", "Success", 5.2, 1, "Repo-NAS", 38e9),
             ("File server", "VSphereBackup", "Failed", 1.5, 1, "Repo-NAS", 0), ("Domain controllers", "VSphereBackup", "Success", 0.5, 2, "Repo-NAS", 61e9),
             ("Copy to Site B", "BackupCopy", "Warning", 4, 12, "Repo-SiteB", 455e9), ("Laptops", "WindowsAgentBackup", "Success", -10, 14, "Repo-NAS", 73e9)]
        return {"data": [{"id": f"0000-{k}", "name": n, "type": t, "status": "Inactive", "lastResult": r, "lastRun": iso(night + h * 3600), "nextRun": iso(max(time.time() + 3600, night + 86400 + h * 3600)),
                          "objectsCount": c, "repositoryName": repo, "sessionProgress": {"processedSize": size}} for k, (n, t, r, h, c, repo, size) in enumerate(J)]}
if not LIGHT:
    main.BACKUPS = [FakeVeeam()]
_advice = main.advice.build     # the demo has no password on purpose
main.advice.build = lambda *a, **k: [i for i in _advice(*a, **k) if i["kind"] != "password"]


def seed_history():
    """Three weeks of a network's life, written once the first two scans are done."""
    H = main.HIST
    H.observe(main.current()[0].nodes)
    now = time.time()
    day = lambda d, h, m=0: time.mktime(time.localtime(now - d * 86400)[:3] + (h, m, 0, 0, 0, -1))
    nodes = main.current()[0].nodes
    by = {n["name"]: n for n in nodes.values()}
    key = {e["id"]: e["key"] for e in H.known.values()}
    E = [(20, 9, 12, "new", "pcb-117", {}), (19, 14, 3, "port", "pc-104", {"was": ["SW-A-FLOOR1", "1/1/9"], "now": ["SW-A-FLOOR1", "1/1/5"]}), (17, 2, 41, "down", "SW-A-FLOOR2", {}),
         (17, 2, 58, "up", "SW-A-FLOOR2", {"lasted": 1020}), (15, 10, 20, "new", "laptop-hr", {}), (13, 8, 47, "ip", "prn-siteb", {"was": "10.20.0.41", "now": "10.20.0.60"}),
         (11, 22, 5, "off", "LEGACY-2012", {}), (9, 11, 32, "port", "pc-110", {"was": ["SW-A-FLOOR2", "1/1/18"], "now": ["SW-A-FLOOR1", "1/1/11"]}), (8, 16, 0, "new", "ups-rack", {}),
         (6, 3, 15, "down", "glpi", {}), (6, 3, 21, "up", "glpi", {"lasted": 360}), (4, 9, 30, "new", "laptop-sales", {}), (3, 13, 44, "port", "pcb-104", {"was": ["SW-SITE-B", "1/1/21"], "now": ["SW-SITE-B", "1/1/5"]}),
         (1, 2, 14, "down", "SW-B-ANNEX", {}), (1, 2, 31, "up", "SW-B-ANNEX", {"lasted": 1020}), (2, 5, 2, "down", "nas01", {}), (2, 5, 9, "up", "nas01", {"lasted": 420}), (1, 10, 8, "ip", "pc-103", {"was": "10.10.0.187", "now": "10.10.0.103"})]
    with H.lock:
        H.since = now - 21 * 86400
        for d, h, m, kind, name, kw in E:
            n = by.get(name)
            if n:
                H.events.append(dict({"t": int(day(d, h, m)), "kind": kind, "key": key.get(n["id"]), "node": n["id"], "name": n["name"], "ip": n.get("ip"), "role": n["role"], "site": n.get("site")}, **kw))
        for name, ago_min, kind in (("PRINTSRV01", 38, "down"), ("10.20.0.153", 25, "new")):
            n = by.get(name) or nodes.get("ip:" + name)
            if n:
                H.events.append({"t": int(now - ago_min * 60), "kind": kind, "key": key.get(n["id"]), "node": n["id"], "name": n["name"], "ip": n.get("ip"), "role": n["role"], "site": n.get("site")})
        for e in H.known.values():
            e["first"] = H.since
threading.Timer(14, seed_history).start()
threading.Timer(8, main.RESCAN.set).start()   # 2e scan : des postes "disparaissent" -> statut absent
if LIGHT:
    import probes
    probes.INTERVAL = 5   # an outage shows after three rounds: no need to wait three minutes in a demo
main.main()
