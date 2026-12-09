"""Morning briefing (cockpit/app/briefing.py): what it says, when it goes out, and how it reaches Alertmanager.
Prometheus and Alertmanager are a fake local API; documentation addresses and fictitious names only."""
import json
import os
import sys
import tempfile
import threading
import time
import unittest
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "cockpit" / "app"))
sys.path.insert(0, str(ROOT / "scripts"))
os.environ.setdefault("COCKPIT_CONFIG", str(ROOT / "config" / "cockpit.example.yml"))
os.environ.setdefault("COCKPIT_DATA_DIR", tempfile.mkdtemp())

import briefing as B  # noqa: E402
import config as C  # noqa: E402
import render_config  # noqa: E402

# Wednesday 9 December 2026, 08:00 in Paris; the briefing before it was Tuesday 08:00 (set once the time zone is)
NOW = SINCE = None
_TZ = os.environ.get("TZ")


def setUpModule():
    global NOW, SINCE
    os.environ["TZ"] = "Europe/Paris"
    time.tzset()
    NOW = datetime(2026, 12, 9, 8, 0).timestamp()
    SINCE = datetime(2026, 12, 8, 8, 0).timestamp()


def tearDownModule():
    if _TZ is None:
        os.environ.pop("TZ", None)
    else:
        os.environ["TZ"] = _TZ
    time.tzset()


class Fake(BaseHTTPRequestHandler):
    alerts_series = []      # ALERTS over the period
    disks = []
    certs = []
    posted = []
    status = {"config": {"original": "receivers:\n- name: notifications\n  telegram_configs:\n  - chat_id: -1001\n"}}
    queries = []

    def log_message(self, *a):
        pass

    def _j(self, obj, code=200):
        b = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        Fake.queries.append((u.path, q))
        if u.path == "/api/v1/query_range":
            return self._j({"status": "success", "data": {"resultType": "matrix", "result": Fake.alerts_series}})
        if u.path == "/api/v1/query":
            rows = Fake.certs if "cert_expiry" in q["query"] else []
            return self._j({"status": "success", "data": {"resultType": "vector",
                                                          "result": [{"metric": m, "value": [NOW, str(v)]} for m, v in rows]}})
        if u.path == "/api/v2/status":
            return self._j(Fake.status)
        self._j({}, 404)

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)))
        if self.path == "/api/v2/alerts":
            Fake.posted.append(body)
            return self._j({})
        self._j({}, 404)


class FakeForecast:
    """The disk forecast (forecast.py) as the briefing sees it: Fake.disks = [(labels, days) or (labels, days, hi)]."""
    def get(self, wait=False):
        return [{"instance": m.get("instance"), "volume": m.get("volume") or m.get("mountpoint"),
                 "lo": d[0], "hi": d[-1]} for m, *d in Fake.disks]


def series(labels, start, end, step=60):
    return {"metric": dict(labels, __name__="ALERTS", alertstate="firing"),
            "values": [[t, "1"] for t in range(int(start), int(end) + 1, step)]}


class BriefingCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), Fake)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        url = f"http://127.0.0.1:{cls.srv.server_address[1]}"
        cls.saved = (C.PROM_URL, C.ALERTMANAGER_URL)
        C.PROM_URL = C.ALERTMANAGER_URL = url
        B.FORECAST = FakeForecast()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        C.PROM_URL, C.ALERTMANAGER_URL = cls.saved
        B.FORECAST = None

    def setUp(self):
        Fake.alerts_series, Fake.disks, Fake.certs, Fake.posted, Fake.queries = [], [], [], [], []
        B.SRC._channels.update(t=0, v=None)
        self.tmp = tempfile.TemporaryDirectory()
        self.alerts, self.devices = [], {}

    def tearDown(self):
        self.tmp.cleanup()

    def brief(self, time_value="08:00", days="1-5"):
        return B.Briefing(lambda: (self.alerts, self.devices), B.load_schedule(time_value, days), Path(self.tmp.name), url="")


