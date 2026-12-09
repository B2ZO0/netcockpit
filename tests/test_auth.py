"""Tests des règles de connexion et d'accès (cockpit/app/auth.py)."""
import importlib
import json
import os
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "cockpit" / "app"))

IP_ADDR = json.dumps([
    {"ifname": "lo", "addr_info": [{"local": "127.0.0.1", "prefixlen": 8}]},
    {"ifname": "eth0", "addr_info": [{"local": "192.0.2.10", "prefixlen": 24}]},
    {"ifname": "docker0", "addr_info": [{"local": "172.17.0.1", "prefixlen": 16}]},
    {"ifname": "br-3f2a9c1d0e4b", "addr_info": [{"local": "172.18.0.1", "prefixlen": 16}]},
])


def load(**env):
    """Recharge le module avec un environnement donné (il lit ses réglages à l'import)."""
    base = {"COCKPIT_PASSWORD": "s3cret", "COCKPIT_SECRET": "k" * 64, "COCKPIT_AUTH": "on",
            "COCKPIT_TRUSTED_NETWORKS": "", "COCKPIT_METRICS_NETWORKS": "", "COCKPIT_SESSION_HOURS": "12"}
    base.update(env)
    with mock.patch.dict(os.environ, base):
        import auth
        mod = importlib.reload(auth)
    mod.docker_networks = lambda: mod._parse_docker_networks(IP_ADDR)
    return mod


class Sessions(unittest.TestCase):
    def test_new_session_is_valid(self):
        a = load()
        token, age = a.new_session()
        self.assertTrue(a.valid(token))
        self.assertEqual(age, 12 * 3600)

    def test_tampered_or_malformed_tokens_are_rejected(self):
        a = load()
        token, _ = a.new_session()
        exp, _, mac = token.partition(".")
        self.assertFalse(a.valid(f"{int(exp) + 3600}.{mac}"))   # durée rallongée à la main
        self.assertFalse(a.valid(exp + "." + "0" * len(mac)))
        for bad in (None, "", "abc", "12345", ".", "x.y"):
            self.assertFalse(a.valid(bad))

    def test_two_sign_ins_in_the_same_second_are_two_sessions(self):
        a = load()
        t1, _ = a.new_session()
        t2, _ = a.new_session()
        self.assertNotEqual(t1, t2)
        a.revoke(t1)
        self.assertFalse(a.valid(t1))
        self.assertTrue(a.valid(t2))          # se déconnecter d'un côté ne déconnecte plus l'autre
        exp, nonce, mac = t2.split(".")
        self.assertFalse(a.valid(f"{exp}.{'0' * 16}.{mac}"))    # nombre aléatoire changé à la main
        self.assertFalse(a.valid(f"{exp}.XYZ.{mac}"))

    def test_sessions_from_before_the_update_still_work(self):
        a = load()
        self.assertTrue(a.valid(a._sign(int(time.time()) + 3600)))

    def test_expired_token_is_rejected(self):
        a = load()
        self.assertFalse(a.valid(a._sign(int(time.time()) - 1)))

    def test_token_signed_with_another_secret_is_rejected(self):
        token, _ = load(COCKPIT_SECRET="a" * 64).new_session()
        self.assertFalse(load(COCKPIT_SECRET="b" * 64).valid(token))

    def test_cookie_value(self):
        a = load()
        self.assertEqual(a.cookie_value("x=1; nc_session=abc.def; y=2"), "abc.def")
        self.assertIsNone(a.cookie_value("x=1"))
        self.assertIsNone(a.cookie_value(None))


