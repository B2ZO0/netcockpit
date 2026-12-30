# Getting started, step by step

From an empty VM to a cockpit showing your buildings, your VMware and your alerts on Telegram. Allow about an hour, most of it waiting for the first scan.

> 🇫🇷 Version française : [demarrage.md](demarrage.md) · Different situation (multi-site, no AD, no VMware, homelab…)? [Scenarios](scenarios.md)
>
> In the cockpit, the **Setup** screen (the flag in the left rail) tracks your progress and gives commands ready to copy.

**Contents**

1. [Prepare the monitoring host](#1-prepare-the-monitoring-host)
2. [Install NetCockpit](#2-install-netcockpit)
3. [Answer the setup assistant](#3-answer-the-setup-assistant)
4. [Tour of the cockpit](#4-tour-of-the-cockpit)
5. [Add a building or change addressing](#5-add-a-building-or-change-addressing)
6. [Connect VMware (vCenter or standalone ESXi)](#6-connect-vmware-vcenter-or-standalone-esxi)
7. [Zabbix](#7-zabbix)
8. [Install the server agents](#8-install-the-server-agents)
9. [Get alerts on Telegram](#9-get-alerts-on-telegram)
10. [See switch ports (SNMP, Ubiquiti UniFi)](#10-see-switch-ports-snmp-ubiquiti-unifi)
11. [Upgrade without losing anything](#11-upgrade-without-losing-anything)
12. [Troubleshooting](#12-troubleshooting)

---

## 1. Prepare the monitoring host

A Debian 12 or Ubuntu 24.04 VM is enough: **2 vCPU, 4 GB RAM, 30 GB disk** minimum (60 GB recommended); 4 vCPU and 8 GB for several hundred devices. Smaller machine? See the [light install](#light-install).

It must reach **every network you want to monitor** (ping and a few ports), your **vCenter or ESXi API** (port 443), and be reachable by the agents (ports 9090 and 3100). Give it a fixed IP: it is the address you will open in your browser.

```bash
apt update && apt install -y curl git unzip python3
curl -fsSL https://get.docker.com | sh
```

> If someone else manages your network or security (a provider, a security team), tell them before the first scan: a ping and a few ports every 30 minutes, so they do not mistake it for an attack.

## 2. Install NetCockpit

```bash
cd /opt                      # or any folder you like: always keep the same one
git clone https://github.com/B2ZO0/netcockpit.git
cd netcockpit
./setup.sh
```

No git? Download the zip of the latest version from the *Releases* page, extract it and run `./setup.sh` from that folder. With git, the cockpit image is downloaded ready-made; without git, it is built on the host (a few more minutes).

`setup.sh` checks Docker, generates random passwords in `.env`, then starts the **setup assistant**.

### Light install

On a small machine (Raspberry Pi, small container) that cannot take the full stack:

```bash
./setup.sh --light
```

Only the cockpit runs: one container, one image of about 340 MB. You keep the scan, the map, the building view, the inventory, the switches (SNMP), VMware or Proxmox, the TV mode, "I'm on it" and Mute. `setup.sh` asks for 2 GB of free disk instead of 10.

Once a minute, the cockpit checks which known devices answer: ping, and a few ports for those that ignore ping. A critical device (firewall, gateway, what you put under `watch`) or the Internet link shows as down after 2 checks without an answer, a server or a switch after 3. A workstation switched off raises nothing, a device that never answered either, and a firewall down is one alert, not one per device behind it.

What you do not have: server agents (CPU, RAM, disks, logs), history in Grafana, website and DNS checks, Zabbix, the morning briefing, and **notifications**: an outage shows on the screen, no message is sent.

Want them later, on the same machine or after giving it more memory?

```bash
./setup.sh --full      # adds the rest, without reinstalling: settings, passwords and inventory stay
./setup.sh --light     # goes back; the history is kept for the next --full
```

After `--full`, run `./setup.sh --configure` for Telegram and Zabbix. The choice is kept in `.env` (`INSTALL_MODE`): `./setup.sh` and `./setup.sh --update` follow it. Not tried on a real Raspberry Pi yet: feedback welcome.

## 3. Answer the setup assistant

The assistant detects the host's network, gateway and DNS servers, then asks a few questions. The suggested value is in brackets: **press Enter to accept it**.

```text
  NetCockpit setup assistant
  Detected on this machine: network 192.168.10.0/24 · gateway 192.168.10.254 · DNS 192.168.10.11, 192.168.10.12

What do you call your locations?  1) Building  2) Site  3) Branch  [1]:
Name of the building where this machine is [Building 1]: HQ
Networks of "HQ" (comma-separated) [192.168.10.0/24]:
Add another building? Its name (Enter to finish): Warehouse
Networks of "Warehouse" (e.g. 10.20.0.0/24): 192.168.20.0/24
Add another building? Its name (Enter to finish):
Internal DNS servers (domain controllers), comma-separated [192.168.10.11, 192.168.10.12]:
Gateway / firewall address [192.168.10.254]:
VMware: vCenter or ESXi address (IP or name, Enter to skip): 192.168.10.5
Read-only user: monitoring
Password of that user (nothing is shown):
UniFi Network controller: address (Enter to skip):
Switches and firewall: read-only SNMP community, or v3 (Enter to skip):
Telegram notifications: bot token (Enter to skip):
Install Zabbix (native VMware, SNMP discovery, ~0.5 GB RAM)? y/n [y]:
```

What each answer changes:

| Question | What it is for |
|---|---|
| Building, site or branch | The word shown everywhere in the interface ("All buildings"). |
| Buildings and networks | What gets scanned, and how inventory and topology are grouped. A building can have several networks. Write a network as `192.168.20.0/24` (or `192.168.20.0`: `/24` is added). |
| Internal DNS | Machine names (Active Directory) instead of IP addresses. Leave empty if you have none: the Setup screen then suggests the domain controllers it finds, without using them until you confirm. |
| Gateway / firewall | Monitored as critical: if it goes down, everything behind it turns grey instead of firing 80 alerts. |
| VMware, UniFi, SNMP, Telegram | Optional: press Enter to skip, you can add them later. |

Then `setup.sh` starts everything and prints the addresses:

```text
  Cockpit    http://192.168.10.50:8088
  Grafana    http://192.168.10.50:3000   admin / GRAFANA_ADMIN_PASSWORD (in .env)
  Zabbix     http://192.168.10.50:8081   Admin / ZABBIX_ADMIN_PASSWORD (in .env)
```

To find a password again: `grep PASSWORD .env`.

## 4. Tour of the cockpit

Open `http://<host IP>:8088`. The first scan takes **2 to 5 minutes**.

| Screen | What you find there |
|---|---|
| Overview | One sentence saying whether all is well, the route to the Internet, a mini topology, open problems, what is coming up (disks filling up, certificates expiring), your buildings. |
| Topology | The full tree: Internet → firewall → buildings → networks → switches → servers → VMs, with the traffic moving along the links. "Problems only" for a wall screen, **Export** to print it (see below), "3D view" for the building in 3D. **Building** (beta, at the top of the screen) draws each building floor by floor (see below). |
| VMware | Every ESXi host, its VMs, datastores, alarms. |
| Switches | What is plugged into which port (through ESXi hosts, Linux servers or SNMP). |
| Inventory | Every device, filterable, CSV export. |
| Alerts | Everything that is wrong, whatever the source (Prometheus, logs, Zabbix). |
| Journal | What changed on the network and when: new devices, outages and returns, ports and addresses that move. |
| Services | Last night's backups, UPS, NAS and printers, websites and certificates, DNS, Internet. |
| TV mode | For the screen on the wall of the IT office: everything on one screen, large, no menu (see below). |

At the bottom of the left rail: the **sources light** (green = connected, red = error, with the reason), the rescan button, **Customize**, the day/night theme and the language. On a phone, the sliders button at the top opens the same choices, and the building to show.

**"I'm on it"**: each alert has this button. Your first name then shows next to it for your colleagues ("Taken by Léa · 08:12"), so two people do not work on the same outage. Click your name to give it back. It disappears by itself an hour after the alert ends.

**Mute** (bell button next to "I'm on it"): hide an alert for 1 hour, 24 hours, a time you choose or for good, for the whole team. It leaves the overview, the counters, the TV screen and the morning briefing, and waits in "Muted alerts" at the bottom of the Alerts screen, with who muted it and until when, and "Show again". If it gets worse (warning to critical), it comes back by itself. Its notifications (Telegram, Discord, e-mail) stay quiet for the same time, and start again with "Show again" or if it gets worse; if Alertmanager does not answer, the cockpit says so.

**Coming up** (overview): the disks of servers with an agent that will really be full within 30 days, the website certificates that expire within 30 days, and the virtualization storage above 80 %.

A date is only given when it can be trusted. A straight line through the curve of a disk cries wolf every night during the backup, and the day after someone copies a big file. So NetCockpit looks at the fullest moment of each day over the last 14 days, and gives a date only when:

- it has at least 3 days of history;
- at least 2 days out of 3 end fuller than the day before (steady growth, not a one-off copy);
- the growth is well above how much the disk usually moves from one day to the next;
- the last 3 days still grow (the job that filled it is not over).

A disk emptied now and then (log rotation, a purge, backups kept a few days) only gets a date when each cycle ends fuller than the one before. A disk that only started filling lately counts once each of its last 3 days ended fuller. A disk that runs away (a log stuck in a loop) shows in hours, as soon as it is fuller than at any moment of the days before and still climbing. The date is a range when the pace of the last days differs from the long trend, with the reason under it and the curve of each day.

Tested on simulated disks, 600 of each kind: no date for flat disks, nightly backups, weekly log rotations or one-off copies; the right date for steady growth. The same care went into the Prometheus alert **disk full within 24 h**: it no longer fires during nightly backups.

**Brand and system**: each device sheet shows its brand and, when SNMP says it, its system ("Cisco · IOS", "Fortinet · FortiOS", "Synology · DSM"). It comes from the network card maker and from SNMP; nothing more is queried. You can search by brand.

### The network diagram on paper

On the Topology screen, **Export**:

- **Print or PDF**: A4 landscape pages, ready for a binder or a handover. An overview (the route to the Internet, each building with its networks and what it holds), then each building: switches and hypervisors as boxes, the devices behind them in lists, with their address and their switch port when it is known. A large building takes several pages, and each one recalls where it hangs. With a building chosen at the top of the screen, only its pages. Choose "Save as PDF" in the print window for a file.
- **SVG**: the same pages in one file, sharp at any size, for a document or for Inkscape.
- **draw.io** (beta): the map as it is on screen, editable in draw.io / diagrams.net.
- **PNG**: a picture of the map as it is on screen.

The name of your organization (Customize) is printed at the top. The pages show what was seen on the network, without the state of the devices: check them before handing them over.

### Building view, floor by floor and room by room (beta)

On the Topology screen, **Building** draws each building in 3D like a doll's house, floors pulled apart: desks with their screen, tower and chair, network cabinets for the switches, server racks, printers, Wi-Fi access points on their pole, phones on the desks. The traffic runs along the cables and up between floors, and what is down glows red, with a card that says since when, on which floor, in which room and on which switch port. The building grows with what it holds. Nothing is ever changed on the network: it is only a drawing.

- **Look around**: the wheel zooms, a drag moves the view, ⟲ ⟳ turn it a quarter turn (four fixed angles, so a small PC behind a wall screen keeps up). **Click a device** for its sheet, a **switch** for its faceplate with every port, a **floor** for its plan seen from above. A device seen through the floor above can be clicked too.
- **The assistant suggests everything by itself.** Floors first: the server room gets the core switch, the servers and the firewall, then each switch that serves workstations gets its own floor, in the order of their names ("SW-FLOOR2", "SW-ETAGE2", "SW-2E" go to the 2nd floor, "SW-RDC" to the ground floor). Then rooms: a technical room (or a network closet) on each floor for its switches, firewall and servers, and one room per network with workstations. Without SNMP, a floor is a network.
- **Edit the plan** opens it seen from above, floor by floor:
  - **Arrange by network**: one room per network (VLAN) on each floor; name each one ("Accounting", "IT"…), choose its type (office, open space, meeting room, technical room) and its floor, add an address range for your servers, and the rooms are made, sized to what they hold. Phones go on the desks.
  - **Drag** a device into a room, or several at once (Shift+click, or a box drawn with the mouse). Drag a **network** from the left list onto a room: its devices on that floor go there; onto the floor, outside the rooms: it makes its own room. A device that changes network later follows the rule, not the drag.
  - **+ Room**, then move it by its name tab and resize it by its corners. In a room: its name, its type, **what goes in** (networks like `10.10.50.0/24`, ranges like `10.10.0.10 → 10.10.0.40`, the most precise wins), tidy, fit to contents, delete.
  - **Grid**: fine (50 cm), 1 m or 2 m, as you like it; kept in your browser. **Floor** W × H m, or drag the bottom-right corner, to make the floor bigger.
  - Undo and redo (Ctrl+Z, Ctrl+Y), arrows to nudge, Delete, Ctrl+A. With nothing selected: the floor's name and use, which floor each switch is on, the view angle, the order of the floors.
  - **Save** keeps it for the whole team, in `data/building.json`. **Back to the assistant's suggestion** starts again. A switch that appears later and serves several devices waits for a floor instead of landing on the wrong one.
- On the map, **3D view** opens the building.

The map stays the default view of the Topology screen; the Building button switches to it and your browser remembers the choice. A direct link: `#/topology?view=building`. On the overview, the **3D** button of each building opens it there. Once the plan is saved, the wall screen (TV mode) adds a **Building** page to its rotation, at the angle the team chose; `#/tv?page=building` pins it. A saved plan also shows on each device sheet ("Floor: Floor 1 · Accounting").

### Customize (New or Classic style)

The palette button in the left rail opens **Customize**. Everything is saved in your browser: each colleague keeps their own settings, nothing to set on the server.

- **Ready-made settings**: *Wall screen* (dark, large text, 30 s per page), *Laptop* (compact) or *Classic*, in one click. They leave your name, logo and cards alone.
- **Style**: *New* (depth, glow, the traffic moving on the map, the live NetCockpit mark) or *Classic* (the 1.2 look, exactly as it was).
- **Visual effects**: off = no motion, no glow. Off by themselves when the computer asks for less motion. A second switch turns them off on the TV screen only, for a wall screen on a small PC.
- **Accent color** (violet, blue, teal, green, orange, burgundy, rose, graphite; with orange and burgundy, "all good" stays green so that it never looks like a problem), **theme** (dark, light, automatic) and **density** (roomy or compact).
- **Your organization**: a name and a logo (200 KB at most) at the top of the screen.
- **Your first name**, for "I'm on it".
- **Overview cards**: hide the ones you do not use, and put the others in your order (drag them, or use the arrows).
- **More options**: the TV pages that turn, the time each one stays and the size of the text for a far screen; the building names shown in this browser.

If an orange box says "Networks seen but not declared yet", the cockpit met devices in a network that belongs to no building. Add it with the next step, or ignore it if it is not a building.

### TV mode (a screen on the wall)

The screen icon at the bottom of the left rail opens `http://<IP>:8088/#/tv`. At the top, always: "all good" or the number of problems, and the time. Below, the pages turn every 20 seconds:

| Page | What it shows |
|---|---|
| Overview | The key figures in very large type, open problems, each building's state |
| Servers | CPU, RAM, disk and network throughput of every server with an agent, busiest first |
| Network | Latency to the Internet over 24 h, server throughput, switches (ports up, busiest port with SNMP) |
| Alerts | The list of problems, when there are more than three |
| Map | The topology, large |

A page with no data (no agent, no switch) does not appear. Data reloads every 20 seconds, and a red banner shows if the TV loses contact with NetCockpit. Keyboard: **← →** to change page, **Space** to pause, **Esc** to leave. **Full screen** button at the bottom right (it shows when the mouse moves). The pages, their time and the text size are set in **Customize**, "More options", on the TV's own browser. Options in the address: `#/tv?every=30` for 30 seconds per page, `#/tv?page=servers` to show only one page.

So that the TV (or the mini PC plugged into it) opens it **without a password**, add its address to `.env`, then run `./setup.sh`:

```
COCKPIT_TRUSTED_NETWORKS=192.0.2.50/32
```

List only that screen's address, never a whole network: every machine in the list sees the whole cockpit without signing in (it only looks: starting a scan or an AI analysis still asks for the password). Without that line, the TV asks for the password the first time, then stays signed in for 12 hours (`COCKPIT_SESSION_HOURS`). Open it by the machine's IP address or name; if the TV uses another DNS name, add it to `.env` as well (`COCKPIT_HOSTNAMES=supervision.example.local`).

To have the screen start on TV mode by itself, launch the browser in kiosk mode when the mini PC starts:

```
# Linux (Raspberry Pi, mini PC)
chromium --kiosk --noerrdialogs --disable-infobars "http://192.0.2.10:8088/#/tv"
# Windows
"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe" --kiosk "http://192.0.2.10:8088/#/tv" --edge-kiosk-type=fullscreen
```

## 5. Add a building or change addressing

Everything goes through the assistant again:

```bash
cd /opt/netcockpit           # your installation folder
./setup.sh --configure
```

It starts from your current configuration: Enter keeps each value, you only change what changes.

**Moving to a new addressing plan** (for example from `192.168.x` to `10.x`): re-run the assistant and replace each building's networks. During the transition, list both, comma-separated (`192.168.10.0/24, 10.1.0.0/24`), then remove the old one once the move is done. Devices that no longer answer on their old address turn grey (*absent*), not red.

For fine-tuning (forced names, critical equipment, websites to watch), edit `config/cockpit.yml` by hand, then `docker compose restart cockpit`. Every option is described in [configuration.md](configuration.md).

## 6. Connect VMware (vCenter or standalone ESXi)

NetCockpit only needs a **read-only** account.

**With vCenter**: *Administration → Single Sign On → Users and Groups*, create `monitoring@vsphere.local`. Then on the inventory root: *Permissions → Add*, role **Read-only**, tick *Propagate to children*.

**With a standalone ESXi** (no vCenter), in the ESXi Host Client:

1. *Manage → Security & users → Users → Add user*: `monitoring` and a password.
2. *Host* (right-click) *→ Permissions → Add user*: `monitoring`, role **Read-only**, propagate to all children.

Then `./setup.sh --configure` and answer the VMware question with the ESXi or vCenter IP. In the cockpit the **vCenter** light turns green and the VMware screen fills within a minute.

Bonus: the cockpit reads **CDP/LLDP from the ESXi host NICs**, so it knows which switch and port each host is plugged into, without any switch access.

### Proxmox VE

> **Experimental.** Checked against a simulated Proxmox API in automated tests; not yet tested on a real Proxmox server — feedback welcome in the [issues](https://github.com/B2ZO0/netcockpit/issues).

NetCockpit reads Proxmox with a **read-only API token**: it cannot start, stop or change anything. On a Proxmox node, as root:

```bash
pveum user add netcockpit@pve
pveum acl modify / --users netcockpit@pve --roles PVEAuditor
pveum user token add netcockpit@pve cockpit --privsep 0
```

The last command shows the **token secret** only once: copy it. Then run `./setup.sh --configure`: enter the address of one node (one is enough for the whole cluster), the token ID `netcockpit@pve!cockpit` and the secret. The **Proxmox** lamp turns green and the Virtualization screen shows every node, its VMs, its LXC containers and the storages.

- **VM addresses**: for LXC containers the address is read directly. For VMs, the cockpit finds it through the MAC address seen during the network scan. No guest agent is needed.
- **VMware and Proxmox together**: both can be connected at the same time, on the same screen.
- **Certificate**: Proxmox's self-signed certificate is accepted by default. With a real certificate, set `PROXMOX_VERIFY_TLS=true` in `.env`.
- The Proxmox connector is recent: if something looks wrong on your setup, open an issue with your Proxmox version.

## 7. Zabbix

Zabbix is installed and **configured automatically**: native VMware template, SNMP discovery, and every important device found by the cockpit is declared in it, grouped by building and type (every 30 minutes).

- Address: `http://<host IP>:8081`, user `Admin`, password `ZABBIX_ADMIN_PASSWORD` in `.env`.
- On **first start** Zabbix creates its database: allow **2 to 3 minutes** before it answers. Meanwhile the Zabbix light is red, which is expected.
- If it stays red, open the sources light: the reason is shown under "Zabbix". Then see [Troubleshooting](#12-troubleshooting).
- Don't need Zabbix? Answer `n` in the assistant: you save about 0.5 GB of RAM (more on a large network) and everything else works the same.

## 8. Install the server agents

Agents report CPU, RAM, disks, services and logs. The cockpit serves the install scripts itself.

**The easy way:** in the cockpit, open **Setup** (the flag), step "Install the agent", and click **Show the token in the commands**. The commands are then complete: copy the one for your server and paste it. Otherwise, replace `<AGENT_TOKEN>` below with the token shown at the end of `./setup.sh`, without the `< >`.

**Windows** (PowerShell **as administrator**, on the server):

```powershell
Set-ExecutionPolicy -Scope Process Bypass -Force
iwr http://<host IP>:8088/agents/windows/install.ps1 -OutFile $env:TEMP\install.ps1 -UseBasicParsing
& $env:TEMP\install.ps1 -Server <host IP> -Token '<AGENT_TOKEN>'
```

**Linux**:

```bash
curl -fsSL http://<host IP>:8088/agents/linux/install.sh | sudo bash -s <host IP> --token '<AGENT_TOKEN>'
```

Replace `<AGENT_TOKEN>` with the **agent token**: it is shown at the end of `./setup.sh`, or on the monitoring host with `grep AGENT_TOKEN= .env`. The monitoring host refuses metrics and logs sent without it, so another machine on the network cannot send fake data. The "Setup" screen of the cockpit shows these commands with your address, and with a check of the script's fingerprint: prefer them. On Windows, the token is kept in `C:\ProgramData\NetCockpit`, a folder the installer gives to the Administrators group and closes to everyone but SYSTEM and administrators, even if it already existed. The token file also gets its own rights, inheriting nothing from the folder: it stays closed even if someone opens the folder again one day. On a server installed earlier, simply run the install command again to apply it.

The server shows up in "Servers with agent" within a minute. If the installer ends with "the monitoring host refuses this agent", the token is missing or wrong. Details: [agents.md](agents.md).

**Updating from a version without the token**: servers installed earlier keep working. `./setup.sh` sets `AGENT_AUTH=optional`, which also accepts agents that send no token. Reinstall the agent on each server with the commands above, then require the token: `sed -i 's/^AGENT_AUTH=.*/AGENT_AUTH=required/' .env && ./setup.sh`. The "Setup" screen reminds you as long as it is not done.

## 9. Get alerts on Telegram

1. In Telegram, message **@BotFather**: `/newbot`, pick a name. It gives you a **token** (`123456789:AA…`).
2. Send a first message to your new bot (or add it to your team group).
3. Open `https://api.telegram.org/bot<TOKEN>/getUpdates` in a browser: the number after `"chat":{"id":` is your **chat id** (negative for a group).
4. `./setup.sh --configure`, answer the Telegram questions.

Discord or email: set `DISCORD_WEBHOOK_URL` or `ALERT_EMAIL_TO` and `SMTP_*` in `.env`, then `./setup.sh`.

### The morning briefing

As soon as a channel is set, NetCockpit sends one short message on that channel every weekday at **8:00**:

- what is **still down**;
- what **went down and came back** since the previous briefing, with time and duration (Monday's briefing covers the weekend);
- the **new devices** found by the scan;
- the **disks** of servers with an agent that will be full within 7 days, at the rate they fill up;
- the **certificates** of the watched websites (`http_checks`) that expire within 7 days.

An empty section is left out; a quiet night fits in two lines.

To see it or send it right away: **Setup** screen → **Morning briefing** → *Preview it now* or *Send it now*.

To change the time, the days or the language, edit these lines in `.env`, then run `./setup.sh`:

```bash
MORNING_BRIEFING=07:45        # off = no briefing
MORNING_BRIEFING_DAYS=1-5     # 1 = Monday … 7 = Sunday; 1-7 = every day
NOTIFY_LANG=en                # or fr
```

The time is in the `TZ` time zone of `.env`. If the cockpit was stopped at that time, the briefing goes out when it starts again, up to 2 hours late; after that, it waits for the next day. The message goes through Alertmanager like the alerts: the cockpit needs no Telegram token or SMTP password.

## 10. See switch ports (SNMP, Ubiquiti UniFi)

Out of the box, the cockpit recognises switches seen by ESXi hosts (CDP/LLDP) and by Linux servers running the agent. For the **full port-by-port map** (what is plugged where, traffic, errors), it needs **read-only SNMP**:

- **Switches managed by a provider**: ask for a read-only SNMP v2c community or SNMPv3 account, allowed from the monitoring host's IP.
- **Ubiquiti UniFi**: connect the [controller](#unifi-controller) below, it works for every UniFi switch and without SNMP. Over SNMP instead: in *UniFi Network → Settings → CyberSecure → Traffic Logging*, enable **SNMP** v1/v2c and set a community (change `public`). **USW Flex and Ultra switches do not support SNMP** ([Ubiquiti documentation](https://help.ui.com/hc/en-us/articles/33502980942615-SNMP-Monitoring-in-UniFi-Network)). UniFi switches also announce their neighbours over LLDP, which the cockpit reads through the ESXi hosts. Without a UniFi gateway on the site, the page says so and the setting may not reach the switches: check with `snmpget -v2c -c 'community' switch-IP 1.3.6.1.2.1.1.5.0` (package `snmp`) before giving it to the assistant.
- **Cisco**: `snmp-server community <community> RO` (ideally with an ACL limited to the monitoring host's IP).
- **SNMPv3** (a name and passwords instead of a shared word, nothing readable on the network; often required with Cisco or Aruba): create a read-only account on the switches, then answer `v3` to the SNMP question of the assistant. It asks for the name, the authentication (SHA, SHA256…) and encryption (AES, AES256…) and their passwords, which stay in `.env`. On a Cisco Catalyst:

  ```
  snmp-server group NETCOCKPIT v3 priv
  snmp-server group NETCOCKPIT v3 priv context vlan- match prefix
  snmp-server user netcockpit NETCOCKPIT v3 auth sha <password> priv aes 128 <password>
  ```

  The second line lets NetCockpit read the MAC table of each VLAN; without it, the ports show but not what is plugged into them. With AES 192 or 256 on Cisco, choose `AES192C` or `AES256C`. If both a v3 account and a community are set, each device is asked with the v3 account first. Zabbix only uses the community.

Then `./setup.sh --configure`: answer the SNMP question with the community (or `v3`), then the switch and firewall IPs. The **Switches** screen shows every port within 5 minutes.

Cisco (IOS, IOS XE, CBS), HPE Aruba (CX, 2530, 2930), Netgear, TP-Link, MikroTik, Juniper EX and D-Link switches are recognised by brand and model, each with its own way of numbering ports. This is tested against simulated answers written from the makers' documentation, not on the hardware yet: if a port, a neighbour or a model is wrong on yours, [say so](https://github.com/B2ZO0/netcockpit/issues/new?template=works.yml).

### VLANs and inter-VLAN

Switches screen, **VLANs** tab. As soon as the switches answer over SNMP, NetCockpit shows:

- **What links the networks**: the core switch, router or firewall that has an address in several VLANs. Click two VLANs to see the path between them. For the firewall to appear, allow read-only SNMP on it and add its address to `snmp.devices`. The path says where the traffic goes, not what the firewall rules allow: those cannot be read over SNMP.
- **Links to check**: two switches connected together whose ports do not carry the same VLANs (a VLAN sent by one and refused by the other, or a different untagged VLAN at each end). Links made of several cables (LACP) are not compared.
- **Where each VLAN goes**: its network, its gateway, the ports of each switch, and the devices plugged into it when you open the line. "(deduced)" means that no gateway was read: it is the network of most of its devices.

The VLAN of a device is also on its sheet and in the inventory export. NetCockpit only reads: the fix is made on the switch. UniFi switches read through the controller do not give their VLANs yet.

### UniFi controller

> **Experimental.** Checked against a simulated controller in automated tests; not yet tested on a real one. [Say what works or not](https://github.com/B2ZO0/netcockpit/issues/new?template=works.yml).

With UniFi switches or access points, NetCockpit can read the **UniFi Network controller** (a gateway, a CloudKey, or the application on a server) instead of SNMP. It shows every port (link, speed, PoE power, traffic, what is plugged in), each access point with the devices on its Wi-Fi, and which switch hangs from which. It works for the USW Flex and Ultra, which have no SNMP, and without a UniFi gateway.

1. In UniFi Network, *Settings → Admins & Users*: create an admin with *Restrict to local access only* and the **View Only** role. An account linked to ui.com asks for a second factor and does not work here.
2. `./setup.sh --configure`: give the address of the controller, then that account. Without a port, NetCockpit tries 8443 (application on a server), 443 (gateway, CloudKey) and 11443 (UniFi OS Server); otherwise write it: `https://192.0.2.10:8443`.
3. The **Switches** screen fills within two minutes.

- **Read-only**: besides signing in, NetCockpit only reads. The keys the controller puts in its answers are never kept.
- **Several UniFi sites**: all those the account can see are read. One only: `UNIFI_SITE=name` in `.env`.
- **Other brands next to UniFi**: both work together, SNMP for the others. A UniFi switch also read over SNMP is shown once, with the controller's ports.
- A device the scan has not seen is named on its port, but not added to the inventory: add its network to the configuration.
- The controller no longer answers: one alert after 10 minutes (full install), and the last known ports stay on screen for an hour.

### UPS, NAS and printers

Add their addresses to `snmp.devices`, next to the switches (`./setup.sh --configure`, SNMP question), and allow read-only SNMP on them. NetCockpit recognises them by itself and shows them on the **Services** screen and on their sheet:

- **UPS**: on mains or on battery, charge, runtime left, load. APC / Schneider, and every UPS that follows the standard (Eaton, Riello, Socomec, CyberPower, Vertiv…).
- **NAS**: Synology, with its volumes, its disks and its temperature.
- **Printers**: toner, ink and drums left, pages printed.

They are read every 2 minutes. An alert goes out when a UPS runs on battery, a volume is degraded or almost full, a disk fails; a low toner is only an information. Another brand? Each family is one small file in [`cockpit/app/profiles`](../cockpit/app/profiles/README.md): add yours without writing code, and share it.

### Last night's backups

On the **Services** screen: each backup with its result, when it ran, when it runs next. An alert goes out when one fails or does not run. Read-only: NetCockpit never starts, stops or changes a backup.

- **Proxmox VE**: nothing to do, the backups (vzdump) are read with the token of the virtualization. The VMs that are in no backup job are listed.
- **Veeam Backup & Replication** (version 11 or later): in Veeam, *Users and Roles*, give a service account the **Backup Viewer** role, without a second factor. Then `./setup.sh --configure`, with the account written `DOMAIN/account`. The monitoring host must reach port 9419 of the Veeam server.
- **Proxmox Backup Server**: *Configuration → Access Control → API Token*, then a permission on `/` with the **Audit** role, for the user and for the token. Then `./setup.sh --configure`.

### Ask your map questions

Three buttons at the top of **Topology**, and two on each device sheet:

- **Path**: choose two devices (type their name or click them on the map). The route lights up, with the ports, the traffic and the device that takes it from one VLAN to the other. If a device does not answer, you see where it stops.
- **What if it fails?**: choose a switch or a hypervisor and see who would be cut off. Without a choice, the devices the most others depend on. It is a simulation: nothing is cut.
- **Replay**: the outages and returns of the last 24 hours, 7 or 30 days, played again on the map from the Journal.

All of it comes from the links NetCockpit sees (LLDP, CDP, SNMP). A link it does not see is marked as such, and a device whose port is unknown is not counted. Firewall rules cannot be read: the path may exist and still be blocked.

### The journal

The **Journal** screen writes what changes, by itself: a device appears, stops answering and comes back (with how long it lasted), moves to another switch port, changes address, a VM is turned off, a device has not been seen for a week. Each device sheet has its own history. A lost ping or an incomplete scan is not written, and neither is a workstation turned off in the evening. For the first two hours NetCockpit learns what is already there and announces no new device. Kept for 6 months in `data/history.json`, on your machine only.

### To improve

**Alerts** screen, **To improve** tab: what NetCockpit already knows and deserves a look. Telnet open, an admin page without HTTPS, a system that no longer gets security updates (or soon will not), a factory SNMP community, VLANs set differently at each end of a link, VMs in no backup. It is not a security scan: no password is tried and nothing more is sent on the network. **Hide** puts a point aside in your browser.

## 11. Upgrade without losing anything

```bash
cd /opt/netcockpit           # ALWAYS the folder where NetCockpit is already installed
./setup.sh --update          # moves to the latest published version, then updates everything
```

Without git (installed from an archive): extract the new version INTO that same folder, then run `./setup.sh`.

**You only get published versions** (the ones on the [Releases](https://github.com/B2ZO0/netcockpit/releases) page, tested on a real network), never work in progress:

- `./setup.sh --update` moves to the **latest published version** and shows its number and its changes.
- It **never goes backwards**. If your folder is already newer than the latest published version (the case if you installed NetCockpit from the main branch before 1.2), it says so and changes nothing: you will move to the next published version by itself. Same if you made your own commits: they are never erased.
- To **test** work in progress (on a test machine, not on your production monitoring host): `./setup.sh --update --edge`, which follows the `main` branch as before.

- Your `.env` (passwords, VMware, Telegram) and your `config/cockpit.yml` (buildings, networks) are **never overwritten**: they are not part of the downloaded project.
- `setup.sh` copies them to `backups/<date>/` before every run (the last 10 copies are kept).
- History, the Zabbix database and Grafana live in Docker volumes: they stay.
- The cockpit image is **downloaded ready-made** (`ghcr.io/b2zo0/netcockpit`), matching the downloaded code exactly: nothing to compile. If it cannot be downloaded, it is built on the host, as before.
- If you extract the upgrade into **another folder** by mistake, `setup.sh` detects it and stops without changing anything, and tells you the right folder.

## 12. Troubleshooting

| What you see | Likely cause and fix |
|---|---|
| The cockpit shows "Site A", "10.10.0.x", DC01, DC02 | That is the demo's example configuration. Run `./setup.sh --configure`. |
| A network does not appear | It is not declared in any building: `./setup.sh --configure`. Also check the host reaches it: `ping <an IP in that network>`. |
| Change the cockpit password | In `.env`, edit the `COCKPIT_PASSWORD=` line (`nano .env`), then `./setup.sh`. Open sessions end: everyone signs in again with the new password. |
| Grafana's network graph is empty, or the `cockpit` target is down in Prometheus | Prometheus and Grafana read the cockpit with their own key (`COCKPIT_METRICS_KEY` in `.env`). After editing it, or if the line was emptied: delete the line and run `./setup.sh`, which creates a new key and gives it to all three. |
| Zabbix light red right after install | Zabbix is creating its database: wait 3 minutes. |
| Zabbix light red and never turns green | The password in `.env` no longer matches the database, usually because `.env` was recreated (install in another folder). Put the previous `.env` back from `backups/<date>/` or the old folder, then `./setup.sh`. Otherwise: `docker compose logs --tail 50 zabbix-server zabbix-web`. |
| vCenter light red | The reason is shown under the light. Most often: wrong password, or account without the propagated Read-only role. `docker compose logs cockpit \| grep -i vcenter`. |
| VMware "not configured" although it was | `grep ^VCENTER .env`: if empty, restore the previous `.env` from `backups/<date>/`, or run `./setup.sh --configure` again. |
| Machines shown by IP | No reverse DNS zone: enter your internal DNS servers in the assistant. Windows PCs are named through NetBIOS anyway. |
| A Windows server shown down although it runs | It blocks ping: the agent installer opens the "Echo Request" rule. |
| The Windows installer says it cannot protect `C:\ProgramData\NetCockpit` and did not write the token | The folder was created by another account or program and could not be taken back for the administrators. Look at what it holds; if it does not come from NetCockpit, delete it, then run the install command again. |
| The Windows installer says it cannot give the file `…agent-token` its own rights | The token was removed and the agent was not set up with it. Run the install command again; if the message comes back, delete the folder `C:\ProgramData\NetCockpit` and run it again. The message "the Alloy service runs under the account …, not found" means the Alloy service was set to an account Windows no longer finds: set it back to "Local System" (services.msc) and run the command again. |
| A server's agent sends nothing; the installer said "the monitoring host refuses this agent" | Missing or wrong agent token. Run the install command again with `--token` (Linux) or `-Token` (Windows) and the value of `grep AGENT_TOKEN= .env` on the monitoring host. |
| "Ready-made image unavailable: building it on this machine" | The host cannot reach `ghcr.io` (proxy, filtering), the version was published a few minutes ago, or the CPU is not amd64/arm64. Nothing to do: it is built locally, it just takes longer. To always build locally: `COCKPIT_IMAGE=build` in `.env`. |
| `setup.sh` stops with "NetCockpit is already running from …" | You ran it from another folder: go to the one shown and run it there. |

Still stuck? Open an [issue](https://github.com/B2ZO0/netcockpit/issues) with the output of `docker compose ps` and `docker compose logs --tail 50 cockpit` (without passwords or public IPs).
