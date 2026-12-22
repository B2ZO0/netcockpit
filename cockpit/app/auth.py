"""Connexion à l'interface : mot de passe unique, session signée (HMAC) dans un cookie.

COCKPIT_PASSWORD           mot de passe (généré par setup.sh)
COCKPIT_AUTH               on (défaut) | off
COCKPIT_SECRET             clé de signature des sessions (générée par setup.sh)
COCKPIT_TRUSTED_NETWORKS   réseaux autorisés sans connexion (écran mural), ex. "192.0.2.50/32,10.0.9.0/24"
COCKPIT_SESSION_HOURS      durée d'une session (défaut 12)
COCKPIT_METRICS_KEY        clé de Prometheus et Grafana (générée par setup.sh) : /metrics et le graphe de Grafana
                           répondent à « Authorization: Bearer <clé> ». Sans clé (installation qui n'a pas relancé
                           setup.sh), ils répondent aux réseaux Docker locaux comme avant.
COCKPIT_METRICS_NETWORKS   réseaux autorisés à lire /metrics sans connexion ni clé, ex. "127.0.0.1/32" pour un
                           Prometheus installé directement sur la machine (une clé est préférable)
COCKPIT_TRUSTED_PROXIES    adresses de ton reverse proxy, ex. "192.0.2.20/32" : la limite d'essais de connexion compte alors chaque
                           personne (X-Forwarded-For) et non le proxy. Vide : l'en-tête est ignoré, n'importe qui peut l'écrire.
COCKPIT_HOSTNAMES          autres noms sous lesquels on ouvre le cockpit sans mot de passe (écran mural, COCKPIT_AUTH=off),
                           ex. "supervision.example.local". Les adresses IP, localhost, le nom de la machine et celui de
                           PUBLIC_HOST (COCKPIT_PUBLIC_URL) sont toujours acceptés (voir known_host). "*" : n'importe quel
                           nom (la démo, données fictives ; déconseillé ailleurs).
"""
import hashlib
import hmac
import ipaddress
import json
import os
import re
import secrets
import socket
import subprocess
import threading
import time
from urllib.parse import urlparse

COOKIE = "nc_session"
# En HTTPS direct (port 8443), un autre nom : les cookies ne distinguent pas les ports, et un navigateur refuse qu'une page HTTP
# remplace un cookie « Secure » du même nom. Sans ça, qui s'est connecté en HTTPS ne pourrait plus le faire sur le port 8088.
COOKIE_TLS = "nc_session_tls"
PASSWORD = os.environ.get("COCKPIT_PASSWORD", "")
ENABLED = os.environ.get("COCKPIT_AUTH", "on").strip().lower() not in ("off", "0", "false", "no")
SECRET = (os.environ.get("COCKPIT_SECRET") or secrets.token_hex(32)).encode()
HOURS = float(os.environ.get("COCKPIT_SESSION_HOURS", "12") or 12)


def _networks(value: str | None) -> list:
    nets = []
    for n in (value or "").replace(";", ",").split(","):
        if n.strip():
            try:
                nets.append(ipaddress.ip_network(n.strip(), strict=False))
            except ValueError:
                pass
    return nets


def host_name(value: str | None) -> str | None:
    """Nom ou adresse d'un en-tête Host (ou d'une URL), sans le port, en minuscules : « Cockpit.LAN:8088 » -> « cockpit.lan »,
    « [::1]:8088 » -> « ::1 ». None s'il n'y en a pas."""
    h = (value or "").strip().lower()
    if "://" in h:
        h = (urlparse(h).netloc or "").rpartition("@")[2]
    if not h:
        return None
    if h.startswith("["):
        return h[1:h.index("]")] if "]" in h else h[1:]
    name, sep, port = h.rpartition(":")
    if sep and port.isdigit() and ":" not in name:
        h = name
    return h.rstrip(".") or None


def _hostnames(*values: str | None) -> set:
    names = set()
    for value in values:
        for n in (value or "").replace(";", ",").split(","):
            h = host_name(n)
            if h:
                names.add(h)
    return names


TRUSTED = _networks(os.environ.get("COCKPIT_TRUSTED_NETWORKS"))
# Noms sous lesquels le cockpit s'ouvre sans session, en plus des adresses IP, de localhost et du nom de la machine.
HOSTNAMES = _hostnames(os.environ.get("COCKPIT_HOSTNAMES"), os.environ.get("COCKPIT_PUBLIC_URL"),
                       os.environ.get("GRAFANA_PUBLIC_URL"))
