"""SNMP answers of common switches, written from the makers' documentation and MIBs. They are not recordings of real devices:
they check how NetCockpit reads each family's way of answering (port names, MAC tables, LLDP numbering), not the hardware.

Each family is a small network: port 1 has a PC (MAC 00:00:5e:00:53:01), port 2 another one, the last port leads to SW-CORE."""

PC1, PC2, CORE = "00:00:5e:00:53:01", "00:00:5e:00:53:02", "41:42:43:44:45:46"     # the last one is printable: « ABCDEF »
IF, IFX = "1.3.6.1.2.1.2.2.1", "1.3.6.1.2.1.31.1.1.1"
BASE, DFDB, QFDB = "1.3.6.1.2.1.17.1.4.1.2", "1.3.6.1.2.1.17.4.3.1.2", "1.3.6.1.2.1.17.7.1.2.2.1.2"
LLDP = "1.0.8802.1.1.2.1"
CDP = "1.3.6.1.4.1.9.9.23.1.2.1.1"
STR, INT, OID, HEX, GAUGE = "4", "2", "6", "4x", "66"


def dotted(mac):
    return ".".join(str(int(x, 16)) for x in mac.split(":"))


def hexa(mac):
    return mac.replace(":", "")


def family(descr, oid, ports, *, name="SW-TEST", virtual=(), fdb="q", bridge=None, lldp="name", cdp=False, model=None, unit="", vlans=None, arp=False):
    """ports: {ifIndex: name}, the last one is the uplink. bridge: ifIndex -> bridge port. fdb: q (Q-BRIDGE), d (BRIDGE-MIB) or vlan
    (Cisco Catalyst: one table per VLAN). unit: suffix of the logical interface that owns the tables (Juniper)."""
    idx = list(ports)
    up = idx[-1]
    rows = [("1.3.6.1.2.1.1.1.0", STR, descr), ("1.3.6.1.2.1.1.2.0", OID, oid), ("1.3.6.1.2.1.1.5.0", STR, name)]
    units = {i: i + 1000 for i in idx} if unit else {}
    bridge = bridge or {i: n + 1 for n, i in enumerate(idx)}
    own = lambda i: units.get(i, i)
    for i, n in list(ports.items()) + [(units[i], ports[i] + unit) for i in units] + [(i, n) for i, n, _ in virtual]:
        kind = next((t for j, _, t in virtual if j == i), 53 if i in units.values() else 6)
        rows += [(f"{IF}.2.{i}", STR, n), (f"{IF}.3.{i}", INT, kind), (f"{IF}.8.{i}", INT, 1 if i in (idx[0], idx[1], up) or i in units.values() else 2),
                 (f"{IFX}.1.{i}", STR, n), (f"{IFX}.15.{i}", GAUGE, 1000), (f"{IFX}.18.{i}", STR, "uplink to core" if i == up else "")]
    if model:
        rows += [("1.3.6.1.2.1.47.1.1.1.1.5.1", INT, 3), ("1.3.6.1.2.1.47.1.1.1.1.13.1", STR, model)]
    seen = [(PC1, idx[0]), (PC2, idx[1]), (CORE, up)] + [(f"00:00:5e:00:53:{k:02x}", up) for k in range(0x40, 0x4a)]
    contexts = {}
    if fdb == "vlan":
        rows += [(f"{BASE}.{bridge[up]}", INT, up)]
        rows += [(f"1.3.6.1.4.1.9.9.46.1.3.1.1.2.1.{v}", INT, 1) for v in (1, *vlans, 1002)]
        for v, ifs in vlans.items():
            contexts[v] = [(f"{BASE}.{bridge[i]}", INT, i) for i in ifs] + [(f"{DFDB}.{dotted(m)}", INT, bridge[i]) for m, i in seen if i in ifs]
    else:
        rows += [(f"{BASE}.{bridge[i]}", INT, own(i)) for i in idx]
        rows += [(f"{QFDB}.10.{dotted(m)}" if fdb == "q" else f"{DFDB}.{dotted(m)}", INT, bridge[i]) for m, i in seen]
    num = {"name": up, "ifindex": own(up), "bridge": bridge[up]}[lldp]
    loc = {"name": ports[up], "ifindex": str(own(up)), "bridge": "port of the maker"}[lldp]
    rows += [(f"{LLDP}.3.7.1.3.{num}", STR, loc), (f"{LLDP}.4.1.1.5.0.{num}.1", HEX, hexa(CORE)), (f"{LLDP}.4.1.1.7.0.{num}.1", STR, "48"),
             (f"{LLDP}.4.1.1.8.0.{num}.1", STR, "Gi1/0/48"), (f"{LLDP}.4.1.1.9.0.{num}.1", STR, "SW-CORE")]
    if cdp:
        rows += [(f"{CDP}.4.{idx[1]}.1", HEX, "0A212223"), (f"{CDP}.6.{idx[1]}.1", STR, "AP-CDP.example.local(FOC1234)"), (f"{CDP}.7.{idx[1]}.1", STR, "GigabitEthernet0"),
                 (f"{CDP}.8.{idx[1]}.1", STR, "cisco AIR-AP2802I")]
    if arp:
        rows += [(f"1.3.6.1.2.1.4.22.1.2.10.192.0.2.50", HEX, hexa(CORE))]
    return {"rows": rows, "contexts": contexts, "ports": len(ports), "first": ports[idx[0]], "second": ports[idx[1]], "uplink": ports[up], "cdp": cdp}


