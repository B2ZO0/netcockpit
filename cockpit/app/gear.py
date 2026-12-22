"""Onduleurs, NAS et imprimantes lus en SNMP, chacun décrit dans un petit fichier (profiles/*.yml, voir profiles/README.md).

Lecture seule. Seulement les adresses que tu as mises dans snmp.devices : la communauté ne part pas ailleurs."""
import logging
import re
import time
from pathlib import Path

import yaml

import snmp as S

log = logging.getLogger("cockpit.gear")

KINDS = ("ups", "nas", "printer")
LEVELS = ("ok", "info", "warn", "bad")
LABELS = ("power", "battery_state", "battery", "runtime", "load", "temperature", "replace", "system", "fan", "pages", "volumes", "disks", "supplies")
UNITS = ("", "%", "°C", "min", "s", "V", "W")
WORDS = ("none", "bypass", "battery", "boost", "trim", "low", "depleted", "fault", "replace", "repairing", "syncing", "checking", "degraded", "crashed")
LIMITS = ("warn_above", "bad_above", "warn_below", "bad_below")
OID = re.compile(r"\.1(?:\.\d+){4,40}")
RECHECK = 86400                    # un équipement qui n'est d'aucun profil est réessayé une fois par jour
KEEP = 3600


def _states(v):
    out = {}
    for k, x in (v or {}).items():
        level, word = (x[0], x[1]) if isinstance(x, list) and len(x) == 2 else (x, "")
        if level not in LEVELS or (word and word not in WORDS):
            raise ValueError(f"état {k} : {x}")
        out[int(k)] = (level, word)
    return out


def check(d):
    """Un profil lu dans un fichier : vérifié, ou ValueError qui dit quoi."""
    if not isinstance(d, dict) or not d.get("name") or d.get("kind") not in KINDS:
        raise ValueError("name et kind (ups, nas, printer) sont obligatoires")

    def oid(v, what):
        if not isinstance(v, str) or not OID.fullmatch(v):
            raise ValueError(f"{what} : OID attendu, comme .1.3.6.1.2.1.33.1.2.1.0")
        return v
    limits = lambda x: {k: float(x[k]) for k in LIMITS if x.get(k) is not None}
    out = {"name": str(d["name"])[:40], "kind": d["kind"], "test": oid(d.get("test"), "test"), "values": [], "tables": []}
    for v in d.get("values") or []:
        if v.get("key") not in LABELS or v.get("unit", "") not in UNITS:
            raise ValueError(f"valeur {v.get('key')} : clé ou unité inconnue")
        out["values"].append({"key": v["key"], "oid": oid(v.get("oid"), v["key"]), "unit": v.get("unit", ""), "scale": float(v.get("scale", 1)),
                              "ticks": v.get("ticks") is True, "states": _states(v.get("states")), **limits(v)})
    for t in d.get("tables") or []:
        if t.get("key") not in LABELS:
            raise ValueError(f"table {t.get('key')} : clé inconnue")
        cols = {k: oid(t[k], k) for k in ("name", "state", "free", "used", "left", "total", "temperature") if t.get(k)}
        if "name" not in cols:
            raise ValueError(f"table {t['key']} : name manque")
        out["tables"].append({"key": t["key"], "cols": cols, "states": _states(t.get("states")), **limits(t)})
    return out


def load(folder=Path(__file__).resolve().parent / "profiles"):
    out = []
    for f in sorted(Path(folder).glob("*.yml")):
        try:
            out.append(check(yaml.safe_load(f.read_text(encoding="utf-8"))))
        except (OSError, ValueError, TypeError, KeyError, AttributeError, yaml.YAMLError) as e:
            log.error("profil %s ignoré : %s", f.name, e)
    return out


def number(v):
    """« 97 », « 97 % », « normal(1) » -> nombre, sinon None."""
    s = str(v if v is not None else "").strip().strip('"')
    m = re.fullmatch(r"[A-Za-z][\w -]*\((-?\d+)\)", s) or re.match(r"(-?\d+(?:\.\d+)?)(?:\s*[%A-Za-z°].*)?$", s)
    return float(m[1]) if m else None


def ticks(v):
    """Durée SNMP -> minutes. snmpwalk -Oq l'écrit « 0:1:23:45.00 » (jours:heures:minutes:secondes)."""
    m = re.fullmatch(r"(?:(\d+):)?(\d+):(\d+):(\d+)(?:\.\d+)?", str(v or "").strip())
    if m:
        d, h, mn, s = (int(x or 0) for x in m.groups())
        return round(d * 1440 + h * 60 + mn + s / 60, 1)
    m = re.search(r"\((\d+)\)", str(v or "")) or re.fullmatch(r"\s*(\d+)\s*", str(v or ""))
    return round(int(m[1]) / 6000, 1) if m else None


def level(v, rule):
    if v is None:
        return "ok"
    for name, bad in (("bad", True), ("warn", False)):
        if (f"{name}_above" in rule and v >= rule[f"{name}_above"]) or (f"{name}_below" in rule and v < rule[f"{name}_below"]):
            return name
    return "ok"