_own = {"names": None}
PROXIES = _networks(os.environ.get("COCKPIT_TRUSTED_PROXIES"))
METRICS_NETWORKS = _networks(os.environ.get("COCKPIT_METRICS_NETWORKS"))
METRICS_KEY = (os.environ.get("COCKPIT_METRICS_KEY") or "").strip()
DOCKER_IFACES = re.compile(r"^(docker\d*|br-)")
_docker = {"at": 0.0, "nets": []}

# Chemins accessibles sans connexion : page de connexion et ses ressources, santé,
# scripts d'installation des agents (publics de toute façon).
# /metrics n'en fait pas partie : il contient tout l'inventaire (voir metrics_source).
PUBLIC_PREFIXES = ("/login", "/api/login", "/health", "/-/healthy", "/agents/",
                   "/lib/fonts/", "/style.css", "/i18n.js", "/favicon", "/login.js", "/theme.js")

# Chemins lus par des machines (Prometheus, le graphe de Grafana, le rapport de ./setup.sh --report) : ouverts à qui présente la clé COCKPIT_METRICS_KEY et
# à COCKPIT_METRICS_NETWORKS ; aux réseaux Docker locaux seulement s'il n'y a pas de clé. Sans clé, jamais à une requête
# relayée par un reverse proxy (voir allowed).
MACHINE_PATHS = ("/metrics", "/api/nodegraph", "/api/report")

_fails: dict[str, list[float]] = {}
_revoked: dict[str, float] = {}   # sessions fermées par « Se déconnecter » -> leur date d'expiration
_lock = threading.Lock()


def active() -> bool:
    """La connexion est exigée seulement si elle est activée ET qu'un mot de passe existe."""
    return ENABLED and bool(PASSWORD)


def misconfigured() -> bool:
    """Connexion demandée mais aucun mot de passe : on refuse tout plutôt que d'ouvrir."""
    return ENABLED and not PASSWORD


# Clé des sessions, dérivée du mot de passe par scrypt (fonction lente, faite pour les mots de passe), une seule fois au
# démarrage : changer COCKPIT_PASSWORD ferme toutes les sessions ouvertes avec l'ancien.
_KEY = hashlib.scrypt(PASSWORD.encode(), salt=SECRET, n=2 ** 14, r=8, p=1, dklen=32)


def _sign(expiry: int, nonce: str | None = None) -> str:
    """Jeton de session : échéance, nombre aléatoire propre à cette connexion, signature des deux.
    Sans le nombre aléatoire (ancien format), deux connexions dans la même seconde recevaient le même
    jeton : se déconnecter d'un côté déconnectait aussi l'autre. L'ancien format reste accepté jusqu'à son échéance."""
    body = f"{expiry}" if nonce is None else f"{expiry}.{nonce}"
    mac = hmac.new(_KEY, body.encode(), hashlib.sha256).hexdigest()
    return f"{body}.{mac}"


def new_session() -> tuple[str, int]:
    expiry = int(time.time() + HOURS * 3600)
    return _sign(expiry, secrets.token_hex(8)), int(HOURS * 3600)


def valid(token: str | None) -> bool:
    if not token or not token.isascii() or "." not in token or len(token) > 200:
        return False
    parts = token.split(".")
    exp = parts[0]
    if len(parts) not in (2, 3) or not re.fullmatch(r"[0-9]{1,12}", exp) or int(exp) < time.time():
        return False
    nonce = parts[1] if len(parts) == 3 else None
    if nonce is not None and not re.fullmatch(r"[0-9a-f]{16}", nonce):
        return False
    with _lock:
        if token in _revoked:
            return False
    return hmac.compare_digest(_sign(int(exp), nonce), token)


def revoke(token: str | None) -> None:
    """Déconnexion : ce cookie ne vaut plus rien, même copié ailleurs (jusqu'au redémarrage du cockpit)."""
    if not valid(token):
        return
    now = time.time()
    with _lock:
        for t, exp in list(_revoked.items()):
            if exp < now:
                del _revoked[t]
        _revoked[token] = float(token.partition(".")[0])


