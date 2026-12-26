"""Historique du réseau : ce qui a changé, et depuis quand. Nouvel équipement, adresse ou prise changée, panne et retour,
VM éteinte, équipement plus vu depuis une semaine. Gardé dans data/history.json, sur cette machine seulement.

Un équipement est suivi par sa VM ou sa carte réseau (MAC), sinon par son adresse. Un changement n'est noté que s'il dure :
un ping perdu ou un scan incomplet ne raconte pas une histoire qui n'a pas eu lieu."""
import json
import logging
import threading
import time
from pathlib import Path

log = logging.getLogger("cockpit.history")

KEEP = 180 * 86400            # événements gardés
MAX_EVENTS = 5000
FORGET = 40 * 86400           # un équipement plus vu depuis ce temps n'est plus suivi
MAX_KNOWN = 20000
GONE = 7 * 86400
HOLD = {"down": 120, "port": 300, "ip": 300, "off": 120, "on": 60}      # secondes avant de croire à un changement
LEARN = 2 * 3600              # au début, tout est nouveau : rien n'est noté comme « nouveau »
FLOOD = 25                    # une source ajoutée d'un coup (Proxmox, nouveau réseau) : un seul événement
SKIP = ("subnet", "site", "internet", "isp", "group")
KINDS = ("new", "down", "up", "port", "ip", "off", "on", "gone", "back", "many")


def _private_mac(mac):
    """Adresse MAC inventée par un téléphone, différente à chaque réseau : pas un nouvel équipement."""
    try:
        return bool(int(str(mac)[:2], 16) & 2)
    except ValueError:
        return False


def snapshot(n, nodes):
    """Ce qu'on suit d'un équipement."""
    vm = n.get("vm") or {}
    sw = nodes.get(n.get("parent") or "") if n.get("link_kind") == "switch" and n.get("link") else None
    st = n.get("status")
    return {"id": n["id"], "name": n.get("name"), "ip": n.get("ip"), "mac": (n.get("mac") or "").lower() or None, "vm": vm.get("moid"),
            "role": n.get("role"), "site": n.get("site"),
            "port": [sw["id"], sw.get("name"), n["link"]] if sw else None,
            "state": "down" if st == "down" else "up" if st in ("up", "warning", "critical") else "off" if st == "off" else None}


