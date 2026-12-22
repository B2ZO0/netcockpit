"""Sauvegardes, en lecture seule : la dernière exécution de chaque job Veeam Backup & Replication, de chaque sauvegarde Proxmox VE
(vzdump) et de chaque groupe de Proxmox Backup Server. Réussie, avec des avertissements, échouée, en retard ; et les VM
Proxmox qui ne sont dans aucun job.

Rien n'est lancé, arrêté ni modifié : des lectures (GET), et l'ouverture de session de Veeam."""
import logging
import re
import time
from datetime import datetime, timezone
from urllib.parse import quote, urlparse

import requests

log = logging.getLogger("cockpit.backups")

RETRY_LOGIN = 900                 # identifiants refusés : 15 min avant de réessayer, pour ne pas bloquer le compte
LATE_NEXT = 3 * 3600              # Veeam : l'heure prévue est passée depuis 3 h et rien n'a tourné
OLD = 35 * 86400                  # une sauvegarde lancée à la main il y a plus d'un mois ne dit plus rien
RESULTS = ("failed", "late", "warning", "running", "ok", "none", "off")
LEVEL = {"failed": 2, "late": 1, "warning": 1}


def text(v, size=120):
    return re.sub(r"[\x00-\x1f\x7f]+", " ", v).strip()[:size] if isinstance(v, str) else ""


def num(v):
    if isinstance(v, bool):
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if f == f and 0 <= f < 1e18 else None


def when(v):
    """« 2026-12-21T22:00:05.12+01:00 » -> secondes. Sans fuseau : UTC. L'an 1 (« jamais » chez Veeam) -> None."""
    if not isinstance(v, str):
        return None
    v = re.sub(r"(\.\d{1,6})\d*", r"\1", v.strip()).replace("Z", "+00:00")
    try:
        d = datetime.fromisoformat(v)
    except ValueError:
        return None
    if d.year < 2000:
        return None
    return (d if d.tzinfo else d.replace(tzinfo=timezone.utc)).timestamp()


def rows(v):
    return [x for x in v if isinstance(x, dict)] if isinstance(v, list) else []


def job(source, id_, name, result, **kw):
    return dict({"id": f"{source}:{id_}", "source": source, "name": text(name) or str(id_), "result": result, "running": False, "last": None, "end": None,
                 "next": None, "size": None, "count": None, "target": "", "message": "", "kind": ""}, **kw)


class Refused(RuntimeError):
    pass


class _Http:
    port = 443
    name = ""

    def __init__(self, url, verify_tls=False, timeout=15):
        u = urlparse(url if "://" in url else f"https://{url}")
        host = f"[{u.hostname}]" if ":" in (u.hostname or "") else u.hostname
        self.base = f"{u.scheme}://{host}:{u.port or self.port}"
        self.timeout = timeout
        self.http = requests.Session()
        self.http.verify = verify_tls
        self.state = {"source": self.name, "up": False, "error": "pas encore interrogé", "jobs": [], "unprotected": [], "stores": [], "updated": 0}
        if not verify_tls:
            try:
                import urllib3
                urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
            except Exception:  # pragma: no cover
                pass

    def poll(self):
        try:
            self.state = {**self.state, "unprotected": [], "stores": [], **self.read(), "up": True, "error": None, "updated": time.time()}
            log.info("%s : %d sauvegarde(s) suivie(s)", self.name, len(self.state["jobs"]))
        except Exception as e:
            why = str(e) if isinstance(e, RuntimeError) else "ne répond pas" if isinstance(e, requests.RequestException) else "réponse inattendue"
            log.warning("%s : %s (%s)", self.name, why, type(e).__name__)
            keep = time.time() - self.state["updated"] < 86400          # les derniers résultats restent lisibles un jour
            self.state = dict(self.state, up=False, error=why[:200], **({} if keep else {"jobs": [], "unprotected": [], "stores": []}))


