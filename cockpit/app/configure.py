"""Assistant de configuration de NetCockpit (lancé par ./setup.sh, dans le conteneur du cockpit, réseau de l'hôte).

Détecte le réseau local, la passerelle et les DNS, pose quelques questions, puis écrit config/cockpit.yml
et complète .env (vCenter/ESXi, Telegram). Sans terminal (ou avec --yes), il prend les valeurs détectées.
Usage : python configure.py [--yes] [--light] [--lang fr|en]   (dossier de travail = dossier de NetCockpit)
"""
import getpass
import ipaddress
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import yaml

import snmp as snmp_client

ROOT = Path.cwd()
CONFIG = ROOT / "config" / "cockpit.yml"
ENVF = ROOT / ".env"
SKIP_IFACES = re.compile(r"^(lo|docker\d*|br-|veth|virbr|cni|flannel|cali|tun|tap|wg|tailscale|zt|kube)")

T = {
    "fr": {
        "title": "Assistant de configuration NetCockpit",
        "h_word": "Le mot affiché partout dans l'interface (« Tous les bâtiments »).",
        "h_nets": "Astuce : sur un PC de ce bâtiment, tape ipconfig. Adresse IPv4 192.168.5.37 et masque 255.255.255.0 donnent le réseau 192.168.5.0/24. Les étendues de la console DHCP les listent aussi. Plusieurs réseaux (VLAN serveurs, téléphonie, Wi-Fi) : sépare-les par des virgules.",
        "h_more": "Un autre bâtiment ou site relié (VPN, fibre, MPLS) ? Cette machine doit pouvoir le joindre : vérifie avec ping vers une adresse de là-bas.",
        "h_dns": "Astuce : ipconfig /all sur un PC du domaine, ligne « Serveurs DNS ». Sans Active Directory, laisse vide.",
        "h_gw": "Astuce : ipconfig, ligne « Passerelle par défaut ». C'est souvent le firewall ou la box.",
        "h_vc": "L'adresse que tu ouvres dans le navigateur pour gérer ton vCenter ou ton ESXi. Il faut un compte en lecture seule (guide docs/demarrage.md, section 6). Pas de VMware : Entrée.",
        "h_uni": "Du matériel UniFi ? Dans le contrôleur : Settings → Admins & Users, crée un compte local (Restrict to local access only) avec le rôle View Only. Donne l'adresse du contrôleur, de la passerelle ou de la CloudKey. Pas d'UniFi : Entrée.",
        "h_bak": "L'état des sauvegardes de la nuit. Veeam Backup & Replication : l'adresse du serveur et un compte avec le rôle Backup Viewer (écrit DOMAINE/compte). Proxmox Backup Server : un jeton d'API avec le rôle Audit. Les sauvegardes de Proxmox VE sont lues toutes seules.",
        "h_snmp": "La communauté SNMP est un mot de passe partagé en lecture seule, réglé sur tes switchs (ou demandé à qui gère ton réseau). Teste-la d'abord : snmpget -v2c -c <communauté> <IP-switch> 1.3.6.1.2.1.1.5.0. Compte SNMPv3 (souvent avec Cisco ou Aruba) : réponds v3. Pas de SNMP : Entrée.",
        "h_tg": "Jeton donné par @BotFather dans Telegram (commande /newbot). Détails : docs/demarrage.md, section 9.",
        "h_zbx": "Zabbix ajoute la supervision VMware native et la découverte SNMP. Si cette machine a moins de 4 Go de RAM, réponds n.",
        "intro": "Valeur proposée entre crochets : Entrée pour l'accepter.",
        "detected": "Détecté sur cette machine",
        "net": "réseau", "gw": "passerelle", "dns": "DNS",
        "word": "Comment appelles-tu tes emplacements ?  1) Bâtiment  2) Site  3) Agence  [{d}] : ",
        "words": {"1": ("Bâtiment", "Bâtiments"), "2": ("Site", "Sites"), "3": ("Agence", "Agences")},
        "first": "Nom du {w} où se trouve cette machine",
        "rename": "Nom de ce {w}",
        "nets": "Réseaux de « {n} » (séparés par des virgules)",
        "more": "Ajouter un autre {w} ? Son nom (Entrée pour terminer) : ",
        "ignq": "Réseaux à ignorer (vus mais pas un {w} : VM isolée, téléphones…), séparés par des virgules",
        "h_ign": "L'écran Mise en route liste les réseaux vus mais pas déclarés. Ceux que tu mets ici restent sur la carte mais ne sont plus signalés. Aucun : Entrée.",
        "nets_req": "Réseaux de « {n} » (ex. 10.20.0.0/24) : ",
        "bad_net": "  Réseau invalide : {x} (exemple attendu : 10.20.0.0/24)",
        "dnsq": "Serveurs DNS internes (contrôleurs de domaine), séparés par des virgules",
        "gwq": "Adresse de la passerelle / du firewall",
        "gwname": "Passerelle / Firewall",
        "vc": "VMware : adresse du vCenter ou de l'ESXi (IP ou nom, Entrée pour passer)",
        "virt_scan": "Recherche d'hyperviseurs sur ton réseau…",
        "virt_found": "Trouvé : {l}",
        "virt_none": "Aucun hyperviseur trouvé sur le réseau local (il peut être sur un autre réseau).",
        "virt": "Tu utilises quoi comme hyperviseur ? 1 = VMware, 2 = Proxmox, 3 = les deux, 0 = aucun",
        "h_pve": "Proxmox VE : il faut un jeton d'API en lecture seule (rôle PVEAuditor). Les 3 commandes à lancer sur le Proxmox sont dans docs/demarrage.md.",
        "pve": "Proxmox VE : adresse d'un nœud (IP ou nom, Entrée pour passer)",
        "pve_keep": "Proxmox déjà configuré ({v}). Entrée pour garder, ou nouvelle adresse",
        "pvei": "Identifiant du jeton (ex. netcockpit@pve!cockpit)",
        "pves": "Secret du jeton (rien ne s'affiche) : ",
        "badchars": "Ce mot de passe contient une apostrophe, une barre oblique inverse (\\) ou un caractère invisible : le fichier .env ne peut pas le garder tel quel. Choisis-en un autre pour ce compte.",
        "vc_keep": "VMware déjà configuré ({v}). Entrée pour garder, ou nouvelle adresse",
        "vcu": "Utilisateur en lecture seule (ex. supervision ou supervision@vsphere.local)",
        "vcp": "Mot de passe de cet utilisateur (rien ne s'affiche) : ",
        "vee": "Serveur Veeam Backup & Replication : adresse (Entrée pour passer)", "vee_keep": "Veeam déjà configuré ({v}). Entrée pour garder, ou nouvelle adresse",
        "veeu": "  Compte Veeam en lecture seule (DOMAINE/compte)", "veep": "  Mot de passe de ce compte (rien ne s'affiche) : ",
        "pbs": "Proxmox Backup Server : adresse (Entrée pour passer)", "pbs_keep": "Proxmox Backup Server déjà configuré ({v}). Entrée pour garder, ou nouvelle adresse",
        "pbsi": "  Identifiant du jeton (compte@pbs!nom)", "pbss": "  Secret du jeton (rien ne s'affiche) : ",
        "uni": "Contrôleur UniFi Network : adresse (Entrée pour passer)",
        "uni_keep": "UniFi déjà configuré ({v}). Entrée pour garder, ou nouvelle adresse",
        "uni_cloud": "unifi.ui.com est le site d'Ubiquiti, pas ton contrôleur. Donne son adresse sur ton réseau, par exemple https://192.0.2.10 (dans UniFi : Paramètres, Gestion, Adresse IP).",
        "uniu": "  Compte local en lecture seule",
        "unip": "  Mot de passe de ce compte (rien ne s'affiche) : ",
        "snmp": "Switchs et firewall : communauté SNMP en lecture seule, ou v3 (Entrée pour passer)",
        "v3u": "  Nom du compte SNMPv3 (lecture seule)",
        "v3a": "  Authentification : SHA, SHA256, SHA512, MD5…",
        "v3ap": "  Mot de passe d'authentification (rien ne s'affiche) : ",
        "v3p": "  Chiffrement : AES, AES256 (Cisco : AES256C), DES…",
        "v3pp": "  Mot de passe de chiffrement (rien ne s'affiche, Entrée s'il n'y en a pas) : ",
        "v3c": "  Communauté v2c pour les équipements qui n'ont pas ce compte (Entrée s'il n'y en a pas)",
        "v3bad": "protocole inconnu, choisis parmi {l}", "v3short": "un mot de passe SNMPv3 fait au moins 8 caractères",
        "snmpd": "Adresses IP des switchs / firewall à interroger en SNMP, séparées par des virgules",
        "tg": "Notifications Telegram : jeton du bot (Entrée pour passer)",
        "tgc": "Telegram : identifiant de la conversation (chat id)",
        "zbx": "Installer Zabbix (VMware natif, découverte SNMP, ~0,5 Go de RAM) ? o/n",
        "summary": "Résumé",
        "nocreds": "(pas de compte : pas encore connecté)",
        "save": "Enregistrer cette configuration ? [O/n] : ",
        "saved": "Configuration enregistrée : config/cockpit.yml et .env",
        "cancel": "Rien n'a été modifié.",
        "auto": "Pas de terminal interactif : configuration automatique avec les valeurs détectées.",
        "yes": ("o", "oui", "y", "yes"),
    },
    "en": {
        "title": "NetCockpit setup assistant",
        "h_word": "The word shown everywhere in the interface (\"All buildings\").",
        "h_nets": "Tip: on a PC in this building, run ipconfig. IPv4 address 192.168.5.37 with mask 255.255.255.0 means network 192.168.5.0/24. Your DHCP scopes list them too. Several networks (server VLAN, phones, Wi-Fi): separate them with commas.",
        "h_more": "Another building or site linked by VPN, fibre or MPLS? This machine must reach it: check with a ping to an address over there.",
        "h_dns": "Tip: ipconfig /all on a domain PC, line \"DNS Servers\". No Active Directory: leave empty.",
        "h_gw": "Tip: ipconfig, line \"Default Gateway\". Usually your firewall or router.",
        "h_vc": "The address you open in your browser to manage vCenter or ESXi. A read-only account is needed (docs/getting-started.md, section 6). No VMware: press Enter.",
        "h_uni": "UniFi devices? In the controller: Settings → Admins & Users, create a local account (Restrict to local access only) with the View Only role. Give the address of the controller, the gateway or the CloudKey. No UniFi: press Enter.",
        "h_bak": "How last night's backups went. Veeam Backup & Replication: the address of the server and an account with the Backup Viewer role (written DOMAIN/account). Proxmox Backup Server: an API token with the Audit role. The backups of Proxmox VE are read by themselves.",
        "h_snmp": "The SNMP community is a shared read-only password, set on your switches (or asked from whoever manages your network). Test it first: snmpget -v2c -c <community> <switch-IP> 1.3.6.1.2.1.1.5.0. An SNMPv3 account (often with Cisco or Aruba): answer v3. No SNMP: press Enter.",
        "h_tg": "Token given by @BotFather in Telegram (/newbot command). Details: docs/getting-started.md, section 9.",
        "h_zbx": "Zabbix adds native VMware monitoring and SNMP discovery. If this machine has less than 4 GB of RAM, answer n.",
        "intro": "Suggested value in brackets: press Enter to accept it.",
        "detected": "Detected on this machine",
        "net": "network", "gw": "gateway", "dns": "DNS",
        "word": "What do you call your locations?  1) Building  2) Site  3) Branch  [{d}]: ",
        "words": {"1": ("Building", "Buildings"), "2": ("Site", "Sites"), "3": ("Branch", "Branches")},
        "first": "Name of the {w} where this machine is",
        "rename": "Name of this {w}",
        "nets": "Networks of \"{n}\" (comma-separated)",
        "more": "Add another {w}? Its name (Enter to finish): ",
        "ignq": "Networks to ignore (seen but not a {w}: an isolated VM, phones…), comma-separated",
        "h_ign": "The Setup screen lists the networks seen but not declared. The ones you enter here stay on the map but are no longer flagged. None: press Enter.",
        "nets_req": "Networks of \"{n}\" (e.g. 10.20.0.0/24): ",
        "bad_net": "  Invalid network: {x} (expected something like 10.20.0.0/24)",
        "dnsq": "Internal DNS servers (domain controllers), comma-separated",
        "gwq": "Gateway / firewall address",
        "gwname": "Gateway / Firewall",
        "vc": "VMware: vCenter or ESXi address (IP or name, Enter to skip)",
        "virt_scan": "Looking for hypervisors on your network…",
        "virt_found": "Found: {l}",
        "virt_none": "No hypervisor found on the local network (it may be on another network).",
        "virt": "Which hypervisor do you use? 1 = VMware, 2 = Proxmox, 3 = both, 0 = none",
        "h_pve": "Proxmox VE: a read-only API token is needed (PVEAuditor role). The 3 commands to run on the Proxmox host are in docs/getting-started.md.",
        "pve": "Proxmox VE: address of one node (IP or name, Enter to skip)",
        "pve_keep": "Proxmox already configured ({v}). Enter to keep, or a new address",
        "pvei": "Token ID (e.g. netcockpit@pve!cockpit)",
        "pves": "Token secret (nothing is shown): ",
        "badchars": "This password contains an apostrophe, a backslash (\\) or an invisible character: the .env file cannot keep it unchanged. Please use another one for this account.",
        "vc_keep": "VMware already configured ({v}). Enter to keep, or a new address",
        "vcu": "Read-only user (e.g. monitoring or monitoring@vsphere.local)",
        "vcp": "Password of that user (nothing is shown): ",
        "vee": "Veeam Backup & Replication server: address (Enter to skip)", "vee_keep": "Veeam already configured ({v}). Enter to keep, or a new address",
        "veeu": "  Read-only Veeam account (DOMAIN/account)", "veep": "  Password of that account (nothing is shown): ",
        "pbs": "Proxmox Backup Server: address (Enter to skip)", "pbs_keep": "Proxmox Backup Server already configured ({v}). Enter to keep, or a new address",
        "pbsi": "  Token ID (account@pbs!name)", "pbss": "  Token secret (nothing is shown): ",
        "uni": "UniFi Network controller: address (Enter to skip)",
        "uni_keep": "UniFi already configured ({v}). Enter to keep, or a new address",
        "uni_cloud": "unifi.ui.com is Ubiquiti's website, not your controller. Give its address on your network, for example https://192.0.2.10 (in UniFi: Settings, Management, IP address).",
        "uniu": "  Read-only local account",
        "unip": "  Password of that account (nothing is shown): ",
        "snmp": "Switches and firewall: read-only SNMP community, or v3 (Enter to skip)",
        "v3u": "  Name of the SNMPv3 account (read-only)",
        "v3a": "  Authentication: SHA, SHA256, SHA512, MD5…",
        "v3ap": "  Authentication password (nothing is shown): ",
        "v3p": "  Encryption: AES, AES256 (Cisco: AES256C), DES…",
        "v3pp": "  Encryption password (nothing is shown, Enter if there is none): ",
        "v3c": "  v2c community for the devices without this account (Enter if there is none)",
        "v3bad": "unknown protocol, choose one of {l}", "v3short": "an SNMPv3 password has at least 8 characters",
        "snmpd": "IP addresses of the switches / firewall to poll over SNMP, comma-separated",
        "tg": "Telegram notifications: bot token (Enter to skip)",
        "tgc": "Telegram: chat id",
        "zbx": "Install Zabbix (native VMware, SNMP discovery, ~0.5 GB RAM)? y/n",
        "summary": "Summary",
        "nocreds": "(no account: not connected yet)",
        "save": "Save this configuration? [Y/n]: ",
        "saved": "Configuration saved: config/cockpit.yml and .env",
        "cancel": "Nothing was changed.",
        "auto": "No interactive terminal: automatic configuration with the detected values.",
        "yes": ("y", "yes", "o", "oui"),
    },
}


