# Configuration

## `config/cockpit.yml`

Written by the setup assistant (`./setup.sh --configure`), which covers the common settings. Edit it by hand for the rest, then `docker compose restart cockpit`. Full example: [`config/cockpit.example.yml`](../config/cockpit.example.yml).

| Key | Description |
|---|---|
| `site_word` | Word shown for locations: `{ one: Building, many: Buildings }`. Default: Site / Sites. |
| `sites[]` | `name` + `subnets` (CIDR). Each site (building) is a node in the topology and a filter in the UI. Empty = the local network detected by the cockpit. |
| `scan.enabled` | Turn the active scan off (passive sources only). |
| `scan.interval_minutes` | Default 30. |
| `scan.netbios` | NetBIOS name query (UDP 137). Gives Windows names **and MACs** across routers. |
| `scan.ports` | TCP ports used to fingerprint devices (keep it short). |
| `ignore_networks` | Networks seen but that are not a building (an isolated VM, the phone network): they stay on the map and are no longer flagged as not declared. `./setup.sh --configure` asks for them. |
| `scan.exclude` | IPs never scanned (fragile or provider-owned devices). |
| `names.dns_servers` | Internal DNS used for reverse lookups. Empty = domain controllers auto-detected (ports 53+88+389). |
| `names.strip_domain` | Show `FILESRV01` instead of `filesrv01.example.local`. |
| `snmp.community` | Read-only community (or `SNMP_COMMUNITY` in `.env`). |
| `snmp.devices` | IPs of switches / firewalls / routers to poll. |
| `snmp.try_discovered` | Also poll the switches and firewalls announced over LLDP/CDP by the ESXi hosts, the Linux servers with an agent and the switches already read, and the network devices of `watch`. A device only seen by the scan never receives the community: add it to `snmp.devices` (the Setup screen lists them). |
| `traceroute_targets` | Used to discover the path to the Internet. |
| `internet_targets` | "Internet is down" = all of these stop answering. |
| `watch[]` | Critical equipment: `name`, `ip`, `role`, optional `port` (TCP check). Critical alert when down. |
| `http_checks[]` | `name`, `url`: availability, response time, HTTP code, certificate expiry. |
| `dns_checks[]` | `name`, `ip`: the DNS server must answer. |
| `overrides` | Per-IP corrections: `{ name: ..., role: ... }`. |
| `subnet_names` | Friendly names for networks. |

Roles: `firewall`, `router`, `gateway`, `switch`, `network`, `wifi`, `esxi`, `hypervisor`, `vm`, `server`, `dc`, `nas`, `windows`, `linux`, `printer`, `phone`, `camera`, `mobile`, `device`, `other`.

## `.env`

After any change: `./setup.sh`.

