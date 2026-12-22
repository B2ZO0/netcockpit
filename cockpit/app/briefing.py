"""Brief du matin : chaque matin, un message court sur les canaux d'alerte déjà configurés (Telegram, Discord, e-mail) :
ce qui est encore en panne, ce qui est tombé depuis le brief précédent et revenu, les nouveaux équipements, et les disques
et certificats qui arrivent au bout dans les 7 jours.

Le message part par Alertmanager, comme les alertes : le cockpit ne connaît aucun secret de notification.
Lecture seule : il ne lit que Prometheus, Alertmanager et l'état de son propre scan."""
import json
import logging
import re
import threading
import time
from datetime import datetime, timedelta, timezone

import config as C
import sources as SRC

log = logging.getLogger("cockpit.briefing")

ALERTNAME = "BriefDuMatin"       # route à part dans Alertmanager (scripts/render_config.py), jamais affichée comme une alerte
LATE = 2 * 3600                  # cockpit arrêté à l'heure du brief : il part encore jusqu'à 2 h après, jamais l'après-midi
MAX_ITEMS = 6                    # par rubrique, puis « + N autres »
MAX_CHARS = 3500                 # Telegram et Discord : 4096 caractères au plus
SOON_DAYS = 7
FORECAST = None        # forecast.Forecasts, set by main
# Labels qui désignent ce qui est touché : une alerte en cours (Alertmanager) et sa série ALERTS (Prometheus) se reconnaissent par eux
ID_LABELS = ("alertname", "name", "vm", "host", "entity", "datastore", "instance", "node", "job", "mountpoint", "volume", "ifName", "alarm")

OFF = ("", "off", "false", "no", "non", "0", "none")
DAY_NAMES = {n: i + 1 for names in (("mon", "tue", "wed", "thu", "fri", "sat", "sun"), ("lun", "mar", "mer", "jeu", "ven", "sam", "dim"))
             for i, n in enumerate(names)}


# ---------------------------------------------------------------- horaire

class Schedule:
    """Heure du brief et jours de la semaine (1 = lundi … 7 = dimanche), en heure locale (TZ)."""

    def __init__(self, hour, minute, days):
        self.hour, self.minute, self.days = hour, minute, frozenset(days)

    def latest(self, now):
        """Dernier créneau passé ou en cours (datetime locale naïve)."""
        d = now.replace(hour=self.hour, minute=self.minute, second=0, microsecond=0)
        if d > now:
            d -= timedelta(days=1)
        for _ in range(8):
            if d.isoweekday() in self.days:
                return d
            d -= timedelta(days=1)
        return None

    def before(self, slot):
        """Créneau précédent : le brief de lundi couvre depuis celui de vendredi."""
        return self.latest(slot - timedelta(minutes=1))

    def label(self):
        return f"{self.hour:02d}:{self.minute:02d}"


def parse_time(value):
    v = (value or "").strip().lower()
    if v in OFF:
        return None
    m = re.fullmatch(r"([01]?\d|2[0-3])[:h]([0-5]\d)", v)
    if not m:
        raise ValueError(value)
    return int(m.group(1)), int(m.group(2))


def _day(s):
    if s.isdigit() and 1 <= int(s) <= 7:
        return int(s)
    if s[:3] in DAY_NAMES:
        return DAY_NAMES[s[:3]]
    raise ValueError(s)


def parse_days(value):
    """« 1-5 » (défaut), « 1-7 », « 1,3,5 », « lun-ven », « mon-sat »… ; « sam-lun » passe par le dimanche."""
    v = (value or "").strip().lower().replace(" ", "") or "1-5"
    days = set()
    for part in v.split(","):
        a, _, b = part.partition("-")
        a = _day(a)
        b = _day(b) if b else a
        days.update(range(a, b + 1) if a <= b else list(range(a, 8)) + list(range(1, b + 1)))
    return days