# ------------------------------------------------------------------ détection
def _ip_json(*args):
    try:
        return json.loads(subprocess.run(["ip", "-j", *args], capture_output=True, text=True, timeout=5).stdout or "[]")
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return []


def _private(ip):
    try:
        a = ipaddress.ip_address(ip)
        return a.version == 4 and a.is_private and not a.is_loopback
    except ValueError:
        return False


def detect():
    nets = []
    for itf in _ip_json("-4", "addr", "show"):
        if SKIP_IFACES.match(itf.get("ifname", "")):
            continue
        for a in itf.get("addr_info", []):
            try:
                n = ipaddress.ip_network(f"{a['local']}/{a['prefixlen']}", strict=False)
            except (KeyError, ValueError):
                continue
            if n.is_private and not n.is_loopback and n.prefixlen < 32 and str(n) not in nets:
                nets.append(str(n))
    gw = next((r.get("gateway") for r in _ip_json("-4", "route", "show", "default") if r.get("gateway")), None)
    dns, domain = [], None
    for f in ("/run/systemd/resolve/resolv.conf", "/etc/resolv.conf"):
        try:
            for line in Path(f).read_text().splitlines():
                p = line.split()
                if len(p) >= 2 and p[0] == "nameserver" and _private(p[1]) and p[1] not in dns:
                    dns.append(p[1])
                elif len(p) >= 2 and p[0] in ("search", "domain") and not domain:
                    domain = p[1]
        except OSError:
            pass
        if dns:
            break
    return {"nets": nets, "gw": gw, "dns": dns, "domain": domain}


