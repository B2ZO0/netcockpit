"""Connecteur UniFi Network (lecture seule) : switchs, bornes Wi-Fi, ports (lien, vitesse, PoE, débit), ce qui est branché
où, et l'arborescence des uplinks. Lu dans le contrôleur, avec un compte local qui a seulement le droit de regarder :
marche sans SNMP et sans passerelle UniFi.

Le cockpit n'envoie que des lectures (GET) ; la seule écriture est la connexion elle-même. La réponse du contrôleur contient
aussi des clés (x_authkey, x_vwirekey…) : seuls les champs utiles sont gardés, jamais la réponse entière."""
import ipaddress
import logging
import re
import time
from urllib.parse import urlparse

import requests

log = logging.getLogger("cockpit.unifi")
PORTS = (8443, 443, 11443)     # application UniFi Network seule, passerelle ou CloudKey (UniFi OS), UniFi OS Server
RETRY_LOGIN = 600              # après un refus, 10 min avant de réessayer : le contrôleur bloque les comptes qui insistent
MAX_PORTS, MAX_CLIENTS = 128, 20000
KINDS = {"usw": "switch", "uap": "ap", "ubb": "ap", "ugw": "gateway", "udm": "gateway", "uxg": "gateway", "ucg": "gateway"}
CLASSIC = re.compile(rb"<base\s+href=[\"']/manage/", re.I)      # page d'accueil de l'application seule


def _text(v, size=80):
    return re.sub(r"[\x00-\x1f\x7f]+", " ", v).strip()[:size] if isinstance(v, str) else ""


def _num(v, default=None):
    if isinstance(v, bool):
        return default
    try:
        f = float(v)
    except (TypeError, ValueError):
        return default
    return f if f == f and abs(f) < 1e15 else default


def _mac(v):
    v = str(v or "").strip().lower().replace("-", ":")
    return v if re.fullmatch(r"(?:[0-9a-f]{2}:){5}[0-9a-f]{2}", v) else None


def _ip(v):
    try:
        return str(ipaddress.IPv4Address(str(v or "").split("/")[0]))
    except ValueError:
        return None


def _port_no(v):
    n = _num(v)
    return int(n) if n is not None and 0 < n < 1000 else None


def _rows(v):
    return [x for x in v if isinstance(x, dict)] if isinstance(v, list) else []


def port_name(n):
    return f"Port {n}"


def read_port(p):
    """Un port : le nom donné dans UniFi devient sa description ; « Port 3 », le nom d'origine, n'en est pas une."""
    n = _port_no(p.get("port_idx"))
    if n is None:
        return None
    label, up = _text(p.get("name")), p.get("up") is True
    rate = lambda k: round((_num(p.get(k), 0) or 0) * 8) if _num(p.get(k)) is not None else None      # octets/s -> bit/s
    watts = _num(p.get("poe_power")) if p.get("port_poe") is True else None
    return {"n": n, "alias": "" if re.fullmatch(r"(?:SFP\+? ?|Port ?)\d+", label, re.I) else label, "up": up, "off": p.get("enable") is False,
            "speed_mbps": int(_num(p.get("speed"), 0)) if up else 0, "poe": p.get("port_poe") is True,
            "poe_w": round(watts, 1) if watts else None, "uplink": p.get("is_uplink") is True,
            "in_bps": rate("rx_bytes-r"), "out_bps": rate("tx_bytes-r")}


