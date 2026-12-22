"""Topologie des switchs par SNMP (lecture seule) : ports, LLDP/CDP, table des MAC, ARP.

Utilisé seulement si une communauté SNMP est fournie (lecture seule, réglée sur les switchs ou demandée à qui gère le réseau)."""
import logging
import os
import re
import subprocess
import tempfile
import threading
from typing import NamedTuple

import brands
import vlans

log = logging.getLogger("cockpit.snmp")

OID = {
    "sysName": ".1.3.6.1.2.1.1.5.0",
    "sysDescr": ".1.3.6.1.2.1.1.1.0",
    "sysObjectID": ".1.3.6.1.2.1.1.2.0",
    "ifDescr": ".1.3.6.1.2.1.2.2.1.2",
    "ifType": ".1.3.6.1.2.1.2.2.1.3",
    "entClass": ".1.3.6.1.2.1.47.1.1.1.1.5",
    "entModel": ".1.3.6.1.2.1.47.1.1.1.1.13",
    "vtpVlanState": ".1.3.6.1.4.1.9.9.46.1.3.1.1.2.1",
    "ifName": ".1.3.6.1.2.1.31.1.1.1.1",
    "ifAlias": ".1.3.6.1.2.1.31.1.1.1.18",
    "ifHighSpeed": ".1.3.6.1.2.1.31.1.1.1.15",
    "ifOperStatus": ".1.3.6.1.2.1.2.2.1.8",
    "basePortIfIndex": ".1.3.6.1.2.1.17.1.4.1.2",
    "qFdbPort": ".1.3.6.1.2.1.17.7.1.2.2.1.2",
    "dFdbPort": ".1.3.6.1.2.1.17.4.3.1.2",
    "lldpLocPortId": ".1.0.8802.1.1.2.1.3.7.1.3",
    "lldpLocPortDesc": ".1.0.8802.1.1.2.1.3.7.1.4",
    "lldpRemChassisId": ".1.0.8802.1.1.2.1.4.1.1.5",
    "lldpRemPortId": ".1.0.8802.1.1.2.1.4.1.1.7",
    "lldpRemPortDesc": ".1.0.8802.1.1.2.1.4.1.1.8",
    "lldpRemSysName": ".1.0.8802.1.1.2.1.4.1.1.9",
    "cdpAddress": ".1.3.6.1.4.1.9.9.23.1.2.1.1.4",
    "cdpDeviceId": ".1.3.6.1.4.1.9.9.23.1.2.1.1.6",
    "cdpDevicePort": ".1.3.6.1.4.1.9.9.23.1.2.1.1.7",
    "cdpPlatform": ".1.3.6.1.4.1.9.9.23.1.2.1.1.8",
    "arpPhys": ".1.3.6.1.2.1.4.22.1.2",
}


def _clean(v):
    v = v.strip()
    if len(v) >= 2 and v[0] == v[-1] == '"':
        v = v[1:-1]
    return v


_confs = {}
_confs_lock = threading.Lock()


AUTH = {"MD5": "MD5", "SHA": "SHA", "SHA1": "SHA", "SHA224": "SHA-224", "SHA256": "SHA-256", "SHA384": "SHA-384", "SHA512": "SHA-512"}
# « C » : la variante de Cisco pour allonger la clé ; la même longueur ne suffit pas pour se comprendre
PRIV = {"DES": "DES", "AES": "AES", "AES128": "AES", "AES192": "AES-192", "AES256": "AES-256", "AES192C": "AES-192-C", "AES256C": "AES-256-C"}


class V3(NamedTuple):
    """Compte SNMPv3 en lecture seule. Sans mot de passe de chiffrement : authentifié mais lisible ; sans aucun : nom seul."""
    user: str
    auth: str = "SHA"
    auth_pass: str = ""
    priv: str = "AES"
    priv_pass: str = ""
    context: str = ""

    def level(self):
        return "authPriv" if self.auth_pass and self.priv_pass else "authNoPriv" if self.auth_pass else "noAuthNoPriv"


def protocol(table, value, default):
    """« sha-256 », « SHA256 » -> « SHA-256 » ; None si ce n'est pas un protocole connu."""
    k = re.sub(r"[^A-Z0-9]", "", str(value or default).upper())
    return table.get(k)