def label(v):
    """snmpwalk écrit en octets un texte qui a des accents : « 4E 6F 69 72 » -> « Noir »."""
    s = str(v or "").strip()
    return S._text(s) if re.fullmatch(r"(?:[0-9A-Fa-f]{2}\s+){3,}[0-9A-Fa-f]{0,2}", s + " ") else s


def clean(v, size=60):
    return re.sub(r"[\x00-\x1f\x7f]+", " ", str(v or "")).strip(' "')[:size]


def read(ip, cred, profile):
    """{"kind", "brand", "values": [...], "rows": {clé: [...]}, "problems": [...]}, ou None si ce n'est pas ce genre d'équipement."""
    if S.get(ip, cred, profile["test"]) is None:
        return None
    values, tables, problems = [], {}, []

    def judge(key, lv, word="", name="", value=None, unit=""):
        if lv in ("warn", "bad"):
            problems.append({"key": key, "level": lv, "word": word, "name": name, "value": value, "unit": unit})
    for v in profile["values"]:
        raw = S.get(ip, cred, v["oid"])
        n = ticks(raw) if v["ticks"] else number(raw)
        if n is None:
            continue
        if v["states"]:
            lv, word = v["states"].get(int(n), ("info", ""))
            values.append({"key": v["key"], "level": lv, "word": word})
            judge(v["key"], lv, word)
        else:
            n = round(n * v["scale"], 1)
            if v["unit"] in ("%", "min", "s") and n < 0:
                continue
            n, lv = int(n) if n == int(n) else n, level(n, v)
            values.append({"key": v["key"], "level": lv, "value": n, "unit": v["unit"]})
            judge(v["key"], lv, value=n, unit=v["unit"])
    for t in profile["tables"]:
        cols = {k: S.walk(ip, cred, o) for k, o in t["cols"].items()}
        out = []
        for idx in sorted(cols["name"], key=lambda k: [int(x) for x in k.split(".") if x.isdigit()])[:64]:
            get = lambda k: number(cols.get(k, {}).get(idx))
            name, total = clean(label(cols["name"][idx])), get("total")
            row = {"name": name or idx, "level": "ok", "word": ""}
            st = get("state")
            if st is not None:
                row["level"], row["word"] = t["states"].get(int(st), ("info", ""))
            used, free, left = get("used"), get("free"), get("left")
            pct = None
            if total and total > 0:
                if left is not None and left >= 0:
                    pct = left / total * 100
                elif used is not None or free is not None:
                    pct = (used if used is not None else total - free) / total * 100
            if pct is not None:
                row.update(pct=round(max(0, min(100, pct)), 1), left=left is not None)
                if left is None and total > 1e6:
                    row["total"] = total
                lv = level(row["pct"], t)
                if LEVELS.index(lv) > LEVELS.index(row["level"]):
                    row.update(level=lv, word="")
            temp = get("temperature")
            if temp is not None and 0 < temp < 150:
                row["temperature"] = temp
            out.append(row)
            judge(t["key"], row["level"], row["word"], row["name"], row.get("pct"), "%" if "pct" in row else "")
        if out:
            tables[t["key"]] = out
    worst = max((LEVELS.index(p["level"]) for p in problems), default=0)
    return {"ip": ip, "kind": profile["kind"], "brand": profile["name"], "values": values, "tables": tables, "problems": problems, "level": LEVELS[worst]}


class Gear:
    def __init__(self, accounts, addresses, profiles=None):
        """accounts() : comptes SNMP à essayer ; addresses() : les adresses déclarées dans la configuration."""
        self.accounts, self.addresses = accounts, addresses
        self.profiles = load() if profiles is None else profiles
        self.state = {"devices": [], "updated": 0}
        self.kind = {}                      # ip -> (profil ou None, compte, date)

    def _one(self, ip, now):
        prof, cred, at = self.kind.get(ip, (None, None, -RECHECK))
        if prof:
            d = read(ip, cred, prof)
            if d:
                return d
        elif now - at < RECHECK:
            return None
        for cred in self.accounts():
            if S.get(ip, cred, S.OID["sysObjectID"]) is None:
                continue                    # muet avec ce compte
            for p in self.profiles:
                d = read(ip, cred, p)
                if d:
                    self.kind[ip] = (p, cred, now)
                    return d
            self.kind[ip] = (None, None, now)           # il répond, mais c'est autre chose (un switch) : revu demain
            return None
        return None                         # muet pour l'instant : réessayé au prochain tour

    def poll(self, now=None):
        now = now or time.time()
        old = {d["ip"]: d for d in self.state["devices"]}
        out = []
        for ip in self.addresses():
            try:
                d = self._one(ip, now)
            except Exception:
                log.exception("lecture de %s", ip)
                d = None
            if d:
                out.append(dict(d, seen=now, stale=False))
            elif ip in old and now - old[ip]["seen"] < KEEP:
                out.append(dict(old[ip], stale=True))    # ne répond plus : dernier état connu, une heure
        self.state = {"devices": out, "updated": now}

    def ours(self, ip):
        """Cette adresse est un onduleur, un NAS ou une imprimante : pas un switch."""
        return bool(self.kind.get(ip, (None,))[0])
