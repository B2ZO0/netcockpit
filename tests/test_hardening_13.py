"""1.3 hardening: who may receive the SNMP community and answer for names, the sign-in limit behind a proxy, HTTPS, odd answers
from nmap and vCenter, pinned downloads, and a cockpit that is not root."""
import hashlib
import http.client
import importlib
import json
import os
import re
import shutil
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from unittest import mock

import yaml

ROOT = Path(__file__).resolve().parent.parent
APP = ROOT / "cockpit" / "app"
sys.path.insert(0, str(APP))
sys.path.insert(0, str(ROOT / "scripts"))
import auth  # noqa: E402
import cockpit_image  # noqa: E402
import scanner  # noqa: E402
import snmp  # noqa: E402
import tls  # noqa: E402
import vcenter  # noqa: E402


class BehindAProxy(unittest.TestCase):
    def who(self, peer, *headers, proxies="192.0.2.20/32,192.0.2.21/32"):
        with mock.patch.object(auth, "PROXIES", auth._networks(proxies)):
            return auth.client_ip(peer, list(headers))

    def test_each_person_counts_for_themselves(self):
        self.assertEqual(self.who("192.0.2.20", "198.51.100.7"), "198.51.100.7")
        self.assertEqual(self.who("192.0.2.20", "198.51.100.7, 192.0.2.21"), "198.51.100.7")      # two proxies in a row
        self.assertEqual(self.who("192.0.2.20", "198.51.100.7:51234"), "198.51.100.7")
        self.assertEqual(self.who("192.0.2.20", "[2001:db8::7]:443"), "2001:db8::7")

    def test_what_the_client_writes_is_not_believed(self):
        # the proxy appends what it saw: the rest, on the left, can be invented to dodge the limit
        self.assertEqual(self.who("192.0.2.20", "203.0.113.1, 198.51.100.7"), "198.51.100.7")
        self.assertEqual(self.who("192.0.2.20", "203.0.113.1", "198.51.100.7"), "198.51.100.7")
        self.assertEqual(self.who("198.51.100.9", "203.0.113.1"), "198.51.100.9")                  # not one of our proxies
        self.assertEqual(self.who("192.0.2.20", "203.0.113.1", proxies=""), "192.0.2.20")
        self.assertEqual(self.who("192.0.2.20", "garbage"), "192.0.2.20")
        self.assertEqual(self.who("192.0.2.20"), "192.0.2.20")


class Community(unittest.TestCase):
    def test_not_on_the_command_line_nor_in_the_environment(self):
        seen = {}

        def run(cmd, **kw):
            conf = Path(kw["env"]["SNMPCONFPATH"])
            seen.update(cmd=cmd, env=kw["env"], mode=oct(conf.stat().st_mode & 0o777), text=(conf / "snmp.conf").read_text(),
                        file=oct((conf / "snmp.conf").stat().st_mode & 0o777))
            return subprocess.CompletedProcess(cmd, 0, stdout=".1.3.6.1.2.1.1.5.0 SW-1\n", stderr="")
        with mock.patch.dict(os.environ, SNMP_COMMUNITY='s3"cr\\et'), mock.patch.object(snmp.subprocess, "run", run):
            self.assertEqual(snmp.get("192.0.2.2", 's3"cr\\et', snmp.OID["sysName"]), "SW-1")
        self.assertNotIn("cr", " ".join(seen["cmd"]))
        self.assertFalse([k for k, v in seen["env"].items() if "cr\\et" in v])
        self.assertEqual((seen["mode"], seen["file"]), ("0o700", "0o600"))
        self.assertEqual(seen["text"], 'defVersion 2c\ndefCommunity "s3\\"cr\\\\et"\n')

    def test_a_value_cannot_add_a_directive(self):
        self.assertIsNone(snmp.conf_text("public\nlogOption f /data/x"))
        with mock.patch.object(snmp.subprocess, "run") as run, self.assertLogs("cockpit.snmp", "WARNING"):
            self.assertEqual(snmp.walk("192.0.2.2", "a\nb", ".1"), {})
        run.assert_not_called()