| Variable | Description |
|---|---|
| `PUBLIC_HOST` | IP or DNS name of the monitoring VM (links in alerts and between tools). |
| `INSTALL_MODE` | `full` (default) or `light`: cockpit, scan and map only ([Light install](getting-started.md#light-install)). Change it with `./setup.sh --light` or `./setup.sh --full`. |
| `COCKPIT_IMAGE` | `auto` (default): download the ready-made cockpit image matching your code from `ghcr.io/b2zo0/netcockpit`, build it on the host if unavailable. `build`: always build on the host. A registry mirror (`registry.example.local/netcockpit`): same automatic tag, from your registry. With a tag (`…/netcockpit:1.2`): that exact image. |
| `COCKPIT_HTTPS_PORT` | HTTPS port of the cockpit (`8443` by default, `0` for none). |
| `COCKPIT_TRUSTED_PROXIES` | Address of your reverse proxy (`192.0.2.20/32`): the sign-in limit then counts each person, not the proxy. Empty: `X-Forwarded-For` is ignored. |
| `COCKPIT_METRICS_KEY` | Key with which Prometheus and Grafana read the cockpit's `/metrics` (the whole inventory) and the node graph. Created by `./setup.sh`; other containers of the host can no longer read them without it. To change it: delete the line, then `./setup.sh`. |
| `COCKPIT_METRICS_NETWORKS` | Older way, without a key: addresses allowed to read `/metrics`, e.g. `127.0.0.1/32`. Prefer the key. |
| `RETENTION` | Prometheus retention (default `30d`). Loki retention is in `loki/loki.yml`. |
| `GRAFANA_ADMIN_PASSWORD` | Grafana `admin` password. |
| `ENABLE_ZABBIX` | `true` / `false`. Zabbix uses ~0.5 GB of RAM on a small network, more as it grows. |
| `ZABBIX_WEB_PORT`, `ZABBIX_*_PASSWORD` | Zabbix web port and generated passwords. |
| `VCENTER_URL` | `https://vcenter.example.local/sdk` **or** a standalone ESXi: `https://10.10.0.5/sdk`. |
| `VCENTER_USER`, `VCENTER_PASSWORD` | Read-only account (see below). Quote values containing `$`: `'pa$$word'`. |
| `UNIFI_URL` | UniFi Network controller: `https://192.0.2.10:8443`, or the address of a UniFi gateway or CloudKey. Empty = none. |
| `UNIFI_USER`, `UNIFI_PASSWORD` | Local account of the controller, View Only role. |
| `UNIFI_SITE` | Name of one UniFi site. Empty = every site the account can see. |
| `UNIFI_VERIFY_TLS` | `true` to check the controller's certificate (it must be signed by a known authority). |
| `VEEAM_URL` | Veeam Backup & Replication server: `https://192.0.2.20:9419`. Empty = none. |
| `VEEAM_USER`, `VEEAM_PASSWORD` | Account with the Backup Viewer role, written `DOMAIN/account`, without a second factor. |
| `PBS_URL` | Proxmox Backup Server: `https://192.0.2.21:8007`. Empty = none. |
| `PBS_TOKEN_ID`, `PBS_TOKEN_SECRET` | API token (`account@pbs!name`) with the Audit role on `/`. |
| `VEEAM_VERIFY_TLS`, `PBS_VERIFY_TLS` | `true` to check their certificate (it must be signed by a known authority). |
| `SNMP_COMMUNITY` | Read-only SNMP v2c community. |
| `SNMP_V3_USER` | Read-only SNMPv3 account, tried before the community. Empty = none. Zabbix does not use it. |
| `SNMP_V3_AUTH_PROTOCOL`, `SNMP_V3_AUTH_PASSWORD` | `MD5`, `SHA` (default), `SHA224`, `SHA256`, `SHA384`, `SHA512`. At least 8 characters. |
| `SNMP_V3_PRIV_PROTOCOL`, `SNMP_V3_PRIV_PASSWORD` | `DES`, `AES` (default), `AES192`, `AES256`; on Cisco, `AES192C`, `AES256C`. Empty password: no encryption. |
| `AI_PROVIDER` | `anthropic` (Anthropic API) or `openai` (any OpenAI-compatible API, e.g. Ollama). Empty = disabled. |
| `AI_API_KEY`, `AI_MODEL`, `AI_BASE_URL` | e.g. Ollama: `AI_PROVIDER=openai`, `AI_BASE_URL=http://10.10.0.60:11434/v1`, `AI_MODEL=llama3.1`. |
| `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` | Bot from @BotFather; chat id from `https://api.telegram.org/bot<TOKEN>/getUpdates`. |
| `DISCORD_WEBHOOK_URL` | Channel settings → Integrations → Webhooks. |
| `ALERT_EMAIL_TO`, `SMTP_*` | Email notifications. |
| `NOTIFY_INFO` | Send "info" alerts (new device, reboot…). |
| `MORNING_BRIEFING` | Time of the [morning briefing](getting-started.md#the-morning-briefing), in the `TZ` time zone (`08:00` by default, `off` for none). |
| `MORNING_BRIEFING_DAYS` | Days it is sent: 1 = Monday … 7 = Sunday (`1-5` by default, `1-7` every day). |
| `NOTIFY_LANG` | Language of the morning briefing: `fr` (default) or `en`. |

### Another Prometheus reads the cockpit

`/metrics` answers with the key `COCKPIT_METRICS_KEY` (in `.env`), sent as `Authorization: Bearer <key>`. In the other Prometheus:

```yaml
scrape_configs:
  - job_name: netcockpit
    authorization:
      credentials_file: /etc/prometheus/netcockpit.key   # a file holding the key only, readable by Prometheus
    static_configs: [{ targets: ["monitoring.example.local:8088"] }]
```

Check from that machine: `curl -s -o /dev/null -w '%{http_code}\n' -H "Authorization: Bearer <key>" http://monitoring.example.local:8088/metrics` answers `200` (`401` without the key). The key only opens `/metrics` and the node graph, nothing else of the cockpit. It travels in clear over HTTP: keep it on your internal network or behind an HTTPS reverse proxy.

### Read-only VMware account

- **vCenter**: Administration → Single Sign-On → Users → add `monitoring@vsphere.local`; on the vCenter root object: Permissions → Add → that user, role **Read-only**, **Propagate to children**.
- **Standalone ESXi** (Host Client): Manage → Security & users → Users → add `monitoring`; then right-click **Host** → Permissions → Add user → role **Read-only**, propagate.
