"""Sessions and the cockpit web server under hostile or careless clients."""
import json
import socket
import sys
import threading
import time
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "cockpit" / "app"))
from test_auth import load  # noqa: E402


class MachineAccess(unittest.TestCase):
    """/metrics and the Grafana node graph: open to Prometheus and Grafana (local Docker networks), not to people."""

    def test_reverse_proxy_on_this_host_does_not_open_the_inventory(self):
        a = load()
        self.assertFalse(a.allowed("/metrics", "127.0.0.1", None))

    def test_requests_relayed_by_a_proxy_need_a_session(self):
        a = load()
        for h in ("X-Forwarded-For", "Forwarded", "X-Real-IP", "X-Forwarded-Proto", "X-Forwarded-Host"):
            self.assertFalse(a.allowed("/metrics", "172.18.0.5", None, forwarded=True), h)
        self.assertTrue(a.allowed("/metrics", "172.18.0.5", None))

    def test_grafana_node_graph_works_with_login_on(self):
        a = load()
        self.assertTrue(a.allowed("/api/nodegraph", "172.18.0.5", None))
        self.assertFalse(a.allowed("/api/nodegraph", "192.0.2.50", None))
        self.assertFalse(a.allowed("/api/inventory", "172.18.0.5", None))

    def test_metrics_networks_still_open_metrics(self):
        a = load(COCKPIT_METRICS_NETWORKS="127.0.0.1/32")
        self.assertTrue(a.allowed("/metrics", "127.0.0.1", None))


class SessionEnd(unittest.TestCase):
    def test_logout_ends_the_session_for_good(self):
        a = load()
        token, _ = a.new_session()
        a.revoke(token)
        self.assertFalse(a.valid(token))

    def test_new_password_ends_older_sessions(self):
        token, _ = load(COCKPIT_PASSWORD="old-password").new_session()
        self.assertFalse(load(COCKPIT_PASSWORD="new-password").valid(token))
        self.assertTrue(load(COCKPIT_PASSWORD="old-password").valid(token))

    def test_session_key_comes_from_a_slow_password_hash(self):
        # the password only enters the session key through scrypt, never through a fast hash
        src = (Path(__file__).resolve().parent.parent / "cockpit" / "app" / "auth.py").read_text(encoding="utf-8")
        self.assertIn("hashlib.scrypt(PASSWORD.encode()", src)
        self.assertNotRegex(src, r"hmac\.new\([^)]*PASSWORD")

    def test_garbage_cookies_are_refused_without_error(self):
        a = load()
        for token in ("².ab", "1" * 40 + ".ab", "9999999999.éé", ".", "12.", "-5.ab", None, ""):
            self.assertFalse(a.valid(token), repr(token))