class History:
    def __init__(self, path):
        self.path = Path(path)
        self.lock = threading.Lock()
        self.known, self.events, self.since, self.n = {}, [], None, 0
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            self.known = {str(k): v for k, v in raw["known"].items() if isinstance(v, dict) and isinstance(v.get("seen"), (int, float))}
            self.events = [e for e in raw["events"] if isinstance(e, dict) and isinstance(e.get("t"), (int, float)) and e.get("kind") in KINDS]
            self.since, self.n = float(raw["since"]), int(raw.get("n") or 0)
        except FileNotFoundError:
            pass
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            log.warning("historique illisible : il repart de zéro")
            self.known, self.events, self.since, self.n = {}, [], None, 0

    def _save(self):
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps({"since": self.since, "n": self.n, "known": self.known, "events": self.events}, ensure_ascii=False), encoding="utf-8")
            tmp.replace(self.path)
        except OSError as e:
            log.warning("historique non enregistré : %s", e)

    def _event(self, t, kind, e, **kw):
        self.events.append(dict({"t": int(t), "kind": kind, "key": e["key"], "node": e["id"], "name": e.get("name"), "ip": e.get("ip"),
                                 "role": e.get("role"), "site": e.get("site")}, **kw))

    def _held(self, e, field, value, now, hold):
        """La valeur est différente : date où elle a commencé à l'être, une fois qu'elle a tenu assez longtemps."""
        w = e.setdefault("wait", {})
        if field not in w or w[field][0] != value:
            w[field] = [value, now]
            return now if hold <= 0 else None
        if now - w[field][1] < hold:
            return None
        return w.pop(field)[1]

    def observe(self, nodes, now=None):
        """nodes : {id: nœud} du modèle, après l'état en direct. Appelé chaque minute. Rend le nombre d'événements ajoutés."""
        now = now or time.time()
        snaps = [snapshot(n, nodes) for n in nodes.values() if n.get("role") not in SKIP]
        if not snaps:
            return 0
        with self.lock:
            before, changed = len(self.events), False
            first = self.since is None
            if first:
                self.since, changed = now, True
            by_vm = {e["vm"]: e for e in self.known.values() if e.get("vm")}
            by_mac = {e["mac"]: e for e in self.known.values() if e.get("mac")}
            by_ip = {}
            for e in sorted(self.known.values(), key=lambda e: e["seen"]):
                if e.get("ip"):
                    by_ip[e["ip"]] = e
            by_name = {(e["name"], e.get("site")): e for e in self.known.values() if e.get("name") and not e.get("ip") and not e.get("mac")}
            fresh, taken = [], set()
            for s in sorted(snaps, key=lambda s: (not s["vm"], not s["mac"])):      # les identités sûres d'abord
                e = by_vm.get(s["vm"]) if s["vm"] else None
                e = e or (by_mac.get(s["mac"]) if s["mac"] else None)
                if not e and s["ip"]:
                    c = by_ip.get(s["ip"])
                    e = c if c and not (c.get("mac") and s["mac"]) and not (c.get("vm") and s["vm"]) else None
                if not e and not s["ip"] and not s["mac"]:
                    e = by_name.get((s["name"], s["site"]))
                if e and e["key"] in taken:
                    continue                                     # deux adresses pour la même carte : la première seulement
                if not e:
                    if len(self.known) >= MAX_KNOWN:
                        continue
                    self.n += 1
                    e = self.known[str(self.n)] = dict(s, key=str(self.n), first=now, seen=now, alive=s["state"] in ("up", "off"))
                    taken.add(e["key"])
                    changed = True
                    # vu par le voisinage seulement, ou téléphone à adresse MAC tournante : suivi, sans l'annoncer
                    if s["state"] == "up" and not (s["mac"] and _private_mac(s["mac"]) and not s["vm"]):
                        fresh.append(e)
                    continue
                taken.add(e["key"])
                changed |= self._compare(e, s, now)
            if fresh and now - self.since >= LEARN and not first:
                if len(fresh) > FLOOD:
                    self.events.append({"t": int(now), "kind": "many", "count": len(fresh), "site": fresh[0].get("site") if len({e.get("site") for e in fresh}) == 1 else None})
                else:
                    for e in fresh:
                        self._event(now, "new", e)
            for e in self.known.values():
                if e.get("alive") and not e.get("gone") and now - e["seen"] > GONE:
                    e["gone"] = True
                    self._event(now, "gone", e, last=int(e["seen"]))
            old = [k for k, e in self.known.items() if now - e["seen"] > FORGET]
            for k in old:
                del self.known[k]
            added = len(self.events) - before
            if added or old:
                self.events = [e for e in sorted(self.events, key=lambda e: e["t"]) if now - e["t"] < KEEP][-MAX_EVENTS:]
            if changed or added or old or now - getattr(self, "saved", 0) > 900:
                self.saved = now
                self._save()
            return added

    def _compare(self, e, s, now):
        wait, alive = e.setdefault("wait", {}), s["state"] in ("up", "off")
        changed = any(s[k] and s[k] != e.get(k) for k in ("id", "name", "role", "site", "mac", "vm"))
        for k in ("id", "name", "role", "site", "mac", "vm"):
            if s[k]:
                e[k] = s[k]
        if alive:
            if e.pop("gone", None):
                self._event(now, "back", e, last=int(e["seen"]))
            e["seen"], e["alive"] = now, True
        # état : panne et retour, VM éteinte et rallumée
        st, was = s["state"], e.get("state")
        if st and st != was:
            kind = {"down": "down", "off": "off"}.get(st) or ("on" if was == "off" else "up")
            t = self._held(e, "state", st, now, 0 if kind == "up" else HOLD[kind])
            if t is not None:
                if was is None or (kind == "up" and was != "down"):
                    pass                                         # premier état connu : rien à raconter
                elif kind == "up":
                    self._event(t, "up", e, lasted=int(max(0, t - (e.get("state_at") or t))))
                else:
                    self._event(t, kind, e)
                e.update(state=st, state_at=t)
                wait.pop("state", None)
                changed = True
        elif st:
            wait.pop("state", None)
        # prise et adresse : seulement quand la nouvelle est connue et que l'appareil répond
        for field, kind in (("port", "port"), ("ip", "ip")):
            new, old = s[field], e.get(field)
            same = new == old or (field == "port" and new and old and [new[0], new[2]] == [old[0], old[2]])
            if not new or same or st != "up":
                if same or not new:
                    wait.pop(field, None)
                continue
            if old is None:
                e[field] = new
                changed = True
                continue
            t = self._held(e, field, new, now, HOLD[kind])
            if t is not None:
                e[field] = new
                self._event(t, kind, e, **({"was": old[1:], "now": new[1:]} if field == "port" else {"was": old, "now": new}))
                changed = True
        return changed

    # ------------------------------------------------------------ lecture

    def view(self, site=None, days=30, limit=500, now=None):
        now = now or time.time()
        with self.lock:
            # par date : une panne est datée de son début, donc notée après des événements plus récents qu'elle
            rows = [{k: v for k, v in e.items() if k != "key"} for e in sorted(reversed(self.events), key=lambda e: -e["t"])
                    if now - e["t"] < days * 86400 and (not site or e.get("site") == site)]
            return {"events": rows[:limit], "total": len(rows), "since": self.since, "learning": self.since is None or now - self.since < LEARN}

    def of(self, node, limit=30):
        """Frise d'un équipement : ses événements, et depuis quand il est connu."""
        with self.lock:
            e = next((e for e in self.known.values() if e["id"] == node), None)
            if not e:
                return None
            rows = [{k: v for k, v in x.items() if k not in ("key", "node", "name", "role", "site")} for x in sorted(reversed(self.events), key=lambda x: -x["t"]) if x.get("key") == e["key"]]
            return {"events": rows[:limit], "first": e.get("first"), "watched": self.since, "state": e.get("state"), "state_at": e.get("state_at")}
