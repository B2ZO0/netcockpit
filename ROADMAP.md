# Roadmap · Feuille de route

NetCockpit grows one brick at a time: each version adds a small number of things, finished and documented, rather than everything at once. Dates are not promised; the order is.

*NetCockpit grandit une brique à la fois : chaque version ajoute peu de choses, finies et documentées, plutôt que tout en même temps. Les dates ne sont pas promises, l'ordre oui.*

Want something moved up, or want to help on one item? [Open an issue](https://github.com/B2ZO0/netcockpit/issues).
*Une idée, une priorité à changer, envie d'aider ? [Ouvre un ticket](https://github.com/B2ZO0/netcockpit/issues).*

## Calendar · Calendrier

A new piece lands every week as a pull request, with tests and docs. A version is published only after it has run on a real network.
*Une nouveauté arrive chaque semaine sous forme de pull request, avec tests et documentation. Une version n'est publiée qu'après avoir tourné sur un vrai réseau.*

| Weeks · Semaines | Version | Focus |
|---|---|---|
| Nov 2026 | **1.2** *(released)* | Proxmox, one-command update that follows releases, agent token, security, ready-made Docker image |
| Dec 2026 – Jan 2027 | **1.3** | Network diagram export, TV mode, security follow-ups, UniFi connector, common switches (Cisco, Aruba…) and SNMPv3, accent colour |
| Jan–Feb 2027 | **1.4** | Setup from the browser, doctor, backup and restore, printable network report |
| Mar–Apr 2027 | **1.5** | Connectors: firewalls, NAS, UPS, VLANs on links, what changed, Zabbix templates |
| Later | **1.6** | Your cockpit: layout, map, icons, theme files, more languages |

## 1.2 · Proxmox and painless updates *(released)*

- [x] **Agents only push**: from the network, ports 9090 and 3100 only accept what agents send; Prometheus and Loki can only be read on the monitoring host or through Grafana. *Les agents ne font qu'envoyer : depuis le réseau, les ports 9090 et 3100 n'acceptent que les envois des agents ; Prometheus et Loki ne se consultent que sur la machine de supervision ou dans Grafana.*
- [x] **Agent token**: agents send metrics and logs with a token created at install, so that only your servers can push. *Jeton d'agent : les agents envoient leurs métriques et leurs logs avec un jeton créé à l'installation, pour que seuls tes serveurs puissent envoyer.*
- [x] **Pinned stack versions**: Prometheus, Loki, Grafana, Alertmanager, Alloy and the exporters use tested versions, moved forward by `./setup.sh --update`. *Versions de la pile épinglées : des versions testées, mises à jour par `./setup.sh --update`.*
- [x] Notification and SNMP secrets readable only by the containers that use them. *Secrets de notification et SNMP lisibles uniquement par les conteneurs qui s'en servent.*
- [x] **Proxmox VE**: nodes, VMs, LXC containers and storages, with a read-only API token. *Proxmox VE : nœuds, VM, conteneurs LXC et stockages, avec un jeton en lecture seule.*
- [x] **`./setup.sh --update`**: one command, settings and history kept. *Une commande, réglages et historique conservés.*
- [x] Hypervisors detected automatically; the menu hides what you do not have. *Hyperviseurs détectés automatiquement ; le menu masque ce que tu n'as pas.*
- [x] The VMware screen becomes a platform-neutral Virtualization screen. *L'écran VMware devient un écran Virtualisation.*
- [x] Security: protected `/metrics`, Secure session cookie, optional vCenter TLS verification. *Sécurité : `/metrics` protégé, cookie sécurisé, vérification TLS de vCenter.*
- [x] Ready-made Docker image on GitHub Container Registry: nothing to build on the host, faster install and update. *Image Docker prête à l'emploi : rien à compiler, installation et mise à jour plus rapides.*
- [x] **Updates follow releases**: `./setup.sh --update` moves to the latest published version, never to work in progress (`--update --edge` for testers). It never goes backwards. *Les mises à jour suivent les versions publiées : `--update` installe la dernière version publiée, jamais le travail en cours (`--edge` pour les testeurs), et ne revient jamais en arrière.*

## 1.3 · Your network on paper

The map becomes something you can hand over: an editable diagram. And NetCockpit runs on small machines.
*La carte devient un document à remettre : un schéma modifiable. Et NetCockpit tourne sur de petites machines.*

- [x] **Morning briefing**: every weekday at 8:00, one short message on the channel the team already uses (Telegram, Discord, e-mail): what broke overnight and came back, what is still down, the new devices, and the disks and certificates that run out this week. The first thing the IT team reads with its coffee. *Le brief du matin : chaque matin de semaine à 8 h, un message court sur le canal que l'équipe utilise déjà (Telegram, Discord, e-mail) : ce qui est tombé dans la nuit et revenu, ce qui est encore en panne, les nouveaux équipements, et les disques et certificats qui arrivent au bout cette semaine. La première chose que l'équipe lit avec son café.*
- [ ] **Light install**: cockpit, scan and map only, for a Raspberry Pi or a small container; metrics, logs and Zabbix can be added later without reinstalling. *Installation légère : cockpit, scan et carte seulement, pour un Raspberry Pi ou un petit conteneur ; métriques, logs et Zabbix s'ajoutent plus tard sans réinstaller.*
- [ ] **Design pass before the launch**: the first screen a visitor sees looks finished: discreet animations (numbers that count up, smooth page changes, the map drawing itself), consistent spacing, icons and empty states on every page, light and dark. Respects "reduce motion". Also: traffic shown moving along the links of the map (faster when the link is busier); the "live" dot and the status dots of the left rail replaced by NetCockpit's own animated violet mark and icons, red and orange kept only for problems. *Passe design avant le lancement : le premier écran que voit un visiteur a l'air fini : animations discrètes (chiffres qui défilent, changements de page fluides, carte qui se dessine), espacements, icônes et écrans vides cohérents partout, en clair et en sombre. Respecte « réduire les animations ». Aussi : le trafic qui circule le long des liens de la carte (plus vite quand le lien est chargé) ; le point « en direct » et les points d'état du rail de gauche remplacés par la marque NetCockpit animée en violet et des icônes, le rouge et l'orange gardés seulement pour les problèmes.*
- [x] **The cockpit checks the name it is called by**: without a password (wall screen on a trusted network, installs without a password), it only opens under its own addresses and names (IP address, machine name, `PUBLIC_HOST`, plus `COCKPIT_HOSTNAMES` for other names), so a web page cannot point its own name at it to read it (DNS rebinding). *Le cockpit vérifie le nom sous lequel on l'appelle : sans mot de passe (écran mural d'un réseau de confiance, installation sans mot de passe), il ne s'ouvre que sous ses propres adresses et noms (adresse IP, nom de la machine, `PUBLIC_HOST`, plus `COCKPIT_HOSTNAMES` pour d'autres noms), pour qu'une page web ne puisse pas faire pointer son propre nom vers lui pour le lire (DNS rebinding).*
- [ ] **Network diagram export**: the topology as a draw.io file (editable) and SVG, by building. draw.io is out as a beta in 1.2.2; left: SVG, and a layout made for paper. *Export du schéma réseau : la topologie en fichier draw.io (modifiable) et en SVG, par bâtiment. draw.io est sorti en bêta dans la 1.2.2 ; reste : le SVG, et une mise en page pensée pour le papier.*
- [x] **TV mode**: a full-screen view for a screen on the wall of the IT office: large type, no menu, problems first, then overview, map and alerts in turn every 30 seconds, and it reconnects by itself after a network cut. Opens without a password from the networks in `COCKPIT_TRUSTED_NETWORKS`. *Mode télé : une vue plein écran pour un écran au mur du service informatique : gros caractères, sans menu, les problèmes d'abord, puis vue d'ensemble, carte et alertes à tour de rôle toutes les 30 secondes, et reconnexion toute seule après une coupure réseau. S'ouvre sans mot de passe depuis les réseaux de `COCKPIT_TRUSTED_NETWORKS`.*
- [x] **Prometheus and Grafana read the cockpit with a key of their own**: `/metrics` and the node graph answer them by that key instead of answering every local Docker network of the host. *Prometheus et Grafana lisent le cockpit avec une clé à eux : `/metrics` et le graphe leur répondent sur cette clé au lieu de répondre à tous les réseaux Docker locaux de la machine.*
- [ ] **The building filter on every screen**: Virtualization, Switches and the overview's virtualization and Zabbix gauges follow the chosen building, like the alerts already do. *Le filtre de bâtiment sur tous les écrans : Virtualisation, Switchs et les jauges virtualisation et Zabbix de la vue d'ensemble suivent le bâtiment choisi, comme les alertes.*
- [ ] **Language, theme and building on phones**: the buttons hidden on small screens become reachable from the top bar. *Langue, thème et bâtiment sur téléphone : les boutons masqués sur petit écran deviennent accessibles depuis la barre du haut.*
- **Moved from 1.2** *(hardening, finished before new features) · Reporté de la 1.2 (durcissement, terminé avant les nouveautés)*:
  - [ ] Cockpit container running as a non-root user; it already only keeps the raw-packet capability that discovery needs. *Conteneur du cockpit sous un utilisateur non root ; il ne garde déjà que la capacité « paquets bruts » nécessaire à la découverte.*
  - [ ] **SNMP community only where it is expected**: sent only to devices declared in the configuration or seen through LLDP/CDP, kept out of process arguments, and stored as a secret macro in Zabbix. *Communauté SNMP seulement là où elle est attendue : envoyée aux seuls équipements déclarés ou vus par LLDP/CDP, absente des arguments de processus, et rangée comme macro secrète dans Zabbix.*
  - [ ] Domain controllers found by the scan are used for name lookups only once confirmed in the configuration. *Les contrôleurs de domaine trouvés par le scan ne servent à la résolution des noms qu'une fois confirmés dans la configuration.*
  - [ ] Behind a reverse proxy, the sign-in limit counts each person, not the proxy (`COCKPIT_TRUSTED_PROXIES`). *Derrière un reverse proxy, la limite d'essais de connexion compte chaque personne et non le proxy.*
  - [ ] Released versions point to the cockpit image by its digest, and the Windows agent installs a pinned, checksum-verified Alloy. *Les versions publiées désignent l'image du cockpit par son empreinte, et l'agent Windows installe une version d'Alloy fixée et vérifiée.*
  - [ ] Discovery and VMware keep working when a scan result or vCenter answers unexpectedly (invalid characters, no answer). *La découverte et VMware continuent quand un scan ou vCenter répond de façon inattendue (caractères invalides, pas de réponse).*
  - [ ] Feedback from real Proxmox clusters (versions 7, 8, 9) *(maintainer test, not code)*. *Retours sur de vrais clusters Proxmox (test du mainteneur).*
  - [ ] **Agent install over HTTPS**: install scripts and agent binaries served over HTTPS with the cockpit's certificate, and checked against a checksum before they run, so nobody on the network can swap them on the way. *Installation des agents en HTTPS : scripts et agents servis en HTTPS et vérifiés par une empreinte avant exécution, pour que personne sur le réseau ne puisse les remplacer en route.*
