"""Marque et système d'un équipement, à partir de ce que le cockpit voit déjà (lecture seule, rien de plus n'est interrogé) :
- le fabricant de la carte réseau (adresse MAC, donné par nmap) ;
- la description SNMP (sysDescr) et l'identifiant du constructeur (sysObjectID, numéro d'entreprise IANA).

Sert à l'affichage (fiche, inventaire, recherche) : « Cisco · IOS », « Synology · DSM », « Fortinet · FortiOS »…"""
import re

# numéro d'entreprise IANA (1.3.6.1.4.1.<n>) -> marque
ENTERPRISE = {
    9: "Cisco", 11: "HP", 43: "3Com", 171: "D-Link", 207: "Allied Telesis", 253: "Xerox", 318: "APC", 367: "Ricoh",
    368: "Axis", 534: "Eaton", 641: "Lexmark", 674: "Dell", 890: "Zyxel", 1248: "Epson", 1347: "Kyocera", 1602: "Canon",
    1916: "Extreme Networks", 1991: "Brocade", 2011: "Huawei", 2435: "Brother", 2604: "Sophos", 2636: "Juniper",
    3375: "F5", 4526: "Netgear", 6486: "Alcatel-Lucent", 6574: "Synology", 6876: "VMware", 8072: "Net-SNMP",
    11256: "Stormshield", 11863: "TP-Link", 12356: "Fortinet", 14179: "Cisco",
    14823: "Aruba", 14988: "MikroTik", 18334: "Konica Minolta", 21067: "Ruckus", 24681: "QNAP", 25053: "Ruckus",
    25461: "Palo Alto Networks", 25506: "H3C", 29671: "Cisco Meraki", 30065: "Arista", 39165: "Hikvision",
    41112: "Ubiquiti", 47196: "HPE", 1004849: "Dahua", 3955: "Linksys", 5951: "Citrix",
    8741: "SonicWall", 3097: "WatchGuard", 2620: "Check Point", 1981: "EMC", 789: "NetApp",
    232: "HPE", 3224: "Juniper", 6889: "Avaya",    476: "Vertiv",
}

# description SNMP -> (marque, système) ; la première règle qui correspond gagne
DESCR = [
    (r"Cisco IOS[ -]XE|IOS-XE|IOSXE|CAT9K|CAT3K_CAA", "Cisco", "IOS XE"), (r"Cisco NX-OS", "Cisco", "NX-OS"), (r"Cisco Adaptive Security", "Cisco", "ASA"),
    (r"Cisco IOS", "Cisco", "IOS"), (r"Meraki", "Cisco Meraki", None), (r"Cisco", "Cisco", None),
    (r"ArubaOS-CX|AOS-CX|Aruba \w+ +(?:[\w.-]+ +)*[A-Z]{2}\.1\d\.", "Aruba", "AOS-CX"),
    (r"(?:Aruba|HPE?|ProCurve) J\w+ .*revision [A-Z]{1,2}\.\d\d", "HPE Aruba", "AOS-S"), (r"ArubaOS|Aruba", "Aruba", "ArubaOS"),
    (r"ProCurve|HP[E]? (?:J\d|Switch|OfficeConnect|1920|19\d\d|2530|2930|5130)|Comware", "HPE", None),
    (r"FortiGate|FortiOS|FortiSwitch|FortiAP", "Fortinet", "FortiOS"), (r"PAN-OS|Palo Alto", "Palo Alto Networks", "PAN-OS"),
    (r"Stormshield|NETASQ", "Stormshield", "SNS"), (r"Sophos|XG Firewall|SFOS", "Sophos", "SFOS"),
    (r"WatchGuard|Fireware", "WatchGuard", "Fireware"), (r"SonicWall|SonicOS", "SonicWall", "SonicOS"),
    (r"pfSense", "Netgate", "pfSense"), (r"OPNsense", "OPNsense", "OPNsense"),
    (r"RouterOS|MikroTik", "MikroTik", "RouterOS"), (r"EdgeOS|EdgeSwitch|EdgeRouter", "Ubiquiti", "EdgeOS"),
    (r"UniFi|UAP|USW|U6-|UDM", "Ubiquiti", "UniFi"), (r"Ubiquiti", "Ubiquiti", None),
    (r"JUNOS|Juniper", "Juniper", "Junos"), (r"Arista", "Arista", "EOS"), (r"Huawei|VRP", "Huawei", "VRP"),
    (r"Zyxel|ZyXEL", "Zyxel", None), (r"Netgear|NETGEAR|ProSAFE", "Netgear", None), (r"TP-?Link|JetStream|Omada", "TP-Link", None),
    (r"D-Link|DGS-|DES-", "D-Link", None), (r"Allied Telesis|AlliedWare", "Allied Telesis", "AlliedWare"),
    (r"Dell (?:EMC )?Networking|PowerConnect|OS10", "Dell", None), (r"Extreme|EXOS|ExtremeXOS", "Extreme Networks", "EXOS"),
    (r"Ruckus|ICX", "Ruckus", None), (r"Synology|DSM", "Synology", "DSM"), (r"QNAP|QTS|QuTS", "QNAP", "QTS"),
    (r"TrueNAS|FreeNAS", "TrueNAS", "TrueNAS"), (r"NetApp|ONTAP", "NetApp", "ONTAP"),
    (r"VMware ESXi", "VMware", "ESXi"), (r"Proxmox", "Proxmox", "Proxmox VE"),
    (r"APC|Smart-UPS|Network Management Card", "APC", None), (r"Eaton|Powerware", "Eaton", None),
    (r"Brother", "Brother", None), (r"Kyocera|ECOSYS|TASKalfa", "Kyocera", None), (r"Ricoh|RICOH", "Ricoh", None),
    (r"Lexmark", "Lexmark", None), (r"Xerox", "Xerox", None), (r"Canon", "Canon", None), (r"EPSON|Epson", "Epson", None),
    (r"HP (?:LaserJet|Color LaserJet|OfficeJet|PageWide|ETHERNET MULTI-ENVIRONMENT)|JETDIRECT", "HP", None),
    (r"Konica|bizhub", "Konica Minolta", None), (r"AXIS", "Axis", None), (r"Hikvision|HIKVISION", "Hikvision", None),
    (r"Yealink", "Yealink", None), (r"Grandstream", "Grandstream", None), (r"Polycom|Poly\b", "Poly", None),
    (r"Windows", None, "Windows"), (r"Linux", None, "Linux"), (r"FreeBSD", None, "FreeBSD"),
]
DESCR = [(re.compile(rx), b, s) for rx, b, s in DESCR]