def v3_account(env):
    """Compte SNMPv3 du .env (SNMP_V3_*), ou None. Un réglage inutilisable est dit dans le journal, sans le mot de passe."""
    user = (env("SNMP_V3_USER", "") or "").strip()
    if not user:
        return None
    auth, priv = protocol(AUTH, env("SNMP_V3_AUTH_PROTOCOL"), "SHA"), protocol(PRIV, env("SNMP_V3_PRIV_PROTOCOL"), "AES")
    a, x = env("SNMP_V3_AUTH_PASSWORD", "") or "", env("SNMP_V3_PRIV_PASSWORD", "") or ""
    why = "protocole d'authentification inconnu (MD5, SHA, SHA224, SHA256, SHA384, SHA512)" if not auth else \
        "protocole de chiffrement inconnu (DES, AES, AES192, AES256, AES192C, AES256C)" if not priv else \
        "un mot de passe SNMPv3 fait au moins 8 caractères" if (a and len(a) < 8) or (x and len(x) < 8) else \
        "le chiffrement demande aussi un mot de passe d'authentification" if x and not a else None
    if why:
        log.error("SNMPv3 ignoré : %s", why)
        return None
    return V3(user, auth, a, priv, x)


def accounts(cfg):
    """Comptes à essayer, dans l'ordre : SNMPv3 s'il est réglé, puis la communauté v2c."""
    return [c for c in (cfg["snmp"].get("v3"), cfg["snmp"].get("community")) if c]


def conf_text(cred):
    """snmp.conf lu par snmpwalk. None si une valeur contient un retour à la ligne ou un caractère de contrôle : elle pourrait
    ajouter une autre directive au fichier."""
    values = [cred.user, cred.auth_pass, cred.priv_pass, cred.context] if isinstance(cred, V3) else [cred]
    if not values[0] or any(re.search(r"[\x00-\x1f\x7f]", v) for v in values):
        return None
    q = lambda v: '"' + v.replace("\\", "\\\\").replace('"', '\\"') + '"'
    if not isinstance(cred, V3):
        return f"defVersion 2c\ndefCommunity {q(cred)}\n"
    out = ["defVersion 3", f"defSecurityName {q(cred.user)}", f"defSecurityLevel {cred.level()}"]
    if cred.auth_pass:
        out += [f"defAuthType {cred.auth}", f"defAuthPassphrase {q(cred.auth_pass)}"]
        if cred.priv_pass:
            out += [f"defPrivType {cred.priv}", f"defPrivPassphrase {q(cred.priv_pass)}"]
    if cred.context:
        out.append(f"defContext {q(cred.context)}")
    return "\n".join(out) + "\n"


def conf_dir(community):
    """Dossier privé (700) qui contient ce snmp.conf. La communauté passe par lui et non par la ligne de commande : les
    arguments d'un processus se lisent avec « ps » par tous les comptes de la machine (le cockpit partage son réseau, pas
    ses processus, mais une autre installation peut partager les deux)."""
    with _confs_lock:
        d = _confs.get(community)
        if d and os.path.isfile(os.path.join(d, "snmp.conf")):
            return d
        text = conf_text(community)
        if text is None:
            log.warning("compte SNMP refusé : il contient un caractère de contrôle")
            return None
        d = tempfile.mkdtemp(prefix="nc-snmp-")           # créé en 700
        fd = os.open(os.path.join(d, "snmp.conf"), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        _confs[community] = d
        return d


def walk(ip, community, oid, timeout=60, tool="snmpwalk", octets=False):
    """snmpwalk -> {suffixe_index: valeur}. octets : les chaînes en hexadécimal (« 41 42 »), pour une adresse MAC ou IP que
    snmpwalk afficherait sinon comme du texte quand tous ses octets sont des lettres."""
    conf = conf_dir(community)
    if conf is None:
        return {}
    cmd = [tool, "-On", "-Oqx" if octets else "-Oq", "-t", "2", "-r", "1", ip, oid]
    env = dict(os.environ, SNMPCONFPATH=conf, SNMP_PERSISTENT_DIR=conf, MIBS="")
    for k in [k for k in env if k.startswith("SNMP_") and k != "SNMP_PERSISTENT_DIR"]:
        del env[k]                                        # ni communauté ni mots de passe v3 dans l'environnement du processus
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, errors="replace", timeout=timeout, env=env).stdout
    except (subprocess.TimeoutExpired, FileNotFoundError) as e:
        log.debug("%s %s %s : %s", tool, ip, oid, type(e).__name__)
        return {}
    res = {}
    base = oid.rstrip(".") + "."
    lines = []
    for line in out.splitlines():
        if line.startswith("."):
            lines.append(line)
        elif octets and lines:                             # snmpwalk coupe les longues suites d'octets tous les 16
            lines[-1] += " " + line
    for line in lines:
        parts = line.split(" ", 1)
        key = parts[0]
        val = _clean(parts[1]) if len(parts) > 1 else ""
        if "No Such" in val or "No more variables" in val:
            continue
        if key == oid:
            res[""] = val
        elif key.startswith(base):
            res[key[len(base):]] = val
    return res