def load_schedule(time_value=None, days_value=None):
    t = C.ENV("MORNING_BRIEFING", "08:00") if time_value is None else time_value
    d = C.ENV("MORNING_BRIEFING_DAYS", "1-5") if days_value is None else days_value
    try:
        hm = parse_time(t)
    except ValueError:
        log.warning("MORNING_BRIEFING=%r : heure attendue sous la forme 08:00 (ou off) ; brief du matin désactivé", t)
        return None
    if not hm:
        return None
    try:
        days = parse_days(d)
    except ValueError:
        log.warning("MORNING_BRIEFING_DAYS=%r : jours attendus comme 1-5 (lundi à vendredi) ; lundi à vendredi utilisés", d)
        days = set(range(1, 6))
    return Schedule(hm[0], hm[1], days)


def lang():
    return "en" if (C.ENV("NOTIFY_LANG", "fr") or "").strip().lower().startswith("en") else "fr"


# ---------------------------------------------------------------- textes

T = {
    "fr": {
        "title": "☕ Brief du matin · {date}",
        "ok": "✅ Rien en panne en ce moment.",
        "down": ("🚨 Problème en cours ({n})", "🚨 Problèmes en cours ({n})"),
        "back": ("↩️ Tombé puis revenu depuis {since} ({n})", "↩️ Tombés puis revenus depuis {since} ({n})"),
        "new": ("🆕 Nouvel équipement sur le réseau ({n})", "🆕 Nouveaux équipements sur le réseau ({n})"),
        "disk": ("💾 Disque plein d'ici 7 jours ({n})", "💾 Disques pleins d'ici 7 jours ({n})"),
        "cert": ("🔒 Certificat qui expire d'ici 7 jours ({n})", "🔒 Certificats qui expirent d'ici 7 jours ({n})"),
        "quiet": "Rien d'autre à signaler depuis {since}.",
        "more": ("+ {n} autre", "+ {n} autres"),
        "since": "depuis {t}",
        "times": "{n} fois, {d} en tout",
        "disk_in": ("plein dans moins d'un jour", "plein dans environ {n} jour", "plein dans environ {n} jours"),
        "disk_range": "plein dans {a} à {b} jours",
        "cert_in": ("a expiré", "expire aujourd'hui", "expire dans {n} jour", "expire dans {n} jours"),
        "yesterday": "hier", "today": "aujourd'hui",
        "open": "Le détail : {url}",
        "days": ("lun.", "mar.", "mer.", "jeu.", "ven.", "sam.", "dim."),
        "long_days": ("lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"),
        "months": ("janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre",
                   "novembre", "décembre"),
        "sep": " — ",
    },
    "en": {
        "title": "☕ Morning briefing · {date}",
        "ok": "✅ Nothing down right now.",
        "down": ("🚨 Open problem ({n})", "🚨 Open problems ({n})"),
        "back": ("↩️ Went down and came back since {since} ({n})", "↩️ Went down and came back since {since} ({n})"),
        "new": ("🆕 New device on the network ({n})", "🆕 New devices on the network ({n})"),
        "disk": ("💾 Disk full within 7 days ({n})", "💾 Disks full within 7 days ({n})"),
        "cert": ("🔒 Certificate expiring within 7 days ({n})", "🔒 Certificates expiring within 7 days ({n})"),
        "quiet": "Nothing else to report since {since}.",
        "more": ("+ {n} more", "+ {n} more"),
        "since": "since {t}",
        "times": "{n} times, {d} in all",
        "disk_in": ("full in less than a day", "full in about {n} day", "full in about {n} days"),
        "disk_range": "full in {a} to {b} days",
        "cert_in": ("expired", "expires today", "expires in {n} day", "expires in {n} days"),
        "yesterday": "yesterday", "today": "today",
        "open": "Details: {url}",
        "days": ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"),
        "long_days": ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"),
        "months": ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
                   "November", "December"),
        "sep": " — ",
    },
}

