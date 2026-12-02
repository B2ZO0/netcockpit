"""Prometheus and Grafana read the cockpit with a key of their own (COCKPIT_METRICS_KEY).

/metrics lists every device (IP, MAC, name, OS) and the Grafana node graph draws the whole network: with the key, they
answer whoever presents it, and no longer every container of the host. Real Prometheus and Grafana containers are
checked against the demo cockpit in CI (stack job); these tests cover the rule, the generated files and the update."""
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "cockpit" / "app"))

import render_config  # noqa: E402
from test_agent_token import env_merge_block  # noqa: E402
from test_auth import load  # noqa: E402

KEY = "Mk7pQ2rS9tUv4wXy6zAb3cDe"
BEARER = f"Bearer {KEY}"
DOCKER = "172.18.0.5"     # a container on a local Docker network (see test_auth.IP_ADDR)
LAN = "192.0.2.50"


class Rule(unittest.TestCase):
    def test_the_key_opens_metrics_and_the_node_graph(self):
        a = load(COCKPIT_METRICS_KEY=KEY)
        for path in ("/metrics", "/api/nodegraph"):
            self.assertTrue(a.allowed(path, DOCKER, None, authorization=BEARER), path)
            self.assertTrue(a.allowed(path, LAN, None, authorization=BEARER), path)           # an external Prometheus
            self.assertTrue(a.allowed(path, LAN, None, authorization=f"bearer  {KEY} "), path)

    def test_with_a_key_other_containers_no_longer_read_the_inventory(self):
        a = load(COCKPIT_METRICS_KEY=KEY)
        for path in ("/metrics", "/api/nodegraph"):
            self.assertFalse(a.allowed(path, DOCKER, None), path)
            self.assertFalse(a.allowed(path, "172.17.0.2", None), path)

    def test_wrong_or_malformed_keys_are_refused(self):
        a = load(COCKPIT_METRICS_KEY=KEY)
        for bad in (f"Bearer {KEY}x", f"Bearer {KEY.swapcase()}", f"Bearer {KEY[:-1]}", f"Basic {KEY}", KEY,
                    "Bearer ", "Bearer", "", f"Bearer {KEY}é"):
            self.assertFalse(a.allowed("/metrics", DOCKER, None, authorization=bad), repr(bad))

    def test_the_key_opens_nothing_else(self):
        a = load(COCKPIT_METRICS_KEY=KEY)
        for path in ("/api/inventory", "/api/inventory.csv", "/api/overview", "/api/agent-token", "/api/graph", "/"):
            self.assertFalse(a.allowed(path, DOCKER, None, authorization=BEARER), path)

    def test_the_key_works_through_a_reverse_proxy(self):
        # an address says nothing behind a proxy, a key does
        a = load(COCKPIT_METRICS_KEY=KEY)
        self.assertTrue(a.allowed("/metrics", "127.0.0.1", None, forwarded=True, authorization=BEARER))
        self.assertFalse(a.allowed("/metrics", "127.0.0.1", None, forwarded=True))

    def test_without_a_key_nothing_changes_for_an_install_not_updated_yet(self):
        a = load(COCKPIT_METRICS_KEY="")
        self.assertTrue(a.allowed("/metrics", DOCKER, None))
        self.assertFalse(a.allowed("/metrics", LAN, None))
        self.assertFalse(a.allowed("/metrics", LAN, None, authorization="Bearer "))      # an empty key never matches
        self.assertFalse(a.metrics_key_ok("Bearer "))

    def test_metrics_networks_still_work_next_to_the_key(self):
        a = load(COCKPIT_METRICS_KEY=KEY, COCKPIT_METRICS_NETWORKS="127.0.0.1/32")
        self.assertTrue(a.allowed("/metrics", "127.0.0.1", None))
        self.assertFalse(a.allowed("/metrics", "127.0.0.1", None, forwarded=True))

    def test_session_still_opens_metrics(self):
        a = load(COCKPIT_METRICS_KEY=KEY)
        token, _ = a.new_session()
        self.assertTrue(a.allowed("/metrics", LAN, f"nc_session={token}"))


class Server(unittest.TestCase):
    """The real request handler passes the Authorization header to the rule."""

    @classmethod
    def setUpClass(cls):
        load(COCKPIT_METRICS_KEY=KEY)
        import main
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), main.Handler)
        cls.port = cls.srv.server_address[1]
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()
        load(COCKPIT_AUTH="off")

    def get(self, path, authorization=None):
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}",
                                     headers={"Authorization": authorization} if authorization else {})
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                return r.status, r.read().decode()
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode()

    def test_prometheus_with_the_key(self):
        status, body = self.get("/metrics", BEARER)
        self.assertEqual(status, 200)
        self.assertIn("cockpit_", body)

    def test_grafana_node_graph_with_the_key(self):
        status, body = self.get("/api/nodegraph?hide_devices=1", BEARER)
        self.assertEqual(status, 200)
        self.assertIn('"nodes"', body)

    def test_without_or_with_a_wrong_key(self):
        self.assertEqual(self.get("/metrics")[0], 401)       # 127.0.0.1 is not a Docker network
        self.assertEqual(self.get("/metrics", "Bearer wrong-key-0123456789")[0], 401)
        self.assertEqual(self.get("/api/inventory", BEARER)[0], 401)