class Access(unittest.TestCase):
    def test_login_required_for_api_and_pages(self):
        a = load()
        self.assertFalse(a.allowed("/api/overview", "192.0.2.50", None))
        self.assertFalse(a.allowed("/", "192.0.2.50", None))
        token, _ = a.new_session()
        self.assertTrue(a.allowed("/api/overview", "192.0.2.50", f"nc_session={token}"))

    def test_public_paths(self):
        a = load()
        for path in ("/login", "/api/login", "/health", "/agents/linux/install.sh", "/style.css"):
            self.assertTrue(a.allowed(path, "192.0.2.50", None), path)

    def test_trusted_network_skips_login(self):
        a = load(COCKPIT_TRUSTED_NETWORKS="192.0.2.50/32, 10.0.9.0/24")
        self.assertTrue(a.allowed("/api/overview", "192.0.2.50", None))
        self.assertTrue(a.allowed("/api/overview", "10.0.9.7", None))
        self.assertFalse(a.allowed("/api/overview", "192.0.2.51", None))

    def test_trusted_network_does_not_cover_a_reverse_proxy(self):
        # the proxy sits in a trusted network: the people it relays still sign in
        a = load(COCKPIT_TRUSTED_NETWORKS="10.10.9.0/24")
        self.assertFalse(a.allowed("/api/overview", "10.10.9.20", None, forwarded=True))
        self.assertFalse(a.allowed("/", "10.10.9.20", None, forwarded=True))
        token, _ = a.new_session()
        self.assertTrue(a.allowed("/api/overview", "10.10.9.20", f"nc_session={token}", forwarded=True))
        self.assertTrue(a.allowed("/login", "10.10.9.20", None, forwarded=True))
        self.assertTrue(a.allowed("/api/overview", "10.10.9.21", None))   # the wall screen itself, direct

    def test_trusted_network_only_looks(self):
        # the wall screen reads every page, but acting (rescan, paid AI analysis) needs a session, like the agent token
        a = load(COCKPIT_TRUSTED_NETWORKS="192.0.2.50/32")
        self.assertTrue(a.allowed("/api/overview", "192.0.2.50", None))
        for path in ("/api/rescan", "/api/ai/explain", "/api/ai/summary"):
            self.assertFalse(a.allowed(path, "192.0.2.50", None, write=True), path)
        token, _ = a.new_session()
        self.assertTrue(a.allowed("/api/rescan", "192.0.2.50", f"nc_session={token}", write=True))

    def test_machine_key_does_not_open_actions(self):
        a = load(COCKPIT_METRICS_KEY="m" * 40)
        self.assertTrue(a.allowed("/metrics", "192.0.2.50", None, authorization="Bearer " + "m" * 40))
        self.assertFalse(a.allowed("/metrics", "192.0.2.50", None, authorization="Bearer " + "m" * 40, write=True))

    def test_auth_off_still_lets_everyone_act(self):
        a = load(COCKPIT_AUTH="off")
        self.assertTrue(a.allowed("/api/rescan", "192.0.2.50", None, write=True))

    def test_auth_off_opens_everything(self):
        a = load(COCKPIT_AUTH="off")
        self.assertTrue(a.allowed("/api/overview", "192.0.2.50", None))
        self.assertTrue(a.allowed("/metrics", "192.0.2.50", None))

    def test_missing_password_closes_everything_but_public_pages(self):
        a = load(COCKPIT_PASSWORD="")
        self.assertTrue(a.misconfigured())
        self.assertFalse(a.allowed("/api/overview", "192.0.2.50", None))
        self.assertFalse(a.allowed("/api/login", "192.0.2.50", None))
        self.assertTrue(a.allowed("/login", "192.0.2.50", None))
        self.assertFalse(a.allowed("/metrics", "192.0.2.50", None))


class HostNames(unittest.TestCase):
    """DNS rebinding: a web page points its own name at the cockpit's address to read it from a browser of the network.
    Without a session, the cockpit only opens under its own names."""

    def setUp(self):
        self.a = load(COCKPIT_HOSTNAMES="supervision.example.local, http://cockpit.example.local:8088/",
                      COCKPIT_PUBLIC_URL="http://monitoring.example.local:8088")
        self.a._own["names"] = {"srv-mon", "srv-mon.example.local"}     # this machine's names, without asking DNS

    def test_host_header_parsing(self):
        a = self.a
        self.assertEqual(a.host_name("Cockpit.LAN:8088"), "cockpit.lan")
        self.assertEqual(a.host_name("[::1]:8088"), "::1")
        self.assertEqual(a.host_name("192.0.2.10"), "192.0.2.10")
        self.assertEqual(a.host_name("name.example.local."), "name.example.local")
        self.assertEqual(a.host_name("http://user:pw@name.example.local:8088/x"), "name.example.local")
        self.assertIsNone(a.host_name(""))
        self.assertIsNone(a.host_name(None))

    def test_own_names_are_known(self):
        a = self.a
        for host in ("192.0.2.10:8088", "[2001:db8::5]:8088", "localhost:8088", "LOCALHOST", "srv-mon:8088",
                     "srv-mon.example.local", "supervision.example.local:8088", "cockpit.example.local",
                     "monitoring.example.local:8088", None, ""):
            self.assertTrue(a.known_host(host), host)

    def test_other_names_are_not(self):
        a = self.a
        for host in ("evil.example:8088", "srv-mon.evil.example", "192.0.2.10.nip.io", "example.local", "mon"):
            self.assertFalse(a.known_host(host), host)

    def test_auth_off_only_answers_its_own_names(self):
        a = load(COCKPIT_AUTH="off")
        a._own["names"] = {"srv-mon"}
        self.assertTrue(a.allowed("/api/overview", "192.0.2.50", None, host="192.0.2.10:8088"))
        self.assertTrue(a.allowed("/api/overview", "192.0.2.50", None, host="srv-mon:8088"))
        self.assertFalse(a.allowed("/api/overview", "192.0.2.50", None, host="evil.example:8088"))
        self.assertFalse(a.allowed("/api/rescan", "192.0.2.50", None, write=True, host="evil.example:8088"))
        self.assertTrue(a.allowed("/login", "192.0.2.50", None, host="evil.example:8088"))       # public pages stay public

    def test_trusted_network_needs_a_known_name(self):
        a = load(COCKPIT_TRUSTED_NETWORKS="192.0.2.50/32")
        a._own["names"] = {"srv-mon"}
        self.assertTrue(a.allowed("/api/overview", "192.0.2.50", None, host="192.0.2.10:8088"))
        self.assertFalse(a.allowed("/api/overview", "192.0.2.50", None, host="evil.example:8088"))
        # a signed-in person may use any name: a rebinding page never gets the session cookie
        token, _ = a.new_session()
        self.assertTrue(a.allowed("/api/overview", "192.0.2.50", f"nc_session={token}", host="cockpit.lan:8088"))

    def test_star_accepts_any_name(self):
        a = load(COCKPIT_HOSTNAMES="*")
        self.assertTrue(a.known_host("anything.example:8088"))

    def test_machine_key_works_under_any_name(self):
        a = load(COCKPIT_METRICS_KEY="m" * 40)
        self.assertTrue(a.allowed("/metrics", "172.18.0.5", None, authorization="Bearer " + "m" * 40,
                                  host="host.docker.internal:8088"))