- [ ] **UniFi connector**: switches, access points, every port (link, speed, PoE, what is plugged in) and the uplink tree, read from the UniFi Network controller with a local read-only account. Works without SNMP and without a UniFi gateway. *Connecteur UniFi : switchs, bornes, chaque port (lien, vitesse, PoE, appareil branché) et l'arborescence des uplinks, lus dans le contrôleur UniFi Network avec un compte local en lecture seule. Marche sans SNMP et sans passerelle UniFi.*
- [ ] **Common switches, checked without the hardware**: Cisco (IOS, IOS-XE, Catalyst and CBS), HPE Aruba (CX, 2530/2930), Netgear, TP-Link, MikroTik, Juniper EX and D-Link recognised by maker and model, with their ports, LLDP/CDP neighbours and MAC tables. Each family is tested in CI against recorded SNMP answers, and SNMPv3 (often required by companies with Cisco or Aruba) moves here from 1.5. *Switchs courants, vérifiés sans le matériel : Cisco, HPE Aruba, Netgear, TP-Link, MikroTik, Juniper et D-Link reconnus par marque et modèle, avec leurs ports, voisins LLDP/CDP et tables MAC. Chaque famille est testée en CI sur des réponses SNMP enregistrées, et le SNMPv3 (souvent exigé avec Cisco ou Aruba) passe ici depuis la 1.5.*
- [ ] **Install test on every change**: CI installs NetCockpit from scratch on a clean Debian and a clean Ubuntu, starts it and checks that the cockpit answers; shell scripts are linted. A change that breaks the install cannot be merged. *Test d'installation à chaque changement : la CI installe NetCockpit de zéro sur un Debian et un Ubuntu propres et vérifie que le cockpit répond. Un changement qui casse l'installation ne peut pas être fusionné.*
- [ ] **Compatibility report**: `./setup.sh --report` prints what NetCockpit detected (hypervisors and versions, switches, SNMP), without addresses or names, ready to paste in an issue. *Rapport de compatibilité : ce que NetCockpit a détecté, sans adresses ni noms, prêt à coller dans un ticket.*
- [ ] **"Works on my setup" issue template**: 30 seconds to say what runs NetCockpit fine. *Modèle de ticket « Ça marche chez moi » : 30 secondes pour dire sur quoi NetCockpit tourne bien.*
- [ ] **"Tested with" table** in both READMEs (Proxmox, ESXi/vCenter, UniFi, Cisco, firewalls, NAS…), filled from the reports: tested, reported by a user, not tried yet. *Tableau « Testé avec » dans les deux README, rempli à partir des retours.*
- [ ] **Accent colour**: in the settings, choose one of about eight sober accent colours that change the whole interface: violet (default), blue, green, teal, orange, red, pink, and a graphite one in black and grey for those who want nothing coloured. Status colours (green, orange, red) stay the same so an alert always looks like an alert; the red accent is a different shade from the critical red. Remembered per browser. *Couleur d'accent : dans les réglages, une huitaine de couleurs sobres qui changent toute l'interface : violet (par défaut), bleu, vert, bleu-vert, orange, rouge, rose, et un graphite noir et gris pour ceux qui ne veulent rien de coloré. Les couleurs d'état (vert, orange, rouge) ne changent pas, pour qu'une alerte ressemble toujours à une alerte ; l'accent rouge est d'une autre teinte que le rouge critique. Retenu par navigateur.*