# Ce que dit chaque alerte, dans les deux langues (les résumés des règles sont en français)
PHRASE = {
    "EquipementCritiqueInjoignable": ("injoignable", "unreachable"),
    "EquipementInjoignable": ("injoignable", "unreachable"),
    "InternetCoupe": ("Accès Internet coupé", "Internet access down"),
    "LatenceElevee": ("latence élevée", "high latency"),
    "PertesDePaquets": ("pertes de paquets", "packet loss"),
    "SiteWebEnPanne": ("site web en panne", "website down"),
    "CertificatExpireBientot": ("certificat bientôt expiré", "certificate expiring soon"),
    "DNSEnPanne": ("DNS en panne", "DNS down"),
    "AgentMuet": ("n'envoie plus de données", "agent silent"),
    "DisquePlein": ("disque plein", "disk full"),
    "DisquePleinWindows": ("disque plein", "disk full"),
    "DisqueSeraPleinSous24h": ("disque plein sous 24 h", "disk full within 24 h"),
    "CPUSature": ("processeur saturé", "CPU saturated"),
    "CPUSatureWindows": ("processeur saturé", "CPU saturated"),
    "MemoireSaturee": ("mémoire saturée", "memory saturated"),
    "MemoireSatureeWindows": ("mémoire saturée", "memory saturated"),
    "ServiceSystemdEnEchec": ("service en échec", "failed service"),
    "ComposantSupervisionEnPanne": ("composant de supervision en panne", "monitoring component down"),
    "DecouverteReseauBloquee": ("La découverte réseau ne tourne plus", "Network discovery stopped running"),
    "ESXiDeconnecte": ("hôte déconnecté de vCenter", "host disconnected from vCenter"),
    "AlarmeVCenter": ("alarme vCenter", "vCenter alarm"),
    "VMEteinte": ("VM éteinte", "VM powered off"),
    "VCenterInjoignable": ("vCenter ne répond plus au cockpit", "vCenter no longer answers the cockpit"),
    "DatastorePlein": ("datastore presque plein", "datastore almost full"),
    "DatastoreCritique": ("datastore plein", "datastore full"),
    "ESXiCPUSature": ("processeur de l'hôte saturé", "host CPU saturated"),
    "ESXiMemoireSaturee": ("mémoire de l'hôte saturée", "host memory saturated"),
    "ZabbixInjoignable": ("Zabbix ne répond plus au cockpit", "Zabbix no longer answers the cockpit"),
    "UniFiInjoignable": ("Le contrôleur UniFi ne répond plus au cockpit", "The UniFi controller no longer answers the cockpit"),
    "SauvegardeEnEchec": ("sauvegarde échouée", "backup failed"),
    "SauvegardeEnRetard": ("sauvegarde pas faite", "backup not done"),
    "SauvegardesInjoignables": ("état des sauvegardes plus lu", "backup status no longer read"),
    "PortSwitchSature": ("port saturé", "port saturated"),
    "PortSwitchErreurs": ("erreurs sur le port", "port errors"),
    "EquipementSNMPMuet": ("ne répond plus en SNMP", "no SNMP answer"),
}
NO_SUBJECT = {"InternetCoupe", "DecouverteReseauBloquee", "VCenterInjoignable", "ZabbixInjoignable", "UniFiInjoignable"}


def _plural(forms, n, lg, **kw):
    one = n <= 1 if lg == "fr" else n == 1
    return (forms[0] if one else forms[1]).format(n=n, **kw)