# nom de fabricant de carte réseau (nmap, base IEEE) -> marque courte
VENDOR = [
    (r"cisco meraki", "Cisco Meraki"), (r"cisco", "Cisco"), (r"aruba|hewlett packard enterprise", "HPE Aruba"),
    (r"hewlett[- ]packard|\bhp\b", "HP"), (r"fortinet", "Fortinet"), (r"palo alto", "Palo Alto Networks"),
    (r"stormshield|netasq|arkoon", "Stormshield"), (r"sophos", "Sophos"), (r"watchguard", "WatchGuard"), (r"sonicwall", "SonicWall"),
    (r"netgate", "Netgate"), (r"mikrotik|routerboard", "MikroTik"), (r"ubiquiti", "Ubiquiti"), (r"juniper", "Juniper"),
    (r"arista", "Arista"), (r"huawei", "Huawei"), (r"zyxel", "Zyxel"), (r"netgear", "Netgear"), (r"tp-?link", "TP-Link"),
    (r"d-link", "D-Link"), (r"allied telesis", "Allied Telesis"), (r"extreme net", "Extreme Networks"), (r"ruckus", "Ruckus"),
    (r"synology", "Synology"), (r"qnap", "QNAP"), (r"netapp", "NetApp"), (r"vmware", "VMware"), (r"dell", "Dell"),
    (r"lenovo", "Lenovo"), (r"intel corp", "Intel"), (r"realtek", "Realtek"), (r"apple", "Apple"), (r"samsung", "Samsung"),
    (r"microsoft", "Microsoft"), (r"brother", "Brother"), (r"kyocera", "Kyocera"), (r"ricoh", "Ricoh"), (r"lexmark", "Lexmark"),
    (r"xerox", "Xerox"), (r"canon", "Canon"), (r"seiko epson|epson", "Epson"), (r"konica", "Konica Minolta"),
    (r"axis comm", "Axis"), (r"hikvision", "Hikvision"), (r"dahua", "Dahua"), (r"yealink", "Yealink"), (r"grandstream", "Grandstream"),
    (r"polycom", "Poly"), (r"american power|\bapc\b|schneider", "APC"), (r"eaton", "Eaton"), (r"raspberry", "Raspberry Pi"),
    (r"supermicro|super micro", "Supermicro"), (r"giga-?byte", "Gigabyte"), (r"asustek", "ASUS"),
]
VENDOR = [(re.compile(rx, re.I), b) for rx, b in VENDOR]

_OID = re.compile(r"^\.?1\.3\.6\.1\.4\.1\.(\d+)")


# référence du modèle dans la description SNMP, quand le switch ne la donne pas ailleurs
MODEL = [re.compile(rx) for rx in (
    r"^(?:Aruba|HPE?|ProCurve) (J\w{4,6} [\w+-]+)", r"^Aruba (J\w{4,6})\b", r"\b((?:CBS|SG|SF|SX)\d{3}[\w-]*)", r"^RouterOS (\S+)",
    r"Juniper Networks, Inc\. (\S+)", r"\b((?:GS|XS|MS|GC|FS|JGS)M?\d{3}[\w-]*)", r"\b(D[GEX]S-\d{3,4}[\w-]*)", r"\b(T\d{4}G?-[\w-]+|TL-S\w+|SG\d{4}\w*)",
    r"Cisco IOS Software.*?, (\w+) Software", r"\b(USW-[\w-]+|USW [\w ]{2,20}\d\w*)")]


def model(descr):
    for rx in MODEL:
        m = rx.search(str(descr or ""))
        if m:
            return m.group(1)[:60]
    return None


def from_oid(oid):
    m = _OID.match(str(oid or "").strip())
    return ENTERPRISE.get(int(m.group(1))) if m else None


def identify(vendor=None, descr=None, oid=None):
    """{'brand': 'Cisco', 'os': 'IOS'} (chaque clé peut manquer). L'SNMP est plus sûr que la MAC : il passe en premier."""
    out = {}
    d = str(descr or "")
    for rx, b, s in DESCR:
        if rx.search(d):
            if b:
                out["brand"] = b
            if s:
                out["os"] = s
            break
    b = from_oid(oid)
    if b and b not in ("Net-SNMP",) and "brand" not in out:
        out["brand"] = b
    if "brand" not in out and vendor:
        for rx, b in VENDOR:
            if rx.search(str(vendor)):
                out["brand"] = b
                break
    return out


def label(info):
    """« Cisco · IOS », « Synology », « Linux » ou ''."""
    return " · ".join(x for x in (info.get("brand"), info.get("os")) if x)
