"""Installation légère (INSTALL_MODE=light) : le cockpit surveille lui-même qui répond.

Dans l'installation complète, Prometheus et Blackbox sondent chaque équipement et gardent l'historique. Sans eux, le scan
seul ne verrait une panne qu'au bout d'une demi-heure. Une fois par minute, ce module demande donc à nmap quels équipements
connus répondent (ping, et quelques ports pour ceux qui ignorent le ping). Le modèle reçoit les mêmes réponses que de
Prometheus : états de la carte, latence, coupure Internet, et les alertes « ne répond plus ».

Lecture seule, et seulement vers les adresses déjà connues du scan ou de la configuration."""
import json
import logging
import threading
import time
from pathlib import Path

import scanner

log = logging.getLogger("cockpit.probes")

INTERVAL = 60                  # une sonde par minute
STALE = 600                    # réponses plus vieilles (cockpit arrêté, nmap en échec) : on ne s'y fie plus, le scan reprend la main
SAVE_EVERY = 600               # écriture au plus toutes les 10 min : une carte SD n'aime pas être réécrite chaque minute
DAY = 86400
FAILS_CRITICAL = 2             # équipement critique ou Internet : muet à 2 sondes de suite
FAILS_WARNING = 3              # les autres équipements suivis : 3 sondes de suite
SERIES = 1440                  # latence vers Internet : 24 h, un point par minute
UPSTREAM = ("firewall", "router", "gateway")


