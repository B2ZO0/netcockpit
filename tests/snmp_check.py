"""Used by CI with the real snmpwalk and an SNMP simulator: what tests/test_switches.py checks on plain Python values goes over
the network here, in v2c and in v3, with each authentication and encryption the cockpit accepts.

  pip install snmpsim cryptography      (and the package "snmp" for snmpwalk)
  python3 tests/snmp_check.py           starts the simulator, reads every family, stops it
  python3 tests/snmp_check.py --serve DIR | --read      the two halves apart, for a cockpit in a container"""
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "cockpit" / "app"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import render_config  # noqa: E402
import snmp as S  # noqa: E402
import switch_answers as A  # noqa: E402
from test_switches import check  # noqa: E402

PORT = 11610
AUTH = ["MD5", "SHA", "SHA224", "SHA256", "SHA384", "SHA512"]
PRIV = ["DES", "AES", "AES192", "AES256", "AES192C", "AES256C"]
# the simulator names the standard key extension "BLMT" (Blumenthal) and the Cisco one without suffix
SIM_PRIV = {"DES": "DES", "AES": "AES", "AES192": "AES192BLMT", "AES256": "AES256BLMT", "AES192C": "AES192", "AES256C": "AES256"}


def accounts():
    """One SNMPv3 account per family, each with other protocols; the last two without encryption, then without any password."""
    out = {}
    for n, name in enumerate(A.FAMILIES):
        auth, priv = AUTH[n % len(AUTH)], PRIV[(n + n // len(AUTH)) % len(PRIV)]
        left = len(A.FAMILIES) - n
        out[name] = {"SNMP_V3_USER": f"ro{n}", "SNMP_V3_AUTH_PROTOCOL": auth, "SNMP_V3_PRIV_PROTOCOL": priv,
                     "SNMP_V3_AUTH_PASSWORD": "" if left == 1 else f"auth pass {n}", "SNMP_V3_PRIV_PASSWORD": "" if left <= 2 else f"priv#pass {n}"}
    return out


def serve(root):
    """One simulated switch per family: its answers under its community, and under its own SNMPv3 account."""
    cmd = ["snmpsim-command-responder", "--log-level=error", f"--cache-dir={root / 'cache'}"]
    (root / "cache").mkdir()
    if os.geteuid() == 0:                        # the simulator refuses to run as root
        cmd += ["--process-user=nobody", "--process-group=nogroup"]
        root.chmod(0o755)
        (root / "cache").chmod(0o777)
    for n, (name, env) in enumerate(accounts().items()):
        fam, d = A.FAMILIES[name], root / name
        d.mkdir()
        files = {name: fam["rows"], f"1.3.6.1.6.1.1.{n}": fam["rows"]}
        for v, rows in fam["contexts"].items():
            files[f"{name}@{v}"] = files[f"vlan-{v}"] = rows
        for f, rows in files.items():
            (d / f"{f}.snmprec").write_text(A.snmprec(rows), encoding="utf-8")
        cmd += ["--v3-engine-id=auto", f"--data-dir={d}", f"--agent-udpv4-endpoint=127.0.0.1:{PORT + n}", f"--v3-user={env['SNMP_V3_USER']}"]
        if env["SNMP_V3_AUTH_PASSWORD"]:
            cmd += [f"--v3-auth-key={env['SNMP_V3_AUTH_PASSWORD']}", f"--v3-auth-proto={env['SNMP_V3_AUTH_PROTOCOL']}"]
        if env["SNMP_V3_PRIV_PASSWORD"]:
            cmd += [f"--v3-priv-key={env['SNMP_V3_PRIV_PASSWORD']}", f"--v3-priv-proto={SIM_PRIV[env['SNMP_V3_PRIV_PROTOCOL']]}"]
    return subprocess.Popen(cmd)


class Reading(unittest.TestCase):
    def each(self, cred):
        for n, name in enumerate(A.FAMILIES):
            with self.subTest(name):
                yield name, S.poll_device(f"127.0.0.1:{PORT + n}", cred(name))

    def test_v2c(self):
        for name, d in self.each(lambda name: name):
            check(self, name, d)

    def test_v3(self):
        envs = accounts()
        for name, d in self.each(lambda name: S.v3_account(envs[name].get)):
            check(self, name, d)
            self.assertEqual(d["version"], 3)

    def test_a_wrong_password_reads_nothing(self):
        env = dict(accounts()["cisco-ios"], SNMP_V3_AUTH_PASSWORD="another password")
        self.assertIsNone(S.poll_device(f"127.0.0.1:{PORT}", S.v3_account(env.get)))


@unittest.skipUnless(os.environ.get("SNMP_EXPORTER_IMAGE"), "SNMP_EXPORTER_IMAGE: also read them with the SNMP exporter")
class Exporter(unittest.TestCase):
    """The traffic curves come from the SNMP exporter: same accounts, same answers."""
    def test_v3(self):
        auths = {name: render_config.snmp_v3(env)["v3"] for name, env in accounts().items()}
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp).chmod(0o755)
            (Path(tmp) / "auth.yml").write_text(json.dumps({"auths": auths}), encoding="utf-8")
            run = ["docker", "run", "-d", "--rm", "--network", "host", "-v", f"{tmp}:/a:ro", os.environ["SNMP_EXPORTER_IMAGE"],
                   "--config.file=/etc/snmp_exporter/snmp.yml", "--config.file=/a/auth.yml", "--web.listen-address=127.0.0.1:19116"]
            box = subprocess.run(run, capture_output=True, text=True, check=True).stdout.strip()
            try:
                for n, name in enumerate(auths):
                    url = f"http://127.0.0.1:19116/snmp?module=if_mib&auth={name}&target=127.0.0.1:{PORT + n}"
                    self.assertIn('ifOperStatus{', self.fetch(url), name)
            finally:
                subprocess.run(["docker", "stop", "-t", "1", box], capture_output=True)

    def fetch(self, url):
        for _ in range(30):
            try:
                return urllib.request.build_opener(urllib.request.ProxyHandler({})).open(url, timeout=40).read().decode()
            except urllib.error.HTTPError as e:
                return e.read().decode()
            except OSError:                      # the exporter is starting
                time.sleep(0.5)
        self.fail("the exporter does not answer")


def wait():
    end = time.time() + 60
    for n, name in enumerate(A.FAMILIES):
        while S.get(f"127.0.0.1:{PORT + n}", name, S.OID["sysName"]) is None:
            if time.time() > end:
                sys.exit(f"the simulator does not answer for {name}")
            time.sleep(0.5)


if __name__ == "__main__":
    if sys.argv[1:2] == ["--serve"]:
        sys.exit(serve(Path(sys.argv[2])).wait())
    sim, tmp = None, tempfile.TemporaryDirectory()
    if sys.argv[1:] != ["--read"]:
        sim = serve(Path(tmp.name))
    try:
        wait()
        ok = unittest.main(argv=sys.argv[:1], exit=False, verbosity=2).result.wasSuccessful()
    finally:
        if sim:
            sim.terminate()
            sim.wait()
        tmp.cleanup()
    sys.exit(not ok)