# Who is asked over SNMP, and which DNS servers are used, on a real state file
EXPECTED = """
import json, main
from unittest import mock
asked = []
def poll(ip, comm):
    asked.append(ip)
    if ip not in ANSWER: return None
    return {"ip": ip, "name": ip, "descr": "", "oid": "", "arp": {}, "ports": [{"name": "1", "macs": [], "neighbors": NB.get(ip, [])}]}
ANSWER = {"192.0.2.2", "192.0.2.3", "192.0.2.4", "192.0.2.66"}
NB = {"192.0.2.2": [{"ip": "192.0.2.3"}, {"ip": "192.0.2.10"}, {"chassis_mac": "00:00:5e:00:53:04"}, {"ip": "8.8.8.8"}]}
main.S.poll_device = poll
main.SRC.prom = lambda q: []
out = {"first": main.SCAN["snmp_ok"], "dns": main.name_servers(), "unconfirmed": main.unconfirmed_dns()}
main.poll_snmp()
out.update(asked=list(asked), waiting=main.SNMP_STATE["waiting"], errors=main.SNMP_STATE["errors"])
asked.clear(); main.poll_snmp(); out["again"] = list(asked)
print(json.dumps(out))
"""
SWITCH = {"ports": [23], "vendor": "Cisco Systems"}


class Expected(unittest.TestCase):
    def run_it(self, state=None, **cfg):
        devices = {"192.0.2.2": SWITCH, "192.0.2.3": SWITCH, "192.0.2.4": dict(SWITCH, mac="00:00:5e:00:53:04"),
                   "192.0.2.10": {"ports": [135, 445, 3389]}, "192.0.2.66": SWITCH}      # .66: on the network, announced by nobody
        with tempfile.TemporaryDirectory() as tmp:
            conf = {"sites": [{"name": "HQ", "subnets": ["192.0.2.0/24"]}], "names": {"dns_servers": cfg.get("dns", [])},
                    "snmp": {"community": "c", "devices": cfg.get("devices", []), "try_discovered": cfg.get("discover", True)},
                    "watch": cfg.get("watch", [])}
            Path(tmp, "c.yml").write_text(yaml.safe_dump(conf))
            Path(tmp, "state.json").write_text(json.dumps(dict({"devices": devices, "dcs": ["192.0.2.11"]}, **(state or {}))))
            env = dict(os.environ, COCKPIT_CONFIG=f"{tmp}/c.yml", COCKPIT_DATA_DIR=tmp, COCKPIT_TARGETS_DIR=tmp, PYTHONPATH=str(APP))
            p = subprocess.run([sys.executable, "-c", EXPECTED], capture_output=True, text=True, env=env, timeout=60)
        self.assertEqual(p.returncode, 0, p.stderr)
        return json.loads(p.stdout)

    def test_new_install_follows_the_neighbours_of_a_declared_switch(self):
        d = self.run_it({"snmp_ok": [], "dns_ok": []}, devices=["192.0.2.2"])
        self.assertEqual(d["asked"], ["192.0.2.2", "192.0.2.3", "192.0.2.4"])       # not the server, not Internet, not .66
        self.assertEqual(d["waiting"], ["192.0.2.66"])
        self.assertEqual((d["dns"], d["unconfirmed"]), ([], ["192.0.2.11"]))

    def test_the_firewall_of_watch_is_expected(self):
        d = self.run_it({"snmp_ok": []}, watch=[{"name": "FW", "ip": "192.0.2.2", "role": "firewall"}, {"name": "S", "ip": "192.0.2.10", "role": "server"}])
        self.assertEqual(d["asked"][0], "192.0.2.2")
        self.assertNotIn("192.0.2.10", d["asked"])

    def test_an_updated_install_keeps_what_worked(self):
        d = self.run_it({"last_scan": 1000})
        self.assertIsNone(d["first"])
        self.assertEqual(sorted(d["asked"]), ["192.0.2.2", "192.0.2.3", "192.0.2.4", "192.0.2.66"])     # one last time as before
        self.assertEqual(sorted(d["again"]), sorted(d["asked"]))                                       # they answered: they stay
        self.assertEqual((d["dns"], d["unconfirmed"]), (["192.0.2.11"], []))

    def test_only_the_list_without_try_discovered(self):
        self.assertEqual(self.run_it({"last_scan": 1000}, devices=["192.0.2.3"], discover=False)["asked"], ["192.0.2.3"])

    def test_configured_dns_wins(self):
        self.assertEqual(self.run_it({"last_scan": 1000}, dns=["192.0.2.12"])["dns"], ["192.0.2.12"])

    def test_zabbix_only_looks_at_expected_devices(self):
        import zabbix
        for targets, want in ((["192.0.2.2", "192.0.2.3"], ("192.0.2.2,192.0.2.3", 0)), ([], ("127.0.0.1", 1))):
            z, calls = zabbix.Zabbix("http://127.0.0.1:9/", "pw"), []
            z.call = lambda m, p=None: calls.append((m, p)) or ([] if m.endswith(".get") else {k: ["1"] for k in ("groupids", "druleids", "actionids")})
            with mock.patch.multiple(zabbix.C, VCENTER_URL="", VCENTER_PASSWORD="", ZABBIX_GRAFANA_PASSWORD=""):
                z.configure({"snmp": {"community": "c"}, "sites": [{"subnets": ["192.0.2.0/24"]}]}, targets)
            rule = next(p for m, p in calls if m == "drule.create")
            self.assertEqual((rule["iprange"], rule["status"]), want)