def gi(n, fmt, start=1, count=26):
    return {start + k: fmt.format(k + 1) for k in range(count)}


FAMILIES = {
    "cisco-ios": dict(family("Cisco IOS Software, C2960X Software (C2960X-UNIVERSALK9-M), Version 15.2(4)E7, RELEASE SOFTWARE (fc2)", "1.3.6.1.4.1.9.1.1208",
                             gi(0, "Gi1/0/{}", 10101), virtual=[(1, "Vl1", 53), (10, "Vl10", 53), (14001, "Nu0", 1)], fdb="vlan", cdp=True, arp=True,
                             model="WS-C2960X-24TS-L", vlans={10: [10101, 10126], 20: [10102, 10126]}), label="Cisco · IOS", model="WS-C2960X-24TS-L"),
    "cisco-iosxe": dict(family("Cisco IOS Software [Cupertino], Catalyst L3 Switch Software (CAT9K_IOSXE), Version 17.9.4, RELEASE SOFTWARE (fc5)", "1.3.6.1.4.1.9.1.2494",
                               gi(0, "Gi1/0/{}", 9), virtual=[(1, "Vl1", 53), (8, "Lo0", 24)], fdb="vlan", cdp=True, model="C9300-24T",
                               vlans={10: [9, 34], 20: [10, 34]}), label="Cisco · IOS XE", model="C9300-24T"),
    "cisco-cbs": dict(family("CBS350-24T-4G 24-Port Gigabit Managed Switch", "1.3.6.1.4.1.9.6.1.1000.24.5", gi(0, "gi{}", 49), virtual=[(100000, "vlan 1", 136)],
                             bridge={49 + k: 49 + k for k in range(26)}), label="Cisco", model="CBS350-24T-4G"),
    "aruba-cx": dict(family("Aruba JL668A  FL.10.10.1020", "1.3.6.1.4.1.47196.4.1.1.1.100", gi(0, "1/1/{}"), virtual=[(16777217, "vlan1", 136), (769, "lag1", 161)],
                            lldp="ifindex", model="JL668A"), label="Aruba · AOS-CX", model="JL668A"),
    "aruba-2930": dict(family("Aruba JL322A 2930M-48G-PoE+ Switch, revision WC.16.11.0004, ROM WC.17.02.0007", "1.3.6.1.4.1.11.2.3.7.11.181.20", gi(0, "{}"),
                              virtual=[(50, "DEFAULT_VLAN", 53)], fdb="d"), label="HPE Aruba · AOS-S", model="JL322A 2930M-48G-PoE+"),
    "hp-2530": dict(family("HP J9775A 2530-48G Switch, revision YA.16.11.0003, ROM YA.15.20", "1.3.6.1.4.1.11.2.3.7.11.141", gi(0, "{}"), fdb="d", lldp="bridge"),
                    label="HPE Aruba · AOS-S", model="J9775A 2530-48G"),
    "netgear": dict(family("GS724Tv4 ProSafe 24-port Gigabit Ethernet Smart Switch, 6.3.1.19, B1.0.0.4", "1.3.6.1.4.1.4526.100.4.36", gi(0, "g{}"),
                           virtual=[(60, "Link Aggregate 1", 161)]), label="Netgear", model="GS724Tv4"),
    "tp-link": dict(family("JetStream 24-Port Gigabit L2 Managed Switch with 4 SFP Slots", "1.3.6.1.4.1.11863.5.1", gi(0, "gigabitEthernet 1/0/{}", 49153),
                           bridge={49153 + k: k + 1 for k in range(26)}, lldp="bridge"), label="TP-Link", model=None),
    "mikrotik": dict(family("RouterOS CRS326-24G-2S+", "1.3.6.1.4.1.14988.1", gi(0, "ether{}"), virtual=[(40, "bridge", 209)], fdb="d", arp=True),
                     label="MikroTik · RouterOS", model="CRS326-24G-2S+"),
    "juniper-ex": dict(family("Juniper Networks, Inc. ex3400-24t Ethernet Switch, kernel JUNOS 20.4R3-S4.8, Build date: 2022-07-28", "1.3.6.1.4.1.2636.1.1.1.2.131",
                              {501 + k: f"ge-0/0/{k}" for k in range(26)}, unit=".0", virtual=[(16, "lo0", 24), (17, "vme", 6)], lldp="ifindex"),
                       label="Juniper · Junos", model="ex3400-24t", extra=1),
    "d-link": dict(family("WS6-DGS-1210-28P/F1 6.10.006", "1.3.6.1.4.1.171.10.153.1.1", gi(0, "Slot0/{}"), lldp="bridge"), label="D-Link", model="DGS-1210-28P"),
}