## 1.4 · Setup from the browser

Installing and configuring without editing a single file: what makes beginners give up today.
*Installer et configurer sans éditer un seul fichier : c'est ce qui fait abandonner les débutants aujourd'hui.*

- [ ] A guided screen to add or edit a source (VMware, Proxmox, SNMP switches, Zabbix, Telegram, e-mail): enter, test, save. *Un écran guidé pour ajouter ou modifier une source : saisir, tester, enregistrer.*
- [ ] Buildings and networks editable from the cockpit. *Bâtiments et réseaux modifiables depuis le cockpit.*
- [ ] Secrets stay in `.env`, never shown again once saved; only logged-in admins can change settings. *Les secrets restent dans `.env`, jamais réaffichés ; seuls les admins connectés modifient les réglages.*
- [ ] First-run guide in the browser after `./setup.sh`, instead of terminal questions (the terminal assistant stays available). *Guide de premier démarrage dans le navigateur ; l'assistant en terminal reste disponible.*
- [ ] **`./setup.sh --doctor`**: checks containers, ports, disk space and each source, and says in plain words what to fix. *Vérifie les conteneurs, les ports, le disque et chaque source, et dit simplement quoi corriger.*
- [ ] **`./setup.sh --backup` and `--restore`**: one archive with settings and history, to move to another machine or come back after a mistake. *Une archive avec les réglages et l'historique, pour changer de machine ou revenir en arrière.*
- [ ] **Network report**: one printable page (PDF from the browser) with inventory, address plan, VLANs, hypervisors and open problems, without secrets. *Rapport réseau : une page imprimable (PDF depuis le navigateur) avec inventaire, plan d'adressage, VLAN, hyperviseurs et problèmes en cours, sans secrets.*
- [ ] "New version available" notice in the cockpit, opt-in. *Bandeau « nouvelle version disponible », à activer.*

