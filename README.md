<div align="center">

<img src="docs/images/logo.svg" width="120" alt="NetCockpit logo">

# NetCockpit

### Your whole infrastructure, live, in one cockpit.

**Network monitoring cockpit for IT teams. One command installs Prometheus, Grafana, Loki and Zabbix,<br>then shows a live map of your network, servers, VMware and Proxmox, alerts and a TV wall screen.<br>Self-hosted, read-only, secure by default.**

[![CI](https://github.com/B2ZO0/netcockpit/actions/workflows/ci.yml/badge.svg)](https://github.com/B2ZO0/netcockpit/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/B2ZO0/netcockpit?color=8a6cff&label=release)](https://github.com/B2ZO0/netcockpit/releases)
[![License: MIT](https://img.shields.io/badge/license-MIT-35d07f)](LICENSE)
[![Stars](https://img.shields.io/github/stars/B2ZO0/netcockpit?style=flat&color=d16bff)](https://github.com/B2ZO0/netcockpit/stargazers)
![Docker Compose](https://img.shields.io/badge/deploy-docker%20compose-2496ED?logo=docker&logoColor=white)
![UI: English | Français](https://img.shields.io/badge/UI-English%20%7C%20Fran%C3%A7ais-4cc9f0)
[![Mentioned in Awesome Proxmox VE](https://awesome.re/mentioned-badge.svg)](https://github.com/Corsinvest/awesome-proxmox-ve#monitoring)

**English** · [Français](README.fr.md) · [**Live demo**](https://b2zo0.github.io/netcockpit/) · [🎬 **1.3 trailer (2 min)**](https://youtu.be/V620qAUvsJo) · [📺 TV mode (2 min)](https://youtu.be/iTcVKcgcrV8) · [Run the demo](#-try-it-in-one-minute) · [Step-by-step guide](docs/getting-started.md) · [How it works](docs/how-it-works.md) · [Compared with others](docs/comparison.md) · [Docs](docs/)

<a href="https://alternativeto.net/software/netcockpit/about/?utm_source=badge&utm_medium=referral"><img src="https://alternativeto.net/static/badges/badge-wide-dark.svg" alt="NetCockpit on AlternativeTo" height="40"></a>

<a href="https://youtu.be/V620qAUvsJo"><img src="docs/images/demo.gif" alt="NetCockpit demo: overview, path between two devices, what if a switch fails, last days replayed, building in 3D, day theme" width="100%"></a>

<sub>Everything above is the built-in demo: names and IP addresses are fictitious.</sub>

</div>

---

## Why NetCockpit?

Most IT teams juggle several tools (a hypervisor console, a switch controller, a monitoring server, a spreadsheet of IP addresses), and the network map is a Visio file nobody updates. In many companies the switches and the firewall are even managed by a provider, and the internal team has **no admin access** to them.

NetCockpit **combines every source you *do* have access to**: network scan, Active Directory DNS, NetBIOS, traceroute, vCenter or ESXi, server agents, and SNMP when your switches allow it. With full access you get everything; without admin access to the network, it still works. It builds a **real, live, hierarchical map** of your infrastructure, with the problems drawn on it, and tells you in one sentence whether everything is fine.

It does not replace Prometheus, Grafana or Zabbix: it **ships them, configures them, and adds the piece they lack**, a cockpit that understands your sites, your VMware and your network without anyone drawing anything.

## ✨ Highlights

- 🗺️ **Real topology, automatically.** Internet → ISP → firewall → sites → networks → switches → servers and ESXi → VMs. No manual drawing, updated every 15 seconds.
- 🔌 **Which port is everything plugged into?** CDP/LLDP is read **through your ESXi hosts** and Linux servers, without touching the switches. Add read-only SNMP and you get the full port-by-port map.
- 🧭 **A map that answers.** The path between two devices, port by port and VLAN by VLAN. Who would be cut off if this switch failed. Last night's outages, played again on the map. A simulation: nothing is cut, nothing is changed.
- 🕸️ **VLANs, a journal, last night's backups.** Where each VLAN goes and the links set wrong on one side; what changed on the network and when; Veeam and Proxmox jobs that failed or did not run.
- 🏢 **Your building in 3D** *(beta)*. Floor by floor, room by room, with each device where it really is and the problem pointed at.
- 🏷️ **Real names, not IPs.** AD DNS, NetBIOS (Windows names and MACs even across routers), vCenter and agent names.
- 🚦 **No false alarms.** A laptop that went home is *absent* (grey), not *down*. Red is reserved for servers, VMs, hypervisors, firewalls, switches and domain controllers that stopped answering.
- 🖥️ **VMware and Proxmox at a glance.** Every host, its VMs (CPU, RAM, IPs, OS), datastores and alarms. Works with **vCenter, a standalone ESXi, or Proxmox VE** (VMs and LXC containers, *experimental*), always read-only.
- 🔔 **One alert pipeline.** Prometheus, Loki and Zabbix all go through Alertmanager to Telegram, Discord or email, grouped and de-duplicated: if the firewall dies, you get one message, not 80.
- ☕ **A morning briefing.** Every weekday at 8:00, one short message on the same channel: what is still down, what went down overnight and came back, new devices, disks and certificates that run out this week.
- 🤖 **AI diagnosis, optional.** "Explain this problem" on any device and a situation briefing, with a cloud LLM API or a **local model** (Ollama: nothing leaves your network).
- ✈️ **A real cockpit, not another admin template.** One sentence tells you how things are, the route to the Internet is drawn like the magenta line of a flight plan, and the maps use [B612](https://github.com/polarsys/b612), the typeface Airbus designed for cockpit screens. Night and day themes, English and French.
- 📦 **One command, no YAML to write.** `./setup.sh` detects your network, asks a few questions with sensible defaults, backs up your settings and starts everything. The cockpit arrives as a ready-made image (amd64 and arm64): nothing to compile. Later, `./setup.sh --update` moves to the latest published version without touching your settings or history.

## 📸 Screenshots

| Overview | Same screen, day theme, in French |
|---|---|
| ![Overview](docs/images/overview.webp) | ![Same screen, day theme, in French](docs/images/overview-day-fr.webp) |
| **Path between two devices** | **What if this switch fails?** |
| ![Path between two devices](docs/images/topology-path.webp) | ![What if this switch fails?](docs/images/topology-whatif.webp) |
| **Replay: last night's outage, on the map** | **Your building in 3D (beta)** |
| ![Replay: last night's outage, on the map](docs/images/topology-replay.webp) | ![Your building in 3D (beta)](docs/images/building.webp) |
| **VLANs, and what links them** | **Switches, port by port** |
| ![VLANs, and what links them](docs/images/vlans.webp) | ![Switches, port by port](docs/images/switches.webp) |
| **Device sheet + AI analysis** | **VMware and Proxmox** |
| ![Device sheet + AI analysis](docs/images/device-ai.webp) | ![VMware and Proxmox](docs/images/vmware.webp) |
| **Backups, UPS, NAS, printers** | **TV mode for the wall** |
| ![Backups, UPS, NAS, printers](docs/images/services.webp) | ![TV mode for the wall](docs/images/tv-mode.webp) |

The interface follows your browser language and your system theme; switch both from the left rail.

## ⚡ Try it in one minute

**No install:** open the [live demo](https://b2zo0.github.io/netcockpit/) in your browser, or watch the [2-minute trailer](https://youtu.be/V620qAUvsJo) (or the [4-minute install video](https://youtu.be/G1qtRnapp1k), in French).

The demo simulates a complete two-site network: firewall, 2 ESXi hosts, 11 VMs, switches, Wi-Fi access points, printers, IP phones, PCs and a few failures. **Nothing is scanned, no credentials needed.**

```bash
git clone https://github.com/B2ZO0/netcockpit.git && cd netcockpit
docker compose -f docker-compose.demo.yml up --build
```

Open **http://localhost:8088**. Without Docker: `pip install pyyaml requests && python demo/demo.py`.

## 🧩 Features

| Area | What you get |
|---|---|
| **Discovery** | nmap ping/ARP sweep and port fingerprinting, NetBIOS names, reverse DNS against your AD, domain controller auto-detection, traceroute to the Internet, new-device detection |
| **Topology** | Hierarchical tree with grouping, per-site filter, "problems only" mode, export to print or PDF (A4 pages per building), SVG, draw.io (beta, editable) and PNG, live status every 15 s, mini map on the overview |
| **Switches** | CDP/LLDP from ESXi (vCenter API) and Linux servers (lldpd); full map from SNMP: LLDP/CDP neighbours, MAC tables, ARP, port status, speed, traffic; or from the UniFi controller, with PoE and Wi-Fi clients |
| **VLANs** | Every VLAN with its network, gateway, ports and devices; what routes between them; links set differently at each end |
| **Path, what if, replay** | On the map: the route between two devices, who would be cut off if one failed, the outages of the last days played again |
| **Journal** | New devices, outages and returns, ports and addresses that move, for the whole network and per device |
| **Backups** | Last run of Veeam, Proxmox VE and Proxmox Backup Server jobs, alert when one fails or does not run |
| **UPS, NAS, printers** | Runtime left, volumes and disks, toner, over SNMP; one small file per family, easy to extend |
| **VMware** | Hosts, VMs, datastores, alarms, quick stats (vCenter or standalone ESXi), plus Zabbix native VMware monitoring |
| **Servers** | Grafana Alloy agent (Linux & Windows): CPU, RAM, disks, services, systemd, Windows Event Log, journald; one-line install served by the cockpit |
| **TV mode** | Full-screen view for the screen on the IT office wall: verdict, key figures, open problems, map and buildings, readable from across the room, refreshes by itself ([2-minute video, in French](https://youtu.be/iTcVKcgcrV8)) |
| **Availability** | Blackbox exporter: ICMP, TCP, HTTP(S) with certificate expiry, DNS |
| **Logs** | Loki: server logs + **syslog receiver** (UDP/TCP 514) for firewalls and switches |
| **Alerting** | ~40 ready-made rules (down, disk full or filling up, CPU/RAM, datastore, vCenter alarms, SSH brute force, disk I/O errors, OOM, saturated switch port, certificate, new device…), Alertmanager → Telegram / Discord / email |
| **Zabbix** | Auto-configured: VMware template, SNMP discovery, and every important device found by the cockpit is declared in Zabbix, grouped by site and type |
| **Grafana** | 7 provisioned dashboards: overview (with node graph), server, network & inventory, VMware, switches (SNMP), Zabbix, logs |
| **AI (optional)** | Anthropic API or any OpenAI-compatible endpoint (OpenAI, Mistral, Ollama, LM Studio…), answers in the interface language |
| **Setup screen** | A checklist that ticks itself (buildings, names, VMware, agents, notifications, Zabbix, SNMP), with what to do and commands ready to copy |
| **Interface** | English and French, night and day themes, keyboard search (`/`), works offline (no CDN, fonts bundled) |

## 🧭 How the topology is built without network access

```mermaid
flowchart LR
  subgraph Sources
    S1[nmap scan<br/>ARP · ports]
    S2[AD DNS · NetBIOS]
    S3[traceroute]
    S4[vCenter / ESXi API<br/>CDP · LLDP of host NICs]
    S5[Alloy agents + lldpd]
    S6[SNMP read-only<br/>LLDP · CDP · MAC · ARP]
    S8[UniFi controller<br/>ports · PoE · Wi-Fi]
    S7[Prometheus probes<br/>Alertmanager · Zabbix]
  end
  S1 & S2 & S3 & S4 & S5 & S6 & S8 --> M[(Unified model<br/>merge by IP · MAC · name)]
  S7 --> M
  M --> T[Hierarchical tree<br/>Internet → firewall → sites → switches → hosts → VMs]
  M --> V[Views: overview · VMware · switches · inventory · alerts]
  M --> P[Prometheus targets<br/>+ Zabbix hosts]
```

| Source | Brings | Needs |
|---|---|---|
| Scan | Every live device, open ports, vendor (MAC, local subnet) | Nothing |
| DNS / NetBIOS | Machine names, Windows MACs even on remote sites | Your DNS servers in the config |
| Traceroute | Gateway → routers → ISP → Internet | Nothing |
| vCenter / ESXi | Hosts, VMs, datastores, alarms, **switch and port of each host NIC** | A read-only account |
| Agents | Resources, logs, switch and port of physical Linux servers | One command per server |
| UniFi controller | Same for UniFi, plus PoE, access points and Wi-Fi clients, without SNMP | A local account with the View Only role |
| Veeam, Proxmox Backup Server | Result of last night's backups | An account with the Backup Viewer role, an API token with the Audit role |
| SNMP | Complete port-by-port topology, traffic, errors | A read-only community or SNMPv3 account, set on your switches (or asked from whoever manages them) |

## 🚀 Installation

**Requirements:** a Linux VM (Debian 12 / Ubuntu 24.04), **2 vCPU and 4 GB RAM minimum** (4 vCPU and 8 GB for several hundred devices), 30 GB disk minimum (60 GB recommended), Docker with the compose plugin.

```bash
curl -fsSL https://get.docker.com | sh            # if Docker is not installed
git clone https://github.com/B2ZO0/netcockpit.git && cd netcockpit
./setup.sh                                         # detects your network, asks a few questions, starts everything
```

The setup assistant detects the local network, gateway and DNS servers, then asks for your buildings (or sites), your other networks, VMware, SNMP and Telegram. Every question has a default: press Enter. Re-run it any time with `./setup.sh --configure`.

**Small machine (Raspberry Pi, small container)?** `./setup.sh --light` installs the cockpit, its scan and its map only: one container, outages checked every minute, no metrics, history or notifications. `./setup.sh --full` adds them later without reinstalling. [What you get](docs/getting-started.md#light-install).

👉 **First time? Follow the [step-by-step guide](docs/getting-started.md)**: install, buildings, VMware read-only account, Zabbix, agents, Telegram, switches (including Ubiquiti UniFi), troubleshooting. Different situation (multi-site, no AD, no VMware, provider-managed network, homelab)? See the **[scenarios](docs/scenarios.md)**. Once running, the cockpit's **Setup** screen tracks what is left to do, with commands ready to copy.

| Service | URL |
|---|---|
| **Cockpit** | `http://<host>:8088` (password shown by `./setup.sh`, `COCKPIT_PASSWORD`) |
| Grafana | `http://<host>:3000` (admin / `GRAFANA_ADMIN_PASSWORD`) |
| Zabbix | `http://<host>:8081` (Admin / `ZABBIX_ADMIN_PASSWORD`) |
| Prometheus · Loki · Alertmanager | on the host only: `127.0.0.1:9091` · `127.0.0.1:3101` · `127.0.0.1:9093` (from your workstation: `ssh -L 9091:127.0.0.1:9091 <host>`, or Grafana → Explore). Agents push to `:9090` and `:3100`, which accept nothing else; see [SECURITY.md](SECURITY.md) |

Then install the agents (the cockpit serves the scripts):

```powershell
# Windows (admin PowerShell, on the server)
Set-ExecutionPolicy -Scope Process Bypass -Force
iwr http://<host>:8088/agents/windows/install.ps1 -OutFile $env:TEMP\install.ps1 -UseBasicParsing
& $env:TEMP\install.ps1 -Server <host> -Token '<AGENT_TOKEN>'
```
```bash
# Linux
curl -fsSL http://<host>:8088/agents/linux/install.sh | sudo bash -s <host> --token '<AGENT_TOKEN>'
```

`<AGENT_TOKEN>` is the agent token shown at the end of `./setup.sh` (`AGENT_TOKEN` in `.env`): the monitoring host only accepts metrics and logs sent with it. The cockpit's "Setup" screen gives the same commands with your address.

➡️ Full guides: [Installation](docs/installation.md) · [Configuration](docs/configuration.md) · [Agents](docs/agents.md) · [Topology & data sources](docs/topology.md) · [Alerts](docs/alerts.md) · [Troubleshooting](docs/troubleshooting.md)

### Upgrading never touches your settings

```bash
./setup.sh --update       # moves to the latest published version, never to work in progress, never backwards
```

Testers can follow the main branch with `./setup.sh --update --edge` (not on a production host).

Your `.env` and `config/cockpit.yml` are **never versioned and never overwritten** (the repository only ships `config/cockpit.example.yml`), history lives in Docker volumes, and `setup.sh` copies your settings to `backups/<date>/` before every run. Details in [Upgrading](docs/installation.md#upgrading-your-settings-are-never-lost).

## 📨 If someone else manages your network

If you manage your switches and firewall yourself, these are the settings to turn on. If a provider manages them, this is what to ask for:

1. **Read-only SNMP** (v2c or v3) on switches, firewall and routers, from the monitoring host's IP: full port-by-port map, traffic and errors.
2. **Syslog forwarding** to the monitoring host, port 514.
3. **LLDP or CDP enabled** on server-facing ports.
4. Their **agreement for the internal scan** (ping and a few ports every 30 minutes), so it does not trigger their IDS.

## ❓ FAQ

**Do I need admin access to my switches or firewall?** No. Everything works without it; read-only SNMP only adds the port-by-port detail.

**Does anything leave my network?** No, unless you enable the AI feature with a cloud provider. With a local model (Ollama), nothing leaves.

**Is it heavy?** Less than you'd think. Measured in production on a company network (~230 devices across 2 buildings, 20 VMs, 8 servers with the agent), the whole stack including Zabbix uses about 1.2 GB of RAM (Prometheus and Grafana ~250 MB each, Loki ~150 MB, Zabbix ~250 MB in total, the cockpit ~60 MB) and under 5 % CPU at rest. Plan 4 GB to be comfortable, 8 GB for a large network or long retention.

**Can I run it next to other containers?** Yes. It uses ports 8088, 3000, 9090, 3100 and 514 (plus 9091, 3101 and 9093 on the host only), and 8081 and 10051 when Zabbix is enabled.

**Only VMware?** No: **Proxmox VE** is supported too (nodes, VMs, LXC containers, storages, with a read-only API token), plus any physical server with an agent. Hyper-V is on the roadmap.

> **Proxmox VE — experimental.** Checked against a simulated Proxmox API in automated tests; not yet tested on a real Proxmox server — feedback welcome. [Open an issue](https://github.com/B2ZO0/netcockpit/issues) with what works or not.

## ✅ Tested with

What NetCockpit has really met. **Runs it**: used by the maintainer on a real network. **Simulated**: checked in automated tests against a fake device or API, never on the real thing. **Not tried**: should work over the standard protocol, nobody has said so yet.

| | Status |
|---|---|
| VMware (ESXi, vCenter API) | Runs it (company network, 20 VMs) |
| Windows Server agents | Runs it (2016) |
| Linux agents | Runs it |
| Debian 12, Ubuntu 24.04 as the monitoring host | Installed from nothing on both at every change (CI) |
| Proxmox VE 7, 8, 9 | Simulated |
| Switches over SNMP v2c and v3: Cisco IOS, IOS XE and CBS, HPE Aruba CX, 2530 and 2930, Netgear, TP-Link, MikroTik, Juniper EX, D-Link | Simulated, from the makers' documentation |
| UniFi Network controller: switches, access points, ports, PoE | Simulated |
| Backups: Veeam Backup & Replication, Proxmox VE (vzdump), Proxmox Backup Server | Simulated |
| UPS (APC, standard UPS-MIB), Synology NAS, network printers over SNMP | Simulated |
| Firewalls, NAS, printers, cameras, UPS | Recognised by brand; nothing specific is read |
| Raspberry Pi, other arm64 machines | Not tried (an image exists) |

Yours is missing, or works better than this says? `./setup.sh --report` prints what was recognised (brands, versions and counts, no address, no name), and the [Works on my setup](https://github.com/B2ZO0/netcockpit/issues/new?template=works.yml) form takes 30 seconds.

## 🏗️ Architecture

```mermaid
flowchart TB
  subgraph Host["Monitoring VM (docker compose)"]
    NM["Cockpit<br/>Python · Cytoscape.js<br/>:8088"]
    GW["Agent gateway<br/>:9090 · :3100"]
    PR[Prometheus]
    AM[Alertmanager :9093]
    LK[Loki]
    BB[Blackbox exporter]
    SE[SNMP exporter]
    SY["Alloy syslog :514"]
    GF[Grafana :3000]
    ZB["Zabbix server + web :8081"]
  end
  AG["Alloy agents<br/>Linux / Windows"] -- metrics, logs --> GW
  GW --> PR & LK
  FW[Firewalls / switches] -- syslog --> SY --> LK
  NM -- writes targets --> PR
  PR --> BB & SE
  PR -- rules --> AM
  LK -- log rules --> AM
  NM -- reads --> PR & AM & LK
  NM <-- API --> ZB
  NM -- vSphere API --> VC[(vCenter / ESXi)]
  AM --> N["Telegram · Discord · Email"]
  GF --> PR & LK & ZB & NM
```

## 🔐 Security notes

- Agent pushes (9090, 3100) and syslog (514) have **no authentication**: keep them on your internal network, never expose these ports to the Internet. 9090 and 3100 accept nothing but agent pushes: metrics and logs can only be read on the monitoring host or through Grafana.
- Secrets live in `.env` (mode 600), backups in `backups/` (mode 700). vCenter/ESXi only needs a **read-only** role.
- The AI feature is **off by default**. When enabled with a cloud provider, the data of the analysed device (name, IP, alerts, log excerpts) is sent to that provider. Use a local model if that is not acceptable.

See [SECURITY.md](SECURITY.md) to report a vulnerability.

## 🗺️ Roadmap

- [x] English and French UI, night and day themes
- [x] Safe upgrades: settings never versioned, automatic backups
- [x] Password login for the cockpit
- [x] Proxmox VE (nodes, VMs, LXC, storages, experimental) and one-command update
- [ ] Connectors you switch on one by one (firewalls, NAS, more switches)
- [ ] Setup from the browser, with a guide
- [ ] Hyper-V, several vCenter / ESXi endpoints

The full plan, version by version, is in [ROADMAP.md](ROADMAP.md).

Ideas, translations and pull requests are welcome: see [CONTRIBUTING.md](CONTRIBUTING.md).

## 🙏 Credits

NetCockpit is glue and UI on top of excellent open-source projects:

- [Prometheus](https://prometheus.io), [Alertmanager](https://github.com/prometheus/alertmanager), [Blackbox exporter](https://github.com/prometheus/blackbox_exporter), [SNMP exporter](https://github.com/prometheus/snmp_exporter)
- [Grafana](https://grafana.com), [Loki](https://grafana.com/oss/loki/), [Grafana Alloy](https://grafana.com/oss/alloy/)
- [Grafana Zabbix plugin](https://github.com/grafana/grafana-zabbix) and [Infinity datasource](https://github.com/grafana/grafana-infinity-datasource)
- [Zabbix](https://www.zabbix.com)
- [Cytoscape.js](https://js.cytoscape.org) and [cytoscape-fcose](https://github.com/iVis-at-Bilkent/cytoscape.js-fcose) (iVis@Bilkent), bundled under the MIT licence in `cockpit/static/lib/`
- [B612](https://github.com/polarsys/b612) typeface by Airbus, Intactile Design and ENAC, bundled under the SIL Open Font License in `cockpit/static/lib/fonts/`
- [Nmap](https://nmap.org), [pyVmomi](https://github.com/vmware/pyvmomi), [lldpd](https://lldpd.github.io), [net-snmp](http://www.net-snmp.org)

## ⚖️ Responsible use

NetCockpit is made to watch **your own network**, or one you are allowed to monitor. It only reads (ping, ports, SNMP, APIs with read-only accounts) and never changes anything. Scanning a network without permission is illegal in most countries (in France, articles 323-1 and following of the Code pénal). Tell your security team or provider before the first scan.

## 📄 License

[MIT](LICENSE). Third-party components keep their own licences (see `cockpit/static/lib/LICENSES.txt`).

---

<div align="center">

Made by [Enzo Marechal](https://enzomarechal.fr) ([@B2ZO0](https://github.com/B2ZO0)), junior system and network administrator.

### ⭐ If NetCockpit saves you time, a star helps other admins find it.

[![Star History Chart](https://api.star-history.com/svg?repos=B2ZO0/netcockpit&type=Date)](https://star-history.com/#B2ZO0/netcockpit&Date)

</div>