def read_device(d):
    """Un équipement UniFi adopté, réduit à ce que le cockpit montre."""
    mac = _mac(d.get("mac"))
    if not mac or d.get("adopted") is False:
        return None
    up = d.get("uplink") if isinstance(d.get("uplink"), dict) else {}
    last = d.get("last_uplink") if isinstance(d.get("last_uplink"), dict) else {}
    up = up if _mac(up.get("uplink_mac")) else last              # hors ligne : le dernier endroit connu
    state = _num(d.get("state"))
    ports = [p for p in map(read_port, _rows(d.get("port_table"))[:MAX_PORTS]) if p]
    nets = [_ip(n.get("ip") or n.get("ip_subnet")) for n in _rows(d.get("network_table"))]
    return {"mac": mac, "ip": _ip(d.get("ip")), "lan_ips": [i for i in nets if i], "name": _text(d.get("name")) or None,
            "model": _text(d.get("model"), 30), "version": _text(d.get("version"), 30), "kind": KINDS.get(str(d.get("type"))[:8], "other"),
            "up": None if state is None else state != 0, "clients": int(_num(d.get("num_sta"), 0)), "ports": ports,
            "uplink": {"mac": _mac(up.get("uplink_mac")), "port": _port_no(up.get("uplink_remote_port")), "wireless": up.get("type") == "wireless"}}


def read_client(c):
    mac = _mac(c.get("mac"))
    if not mac:
        return None
    wired = c.get("is_wired") is True
    return {"mac": mac, "ip": _ip(c.get("ip")), "name": _text(c.get("name")) or _text(c.get("hostname")) or None, "wired": wired,
            "on": _mac(c.get("sw_mac") if wired else c.get("ap_mac")), "port": _port_no(c.get("sw_port")) if wired else None}


class Refused(RuntimeError):
    """Compte refusé par le contrôleur : inutile d'insister."""