## 1.5 · Connectors

Everything you can monitor becomes a connector you switch on. What is not switched on does not appear in the interface.
*Tout ce qui peut être supervisé devient un connecteur à activer. Ce qui n'est pas activé n'apparaît pas dans l'interface.*

- [ ] Existing sources reorganised as connectors: VMware, Proxmox, SNMP, Zabbix. *Les sources actuelles deviennent des connecteurs.*
- [ ] Menu and overview adapt to what is connected. *Le menu et la vue d'ensemble s'adaptent à ce qui est connecté.*
- [ ] Firewalls over SNMP (pfSense, OPNsense, FortiGate): WAN state, VPN tunnels. *Pare-feu en SNMP : état du WAN, tunnels VPN.*
- [ ] NAS over SNMP (Synology, TrueNAS): volumes, disk health. *NAS en SNMP : volumes, santé des disques.*
- [ ] UPS (NUT or SNMP): battery, load, runtime left. *Onduleurs (NUT ou SNMP) : batterie, charge, autonomie restante.*
- [ ] **VLANs on links**: untagged and tagged VLANs shown on each link when the switch gives them (U10, T20,30). *VLAN sur les liens : VLAN non tagué et tagués affichés quand le switch les donne.*
- [ ] **What changed**: new devices, devices that disappeared, addresses that moved since yesterday; optional alert when an unknown device appears. *Ce qui a changé : nouveaux équipements, disparus, adresses déplacées depuis hier ; alerte possible quand un appareil inconnu apparaît.*
- [ ] **Simple findings**, read-only: Telnet open, default SNMP community, admin page without HTTPS, second DHCP server. *Constats simples, en lecture seule : Telnet ouvert, communauté SNMP par défaut, page d'admin sans HTTPS, second serveur DHCP.*
- [ ] **Zabbix templates suggested from what was detected**: when Zabbix is enabled, the cockpit proposes the official Zabbix template that matches each detected device (firewall, NAS, UPS, switch) and shows its results. NetCockpit reuses Zabbix's integrations instead of rewriting them. *Modèles Zabbix proposés selon les équipements détectés : le cockpit réutilise les intégrations officielles de Zabbix au lieu de les réécrire.*
- [ ] Hyper-V inventory. *Inventaire Hyper-V.*