def subject(labels):
    """Ce qui est touché, en quelques mots : « FILESRV01 D: », « web01 · nginx », « SW-CORE 1/1/24 »."""
    an = labels.get("alertname")
    if an in NO_SUBJECT:
        return ""
    if an == "ComposantSupervisionEnPanne":
        return labels.get("job") or ""
    if an == "ServiceSystemdEnEchec":
        return " · ".join(x for x in (labels.get("instance"), labels.get("name")) if x)
    who = next((labels[k] for k in ("name", "vm", "host", "entity", "datastore", "instance", "node") if labels.get(k)), "")
    extra = next((labels[k] for k in ("mountpoint", "volume", "ifName", "alarm") if labels.get(k)), "")
    return f"{who} {extra}".strip()


def describe(labels, lg, summary=None):
    an = labels.get("alertname") or ""
    phrase = PHRASE.get(an)
    if not phrase:   # alerte ajoutée à la main : son résumé, sinon son nom
        return summary or an
    text = phrase[0 if lg == "fr" else 1]
    who = subject(labels)
    return f"{who}{T[lg]['sep']}{text}" if who else text


def when(ts, now, lg):
    """« 02:14 », « hier 23:40 », « ven. 18:02 »."""
    d, n = datetime.fromtimestamp(ts), datetime.fromtimestamp(now)
    hm = d.strftime("%H:%M")
    if d.date() == n.date():
        return hm
    if d.date() == (n - timedelta(days=1)).date():
        return f"{T[lg]['yesterday']} {hm}"
    return f"{T[lg]['days'][d.weekday()]} {hm}"


def duration(seconds):
    m = max(1, int(round(seconds / 60)))
    return f"{m} min" if m < 60 else f"{m // 60} h {m % 60:02d}"


# ---------------------------------------------------------------- données

def _key(labels):
    return tuple((k, labels.get(k) or "") for k in ID_LABELS)


def episodes(points, step):
    """Points (horodatage) d'une série ALERTS -> [(début, fin)] : un trou de plus d'un pas sépare deux épisodes."""
    out = []
    for t in sorted(p[0] for p in points):
        if out and t - out[-1][1] <= step * 1.5:
            out[-1][1] = t
        else:
            out.append([t, t])
    return [(a, b + step) for a, b in out]


def gather(alerts, devices, since, now):
    """alerts : alertes en cours (main.collect_alerts) ; devices : appareils du scan ; since, now : horodatages."""
    down, firing = [], set()
    for a in alerts or []:
        lab = a.get("labels") or {}
        if lab.get("alertname") == ALERTNAME or a.get("severity") not in ("critical", "warning"):
            continue
        down.append({"labels": lab, "severity": a["severity"], "summary": a.get("summary"), "since": a.get("since"),
                     "source": a.get("source")})
        firing.add(_key(lab))
    down.sort(key=lambda x: (x["severity"] != "critical", x["since"] or now))

    step = 60 if now - since <= 3 * 86400 else 300
    back = []
    for s in SRC.prom_range('ALERTS{alertstate="firing", severity=~"critical|warning"}', step=step, start=since, end=now):
        lab = {k: v for k, v in s["labels"].items() if k not in ("__name__", "alertstate")}
        pts = s["points"]
        # encore en cours : déjà dans « en panne », ou volontairement mise en sourdine dans Alertmanager
        if not pts or _key(lab) in firing or pts[-1][0] >= now - 2 * step:
            continue
        eps = episodes(pts, step)
        back.append({"labels": lab, "start": eps[0][0], "end": eps[-1][1], "count": len(eps),
                     "total": sum(b - a for a, b in eps)})
    back.sort(key=lambda x: x["start"])

    new = [{"ip": ip, "name": d.get("hostname") or d.get("netbios"), "vendor": d.get("vendor") or d.get("netbios_vendor"),
            "t": d["new_since"]}
           for ip, d in (devices or {}).items() if d.get("new_since") and since <= d["new_since"] <= now]
    new.sort(key=lambda x: x["t"])

    # disks: the same forecast as « Coming up » (forecast.py), only a date that can be trusted
    disks = [{"labels": {"instance": f["instance"], "volume": f["volume"]}, "days": f["lo"], "hi": f["hi"]}
             for f in (FORECAST.get(wait=True) if FORECAST else []) if f["lo"] <= SOON_DAYS]

    q = f'(probe_ssl_earliest_cert_expiry{{job="blackbox_http"}} - time()) / 86400 < {SOON_DAYS}'
    certs = sorted(({"labels": r["metric"], "days": float(r["value"][1])} for r in SRC.prom(q) or []), key=lambda x: x["days"])
    return {"since": since, "now": now, "down": down, "back": back, "new": new, "disks": disks, "certs": certs}


