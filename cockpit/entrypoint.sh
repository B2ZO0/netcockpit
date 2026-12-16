#!/bin/sh
# Starts the cockpit as an ordinary user: what listens on the network is never root, even inside the container.
# The container itself starts as root, the time to hand over the volumes (an install from before 1.3 wrote them as root),
# then drops everything but NET_RAW, the raw packets nmap and traceroute need (see cap_add in docker-compose.yml).
set -eu

# started with --user, or the setup assistant, which writes config/ and .env for the person who runs setup.sh
[ "$(id -u)" = 0 ] || exec "$@"
case "$*" in *configure.py*) exec "$@" ;; esac

data=${COCKPIT_DATA_DIR:-/data}
targets=${COCKPIT_TARGETS_DIR:-/targets}
config=${COCKPIT_CONFIG:-/config/cockpit.yml}

# data/targets is a folder of the host: keep the user it belongs to, so setup.sh can still write there
uid=$(stat -c %u "$targets" 2>/dev/null || echo 0)
gid=$(stat -c %g "$targets" 2>/dev/null || echo 0)
if [ "$uid" = 0 ]; then uid=10001; gid=10001; fi
for d in "$data" "$targets"; do
  if [ -d "$d" ]; then find "$d" ! -user "$uid" -exec chown -h "$uid:$gid" {} + 2>/dev/null || true; fi
done

export HOME=/tmp NMAP_PRIVILEGED=1
as="setpriv --reuid=$uid --regid=$gid --clear-groups"
raw="--inh-caps=-all,+net_raw --ambient-caps=-all,+net_raw --bounding-set=-all,+net_raw"

# a config file only its owner can read (umask 077 on the host): the cockpit gets its own copy
if [ -f "$config" ] && ! $as test -r "$config" 2>/dev/null; then
  if install -m 400 -o "$uid" -g "$gid" "$config" /tmp/cockpit.yml 2>/dev/null; then export COCKPIT_CONFIG=/tmp/cockpit.yml; fi
fi

# shellcheck disable=SC2086
if $as $raw true 2>/dev/null; then exec $as $raw "$@"; fi
# shellcheck disable=SC2086
if $as true 2>/dev/null; then
  echo "cockpit: no NET_RAW capability, discovery will be limited (cap_add: [NET_RAW] in docker-compose.yml)" >&2
  unset NMAP_PRIVILEGED
  exec $as --inh-caps=-all "$@"
fi
echo "cockpit: this container may not change user, running as root" >&2
exec "$@"
