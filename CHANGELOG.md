# Changelog

## Unreleased

1.3, the redesign: a New style (the 1.2 look stays one click away as Classic), the traffic moving on the map, "I'm on it" on every alert, what is coming up, and the brand of each device.

- Two sign-ins in the same second no longer share one session: signing out on one browser no longer signs out the other. Sessions opened before the update keep working until they expire.
- **New style**: depth, glow and motion on every screen; the overview opens with one large card that says whether all is well, blocks that rise one after the other and numbers that count up on the first display; a light packet runs along each hop of the route to the Internet; the live dot and the green "OK" become NetCockpit's own violet mark (red and orange stay for problems). **Classic** keeps the 1.2 look exactly.
- **Customize** (palette button in the left rail, saved in the browser): style, visual effects (also off by themselves when the computer asks for less motion, and separately on the TV screen), accent color (violet, blue, teal, rose, graphite), dark, light or automatic theme, roomy or compact, the name and logo of your organization at the top of the screen, and which overview cards to show.
- **Traffic on the map**: the links of the topology and of the overview's mini map carry moving traffic, faster when the switch port is busier (SNMP); the switch port links show their throughput when zoomed in. **3D view**: the map tilted in perspective, for a wall screen.
- **"I'm on it"** on each alert (overview and Alerts screen): your first name shows next to it for the whole team ("Taken by Léa · 08:12"); click it to give the alert back. Kept in `data/acks.json`, forgotten an hour after the alert ends. Read-only on the wall screen of a trusted network.
- **Mute** an alert (bell button next to "I'm on it"): for 1 hour, 24 hours, a chosen time (up to 90 days) or for good, for the whole team. It leaves the overview, the counters, the TV screen and the morning briefing, and waits in a "Muted alerts" list on the Alerts screen with who muted it and until when, and a "Show again" button. If it gets worse (warning to critical), it comes back by itself, even when muted for good. Kept in `data/mutes.json`. Notifications (Telegram, e-mail) still go out for now.
- **Coming up** (overview): disks of servers with an agent that will be full within 60 days at the pace of the last 24 hours, website certificates that expire within 30 days, virtualization storage above 80 %.
- **Brand and system** of each device on its sheet and in the inventory, searchable: from SNMP (sysDescr and the maker's number, sysObjectID) and the network card maker. Cisco, HPE Aruba, Fortinet, Palo Alto, Stormshield, Sophos, MikroTik, Ubiquiti, Juniper, Netgear, TP-Link, Synology, QNAP, printers, cameras, UPS and more.
- Switches: a switch that announces its neighbours over CDP (Cisco) keeps its own name; it used to take the name of its last neighbour on the Switches screen and the map.
- Changing screen quickly in the menu no longer leaves the previous screen on display under the new title: a screen that answers after you left it no longer replaces the one you chose.
- Overview and TV mode: the absent and off counts agree with their number in French ("1 absent, 1 éteint" instead of "1 absents, 1 éteints").
- Interface: a status or an alert severity the interface does not know (for example from a custom alert rule) is shown as plain text, like every other value.

## 1.2.2

The morning briefing on your alert channels, the network map as a draw.io diagram (beta), a TV mode that fills the screen, and several security fixes.

- **Network map as a draw.io diagram (beta)**: a "draw.io" button on the Topology screen downloads what is on screen (filters, groups and building included) as an editable `.drawio` file for draw.io / diagrams.net. Names stay plain text in the file. SVG export comes later.
- Morning briefing: the list of what is still wrong is titled "Open problems", since it also holds warnings, not only devices that are down.
- Morning briefing: every weekday at 8:00, one short message on the channels the alerts already use (Telegram, Discord, e-mail): what is still down, what went down and came back since the previous briefing (with time and duration; Monday covers the weekend), the new devices, the disks of servers with an agent that will be full within 7 days and the website certificates that expire within 7 days. Empty sections are left out. The Setup screen previews it and sends it on request. `MORNING_BRIEFING` (time, `off` to stop it), `MORNING_BRIEFING_DAYS` and `NOTIFY_LANG` (fr or en) in `.env`; `./setup.sh --update` adds them with these defaults. The message goes through Alertmanager: the cockpit still knows no notification secret.
- The cockpit image installs the time zone database, so the briefing goes out at its time in the `TZ` of `.env`.
- TV mode: the lists of problems show as many as the screen holds, then "+ N more"; the servers page fills the screen (the cards that fit, stretched to its height, the others counted); with up to three sites, each one shows what it holds (workstations, servers, phones…) when it fits.
- Overview: the live topology spreads over the whole width of its frame instead of staying small in the middle.
- Real singular and plural everywhere instead of "(s)": "1 critique, 2 critiques", "1 alert, 3 alerts"; in French, 0 and 1 take the singular.
- Security: a trusted network (`COCKPIT_TRUSTED_NETWORKS`, the wall screen) now only looks. Starting a scan or an AI analysis asks for the password, like showing the agent token; until now a device of a trusted network could start them without signing in, again and again (a scan right after the other, or a paid call to the AI provider for each device).
- Security: at most 30 AI analyses per 10 minutes for the whole cockpit, so a repeated click or a script cannot run up the provider's bill. Answers already given stay available from the cache, which now also forgets expired answers instead of growing for months.
- Security: an unexpected server error no longer sends its message to the browser (it could hold an internal address or a source's URL); the message stays in the cockpit log.
- Security: the list of addresses that typed a wrong password forgets old entries and stays bounded, even with attempts from a very large number of addresses.
- Security: the SNMP community is now a secret macro in Zabbix: Zabbix still uses it to poll the devices, but no longer shows it in its interface or gives it back through its API, the read-only account of Grafana included.
- Security: what opens without a password (a trusted network, or `COCKPIT_AUTH=off`) now only does under the cockpit's own names: its IP address, `localhost`, the machine's name and `PUBLIC_HOST`. Another name gets the sign-in page, or with `COCKPIT_AUTH=off` a page that says what to do. This stops a web page from pointing its own name at the cockpit's address to read it from a browser of the network (DNS rebinding). If the wall screen, or a reverse proxy without a password, uses another name, add it to `COCKPIT_HOSTNAMES` in `.env`. With the password, any name works as before.

## 1.2.1

TV mode for the screen on the wall of the IT office, server network throughput, a key of their own for Prometheus and Grafana, and a simpler agent install.

- README: a "Responsible use" section (watch your own network, or one you are allowed to monitor).
- **TV mode**: a full-screen view for the screen on the wall of the IT office (`#/tv`, screen icon at the bottom of the left rail). The verdict and the time stay at the top; below, pages turn every 20 seconds: overview, servers (CPU, RAM, disk, network throughput), network (Internet latency over 24 h, server throughput, switches), alerts and the map. Pages without data are skipped. Arrow keys change page, Space pauses, Esc leaves; `?every=30` and `?page=servers` in the address. A red banner shows when it loses contact with NetCockpit. Opens without a password from `COCKPIT_TRUSTED_NETWORKS`; the guides show how to start it in kiosk mode.
- Servers with an agent now report their network throughput (in and out), shown on the TV screen.
- TV mode, after filming it on a real screen: the network page now fills the screen (a full 24 h latency chart with current, average and peak, up to 8 servers in the throughput list, long server names no longer wrap), the "connection lost" banner sits under the verdict instead of covering it, and the map leaves enough room between devices for their names (a name could hide the next icon).
- Overview and TV: "1 critiques" now reads "1 critique(s)".
- Topology: the counters above the map add up to the total again; devices that are off were counted in the total but in no counter, they now join the absent ones ("absent or off", the grey of the legend).
- Device sheet: the Grafana and Zabbix links keep a name that contains `&`, `#` or spaces whole (the filter was cut at that character), and the web interface link is only offered for a real IP address. An AI request with a malformed device id now gets a clear 400 answer instead of an internal error.
- Security: without a session, the cockpit only serves the sign-in page, its own files, the health check and the agent scripts, however the address is written; addresses containing `.` or `..` segments are refused.
- Updates: Grafana 13.3.2 and Loki 3.7.11 (patch releases of the versions already used); `./setup.sh --update` downloads them.
- **Prometheus and Grafana read the cockpit with a key of their own**: `/metrics` (the whole inventory) and the Grafana node graph now answer the key `COCKPIT_METRICS_KEY`, created by `./setup.sh` and given to Prometheus (a file in `secrets/`) and Grafana, instead of answering every container of the host. Another container on the monitoring host can no longer read the inventory. An external Prometheus uses the same key (`authorization: credentials_file`, see docs/configuration.md); `COCKPIT_METRICS_NETWORKS` keeps working. **Updating**: `./setup.sh --update` creates the key and restarts what needs it, nothing to do. Checked in CI with the real Prometheus and Grafana of the stack against a cockpit with the password on.
- Phones: search results fit the screen, and the Services, Switches and Setup screens no longer scroll sideways (wide tables scroll inside their panel, long addresses wrap), so the certificate column of the web checks stays reachable.
- Online demo: on phones, the "Live demo" banner sits above the navigation bar instead of covering it, and it follows the interface language.
- Security: `COCKPIT_TRUSTED_NETWORKS` now only spares the sign-in to devices that connect directly (a wall screen). A request relayed by a reverse proxy always needs a session, even when the proxy's own address is in a trusted network.
- Windows agent: the installer's messages showed garbled accents ("TÃ©lÃ©chargement") in Windows PowerShell 5.1; the script now carries a UTF-8 byte order mark. Tested by installing the agent on ten Windows Server 2016 machines at once with PowerShell remoting.
- Networks to ignore: a network seen but that is not a building (an isolated VM, the phone network) can be given to `./setup.sh --configure` ("Networks to ignore", or `ignore_networks` in `config/cockpit.yml`). It stays on the map, and the overview and Setup screen stop flagging it as not declared.
- Wording: NetCockpit no longer assumes a provider manages your network. The README, the setup assistant, the Setup and Switches screens, the Grafana switch dashboard and the AI diagnosis now speak to every team: turn SNMP on on your switches, or ask whoever manages them. The Switches screen points to `./setup.sh --configure` instead of editing `config/cockpit.yml` by hand.
- Setup screen: installing an agent is now four numbered steps (put the token in the commands, Windows, Linux, check), every command has a **Copy** button (it also works over plain HTTP), and the Linux command no longer needs `sudo`, which minimal Debian servers do not have.

## 1.2.0

Secure by default, installed in five minutes, updated with one command.

- The cockpit asks for a password, agents send their data with a token, and from the network nobody can read or erase the metrics and logs any more.
- A setup assistant detects your network, gateway, DNS and hypervisors, and the Setup screen walks you through what is left, with commands ready to paste.
- `./setup.sh --update` moves to the latest published version, backs up your settings first and never goes backwards.
- Proxmox VE (experimental), next to VMware.

**Upgrading from 1.1.0**: run `git pull && ./setup.sh` once (1.1.0 has no `--update`); from now on, `./setup.sh --update`. Sign in again once. Then reinstall the agent on each server with the command from the Setup screen (it now carries the token, and Linux servers get their real name back), and when every agent has the token, set `AGENT_AUTH=required` in `.env` and run `./setup.sh`.

### All changes

- Fix: an IP phone that announces itself over CDP/LLDP (Yealink "T54W…", Polycom, Snom…) and reaches an ESXi host or a server through a small switch was shown as a switch, with the host plugged into its "WAN PORT". It is now an IP phone, and it is no longer taken for the host's uplink.
- Fix: reinstalling an agent under another name (as the agent fix above does for Linux servers) no longer raises a critical "no longer sends data" alert for the old name during 24 h: a server still sending from the same IP address is not silent.
- Fix (Linux agent): every Linux server was named after its distribution ("Debian GNU/Linux") instead of its host name, so several servers shared one name in Grafana and in the logs. Reinstall the agent to get the right name. The installer also works after a plain `su` (it no longer misses `usermod`, which let Alloy read the system journal), says when the monitoring host accepts the token, and explains a token pasted between `< >`.
- **Agent token**: agents now send their metrics and logs with a token created by `./setup.sh` (`AGENT_TOKEN` in `.env`, shown at the end of `./setup.sh`), and the agent gateway refuses anything sent without it (401) before it reaches Prometheus or Loki. Another machine on the network can no longer push fake metrics or flood Loki. Install commands take `--token` (Linux) or `-Token` (Windows); the token is stored on each server in a file only the agent can read, and the installer checks right away that the monitoring host accepts it. **Existing installs keep working**: the update sets `AGENT_AUTH=optional`, which also accepts agents that send no token (never a wrong one); reinstall each agent with the token, then set `AGENT_AUTH=required`. On the Setup screen, a **Show the token in the commands** button fills the token into the install commands, ready to paste: one command per server. The button only exists for someone signed in with the cockpit password (never with `COCKPIT_AUTH=off` or from a trusted network that skips the password), and the token is fetched only when clicked. A reminder step stays while the token is optional. Syslog (514) is not covered. Checked in CI on a running stack with nginx; Alloy's token file checked with Alloy v1.22 against a test receiver; the Windows installer is not tested on a real Windows server yet.
- Setup screen on phones: long explanations wrap instead of being cut at the edge of the screen; commands scroll inside their box.
- Setup assistant: when a VMware or Proxmox address is entered without an account, the summary now says it is not connected yet, and `setup.sh` explains how to add the read-only account, instead of listing VMware as if it were set up.
- Install: `setup.sh` checks the free space where Docker stores images and history before installing, and stops with an explanation below 10 GB, instead of failing halfway through the download. Typical case: the Debian installer's separate partitions leave `/var` with 2–3 GB; [the guide](docs/installation.md#not-enough-disk-space) shows how to fix it.
- Phones: filter chips, small buttons and text links are easier to touch (at least 40 px high). Online demo: no more error in the browser console at load.
- Fix: the setup assistant silently removed apostrophes from passwords, and a password ending with a backslash made `.env` unreadable for Docker. It now keeps `$`, `#`, spaces and quotes as typed and asks again for a password it cannot store unchanged.
- Security (Linux agent): the LLDP export that runs as root now writes into a folder owned by root and never follows a file left there by another account. Re-run the agent installer on Linux servers to apply it.
- Security: errors from the AI provider no longer show its address, which can contain a user name and password. Zabbix is no longer configured when `ZABBIX_ADMIN_PASSWORD` is empty, instead of staying on its default password. Only real IP addresses become probe targets, and one malformed address sent by an agent no longer breaks the inventory. The SNMP community no longer appears in debug logs.
- Security: numbers read from the Proxmox API are checked to be numbers, and the interface escapes them like every other value. In the inventory CSV, names that would start like a spreadsheet formula are kept as plain text.
- Fix: `./setup.sh --update` could stop right after downloading a release with many changes, without restarting anything (so the new version was not applied). It now always goes on.
- Fix: when `.env` was missing next to an existing installation, setup.sh did not always recognise the installation and could start with new passwords; it now stops and explains, as intended.
- Security: signing out ends the session for good, and changing `COCKPIT_PASSWORD` ends every open session (everyone signs in again once after this update). `/metrics` and the Grafana node graph answer without a session only to the local Docker networks, never through a reverse proxy; a Prometheus installed on the host itself goes in `COCKPIT_METRICS_NETWORKS`. The web server frees silent connections after 30 s, refuses malformed request sizes and reads nothing from a client that is not signed in.
- Fix: the network graph of the Grafana overview dashboard stayed empty when the cockpit asked for a password.
- Fix: Grafana stopped once on its first start (the Zabbix plugin was configured before it was installed) and only worked after Docker restarted it.
- **Proxmox VE (experimental)**: nodes, QEMU VMs, LXC containers and storages in the map, the Virtualization screen, the metrics and the alerts, like VMware. Read-only API token (PVEAuditor role). VMware and Proxmox can be connected at the same time. VMs without a guest agent get their address from the network scan, matched by MAC address. Checked against a simulated Proxmox API in automated tests; not yet tested on a real Proxmox server — feedback welcome.
- **One-command update**: `./setup.sh --update` downloads the latest published version and updates everything. Settings (`.env`, `config/cockpit.yml`) and history are never touched; settings are backed up first. If a project file was edited by hand, it stops without changing anything and says what to do.
- **Updates follow releases**: `./setup.sh --update` moves to the latest published version (newest `vX.Y.Z` tag), never to work in progress on `main`, and never goes backwards: a folder already newer than the latest version (installs that followed `main`, newer than 1.1.0) or holding its own commits stays where it is and says why, then moves on with the next published version. Testers can keep following `main` with `./setup.sh --update --edge`. Release candidates (`v1.2.0-rc1`) and tags deleted on GitHub are ignored.
- **Hypervisors are detected**: the assistant looks for VMware and Proxmox on the local network, says what it found, and asks one question (VMware, Proxmox, both, none) with the answer pre-filled. In the cockpit, a hypervisor seen by the scan but not connected is flagged on the overview and the setup screen. With no hypervisor at all, the Virtualization entry disappears from the menu.
- The "VMware" screen is now "Virtualization" and its wording no longer assumes ESXi.
- Roadmap published in ROADMAP.md.
- **Security**: strict Content-Security-Policy (scripts only from the cockpit itself, no inline script, no framing by other sites) and a Permissions-Policy; requests started by another website are refused, including on trusted networks without login (CSRF).
- Fix: behind a reverse proxy that rewrites the `Host` header (nginx's default), signing in and every other action was refused as a cross-site request. The browser's own same-origin signal is now accepted; requests from other websites are still refused.
- Fix: the Alerts screen now follows the building filter like the overview; before, it listed every building's alerts and the alert counter in the menu changed from one screen to the other.
- On phones, the active building filter shows as a chip at the top; one tap goes back to all buildings. The agents card on the overview follows the building filter.
- Online demo: "Analyse with AI" works on every device and errors say why; agent install commands use a placeholder address instead of the address serving the demo; the new-device alert and the new devices panel agree.
- Lighter requirements, from real measurements: the whole stack including Zabbix uses about 1.2 GB of RAM in production on a company network (~230 devices across 2 buildings, 20 VMs, 8 servers with the agent). Minimum is now 2 vCPU and 4 GB RAM (was 4 vCPU and 8 GB); 8 GB stays recommended for several hundred devices. Zabbix is now listed at ~0.5 GB instead of 1.5 GB.
- **Ready-made Docker image**: the cockpit is published on GitHub Container Registry (`ghcr.io/b2zo0/netcockpit`, amd64 and arm64). `./setup.sh` and `./setup.sh --update` download the image built from exactly the code they have (tag = hash of the `cockpit/` folder) instead of compiling it on the host. If it cannot be downloaded (no access to ghcr.io, image still being built, other CPU), or if `cockpit/` was edited by hand, it is built locally as before. New `.env` setting `COCKPIT_IMAGE`: `auto` (default), `build`, or your own registry mirror. Released versions are also tagged `X.Y.Z`, `X.Y` and `latest`.
- Security: the cockpit now asks for a password. `./setup.sh` generates it (`COCKPIT_PASSWORD` in `.env`) and shows it at the end; signed session cookie, slowed-down brute force, sign-out button. Wall screens: `COCKPIT_TRUSTED_NETWORKS`. Personal lab: `COCKPIT_AUTH=off`.
- Security: Prometheus can no longer be stopped or reloaded over HTTP, and Loki refuses log deletion requests; logs are only removed by the retention period. The README now says which ports agents need open.
- Security: the cockpit image built or downloaded on the host is now named `localhost/netcockpit/cockpit:local`, a name that can only refer to an image of this machine: `docker compose pull` and automatic image updaters can never replace it with an image from a public registry. The previous local name is removed by `./setup.sh`.
- Security: Prometheus, Alertmanager, Loki, Grafana, Alloy and the exporters now use versions tested with this release instead of `latest`; `./setup.sh --update` downloads them, so these components receive their security fixes with each NetCockpit release, and PostgreSQL 16 and Zabbix 7.0 get their latest patch. CI checks that every pinned image exists.
- Security: the notification settings (Telegram, Discord, e-mail) and the SNMP community generated from `.env` now live in `secrets/`, a folder only your user can open; Alertmanager and the SNMP exporter read them through read-only file mounts. The copies left by earlier versions in `alertmanager/` and `snmp/` are removed by `./setup.sh`.
- Security: from the network, ports 9090 and 3100 now only accept what agents send (metrics for Prometheus, logs for Loki), through a small nginx gateway (`agent-gateway`). Reading metrics and logs, or administering Prometheus and Loki, is only possible on the monitoring host (`127.0.0.1:9091` and `127.0.0.1:3101`) or through Grafana. Agents keep the same address and ports: nothing to change on servers. CI starts the stack and checks it.
- Security: the cockpit container no longer has the NET_ADMIN capability, so it cannot change the host's interfaces, routes or firewall; discovery only needs raw packets (NET_RAW). CI runs ping/ARP, SYN, UDP and ICMP traceroute scans with exactly these capabilities.
- Security: Alertmanager only listens on the host, so nobody on the network can silence alerts. Security headers on every page; request bodies are size-limited.
- Security: `/metrics` (full inventory) now needs a session, except from the monitoring host and its local Docker networks, so Prometheus keeps working. External Prometheus: `COCKPIT_METRICS_NETWORKS`.
- Security: session cookie marked `Secure` behind an HTTPS reverse proxy; `VCENTER_VERIFY_TLS=true` verifies the vCenter certificate.
- Unit tests for the login and access rules, run in CI.
- SECURITY.md: firewall examples for the ports agents push to (9090, 3100, 514) and HTTPS download of the agent scripts.
- Live demo in the browser, nothing to install: https://b2zo0.github.io/netcockpit/ (simulated network, rebuilt automatically on every change).
- Setup screen in the cockpit (flag in the rail): a checklist that ticks itself (buildings and networks, real names, VMware, server agents, notifications, Zabbix, SNMP, websites, AI), with what to do and commands ready to copy, including the install folder. The overview reminds how many essential steps are left.
- The setup assistant shows a tip under each question: where to find the value (ipconfig, DHCP console, provider, UniFi menu…).
- Scenario guides in English and French: one network, several buildings or VLANs, multi-site over VPN, provider-managed network, no Active Directory, no VMware (Hyper-V, Proxmox, physical), several ESXi hosts, switches (UniFi, Cisco, others), re-addressing, homelab, monitoring host placement and flows, wall screen.
- Fix: Windows servers showed no RAM. Recent Alloy versions no longer enable the memory collector by default; the agent installer now enables it, and until servers are updated the cockpit uses the memory reported by VMware.
- Setup assistant: `./setup.sh` detects the local network, gateway and DNS servers and asks for buildings, other networks, VMware, SNMP, Telegram and Zabbix, with defaults (Enter). Re-run it with `./setup.sh --configure`; `--yes` for unattended installs. No YAML to write, and the demo's example networks are never used as a real configuration.
- Choose the word shown for locations (Building, Site, Branch): "All buildings" across the interface.
- Without any declared network, the cockpit monitors the local network it detects; networks seen but not declared are shown on the overview with how to add them.
- The sources panel shows why vCenter or Zabbix is in error, with a link to the guide.
- Safer upgrades: `setup.sh` stops if NetCockpit already runs from another folder, or if `.env` is missing while an installation exists, and never deletes lines you added to `.env`.
- Step-by-step guides in English and French: install, buildings, VMware read-only account, Zabbix, agents, Telegram, switches (SNMP, Ubiquiti UniFi, Cisco), upgrade, troubleshooting.

## 1.1.0

- New interface with its own identity: icon rail, plain-language status headline, Internet route drawn as a magenta line, live mini topology, single instrument strip, B612 typeface (made for aircraft cockpit screens).
- Night and day themes, following the system setting by default.
- English and French interface, following the browser language by default; AI answers follow the interface language.
- The cockpit service, folder, config file and metrics are renamed from `netmap` to `cockpit` (`config/cockpit.yml`, `cockpit_*` metrics). `./setup.sh` migrates an existing install automatically, history included.
- Safe upgrades: `config/cockpit.yml` is no longer versioned (the repository ships `config/cockpit.example.yml`, copied once by `setup.sh`), and `setup.sh` backs up `.env` and `config/*.yml` to `backups/` before every run.
- Removed the optional third-party IPAM module.

## 1.0.0

First public release.

- Cockpit with overview, live hierarchical topology (groups, per-site filter, problems-only mode, PNG export), VMware, switches, inventory (CSV), alerts, services and device sheets.
- Discovery: nmap, NetBIOS, AD reverse DNS with domain controller auto-detection, traceroute, new-device detection, absent-vs-down status logic.
- VMware through vCenter or standalone ESXi: hosts, VMs, datastores, alarms, CDP/LLDP of host NICs.
- SNMP topology: LLDP/CDP neighbours, MAC and ARP tables, port status and traffic (snmp_exporter).
- Zabbix 7.0 auto-configuration: VMware template, SNMP discovery, Grafana user, cockpit devices synchronised by site and type.
- Prometheus, Alertmanager (Telegram / Discord / email), Loki with syslog receiver, Blackbox, Grafana (7 dashboards), Alloy agents for Linux and Windows served by the cockpit.
- Optional AI analysis (Anthropic API or any OpenAI-compatible endpoint).
- Built-in demo with a simulated two-site network.