class Server(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.auth = load()                 # login on
        import main
        cls.main = main
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), main.Handler)
        cls.port = cls.srv.server_address[1]
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()
        load(COCKPIT_AUTH="off")

    def raw(self, request: bytes, wait=4):
        with socket.create_connection(("127.0.0.1", self.port), timeout=wait) as s:
            s.sendall(request)
            try:
                return s.recv(200).decode(errors="replace")
            except socket.timeout:
                return "TIMEOUT"

    def test_body_of_an_unauthenticated_post_is_not_read(self):
        # The request announces a body, then sends nothing: refuse at once instead of waiting for it.
        reply = self.raw(b"POST /api/rescan HTTP/1.1\r\nHost: x\r\nContent-Length: 500000\r\n\r\n")
        self.assertTrue(reply.startswith("HTTP/1.0 401"), reply)

    def test_negative_length_is_refused(self):
        reply = self.raw(b"POST /api/login HTTP/1.1\r\nHost: x\r\nContent-Length: -1\r\n\r\n")
        self.assertTrue(reply.startswith("HTTP/1.0 400"), reply)

    def test_login_body_that_is_not_an_object(self):
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}/api/login", data=b"[]", method="POST",
                                     headers={"Content-Type": "application/json"})
        with self.assertRaises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(req, timeout=5)
        self.assertEqual(e.exception.code, 401)

    def test_public_prefixes_only_open_their_own_files(self):
        # "/agents/" and "/login" are open without a session: an address that starts with them but climbs out with ".."
        # must not open anything else
        for path in ("/agents/../index.html", "/login/../core.js", "/lib/fonts/../../views.js", "/agents/./../api/overview"):
            reply = self.raw(f"GET {path} HTTP/1.1\r\nHost: x\r\n\r\n".encode())
            self.assertFalse(reply.startswith("HTTP/1.0 200"), f"{path}: {reply[:40]}")
        reply = self.raw(b"POST /agents/../api/rescan HTTP/1.1\r\nHost: x\r\nContent-Length: 2\r\n\r\n{}")
        self.assertFalse(reply.startswith("HTTP/1.0 202"), reply[:40])
        self.assertTrue(self.raw(b"GET /login HTTP/1.1\r\nHost: x\r\n\r\n").startswith("HTTP/1.0 200"))
        self.assertTrue(self.raw(b"GET /style.css HTTP/1.1\r\nHost: x\r\n\r\n").startswith("HTTP/1.0 200"))

    def test_garbage_cookie_gets_an_answer(self):
        reply = self.raw(b"GET /api/features HTTP/1.1\r\nHost: x\r\nCookie: nc_session=\xb2.ab\r\n\r\n")   # "²": a digit for isdigit()
        self.assertTrue(reply.startswith("HTTP/1.0 401"), reply)

    def test_logout_cookie_no_longer_works(self):
        def call(path, cookie=None, body=b"{}"):
            req = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}", data=body, method="POST",
                                         headers={"Content-Type": "application/json", **({"Cookie": cookie} if cookie else {})})
            try:
                with urllib.request.urlopen(req, timeout=5) as r:
                    return r.status, r.headers.get("Set-Cookie", "")
            except urllib.error.HTTPError as e:
                return e.code, ""
        status, set_cookie = call("/api/login", body=json.dumps({"password": "s3cret"}).encode())
        self.assertEqual(status, 200)
        cookie = set_cookie.split(";", 1)[0]
        self.assertEqual(call("/api/rescan", cookie)[0], 202)
        self.assertEqual(call("/api/logout", cookie)[0], 200)
        self.assertEqual(call("/api/rescan", cookie)[0], 401)

    def test_ack_needs_an_id_and_a_name_then_can_be_given_back(self):
        def call(path, cookie=None, body=b"{}"):
            req = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}", data=body, method="POST",
                                         headers={"Content-Type": "application/json", **({"Cookie": cookie} if cookie else {})})
            try:
                with urllib.request.urlopen(req, timeout=5) as r:
                    return r.status, r.headers.get("Set-Cookie", "")
            except urllib.error.HTTPError as e:
                return e.code, ""
        import tempfile
        import acks
        with tempfile.TemporaryDirectory() as d, mock.patch.object(self.main, "ACKS", acks.Acks(Path(d) / "acks.json")):
            self.assertEqual(call("/api/ack", body=json.dumps({"id": "a1", "by": "Léa"}).encode())[0], 401)
            cookie = f"{self.auth.COOKIE}={self.auth._sign(int(time.time()) + 3601)}"   # its own session (not a revoked one of the same second)
            self.assertEqual(call("/api/ack", cookie, json.dumps({"id": "a1", "by": ""}).encode())[0], 400)
            self.assertEqual(call("/api/ack", cookie, json.dumps({"id": ["a1"], "by": "Léa"}).encode())[0], 400)
            self.assertEqual(call("/api/ack", cookie, json.dumps({"id": "a1", "by": "Léa"}).encode())[0], 200)
            self.assertEqual(self.main.ACKS.annotate([{"id": "a1"}])[0]["ack"]["by"], "Léa")
            self.assertEqual(call("/api/ack", cookie, json.dumps({"id": "a1", "release": True}).encode())[0], 200)
            self.assertNotIn("ack", self.main.ACKS.annotate([{"id": "a1"}])[0])

    def test_mute_checks_the_alert_and_the_duration(self):
        def call(path, cookie=None, body=b"{}"):
            req = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}", data=body, method="POST",
                                         headers={"Content-Type": "application/json", **({"Cookie": cookie} if cookie else {})})
            try:
                with urllib.request.urlopen(req, timeout=5) as r:
                    return r.status, r.headers.get("Set-Cookie", "")
            except urllib.error.HTTPError as e:
                return e.code, ""
        import tempfile
        import acks
        live = {"alerts": [{"id": "a1", "severity": "warning"}]}
        with tempfile.TemporaryDirectory() as d, mock.patch.object(self.main, "MUTES", acks.Mutes(Path(d) / "mutes.json")), \
                mock.patch.object(self.main, "current", return_value=(None, live)):
            self.assertEqual(call("/api/mute", body=json.dumps({"id": "a1", "by": "Léa", "for": "1h"}).encode())[0], 401)
            cookie = f"{self.auth.COOKIE}={self.auth._sign(int(time.time()) + 3607)}"
            self.assertEqual(call("/api/mute", cookie, json.dumps({"id": "a1", "by": "Léa", "for": "forever"}).encode())[0], 400)
            self.assertEqual(call("/api/mute", cookie, json.dumps({"id": "a1", "by": "Léa", "for": 999999}).encode())[0], 400)
            self.assertEqual(call("/api/mute", cookie, json.dumps({"id": "gone", "by": "Léa", "for": "1h"}).encode())[0], 404)
            self.assertEqual(call("/api/mute", cookie, json.dumps({"id": "a1", "by": "Léa", "for": 90}).encode())[0], 200)
            self.assertEqual(len(self.main.MUTES.split(live["alerts"])[1]), 1)
            self.assertEqual(call("/api/mute", cookie, json.dumps({"id": "a1", "unmute": True}).encode())[0], 200)
            self.assertEqual(len(self.main.MUTES.split(live["alerts"])[1]), 0)

    def test_trusted_wall_screen_reads_but_does_not_act(self):
        old = self.auth.TRUSTED
        self.auth.TRUSTED = self.auth._networks("127.0.0.1/32")
        try:
            self.assertTrue(self.raw(b"GET /api/features HTTP/1.1\r\nHost: 127.0.0.1\r\n\r\n").startswith("HTTP/1.0 200"))
            for path in ("/api/rescan", "/api/ai/summary", "/api/ai/explain", "/api/ack", "/api/mute"):
                reply = self.raw(f"POST {path} HTTP/1.1\r\nHost: 127.0.0.1\r\nContent-Length: 2\r\n\r\n{{}}".encode())
                self.assertTrue(reply.startswith("HTTP/1.0 401"), f"{path}: {reply[:40]}")
        finally:
            self.auth.TRUSTED = old

    def test_rebinding_page_cannot_read_without_a_password(self):
        # COCKPIT_AUTH=off: a page whose own name points at the cockpit gets a clear refusal, the IP address still works
        with mock.patch.object(self.auth, "ENABLED", False):
            reply = self.raw(b"GET /api/features HTTP/1.1\r\nHost: evil.example:8088\r\n\r\n")
            self.assertTrue(reply.startswith("HTTP/1.0 421"), reply[:40])
            reply = self.raw(b"POST /api/rescan HTTP/1.1\r\nHost: evil.example:8088\r\nOrigin: http://evil.example:8088\r\n"
                             b"Content-Length: 2\r\n\r\n{}")
            self.assertTrue(reply.startswith("HTTP/1.0 421"), reply[:40])
            self.assertTrue(self.raw(b"GET / HTTP/1.1\r\nHost: evil.example\r\n\r\n").startswith("HTTP/1.0 421"))
            self.assertTrue(self.raw(b"GET /api/features HTTP/1.1\r\nHost: 127.0.0.1:8088\r\n\r\n").startswith("HTTP/1.0 200"))
            self.assertTrue(self.raw(b"GET /api/features HTTP/1.1\r\nHost: localhost\r\n\r\n").startswith("HTTP/1.0 200"))

    def test_rebinding_on_a_trusted_network_falls_back_to_the_login(self):
        with mock.patch.object(self.auth, "TRUSTED", self.auth._networks("127.0.0.1/32")):
            reply = self.raw(b"GET / HTTP/1.1\r\nHost: evil.example:8088\r\n\r\n")
            self.assertTrue(reply.startswith("HTTP/1.0 302"), reply[:40])
            self.assertTrue(self.raw(b"GET /api/features HTTP/1.1\r\nHost: evil.example\r\n\r\n").startswith("HTTP/1.0 401"))

    def test_errors_do_not_reach_the_browser(self):
        secret = "http://admin:Hunter2@10.0.0.5/sdk"
        with mock.patch.object(self.main, "features", side_effect=RuntimeError(secret)), \
                mock.patch.object(self.auth, "TRUSTED", self.auth._networks("127.0.0.1/32")), \
                self.assertLogs("cockpit", level="ERROR"):
            with socket.create_connection(("127.0.0.1", self.port), timeout=5) as s:
                s.sendall(b"GET /api/features HTTP/1.1\r\nHost: 127.0.0.1\r\nConnection: close\r\n\r\n")
                reply = b""
                while chunk := s.recv(4096):
                    reply += chunk
        reply = reply.decode(errors="replace")
        self.assertTrue(reply.startswith("HTTP/1.0 500"), reply[:40])
        self.assertNotIn("Hunter2", reply)
        self.assertNotIn("10.0.0.5", reply)

    def test_idle_connections_are_closed(self):
        self.assertTrue(0 < (self.main.Handler.timeout or 0) <= 60)
        start = time.time()
        with socket.create_connection(("127.0.0.1", self.port), timeout=90) as s:
            old, self.main.Handler.timeout = self.main.Handler.timeout, 1
            try:
                s2 = socket.create_connection(("127.0.0.1", self.port), timeout=10)
                self.assertEqual(s2.recv(10), b"")        # server gave up on the silent client
                s2.close()
            finally:
                self.main.Handler.timeout = old
        self.assertLess(time.time() - start, 10)


if __name__ == "__main__":
    unittest.main()
