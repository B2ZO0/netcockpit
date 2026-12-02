"""Checks, on a running stack (used by CI), that the real Prometheus and Grafana read the cockpit with its key
(COCKPIT_METRICS_KEY) and that another container of the host can no longer read it without the key.

    python3 tests/cockpit_key_check.py

Run from the NetCockpit folder (the key and the Grafana password are read from .env), with the stack started and a
cockpit listening on port 8088 with the same key and the password on, for instance the demo:
DEMO_AUTH=on COCKPIT_PASSWORD=... COCKPIT_METRICS_KEY=... python3 demo/demo.py
Not a unit test (needs the containers): unittest discovery ignores this file."""
import base64
import json
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

ENV = {}
for line in open(".env", encoding="utf-8"):
    if "=" in line and not line.startswith("#"):
        k, v = line.rstrip("\n").split("=", 1)
        ENV[k] = v
KEY = ENV["COCKPIT_METRICS_KEY"]
GRAFANA = "Basic " + base64.b64encode(f"admin:{ENV['GRAFANA_ADMIN_PASSWORD']}".encode()).decode()
OPEN = urllib.request.build_opener(urllib.request.ProxyHandler({})).open   # straight to this host, never through a proxy


def call(url, data=None, headers=None, timeout=15):
    req = urllib.request.Request(url, data=data, headers=headers or {})
    try:
        with OPEN(req, timeout=timeout) as r:
            return r.status, r.read().decode(errors="replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(errors="replace")
    except OSError as e:
        return 0, str(e)


def check(ok, what, detail=""):
    print(("ok   " if ok else "FAIL ") + what + (f"\n     {detail}" if detail and not ok else ""), flush=True)
    if not ok:
        sys.exit(1)


def from_container(*headers):
    """Reads /metrics from inside the Prometheus container, as any container of the host could."""
    cmd = ["docker", "compose", "exec", "-T", "prometheus", "wget", "-q", "-O", "-", "-T", "10"]
    for h in headers:
        cmd += ["--header", h]
    r = subprocess.run(cmd + ["http://host.docker.internal:8088/metrics"], capture_output=True, text=True)
    return r.returncode, r.stdout + r.stderr


def nodes_with_key():
    status, body = call("http://127.0.0.1:8088/api/nodegraph?hide_devices=1", headers={"Authorization": f"Bearer {KEY}"})
    try:
        return status, len(json.loads(body).get("nodes") or [])
    except ValueError:
        return status, 0


# ---------------------------------------------------------------- the cockpit itself
for _ in range(60):
    status, n = nodes_with_key()
    if status == 200 and n:
        break
    time.sleep(2)
check(status == 200 and n > 0, f"cockpit: the node graph answers with the key ({n} nodes)", f"HTTP {status}")
check(call("http://127.0.0.1:8088/metrics")[0] == 401, "cockpit: /metrics refuses a request without the key")
check(call("http://127.0.0.1:8088/api/inventory", headers={"Authorization": f"Bearer {KEY}"})[0] == 401,
      "cockpit: the key opens nothing but /metrics and the node graph")

# ---------------------------------------------------------------- another container of the host
code, out = from_container()
check(code != 0 and "401" in out, "another container without the key: refused (401)", out[-300:])
code, out = from_container(f"Authorization: Bearer {KEY}")
check(code == 0 and "cockpit_" in out, "a container with the key: /metrics answers", out[-300:])

# ---------------------------------------------------------------- the real Prometheus
health, error = "", ""
for _ in range(60):      # scrape interval 30 s
    status, body = call("http://127.0.0.1:9091/api/v1/targets?scrapePool=cockpit")
    try:
        targets = json.loads(body)["data"]["activeTargets"]
        health, error = targets[0]["health"], targets[0]["lastError"]
    except (ValueError, KeyError, IndexError):
        pass
    if health == "up":
        break
    time.sleep(3)
check(health == "up", "Prometheus scrapes the cockpit with the key (job cockpit is up)", f"health={health!r} lastError={error!r}")
status, body = call("http://127.0.0.1:9091/api/v1/query?query=" + urllib.parse.quote('count({job="cockpit", __name__=~"cockpit_.+"})'))
check(status == 200 and json.loads(body)["data"]["result"], "Prometheus stored the cockpit metrics", body[:300])

# ---------------------------------------------------------------- the real Grafana (Infinity data source, as the overview dashboard)
query = {"queries": [{"refId": "A", "datasource": {"type": "yesoreyeram-infinity-datasource", "uid": "cockpit"},
                      "type": "json", "source": "url", "format": "table", "parser": "backend",
                      "url": "http://host.docker.internal:8088/api/nodegraph?hide_devices=1",
                      "url_options": {"method": "GET", "data": ""}, "root_selector": "nodes",
                      "columns": [{"selector": "id", "text": "id", "type": "string"}]}],
         "from": "now-5m", "to": "now"}
status, body = call("http://127.0.0.1:3000/api/ds/query", data=json.dumps(query).encode(),
                    headers={"Content-Type": "application/json", "Authorization": GRAFANA})
try:
    result = json.loads(body)["results"]["A"]
    rows = sum(len((f.get("data") or {}).get("values", [[]])[0]) for f in result.get("frames", []))
except (ValueError, KeyError, IndexError, TypeError):
    result, rows = {}, 0
check(status == 200 and not result.get("error") and rows > 0,
      f"Grafana reads the node graph with the key ({rows} nodes)", f"HTTP {status}: {body[:500]}")