class GeneratedFiles(unittest.TestCase):
    def render(self, env_text):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        (root / ".env").write_text(env_text, encoding="utf-8")
        render_config.render(root)
        return root / "secrets" / "cockpit-metrics.key"

    def test_prometheus_key_file(self):
        f = self.render(f"AGENT_TOKEN=ci-agent-token-0123456789\nCOCKPIT_METRICS_KEY={KEY}\n")
        self.assertEqual(f.read_text(encoding="utf-8"), KEY)
        self.assertEqual(f.stat().st_mode & 0o777, 0o644)                 # read by Prometheus through a file mount
        self.assertEqual(f.parent.stat().st_mode & 0o777, 0o700)

    def test_missing_or_unsafe_keys_stop_setup(self):
        for bad in ("", "short", KEY + " x", KEY + "\nBearer", "a" * 129, "clé-avec-accent-0123456789"):
            with self.assertRaises(SystemExit, msg=repr(bad)):
                render_config.metrics_key({"COCKPIT_METRICS_KEY": bad})
        with self.assertRaises(SystemExit):
            render_config.metrics_key({})


class Wiring(unittest.TestCase):
    """Prometheus, Grafana and the cockpit all get the same key, from .env."""

    @classmethod
    def setUpClass(cls):
        cls.services = yaml.safe_load((ROOT / "docker-compose.yml").read_text(encoding="utf-8"))["services"]

    def test_prometheus_sends_the_key_file(self):
        binds = [v for v in self.services["prometheus"]["volumes"]
                 if isinstance(v, dict) and v.get("source") == "./secrets/cockpit-metrics.key"]
        self.assertEqual(len(binds), 1)
        self.assertTrue(binds[0]["read_only"])
        self.assertFalse(binds[0]["bind"]["create_host_path"])
        prom = yaml.safe_load((ROOT / "prometheus" / "prometheus.yml").read_text(encoding="utf-8"))
        job = next(j for j in prom["scrape_configs"] if j["job_name"] == "cockpit")
        self.assertEqual(job["authorization"], {"credentials_file": binds[0]["target"]})
        self.assertNotIn("credentials", job["authorization"])            # never the key itself in a tracked file

    def test_grafana_sends_the_key_only_to_the_cockpit(self):
        self.assertEqual(self.services["grafana"]["environment"]["COCKPIT_METRICS_KEY"], "${COCKPIT_METRICS_KEY:-}")
        ds = yaml.safe_load((ROOT / "grafana" / "provisioning" / "datasources" / "datasources.yml").read_text(encoding="utf-8"))
        cockpit = next(d for d in ds["datasources"] if d["uid"] == "cockpit")
        self.assertEqual(cockpit["jsonData"]["httpHeaderName1"], "Authorization")
        self.assertEqual(cockpit["secureJsonData"]["httpHeaderValue1"], "Bearer ${COCKPIT_METRICS_KEY}")
        self.assertEqual(cockpit["jsonData"]["allowedHosts"], ["http://host.docker.internal:8088"])

    def test_cockpit_knows_the_key(self):
        self.assertEqual(self.services["cockpit"]["environment"]["COCKPIT_METRICS_KEY"], "${COCKPIT_METRICS_KEY:-}")


class Update(unittest.TestCase):
    """setup.sh gives a key to new installs and to updated ones, without touching other settings."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        (self.dir / ".env.example").write_text((ROOT / ".env.example").read_text(encoding="utf-8"), encoding="utf-8")
        (self.dir / "merge.sh").write_text(env_merge_block(), encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def run_setup(self):
        subprocess.run(["bash", "merge.sh"], cwd=self.dir, check=True, capture_output=True, text=True)
        return render_config.load_env(self.dir / ".env")

    def test_new_install_gets_a_key(self):
        env = self.run_setup()
        self.assertRegex(env["COCKPIT_METRICS_KEY"], r"^[A-Za-z0-9]{24}$")
        render_config.metrics_key(env)
        self.assertNotEqual(env["COCKPIT_METRICS_KEY"], env["AGENT_TOKEN"])

    def test_update_adds_a_key_and_keeps_the_rest(self):
        (self.dir / ".env").write_text("COCKPIT_PASSWORD=kept\nCOCKPIT_METRICS_NETWORKS=127.0.0.1/32\n", encoding="utf-8")
        env = self.run_setup()
        self.assertRegex(env["COCKPIT_METRICS_KEY"], r"^[A-Za-z0-9]{24}$")
        self.assertEqual(env["COCKPIT_PASSWORD"], "kept")
        self.assertEqual(env["COCKPIT_METRICS_NETWORKS"], "127.0.0.1/32")

    def test_key_is_kept_on_later_runs(self):
        first = self.run_setup()
        self.assertEqual(self.run_setup()["COCKPIT_METRICS_KEY"], first["COCKPIT_METRICS_KEY"])


if __name__ == "__main__":
    unittest.main()