class OddAnswers(unittest.TestCase):
    XML = '<nmaprun><host><status state="up"/><address addr="192.0.2.5" addrtype="ipv4"/><hostnames><hostname name="%s" type="PTR"/></hostnames></host></nmaprun>'

    def test_a_name_with_forbidden_characters_does_not_lose_the_scan(self):
        for name in ("bad\x01name", "bad&#x1;name", "bad&#0;name", "bad&#xFFFF;name", "bad&#55296;name"):
            got = scanner.parse_nmap_xml(self.XML % name)
            self.assertEqual(got["192.0.2.5"]["hostname"], "bad�name", repr(name))
        self.assertEqual(scanner.parse_nmap_xml(self.XML % "caf&#233;")["192.0.2.5"]["hostname"], "café")

    def test_bytes_that_are_not_text(self):
        self.assertIn("�", scanner._run([sys.executable, "-c", "import sys; sys.stdout.buffer.write(b'PC-\\xff\\xfe')"], 20))

    def test_one_unreadable_host_is_skipped(self):
        rows = [{"name": "esx1", "v": 1}, {"name": "esx2"}, {"name": "template", "v": None}]
        with self.assertLogs("cockpit.vcenter", "WARNING") as logs:
            self.assertEqual(vcenter._each("ESXi", rows, lambda r: r["v"]), [1])
        self.assertIn("esx2", logs.output[0])

    def test_vcenter_has_a_time_limit(self):
        src = (APP / "vcenter.py").read_text(encoding="utf-8")
        self.assertIn("httpConnectionTimeout=TIMEOUT", src)