class Schedule(BriefingCase):
    def test_time_and_days(self):
        self.assertEqual(B.parse_time("08:00"), (8, 0))
        self.assertEqual(B.parse_time("7h30"), (7, 30))
        for off in ("off", "", "false", "non"):
            self.assertIsNone(B.parse_time(off))
        with self.assertRaises(ValueError):
            B.parse_time("25:00")
        self.assertEqual(B.parse_days("1-5"), {1, 2, 3, 4, 5})
        self.assertEqual(B.parse_days("lun-ven"), {1, 2, 3, 4, 5})
        self.assertEqual(B.parse_days("mon,wed,fri"), {1, 3, 5})
        self.assertEqual(B.parse_days("sat-mon"), {6, 7, 1})
        self.assertEqual(B.parse_days(""), {1, 2, 3, 4, 5})

    def test_off_or_unreadable_means_no_briefing(self):
        self.assertIsNone(B.load_schedule("off", "1-5"))
        self.assertIsNone(B.load_schedule("eight", "1-5"))
        self.assertEqual(B.load_schedule("08:00", "every day").days, frozenset(range(1, 6)))   # unreadable days: weekdays

    def test_monday_covers_the_weekend(self):
        s = B.load_schedule("08:00", "1-5")
        monday = datetime(2026, 12, 14, 9, 30)
        self.assertEqual(s.latest(monday), datetime(2026, 12, 14, 8, 0))
        self.assertEqual(s.before(s.latest(monday)), datetime(2026, 12, 11, 8, 0))   # Friday
        sunday = datetime(2026, 12, 13, 10, 0)
        self.assertEqual(s.latest(sunday), datetime(2026, 12, 11, 8, 0))
        self.assertEqual(s.latest(datetime(2026, 12, 9, 7, 59)), datetime(2026, 12, 8, 8, 0))

    def test_sent_once_per_morning_and_never_in_the_afternoon(self):
        b = self.brief()
        self.assertIsNone(b.due(datetime(2026, 12, 9, 7, 59).timestamp()))   # Tuesday's is more than 2 h old
        b.tick(NOW + 30)
        self.assertEqual(len(Fake.posted), 1)
        b.tick(NOW + 90)
        self.assertEqual(len(Fake.posted), 1)
        again = self.brief()                       # the cockpit restarted: still once
        again.tick(NOW + 600)
        self.assertEqual(len(Fake.posted), 1)
        late = B.Briefing(lambda: ([], {}), B.load_schedule("08:00", "1-7"), Path(self.tmp.name) / "other", url="")
        self.assertIsNone(late.due(NOW + 2 * 3600 + 60))   # cockpit started at 10:01: tomorrow
        self.assertIsNotNone(late.due(NOW + 3600))          # started at 09:00: still this morning

    def test_no_channel_nothing_is_posted(self):
        Fake.status = {"config": {"original": "receivers:\n- name: notifications\n"}}
        try:
            b = self.brief()
            b.tick(NOW + 30)
            self.assertEqual(Fake.posted, [])
            self.assertIsNone(b.due(NOW + 90))      # this morning is done, no retry every minute
        finally:
            Fake.status = {"config": {"original": "receivers:\n- name: notifications\n  telegram_configs:\n  - chat_id: -1001\n"}}

    def test_alertmanager_down_tries_again(self):
        b = self.brief()
        saved = C.ALERTMANAGER_URL
        C.ALERTMANAGER_URL = "http://127.0.0.1:9"     # nothing listens there
        try:
            b.tick(NOW + 30)
        finally:
            C.ALERTMANAGER_URL = saved
        self.assertIsNotNone(b.due(NOW + 90))
        self.assertEqual(b.status()["error"], "Alertmanager")
        B.SRC._channels.update(t=0, v=None)
        b.tick(NOW + 90)
        self.assertEqual(len(Fake.posted), 1)
        self.assertIsNone(b.status()["error"])