class Unifi:
    def __init__(self, url, user, password, site="", verify_tls=False, timeout=15):
        u = urlparse(url if "://" in url else f"https://{url}")
        port = f":{u.port}" if u.port else ""
        host = f"[{u.hostname}]" if ":" in (u.hostname or "") else u.hostname
        self.bases = [f"{u.scheme}://{host}{port}"] if port or u.scheme == "http" else [f"https://{host}:{p}" for p in PORTS]
        self.user, self.password, self.site = user, password, site.strip().lower()
        self.timeout = timeout
        self.http = requests.Session()
        self.http.verify = verify_tls
        self.base, self.prefix, self.logged = None, "", False
        self.refused_at = 0
        self.state = {"up": False, "error": "pas encore interrogé", "devices": [], "clients": [], "sites": [], "updated": 0}
        if not verify_tls:
            try:
                import urllib3
                urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
            except Exception:  # pragma: no cover
                pass

    # ------------------------------------------------------------ connexion

    def _find(self):
        """Où est le contrôleur, et lequel : application seule (/api) ou UniFi OS (/proxy/network/api)."""
        if (urlparse(self.bases[0]).hostname or "").endswith("ui.com"):
            raise RuntimeError("unifi.ui.com est le site d'Ubiquiti : mets l'adresse du contrôleur sur ton réseau dans UNIFI_URL")
        tls_error = other = None
        for base in self.bases:
            try:
                r = self.http.get(base + "/", timeout=(4, self.timeout), allow_redirects=False)
            except requests.exceptions.SSLError as e:
                tls_error = e
                continue
            except requests.RequestException:
                continue
            classic = (r.is_redirect and "/manage" in r.headers.get("Location", "")) or CLASSIC.search(r.content[:65536])
            # port deviné : sans la marque d'UniFi, le mot de passe ne part pas vers un site qui n'a rien à voir
            if r.status_code == 200 and not classic and len(self.bases) > 1 and b"unifi" not in r.content[:65536].lower():
                other = base
                continue
            if classic or r.status_code == 200:
                self.base, self.prefix = base, "" if classic else "/proxy/network"
                return
        if tls_error:
            raise RuntimeError("certificat du contrôleur UniFi refusé : UNIFI_VERIFY_TLS=false, ou un certificat reconnu")
        if other:
            raise RuntimeError("pas de contrôleur UniFi reconnu à cette adresse : mets aussi le port dans UNIFI_URL (https://adresse:port)")
        raise RuntimeError("le contrôleur UniFi ne répond pas : vérifie UNIFI_URL (adresse et port)")

    def _login(self):
        if time.time() - self.refused_at < RETRY_LOGIN:
            raise Refused(self.state["error"])
        if not self.base:
            self._find()
        self.http.cookies.clear()
        path = "/api/auth/login" if self.prefix else "/api/login"
        r = self.http.post(self.base + path, json={"username": self.user, "password": self.password}, timeout=self.timeout, allow_redirects=False)
        body = r.text[:2000]
        why = None
        if r.status_code == 499 or "2fa" in body.lower() or "Ubic2fa" in body:
            why = "ce compte demande un deuxième facteur : crée un compte local (accès local seulement) pour le cockpit"
        elif r.status_code == 429:
            why = "trop d'essais de connexion, le contrôleur fait attendre : nouvel essai dans 10 minutes"
        elif r.status_code in (400, 401, 403):
            why = "compte UniFi refusé : vérifie UNIFI_USER et UNIFI_PASSWORD (compte local du contrôleur)"
        if why:
            self.refused_at = time.time()
            raise Refused(why)
        if r.status_code != 200:
            self.base = None                                     # peut-être pas lui : on le cherchera de nouveau
            raise RuntimeError(f"connexion au contrôleur UniFi impossible (HTTP {r.status_code})")
        self.logged = True

    def _get(self, path):
        for attempt in (1, 2):
            if not self.logged:
                self._login()
            r = self.http.get(f"{self.base}{self.prefix}/api{path}", timeout=self.timeout, allow_redirects=False)
            if r.status_code == 401 and attempt == 1:            # session expirée
                self.logged = False
                continue
            break
        if r.status_code in (401, 403):
            self.logged = False
            raise RuntimeError(f"droits insuffisants ({r.status_code}) : donne au compte l'accès en lecture à UniFi Network")
        if r.status_code != 200:
            raise RuntimeError(f"réponse inattendue du contrôleur UniFi (HTTP {r.status_code})")
        try:
            return _rows(r.json().get("data"))
        except (ValueError, AttributeError):
            raise RuntimeError("réponse inattendue du contrôleur UniFi (pas du JSON)") from None

    # ------------------------------------------------------------ collecte (2 min)

    def poll(self):
        try:
            sites = [(s["name"], _text(s.get("desc")) or s["name"]) for s in self._get("/self/sites")
                     if isinstance(s.get("name"), str) and re.fullmatch(r"[\w-]{1,64}", s["name"])]
            if self.site:
                sites = [s for s in sites if self.site in (s[0].lower(), s[1].lower())]
                if not sites:
                    raise RuntimeError("aucun site UniFi de ce nom : vérifie UNIFI_SITE (vide = tous les sites)")
            devices, clients = [], []
            for name, _ in sites:
                devices += [d for d in map(read_device, self._get(f"/s/{name}/stat/device")) if d]
                clients += [c for c in map(read_client, self._get(f"/s/{name}/stat/sta")[:MAX_CLIENTS]) if c]
            self.state = {"up": True, "error": None, "devices": devices, "clients": clients, "sites": [d for _, d in sites], "updated": time.time()}
            log.info("UniFi : %d équipements, %d clients, %d site(s)", len(devices), len(clients), len(sites))
        except Exception as e:
            # un message de requests contient l'adresse, jamais le mot de passe ; il reste court à l'écran
            text = str(e) if isinstance(e, RuntimeError) else "le contrôleur UniFi ne répond plus"
            if not isinstance(e, Refused) and isinstance(e, requests.RequestException):
                self.base = self.base if len(self.bases) == 1 else None
            log.warning("UniFi : %s (%s)", text, type(e).__name__)
            # les switchs restent sur la carte, avec leur dernier état connu, pendant une heure
            keep = time.time() - self.state["updated"] < 3600
            self.state = dict(self.state, up=False, error=text, **({} if keep else {"devices": [], "clients": []}))

    def rates(self):
        """{(adresse du switch, port): {"in": bit/s, "out": bit/s}}, comme le trafic lu en SNMP."""
        if not self.state["up"]:
            return {}
        return {(d["ip"], port_name(p["n"])): {"in": p["in_bps"], "out": p["out_bps"] or 0}
                for d in self.state["devices"] if d["ip"] for p in d["ports"] if p["in_bps"] is not None}