class Veeam(_Http):
    """API REST de Veeam Backup & Replication (port 9419), compte avec le rôle « Backup Viewer »."""
    name, port = "Veeam", 9419
    VERSIONS = ("1.3-rev1", "1.2-rev0", "1.1-rev0", "1.0-rev2")       # v13, v12.3, v12, v11 : la première que le serveur accepte

    def __init__(self, url, user, password, verify_tls=False, timeout=20):
        super().__init__(url, verify_tls, timeout)
        self.user, self.password = user.replace("/", "\\", 1), password         # DOMAINE/compte : .env ne garde pas les « \\ »
        self.version = self.token = None
        self.refused = (0, "")

    def _login(self):
        if time.time() - self.refused[0] < RETRY_LOGIN:
            raise Refused(self.refused[1])
        r = None
        for v in [self.version] if self.version else self.VERSIONS:
            r = self.http.post(self.base + "/api/oauth2/token", headers={"x-api-version": v}, allow_redirects=False, timeout=self.timeout,
                               data={"grant_type": "password", "username": self.user, "password": self.password})
            if r.status_code == 200:
                try:
                    body = r.json()
                    token = body.get("access_token")
                except (ValueError, AttributeError):
                    raise RuntimeError("ce n'est pas l'API de Veeam (port 9419) à cette adresse") from None
                if not isinstance(token, str) or not re.fullmatch(r"[\x21-\x7e]{8,8192}", token):
                    raise Refused("ce compte demande un deuxième facteur : crée un compte de service sans MFA, rôle Backup Viewer")
                self.version, self.token = v, token
                return
            said = r.text[:2000].lower()
            if r.status_code in (400, 401, 403) and ("version" not in said or "grant" in said):
                self.refused = (time.time(), "compte Veeam refusé : vérifie VEEAM_USER (DOMAINE\\compte), VEEAM_PASSWORD et son rôle (Backup Viewer)")
                raise Refused(self.refused[1])
        self.version = None
        raise RuntimeError(f"connexion à Veeam impossible (HTTP {r.status_code if r is not None else '?'})")

    def _get(self, path):
        for attempt in (1, 2):
            if not self.token:
                self._login()
            r = self.http.get(self.base + path, headers={"x-api-version": self.version, "Authorization": f"Bearer {self.token}"}, timeout=self.timeout, allow_redirects=False)
            if r.status_code == 401 and attempt == 1:
                self.token = None                        # jeton expiré
                continue
            break
        if r.status_code == 403:
            raise RuntimeError("droits insuffisants : donne le rôle Backup Viewer au compte Veeam")
        if r.status_code != 200:
            raise RuntimeError(f"réponse inattendue de Veeam (HTTP {r.status_code})")
        return r.json()

    def read(self, now=None):
        now, found, skip = now or time.time(), [], 0
        while skip < 5000:
            page = rows((self._get(f"/api/v1/jobs/states?skip={skip}&limit=200") or {}).get("data"))
            found += page
            if len(page) < 200:
                break
            skip += 200
        out = []
        for j in found:
            status, last = text(j.get("status"), 20).lower(), text(j.get("lastResult"), 20).lower()
            running = status in ("running", "starting", "stopping", "working", "pausing", "resuming")
            nxt, prog = when(j.get("nextRun")), j.get("sessionProgress") if isinstance(j.get("sessionProgress"), dict) else {}
            res = "off" if status == "disabled" else {"success": "ok", "warning": "warning", "failed": "failed"}.get(last, "none")
            if res in ("ok", "none") and not running and nxt and now - nxt > LATE_NEXT:
                res = "late"
            out.append(job("Veeam", text(j.get("id"), 60) or text(j.get("name")), j.get("name"), "running" if running and res == "none" else res, running=running,
                           last=when(j.get("lastRun")), next=nxt, count=num(j.get("objectsCount")), size=num(prog.get("processedSize")),
                           target=text(j.get("repositoryName"), 60), kind=re.sub(r"(?<=[a-z])(?=[A-Z])", " ", text(j.get("type"), 40)).replace("VSphere", "vSphere")))
        return {"jobs": out}


class ProxmoxBackups:
    """vzdump, lu avec le jeton déjà donné pour la virtualisation : rien de plus à configurer."""
    name = "Proxmox VE"

    def __init__(self, pve):
        self.pve = pve
        self.state = {"source": self.name, "up": False, "error": None, "jobs": [], "unprotected": [], "stores": [], "updated": 0}

    def poll(self, now=None):
        now, st = now or time.time(), self.pve.state
        if not st["up"]:
            self.state = dict(self.state, up=False, error=text(st.get("error"), 200))
            return
        names = {str(v.get("vmid")): v["name"] for v in st["vms"]}
        jobs, read, why = [], 0, ""
        for h in st["hosts"]:
            if h["state"] != "connected":
                continue
            try:
                tasks = rows(self.pve._get(f"/nodes/{quote(str(h['name']), safe='')}/tasks?typefilter=vzdump&limit=200&source=all"))
                read += 1
            except Exception as e:
                why = str(e)
                log.debug("vzdump %s : %s", h["name"], e)
                continue
            groups = {}
            for t in tasks:
                start = num(t.get("starttime"))
                if start and now - start < OLD:
                    groups.setdefault(text(t.get("id"), 20), []).append((start, t))
            for vmid, runs in groups.items():
                runs.sort(key=lambda x: -x[0])
                start, t = runs[0]
                status = text(t.get("status"), 160)
                running = not t.get("endtime") and not status
                past = next((r for r in runs if text(r[1].get("status"))), None) if running else runs[0]
                said = text(past[1].get("status"), 160) if past else ""
                res = "none" if not past else "ok" if said == "OK" else "warning" if said.upper().startswith("WARNINGS") else "failed"
                jobs.append(job(self.name, f"{h['name']}/{vmid or 'job'}", names.get(vmid) or (f"VM {vmid}" if vmid else f"vzdump {h['name']}"),
                                "running" if running and res == "none" else res, running=running, last=past[0] if past else start,
                                end=num(past[1].get("endtime")) if past else None, message="" if said == "OK" else said, target=text(h["name"]), kind="vzdump"))
        unprotected = []
        try:
            for g in rows(self.pve._get("/cluster/backup-info/not-backed-up")):
                k = str(g.get("vmid"))
                if k in names:                               # les modèles et ce que le jeton ne voit pas sont laissés de côté
                    unprotected.append({"id": k, "name": names[k]})
        except Exception as e:                               # Proxmox VE avant 6.3, ou droit manquant : seulement cette liste en moins
            log.debug("not-backed-up : %s", e)
        self.state = {"source": self.name, "up": bool(read), "error": None if read else text(why, 200) or "aucun nœud lu", "jobs": jobs,
                      "unprotected": unprotected, "stores": [], "updated": now}