## 1.6 · Your cockpit

Everything works without touching anything; all customisation lives in one "Customise" screen, and "Reset" brings back the defaults.
*Tout marche sans rien toucher ; toute la personnalisation est dans un seul écran « Personnaliser », et « Réinitialiser » remet les réglages d'origine.*

- [ ] Choose which instruments the overview shows, and arrange them by drag and drop. *Choisir les instruments de la vue d'ensemble et les placer par glisser-déposer.*
- [ ] **Map layout**: move nodes and keep their position, colour per building, labels shown or hidden. *Carte personnalisable : déplacer les éléments et garder leur place, couleur par bâtiment, étiquettes affichées ou non.*
- [ ] A library of ready-made checks to switch on (certificates, DNS, AD replication, backups). *Une bibliothèque de contrôles prêts à activer (certificats, DNS, réplication AD, sauvegardes).*
- [ ] **Your own icons**: upload an icon per device, type or brand; it is used on the map and in the inventory. NetCockpit ships no brand logos. *Tes propres icônes : une icône par équipement, type ou marque, sur la carte et dans l'inventaire. NetCockpit ne fournit aucun logo de marque.*
- [ ] **Theme files**: a theme is one small file you can import, export and share; a few ready-made themes ship with NetCockpit. *Fichiers de thème : un thème est un petit fichier à importer, exporter et partager ; quelques thèmes prêts à l'emploi sont fournis.*
- [ ] **More languages for the interface**, chosen by the size of the self-hosting and sysadmin communities: German, Spanish, Portuguese (Brazil), Simplified Chinese first; then Italian, Polish, Russian, Japanese. One file per language, picked from the browser language. Each language is marked "needs review" until a native speaker has checked it, and corrections are welcome as first contributions. Guides stay in English and French. *D'autres langues pour l'interface : allemand, espagnol, portugais (Brésil), chinois simplifié d'abord ; puis italien, polonais, russe, japonais. Chaque langue reste marquée « à relire » tant qu'un natif ne l'a pas vérifiée ; les corrections sont de bonnes premières contributions. Les guides restent en anglais et en français.*

## Ideas · Idées

Proposals not scheduled yet; they join a version once the maintainer agrees. *Propositions pas encore programmées ; elles entrent dans une version une fois validées par le mainteneur.*