# ------------------------------------------------------------------ .env
def find_hypervisors(nets, limit=1024):
    """Cherche des hyperviseurs sur les réseaux locaux (ports ouverts seulement, rien n'est envoyé) :
    Proxmox écoute sur 8006, ESXi et vCenter sur 443 et 902."""
    import socket
    from concurrent.futures import ThreadPoolExecutor
    ips = []
    for n in nets:
        try:
            net = ipaddress.ip_network(n, strict=False)
        except ValueError:
            continue
        if net.num_addresses <= limit:
            ips += [str(h) for h in net.hosts()]

    def is_open(ip, port):
        try:
            with socket.create_connection((ip, port), timeout=0.4):
                return True
        except OSError:
            return False

    def probe(ip):
        if is_open(ip, 8006):
            return "proxmox", ip
        if is_open(ip, 902) and is_open(ip, 443):
            return "vmware", ip
        return None

    found = {"vmware": [], "proxmox": []}
    with ThreadPoolExecutor(max_workers=128) as ex:
        for r in ex.map(probe, ips[:limit * 2]):
            if r:
                found[r[0]].append(r[1])
    return found


def env_read():
    out = {}
    if ENVF.exists():
        for line in ENVF.read_text(encoding="utf-8").splitlines():
            m = re.match(r"^([A-Z0-9_]+)=(.*)$", line)
            if m:
                v = m.group(2).strip()
                if len(v) >= 2 and v[0] == v[-1] and v[0] in "'\"":   # une seule paire de guillemets autour
                    v = v[1:-1]
                out[m.group(1)] = v
    return out