class Content(BriefingCase):
    def test_what_happened_overnight(self):
        self.alerts = [
            {"labels": {"alertname": "AgentMuet", "instance": "PRINTSRV01", "severity": "critical"}, "severity": "critical",
             "summary": "PRINTSRV01 n'envoie plus de données", "since": NOW - 3 * 3600, "source": "Prometheus"},
            {"labels": {"alertname": "NouvelEquipementSurLeReseau", "severity": "info"}, "severity": "info", "summary": "new"},
            {"labels": {"alertname": B.ALERTNAME, "severity": "briefing"}, "severity": "briefing", "summary": "itself"},
        ]
        Fake.alerts_series = [
            series({"alertname": "InternetCoupe", "severity": "critical"}, NOW - 6 * 3600, NOW - 6 * 3600 + 660),
            # still firing: already under "down right now"
            series({"alertname": "AgentMuet", "instance": "PRINTSRV01", "severity": "critical"}, NOW - 3 * 3600, NOW),
            # twice, with a gap
            dict(series({"alertname": "EquipementInjoignable", "name": "SW-A-FLOOR1", "severity": "warning"}, NOW - 10 * 3600, NOW - 10 * 3600 + 300),
                 values=[[t, "1"] for t in list(range(int(NOW - 10 * 3600), int(NOW - 10 * 3600 + 301), 60))
                         + list(range(int(NOW - 5 * 3600), int(NOW - 5 * 3600 + 601), 60))]),
            # silenced in Alertmanager but still firing in Prometheus: not "came back"
            series({"alertname": "DisquePlein", "instance": "glpi", "mountpoint": "/var", "severity": "warning"}, NOW - 3600, NOW),
        ]
        self.devices = {"10.10.0.77": {"hostname": "pc-new.example.local", "vendor": "Dell Inc.", "new_since": NOW - 1800},
                        "10.10.0.78": {"vendor": "Yealink", "new_since": SINCE - 3600},      # before the period
                        "10.10.0.79": {"vendor": "HP"}}
        Fake.disks = [({"instance": "FILESRV01", "volume": "D:"}, 3.6)]
        Fake.certs = [({"instance": "https://intranet.example.local", "name": "Intranet"}, 5.2),
                      ({"instance": "https://old.example.local", "name": "Old"}, -1)]
        title, body = self.brief().build(NOW, "fr")
        self.assertEqual(title, "☕ Brief du matin · mercredi 9 décembre")
        self.assertIn("🚨 Problème en cours (1)\n🔴 PRINTSRV01 — n'envoie plus de données · depuis 05:00", body)
        self.assertIn("Tombés puis revenus depuis hier 08:00 (2)", body)
        self.assertIn("• Accès Internet coupé · 02:00 → 02:12 (12 min)", body)
        self.assertIn("• SW-A-FLOOR1 — injoignable · 2 fois, 17 min en tout", body)
        self.assertNotIn("glpi", body)
        self.assertNotIn("itself", body)
        self.assertIn("🆕 Nouvel équipement sur le réseau (1)\n• 10.10.0.77 pc-new.example.local (Dell Inc.)", body)
        self.assertNotIn("10.10.0.78", body)
        self.assertIn("• FILESRV01 D: · plein dans environ 3 jours", body)
        self.assertIn("• Intranet (https://intranet.example.local) · expire dans 5 jours", body)
        self.assertIn("• Old (https://old.example.local) · a expiré", body)
        # the period asked to Prometheus is the one since the previous briefing
        _, q = next(x for x in Fake.queries if x[0] == "/api/v1/query_range")
        self.assertEqual((float(q["start"]), float(q["end"])), (SINCE, NOW))

    def test_quiet_night_in_english(self):
        title, body = self.brief().build(NOW, "en")
        self.assertEqual(title, "☕ Morning briefing · Wednesday, December 9")
        self.assertEqual(body, "✅ Nothing down right now.\n\nNothing else to report since yesterday 08:00.")

    def test_empty_sections_are_left_out(self):
        Fake.disks = [({"instance": "web01", "mountpoint": "/"}, 0.4)]
        _, body = self.brief().build(NOW, "en")
        self.assertIn("💾 Disk full within 7 days (1)\n• web01 / · full in less than a day", body)
        for word in ("came back", "New device", "Certificate", "Nothing else"):
            self.assertNotIn(word, body)

    def test_a_disk_date_is_a_range_when_unsure_and_later_ones_wait(self):
        Fake.disks = [({"instance": "FILESRV01", "volume": "D:"}, 3.2, 5.4), ({"instance": "SQL01", "volume": "E:"}, 12, 15)]
        _, body = self.brief().build(NOW, "fr")
        self.assertIn("💾 Disque plein d'ici 7 jours (1)\n• FILESRV01 D: · plein dans 3 à 5 jours", body)
        self.assertNotIn("SQL01", body)

    def test_long_lists_stay_short(self):
        self.devices = {f"10.10.1.{i}": {"vendor": "Dell Inc.", "new_since": NOW - 60 * i} for i in range(1, 40)}
        _, body = self.brief().build(NOW, "fr")
        self.assertIn("Nouveaux équipements sur le réseau (39)", body)
        self.assertIn("+ 33 autres", body)
        self.assertLessEqual(len(body), B.MAX_CHARS)

    def test_alerts_added_by_hand_keep_their_summary(self):
        self.alerts = [{"labels": {"alertname": "MonAlerte", "instance": "srv"}, "severity": "warning",
                        "summary": "Sauvegarde en retard", "since": None, "source": "Prometheus"}]
        _, body = self.brief().build(NOW, "fr")
        self.assertIn("🟠 Sauvegarde en retard", body)

    def test_episodes(self):
        self.assertEqual(B.episodes([[0, "1"], [60, "1"], [120, "1"], [600, "1"]], 60), [(0, 180), (600, 660)])
        self.assertEqual(B.duration(30), "1 min")
        self.assertEqual(B.duration(3 * 3600 + 5 * 60), "3 h 05")


