"""Cockpit en HTTPS (port 8443 par défaut, COCKPIT_HTTPS_PORT), à côté du port 8088 : le mot de passe, la session et les
commandes d'installation des agents ne passent plus en clair sur le réseau.

Le certificat est créé au premier démarrage, signé par lui-même, et gardé dans data/tls : le navigateur avertit une fois.
Port déjà pris sur la machine (un contrôleur UniFi écoute aussi sur 8443) : un message dans le journal, et le reste continue."""
import ipaddress
import logging
import os
import re
import ssl
import subprocess
import threading
import time
from http.server import ThreadingHTTPServer

log = logging.getLogger("cockpit.tls")

DAYS = 825                 # au-delà, certains navigateurs refusent un certificat même accepté à la main
RENEW = 30 * 86400
HANDSHAKE = 15


def port(value):
    v = (value or "").strip().lower()
    if v in ("", "0", "off", "no", "false", "non"):
        return None
    return int(v) if v.isdigit() and 0 < int(v) < 65536 else None


def alt_names(names):
    """subjectAltName : adresses IP et noms, rien d'autre (ils viennent du nom de la machine et de PUBLIC_HOST)."""
    out = []
    for n in names:
        try:
            out.append(f"IP:{ipaddress.ip_address(str(n))}")
        except ValueError:
            if re.fullmatch(r"[A-Za-z0-9]([A-Za-z0-9.-]{0,251}[A-Za-z0-9])?", str(n)):
                out.append(f"DNS:{n}")
    return ",".join(dict.fromkeys(out)) or "DNS:localhost"


def expiry(cert):
    """Date de fin du certificat (secondes), 0 s'il est illisible."""
    try:
        out = subprocess.run(["openssl", "x509", "-in", str(cert), "-noout", "-enddate"], capture_output=True, text=True, timeout=20).stdout
        return ssl.cert_time_to_seconds(out.strip().split("=", 1)[1])
    except (OSError, subprocess.SubprocessError, IndexError, ValueError):
        return 0


def ensure(folder, names, now=None):
    """(certificat, clé) prêts à servir, créés ou renouvelés si besoin. None si openssl n'y arrive pas."""
    cert, key = folder / "cockpit.crt", folder / "cockpit.key"
    if cert.exists() and key.exists() and expiry(cert) - (now or time.time()) > RENEW:
        return cert, key
    try:
        folder.mkdir(parents=True, exist_ok=True)
        folder.chmod(0o700)
        new_c, new_k = folder / "new.crt", folder / "new.key"
        for f in (new_c, new_k):
            f.unlink(missing_ok=True)
        os.close(os.open(new_k, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600))       # la clé n'est jamais lisible par d'autres
        subprocess.run(["openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1", "-nodes",
                        "-days", str(DAYS), "-subj", "/CN=NetCockpit", "-addext", f"subjectAltName={alt_names(names)}",
                        "-addext", "extendedKeyUsage=serverAuth", "-keyout", str(new_k), "-out", str(new_c)],
                       check=True, capture_output=True, timeout=60)
        new_k.replace(key)
        new_c.replace(cert)
        log.info("certificat HTTPS créé (%d jours) : %s", DAYS, alt_names(names))
        return cert, key
    except (OSError, subprocess.SubprocessError) as e:
        log.warning("certificat HTTPS impossible à créer : %s", e)
        return None


class Server(ThreadingHTTPServer):
    """La négociation TLS se fait dans le fil de chaque visiteur : un client muet n'empêche pas les autres d'entrer."""
    tls = True

    def __init__(self, address, handler, context):
        self.context = context
        super().__init__(address, handler)

    def finish_request(self, request, client_address):
        request.settimeout(HANDSHAKE)
        try:
            conn = self.context.wrap_socket(request, server_side=True)
        except (ssl.SSLError, OSError):       # navigateur qui refuse le certificat, HTTP sur le port HTTPS, client parti
            return
        try:
            super().finish_request(conn, client_address)
        finally:
            self.shutdown_request(conn)

    def handle_error(self, request, client_address):
        log.debug("connexion HTTPS interrompue : %s", client_address, exc_info=True)


def start(wanted, handler, folder, names):
    """Sert le cockpit en HTTPS. Rend le port, ou None si ce n'est pas possible (le port 8088 continue sans lui)."""
    if not wanted:
        return None
    files = ensure(folder, names)
    if not files:
        return None
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    try:
        ctx.load_cert_chain(*files)
        srv = Server(("0.0.0.0", wanted), handler, ctx)  # nosec B104 - the cockpit is meant to be opened from the network
    except (OSError, ssl.SSLError) as e:
        log.warning("HTTPS indisponible sur le port %d (%s) : le cockpit reste sur son port HTTP. Autre port : COCKPIT_HTTPS_PORT dans .env", wanted, e)
        return None

    def renew():
        while True:
            time.sleep(86400)
            files = ensure(folder, names)
            if files:
                try:
                    ctx.load_cert_chain(*files)
                except (OSError, ssl.SSLError) as e:
                    log.warning("certificat HTTPS illisible : %s", e)
    threading.Thread(target=srv.serve_forever, daemon=True, name="https").start()
    threading.Thread(target=renew, daemon=True, name="https-cert").start()
    log.info("HTTPS sur le port %d", wanted)
    return wanted