def get(ip, community, oid):
    return walk(ip, community, oid, timeout=15, tool="snmpget").get("")


def _hexmac(v):
    """'00 1B 54 00 10 02' / '0:1b:54:0:10:2' / '00:1b:...' -> '00:1b:54:00:10:02'."""
    parts = re.split(r"[\s:.-]+", v.strip())
    parts = [p for p in parts if p]
    if len(parts) == 6 and all(re.fullmatch(r"[0-9A-Fa-f]{1,2}", p) for p in parts):
        return ":".join(p.zfill(2) for p in parts).lower()
    return None


def _hexip(v):
    parts = [p for p in re.split(r"\s+", v.strip()) if p]
    if len(parts) == 4 and all(re.fullmatch(r"[0-9A-Fa-f]{2}", p) for p in parts):
        return ".".join(str(int(p, 16)) for p in parts)
    if re.fullmatch(r"\d+\.\d+\.\d+\.\d+", v.strip()):
        return v.strip()
    return None


def _text(hexa):
    """Octets « 53 57 2D 31 » -> « SW-1 » ; inchangé si ce ne sont pas des octets."""
    parts = [x for x in re.split(r"[\s:]+", (hexa or "").strip()) if x]
    if not parts or not all(re.fullmatch(r"[0-9A-Fa-f]{2}", x) for x in parts):
        return hexa
    return bytes(int(x, 16) for x in parts).decode("utf-8", "replace").strip("\x00 ")


# Types d'interface (ifType) qui ne sont pas des prises : boucles, VLAN, tunnels, interfaces internes…
VIRTUAL_TYPES = {"1", "24", "53", "131", "135", "136", "142", "150", "209"}
LAG = "161"


def _ports(ip, cred):
    """Interfaces du switch. Les interfaces virtuelles sont gardées à part : une table de MAC peut s'y référer."""
    names, descr = walk(ip, cred, OID["ifName"]), walk(ip, cred, OID["ifDescr"])
    alias, speed, oper, kind = (walk(ip, cred, OID[k]) for k in ("ifAlias", "ifHighSpeed", "ifOperStatus", "ifType"))
    ports = {}
    for idx in names or descr:
        t = re.sub(r"\D", "", str(kind.get(idx, "")))
        ports[idx] = {"ifindex": idx, "name": names.get(idx) or descr.get(idx) or f"if{idx}", "alias": alias.get(idx, ""),
                      "speed_mbps": int(speed[idx]) if str(speed.get(idx, "")).isdigit() else 0,
                      "up": str(oper.get(idx, "")).startswith(("1", "up")), "macs": [], "neighbors": [], "_type": t}
    return ports


def _physical(ports):
    """{ifIndex: ifIndex de la prise}. Juniper range les MAC et les voisins sous « ge-0/0/1.0 », l'unité logique de ge-0/0/1."""
    by_name = {p["name"]: k for k, p in ports.items()}
    return {k: by_name.get(re.sub(r"\.\d+$", "", p["name"]), k) for k, p in ports.items()}