class Delivery(BriefingCase):
    def test_posted_to_alertmanager_as_its_own_group(self):
        b = self.brief()
        self.assertTrue(b.send(NOW))
        (alert,), = Fake.posted
        self.assertEqual(alert["labels"], {"alertname": B.ALERTNAME, "severity": "briefing", "briefing": str(int(NOW))})
        self.assertTrue(alert["annotations"]["summary"].startswith("☕"))
        self.assertEqual(alert["startsAt"], "2026-12-09T07:00:00Z")
        self.assertEqual(alert["endsAt"], "2026-12-09T07:10:00Z")
        self.assertEqual(b.status()["sent"], NOW)

    def test_send_now_at_most_once_a_minute(self):
        b = self.brief()
        self.assertTrue(b.send_now())
        self.assertIsNone(b.send_now())
        self.assertEqual(len(Fake.posted), 1)

    def test_status_for_the_setup_screen(self):
        self.assertEqual(self.brief("7:45", "1-7").status()["time"], "07:45")
        self.assertEqual(self.brief("7:45", "1-7").status()["days"], [1, 2, 3, 4, 5, 6, 7])
        self.assertFalse(self.brief("off").status()["enabled"])


class AlertmanagerRoute(unittest.TestCase):
    def test_briefing_uses_the_same_channels_without_resolved(self):
        cfg, _ = render_config.build({"TELEGRAM_BOT_TOKEN": "123:abc", "TELEGRAM_CHAT_ID": "-100123",
                                      "ALERT_EMAIL_TO": "it@example.local", "SMTP_SMARTHOST": "smtp.example.local:587",
                                      "DISCORD_WEBHOOK_URL": "https://discord.example.local/hook"})
        first = cfg["route"]["routes"][0]            # before the "info" and "none" routes
        self.assertEqual(first["matchers"], [f'alertname="{B.ALERTNAME}"'])
        self.assertEqual(first["receiver"], "briefing")
        self.assertIn("briefing", first["group_by"])
        rec = next(r for r in cfg["receivers"] if r["name"] == "briefing")
        self.assertEqual(rec["telegram_configs"][0]["bot_token"], "123:abc")
        self.assertIn("briefing.telegram", rec["telegram_configs"][0]["message"])
        self.assertIn("briefing.html", rec["email_configs"][0]["html"])
        self.assertIn("briefing.text", rec["discord_configs"][0]["message"])
        for kind in ("telegram_configs", "email_configs", "discord_configs"):
            self.assertFalse(rec[kind][0]["send_resolved"])
        # the alerts themselves keep their own templates
        alerts = next(r for r in cfg["receivers"] if r["name"] == "notifications")
        self.assertIn("telegram.msg", alerts["telegram_configs"][0]["message"])
        templates = (ROOT / "alertmanager" / "templates" / "notif.tmpl").read_text(encoding="utf-8")
        for name in ("briefing.title", "briefing.text", "briefing.telegram", "briefing.html"):
            self.assertIn(f'{{{{ define "{name}" }}}}', templates)

    def test_no_channel_no_briefing_receiver(self):
        cfg, _ = render_config.build({})
        self.assertEqual(cfg["route"]["routes"][0]["receiver"], "null")
        self.assertEqual([r["name"] for r in cfg["receivers"]], ["null", "notifications"])


class Settings(unittest.TestCase):
    def test_new_settings_have_safe_defaults(self):
        example = (ROOT / ".env.example").read_text(encoding="utf-8")
        for line in ("MORNING_BRIEFING=08:00", "MORNING_BRIEFING_DAYS=1-5", "NOTIFY_LANG=fr"):
            self.assertIn(f"\n{line}\n", example)
        env = yaml.safe_load((ROOT / "docker-compose.yml").read_text(encoding="utf-8"))["services"]["cockpit"]["environment"]
        self.assertEqual(env["MORNING_BRIEFING"], "${MORNING_BRIEFING:-08:00}")
        self.assertEqual(env["MORNING_BRIEFING_DAYS"], "${MORNING_BRIEFING_DAYS:-1-5}")
        self.assertEqual(env["NOTIFY_LANG"], "${NOTIFY_LANG:-fr}")

    def test_the_briefing_is_never_shown_as_an_alert(self):
        main = (ROOT / "cockpit" / "app" / "main.py").read_text(encoding="utf-8")
        collect = main[main.index("def collect_alerts("):main.index("\n\n\n", main.index("def collect_alerts("))]
        self.assertIn("briefing.ALERTNAME", collect)

    def test_local_time_in_the_image(self):
        # without tzdata the container would read TZ=Europe/Paris as UTC and send the briefing an hour late
        self.assertIn(" tzdata ", (ROOT / "cockpit" / "Dockerfile").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