- **`./setup.sh --update --check`**: says which published version an update would install and lists its changes, without downloading or restarting anything. For admins who plan upgrades in a maintenance window. *Dit quelle version publiée la mise à jour installerait et ses changements, sans rien télécharger ni redémarrer. Pour les admins qui planifient leurs mises à jour sur un créneau de maintenance.*
- **Internet outage report**: from the internet probes NetCockpit already runs, a month of outages split into "router down", "internet down" (several public targets failing at once) and "DNS only", with start, end and duration, exported as Markdown or CSV. Something to attach to a ticket with the ISP or show to management. *Rapport de coupures internet : à partir des sondes déjà en place, un mois de coupures séparées en « routeur », « internet » (plusieurs cibles publiques en échec en même temps) et « DNS seul », avec début, fin et durée, exporté en Markdown ou CSV. À joindre à un ticket chez l'opérateur ou à montrer à la direction.*
- **Stability promise**: a short page saying what will not change without a major version: config keys, API paths, alert names, metric names. Admins can then build on NetCockpit without fearing the next update. *Promesse de stabilité : une page courte qui dit ce qui ne changera pas sans version majeure (clés de configuration, chemins de l'API, noms des alertes et des métriques), pour que les admins puissent s'appuyer dessus sans craindre la prochaine mise à jour.*
- **Servers still without the token**: while `AGENT_AUTH=optional`, the Setup screen names the servers that still send without the agent token, so the admin of an updated install knows exactly which agents to reinstall before requiring it. *Serveurs encore sans jeton : tant que `AGENT_AUTH=optional`, l'écran « Mise en route » nomme les serveurs qui envoient encore sans le jeton, pour que l'admin d'une installation mise à jour sache quels agents réinstaller avant de l'exiger.*
- **Prometheus cannot read the cockpit**: when the `cockpit` target is down in Prometheus (key edited by hand, firewall on the host), the Setup screen says so in one line with the fix (`./setup.sh`); nothing shows while it works. For admins who would otherwise only notice an empty Grafana graph days later. *Prometheus ne lit plus le cockpit : quand la cible `cockpit` est en panne dans Prometheus (clé modifiée à la main, pare-feu de la machine), l'écran « Mise en route » le dit en une ligne avec la correction (`./setup.sh`) ; rien ne s'affiche tant que ça marche. Pour les admins qui sinon ne verraient qu'un graphe Grafana vide, des jours plus tard.*
- **Weekly report for management**: every Monday, one page (HTML and PDF) with the week in numbers: availability of the Internet link and of the servers, incidents and how long they lasted, what is coming (full disks, certificates), devices added. It shows the work of the IT team without anyone writing it. *Le rapport de la semaine pour la direction : chaque lundi, une page (HTML et PDF) avec la semaine en chiffres : disponibilité du lien Internet et des serveurs, incidents et leur durée, ce qui arrive (disques pleins, certificats), équipements ajoutés. Elle montre le travail de l'équipe sans que personne ne l'écrive.*
- **Network history**: "since when?" answered at once. For each device and each switch port, a timeline of what happened: first seen, IP or port changed, silent, back. *L'historique du réseau : « depuis quand ? » a sa réponse tout de suite. Pour chaque équipement et chaque port de switch, une frise de ce qui s'est passé : vu pour la première fois, IP ou port changé, muet, revenu.*
- **Microsoft Teams channel**: alerts and the morning briefing posted in a Teams channel, through the Teams webhook Alertmanager already knows how to call (one URL in `.env`, like Discord). For IT teams in companies that work in Microsoft 365 and will not install Telegram. *Canal Microsoft Teams : les alertes et le brief du matin dans un canal Teams, par le webhook Teams qu'Alertmanager sait déjà appeler (une adresse dans `.env`, comme Discord). Pour les équipes des entreprises qui travaillent dans Microsoft 365 et n'installeront pas Telegram.*
- **3D view of the network**: an optional 3D map with racks and devices in volume, to show the network (a demo, a meeting). The flat map stays the daily view, easier to read. *Vue 3D du réseau : une carte 3D en option, avec baies et équipements en volume, pour montrer le réseau (démo, réunion). La carte à plat reste la vue de tous les jours, plus lisible.*

## Later · Plus tard

- Several vCenter, ESXi or Proxmox endpoints. *Plusieurs vCenter, ESXi ou Proxmox.*
- Single sign-on (OIDC) in front of the cockpit. *Authentification unique (OIDC).*

## What NetCockpit will stay · Ce qui ne changera pas

- **Read-only**: it observes, it never changes your network or your hypervisors. *Lecture seule : il observe, il ne modifie rien.*
- **One screen first**: new features must not make the overview harder to read. *Un écran d'abord : une nouveauté ne doit pas rendre la vue d'ensemble moins lisible.*
- **Self-hosted, no account, no telemetry.** *Auto-hébergé, sans compte, sans télémétrie.*