class Probes:
    """targets() : [{ip, node, name, role, critical, alert}], Internet compris (role « internet »)."""

    def __init__(self, path, targets, reach=None):
        self.path = Path(path)
        self.targets = targets
        self.reach = reach or (lambda ips, ping_only=False: scanner.reachable(ips, ping_only))
        self.lock = threading.Lock()
        self.hosts = {}        # ip -> {"ok": dernière réponse, "fails": échecs de suite, "since": premier échec, "ms": latence}
        self.known = []        # cibles de la dernière sonde
        self.series = []       # [[t, ms], ...] vers Internet
        self.at = 0
        self.saved = 0
        self._load()

    # ------------------------------------------------------------ état gardé sur disque

    def _load(self):
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            num = (int, float)
            for ip, h in raw["hosts"].items():
                if isinstance(h.get("ok"), num) and isinstance(h.get("fails"), int) and isinstance(h.get("since"), num):
                    self.hosts[ip] = {"ok": h["ok"], "fails": h["fails"], "since": h["since"], "ms": None}
            self.series = [[t, ms] for t, ms in raw["series"] if isinstance(t, num) and isinstance(ms, num)][-SERIES:]
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            pass               # premier démarrage, ou fichier abîmé : on repart de zéro

    def _save(self):
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps({"hosts": self.hosts, "series": self.series}), encoding="utf-8")
            tmp.replace(self.path)
        except OSError as e:
            log.warning("état des sondes non enregistré : %s", e)

    # ------------------------------------------------------------ une sonde

    def round(self, now=None):
        """Interroge toutes les cibles une fois. False si rien n'a pu être demandé : l'état précédent reste."""
        targets = self.targets()
        lan = [t["ip"] for t in targets if t["role"] != "internet"]
        wan = [t["ip"] for t in targets if t["role"] == "internet"]
        # Internet : ping seulement, un pare-feu peut répondre à la place d'un port distant
        answers = {}
        for ips, ping_only in ((lan, False), (wan, True)):
            if not ips:
                continue
            got = self.reach(ips, ping_only)
            if got is None:    # nmap n'a pas tourné jusqu'au bout : surtout ne pas déclarer tout le monde en panne
                log.warning("sonde impossible cette fois-ci : états précédents gardés")
                return False
            answers.update(got)
        now = now or time.time()
        with self.lock:
            for t in targets:
                h = self.hosts.setdefault(t["ip"], {"ok": 0, "fails": 0, "since": 0, "ms": None})
                if t["ip"] in answers:
                    h.update(ok=now, fails=0, since=0, ms=answers[t["ip"]])
                else:
                    h.update(fails=h["fails"] + 1, since=h["since"] or now, ms=None)
            self.known = targets
            here = {t["ip"] for t in targets}
            for ip in [ip for ip, h in self.hosts.items() if ip not in here and now - max(h["ok"], h["since"]) > DAY]:
                del self.hosts[ip]
            ms = [answers[ip] for ip in wan if answers.get(ip) is not None]
            if ms:
                self.series = (self.series + [[int(now), round(sum(ms) / len(ms), 1)]])[-SERIES:]
            self.at = now
            if now - self.saved >= SAVE_EVERY:
                self.saved = now
                self._save()
        return True

    def loop(self):
        while True:
            t0 = time.time()
            try:
                self.round()
            except Exception:
                log.exception("sonde")
            time.sleep(max(5, INTERVAL - (time.time() - t0)))

    # ------------------------------------------------------------ ce que lit le modèle

    def _fresh(self, now):
        return now - self.at < STALE

    def _wan(self, ip, now):
        """Une cible Internet qui n'a jamais répondu ne dit rien : le ping sortant est peut-être bloqué, ce n'est pas une coupure."""
        h = self.hosts[ip]
        return self._state(h, now) if h["ok"] else None

    @staticmethod
    def _state(h, now):
        """1 répond, 0 ne répond pas, None on ne sait pas encore. Un seul échec ne compte pas : un ping se perd."""
        if not h["fails"]:
            return 1
        if h["fails"] < FAILS_CRITICAL:
            return 1 if now - h["ok"] < STALE else None
        return 0

    def live(self, now=None):
        """Mêmes clés que les réponses de Prometheus dans collect_live() : icmp, rtt (secondes), ever_up, internet."""
        now = now or time.time()
        out = {"icmp": {}, "rtt": {}, "ever_up": {}, "internet": None}
        with self.lock:
            if not self._fresh(now):
                return out
            wan = []
            for t in self.known:
                h = self.hosts[t["ip"]]
                st = self._state(h, now)
                if t["role"] == "internet":
                    wan.append(self._wan(t["ip"], now))
                    st = wan[-1]
                if st is None:
                    continue
                out["icmp"][t["ip"]] = st
                out["ever_up"][t["ip"]] = 1 if now - h["ok"] < DAY else 0
                if h["ms"] is not None:
                    out["rtt"][t["ip"]] = h["ms"] / 1000
            if 1 in wan:
                out["internet"] = 1
            elif 0 in wan and all(s in (0, None) for s in wan):
                out["internet"] = 0
        return out

    def internet_series(self, now=None):
        now = now or time.time()
        with self.lock:
            return [p for p in self.series if now - p[0] < DAY]

    def internet_targets(self, now=None):
        """{ip: (état, latence en ms)} pour l'écran Services."""
        now = now or time.time()
        with self.lock:
            return {t["ip"]: (self._wan(t["ip"], now), self.hosts[t["ip"]]["ms"])
                    for t in self.known if t["role"] == "internet"} if self._fresh(now) else {}

    def alerts(self, now=None):
        """Alertes « ne répond plus », mêmes noms et mêmes gravités que les règles de Prometheus (prometheus/rules/reseau.yml).
        Un équipement qui n'a jamais répondu n'est pas en panne. Pare-feu muet : lui seul, pas tout ce qui est derrière."""
        now = now or time.time()
        with self.lock:
            if not self._fresh(now):
                return []
            rows = [(t, dict(self.hosts[t["ip"]])) for t in self.known]
        wan = [h for t, h in rows if t["role"] == "internet"]
        out = []
        if wan and all(h["fails"] >= FAILS_CRITICAL for h in wan) and any(h["ok"] for h in wan):
            out.append(_alert("InternetCoupe", "critical", "internet", None, max(h["since"] for h in wan)))
        lan = [(t, h) for t, h in rows if t["role"] != "internet" and h["ok"]]
        crit = [(t, h) for t, h in lan if t["critical"] and h["fails"] >= FAILS_CRITICAL]
        out += [_alert("EquipementCritiqueInjoignable", "critical", t["node"], t["name"], h["since"]) for t, h in crit]
        if not any(t["role"] in UPSTREAM for t, _ in crit):
            out += [_alert("EquipementInjoignable", "warning", t["node"], t["name"], h["since"]) for t, h in lan
                    if t["alert"] and not t["critical"] and h["fails"] >= FAILS_WARNING and now - h["ok"] < DAY]
        return out


def _alert(kind, severity, node, name, since):
    # « say » : l'interface écrit la phrase dans sa langue ; summary sert à l'analyse IA
    say = "internet" if kind == "InternetCoupe" else "noAnswer"
    summary = "Accès Internet coupé" if say == "internet" else f"{name} ne répond plus"
    return {"id": f"nc:{kind}:{node}", "source": "NetCockpit", "name": kind, "severity": severity, "summary": summary,
            "say": {"k": say, "name": name}, "description": None, "since": since, "keys": [node], "labels": {"node": node}}
