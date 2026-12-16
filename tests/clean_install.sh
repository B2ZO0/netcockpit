#!/usr/bin/env bash
# Used by CI, as root in a clean Debian or Ubuntu container (--privileged): the README's commands, from nothing to a cockpit that answers.
#   tests/clean_install.sh <folder with the code>
# The only network it can scan is Docker's own bridge.
set -euo pipefail
src=$1
echo "== what the README asks for"
apt-get update -qq && DEBIAN_FRONTEND=noninteractive apt-get install -y -qq curl git python3 iproute2 ca-certificates iptables > /dev/null
curl -fsSL https://get.docker.com | sh > /tmp/docker-install.log 2>&1 || { tail -30 /tmp/docker-install.log; exit 1; }
if ! docker info > /dev/null 2>&1; then      # no systemd in a container: started by hand
  dockerd > /tmp/dockerd.log 2>&1 &
  for _ in $(seq 1 60); do docker info > /dev/null 2>&1 && break; sleep 1; done
  docker info > /dev/null || { tail -30 /tmp/dockerd.log; exit 1; }
fi
git config --global --add safe.directory '*'
git clone -q "$src" /opt/netcockpit && cd /opt/netcockpit

check() {      # the cockpit answers, asks for its password and accepts it
  for _ in $(seq 1 60); do curl -fs http://127.0.0.1:8088/health > /dev/null && break; sleep 2; done
  curl -fsS http://127.0.0.1:8088/health; echo
  [ "$(curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:8088/api/overview)" = 401 ]
  pw=$(grep '^COCKPIT_PASSWORD=' .env | cut -d= -f2-)
  curl -fsS -c /tmp/jar -H 'Content-Type: application/json' -d "{\"password\": \"$pw\"}" http://127.0.0.1:8088/api/login > /dev/null
  curl -fsS -b /tmp/jar http://127.0.0.1:8088/api/setup | python3 -c 'import json,sys; d=json.load(sys.stdin); print("buildings:", d["sites"]); assert d["sites"]'
}

echo "== light install"; ./setup.sh --light --yes; check
echo "== full install"; ./setup.sh --full --yes > /tmp/full.log 2>&1 || { tail -40 /tmp/full.log; exit 1; }; check
for port in 9091/-/ready 3000/api/health; do for _ in $(seq 1 90); do curl -fs "http://127.0.0.1:$port" > /dev/null && break; sleep 2; done; curl -fsS "http://127.0.0.1:$port"; echo; done
echo "== report"; ./setup.sh --report | tee /tmp/report.md
grep -q 'compatibility report' /tmp/report.md
if sed '/^- Version/d;/^- Docker/d;/^- System/d;/github.com/d' /tmp/report.md | grep -E '([0-9]{1,3}\.){3}[0-9]{1,3}'; then echo "an address in the report"; exit 1; fi
echo "== second run changes nothing"; cp .env /tmp/env; ./setup.sh --yes > /tmp/again.log 2>&1; diff /tmp/env .env; check