class Lockout(unittest.TestCase):
    def test_five_wrong_passwords_lock_the_address(self):
        a = load()
        for _ in range(5):
            self.assertEqual(a.check_password("192.0.2.70", "nope"), (False, 0))
        ok, wait = a.check_password("192.0.2.70", "s3cret")
        self.assertFalse(ok)
        self.assertGreater(wait, 0)
        self.assertEqual(a.check_password("192.0.2.71", "s3cret"), (True, 0))   # another address is not locked

    def test_failure_table_stays_bounded(self):
        # wrong passwords from a huge number of addresses (IPv6) must not grow memory without end
        a = load()
        a.FAILS_MAX = 50
        for i in range(400):
            a.check_password(f"2001:db8::{i:x}", "nope")
        self.assertLessEqual(len(a._fails), 51)
        self.assertIn("2001:db8::18f", a._fails)          # the most recent addresses are kept

    def test_stale_failures_are_forgotten(self):
        a = load()
        a.FAILS_MAX = 3
        old = time.time() - 400
        a._fails.update({f"192.0.2.{i}": [old] for i in range(1, 6)})
        a.check_password("192.0.2.99", "nope")
        self.assertEqual(set(a._fails), {"192.0.2.99"})


class Metrics(unittest.TestCase):
    def test_lan_cannot_read_metrics_without_session(self):
        a = load()
        self.assertFalse(a.allowed("/metrics", "192.0.2.50", None))
        self.assertFalse(a.allowed("/metrics", "192.0.2.10", None))   # eth0 n'est pas une interface Docker

    def test_docker_networks_can_scrape(self):
        a = load()
        for ip in ("172.17.0.2", "172.18.0.5"):
            self.assertTrue(a.allowed("/metrics", ip, None), ip)
        # a reverse proxy on the host itself connects from 127.0.0.1: no exemption (see test_http_hardening)
        self.assertFalse(a.allowed("/metrics", "127.0.0.1", None))

    def test_only_metrics_is_opened_to_docker_networks(self):
        a = load()
        self.assertFalse(a.allowed("/api/inventory", "172.18.0.5", None))

    def test_extra_metrics_networks(self):
        a = load(COCKPIT_METRICS_NETWORKS="192.0.2.10/32")
        self.assertTrue(a.allowed("/metrics", "192.0.2.10", None))
        self.assertFalse(a.allowed("/metrics", "192.0.2.11", None))

    def test_session_and_trusted_network_still_work(self):
        a = load(COCKPIT_TRUSTED_NETWORKS="192.0.2.50/32")
        self.assertTrue(a.allowed("/metrics", "192.0.2.50", None))
        token, _ = a.new_session()
        self.assertTrue(a.allowed("/metrics", "192.0.2.99", f"nc_session={token}"))

    def test_bad_ip_json_is_ignored(self):
        a = load()
        self.assertEqual(a._parse_docker_networks("not json"), [])
        self.assertEqual(a._parse_docker_networks(""), [])


class BruteForce(unittest.TestCase):
    def test_five_failures_block_the_address(self):
        a = load()
        for _ in range(5):
            self.assertEqual(a.check_password("192.0.2.66", "wrong"), (False, 0))
        ok, wait = a.check_password("192.0.2.66", "s3cret")
        self.assertFalse(ok)
        self.assertGreater(wait, 0)
        self.assertEqual(a.check_password("192.0.2.67", "s3cret"), (True, 0))   # une autre adresse n'est pas bloquée

    def test_success_resets_the_counter(self):
        a = load()
        for _ in range(4):
            a.check_password("192.0.2.70", "wrong")
        self.assertEqual(a.check_password("192.0.2.70", "s3cret"), (True, 0))
        for _ in range(4):
            self.assertEqual(a.check_password("192.0.2.70", "wrong"), (False, 0))


if __name__ == "__main__":
    unittest.main()