class PBS(_Http):
    """Proxmox Backup Server (port 8007), jeton d'API avec le rôle Audit."""
    name, port = "Proxmox Backup Server", 8007

    def __init__(self, url, token_id, secret, verify_tls=False, timeout=15, late_days=8):
        super().__init__(url, verify_tls, timeout)
        self.http.headers["Authorization"] = f"PBSAPIToken={token_id}:{secret}"
        self.late = late_days * 86400

    def _get(self, path):
        r = self.http.get(f"{self.base}/api2/json{path}", timeout=self.timeout, allow_redirects=False)
        if r.status_code == 401:
            raise Refused("jeton refusé : vérifie PBS_TOKEN_ID (compte@pbs!nom) et PBS_TOKEN_SECRET")
        if r.status_code == 403:
            raise RuntimeError("droits insuffisants : donne le rôle Audit au jeton, sur /")
        if r.status_code != 200:
            raise RuntimeError(f"réponse inattendue (HTTP {r.status_code})")
        return rows(r.json().get("data"))

    def read(self, now=None):
        now, jobs, stores = now or time.time(), [], []
        for s in self._get("/status/datastore-usage"):
            total, used = num(s.get("total")), num(s.get("used"))
            stores.append({"name": text(s.get("store"), 60), "total": total, "used": used, "pct": round(used / total * 100, 1) if total and used is not None else None})
        failed = {}
        for t in self._get("/nodes/localhost/tasks?typefilter=backup&limit=500"):
            start, said = num(t.get("starttime")), text(t.get("status"), 160)
            if start and said and t.get("endtime"):
                k = text(t.get("worker_id"), 200)
                if start > failed.get(k, (0, ""))[0]:
                    failed[k] = (start, said)
        for s in stores:
            store = quote(s["name"], safe="")
            spaces = [""]
            try:
                spaces += [text(n.get("ns"), 256) for n in self._get(f"/admin/datastore/{store}/namespace") if n.get("ns")]
            except RuntimeError:
                pass                                         # version sans espaces de noms
            for ns in dict.fromkeys(spaces[:50]):
                for g in self._get(f"/admin/datastore/{store}/groups" + (f"?ns={quote(ns, safe='')}" if ns else "")):
                    kind, bid, last = text(g.get("backup-type"), 10), text(g.get("backup-id"), 80), num(g.get("last-backup"))
                    path = f"{ns}/{kind}/{bid}" if ns else f"{kind}/{bid}"
                    label = text(g.get("comment"), 60)
                    # tâche : « magasin:vm/100 » (ou « magasin:ns/…:vm/100 ») ; les tirets y sont écrits \x2d
                    task = next((v for k, v in failed.items() if k.replace("\\x2d", "-").startswith(s["name"] + ":") and k.replace("\\x2d", "-").endswith(f"{kind}/{bid}")), None)
                    res, msg = ("late", "") if last and now - last > self.late else ("ok", "")
                    if task and task[0] > (last or 0) + 1 and task[1] != "OK" and not task[1].upper().startswith("WARNING"):
                        res, msg = "failed", task[1]
                    jobs.append(job(self.name, f"{s['name']}/{path}", f"{kind}/{bid}" + (f" · {label}" if label else ""), res if last or task else "none", last=last,
                                    count=num(g.get("backup-count")), target=s["name"] + (f"/{ns}" if ns else ""), message=msg, kind=kind))
        return {"jobs": jobs[:5000], "stores": stores}


def view(sources, now=None):
    """L'écran : chaque source, les plus graves d'abord, et le compte de la nuit."""
    out, total = [], dict.fromkeys(RESULTS, 0)
    for s in sources:
        st = s.state
        jobs = sorted(st["jobs"], key=lambda j: (RESULTS.index(j["result"]), -(j["last"] or 0), j["name"].lower()))
        for j in jobs:
            total[j["result"]] += 1
        out.append(dict(st, jobs=jobs[:400], more=max(0, len(jobs) - 400)))
    lasts = [j["last"] for s in out for j in s["jobs"] if j["last"]]
    return {"sources": out, "count": total, "last": max(lasts, default=None)}


def problems(sources):
    return [j for s in sources for j in s.state["jobs"] if j["result"] in LEVEL]
