"""« Je m'en occupe » : qui a pris quelle alerte, pour que deux personnes ne travaillent pas sur la même panne.

Gardé dans data/acks.json. Une prise disparaît d'elle-même une heure après la fin de l'alerte
(pas tout de suite : une coupure de Prometheus ou d'Alertmanager ne doit pas effacer qui fait quoi)."""
import json
import re
import threading
import time
from pathlib import Path

MAX = 500
KEEP_AFTER = 3600
_CTRL = re.compile(r"[\x00-\x1f\x7f]")


def clean_name(s):
    return _CTRL.sub("", str(s or "")).strip()[:30]


class Acks:
    def __init__(self, path):
        self.path = Path(path)
        self.lock = threading.Lock()
        self.data = {}
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                self.data = {str(k)[:200]: v for k, v in raw.items()
                             if isinstance(v, dict) and isinstance(v.get("by"), str) and isinstance(v.get("at"), (int, float))}
        except (OSError, ValueError):
            pass

    def _save(self):
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.data, ensure_ascii=False), encoding="utf-8")
            tmp.replace(self.path)
        except OSError:
            pass

    def take(self, alert_id, by, now=None):
        alert_id, by = str(alert_id or "")[:200], clean_name(by)
        if not alert_id or not by:
            return False
        now = now or time.time()
        with self.lock:
            self.data[alert_id] = {"by": by, "at": int(now), "seen": int(now)}
            if len(self.data) > MAX:   # garde les plus récentes
                for k in sorted(self.data, key=lambda k: self.data[k]["at"])[: len(self.data) - MAX]:
                    del self.data[k]
            self._save()
        return True

    def release(self, alert_id):
        with self.lock:
            if self.data.pop(str(alert_id or "")[:200], None) is None:
                return False
            self._save()
        return True

    def annotate(self, alerts, now=None):
        """Ajoute « ack » aux alertes prises ; oublie les prises dont l'alerte est finie depuis plus d'une heure."""
        now = now or time.time()
        ids = {a.get("id") for a in alerts}
        changed = False
        with self.lock:
            for k, v in list(self.data.items()):
                if k in ids:
                    if now - v.get("seen", 0) > 60:
                        v["seen"] = int(now)
                        changed = True
                elif now - v.get("seen", v["at"]) > KEEP_AFTER:
                    del self.data[k]
                    changed = True
            out = [dict(a, ack={"by": self.data[a["id"]]["by"], "at": self.data[a["id"]]["at"]}) if a.get("id") in self.data else a
                   for a in alerts]
            if changed:
                self._save()
        return out
