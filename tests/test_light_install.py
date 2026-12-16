"""Light install (./setup.sh --light): the cockpit alone, which checks by itself who answers, and the way to the full stack and back."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import yaml

ROOT = Path(__file__).resolve().parent.parent
APP = ROOT / "cockpit" / "app"
sys.path.insert(0, str(APP))
import config as C  # noqa: E402
import probes as P  # noqa: E402
import scanner  # noqa: E402
import sources  # noqa: E402

FW = {"ip": "192.0.2.1", "node": "ip:192.0.2.1", "name": "FW", "role": "firewall", "critical": True, "alert": True}
SRV = {"ip": "192.0.2.10", "node": "ip:192.0.2.10", "name": "SRV", "role": "server", "critical": False, "alert": True}
PC = {"ip": "192.0.2.50", "node": "ip:192.0.2.50", "name": "PC", "role": "workstation", "critical": False, "alert": False}
NET1 = {"ip": "198.51.100.1", "node": "internet", "name": "A", "role": "internet", "critical": True, "alert": False}
NET2 = {"ip": "198.51.100.2", "node": "internet", "name": "B", "role": "internet", "critical": True, "alert": False}
T0 = 1_800_000_000


class Rounds(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = Path(self.dir.name) / "probes.json"
        self.up = {t["ip"] for t in (FW, SRV, PC, NET1, NET2)}
        self.targets = [FW, SRV, PC, NET1, NET2]
        self.calls = []
        self.broken = False
        self.now = T0
        self.p = self.make()

    def tearDown(self):
        self.dir.cleanup()

    def make(self):
        def reach(ips, ping_only=False):
            self.calls.append((list(ips), ping_only))
            return None if self.broken else {ip: 4.0 for ip in ips if ip in self.up}
        return P.Probes(self.path, lambda: self.targets, reach)

    def rounds(self, n):
        for _ in range(n):
            self.now += 60
            self.p.round(self.now)

    def names(self):
        return [(a["name"], a["severity"], a["keys"][0]) for a in self.p.alerts(self.now)]

    def test_everyone_answers(self):
        self.rounds(1)
        live = self.p.live(self.now)
        self.assertEqual(set(live["icmp"].values()), {1})
        self.assertEqual(live["internet"], 1)
        self.assertAlmostEqual(live["rtt"]["192.0.2.10"], 0.004)
        self.assertEqual(self.names(), [])
        self.assertEqual(self.p.internet_series(self.now), [[self.now, 4.0]])

    def test_internet_is_only_pinged(self):
        # a firewall can answer on a port in place of a remote host: TCP would hide an Internet outage
        self.rounds(1)
        self.assertEqual(self.calls, [(["192.0.2.1", "192.0.2.10", "192.0.2.50"], False), (["198.51.100.1", "198.51.100.2"], True)])

    def test_one_lost_ping_is_not_an_outage(self):
        self.rounds(1)
        self.up.clear()
        self.rounds(1)
        self.assertEqual(set(self.p.live(self.now)["icmp"].values()), {1})
        self.assertEqual(self.p.live(self.now)["internet"], 1)
        self.assertEqual(self.names(), [])

    def test_a_server_that_stops_answering_then_comes_back(self):
        self.rounds(1)
        self.up.discard(SRV["ip"])
        self.rounds(2)
        self.assertEqual(self.p.live(self.now)["icmp"][SRV["ip"]], 0)
        self.assertEqual(self.p.live(self.now)["ever_up"][SRV["ip"]], 1)
        self.assertEqual(self.names(), [])
        self.rounds(1)
        self.assertEqual(self.names(), [("EquipementInjoignable", "warning", SRV["node"])])
        self.assertEqual(self.p.alerts(self.now)[0]["since"], T0 + 120)      # the first round without an answer
        self.assertEqual(self.p.alerts(self.now)[0]["say"], {"k": "noAnswer", "name": "SRV"})
        self.up.add(SRV["ip"])
        self.rounds(1)
        self.assertEqual(self.names(), [])

    def test_a_workstation_switched_off_is_not_an_alert(self):
        self.rounds(1)
        self.up.discard(PC["ip"])
        self.rounds(5)
        self.assertEqual(self.p.live(self.now)["icmp"][PC["ip"]], 0)
        self.assertEqual(self.names(), [])

    def test_firewall_down_is_one_alert_not_one_per_device_behind(self):
        self.rounds(1)
        self.up.clear()
        self.rounds(4)
        self.assertEqual(sorted(self.names()), [("EquipementCritiqueInjoignable", "critical", FW["node"]), ("InternetCoupe", "critical", "internet")])
        self.assertEqual(self.p.live(self.now)["internet"], 0)

    def test_internet_is_cut_only_when_no_target_answers(self):
        self.rounds(1)
        self.up.discard(NET1["ip"])
        self.rounds(4)
        self.assertEqual(self.p.live(self.now)["internet"], 1)
        self.assertEqual(self.names(), [])

    def test_never_answered_is_not_down(self):
        # outgoing ping blocked by the firewall, a device that ignores everything: not an outage
        self.up = {PC["ip"]}
        self.rounds(6)
        self.assertIsNone(self.p.live(self.now)["internet"])
        self.assertEqual(self.p.internet_targets(self.now)["198.51.100.1"], (None, None))
        self.assertEqual(self.names(), [])

    def test_a_scan_that_could_not_run_changes_nothing(self):
        self.rounds(1)
        before = self.p.live(self.now)
        self.broken = True
        self.rounds(5)
        self.assertEqual(self.p.live(self.now), before)
        self.assertEqual(self.names(), [])
        self.rounds(10)                                       # too old to be trusted: the model falls back on the scan
        self.assertEqual(self.p.live(self.now), {"icmp": {}, "rtt": {}, "ever_up": {}, "internet": None})

    def test_a_restart_remembers_who_used_to_answer(self):
        self.rounds(1)
        self.up.discard(SRV["ip"])
        self.p = self.make()
        self.assertEqual(self.p.live(self.now)["icmp"], {})   # nothing asked yet since the restart
        self.rounds(3)
        self.assertEqual(self.names(), [("EquipementInjoignable", "warning", SRV["node"])])

    def test_a_damaged_file_starts_again(self):
        for text in ("", "[]", "{", '{"hosts": {"192.0.2.1": 3}, "series": []}', '{"hosts": {}, "series": [1]}'):
            self.path.write_text(text)
            self.p = self.make()
            self.rounds(1)
            self.assertEqual(self.p.live(self.now)["icmp"][FW["ip"]], 1, text)

    def test_the_file_is_not_written_every_minute(self):
        self.rounds(1)
        self.path.unlink()
        self.rounds(9)
        self.assertFalse(self.path.exists())                  # an SD card wears out
        self.rounds(1)
        self.assertTrue(self.path.exists())

    def test_a_device_that_left_is_forgotten_after_a_day(self):
        self.rounds(1)
        self.targets = [FW]
        self.rounds(1)
        self.assertIn(PC["ip"], self.p.hosts)
        self.assertNotIn(PC["ip"], self.p.live(self.now)["icmp"])
        self.now += 90000
        self.rounds(1)
        self.assertEqual(set(self.p.hosts), {FW["ip"]})


XML = """<?xml version="1.0"?><nmaprun><host><status state="up" reason="arp-response"/><address addr="192.0.2.10" addrtype="ipv4"/>
<address addr="00:00:5E:00:53:01" addrtype="mac"/><times srtt="1250" rttvar="5000" to="100000"/></host>
<host><status state="up"/><address addr="192.0.2.11" addrtype="ipv4"/></host>
<host><status state="down"/><address addr="192.0.2.12" addrtype="ipv4"/></host>%s</nmaprun>"""
DONE = '<runstats><finished time="1" exit="success"/><hosts up="2" down="1" total="3"/></runstats>'


class Nmap(unittest.TestCase):
    def ask(self, out, *args):
        with mock.patch.object(scanner, "_run", return_value=out) as run:
            return scanner.reachable(*args), run.call_args[0][0] if run.called else None

    def test_who_answers_and_how_fast(self):
        got, cmd = self.ask(XML % DONE, ["192.0.2.10", "192.0.2.11", "192.0.2.12"])
        self.assertEqual(got, {"192.0.2.10": 1.25, "192.0.2.11": None})
        self.assertIn("-sn", cmd)                             # no port scan
        self.assertEqual(cmd[-3:], ["192.0.2.10", "192.0.2.11", "192.0.2.12"])
        self.assertTrue(any(a.startswith("-PS") for a in cmd))

    def test_ping_only(self):
        _, cmd = self.ask(XML % DONE, ["198.51.100.1"], True)
        self.assertFalse(any(a.startswith(("-PS", "-PA")) for a in cmd))

    def test_not_knowing_is_not_nobody_answers(self):
        for out in ("", XML % "", XML % DONE.replace("success", "error"), "<!ENTITY x>"):
            self.assertIsNone(self.ask(out, ["192.0.2.10"])[0])


class Sources(unittest.TestCase):
    def test_nothing_is_asked_to_services_that_are_not_installed(self):
        with mock.patch.object(C, "LIGHT", True), mock.patch.object(sources, "_http") as http:
            self.assertIsNone(sources.prom("up"))
            self.assertEqual(sources.prom_map("up"), {})
            self.assertEqual(sources.prom_range("up"), [])
            self.assertIsNone(sources.alertmanager_alerts())
            self.assertFalse(sources.alertmanager_post([]))
            self.assertIsNone(sources.alertmanager_channels())
            self.assertEqual(sources.loki_logs("{}"), [])
            self.assertIsNone(sources.loki_count("x"))
            self.assertEqual(http.mock_calls, [])


# The cockpit in light mode, with a fake nmap: what the overview, the alerts and the Setup screen receive.
COCKPIT = """
import json, sys, time
import main
main.SCAN["devices"] = {ip: {"ip": ip, "mac": None, "hostname": n, "ports": p, "netbios": None, "vendor": None, "last_seen": time.time(), "first_seen": time.time()}
                        for ip, n, p in (("192.0.2.10", "srv-files", [22, 443]), ("192.0.2.50", "pc-01", [135, 445]))}