def cookie_value(cookie_header: str | None) -> str | None:
    found = {}
    for part in (cookie_header or "").split(";"):
        k, _, v = part.strip().partition("=")
        found.setdefault(k, v)
    both = [v for v in (found.get(COOKIE_TLS), found.get(COOKIE)) if v]
    # derrière un reverse proxy en HTTPS, le navigateur envoie aussi le cookie du port 8443, peut-être périmé : il ne doit pas
    # cacher une session valable, sinon la page de connexion revient sans fin
    return next((v for v in both if valid(v)), both[0] if both else None)


def trusted(ip: str) -> bool:
    try:
        a = ipaddress.ip_address(ip)
    except ValueError:
        return False
    return any(a in n for n in TRUSTED)


def client_ip(peer: str, forwarded_for: list[str] | None) -> str:
    """Adresse de la personne, pour la limite d'essais de connexion. Derrière un proxy déclaré (COCKPIT_TRUSTED_PROXIES), c'est la
    dernière adresse de X-Forwarded-For qui n'est pas un proxy : celle que notre proxy a vue lui-même. Ce qui est plus à gauche
    vient du client et peut être inventé, donc ne compte jamais."""
    def ours(ip):
        try:
            a = ipaddress.ip_address(ip)
        except ValueError:
            return False
        return any(a in n for n in PROXIES)
    if not PROXIES or not ours(peer):
        return peer
    last = peer
    for part in reversed(",".join(forwarded_for or []).split(",")[-20:]):
        ip = part.strip().strip('"').removeprefix("[").split("]")[0]
        if ip.count(":") == 1:
            ip = ip.split(":")[0]                 # « 192.0.2.7:51234 »
        try:
            last = str(ipaddress.ip_address(ip))
        except ValueError:
            return last
        if not ours(last):
            return last
    return last


def is_public(path: str) -> bool:
    return path.startswith(PUBLIC_PREFIXES)


def _parse_docker_networks(ip_addr_json: str) -> list:
    """Réseaux des interfaces Docker de la machine, d'après la sortie de `ip -j -4 addr`."""
    nets = []
    try:
        for iface in json.loads(ip_addr_json or "[]"):
            if not DOCKER_IFACES.match(iface.get("ifname", "")):
                continue
            for a in iface.get("addr_info", []):
                nets.append(ipaddress.ip_interface(f"{a['local']}/{a['prefixlen']}").network)
    except (ValueError, KeyError, TypeError):
        pass
    return nets


def docker_networks() -> list:
    """Réseaux Docker locaux, relus au plus une fois par minute (ils peuvent apparaître après le démarrage)."""
    now = time.time()
    with _lock:
        if now - _docker["at"] < 60:
            return _docker["nets"]
        _docker["at"] = now
    try:
        out = subprocess.run(["ip", "-j", "-4", "addr"], capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.TimeoutExpired):
        out = ""
    nets = _parse_docker_networks(out)
    with _lock:
        _docker["nets"] = nets
    return nets


def metrics_key_ok(authorization: str | None) -> bool:
    """« Authorization: Bearer <COCKPIT_METRICS_KEY> », comparé en temps constant. Pas de clé configurée : jamais."""
    if not METRICS_KEY or not authorization:
        return False
    scheme, _, value = authorization.strip().partition(" ")
    if scheme.lower() != "bearer":
        return False
    return hmac.compare_digest(value.strip().encode(errors="replace"), METRICS_KEY.encode())


def metrics_source(ip: str) -> bool:
    """Qui peut lire /metrics sans connexion ni clé : les réseaux de COCKPIT_METRICS_NETWORKS, et les conteneurs Docker
    locaux seulement tant qu'aucune clé n'est configurée (avec une clé, Prometheus et Grafana la présentent : un autre
    conteneur de la machine ne lit plus l'inventaire). Pas 127.0.0.1 : un reverse proxy installé sur la machine arrive
    de là."""
    try:
        a = ipaddress.ip_address(ip)
    except ValueError:
        return False
    if any(a in n for n in METRICS_NETWORKS):
        return True
    if METRICS_KEY:
        return False
    return any(a in n for n in docker_networks())