def _mac_table(ip, cred, is_cisco):
    """[(mac, port du pont, {port du pont: ifIndex})]. Avec VLAN (Q-BRIDGE), sinon classique (BRIDGE-MIB). Les Catalyst ne donnent
    que le VLAN 1 par la méthode classique : il faut demander chaque VLAN, « communauté@10 » en v2c, contexte « vlan-10 » en v3."""
    def rows(fdb, base):
        out = []
        for idx, bport in fdb.items():
            o = idx.split(".")[-6:]
            if len(o) == 6 and all(x.isdigit() and int(x) < 256 for x in o) and bport not in ("0", ""):
                out.append((":".join(f"{int(x):02x}" for x in o), bport, base))
        return out
    base = walk(ip, cred, OID["basePortIfIndex"])            # port du pont -> ifIndex
    found = rows(walk(ip, cred, OID["qFdbPort"]), base)
    if found:
        return found, base
    found = rows(walk(ip, cred, OID["dFdbPort"]), base)
    if is_cisco:
        vlans = [v for v, st in walk(ip, cred, OID["vtpVlanState"]).items() if v.isdigit() and v != "1" and not 1002 <= int(v) <= 1005 and st.startswith(("1", "operational"))]
        for v in vlans[:64]:
            c = cred._replace(context=f"vlan-{v}") if isinstance(cred, V3) else f"{cred}@{v}"
            fdb = walk(ip, c, OID["dFdbPort"])
            if fdb:
                found += rows(fdb, walk(ip, c, OID["basePortIfIndex"]))
    return found, base


def model_of(ip, cred, descr):
    """Référence du châssis (ENTITY-MIB), sinon tirée de la description."""
    kind, model = walk(ip, cred, OID["entClass"]), walk(ip, cred, OID["entModel"])
    for want in ("3", "11", None):                           # châssis, pile, puis le premier composant qui en donne une
        for idx in sorted(model, key=lambda k: int(k) if k.isdigit() else 0):
            if (want is None or re.sub(r"\D", "", kind.get(idx, "")) == want) and model[idx].strip(' "'):
                return model[idx].strip(' "')[:60]
    return brands.model(descr)