def env_check(value):
    """Une valeur que .env ne peut pas garder telle quelle (lue par docker compose, setup.sh et Python) : refusée."""
    v = str(value)
    if "'" in v or "\\" in v or any(ord(c) < 32 or ord(c) == 127 for c in v):
        raise ValueError("apostrophe, backslash or control character")
    return v


def _env_ok(value):
    try:
        env_check(value)
        return True
    except ValueError:
        return False


def env_set(values):
    """Modifie des clés du .env en place (ou les ajoute), sans toucher au reste."""
    lines = ENVF.read_text(encoding="utf-8").splitlines() if ENVF.exists() else []
    for k, v in values.items():
        v = env_check(v)
        if any(c in v for c in " $#\""):
            v = "'" + v + "'"   # entre apostrophes : docker compose lit la valeur telle quelle ($, #, espaces, guillemets)
        for i, line in enumerate(lines):
            if line.startswith(f"{k}="):
                lines[i] = f"{k}={v}"
                break
        else:
            lines.append(f"{k}={v}")
    ENVF.write_text("\n".join(lines) + "\n", encoding="utf-8")
    os.chmod(ENVF, 0o600)


# ------------------------------------------------------------------ questions
def unifi_cloud(url):
    """Le site d'Ubiquiti (unifi.ui.com, account.ui.com…) au lieu du contrôleur."""
    host = str(url or "").split("://")[-1].split("/")[0].split(":")[0].lower()
    return host == "ui.com" or host.endswith((".ui.com", ".ubnt.com"))