main.SCAN.update(scan_started=time.time() - 5, gateway="192.0.2.1", paths={"198.51.100.1": ["192.0.2.1"]})
up = {"192.0.2.10", "192.0.2.50", "198.51.100.1"}
main.PROBES.reach = lambda ips, ping_only=False: {ip: 3.0 for ip in ips if ip in up}
now = time.time()
main.PROBES.round(now - 240)
up.discard("192.0.2.10")
for i in (180, 120, 60):
    main.PROBES.round(now - i)
main._cache.clear(); main._cache["t"] = 0
o = main.overview()
print(json.dumps({"features": o["features"], "alerts": o["alerts"], "internet": o["internet_path"][-1], "series": len(o["internet_series"]),
                  "rows": {r["ip"]: r["status"] for r in main.M.inventory(main.current()[0])}, "setup": main.setup_status(),
                  "services": main.services()["internet"], "briefing": main.BRIEF.schedule is None,
                  "sheet": main.node_detail(o["alerts"][0]["node"])["alerts"]}, default=str))
"""


class Cockpit(unittest.TestCase):
    def test_an_outage_shows_without_prometheus(self):
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "cockpit.yml").write_text(yaml.safe_dump({
                "sites": [{"name": "HQ", "subnets": ["192.0.2.0/24"]}], "internet_targets": [{"name": "A", "ip": "198.51.100.1"}],
                "watch": [{"name": "SRV-FILES", "ip": "192.0.2.10", "role": "server"}]}))
            env = dict(os.environ, INSTALL_MODE="light", COCKPIT_CONFIG=f"{tmp}/cockpit.yml", COCKPIT_DATA_DIR=f"{tmp}/data",
                       COCKPIT_TARGETS_DIR=f"{tmp}/targets", PYTHONPATH=str(APP))
            p = subprocess.run([sys.executable, "-c", COCKPIT], capture_output=True, text=True, env=env, timeout=60)
        self.assertEqual(p.returncode, 0, p.stderr)
        d = json.loads(p.stdout)
        self.assertTrue(d["features"]["light"])
        self.assertTrue(d["setup"]["light"])
        self.assertEqual(d["rows"]["192.0.2.10"], "down")
        self.assertEqual(d["rows"]["192.0.2.50"], "up")
        self.assertEqual([(a["name"], a["source"], a["node_name"]) for a in d["alerts"]], [("EquipementCritiqueInjoignable", "NetCockpit", "SRV-FILES")])
        self.assertEqual(d["internet"]["status"], "up")
        self.assertEqual(d["series"], 4)
        self.assertEqual(d["services"], [{"name": "A", "ip": "198.51.100.1", "up": 1, "latency_ms": 3.0}])
        self.assertEqual(d["sheet"][0]["say"], {"k": "noAnswer", "name": "SRV-FILES"})     # the sheet speaks the interface's language too
        self.assertTrue(d["briefing"], "no channel to send a briefing through")


class Compose(unittest.TestCase):
    def test_only_the_cockpit_the_same_one(self):
        light = yaml.safe_load((ROOT / "docker-compose.light.yml").read_text(encoding="utf-8"))
        full = yaml.safe_load((ROOT / "docker-compose.yml").read_text(encoding="utf-8"))
        self.assertEqual(light["services"], {"cockpit": {"extends": {"file": "docker-compose.yml", "service": "cockpit"}}})
        self.assertEqual(light["name"], full["name"])         # same project: --full finds the same container and volume
        self.assertEqual(list(light["volumes"]), ["cockpit-data"])
        self.assertEqual(full["services"]["cockpit"]["environment"]["INSTALL_MODE"], "${INSTALL_MODE:-full}")
        self.assertNotIn("depends_on", full["services"]["cockpit"])


DOCKER = """#!/usr/bin/env bash
echo "$COMPOSE_FILE|$*" >> "$DOCKER_LOG"
exit 0
"""


class Setup(unittest.TestCase):
    """The real setup.sh, with a docker command that only writes down what it is asked."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name) / "netcockpit"
        files = subprocess.run(["git", "ls-files", "-co", "--exclude-standard"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.split("\n")
        for f in files:
            if f and not f.startswith(("docs/", "cockpit/static/lib/")) and (ROOT / f).is_file():
                (self.dir / f).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy(ROOT / f, self.dir / f)
        (self.dir / "config" / "cockpit.yml").write_text("sites: [{name: HQ, subnets: [192.0.2.0/24]}]\n")
        fake = Path(self.tmp.name) / "bin"
        fake.mkdir()
        (fake / "docker").write_text(DOCKER)
        (fake / "docker").chmod(0o755)
        self.log = Path(self.tmp.name) / "docker.log"
        self.env = {k: v for k, v in os.environ.items() if k != "COMPOSE_FILE"}
        self.env.update(PATH=f"{fake}:{os.environ['PATH']}", DOCKER_LOG=str(self.log), LANG="en_US.UTF-8", LANGUAGE="")

    def tearDown(self):
        self.tmp.cleanup()

    def setup(self, *args, code=0):
        self.log.write_text("")
        p = subprocess.run(["bash", "setup.sh", *args], cwd=self.dir, capture_output=True, text=True, env=self.env, timeout=60)
        self.assertEqual(p.returncode, code, p.stdout + p.stderr)
        return p.stdout

    def dotenv(self):
        return dict(line.split("=", 1) for line in (self.dir / ".env").read_text().splitlines() if "=" in line and not line.startswith("#"))

    def test_light_then_full_keeps_passwords(self):
        out = self.setup("--light")
        env = self.dotenv()
        self.assertEqual((env["INSTALL_MODE"], env["COMPOSE_FILE"], env["COMPOSE_PROFILES"], env["GRAFANA_PUBLIC_URL"]),
                         ("light", "docker-compose.light.yml", "", ""))
        self.assertEqual(env["ENABLE_ZABBIX"], "false")
        self.assertIn("./setup.sh --full", out)
        self.assertNotIn("Grafana (history)", out)
        self.assertNotIn("pull --quiet --ignore-buildable", self.log.read_text())

        self.setup()                                          # later runs stay light, without the option
        self.assertEqual(self.dotenv()["INSTALL_MODE"], "light")

        out = self.setup("--full")
        after = self.dotenv()
        self.assertEqual(after["INSTALL_MODE"], "full")
        self.assertNotIn("COMPOSE_FILE", after)
        self.assertTrue(after["GRAFANA_PUBLIC_URL"].endswith(":3000"))
        self.assertIn("Grafana (history)", out)
        for key in ("COCKPIT_PASSWORD", "COCKPIT_SECRET", "AGENT_TOKEN", "GRAFANA_ADMIN_PASSWORD", "COCKPIT_METRICS_KEY"):
            self.assertEqual(after[key], env[key])

    def test_an_existing_install_stays_complete(self):
        self.setup()
        env = (self.dir / ".env").read_text().replace("INSTALL_MODE=full\n", "")       # as before 1.3
        (self.dir / ".env").write_text(env)
        self.setup()
        after = self.dotenv()
        self.assertEqual((after["INSTALL_MODE"], after["ENABLE_ZABBIX"], after["COMPOSE_PROFILES"]), ("full", "true", "zabbix"))
        self.assertNotIn("COMPOSE_FILE", after)
        self.assertIn("up -d --remove-orphans", self.log.read_text())

    def test_full_to_light_says_what_stops(self):
        self.setup()
        out = self.setup("--light")
        self.assertIn("History and passwords are kept", out)
        self.assertEqual(self.dotenv()["ENABLE_ZABBIX"], "true")       # --full brings Zabbix back as it was
        self.assertEqual(self.dotenv()["COMPOSE_PROFILES"], "")
        self.assertNotIn("down", self.log.read_text().split())
        self.assertNotIn("volume rm", self.log.read_text())

    def test_a_compose_file_of_your_own_is_kept(self):
        self.setup()
        with open(self.dir / ".env", "a") as f:
            f.write("COMPOSE_FILE=docker-compose.yml:mine.yml\n")
        self.setup()
        self.assertEqual(self.dotenv()["COMPOSE_FILE"], "docker-compose.yml:mine.yml")

    def test_a_typo_stops_before_anything_starts(self):
        self.setup()
        (self.dir / ".env").write_text((self.dir / ".env").read_text().replace("INSTALL_MODE=full", "INSTALL_MODE=ligth"))
        out = self.setup(code=1)
        self.assertIn("light or full", out)
        self.assertNotIn("up -d", self.log.read_text())


class Assistant(unittest.TestCase):
    def run_assistant(self, *args):
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, ".env").write_text("ENABLE_ZABBIX=false\nTELEGRAM_BOT_TOKEN=\n")
            p = subprocess.run([sys.executable, str(APP / "configure.py"), "--yes", "--lang", "en", *args], cwd=tmp, stdin=subprocess.DEVNULL,
                               capture_output=True, text=True, timeout=60)
            self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
            return p.stdout

    def test_the_light_assistant_does_not_talk_about_zabbix(self):
        self.assertNotIn("Zabbix", self.run_assistant("--light"))
        self.assertIn("Zabbix", self.run_assistant())


if __name__ == "__main__":
    unittest.main()
