"""Backups read from Veeam, Proxmox VE and Proxmox Backup Server: simulated servers, documentation names only."""
import json
import re
import sys
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "cockpit" / "app"))
import backups as B  # noqa: E402

NOW = time.time()
iso = lambda t: time.strftime("%Y-%m-%dT%H:%M:%S.1234567Z", time.gmtime(t))  # noqa: E731


class Fake(BaseHTTPRequestHandler):
    calls, tokens, version, mfa, answers, password = [], set(), "1.1-rev0", False, {}, "s3cret pass"

    def _send(self, code, body):
        raw = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_POST(self):
        cls = type(self)
        form = {k: v[0] for k, v in parse_qs(self.rfile.read(int(self.headers["Content-Length"])).decode()).items()}
        cls.calls.append(("POST", self.path, form.get("username")))
        if self.headers.get("x-api-version") != cls.version:
            return self._send(400, {"errorCode": "NotSupportedApiVersion", "message": "API version is not supported"})
        if form.get("password") != cls.password:
            return self._send(400, {"errorCode": "invalid_grant", "message": "Logon failure"})
        if cls.mfa:
            return self._send(200, {"mfa_token": "x"})
        tok = f"access-token-{len(cls.calls)}"
        cls.tokens = {tok}
        self._send(200, {"access_token": tok, "token_type": "bearer", "expires_in": 900})

    def do_GET(self):
        cls = type(self)
        cls.calls.append(("GET", self.path, None))
        auth = self.headers.get("Authorization", "")
        if self.path.startswith("/api/v1") and auth.removeprefix("Bearer ") not in cls.tokens:
            return self._send(401, {})
        if self.path.startswith("/api2") and auth != "PBSAPIToken=ro@pbs!nc:tok":
            return self._send(401, {})
        u = urlparse(self.path)
        a = cls.answers.get(self.path, cls.answers.get(u.path))
        if callable(a):
            a = a(parse_qs(u.query))
        self._send(200 if a is not None else 404, a if a is not None else {})

    def log_message(self, *a):
        pass


class Server(unittest.TestCase):
    def setUp(self):
        Fake.calls, Fake.tokens, Fake.version, Fake.mfa, Fake.answers = [], set(), "1.1-rev0", False, {}
        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), Fake)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.addCleanup(self.srv.server_close)
        self.addCleanup(self.srv.shutdown)
        self.url = f"http://127.0.0.1:{self.srv.server_port}"


def vjob(name, last="Success", status="Inactive", **kw):
    return dict({"id": name, "name": name, "type": "VSphereBackup", "status": status, "lastResult": last, "lastRun": iso(NOW - 3600 * 8), "nextRun": iso(NOW + 3600 * 16),
                 "objectsCount": 3, "repositoryName": "Repo", "sessionProgress": {"processedSize": 1000}}, **kw)


class Veeam(Server):
    def client(self, password="s3cret pass"):
        return B.Veeam(self.url, "EXAMPLE/reader", password)

    def test_jobs(self):
        jobs = [vjob("good"), vjob("warn", "Warning"), vjob("bad", "Failed"), vjob("now", "Success", "Running"), vjob("first", "None", "Running"), vjob("never", "None", lastRun="0001-01-01T00:00:00"),
                vjob("off", "Failed", "Disabled"), vjob("late", nextRun=iso(NOW - 5 * 3600)), vjob("manual", nextRun=None), "junk", {"name": 5}]
        Fake.answers = {"/api/v1/jobs/states": {"data": jobs, "pagination": {}}}
        c = self.client()
        c.poll()
        self.assertTrue(c.state["up"], c.state["error"])
        got = {j["name"]: j for j in c.state["jobs"]}
        self.assertEqual({k: got[k]["result"] for k in ("good", "warn", "bad", "now", "first", "never", "off", "late", "manual")},
                         {"good": "ok", "warn": "warning", "bad": "failed", "now": "ok", "first": "running", "never": "none", "off": "off", "late": "late", "manual": "ok"})
        self.assertTrue(got["now"]["running"])
        self.assertAlmostEqual(got["good"]["last"], NOW - 3600 * 8, delta=2)
        self.assertEqual((got["never"]["last"], got["good"]["kind"], got["good"]["size"]), (None, "vSphere Backup", 1000))
        self.assertEqual({j["name"] for j in B.problems([c])}, {"warn", "bad", "late"})
        self.assertEqual(Fake.calls[0][2], "EXAMPLE\\reader")                  # written DOMAIN/account in .env

    def test_only_reads(self):
        Fake.answers = {"/api/v1/jobs/states": {"data": []}}
        c = self.client()
        c.poll()
        c.poll()
        self.assertEqual({p for m, p, _ in Fake.calls if m == "POST"}, {"/api/oauth2/token"})
        self.assertEqual(sum(1 for m, *_ in Fake.calls if m == "POST"), 3)      # two versions tried, then the token is kept

    def test_token_expired(self):
        Fake.answers = {"/api/v1/jobs/states": {"data": [vjob("a")]}}
        c = self.client()
        c.poll()
        Fake.tokens = set()
        c.poll()
        self.assertEqual((c.state["up"], len(c.state["jobs"])), (True, 1))

    def test_pages(self):
        Fake.answers = {"/api/v1/jobs/states": lambda q: {"data": [vjob(f"j{int(q['skip'][0]) + i}") for i in range(200 if q["skip"] == ["0"] else 5)]}}
        c = self.client()
        c.poll()
        self.assertEqual(len(c.state["jobs"]), 205)

    def test_a_refused_account_is_not_tried_again_at_once_and_the_password_is_never_said(self):
        c = self.client("wrong-password")
        with self.assertLogs("cockpit.backups", "WARNING") as logs:
            for _ in range(5):
                c.poll()
        self.assertIn("VEEAM_PASSWORD", c.state["error"])
        self.assertLessEqual(len(Fake.calls), 3)                               # one refusal, versions included
        self.assertNotIn("wrong-password", " ".join(logs.output) + c.state["error"])

    def test_second_factor(self):
        Fake.mfa = True
        c = self.client()
        c.poll()
        self.assertIn("MFA", c.state["error"])

    def test_last_results_stay_when_the_server_stops(self):
        Fake.answers = {"/api/v1/jobs/states": {"data": [vjob("a")]}}
        c = self.client()
        c.poll()
        self.srv.shutdown()
        self.srv.server_close()
        c.poll()
        self.assertEqual((c.state["up"], len(c.state["jobs"])), (False, 1))


