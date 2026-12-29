"""Clients Prometheus, Alertmanager et Loki (lecture seule)."""
import functools
import logging
import re
import time

import requests

import config as C

log = logging.getLogger("cockpit.sources")
_http = requests.Session()
_http.trust_env = False   # services locaux : pas de proxy


def full_only(absent):
    """Installation légère : ces services ne sont pas installés. On répond « pas de données » sans rien interroger
    (un autre logiciel de la machine pourrait écouter sur ces ports)."""
    def wrap(fn):
        @functools.wraps(fn)
        def call(*args, **kw):
            return absent() if C.LIGHT else fn(*args, **kw)
        return call
    return wrap


def _none():
    return None


def label_value(value):
    """Valeur placée entre guillemets dans une requête PromQL ou LogQL. Les noms d'agents et les adresses viennent du
    réseau : un guillemet ou une barre oblique inverse reste un caractère de la valeur, jamais un morceau de la requête."""
    return str(value).replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n").replace("\r", "\\r")


@full_only(_none)
def prom(q):
    try:
        r = _http.get(f"{C.PROM_URL}/api/v1/query", params={"query": q}, timeout=8)
        r.raise_for_status()
        return r.json()["data"]["result"]
    except Exception as e:
        log.debug("Prometheus (%s) : %s", q[:70], e)
        return None


def prom_map(q, key="instance", strip_port=False):
    out = {}
    for r in prom(q) or []:
        k = r["metric"].get(key, "")
        if strip_port and k.count(":") == 1:
            k = k.split(":")[0]
        try:
            out[k] = float(r["value"][1])
        except (ValueError, IndexError, KeyError):
            pass
    return out


@full_only(list)
def prom_range(q, hours=24, step=None, start=None, end=None):
    end = end or time.time()
    start = start or end - hours * 3600
    step = step or max(60, int((end - start) / 120))
    try:
        r = _http.get(f"{C.PROM_URL}/api/v1/query_range",
                      params={"query": q, "start": start, "end": end, "step": step}, timeout=10)
        r.raise_for_status()
        res = r.json()["data"]["result"]
    except Exception as e:
        log.debug("Prometheus range (%s) : %s", q[:70], e)
        return []
    out = []
    for s in res:
        out.append({"labels": s["metric"], "points": [[int(float(t)), float(v)] for t, v in s["values"]]})
    return out


@full_only(_none)
def alertmanager_alerts(own=()):
    """Alertes actives non silencieuses/inhibées, avec annotations et date de début.
    own : silences posés par « Masquer » ; leurs alertes reviennent quand même, pour la liste « Masquées » du cockpit."""
    try:
        r = _http.get(f"{C.ALERTMANAGER_URL}/api/v2/alerts",
                      params={"active": "true", "silenced": "true" if own else "false", "inhibited": "false"}, timeout=8)
        r.raise_for_status()
        return [a for a in r.json() if set((a.get("status") or {}).get("silencedBy") or []) <= set(own)]
    except Exception as e:
        log.debug("Alertmanager : %s", e)
        return None


@full_only(bool)
def alertmanager_post(alerts):
    """Remet des alertes à Alertmanager (le brief du matin), qui les envoie sur les canaux configurés. True si acceptées."""
    try:
        r = _http.post(f"{C.ALERTMANAGER_URL}/api/v2/alerts", json=alerts, timeout=8)
        r.raise_for_status()
        return True
    except Exception as e:
        log.warning("Alertmanager (envoi) : %s", e)
        return False


FOREVER = 10 * 365 * 86400      # Alertmanager veut une date de fin


@full_only(_none)
def silence(labels, until, by):
    """Fait taire une alerte précise (toutes ses étiquettes, gravité comprise : si elle s'aggrave, ce n'est plus la même et
    la notification part). Rend l'identifiant du silence, ou None. Seul Alertmanager est touché, rien sur le réseau."""
    now = time.time()
    iso = lambda t: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))
    body = {"matchers": [{"name": k, "value": str(v), "isRegex": False, "isEqual": True} for k, v in sorted(labels.items()) if v not in (None, "")],
            "startsAt": iso(now), "endsAt": iso(until or now + FOREVER), "createdBy": by or "NetCockpit", "comment": "NetCockpit"}
    if not any(m["name"] == "alertname" for m in body["matchers"]):
        return None            # jamais un silence trop large
    try:
        r = _http.post(f"{C.ALERTMANAGER_URL}/api/v2/silences", json=body, timeout=8)
        r.raise_for_status()
        sid = r.json().get("silenceID")
        return sid if isinstance(sid, str) and re.fullmatch(r"[A-Za-z0-9-]{8,64}", sid) else None
    except Exception as e:
        log.warning("Alertmanager (silence) : %s", e)
        return None


@full_only(bool)
def unsilence(sid):
    if not re.fullmatch(r"[A-Za-z0-9-]{8,64}", str(sid or "")):
        return False
    try:
        r = _http.delete(f"{C.ALERTMANAGER_URL}/api/v2/silence/{sid}", timeout=8)
        return r.status_code in (200, 404)
    except Exception as e:
        log.warning("Alertmanager (fin de silence) : %s", e)
        return False