# ---------------------------------------------------------------- message

def compose(data, lg="fr", url=""):
    """-> (titre, texte) : le texte reste court, chaque rubrique vide est omise."""
    L = T[lg]
    now, since = data["now"], data["since"]
    n = datetime.fromtimestamp(now)
    date = (f"{L['long_days'][n.weekday()]} {n.day} {L['months'][n.month - 1]}" if lg == "fr"
            else f"{L['long_days'][n.weekday()]}, {L['months'][n.month - 1]} {n.day}")
    since_txt = when(since, now, lg)
    blocks = []

    def section(key, items):
        if not items:
            return
        lines = [_plural(L[key], len(items), lg, since=since_txt)]
        lines += items[:MAX_ITEMS]
        if len(items) > MAX_ITEMS:
            lines.append(_plural(L["more"], len(items) - MAX_ITEMS, lg))
        blocks.append("\n".join(lines))

    items = []
    for a in data["down"]:
        dot = "🔴" if a["severity"] == "critical" else "🟠"
        if a.get("source") == "Zabbix":
            text = " · ".join(x for x in (a.get("summary"), (a["labels"] or {}).get("host")) if x)
        else:
            text = describe(a["labels"], lg, a.get("summary"))
        items.append(f"{dot} {text}" + (f" · {L['since'].format(t=when(a['since'], now, lg))}" if a.get("since") else ""))
    if items:
        section("down", items)
    else:
        blocks.append(L["ok"])

    items = []
    for b in data["back"]:
        span = (f"{when(b['start'], now, lg)} → {when(b['end'], now, lg)} ({duration(b['end'] - b['start'])})" if b["count"] == 1
                else L["times"].format(n=b["count"], d=duration(b["total"])))
        items.append(f"• {describe(b['labels'], lg)} · {span}")
    section("back", items)

    section("new", [f"• {d['ip']}" + (f" {d['name']}" if d.get("name") else "") + (f" ({d['vendor']})" if d.get("vendor") else "")
                    for d in data["new"]])

    items = []
    for d in data["disks"]:
        lab, days, hi = d["labels"], int(d["days"]), d.get("hi") or d["days"]
        what = " ".join(x for x in (lab.get("instance"), lab.get("mountpoint") or lab.get("volume")) if x)
        forms = L["disk_in"]
        if days >= 1 and hi - d["days"] >= 1:              # not sure to the day: say so
            txt = L["disk_range"].format(a=days, b=int(round(hi)))
        else:
            txt = forms[0] if days < 1 else (forms[1] if days == 1 else forms[2]).format(n=days)
        items.append(f"• {what} · {txt}")
    section("disk", items)

    items = []
    for c in data["certs"]:
        lab, days = c["labels"], c["days"]
        forms = L["cert_in"]
        txt = forms[0] if days < 0 else forms[1] if days < 1 else (forms[2] if int(days) == 1 else forms[3]).format(n=int(days))
        name = lab.get("name") or lab.get("instance") or "?"
        items.append(f"• {name}" + (f" ({lab['instance']})" if lab.get("name") and lab.get("instance") else "") + f" · {txt}")
    section("cert", items)

    if not any(data[k] for k in ("back", "new", "disks", "certs")):
        blocks.append(L["quiet"].format(since=since_txt))
    if url:
        blocks.append(L["open"].format(url=url))
    body = "\n\n".join(blocks)
    if len(body) > MAX_CHARS:
        body = body[:MAX_CHARS - 1].rsplit("\n", 1)[0] + "\n…"
    return L["title"].format(date=date), body