class Ask:
    def __init__(self, lang, interactive):
        self.s, self.i = T[lang], interactive

    def __call__(self, key, default="", **kw):
        q = self.s[key].format(**kw)
        if not self.i:
            return default
        sep = " : " if self.s is T["fr"] else ": "
        a = input(f"{q} [{default}]{sep}" if default else f"{q}{sep}").strip()
        return a or default

    def raw(self, text, default=""):
        if not self.i:
            return default
        return input(text).strip() or default

    def hint(self, key):
        """Astuce affichée (en gris) avant une question, pour savoir où trouver la réponse."""
        shown = self.__dict__.setdefault("_shown", set())
        if self.i and key not in shown:
            shown.add(key)
            import textwrap
            print("\n" + "\n".join("\033[2m  › " + l + "\033[0m" for l in textwrap.wrap(self.s[key], 92)))

    def secret(self, key):
        if not self.i:
            return ""
        while True:
            value = getpass.getpass(self.s[key])
            try:
                return env_check(value)
            except ValueError:
                print("  " + self.s["badchars"])


def ask_v3(ask, env):
    """Compte SNMPv3 -> lignes du .env. Entrée à un mot de passe garde celui déjà enregistré."""
    def proto(key, table, default):
        while True:
            value = ask(key, default)
            if snmp_client.protocol(table, value, default):
                return value.upper()
            print("  " + ask.s["v3bad"].format(l=", ".join(table)))

    def password(key):
        while True:
            value = ask.secret(key)
            if not value or len(value) >= 8:
                return value
            print("  " + ask.s["v3short"])

    out = {"SNMP_V3_USER": ask("v3u", env.get("SNMP_V3_USER", ""))}
    for kind, table, default in (("AUTH", snmp_client.AUTH, "SHA"), ("PRIV", snmp_client.PRIV, "AES")):
        k = kind[0].lower()
        out[f"SNMP_V3_{kind}_PROTOCOL"] = proto("v3" + k, table, env.get(f"SNMP_V3_{kind}_PROTOCOL") or default)
        pw = password(f"v3{k}p")
        if pw:
            out[f"SNMP_V3_{kind}_PASSWORD"] = pw
    return out


def parse_nets(text, s):
    out, bad = [], []
    for x in re.split(r"[,\s;]+", text or ""):
        if not x:
            continue
        try:
            out.append(str(ipaddress.ip_network(x if "/" in x else f"{x}/24", strict=False)))
        except ValueError:
            bad.append(x)
    for b in bad:
        print(s["bad_net"].format(x=b))
    return out, bad


def parse_ips(text):
    out = []
    for x in re.split(r"[,\s;]+", text or ""):
        try:
            out.append(str(ipaddress.ip_address(x)))
        except ValueError:
            pass
    return out