class ProxmoxBackupServer(Server):
    def test_groups(self):
        base = "/api2/json"
        Fake.answers = {
            f"{base}/status/datastore-usage": {"data": [{"store": "main", "total": 1000, "used": 400}]},
            f"{base}/nodes/localhost/tasks": {"data": [
                {"worker_id": "main:vm/101", "starttime": NOW - 3600, "endtime": NOW - 3500, "status": "connection error: broken pipe"},
                {"worker_id": "main:vm/100", "starttime": NOW - 3600, "endtime": NOW - 3500, "status": "OK"},
                {"worker_id": "main:host/srv\\x2dweb", "starttime": NOW - 100, "endtime": NOW - 50, "status": "no space left"}]},
            f"{base}/admin/datastore/main/namespace": {"data": [{"ns": ""}, {"ns": "lab"}]},
            f"{base}/admin/datastore/main/groups": {"data": [
                {"backup-type": "vm", "backup-id": "100", "last-backup": NOW - 3600, "backup-count": 14, "comment": "web"},
                {"backup-type": "vm", "backup-id": "101", "last-backup": NOW - 90000, "backup-count": 14},
                {"backup-type": "host", "backup-id": "srv-web", "last-backup": NOW - 90000, "backup-count": 3},
                {"backup-type": "ct", "backup-id": "200", "last-backup": NOW - 20 * 86400, "backup-count": 2}]},
            f"{base}/admin/datastore/main/groups?ns=lab": {"data": [{"backup-type": "vm", "backup-id": "900", "last-backup": NOW - 60, "backup-count": 1}]}}
        c = B.PBS(self.url, "ro@pbs!nc", "tok")
        c.poll()
        self.assertTrue(c.state["up"], c.state["error"])
        self.assertEqual({j["name"]: j["result"] for j in c.state["jobs"]},
                         {"vm/100 · web": "ok", "vm/101": "failed", "host/srv-web": "failed", "ct/200": "late", "vm/900": "ok"})
        self.assertEqual(c.state["stores"][0]["pct"], 40)
        self.assertTrue(all(m == "GET" for m, *_ in Fake.calls))

    def test_refused(self):
        c = B.PBS(self.url, "ro@pbs!nc", "wrong")
        c.poll()
        self.assertIn("PBS_TOKEN_SECRET", c.state["error"])


class ProxmoxVE(unittest.TestCase):
    def test_vzdump(self):
        t = lambda vmid, ago, status, **kw: dict({"id": vmid, "starttime": NOW - ago, "endtime": NOW - ago + 60, "status": status}, **kw)
        answers = {"/nodes/pve1/tasks": [t("", 3600, "OK"), t("", 90000, "job errors"), t("100", 7200, "job errors"), t("100", 90000, "OK"), t("101", 600, "WARNINGS: 1"),
                                         {"id": "102", "starttime": NOW - 60}, t("102", 90000, "OK"), t("103", 60 * 86400, "job errors")],
                   "/cluster/backup-info/not-backed-up": [{"vmid": 104, "name": "forgotten", "type": "qemu"}, {"vmid": 9000, "name": "template"}]}
        asked = []

        def get(path):
            asked.append(path)
            return answers[re.sub(r"\?.*", "", path)]
        pve = SimpleNamespace(_get=get, state={"up": True, "error": "", "hosts": [{"name": "pve1", "state": "connected"}, {"name": "pve2", "state": "disconnected"}],
                                               "vms": [{"vmid": i, "name": f"vm{i}"} for i in range(100, 105)]})
        s = B.ProxmoxBackups(pve)
        s.poll(NOW)
        self.assertEqual({j["name"]: (j["result"], j["running"]) for j in s.state["jobs"]},
                         {"vzdump pve1": ("ok", False), "vm100": ("failed", False), "vm101": ("warning", False), "vm102": ("ok", True)})
        self.assertEqual(s.state["unprotected"], [{"id": "104", "name": "vm104"}])
        v = B.view([s])
        self.assertEqual((v["sources"][0]["jobs"][0]["name"], v["count"]["failed"], v["count"]["ok"]), ("vm100", 1, 2))
        pve.state["up"] = False
        s.poll(NOW)
        self.assertEqual((s.state["up"], len(s.state["jobs"])), (False, 4))


class Dates(unittest.TestCase):
    def test_when(self):
        self.assertEqual(B.when("2026-12-21T22:00:00+01:00"), B.when("2026-12-21T21:00:00Z"))
        self.assertEqual(B.when("2026-12-21T21:00:00.1234567"), B.when("2026-12-21T21:00:00.123456Z"))
        for bad in (None, "", "yesterday", 5, "0001-01-01T00:00:00Z"):
            self.assertIsNone(B.when(bad))


if __name__ == "__main__":
    unittest.main()
