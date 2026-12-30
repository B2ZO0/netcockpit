<div align="center">

<img src="docs/images/logo.svg" width="120" alt="Logo NetCockpit">

# NetCockpit

### Toute ton infrastructure, en direct, dans un seul cockpit.

**Cockpit de supervision réseau pour les équipes informatiques. Une commande installe Prometheus, Grafana, Loki et Zabbix,<br>puis affiche en direct la carte du réseau, les serveurs, VMware et Proxmox, les alertes et un écran pour la télé du bureau.<br>Auto-hébergé, en lecture seule, sécurisé par défaut.**

[![CI](https://github.com/B2ZO0/netcockpit/actions/workflows/ci.yml/badge.svg)](https://github.com/B2ZO0/netcockpit/actions/workflows/ci.yml)
[![Version](https://img.shields.io/github/v/release/B2ZO0/netcockpit?color=8a6cff&label=version)](https://github.com/B2ZO0/netcockpit/releases)
[![Licence : MIT](https://img.shields.io/badge/licence-MIT-35d07f)](LICENSE)
[![Étoiles](https://img.shields.io/github/stars/B2ZO0/netcockpit?style=flat&color=d16bff&label=%C3%A9toiles)](https://github.com/B2ZO0/netcockpit/stargazers)
![Docker Compose](https://img.shields.io/badge/d%C3%A9ploiement-docker%20compose-2496ED?logo=docker&logoColor=white)
![Interface : English | Français](https://img.shields.io/badge/interface-English%20%7C%20Fran%C3%A7ais-4cc9f0)
[![Cité dans Awesome Proxmox VE](https://awesome.re/mentioned-badge.svg)](https://github.com/Corsinvest/awesome-proxmox-ve#monitoring)

[English](README.md) · **Français** · [**Démo en ligne**](https://b2zo0.github.io/netcockpit/) · [🎬 **Bande-annonce 1.3 (2 min)**](https://youtu.be/iojlLzfTnRY) · [📺 Mode télé (2 min)](https://youtu.be/iTcVKcgcrV8) · [Lancer la démo](#-démo-en-une-minute) · [Guide pas à pas](docs/demarrage.md) · [Comment ça marche](docs/comment-ca-marche.md) · [Comparatif](docs/comparaison.md) · [Documentation](docs/)

<a href="https://alternativeto.net/software/netcockpit/about/?utm_source=badge&utm_medium=referral"><img src="https://alternativeto.net/static/badges/badge-wide-dark.svg" alt="NetCockpit on AlternativeTo" height="40"></a>

<a href="https://youtu.be/iojlLzfTnRY"><img src="docs/images/demo.gif" alt="Démo NetCockpit : vue d'ensemble, chemin entre deux équipements, simulation d'un switch qui tombe, derniers jours rejoués, bâtiment en 3D, thème jour" width="100%"></a>

<sub>Tout ce qui est affiché vient de la démo intégrée : les noms et les adresses IP sont fictifs.</sub>

</div>

---

## Pourquoi NetCockpit ?

La plupart des équipes informatiques jonglent entre plusieurs outils (la console de l'hyperviseur, le contrôleur des switchs, un serveur de supervision, un tableur d'adresses IP), et le schéma réseau reste un fichier Visio que personne ne met à jour. Dans beaucoup d'entreprises, les switchs et le firewall sont même gérés par un prestataire, et l'équipe interne n'a **aucun accès administrateur** dessus.

NetCockpit **croise toutes les sources auxquelles tu as accès** : scan réseau, DNS Active Directory, NetBIOS, traceroute, vCenter ou ESXi, agents sur les serveurs, et SNMP quand tes switchs le permettent. Avec tous les accès, tu as tout ; sans accès administrateur au réseau, ça marche quand même. Il en tire une **vraie carte hiérarchique de l'infrastructure, mise à jour en direct**, avec les problèmes affichés dessus, et te dit en une phrase si tout va bien.

Il ne remplace ni Prometheus, ni Grafana, ni Zabbix : il **les installe, les configure, et ajoute ce qui leur manque**, un cockpit qui comprend tes sites, ton VMware et ton réseau sans que personne n'ait rien à dessiner.

## ✨ Points forts

- 🗺️ **Une vraie topologie, automatique.** Internet → opérateur → firewall → sites → réseaux → switchs → serveurs et ESXi → VM. Rien à dessiner, mise à jour toutes les 15 secondes.
- 🔌 **Qui est branché sur quel port ?** Le CDP/LLDP est lu **via les ESXi** et les serveurs Linux, sans toucher aux switchs. Avec un accès SNMP en lecture seule, tu obtiens la carte complète, port par port.
- 🧭 **Une carte qui répond.** Le chemin entre deux équipements, port par port et VLAN par VLAN. Qui serait coupé si ce switch tombait. Les pannes de la nuit, rejouées sur la carte. C'est une simulation : rien n'est coupé, rien n'est modifié.
- 🕸️ **Les VLAN, un journal, les sauvegardes de la nuit.** Où passe chaque VLAN et les liaisons mal réglées d'un côté ; ce qui a changé sur le réseau et quand ; les tâches Veeam et Proxmox qui ont échoué ou n'ont pas tourné.
- 🏢 **Ton bâtiment en 3D** *(bêta)*. Étage par étage, pièce par pièce, avec chaque équipement à sa vraie place et le problème montré du doigt.
- 🏷️ **De vrais noms, pas des IP.** DNS AD, NetBIOS (noms et MAC des PC Windows, même sur un site distant), noms vCenter et noms des agents.
- 🚦 **Pas de fausses alertes.** Un portable rentré à la maison apparaît *absent*, en gris. Le rouge est réservé aux serveurs, VM, hyperviseurs, firewalls, switchs et contrôleurs de domaine qui ne répondent plus.
- 🖥️ **VMware et Proxmox d'un coup d'œil.** Chaque hôte, ses VM (CPU, RAM, IP, OS), les datastores et les alarmes. Fonctionne avec un **vCenter, un ESXi seul ou Proxmox VE** (VM et conteneurs LXC, *expérimental*), toujours en lecture seule.
- 🔔 **Une seule chaîne d'alertes.** Prometheus, Loki et Zabbix passent tous par Alertmanager vers Telegram, Discord ou email, regroupés et dédoublonnés : si le firewall tombe, tu reçois un message, pas 80.
- ☕ **Un brief du matin.** Chaque matin de semaine à 8 h, un message court sur le même canal : ce qui est encore en panne, ce qui est tombé dans la nuit et revenu, les nouveaux équipements, les disques et certificats qui arrivent au bout cette semaine.
- 🤖 **Diagnostic IA, en option.** Un bouton « Analyser » sur chaque équipement et un briefing de la situation, avec une API d'IA dans le cloud ou un **modèle local** (Ollama : rien ne sort du réseau).
- ✈️ **Un vrai cockpit, pas un énième template d'admin.** Une phrase te dit où en est l'infra, la route vers Internet est tracée comme la ligne magenta d'un plan de vol, et les plans utilisent [B612](https://github.com/polarsys/b612), la police conçue par Airbus pour les écrans de cockpit. Thèmes nuit et jour, français et anglais.
- 📦 **Une seule commande, aucun YAML à écrire.** `./setup.sh` détecte ton réseau, pose quelques questions avec des valeurs par défaut, sauvegarde tes réglages et démarre tout. Le cockpit arrive en image toute prête (amd64 et arm64) : rien à compiler. Plus tard, `./setup.sh --update` passe à la dernière version publiée sans toucher à tes réglages ni à l'historique.

## 📸 Captures

| Vue d'ensemble | Le même écran, thème jour, en français |
|---|---|
| ![Vue d'ensemble](docs/images/overview.webp) | ![Le même écran, thème jour, en français](docs/images/overview-day-fr.webp) |
| **Le chemin entre deux équipements** | **Et si ce switch tombe ?** |
| ![Le chemin entre deux équipements](docs/images/topology-path.webp) | ![Et si ce switch tombe ?](docs/images/topology-whatif.webp) |
| **Rejouer : la panne de la nuit, sur la carte** | **Ton bâtiment en 3D (bêta)** |
| ![Rejouer : la panne de la nuit, sur la carte](docs/images/topology-replay.webp) | ![Ton bâtiment en 3D (bêta)](docs/images/building.webp) |
| **Les VLAN, et ce qui les relie** | **Switchs, port par port** |
| ![Les VLAN, et ce qui les relie](docs/images/vlans.webp) | ![Switchs, port par port](docs/images/switches.webp) |
| **Fiche équipement + analyse IA** | **VMware et Proxmox** |
| ![Fiche équipement + analyse IA](docs/images/device-ai.webp) | ![VMware et Proxmox](docs/images/vmware.webp) |
| **Sauvegardes, onduleurs, NAS, imprimantes** | **Mode télé pour le mur** |
| ![Sauvegardes, onduleurs, NAS, imprimantes](docs/images/services.webp) | ![Mode télé pour le mur](docs/images/tv-mode.webp) |

L'interface suit la langue du navigateur et le thème du système ; les deux se changent depuis la barre de gauche.

## ⚡ Démo en une minute

**Sans rien installer :** ouvre la [démo en ligne](https://b2zo0.github.io/netcockpit/) dans ton navigateur, ou regarde la [bande-annonce de 2 minutes](https://youtu.be/iojlLzfTnRY) (et la [vidéo de 4 minutes](https://youtu.be/G1qtRnapp1k) pour l'installation pas à pas).

La démo simule un réseau complet sur deux sites : firewall, 2 ESXi, 11 VM, switchs, bornes Wi-Fi, imprimantes, téléphones IP, PC, et quelques pannes. **Rien n'est scanné, aucun identifiant n'est nécessaire.**

```bash
git clone https://github.com/B2ZO0/netcockpit.git && cd netcockpit
docker compose -f docker-compose.demo.yml up --build
```

Ouvre ensuite **http://localhost:8088**. Sans Docker : `pip install pyyaml requests && python demo/demo.py`.

## 🧩 Fonctionnalités

| Domaine | Ce que tu obtiens |
|---|---|
| **Découverte** | Balayage nmap ping/ARP et empreinte des ports, noms NetBIOS, DNS inverse sur ton AD, détection automatique des contrôleurs de domaine, traceroute vers Internet, détection des nouveaux appareils |
| **Topologie** | Arbre hiérarchique avec regroupement, filtre par site, mode « problèmes seulement », export pour imprimer ou en PDF (pages A4 par bâtiment), SVG, draw.io (bêta, modifiable) et PNG, état en direct toutes les 15 s, mini-carte sur la vue d'ensemble |
| **Switchs** | CDP/LLDP via les ESXi (API vCenter) et les serveurs Linux (lldpd) ; carte complète en SNMP : voisins LLDP/CDP, tables MAC, ARP, état, vitesse et trafic des ports ; ou par le contrôleur UniFi, avec le PoE et les clients Wi-Fi |
| **VLAN** | Chaque VLAN avec son réseau, sa passerelle, ses ports et ses équipements ; ce qui route entre eux ; les liaisons réglées différemment à chaque bout |
| **Chemin, et si, rejouer** | Sur la carte : la route entre deux équipements, qui serait coupé si l'un tombait, les pannes des derniers jours rejouées |
| **Journal** | Nouveaux équipements, pannes et retours, prises et adresses qui changent, pour tout le réseau et par équipement |
| **Sauvegardes** | Dernière exécution des jobs Veeam, Proxmox VE et Proxmox Backup Server, alerte si l'une échoue ou ne tourne pas |
| **Onduleurs, NAS, imprimantes** | Autonomie restante, volumes et disques, toner, en SNMP ; un petit fichier par famille, facile à compléter |
| **VMware** | Hôtes, VM, datastores, alarmes, statistiques (vCenter ou ESXi seul), plus la supervision VMware native de Zabbix |
| **Serveurs** | Agent Grafana Alloy (Linux et Windows) : CPU, RAM, disques, services, systemd, journaux Windows, journald ; installation en une ligne, servie par le cockpit |
| **Mode télé** | Vue plein écran pour l'écran au mur du service : verdict, chiffres clés, problèmes en cours, carte et bâtiments, lisible de loin, mise à jour toute seule ([vidéo de 2 minutes](https://youtu.be/iTcVKcgcrV8)) |
| **Disponibilité** | Blackbox exporter : ICMP, TCP, HTTP(S) avec expiration des certificats, DNS |
| **Logs** | Loki : logs des serveurs + **récepteur syslog** (UDP/TCP 514) pour les firewalls et les switchs |
| **Alertes** | ~40 règles prêtes à l'emploi (panne, disque plein ou qui se remplit, CPU/RAM, datastore, alarmes vCenter, force brute SSH, erreurs disque, OOM, port de switch saturé, certificat, nouvel appareil…), Alertmanager → Telegram / Discord / email |
| **Zabbix** | Configuré automatiquement : modèle VMware, découverte SNMP, et chaque équipement important trouvé par le cockpit est déclaré dans Zabbix, rangé par site et par type |
| **Grafana** | 7 tableaux de bord fournis : vue d'ensemble (avec graphe), serveur, réseau et inventaire, VMware, switchs (SNMP), Zabbix, logs |
| **IA (option)** | API Anthropic ou toute API compatible OpenAI (OpenAI, Mistral, Ollama, LM Studio…), réponses dans la langue de l'interface |
| **Mise en route** | Une liste de contrôle qui se coche toute seule (bâtiments, noms, VMware, agents, notifications, Zabbix, SNMP), avec quoi faire et les commandes prêtes à copier |
| **Interface** | Français et anglais, thèmes nuit et jour, recherche au clavier (`/`), fonctionne hors ligne (aucun CDN, polices incluses) |

## 🧭 Comment la topologie est construite sans accès au réseau

```mermaid
flowchart LR
  subgraph Sources
    S1[Scan nmap<br/>ARP · ports]
    S2[DNS AD · NetBIOS]
    S3[traceroute]
    S4[API vCenter / ESXi<br/>CDP · LLDP des cartes des hôtes]
    S5[Agents Alloy + lldpd]
    S6[SNMP lecture seule<br/>LLDP · CDP · MAC · ARP]
    S8[Contrôleur UniFi<br/>ports · PoE · Wi-Fi]
    S7[Sondes Prometheus<br/>Alertmanager · Zabbix]
  end
  S1 & S2 & S3 & S4 & S5 & S6 & S8 --> M[(Modèle unifié<br/>fusion par IP · MAC · nom)]
  S7 --> M
  M --> T[Arbre hiérarchique<br/>Internet → firewall → sites → switchs → hôtes → VM]
  M --> V[Vues : ensemble · VMware · switchs · inventaire · alertes]
  M --> P[Cibles Prometheus<br/>+ hôtes Zabbix]
```

| Source | Apporte | Il faut |
|---|---|---|
| Scan | Tous les appareils actifs, ports ouverts, constructeur (MAC, réseau local) | Rien |
| DNS / NetBIOS | Noms des machines, MAC des PC Windows même sur un site distant | Tes serveurs DNS dans la config |
| Traceroute | Passerelle → routeurs → opérateur → Internet | Rien |
| vCenter / ESXi | Hôtes, VM, datastores, alarmes, **switch et port de chaque carte réseau des hôtes** | Un compte en lecture seule |
| Agents | Ressources, logs, switch et port des serveurs Linux physiques | Une commande par serveur |
| Contrôleur UniFi | Pareil pour UniFi, avec le PoE, les bornes et les clients Wi-Fi, sans SNMP | Un compte local avec le rôle View Only |
| Veeam, Proxmox Backup Server | Le résultat des sauvegardes de la nuit | Un compte avec le rôle Backup Viewer, un jeton d'API avec le rôle Audit |
| SNMP | Topologie complète port par port, trafic, erreurs | Une communauté ou un compte SNMPv3 en lecture seule, réglé sur tes switchs (ou demandé à qui les gère) |

## 🚀 Installation

**Prérequis :** une VM Linux (Debian 12 / Ubuntu 24.04), **2 vCPU et 4 Go de RAM minimum** (4 vCPU et 8 Go pour plusieurs centaines d'équipements), 30 Go de disque minimum (60 Go conseillés), Docker avec le plugin compose.

```bash
curl -fsSL https://get.docker.com | sh            # si Docker n'est pas installé
git clone https://github.com/B2ZO0/netcockpit.git && cd netcockpit
./setup.sh                                         # détecte ton réseau, pose quelques questions, démarre tout
```

L'assistant détecte le réseau local, la passerelle et les DNS, puis te demande tes bâtiments (ou sites), tes autres réseaux, VMware, le SNMP et Telegram. Chaque question a une valeur par défaut : Entrée suffit. Relance-le quand tu veux avec `./setup.sh --configure`.

**Petite machine (Raspberry Pi, petit conteneur) ?** `./setup.sh --light` installe seulement le cockpit, son scan et sa carte : un conteneur, les pannes vérifiées chaque minute, sans métriques, historique ni notifications. `./setup.sh --full` les ajoute plus tard sans réinstaller. [Ce que tu as](docs/demarrage.md#installation-légère).

👉 **Première installation ? Suis le [guide pas à pas](docs/demarrage.md)** : installation, bâtiments, compte VMware en lecture seule, Zabbix, agents, Telegram, switchs (Ubiquiti UniFi compris), dépannage. Ta situation est différente (plusieurs sites, sans AD, sans VMware, réseau chez un prestataire, homelab) ? Vois les **[cas pratiques](docs/cas-pratiques.md)**. Une fois lancé, l'écran **Mise en route** du cockpit suit ce qu'il reste à faire, avec les commandes prêtes à copier.

| Service | Adresse |
|---|---|
| **Cockpit** | `http://<IP>:8088` (mot de passe affiché par `./setup.sh`, `COCKPIT_PASSWORD`) |
| Grafana | `http://<IP>:3000` (admin / `GRAFANA_ADMIN_PASSWORD`) |
| Zabbix | `http://<IP>:8081` (Admin / `ZABBIX_ADMIN_PASSWORD`) |
| Prometheus · Loki · Alertmanager | sur la machine seulement : `127.0.0.1:9091` · `127.0.0.1:3101` · `127.0.0.1:9093` (depuis ton poste : `ssh -L 9091:127.0.0.1:9091 <machine>`, ou Grafana → Explore). Les agents envoient sur `:9090` et `:3100`, qui n'acceptent rien d'autre ; voir [SECURITY.md](SECURITY.md) |

Ensuite, installe les agents. Le cockpit sert lui-même les scripts :

```powershell
# Windows (PowerShell administrateur, sur le serveur)
Set-ExecutionPolicy -Scope Process Bypass -Force
iwr http://<IP>:8088/agents/windows/install.ps1 -OutFile $env:TEMP\install.ps1 -UseBasicParsing
& $env:TEMP\install.ps1 -Server <IP> -Token '<AGENT_TOKEN>'
```
```bash
# Linux
curl -fsSL http://<IP>:8088/agents/linux/install.sh | sudo bash -s <IP> --token '<AGENT_TOKEN>'
```

`<AGENT_TOKEN>` est le jeton des agents affiché à la fin de `./setup.sh` (`AGENT_TOKEN` dans `.env`) : la supervision n'accepte que les métriques et les journaux envoyés avec lui. L'écran « Mise en route » du cockpit donne les mêmes commandes avec ton adresse.

➡️ Guides détaillés : [guide pas à pas en français](docs/demarrage.md) · en anglais : [installation](docs/installation.md) · [configuration](docs/configuration.md) · [agents](docs/agents.md) · [topologie](docs/topology.md) · [alertes](docs/alerts.md) · [dépannage](docs/troubleshooting.md)

### Une mise à jour ne touche jamais à tes réglages

```bash
./setup.sh --update       # passe à la dernière version publiée, jamais au travail en cours, jamais en arrière
```

Les testeurs peuvent suivre la branche principale avec `./setup.sh --update --edge` (pas sur une supervision de production).

Ton `.env` et ton `config/cockpit.yml` ne sont **jamais versionnés ni écrasés** (le dépôt ne contient que le modèle `config/cockpit.example.yml`), l'historique vit dans les volumes Docker, et `setup.sh` copie tes réglages dans `backups/<date>/` avant chaque lancement. Détails dans [Upgrading](docs/installation.md#upgrading-your-settings-are-never-lost).

## 📨 Si quelqu'un d'autre gère ton réseau

Si tu gères toi-même tes switchs et ton firewall, voici les réglages à activer. Si c'est un prestataire, voici quoi lui demander :

1. Un accès **SNMP en lecture seule** (v2c ou v3) sur les switchs, le firewall et les routeurs, depuis l'IP de la supervision : carte complète port par port, trafic et erreurs.
2. L'**envoi des logs syslog** vers la supervision, sur le port 514.
3. **LLDP ou CDP activé** sur les ports des serveurs.
4. Son **accord pour le scan interne** (ping et quelques ports toutes les 30 minutes), pour ne pas déclencher son IDS.

## ❓ Questions fréquentes

**Faut-il un accès administrateur aux switchs ou au firewall ?** Non. Tout fonctionne sans ; le SNMP en lecture seule ajoute seulement le détail port par port.

**Est-ce que des données sortent du réseau ?** Non, sauf si tu actives l'IA avec un fournisseur dans le cloud. Avec un modèle local (Ollama), rien ne sort.

**Est-ce lourd ?** Moins qu'on ne croit. Mesuré en production sur un réseau d'entreprise (~230 équipements sur 2 bâtiments, 20 VM, 8 serveurs avec agent), toute la pile, Zabbix compris, occupe environ 1,2 Go de RAM (Prometheus et Grafana ~250 Mo chacun, Loki ~150 Mo, Zabbix ~250 Mo au total, le cockpit ~60 Mo) et moins de 5 % de CPU au repos. Prévois 4 Go pour être à l'aise, 8 Go pour un gros réseau ou une longue rétention.

**Peut-on l'installer à côté d'autres conteneurs ?** Oui. Il utilise les ports 8088, 3000, 9090, 3100 et 514 (plus 9091, 3101 et 9093 sur la machine seulement), et 8081 et 10051 quand Zabbix est activé.

**Seulement VMware ?** Non : **Proxmox VE** est aussi pris en charge (nœuds, VM, conteneurs LXC, stockages, avec un jeton d'API en lecture seule), plus tout serveur physique équipé d'un agent. Hyper-V est prévu.

> **Proxmox VE — expérimental.** Vérifié avec une API Proxmox simulée dans les tests automatiques ; pas encore testé sur un vrai serveur Proxmox — retours bienvenus. [Ouvre un ticket](https://github.com/B2ZO0/netcockpit/issues) pour dire ce qui marche ou non.

## ✅ Testé avec

Ce que NetCockpit a vraiment rencontré. **En service** : utilisé par le mainteneur sur un vrai réseau. **Simulé** : vérifié par des tests automatiques sur un faux équipement ou une fausse API, jamais sur le vrai. **Pas essayé** : devrait marcher avec le protocole standard, personne ne l'a encore dit.

| | État |
|---|---|
| VMware (ESXi, API vCenter) | En service (réseau d'entreprise, 20 VM) |
| Agents Windows Server | En service (2016) |
| Agents Linux | En service |
| Debian 12, Ubuntu 24.04 pour la machine de supervision | Installé de zéro sur les deux à chaque changement (CI) |
| Proxmox VE 7, 8, 9 | Simulé |
| Switchs en SNMP v2c et v3 : Cisco IOS, IOS XE et CBS, HPE Aruba CX, 2530 et 2930, Netgear, TP-Link, MikroTik, Juniper EX, D-Link | Simulé, d'après la documentation des constructeurs |
| Contrôleur UniFi Network : switchs, bornes, ports, PoE | Simulé |
| Sauvegardes : Veeam Backup & Replication, Proxmox VE (vzdump), Proxmox Backup Server | Simulé |
| Onduleurs (APC, norme UPS-MIB), NAS Synology, imprimantes réseau en SNMP | Simulé |
| Pare-feu, NAS, imprimantes, caméras, onduleurs | Marque reconnue ; rien de spécifique n'est lu |
| Raspberry Pi, autres machines arm64 | Pas essayé (une image existe) |

Le tien manque, ou marche mieux que ce qui est écrit ? `./setup.sh --report` affiche ce qui a été reconnu (marques, versions et nombres, sans adresse ni nom), et le formulaire [Works on my setup](https://github.com/B2ZO0/netcockpit/issues/new?template=works.yml) prend 30 secondes.

## 🔐 Sécurité

- Les envois des agents (9090, 3100) et le syslog (514) n'ont **pas d'authentification** : garde-les sur ton réseau interne, n'expose jamais ces ports sur Internet. 9090 et 3100 n'acceptent que les envois des agents : les métriques et les logs ne se consultent que sur la machine de supervision ou dans Grafana.
- Les secrets sont dans `.env` (droits 600), les sauvegardes dans `backups/` (droits 700). vCenter/ESXi n'a besoin que d'un rôle en **lecture seule**.
- L'IA est **désactivée par défaut**. Avec un fournisseur dans le cloud, les données de l'équipement analysé (nom, IP, alertes, extraits de logs) lui sont envoyées. Utilise un modèle local si ce n'est pas acceptable.

Pour signaler une faille : [SECURITY.md](SECURITY.md).

## 🗺️ Feuille de route

- [x] Interface en français et en anglais, thèmes nuit et jour
- [x] Mises à jour sans risque : réglages jamais versionnés, sauvegardes automatiques
- [x] Connexion par mot de passe au cockpit
- [x] Proxmox VE (nœuds, VM, LXC, stockages, expérimental) et mise à jour en une commande
- [ ] Des connecteurs à activer un par un (pare-feu, NAS, plus de switchs)
- [ ] La configuration depuis le navigateur, avec un guide
- [ ] Hyper-V, plusieurs vCenter / ESXi

Le plan complet, version par version, est dans [ROADMAP.md](ROADMAP.md).

Idées, traductions et pull requests bienvenues : voir [CONTRIBUTING.md](CONTRIBUTING.md).

## 🙏 Remerciements

NetCockpit assemble d'excellents projets open source, détaillés dans le [README anglais](README.md#-credits) : Prometheus, Alertmanager, Blackbox et SNMP exporter, Grafana, Loki, Alloy, Zabbix, Cytoscape.js, la police B612 (Airbus, Intactile Design et ENAC, licence SIL OFL), Nmap, pyVmomi, lldpd et net-snmp.

## ⚖️ Usage responsable

NetCockpit sert à surveiller **ton propre réseau**, ou un réseau que tu as le droit de surveiller. Il ne fait que lire (ping, ports, SNMP, API avec des comptes en lecture seule) et ne modifie jamais rien. Scanner un réseau sans autorisation est illégal dans la plupart des pays (en France, articles 323-1 et suivants du Code pénal). Préviens ton équipe sécurité ou ton prestataire avant le premier scan.

## 📄 Licence

[MIT](LICENSE). Les composants tiers gardent leur propre licence (voir `cockpit/static/lib/LICENSES.txt`).

---

<div align="center">

Créé par [Enzo Marechal](https://enzomarechal.fr) ([@B2ZO0](https://github.com/B2ZO0)), administrateur systèmes et réseaux junior.

### ⭐ Si NetCockpit te fait gagner du temps, une étoile aide d'autres admins à le trouver.

[![Star History Chart](https://api.star-history.com/svg?repos=B2ZO0/netcockpit&type=Date)](https://star-history.com/#B2ZO0/netcockpit&Date)

</div>