def alert(title, body, now):
    """L'alerte que reçoit Alertmanager : son propre groupe à chaque envoi, finie au bout de 10 minutes."""
    iso = lambda t: datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")  # noqa: E731
    return {"labels": {"alertname": ALERTNAME, "severity": "briefing", "briefing": str(int(now))},
            "annotations": {"summary": title, "description": body},
            "startsAt": iso(now), "endsAt": iso(now + 600)}


# ---------------------------------------------------------------- envoi

class Briefing:
    """Prépare et envoie le brief. inputs() -> (alertes en cours, appareils du scan)."""

    def __init__(self, inputs, schedule=None, data_dir=None, url=None):
        self.inputs = inputs
        self.schedule = schedule
        self.path = (data_dir or C.DATA_DIR) / "briefing.json"
        self.url = C.ENV("COCKPIT_PUBLIC_URL", "") if url is None else url
        self.lock = threading.Lock()
        try:
            self.state = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.state = {}
        self.last_manual = 0

    def _save(self):
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.state), encoding="utf-8")
            tmp.replace(self.path)
        except OSError as e:
            log.warning("brief du matin : état non enregistré (%s)", e)

    def period(self, now):
        """Depuis le brief précédent : le brief de ce matin, ou celui de maintenant, couvre la même période."""
        if not self.schedule:
            return now - 86400
        slot = self.schedule.latest(datetime.fromtimestamp(now))
        prev = slot and self.schedule.before(slot)
        return prev.timestamp() if prev else now - 86400

    def build(self, now=None, lg=None):
        now = now or time.time()
        alerts, devices = self.inputs()
        data = gather(alerts, devices, self.period(now), now)
        return compose(data, lg or lang(), self.url)

    def send(self, now=None):
        """True si Alertmanager a pris le message."""
        now = now or time.time()
        title, body = self.build(now)
        ok = SRC.alertmanager_post([alert(title, body, now)])
        with self.lock:
            if ok:
                self.state.update(sent=now, error=None)
            else:
                self.state["error"] = "Alertmanager"
            self._save()
        return ok

    def send_now(self):
        """Bouton « Envoyer maintenant » : au plus une fois par minute."""
        now = time.time()
        if now - self.last_manual < 60:
            return None
        self.last_manual = now
        return self.send(now)

    def due(self, now):
        """Créneau à envoyer maintenant, ou None : pas encore l'heure, déjà fait, ou trop tard (plus de 2 h)."""
        if not self.schedule:
            return None
        slot = self.schedule.latest(datetime.fromtimestamp(now))
        if not slot:
            return None
        ts = slot.timestamp()
        if self.state.get("slot") == ts or now - ts > LATE:
            return None
        return ts

    def tick(self, now=None):
        now = now or time.time()
        slot = self.due(now)
        if slot is None:
            return
        if SRC.alertmanager_channels() == []:   # aucun canal : rien ne partirait (None = Alertmanager pas encore joignable)
            log.info("brief du matin : aucun canal de notification configuré, rien envoyé")
            with self.lock:
                self.state["slot"] = slot
                self._save()
            return
        if self.send(now):
            with self.lock:
                self.state["slot"] = slot
                self._save()
            log.info("brief du matin envoyé")
        else:
            log.warning("brief du matin : Alertmanager injoignable, nouvel essai dans une minute")

    def loop(self):
        while True:
            try:
                self.tick()
            except Exception:
                log.exception("brief du matin")
            time.sleep(60)

    def status(self):
        s = self.schedule
        return {"enabled": bool(s), "time": s.label() if s else None, "days": sorted(s.days) if s else [],
                "lang": lang(), "sent": self.state.get("sent"), "error": self.state.get("error")}