_channels = {"t": 0, "v": None}


@full_only(_none)
def alertmanager_channels():
    """Canaux de notification configurés dans Alertmanager (telegram, discord, email), mis en cache 60 s."""
    if time.time() - _channels["t"] < 60:
        return _channels["v"]
    out = None
    try:
        r = _http.get(f"{C.ALERTMANAGER_URL}/api/v2/status", timeout=6)
        r.raise_for_status()
        raw = ((r.json().get("config") or {}).get("original") or "")
        out = [name for key, name in (("telegram_configs", "telegram"), ("discord_configs", "discord"),
                                      ("email_configs", "email"), ("webhook_configs", "webhook")) if key in raw]
    except Exception as e:
        log.debug("Alertmanager status : %s", e)
    _channels.update(t=time.time(), v=out)
    return out


@full_only(list)
def loki_logs(selector, hours=6, limit=40):
    end = time.time_ns()
    start = end - hours * 3600 * 10 ** 9
    try:
        r = _http.get(f"{C.LOKI_URL}/loki/api/v1/query_range",
                      params={"query": selector, "start": start, "end": end, "limit": limit, "direction": "backward"},
                      timeout=10)
        r.raise_for_status()
        lines = []
        for stream in r.json()["data"]["result"]:
            lab = stream.get("stream", {})
            for ts, line in stream.get("values", []):
                lines.append({"ts": int(ts) / 1e9, "line": line[:500], "level": lab.get("level"),
                              "unit": lab.get("unit") or lab.get("source") or lab.get("app")})
        lines.sort(key=lambda x: x["ts"], reverse=True)
        return lines[:limit]
    except Exception as e:
        log.debug("Loki (%s) : %s", selector, e)
        return []


@full_only(_none)
def loki_count(expr):
    try:
        r = _http.get(f"{C.LOKI_URL}/loki/api/v1/query", params={"query": expr}, timeout=10)
        r.raise_for_status()
        res = r.json()["data"]["result"]
        return sum(float(x["value"][1]) for x in res) if res else 0
    except Exception:
        return None


# Expressions Linux + Windows communes (par instance)
CPU = ('(100 - avg by (instance) (rate(node_cpu_seconds_total{mode="idle"}[5m])) * 100)'
       ' or (100 - avg by (instance) (rate(windows_cpu_time_total{mode="idle"}[5m])) * 100)')
MEM = ('max by (instance) ((1 - node_memory_MemAvailable_bytes / node_memory_MemTotal_bytes) * 100)'
       ' or max by (instance) ((1 - max by (instance) (windows_memory_physical_free_bytes or windows_os_physical_memory_free_bytes)'
       ' / max by (instance) (windows_memory_physical_total_bytes or windows_cs_physical_memory_bytes)) * 100)')
DISK = ('max by (instance) ((1 - node_filesystem_avail_bytes{fstype!~"tmpfs|overlay|squashfs|ramfs|nsfs|fuse.*"}'
        ' / node_filesystem_size_bytes{fstype!~"tmpfs|overlay|squashfs|ramfs|nsfs|fuse.*"}) * 100)'
        ' or max by (instance) ((1 - windows_logical_disk_free_bytes{volume!~"HarddiskVolume.*"}'
        ' / windows_logical_disk_size_bytes{volume!~"HarddiskVolume.*"}) * 100)')
# Disques suivis par « Ça va arriver » (forecast.py) : vrais volumes, sans les systèmes de fichiers en mémoire ni /boot, /run, /snap
FS_LIN = 'fstype!~"tmpfs|overlay|squashfs|ramfs|nsfs|fuse.*", mountpoint!~"/boot.*|/run.*|/snap.*"'
FS_WIN = 'volume!~"HarddiskVolume.*"'
UPTIME = 'max by (instance) (time() - (node_boot_time_seconds or windows_system_boot_time_timestamp_seconds))'
# Débit réseau des serveurs avec agent, en bits par seconde (cartes physiques : sans loopback, Docker, ponts ni tunnels)
NET_IN = ('(sum by (instance) (rate(node_network_receive_bytes_total{device!~"lo|docker.*|veth.*|br-.*|virbr.*|cni.*|flannel.*"}[5m])) * 8)'
          ' or (sum by (instance) (rate(windows_net_bytes_received_total{nic!~".*(isatap|Loopback|Teredo|6to4).*"}[5m])) * 8)')
NET_OUT = ('(sum by (instance) (rate(node_network_transmit_bytes_total{device!~"lo|docker.*|veth.*|br-.*|virbr.*|cni.*|flannel.*"}[5m])) * 8)'
           ' or (sum by (instance) (rate(windows_net_bytes_sent_total{nic!~".*(isatap|Loopback|Teredo|6to4).*"}[5m])) * 8)')