def is_example(cfg):
    names = {str(x.get("name")) for x in (cfg.get("sites") or [])}
    return "Site A (servers)" in names or any(str(x.get("ip")) == "10.10.0.10" and "DC01" in str(x.get("name")) for x in (cfg.get("watch") or []))


def main():
    args = sys.argv[1:]
    lang = "fr" if (os.environ.get("LANG", "") + os.environ.get("LANGUAGE", "")).lower().startswith("fr") else "en"
    if "--lang" in args:
        lang = args[args.index("--lang") + 1] if args.index("--lang") + 1 < len(args) else lang
    lang = lang if lang in T else "en"
    interactive = sys.stdin.isatty() and "--yes" not in args
    light = "--light" in args       # installation légère : pas de notifications ni de Zabbix, donc pas de question dessus
    s, ask = T[lang], Ask(lang, interactive)

    try:
        cfg = yaml.safe_load(CONFIG.read_text(encoding="utf-8")) or {} if CONFIG.exists() else {}
    except yaml.YAMLError:
        cfg = {}
    if is_example(cfg):        # la config d'exemple (réseaux fictifs) ne doit jamais servir de base
        cfg = {}
    env = env_read()
    det = detect()

    print(f"\n  {s['title']}\n  {'─' * len(s['title'])}")
    print(f"  {s['detected']}{' :' if lang == 'fr' else ':'} {s['net']} {', '.join(det['nets']) or '?'} · {s['gw']} {det['gw'] or '?'} · {s['dns']} {', '.join(det['dns']) or '?'}")
    if not interactive:
        print(f"  {s['auto']}")
    else:
        print(f"  {s['intro']}\n")

    # mot pour les emplacements
    cur_word = (cfg.get("site_word") or {}).get("one")
    rev = {v[0]: k for k, v in s["words"].items()}
    dflt = rev.get(cur_word, "1")
    ask.hint("h_word")
    choice = ask.raw(s["word"].format(d=dflt), dflt)
    one, many = s["words"].get(choice, s["words"][dflt])
    w = one.lower()

    # emplacements et réseaux
    old_sites = [x for x in (cfg.get("sites") or []) if x.get("subnets")]
    sites = []
    ask.hint("h_nets")
    if old_sites:
        for x in old_sites:
            name = ask("rename", x["name"], w=w)
            nets_txt = ask("nets", ", ".join(map(str, x["subnets"])), n=name)
            nets, _ = parse_nets(nets_txt, s)
            if nets:
                sites.append({"name": name, "subnets": nets})
    else:
        name = ask("first", f"{one} 1", w=w)
        nets, _ = parse_nets(ask("nets", ", ".join(det["nets"]), n=name), s)
        sites.append({"name": name, "subnets": nets or det["nets"]})
    while interactive:
        ask.hint("h_more")
        name = ask.raw(s["more"].format(w=w))
        if not name:
            break
        while True:
            nets, bad = parse_nets(ask.raw(s["nets_req"].format(n=name)), s)
            if nets and not bad:
                break
        sites.append({"name": name, "subnets": nets})

    # Réseaux vus mais qui ne sont pas des bâtiments (VM isolée, VLAN des téléphones) : plus signalés
    old_ign = [str(x) for x in (cfg.get("ignore_networks") or [])]
    ask.hint("h_ign")
    ign, _ = parse_nets(ask("ignq", ", ".join(old_ign), w=w), s)

    # DNS et passerelle
    old_dns = [str(x) for x in ((cfg.get("names") or {}).get("dns_servers") or [])]
    ask.hint("h_dns")
    dns = parse_ips(ask("dnsq", ", ".join(old_dns or det["dns"]))) or old_dns or det["dns"]
    watch = list(cfg.get("watch") or [])
    gw_old = next((x for x in watch if x.get("role") in ("firewall", "router", "gateway")), None)
    ask.hint("h_gw")
    gw_ip = ask("gwq", (gw_old or {}).get("ip") or det["gw"] or "")
    try:
        gw_ip = str(ipaddress.ip_address(gw_ip)) if gw_ip else None
    except ValueError:
        gw_ip = (gw_old or {}).get("ip") or det["gw"]

    # VMware, notifications, Zabbix (.env)
    env_new = {}
    vc_cur = env.get("VCENTER_URL", "")
    pve_cur = env.get("PROXMOX_URL", "")
    seen = {"vmware": [], "proxmox": []}
    if interactive:
        print(f"\n  {s['virt_scan']}")
        seen = find_hypervisors(det["nets"])
        labels = [f"VMware {i}" for i in seen["vmware"][:3]] + [f"Proxmox {i}" for i in seen["proxmox"][:3]]
        print("  " + (s["virt_found"].format(l=", ".join(labels)) if labels else s["virt_none"]))
    has_vc, has_pve = bool(vc_cur or seen["vmware"]), bool(pve_cur or seen["proxmox"])
    choice = ask("virt", "3" if has_vc and has_pve else "1" if has_vc else "2" if has_pve else "0")
    want_vc, want_pve = choice in ("1", "3"), choice in ("2", "3")
    host = ""
    if want_vc:
        ask.hint("h_vc")
        host = ask("vc_keep", "", v=vc_cur) if vc_cur else ask("vc", (seen["vmware"] or [""])[0])
    if host:
        url = host if host.startswith("http") else f"https://{host}"
        url = url if url.rstrip("/").endswith("/sdk") else url.rstrip("/") + "/sdk"
        env_new["VCENTER_URL"] = url
        env_new["VCENTER_USER"] = ask("vcu", env.get("VCENTER_USER", ""))
        pw = ask.secret("vcp")
        if pw:
            env_new["VCENTER_PASSWORD"] = pw
    host = ""
    if want_pve:
        ask.hint("h_pve")
        host = ask("pve_keep", "", v=pve_cur) if pve_cur else ask("pve", (seen["proxmox"] or [""])[0])
    if host:
        url = host if host.startswith("http") else f"https://{host}"
        if not re.search(r":\d+$", url.rstrip("/")):
            url = url.rstrip("/") + ":8006"
        env_new["PROXMOX_URL"] = url.rstrip("/")
        env_new["PROXMOX_TOKEN_ID"] = ask("pvei", env.get("PROXMOX_TOKEN_ID", ""))
        pw = ask.secret("pves")
        if pw:
            env_new["PROXMOX_TOKEN_SECRET"] = pw
    uni_cur = env.get("UNIFI_URL", "")
    ask.hint("h_uni")
    host = ask("uni_keep", "", v=uni_cur) if uni_cur else ask("uni")
    if unifi_cloud(host or uni_cur):
        ask.hint("uni_cloud")
        host = ask("uni")
        host = "" if unifi_cloud(host) else host
    if host:
        host = host if host.startswith(("http://", "https://")) else f"https://{host}"
        env_new["UNIFI_URL"] = "/".join(host.split("/")[:3])          # « https://adresse/login » collé depuis le navigateur
        env_new["UNIFI_USER"] = ask("uniu", env.get("UNIFI_USER", ""))
        pw = ask.secret("unip")
        if pw:
            env_new["UNIFI_PASSWORD"] = pw
    ask.hint("h_bak")
    bak = {}
    for key, var, port, who, secret, uvar, pvar in (("vee", "VEEAM_URL", 9419, "veeu", "veep", "VEEAM_USER", "VEEAM_PASSWORD"),
                                                    ("pbs", "PBS_URL", 8007, "pbsi", "pbss", "PBS_TOKEN_ID", "PBS_TOKEN_SECRET")):
        cur = bak[var] = env.get(var, "")
        host = ask(f"{key}_keep", "", v=cur) if cur else ask(key)
        if host:
            url = (host if host.startswith(("http://", "https://")) else f"https://{host}").rstrip("/")
            env_new[var] = url if re.search(r":\d+$", url) else f"{url}:{port}"
            env_new[uvar] = ask(who, env.get(uvar, "")).replace("\\", "/")
            pw = ask.secret(secret)
            if pw:
                env_new[pvar] = pw
    snmp_cfg = cfg.get("snmp") or {}
    ask.hint("h_snmp")
    had = env.get("SNMP_COMMUNITY", "") or str(snmp_cfg.get("community") or "")
    had_v3 = env.get("SNMP_V3_USER", "")
    community = ask("snmp", "v3" if had_v3 else had)
    v3 = community.lower() == "v3"
    if v3:
        env_new.update(ask_v3(ask, env))
        community = ask("v3c", had)
    elif had_v3:
        env_new["SNMP_V3_USER"] = ""        # une communauté à la place du compte v3
    if community or v3:
        if community and community != env.get("SNMP_COMMUNITY"):
            env_new["SNMP_COMMUNITY"] = community
        snmp_cfg["community"] = ""          # le secret reste dans .env
        snmp_cfg["devices"] = parse_ips(ask("snmpd", ", ".join(map(str, snmp_cfg.get("devices") or []))))
        snmp_cfg.setdefault("try_discovered", True)
        cfg["snmp"] = snmp_cfg
    if not light:
        ask.hint("h_tg")
        tg = ask("tg", env.get("TELEGRAM_BOT_TOKEN", ""))
        if tg and tg != env.get("TELEGRAM_BOT_TOKEN"):
            env_new["TELEGRAM_BOT_TOKEN"] = tg
            env_new["TELEGRAM_CHAT_ID"] = ask("tgc", env.get("TELEGRAM_CHAT_ID", ""))
        zcur = env.get("ENABLE_ZABBIX", "true") == "true"
        ask.hint("h_zbx")
        z = ask("zbx", ("o" if lang == "fr" else "y") if zcur else "n").lower()
        env_new["ENABLE_ZABBIX"] = "true" if z in s["yes"] else "false"

    # configuration finale (les autres sections de l'ancienne config sont gardées)
    cfg["site_word"] = {"one": one, "many": many}
    cfg["sites"] = [x for x in sites if x["subnets"]]     # vide = réseau local détecté au démarrage du cockpit
    if ign:
        cfg["ignore_networks"] = ign
    else:
        cfg.pop("ignore_networks", None)
    names = cfg.get("names") or {}
    names["dns_servers"] = dns
    names.setdefault("strip_domain", True)
    cfg["names"] = names
    watch = [x for x in watch if x is not gw_old]
    if gw_ip:
        watch.insert(0, {"name": (gw_old or {}).get("name") or s["gwname"], "ip": gw_ip, "role": (gw_old or {}).get("role") or "firewall"})
    cfg["watch"] = watch
    old_checks = {str(x.get("ip")): x for x in (cfg.get("dns_checks") or [])}
    cfg["dns_checks"] = [old_checks.get(ip) or {"name": f"DNS {ip}", "ip": ip} for ip in dns]
    for k, v in (("scan", {"enabled": True, "interval_minutes": 30, "netbios": True}),
                 ("snmp", {"community": "", "devices": [], "try_discovered": False}),
                 ("http_checks", []), ("overrides", {}), ("subnet_names", {})):
        cfg.setdefault(k, v)

    print(f"\n  {s['summary']}")
    for x in sites:
        print(f"    {x['name']:<28} {', '.join(x['subnets'])}")
    print(f"    DNS {', '.join(dns) or '-'}   {s['gw']} {gw_ip or '-'}")
    if env_new.get("VCENTER_URL") or vc_cur:
        creds = env_new.get("VCENTER_USER") and (env_new.get("VCENTER_PASSWORD") or env.get("VCENTER_PASSWORD"))
        print(f"    VMware {env_new.get('VCENTER_URL') or vc_cur}" + ("" if creds or not env_new.get("VCENTER_URL") else f"  {s['nocreds']}"))
    if env_new.get("PROXMOX_URL") or pve_cur:
        creds = env_new.get("PROXMOX_TOKEN_ID") and (env_new.get("PROXMOX_TOKEN_SECRET") or env.get("PROXMOX_TOKEN_SECRET"))
        print(f"    Proxmox {env_new.get('PROXMOX_URL') or pve_cur}" + ("" if creds or not env_new.get("PROXMOX_URL") else f"  {s['nocreds']}"))
    if env_new.get("UNIFI_URL") or uni_cur:
        creds = env_new.get("UNIFI_USER") and (env_new.get("UNIFI_PASSWORD") or env.get("UNIFI_PASSWORD"))
        print(f"    UniFi {env_new.get('UNIFI_URL') or uni_cur}" + ("" if creds or not env_new.get("UNIFI_URL") else f"  {s['nocreds']}"))
    for label, var, need in (("Veeam", "VEEAM_URL", ("VEEAM_USER", "VEEAM_PASSWORD")), ("Proxmox Backup Server", "PBS_URL", ("PBS_TOKEN_ID", "PBS_TOKEN_SECRET"))):
        if env_new.get(var) or bak[var]:
            print(f"    {label} {env_new.get(var) or bak[var]}" + ("" if all(env_new.get(k) or env.get(k) for k in need) else f"  {s['nocreds']}"))
    if not light:
        print(f"    Zabbix {env_new['ENABLE_ZABBIX']}")
    if interactive and ask.raw("\n" + s["save"], s["yes"][0]).lower() not in s["yes"]:
        print(s["cancel"])
        return 1

    bad = [k for k, v in env_new.items() if not _env_ok(v)]
    if bad:   # rien n'est écrit : mieux vaut reposer la question que garder une valeur abîmée
        print(f"\n  ✖ {', '.join(bad)} : {s['badchars']}")
        return 1
    CONFIG.parent.mkdir(parents=True, exist_ok=True)
    head = ("# NetCockpit : what to discover and monitor (written by ./setup.sh --configure; you can edit it by hand)\n"
            "# Reference of every option: config/cockpit.example.yml and docs/configuration.md\n\n")
    CONFIG.write_text(head + yaml.safe_dump(cfg, sort_keys=False, allow_unicode=True, default_flow_style=None, width=120),
                      encoding="utf-8")
    env_set(env_new)
    print(f"\n  ✔ {s['saved']}\n")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (KeyboardInterrupt, EOFError):
        print()
        sys.exit(1)