def poll_device(ip, community):
    """Lit un équipement réseau, avec une communauté v2c ou un compte V3. Retourne None s'il ne répond pas en SNMP."""
    name = get(ip, community, OID["sysName"])
    if name is None:
        return None
    descr = get(ip, community, OID["sysDescr"]) or ""
    oid = get(ip, community, OID["sysObjectID"]) or ""
    ports = _ports(ip, community)
    phys = _physical(ports)
    is_cisco = brands.from_oid(oid) == "Cisco" or "Cisco" in descr
    entries, base = _mac_table(ip, community, is_cisco)
    try:
        lan = vlans.read(lambda o, octets=False: walk(ip, community, o, octets=octets), ports, phys, base, is_cisco)
    except Exception:                                    # une réponse inattendue ne prive pas des ports ni des voisins
        log.exception("VLAN de %s", ip)
        lan = {}
    for mac, bport, bmap in entries:
        ifidx = bmap.get(bport, bport)
        ifidx = phys.get(ifidx, ifidx)
        if ifidx in ports and mac not in ports[ifidx]["macs"]:
            ports[ifidx]["macs"].append(mac)

    # LLDP : index = timeMark.localPort.remIndex ; localPort -> nom via lldpLocPortId/Desc ou ifIndex
    loc_id = walk(ip, community, OID["lldpLocPortId"])
    loc_desc = walk(ip, community, OID["lldpLocPortDesc"])
    rem_name = walk(ip, community, OID["lldpRemSysName"])
    rem_port = walk(ip, community, OID["lldpRemPortId"])
    rem_pdesc = walk(ip, community, OID["lldpRemPortDesc"])
    rem_chassis = {k: _hexmac(v) or _text(v) for k, v in walk(ip, community, OID["lldpRemChassisId"], octets=True).items()}
    by_name = {p["name"]: k for k, p in ports.items()}
    for idx in set(rem_name) | set(rem_chassis):
        parts = idx.split(".")
        if len(parts) < 3:
            continue
        lport = parts[1]
        pname = loc_id.get(lport) or loc_desc.get(lport)
        # numéro de port LLDP : le nom du port, sinon l'ifIndex, sinon le port du pont (selon les constructeurs)
        key = by_name.get(pname) or (pname if pname in ports else None) or (lport if lport in ports else None) or base.get(lport)
        key = phys.get(key, key) if key in ports else None
        if key is None:
            key = f"lldp{lport}"
            ports[key] = {"ifindex": key, "name": pname or f"port {lport}", "alias": "", "speed_mbps": 0,
                          "up": True, "macs": [], "neighbors": []}
        ports[key]["neighbors"].append({
            "proto": "LLDP", "name": rem_name.get(idx) or rem_chassis.get(idx),
            "chassis_mac": _hexmac(rem_chassis.get(idx, "")),
            "port": rem_pdesc.get(idx) or rem_port.get(idx), "ip": None, "platform": None})

    # CDP : index = ifIndex.deviceIndex
    cdp_id = walk(ip, community, OID["cdpDeviceId"])
    cdp_port = walk(ip, community, OID["cdpDevicePort"])
    cdp_addr = walk(ip, community, OID["cdpAddress"], octets=True)
    cdp_plat = walk(ip, community, OID["cdpPlatform"])
    for idx, dev in cdp_id.items():
        ifidx = idx.split(".")[0]
        if ifidx not in ports:
            continue
        peer = re.sub(r"\(.*\)$", "", dev).strip()
        if any(n["name"] == peer for n in ports[ifidx]["neighbors"]):
            continue
        ports[ifidx]["neighbors"].append({"proto": "CDP", "name": peer, "chassis_mac": None,
                                          "port": cdp_port.get(idx), "ip": _hexip(cdp_addr.get(idx, "")),
                                          "platform": cdp_plat.get(idx)})

    # ARP (routeurs / switchs L3 / firewalls) : IP -> MAC, utile pour les réseaux distants
    arp = {}
    for idx, mac in walk(ip, community, OID["arpPhys"], octets=True).items():
        parts = idx.split(".")
        if len(parts) >= 5:
            m = _hexmac(mac)
            if m:
                arp[".".join(parts[-4:])] = m

    # à l'écran : les prises, et un agrégat ou une interface virtuelle seulement si quelque chose s'y rattache
    shown = [p for k, p in ports.items() if phys.get(k, k) == k and (p["macs"] or p["neighbors"] or p.get("_type", "") not in VIRTUAL_TYPES | {LAG})]
    for p in shown:
        p.pop("_type", None)
    return {"ip": ip, "version": 3 if isinstance(community, V3) else 2, "model": model_of(ip, community, descr), "name": name, "descr": descr.splitlines()[0][:160] if descr else "", "oid": str(oid)[:120],
            "ports": shown, "arp": arp, **lan}


def build_links(switches, mac_to_node, switch_ids):
    """À partir des équipements SNMP : liens switch-switch (LLDP/CDP) et équipement-port (table MAC).

    switches    : liste retournée par poll_device
    mac_to_node : {mac: node_id}
    switch_ids  : fonction (nom, ip) -> node_id d'un switch connu ou None
    Retour : [(switch_node_id, port_name, target_node_id, proto)]
    """
    links = []
    for sw in switches:
        sid = switch_ids(sw["name"], sw["ip"])
        for p in sw["ports"]:
            # voisins LLDP/CDP connus = liens inter-équipements (uplinks)
            for nb in p["neighbors"]:
                tid = switch_ids(nb.get("name"), nb.get("ip"))
                if tid is None and nb.get("chassis_mac"):
                    tid = mac_to_node.get(nb["chassis_mac"])
                if tid and tid != sid:
                    links.append((sid, p["name"], tid, nb["proto"]))
            p["uplink"] = bool(p["neighbors"]) or len(p["macs"]) > 6
    # MAC apprises sur des ports d'accès (pas les uplinks) = équipement branché directement
    best = {}
    for sw in switches:
        sid = switch_ids(sw["name"], sw["ip"])
        for p in sw["ports"]:
            if p.get("uplink"):
                continue
            for mac in p["macs"]:
                tid = mac_to_node.get(mac)
                if not tid or tid == sid:
                    continue
                score = len(p["macs"])
                if tid not in best or score < best[tid][0]:
                    best[tid] = (score, sid, p["name"])
    for tid, (_, sid, pname) in best.items():
        links.append((sid, pname, tid, "MAC"))
    return links