def own_names() -> set:
    """Nom court et nom complet de cette machine (le conteneur du cockpit partage le réseau et le nom de l'hôte), lus une
    seule fois."""
    if _own["names"] is None:
        names = set()
        for read in (socket.gethostname, socket.getfqdn):
            try:
                h = host_name(read())
            except OSError:
                h = None
            if h:
                names.add(h)
        _own["names"] = names
    return _own["names"]


def known_host(host_header: str | None) -> bool:
    """Le navigateur appelle-t-il le cockpit par l'un de ses noms ? Une adresse IP, localhost, le nom de la machine, celui
    de PUBLIC_HOST ou un nom de COCKPIT_HOSTNAMES.
    Contre le « DNS rebinding » : une page web piégée fait pointer son propre nom vers l'adresse du cockpit, puis le lit
    depuis le navigateur d'un poste du réseau. Son nom à elle arrive dans l'en-tête Host, et aucun cookie de session ne
    l'accompagne : seul ce qui s'ouvre sans session (réseau de confiance, COCKPIT_AUTH=off) a besoin de ce contrôle.
    Pas d'en-tête Host (vieux client HTTP/1.0) : ce n'est pas un navigateur, rien à vérifier."""
    h = host_name(host_header)
    if h is None:
        return True
    try:
        ipaddress.ip_address(h)
        return True
    except ValueError:
        pass
    return "*" in HOSTNAMES or h == "localhost" or h.endswith(".localhost") or h in HOSTNAMES or h in own_names()


def allowed(path: str, ip: str, cookie_header: str | None, forwarded: bool = False,
            authorization: str | None = None, write: bool = False, host: str | None = None) -> bool:
    """forwarded : la requête porte un en-tête de reverse proxy (X-Forwarded-For…). Prometheus et Grafana n'en
    envoient pas ; une personne passée par un proxy doit se connecter comme les autres.
    authorization : en-tête Authorization ; la clé de Prometheus et Grafana n'ouvre que /metrics et le graphe, d'où
    qu'elle vienne (elle prouve qui demande, contrairement à une adresse).
    write : la requête agit (POST : relancer le scan, analyse IA qui coûte un appel payant). Un réseau de confiance sert
    à regarder (l'écran mural) : agir demande une session, comme voir le jeton des agents.
    host : en-tête Host. Sans session, le cockpit ne s'ouvre que sous l'un de ses noms (voir known_host).
    Un réseau de confiance vaut pour l'adresse de la machine qui se connecte (l'écran mural) : derrière un reverse proxy,
    cette adresse est celle du proxy, partagée par tous ceux qui passent par lui, donc elle ne dispense de rien."""
    if not write and path in MACHINE_PATHS and (metrics_key_ok(authorization) or (not forwarded and metrics_source(ip))):
        return True
    if misconfigured():
        return is_public(path) and path not in ("/api/login",)
    if is_public(path):
        return True
    if not active():
        return known_host(host)
    if not write and trusted(ip) and not forwarded and known_host(host):
        return True
    return valid(cookie_value(cookie_header))


FAILS_MAX = 4096   # adresses suivies au plus : au-delà, les plus anciennes sont oubliées


def _prune_fails(now: float) -> None:
    """Oublie les adresses sans essai raté depuis 5 minutes, puis, s'il en reste trop (essais venus d'un très grand
    nombre d'adresses), les plus anciennes : la table ne grossit pas sans fin. Appelée sous _lock."""
    for k in [k for k, v in _fails.items() if not v or now - v[-1] >= 300]:
        del _fails[k]
    if len(_fails) > FAILS_MAX:
        for k in sorted(_fails, key=lambda k: _fails[k][-1])[:len(_fails) - FAILS_MAX]:
            del _fails[k]


def check_password(ip: str, password: str) -> tuple[bool, int]:
    """Renvoie (ok, secondes d'attente). 5 essais ratés en 5 minutes : 5 minutes de blocage."""
    now = time.time()
    with _lock:
        if len(_fails) > FAILS_MAX:
            _prune_fails(now)
        recent = [t for t in _fails.get(ip, []) if now - t < 300]
        if len(recent) >= 5:
            _fails[ip] = recent
            return False, int(300 - (now - recent[0]))
        ok = bool(PASSWORD) and hmac.compare_digest(password.encode(), PASSWORD.encode())
        if ok:
            _fails.pop(ip, None)
        else:
            recent.append(now)
            _fails[ip] = recent
        return ok, 0