def bitmap(numbers, size, first=1):
    """Port or VLAN list as sent by a switch: one bit per number, the highest first."""
    return "".join(f"{sum(0x80 >> j for j in range(8) if i * 8 + j + first in numbers):02X}" for i in range(size))


# VLANs: port 1 in VLAN 10, port 2 in VLAN 20, the uplink untagged in 1 and tagged in 10 and 20; the switch routes VLAN 10
Q, VTP, TRUNK = "1.3.6.1.2.1.17.7.1.4", "1.3.6.1.4.1.9.9.46.1.3.1.1.4.1", "1.3.6.1.4.1.9.9.46.1.6.1.1"
L3 = [("1.3.6.1.2.1.4.1.0", INT, 1), ("1.3.6.1.2.1.4.20.1.2.192.0.2.1", INT, 10), ("1.3.6.1.2.1.4.20.1.3.192.0.2.1", "64", "255.255.255.0")]
FAMILIES["cisco-ios"]["rows"] += L3 + [(f"{VTP}.{v}", STR, n) for v, n in ((1, "default"), (10, "SERVERS"), (20, "OFFICE"), (1002, "fddi-default"))] + [
    ("1.3.6.1.4.1.9.9.68.1.2.2.1.2.10101", INT, 10), ("1.3.6.1.4.1.9.9.68.1.2.2.1.2.10102", INT, 20), (f"{TRUNK}.14.10126", INT, 1), (f"{TRUNK}.5.10126", INT, 1),
    (f"{TRUNK}.4.10126", HEX, "7F" + "FF" * 127)]
FAMILIES["netgear"]["rows"] += [(f"{Q}.3.1.1.{v}", STR, n) for v, n in ((1, "default"), (10, "SERVERS"), (20, "OFFICE"))] + [
    (f"{Q}.5.1.1.{p}", INT, {1: 10, 2: 20}.get(p, 1)) for p in range(1, 27)] + [
    (f"{Q}.2.1.{col}.0.{v}", HEX, bitmap(inside, 40)) for col, table in ((4, {1: set(range(3, 27)), 10: {1, 26}, 20: {2, 26}}), (5, {1: set(range(3, 27)), 10: {1}, 20: {2}}))
    for v, inside in table.items()]
WITH_VLANS = ("cisco-ios", "netgear")


def walker(asked=None):
    """Stands in for snmp.walk: the community (or the V3 user) names the family, « name@10 » or the context vlan-10 one VLAN."""
    def walk(ip, cred, oid, timeout=60, tool="snmpwalk", octets=False):
        name, ctx = (cred.user, cred.context.removeprefix("vlan-")) if hasattr(cred, "context") else (cred.split("@") + [""])[:2]
        if asked is not None:
            asked.append((name, ctx, oid))
        fam = FAMILIES.get(name)
        rows = fam["contexts"].get(int(ctx), []) if fam and ctx else fam["rows"] if fam else []
        base, out = oid.lstrip("."), {}
        for o, kind, v in rows:
            if o == base or o.startswith(base + "."):
                if kind == HEX:
                    raw = bytes.fromhex(v)
                    printable = all(32 <= b < 127 for b in raw)
                    v = raw.decode() if printable and not octets else " ".join(f"{b:02X}" for b in raw) + " "
                elif octets and kind == STR:
                    v = " ".join(f"{b:02X}" for b in str(v).encode())
                out[o[len(base) + 1:]] = str(v)
        return out
    return walk


def snmprec(rows):
    """The same answers as a data file for snmpsim."""
    key = lambda r: [int(x) for x in r[0].split(".")]
    return "".join(f"{o}|{k}|{v}\n" for o, k, v in sorted(rows, key=key))