class Hello(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        body = b"tls" if getattr(self.server, "tls", False) else b"plain"
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


@unittest.skipUnless(shutil.which("openssl"), "openssl is not installed")
class Https(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name) / "tls"

    def tearDown(self):
        self.tmp.cleanup()

    def test_certificate_is_made_once_then_renewed(self):
        cert, key = tls.ensure(self.dir, ["cockpit.example.local", "192.0.2.10", "bad name;rm"])
        self.assertEqual((oct(key.stat().st_mode & 0o777), oct(self.dir.stat().st_mode & 0o777)), ("0o600", "0o700"))
        text = subprocess.run(["openssl", "x509", "-in", str(cert), "-noout", "-text"], capture_output=True, text=True).stdout
        self.assertIn("DNS:cockpit.example.local, IP Address:192.0.2.10", text)
        self.assertNotIn("rm", text.split("Alternative Name")[1][:120])
        first = cert.read_bytes()
        tls.ensure(self.dir, ["x"])
        self.assertEqual(cert.read_bytes(), first)
        tls.ensure(self.dir, ["x"], now=time.time() + (tls.DAYS - 20) * 86400)
        self.assertNotEqual(cert.read_bytes(), first)

    def test_serves_and_survives_odd_clients(self):
        cert, key = tls.ensure(self.dir, ["localhost"])
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(cert, key)
        srv = tls.Server(("127.0.0.1", 0), Hello, ctx)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        silent = __import__("socket").create_connection(("127.0.0.1", srv.server_port))     # never speaks: must not block the others
        self.addCleanup(silent.close)
        plain = http.client.HTTPConnection("127.0.0.1", srv.server_port, timeout=10)
        with self.assertRaises((http.client.HTTPException, OSError)):
            plain.request("GET", "/")
            plain.getresponse()
        c = http.client.HTTPSConnection("localhost", srv.server_port, timeout=10, context=ssl.create_default_context(cafile=str(cert)))
        c.request("GET", "/")
        self.assertEqual(c.getresponse().read(), b"tls")

    def test_port_taken_or_off(self):
        s = __import__("socket").create_server(("0.0.0.0", 0))
        self.addCleanup(s.close)
        with self.assertLogs("cockpit.tls", "WARNING"):
            self.assertIsNone(tls.start(s.getsockname()[1], Hello, self.dir, ["localhost"]))
        self.assertEqual([tls.port(v) for v in ("8443", "0", "off", "", None, "99999", "x")], [8443, None, None, None, None, None, None])

    def test_each_port_keeps_its_own_session(self):
        # cookies ignore ports: without two names, signing in over HTTPS would lock the same browser out of port 8088
        self.assertEqual(auth.cookie_value("nc_session=a.b; nc_session_tls=c.d"), "c.d")
        # behind an HTTPS reverse proxy the browser sends both: an old cookie of port 8443 must not hide the good one
        good, _ = auth.new_session()
        self.assertEqual(auth.cookie_value(f"nc_session={good}; nc_session_tls=1.old"), good)
        self.assertEqual(auth.cookie_value(f"nc_session=1.old; nc_session_tls={good}"), good)
        self.assertEqual(auth.cookie_value("nc_session=a.b"), "a.b")


class PinnedDownloads(unittest.TestCase):
    def test_windows_agent_is_the_version_of_the_stack_and_is_checked(self):
        ps = (ROOT / "agents" / "windows" / "install.ps1").read_text(encoding="utf-8-sig")
        stack = re.search(r"grafana/alloy:\$\{ALLOY_VERSION:-v([0-9.]+)\}", (ROOT / "docker-compose.yml").read_text()).group(1)
        self.assertEqual(re.search(r'\$alloyVersion = "([0-9.]+)"', ps).group(1), stack)
        self.assertRegex(ps, r'\$alloySha256 = "[0-9a-f]{64}"')
        self.assertNotIn("releases/latest", ps)
        self.assertLess(ps.index("Get-FileHash"), ps.index("Expand-Archive"))
        self.assertTrue((ROOT / "agents" / "windows" / "install.ps1").read_bytes().startswith(b"\xef\xbb\xbf"))

    def test_the_setup_screen_gives_the_fingerprint_of_the_scripts(self):
        with mock.patch.dict(os.environ, COCKPIT_CONFIG="/nonexistent", COCKPIT_DATA_DIR=tempfile.mkdtemp()):
            main = importlib.import_module("main")
        self.assertEqual(main.agent_scripts(), {k: hashlib.sha256((ROOT / "agents" / f).read_bytes()).hexdigest()
                                                for k, f in (("linux", "linux/install.sh"), ("windows", "windows/install.ps1"))})

    @unittest.skipUnless(shutil.which("git"), "git is not installed")
    def test_a_released_version_names_its_image_by_digest(self):
        digest = "sha256:" + "a" * 64
        with tempfile.TemporaryDirectory() as tmp:
            git = lambda *a: subprocess.run(["git", "-C", tmp, "-c", "user.name=T", "-c", "user.email=t@example.local", "-c", "commit.gpgsign=false", *a],
                                            check=True, capture_output=True, text=True).stdout.strip()
            (Path(tmp) / "cockpit").mkdir()
            (Path(tmp) / "cockpit" / "x").write_text("1")
            git("init", "-q"); git("add", "-A"); git("commit", "-q", "-m", "x")
            tree = cockpit_image.cockpit_tag(tmp)
            asked = []
            get = lambda text: (lambda url: asked.append(url) or text)
            self.assertIsNone(cockpit_image.released_digest(tmp, get(f"{tree} {digest}")))        # between two versions
            self.assertEqual(asked, [])
            git("tag", "v1.3.0")
            self.assertEqual(cockpit_image.released_digest(tmp, get(f"{tree} {digest}\n")), digest)
            self.assertEqual(asked, ["https://github.com/B2ZO0/netcockpit/releases/download/v1.3.0/cockpit-image.txt"])
            for bad in ("", "<html>", f"tree-{'0' * 12} {digest}", f"{tree} {digest} evil/image"):
                self.assertIsNone(cockpit_image.released_digest(tmp, get(bad)), bad)

            def offline(url):
                raise OSError("no network")
            self.assertIsNone(cockpit_image.released_digest(tmp, offline))
            with mock.patch.object(cockpit_image, "released_digest", return_value=digest):
                self.assertEqual(cockpit_image.choose("auto", tmp), f"ghcr.io/b2zo0/netcockpit@{digest}")
                self.assertEqual(cockpit_image.choose("registry.example.local/nc", tmp), f"registry.example.local/nc:{tree}")


class NotRoot(unittest.TestCase):
    def test_the_image_starts_through_the_entrypoint(self):
        docker = (ROOT / "cockpit" / "Dockerfile").read_text()
        self.assertIn('ENTRYPOINT ["/app/entrypoint.sh"]', docker)
        sh = (ROOT / "cockpit" / "entrypoint.sh").read_text()
        self.assertIn("--bounding-set=-all,+net_raw", sh)
        self.assertIn('"$@"', sh)
        subprocess.run(["sh", "-n", str(ROOT / "cockpit" / "entrypoint.sh")], check=True)


if __name__ == "__main__":
    unittest.main()
