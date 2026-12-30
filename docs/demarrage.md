# Guide pas à pas

De la VM vide au cockpit qui affiche tes bâtiments, ton VMware et tes alertes sur Telegram. Compte une heure, la plupart du temps passé à attendre le premier scan.

> 🇬🇧 English version: [getting-started.md](getting-started.md) · Ta situation est différente (plusieurs sites, sans AD, sans VMware, homelab…) ? [Cas pratiques](cas-pratiques.md)
>
> Dans le cockpit, l'écran **Mise en route** (le drapeau dans la barre de gauche) suit ta progression et donne les commandes prêtes à copier.

**Sommaire**

1. [Préparer la machine de supervision](#1-préparer-la-machine-de-supervision)
2. [Installer NetCockpit](#2-installer-netcockpit)
3. [Répondre à l'assistant](#3-répondre-à-lassistant)
4. [Découvrir le cockpit](#4-découvrir-le-cockpit)
5. [Ajouter un bâtiment ou changer d'adressage](#5-ajouter-un-bâtiment-ou-changer-dadressage)
6. [Connecter VMware (vCenter ou ESXi seul)](#6-connecter-vmware-vcenter-ou-esxi-seul)
7. [Zabbix](#7-zabbix)
8. [Installer les agents sur les serveurs](#8-installer-les-agents-sur-les-serveurs)
9. [Recevoir les alertes sur Telegram](#9-recevoir-les-alertes-sur-telegram)
10. [Voir les ports des switchs (SNMP, Ubiquiti UniFi)](#10-voir-les-ports-des-switchs-snmp-ubiquiti-unifi)
11. [Mettre à jour sans rien perdre](#11-mettre-à-jour-sans-rien-perdre)
12. [Dépannage](#12-dépannage)

---

## 1. Préparer la machine de supervision

Une VM Debian 12 ou Ubuntu 24.04 suffit : **2 vCPU, 4 Go de RAM, 30 Go de disque** au minimum (60 Go conseillés) ; 4 vCPU et 8 Go pour plusieurs centaines d'équipements. Machine plus petite ? Voir l'[installation légère](#installation-légère).

Elle doit pouvoir joindre **tous les réseaux à surveiller** (ping et quelques ports), l'**API de ton vCenter ou de ton ESXi** (port 443), et être joignable par les agents (ports 9090 et 3100). Donne-lui une IP fixe : c'est l'adresse que tu taperas dans ton navigateur.

```bash
apt update && apt install -y curl git unzip python3
curl -fsSL https://get.docker.com | sh
```

> Si quelqu'un d'autre gère ton réseau ou ta sécurité (prestataire, équipe sécurité), préviens-le avant le premier scan : un ping et quelques ports toutes les 30 minutes, pour qu'il ne le prenne pas pour une attaque.

## 2. Installer NetCockpit

```bash
cd /root                     # ou le dossier de ton choix : garde toujours le même
git clone https://github.com/B2ZO0/netcockpit.git
cd netcockpit
./setup.sh
```

Pas de git ? Télécharge le zip de la dernière version depuis la page *Releases*, décompresse-le, puis lance `./setup.sh` depuis le dossier obtenu. Avec git, l'image du cockpit est téléchargée toute prête ; sans git, elle est construite sur la machine (quelques minutes de plus).

`setup.sh` vérifie Docker, génère des mots de passe aléatoires dans `.env`, puis lance l'**assistant**.

### Installation légère

Sur une petite machine (Raspberry Pi, petit conteneur) qui ne peut pas porter toute la pile :

```bash
./setup.sh --light
```

Seul le cockpit tourne : un conteneur, une image d'environ 340 Mo. Tu gardes le scan, la carte, la vue Bâtiment, l'inventaire, les switchs (SNMP), VMware ou Proxmox, le mode télé, « Je m'en occupe » et Masquer. `setup.sh` demande 2 Go de disque libre au lieu de 10.

Une fois par minute, le cockpit vérifie quels équipements connus répondent : ping, et quelques ports pour ceux qui ignorent le ping. Un équipement critique (pare-feu, passerelle, ce que tu mets dans `watch`) ou l'accès Internet passe en panne après 2 vérifications sans réponse, un serveur ou un switch après 3. Un poste éteint ne déclenche rien, un équipement qui n'a jamais répondu non plus, et un pare-feu en panne fait une alerte, pas une par équipement derrière lui.

Ce que tu n'as pas : les agents des serveurs (CPU, RAM, disques, journaux), l'historique dans Grafana, les contrôles de sites web et de DNS, Zabbix, le brief du matin, et **les notifications** : une panne se voit à l'écran, aucun message ne part.

Tu les veux plus tard, sur la même machine ou après lui avoir donné plus de mémoire ?

```bash
./setup.sh --full      # ajoute le reste, sans réinstaller : réglages, mots de passe et inventaire restent
./setup.sh --light     # revient en arrière ; l'historique est gardé pour le prochain --full
```

Après `--full`, lance `./setup.sh --configure` pour Telegram et Zabbix. Le choix est gardé dans `.env` (`INSTALL_MODE`) : `./setup.sh` et `./setup.sh --update` le suivent. Pas encore essayé sur un vrai Raspberry Pi : les retours sont bienvenus.

## 3. Répondre à l'assistant

L'assistant détecte tout seul le réseau de la machine, sa passerelle et ses DNS, puis te pose quelques questions. La valeur proposée est entre crochets : **Entrée pour l'accepter**.

```text
  Assistant de configuration NetCockpit
  Détecté sur cette machine : réseau 192.168.10.0/24 · passerelle 192.168.10.254 · DNS 192.168.10.11, 192.168.10.12

Comment appelles-tu tes emplacements ?  1) Bâtiment  2) Site  3) Agence  [1] :
Nom du bâtiment où se trouve cette machine [Bâtiment 1] : Bâtiment A
Réseaux de « Bâtiment A » (séparés par des virgules) [192.168.10.0/24] :
Ajouter un autre bâtiment ? Son nom (Entrée pour terminer) : Bâtiment B
Réseaux de « Bâtiment B » (ex. 10.20.0.0/24) : 192.168.20.0/24
Ajouter un autre bâtiment ? Son nom (Entrée pour terminer) :
Serveurs DNS internes (contrôleurs de domaine) [192.168.10.11, 192.168.10.12] :
Adresse de la passerelle / du firewall [192.168.10.254] :
VMware : adresse du vCenter ou de l'ESXi (IP ou nom, Entrée pour passer) : 192.168.10.5
Utilisateur en lecture seule : supervision
Mot de passe de cet utilisateur (rien ne s'affiche) :
Contrôleur UniFi Network : adresse (Entrée pour passer) :
Switchs et firewall : communauté SNMP en lecture seule, ou v3 (Entrée pour passer) :
Notifications Telegram : jeton du bot (Entrée pour passer) :
Installer Zabbix (VMware natif, découverte SNMP, ~0,5 Go de RAM) ? o/n [o] :
```

Ce que chaque réponse change :

| Question | À quoi ça sert |
|---|---|
| Bâtiment, site ou agence | Le mot affiché partout dans l'interface (« Tous les bâtiments »). |
| Bâtiments et réseaux | Ce qui est scanné, et comment l'inventaire et la topologie sont regroupés. Un bâtiment peut avoir plusieurs réseaux. Un réseau s'écrit `192.168.20.0/24` (ou `192.168.20.0` : le `/24` est ajouté). |
| DNS internes | Les noms des machines (Active Directory) au lieu des adresses IP. Laisse vide si tu n'en as pas : l'écran Mise en route propose alors les contrôleurs de domaine qu'il trouve, sans s'en servir tant que tu n'as pas confirmé. |
| Passerelle / firewall | Surveillée en critique : si elle tombe, tout le reste est grisé au lieu de déclencher 80 alertes. |
| VMware, UniFi, SNMP, Telegram | Optionnels : Entrée pour passer, tu pourras les ajouter plus tard. |

Ensuite `setup.sh` démarre tout et affiche les adresses :

```text
  Cockpit    http://192.168.10.50:8088
  Grafana    http://192.168.10.50:3000   admin / GRAFANA_ADMIN_PASSWORD (dans .env)
  Zabbix     http://192.168.10.50:8081   Admin / ZABBIX_ADMIN_PASSWORD (dans .env)
```

Pour retrouver un mot de passe : `grep PASSWORD .env`.

## 4. Découvrir le cockpit

Ouvre `http://<IP de la VM>:8088`. Le premier scan prend **2 à 5 minutes**.

| Écran | Ce que tu y trouves |
|---|---|
| Vue d'ensemble | Une phrase qui dit si tout va bien, la route vers Internet, une mini-topologie, les problèmes en cours, ce qui va arriver (disques qui se remplissent, certificats qui expirent), tes bâtiments. |
| Topologie | L'arbre complet : Internet → firewall → bâtiments → réseaux → switchs → serveurs → VM, avec le trafic qui circule sur les liens. « Problèmes seulement » pour un écran mural, « Vue 3D » pour le bâtiment en 3D. **Bâtiment** (bêta, en haut de l'écran) dessine chaque bâtiment étage par étage (voir plus bas). |
| VMware | Chaque ESXi, ses VM, les datastores, les alarmes. |
| Switchs | Qui est branché sur quel port (via les ESXi, les serveurs Linux ou le SNMP). |
| Inventaire | Tous les équipements, filtrables, exportables en CSV. |
| Alertes | Tout ce qui ne va pas, quelle que soit la source (Prometheus, logs, Zabbix). |
| Journal | Ce qui a changé sur le réseau et quand : nouveaux équipements, pannes et retours, prises et adresses qui changent. |
| Services | Les sauvegardes de la nuit, les onduleurs, NAS et imprimantes, les sites web et leurs certificats, le DNS, Internet. |
| Mode télé | Pour l'écran au mur du service : tout sur un écran, en gros, sans menu (voir ci-dessous). |

En bas de la barre de gauche : la **pastille des sources** (vert = connecté, rouge = erreur, avec la raison), le bouton pour relancer un scan, **Personnaliser**, le thème jour/nuit et la langue. Sur téléphone, le bouton aux curseurs en haut ouvre les mêmes choix, et le bâtiment à afficher.

**« Je m'en occupe »** : chaque alerte a ce bouton. Ton prénom s'affiche alors à côté pour tes collègues (« Pris par Léa · 08:12 »), pour ne pas être deux sur la même panne. Clique sur ton prénom pour la rendre. Il disparaît tout seul une heure après la fin de l'alerte.

**Masquer** (bouton cloche à côté de « Je m'en occupe ») : cache une alerte pendant 1 heure, 24 heures, une durée au choix ou pour toujours, pour toute l'équipe. Elle sort de la vue d'ensemble, des compteurs, de l'écran télé et du brief du matin, et attend dans « Alertes masquées » en bas de l'écran Alertes, avec qui l'a masquée et jusqu'à quand, et « Réafficher ». Si elle s'aggrave (attention → critique), elle revient d'elle-même. Ses notifications (Telegram, Discord, e-mail) se taisent pendant la même durée, et reprennent avec « Réafficher » ou si elle s'aggrave ; si Alertmanager ne répond pas, le cockpit le dit.

**Ça va arriver** (vue d'ensemble) : les disques des serveurs avec agent qui seront vraiment pleins dans moins de 30 jours, les certificats des sites web qui expirent dans moins de 30 jours, et le stockage de virtualisation au-dessus de 80 %.

Une date n'est donnée que si on peut s'y fier. Une simple droite tirée sur la courbe d'un disque crie au loup chaque nuit pendant la sauvegarde, et le lendemain d'une grosse copie. NetCockpit regarde donc le moment le plus plein de chaque jour sur les 14 derniers jours, et ne donne une date que si :

- il a au moins 3 jours d'historique ;
- au moins 2 jours sur 3 finissent plus pleins que la veille (une vraie tendance, pas une copie ponctuelle) ;
- la hausse dépasse nettement ce que le disque bouge d'habitude d'un jour à l'autre ;
- les 3 derniers jours montent encore (la tâche qui le remplissait n'est pas finie).

Un disque vidé de temps en temps (rotation des logs, purge, sauvegardes gardées quelques jours) n'a une date que si chaque cycle finit plus haut que le précédent. Un disque qui ne s'est mis à monter que récemment compte dès que ses 3 derniers jours ont fini plus pleins. Un disque qui s'emballe (un log qui tourne en boucle) s'affiche en heures, dès qu'il est plus plein qu'à n'importe quel moment des jours d'avant et qu'il monte encore. La date est une fourchette quand le rythme des derniers jours diffère de la tendance longue, avec la raison en dessous et la courbe de chaque jour.

Testé sur des disques simulés, 600 de chaque sorte : aucune date pour les disques stables, les sauvegardes de nuit, les rotations de logs ou les copies ponctuelles ; la bonne date pour les disques qui se remplissent. Même soin pour l'alerte Prometheus **disque plein sous 24 h** : elle ne se déclenche plus pendant les sauvegardes de nuit.

**Marque et système** : la fiche de chaque équipement donne sa marque et, quand le SNMP le dit, son système (« Cisco · IOS », « Fortinet · FortiOS », « Synology · DSM »). C'est déduit du fabricant de la carte réseau et du SNMP : rien de plus n'est interrogé. La recherche trouve aussi par marque.

### Le schéma du réseau sur papier

Sur l'écran Topologie, **Exporter** :

- **Imprimer ou PDF** : des pages A4 en paysage, prêtes pour un classeur ou une passation. Une vue d'ensemble (la route vers Internet, chaque bâtiment avec ses réseaux et ce qu'il contient), puis chaque bâtiment : switchs et hyperviseurs en boîtes, les équipements derrière eux en listes, avec leur adresse et leur port de switch quand il est connu. Un grand bâtiment prend plusieurs pages, et chacune rappelle où elle s'accroche. Avec un bâtiment choisi en haut de l'écran, seulement ses pages. Choisis « Enregistrer au format PDF » dans la fenêtre d'impression pour avoir un fichier.
- **SVG** : les mêmes pages dans un seul fichier, net à toutes les tailles, pour un document ou pour Inkscape.
- **draw.io** (bêta) : la carte telle qu'elle est à l'écran, modifiable dans draw.io / diagrams.net.
- **PNG** : une image de la carte telle qu'elle est à l'écran.

Le nom de ton organisation (Personnaliser) est imprimé en haut. Les pages montrent ce qui a été vu sur le réseau, sans l'état des équipements : relis-les avant de les remettre à quelqu'un.

### La vue Bâtiment, étage par étage et pièce par pièce (bêta)

Sur l'écran Topologie, **Bâtiment** dessine chaque bâtiment en 3D comme une maison de poupée, étages écartés : des bureaux avec leur écran, leur tour et leur chaise, des baies réseau pour les switchs, des armoires de serveurs, les imprimantes, les bornes Wi-Fi sur leur mât, les téléphones posés sur les bureaux. Le trafic circule sur les câbles et monte entre les étages, et ce qui est en panne brille en rouge, avec une carte qui dit depuis quand, à quel étage, dans quelle pièce et sur quel port de switch. Le bâtiment grandit avec ce qu'il contient. Rien n'est jamais modifié sur le réseau : ce n'est qu'un dessin.

- **Pour regarder** : la molette zoome, glisser déplace la vue, ⟲ ⟳ tournent d'un quart de tour (quatre angles fixes, pour qu'un petit PC derrière un écran mural suive). **Clic sur un équipement** : sa fiche ; sur un **switch** : sa face avant avec tous ses ports ; sur un **étage** : son plan vu de dessus. Un équipement vu au travers de l'étage du dessus se clique aussi.
- **L'assistant propose tout, tout seul.** D'abord les étages : la salle serveurs reçoit le switch cœur, les serveurs et le pare-feu, puis chaque switch qui dessert des postes a son étage, dans l'ordre de leurs noms (« SW-ETAGE2 », « SW-FLOOR2 », « SW-2E » vont au 2e étage, « SW-RDC » au rez-de-chaussée). Puis les pièces : un local technique (ou une baie d'étage) à chaque étage pour ses switchs, son pare-feu et ses serveurs, et une pièce par réseau qui a des postes. Sans SNMP, un étage = un réseau.
- **Modifier le plan** l'ouvre vu de dessus, étage par étage :
  - **Ranger par réseau** : une pièce par réseau (VLAN) à chaque étage ; tu donnes un nom à chacune (« Administratif », « IT »…), son type (bureau, open space, salle de réunion, local technique) et son étage, tu ajoutes une plage d'adresses pour tes serveurs, et les pièces sont créées, à la taille de ce qu'elles contiennent. Les téléphones sont posés sur les bureaux.
  - **Glisse** un équipement dans une pièce, ou plusieurs à la fois (Maj+clic, ou un cadre tracé à la souris). Glisse un **réseau** de la liste de gauche sur une pièce : ses équipements de cet étage y vont ; sur l'étage, hors des pièces : il crée sa pièce. Un équipement qui change de réseau plus tard suit la règle, pas le glisser.
  - **+ Pièce**, puis déplace-la par l'onglet de son nom et redimensionne-la par ses coins. Dans une pièce : son nom, son type, **ce qui va dedans** (des réseaux comme `10.10.50.0/24`, des plages comme `10.10.0.10 → 10.10.0.40`, la plus précise gagne), ranger, ajuster la taille, supprimer.
  - **Grille** : fine (50 cm), 1 m ou 2 m, comme tu préfères ; gardée dans ton navigateur. **Étage** L × P m, ou tire le coin en bas à droite, pour agrandir l'étage.
  - Annuler et rétablir (Ctrl+Z, Ctrl+Y), flèches pour décaler, Suppr, Ctrl+A. Sans rien de sélectionné : le nom et l'usage de l'étage, à quel étage est chaque switch, l'angle de vue, l'ordre des étages.
  - **Enregistrer** le garde pour toute l'équipe, dans `data/building.json`. **Revenir à la proposition de l'assistant** repart de zéro. Un switch qui apparaît plus tard et dessert plusieurs équipements attend un étage, plutôt que d'être posé au mauvais.
- Sur la carte, **Vue 3D** ouvre le bâtiment.

La carte reste la vue par défaut de l'écran Topologie ; le bouton Bâtiment passe de l'une à l'autre et ton navigateur retient le choix. Lien direct : `#/topology?view=building`. Sur la vue d'ensemble, le bouton **3D** de chaque bâtiment l'ouvre directement. Une fois le plan enregistré, l'écran mural (mode télé) ajoute une page **Bâtiment** à sa rotation, à l'angle choisi par l'équipe ; `#/tv?page=building` l'épingle. Le plan enregistré s'affiche aussi sur la fiche de chaque équipement (« Étage : Étage 1 · Administratif »).

### Personnaliser (style Nouveau ou Classique)

Le bouton palette de la barre de gauche ouvre **Personnaliser**. Tout est gardé dans ton navigateur : chaque collègue garde ses réglages, rien à régler sur le serveur.

- **Réglages tout prêts** : *Écran mural* (sombre, gros texte, pages de 30 s), *Portable* (compact) ou *Classique*, en un clic. Ils ne touchent ni à ton nom, ni à ton logo, ni à tes cartes.
- **Style** : *Nouveau* (profondeur, lueur, trafic qui circule sur la carte, marque NetCockpit animée) ou *Classique* (l'apparence de la 1.2, à l'identique).
- **Effets visuels** : coupés = plus de mouvement ni de lueur. Coupés tout seuls si l'ordinateur demande moins d'animations. Un deuxième interrupteur les coupe seulement sur l'écran télé, pour un écran mural branché sur un petit PC.
- **Couleur d'accent** (violet, bleu, turquoise, vert, orange, bordeaux, rose, graphite ; avec l'orange et le bordeaux, « tout va bien » reste vert pour ne jamais ressembler à un problème), **thème** (sombre, clair, automatique) et **densité** (aérée ou compacte).
- **Ton organisation** : un nom et un logo (200 Ko maximum) en haut de l'écran.
- **Ton prénom**, pour « Je m'en occupe ».
- **Cartes de la vue d'ensemble** : masque celles dont tu ne te sers pas, et mets les autres dans ton ordre (glisse-les, ou utilise les flèches).
- **Plus d'options** : les pages du mode télé qui tournent, leur durée et la taille du texte pour un écran lointain ; les noms de bâtiments affichés dans ce navigateur.

Si un encadré orange indique « Réseaux vus mais pas encore déclarés », le cockpit a croisé des équipements dans un réseau qui n'appartient à aucun bâtiment. Ajoute ce réseau avec l'étape suivante, ou ignore-le si ce n'est pas un bâtiment.

### Le mode télé (un écran au mur)

L'icône d'écran en bas de la barre de gauche ouvre `http://<IP>:8088/#/tv`. En haut, toujours : « tout va bien » ou le nombre de problèmes, et l'heure. En dessous, les pages défilent toutes les 20 secondes :

| Page | Ce qu'elle montre |
|---|---|
| Vue globale | Les chiffres clés en très gros, les problèmes en cours, l'état de chaque bâtiment |
| Serveurs | CPU, RAM, disque et débit réseau de chaque serveur avec agent, les plus chargés d'abord |
| Réseau | La latence vers Internet sur 24 h, le débit des serveurs, les switchs (ports actifs, port le plus chargé avec le SNMP) |
| Alertes | La liste des problèmes, quand il y en a plus de trois |
| Carte | La topologie en grand |

Une page sans données (pas d'agent, pas de switch) n'apparaît pas. Les données se rechargent toutes les 20 secondes, et un bandeau rouge prévient si la télé perd le contact avec NetCockpit. Au clavier : **← →** pour changer de page, **Espace** pour figer, **Échap** pour sortir. Bouton **Plein écran** en bas à droite (il apparaît quand la souris bouge). Les pages, leur durée et la taille du texte se règlent dans **Personnaliser**, « Plus d'options », sur le navigateur de la télé. Options dans l'adresse : `#/tv?every=30` pour 30 secondes par page, `#/tv?page=servers` pour n'afficher qu'une page.

Pour que la télé (ou le mini-PC branché dessus) l'ouvre **sans mot de passe**, ajoute son adresse dans `.env`, puis `./setup.sh` :

```
COCKPIT_TRUSTED_NETWORKS=192.0.2.50/32
```

Mets seulement l'adresse de cet écran, jamais tout un réseau : chaque machine de la liste voit tout le cockpit sans se connecter (elle regarde seulement : lancer un scan ou une analyse IA demande toujours le mot de passe). Sans cette ligne, la télé demande le mot de passe au premier affichage, puis reste connectée 12 heures (`COCKPIT_SESSION_HOURS`). Ouvre-le par l'adresse IP ou le nom de la machine ; si la télé utilise un autre nom DNS, ajoute-le aussi au `.env` (`COCKPIT_HOSTNAMES=supervision.example.local`).

Pour que l'écran démarre tout seul sur le mode télé, lance le navigateur en mode kiosque au démarrage du mini-PC :

```
# Linux (Raspberry Pi, mini-PC)
chromium --kiosk --noerrdialogs --disable-infobars "http://192.0.2.10:8088/#/tv"
# Windows
"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe" --kiosk "http://192.0.2.10:8088/#/tv" --edge-kiosk-type=fullscreen
```

## 5. Ajouter un bâtiment ou changer d'adressage

Tout se fait en relançant l'assistant :

```bash
cd /root/netcockpit          # ton dossier d'installation
./setup.sh --configure
```

Il repart de ta configuration actuelle : Entrée garde chaque valeur, et tu ne modifies que ce qui change.

**Passage à un nouvel adressage** (par exemple de `192.168.x` à `10.x`) : relance l'assistant et remplace les réseaux de chaque bâtiment. Pendant la transition, mets l'ancien et le nouveau, séparés par une virgule (`192.168.10.0/24, 10.1.0.0/24`), puis retire l'ancien une fois la bascule terminée. Les équipements qui ne répondent plus à leur ancienne adresse passent en gris (*absents*), pas en rouge.

Pour les réglages fins (noms forcés, équipements critiques, sites web à surveiller), édite `config/cockpit.yml` à la main, puis `docker compose restart cockpit`. Toutes les options sont décrites dans [configuration.md](configuration.md).

## 6. Connecter VMware (vCenter ou ESXi seul)

NetCockpit n'a besoin que d'un compte en **lecture seule**.

**Avec un vCenter** : *Administration → Single Sign On → Users and Groups*, crée `supervision@vsphere.local`. Ensuite, sur la racine de l'inventaire : *Permissions → Add*, rôle **Read-only**, coche *Propagate to children*.

**Avec un ESXi seul** (sans vCenter), dans l'interface web de l'ESXi :

1. *Gérer → Sécurité et utilisateurs → Utilisateurs → Ajouter un utilisateur* : `supervision` et un mot de passe.
2. *Hôte* (clic droit) *→ Autorisations → Ajouter un utilisateur* : `supervision`, rôle **Lecture seule**, propager à tous les enfants.

Puis `./setup.sh --configure` et réponds à la question VMware avec l'IP de l'ESXi ou du vCenter. Dans le cockpit, la pastille **vCenter** passe au vert et l'écran VMware se remplit en une minute.

Bonus : le cockpit lit le **CDP/LLDP des cartes réseau des ESXi**, et sait ainsi sur quel switch et quel port chaque hôte est branché, sans accès aux switchs.

### Proxmox VE

> **Expérimental.** Vérifié avec une API Proxmox simulée dans les tests automatiques ; pas encore testé sur un vrai serveur Proxmox — retours bienvenus dans les [tickets](https://github.com/B2ZO0/netcockpit/issues).

NetCockpit lit Proxmox avec un **jeton d'API en lecture seule** : il ne peut rien démarrer, arrêter ni modifier. Sur un nœud Proxmox, en root :

```bash
pveum user add netcockpit@pve
pveum acl modify / --users netcockpit@pve --roles PVEAuditor
pveum user token add netcockpit@pve cockpit --privsep 0
```

La dernière commande affiche le **secret du jeton** une seule fois : copie-le. Puis `./setup.sh --configure` : donne l'adresse d'un nœud (un seul suffit pour tout le cluster), l'identifiant `netcockpit@pve!cockpit` et le secret. La pastille **Proxmox** passe au vert et l'écran Virtualisation affiche chaque nœud, ses VM, ses conteneurs LXC et les stockages.

- **IP des VM** : pour les conteneurs LXC, elle est lue directement. Pour les VM, le cockpit la retrouve par l'adresse MAC vue pendant le scan du réseau. Aucun agent invité n'est nécessaire.
- **VMware et Proxmox ensemble** : les deux peuvent être connectés en même temps, tout s'affiche sur le même écran.
- **Certificat** : le certificat auto-signé de Proxmox est accepté par défaut. Avec un vrai certificat, mets `PROXMOX_VERIFY_TLS=true` dans `.env`.
- Le connecteur Proxmox est récent : si quelque chose s'affiche mal chez toi, ouvre un ticket avec ta version de Proxmox.

## 7. Zabbix

Zabbix est installé et **configuré automatiquement** : modèle VMware natif, découverte SNMP, et tous les équipements importants trouvés par le cockpit y sont déclarés, rangés par bâtiment et par type (toutes les 30 minutes).

- Adresse : `http://<IP de la VM>:8081`, utilisateur `Admin`, mot de passe `ZABBIX_ADMIN_PASSWORD` dans `.env`.
- Au **premier démarrage**, Zabbix crée sa base : compte **2 à 3 minutes** avant qu'il réponde. Pendant ce temps, la pastille Zabbix est rouge, c'est normal.
- Si elle reste rouge, ouvre la pastille des sources : la raison s'affiche sous « Zabbix ». Puis voir [Dépannage](#12-dépannage).
- Pas besoin de Zabbix ? Réponds `n` dans l'assistant : tu économises environ 0,5 Go de RAM (plus sur un gros réseau), et le reste fonctionne pareil.

## 8. Installer les agents sur les serveurs

Les agents remontent CPU, RAM, disques, services et journaux. Le cockpit sert lui-même les scripts d'installation.

**Le plus simple :** dans le cockpit, écran **Mise en route** (le drapeau), étape « Installer l'agent », clique sur **Afficher le jeton dans les commandes**. Les commandes sont alors complètes : copie celle de ton serveur et colle-la. Sinon, remplace `<AGENT_TOKEN>` ci-dessous par le jeton affiché à la fin de `./setup.sh`, sans les `< >`.

**Windows** (PowerShell **administrateur**, sur le serveur) :

```powershell
Set-ExecutionPolicy -Scope Process Bypass -Force
iwr http://<IP de la VM>:8088/agents/windows/install.ps1 -OutFile $env:TEMP\install.ps1 -UseBasicParsing
& $env:TEMP\install.ps1 -Server <IP de la VM> -Token '<AGENT_TOKEN>'
```

**Linux** :

```bash
curl -fsSL http://<IP de la VM>:8088/agents/linux/install.sh | sudo bash -s <IP de la VM> --token '<AGENT_TOKEN>'
```

Remplace `<AGENT_TOKEN>` par le **jeton des agents** : il est affiché à la fin de `./setup.sh`, ou sur la VM de supervision avec `grep AGENT_TOKEN= .env`. La supervision refuse les métriques et les journaux envoyés sans lui : une autre machine du réseau ne peut pas envoyer de fausses données. L'écran « Mise en route » du cockpit donne ces commandes avec ton adresse, et avec un contrôle de l'empreinte du script : prends plutôt celles-là. Sous Windows, le jeton est gardé dans `C:\ProgramData\NetCockpit`, un dossier que l'installation donne au groupe Administrateurs et ferme à tous sauf SYSTEM et les administrateurs, même s'il existait déjà. Le fichier du jeton reçoit en plus ses propres droits, sans rien hériter du dossier : il reste fermé même si quelqu'un rouvre un jour le dossier. Sur un serveur installé avant, relance simplement la commande d'installation pour l'appliquer.

Le serveur apparaît dans « Serveurs avec agent » en une minute. Si l'installation se termine par « La supervision refuse cet agent », le jeton manque ou il est faux. Détails : [agents.md](agents.md).

**Mise à jour depuis une version sans jeton** : les serveurs déjà installés continuent de fonctionner. `./setup.sh` met `AGENT_AUTH=optional`, qui accepte aussi les agents qui n'envoient pas de jeton. Réinstalle l'agent de chaque serveur avec les commandes ci-dessus, puis exige le jeton : `sed -i 's/^AGENT_AUTH=.*/AGENT_AUTH=required/' .env && ./setup.sh`. L'écran « Mise en route » te le rappelle tant que ce n'est pas fait.

## 9. Recevoir les alertes sur Telegram

1. Dans Telegram, écris à **@BotFather** : `/newbot`, choisis un nom. Il te donne un **jeton** (`123456789:AA…`).
2. Écris un premier message à ton nouveau bot (ou ajoute-le au groupe de l'équipe).
3. Ouvre `https://api.telegram.org/bot<JETON>/getUpdates` dans un navigateur : le nombre après `"chat":{"id":` est ton **chat id** (négatif pour un groupe).
4. `./setup.sh --configure`, réponds aux questions Telegram.

Discord ou email : renseigne `DISCORD_WEBHOOK_URL` ou `ALERT_EMAIL_TO` et `SMTP_*` dans `.env`, puis `./setup.sh`.

### Le brief du matin

Dès qu'un canal est configuré, NetCockpit envoie chaque matin de semaine à **8 h** un message court sur ce même canal :

- ce qui est **encore en panne** ;
- ce qui est **tombé puis revenu** depuis le brief précédent, avec l'heure et la durée (le brief du lundi couvre le week-end) ;
- les **nouveaux équipements** vus par le scan ;
- les **disques** des serveurs avec agent qui seront pleins d'ici 7 jours, au rythme où ils se remplissent ;
- les **certificats** des sites surveillés (`http_checks`) qui expirent d'ici 7 jours.

Une rubrique vide n'apparaît pas ; une nuit calme tient en deux lignes.

Pour le voir ou l'envoyer tout de suite : écran **Mise en route** → **Brief du matin** → *Voir le brief maintenant* ou *L'envoyer maintenant*.

Pour changer l'heure, les jours ou la langue, modifie ces lignes dans `.env`, puis `./setup.sh` :

```bash
MORNING_BRIEFING=07:45        # off = pas de brief
MORNING_BRIEFING_DAYS=1-5     # 1 = lundi … 7 = dimanche ; 1-7 = tous les jours
NOTIFY_LANG=fr                # ou en
```

L'heure est celle du fuseau `TZ` de `.env`. Si le cockpit était arrêté à l'heure prévue, le brief part à son redémarrage, jusqu'à 2 h après ; au-delà, il attend le lendemain. Le message passe par Alertmanager, comme les alertes : le cockpit n'a besoin d'aucun jeton Telegram ni mot de passe SMTP.

## 10. Voir les ports des switchs (SNMP, Ubiquiti UniFi)

Sans rien faire, le cockpit reconnaît les switchs vus par les ESXi (CDP/LLDP) et par les serveurs Linux équipés de l'agent. Pour la **carte complète port par port** (qui est branché où, trafic, erreurs), il faut un accès **SNMP en lecture seule** :

- **Switchs gérés par quelqu'un d'autre (prestataire)** : demande-lui une communauté SNMP v2c ou un compte SNMPv3 en lecture seule, autorisé depuis l'IP de la VM.
- **Ubiquiti UniFi** : connecte le [contrôleur](#contrôleur-unifi) plus bas, ça marche pour tous les switchs UniFi et sans SNMP. En SNMP à la place : dans *UniFi Network → Settings → CyberSecure → Traffic Logging*, active **SNMP** en version v1/v2c et choisis une communauté (change `public`). Les switchs **USW Flex et Ultra ne gèrent pas le SNMP** ([documentation Ubiquiti](https://help.ui.com/hc/en-us/articles/33502980942615-SNMP-Monitoring-in-UniFi-Network)). Les switchs UniFi annoncent aussi leurs voisins en LLDP, ce que le cockpit lit via les ESXi. Sans passerelle UniFi sur le site, la page l'indique et le réglage peut ne pas arriver aux switchs : vérifie avec `snmpget -v2c -c 'communauté' IP-du-switch 1.3.6.1.2.1.1.5.0` (paquet `snmp`) avant de le donner à l'assistant.
- **Cisco** : `snmp-server community <communauté> RO` (avec une ACL limitée à l'IP de la VM, c'est mieux).
- **SNMPv3** (un nom et des mots de passe au lieu d'un mot partagé, rien de lisible sur le réseau ; souvent exigé avec Cisco ou Aruba) : crée un compte en lecture seule sur les switchs, puis réponds `v3` à la question SNMP de l'assistant. Il demande le nom, l'authentification (SHA, SHA256…), le chiffrement (AES, AES256…) et leurs mots de passe, qui restent dans `.env`. Sur un Cisco Catalyst :

  ```
  snmp-server group NETCOCKPIT v3 priv
  snmp-server group NETCOCKPIT v3 priv context vlan- match prefix
  snmp-server user netcockpit NETCOCKPIT v3 auth sha <mot de passe> priv aes 128 <mot de passe>
  ```

  La deuxième ligne laisse NetCockpit lire la table MAC de chaque VLAN ; sans elle, les ports s'affichent mais pas ce qui y est branché. Avec AES 192 ou 256 sur Cisco, choisis `AES192C` ou `AES256C`. Si un compte v3 et une communauté sont réglés tous les deux, chaque équipement est interrogé d'abord avec le compte v3. Zabbix n'utilise que la communauté.

Puis `./setup.sh --configure` : réponds à la question SNMP avec la communauté (ou `v3`), puis les IP des switchs et du firewall. L'écran **Switchs** affiche chaque port en moins de 5 minutes.

Les switchs Cisco (IOS, IOS XE, CBS), HPE Aruba (CX, 2530, 2930), Netgear, TP-Link, MikroTik, Juniper EX et D-Link sont reconnus par marque et modèle, chacun avec sa façon de numéroter ses ports. C'est testé sur des réponses simulées, écrites d'après la documentation des constructeurs, pas encore sur le matériel : si un port, un voisin ou un modèle est faux chez toi, [dis-le](https://github.com/B2ZO0/netcockpit/issues/new?template=works.yml).

### VLAN et inter-VLAN

Écran Switchs, onglet **VLAN**. Dès que les switchs répondent en SNMP, NetCockpit montre :

- **Qui relie les réseaux** : le switch cœur, le routeur ou le pare-feu qui a une adresse dans plusieurs VLAN. Clique sur deux VLAN pour voir le chemin entre eux. Pour voir le pare-feu, autorise-lui le SNMP en lecture et ajoute son adresse dans `snmp.devices`. Le chemin dit par où ça passe, pas ce que les règles du pare-feu autorisent : elles ne se lisent pas en SNMP.
- **Les liaisons à vérifier** : deux switchs reliés dont les ports ne laissent pas passer les mêmes VLAN (un VLAN envoyé par l'un et refusé par l'autre, ou un VLAN sans étiquette différent à chaque bout). Les liaisons à plusieurs câbles (LACP) ne sont pas comparées.
- **Où passe chaque VLAN** : son réseau, sa passerelle, les ports de chaque switch, et les équipements branchés dessus quand tu ouvres la ligne. « (déduit) » veut dire qu'aucune passerelle n'a été lue : c'est le réseau de la plupart de ses équipements.

Le VLAN d'un équipement est aussi sur sa fiche et dans l'export de l'inventaire. NetCockpit ne fait que lire : la correction se fait sur le switch. Les switchs UniFi lus par le contrôleur ne donnent pas encore leurs VLAN.

### Contrôleur UniFi

> **Expérimental.** Vérifié avec un contrôleur simulé dans les tests automatiques ; pas encore testé sur un vrai. [Dis ce qui marche ou pas](https://github.com/B2ZO0/netcockpit/issues/new?template=works.yml).

Avec des switchs ou des bornes UniFi, NetCockpit peut lire le **contrôleur UniFi Network** (une passerelle, une CloudKey, ou l'application sur un serveur) au lieu du SNMP. Il affiche chaque port (lien, vitesse, puissance PoE, trafic, ce qui est branché), chaque borne avec les appareils sur son Wi-Fi, et quel switch dépend de quel autre. Ça marche pour les USW Flex et Ultra, qui n'ont pas de SNMP, et sans passerelle UniFi.

1. Dans UniFi Network, *Settings → Admins & Users* : crée un administrateur avec *Restrict to local access only* et le rôle **View Only**. Un compte lié à ui.com demande un deuxième facteur et ne marche pas ici.
2. `./setup.sh --configure` : donne l'adresse du contrôleur, puis ce compte. Sans port, NetCockpit essaie 8443 (application sur un serveur), 443 (passerelle, CloudKey) et 11443 (UniFi OS Server) ; sinon écris-le : `https://192.0.2.10:8443`.
3. L'écran **Switchs** se remplit en deux minutes.

- **Lecture seule** : à part se connecter, NetCockpit ne fait que lire. Les clés que le contrôleur met dans ses réponses ne sont jamais gardées.
- **Plusieurs sites UniFi** : tous ceux que le compte peut voir sont lus. Un seul : `UNIFI_SITE=nom` dans `.env`.
- **D'autres marques à côté d'UniFi** : les deux marchent ensemble, le SNMP pour les autres. Un switch UniFi lu aussi en SNMP n'apparaît qu'une fois, avec les ports du contrôleur.
- Un appareil que le scan n'a pas vu est nommé sur son port, mais pas ajouté à l'inventaire : ajoute son réseau à la configuration.
- Le contrôleur ne répond plus : une alerte au bout de 10 minutes (installation complète), et les derniers ports connus restent à l'écran une heure.

### Onduleurs, NAS et imprimantes

Ajoute leurs adresses dans `snmp.devices`, à côté des switchs (`./setup.sh --configure`, question SNMP), et autorise le SNMP en lecture sur chacun. NetCockpit les reconnaît tout seul et les montre dans l'écran **Services** et sur leur fiche :

- **Onduleurs** : sur secteur ou sur batterie, charge, autonomie restante, puissance utilisée. APC / Schneider, et tous ceux qui suivent la norme (Eaton, Riello, Socomec, CyberPower, Vertiv…).
- **NAS** : Synology, avec ses volumes, ses disques et sa température.
- **Imprimantes** : toner, encre et tambours restants, pages imprimées.

Ils sont lus toutes les 2 minutes. Une alerte part quand un onduleur passe sur batterie, quand un volume est dégradé ou presque plein, quand un disque lâche ; un toner bas n'est qu'une information. Une autre marque ? Chaque famille est un petit fichier dans [`cockpit/app/profiles`](../cockpit/app/profiles/README.md) : ajoute la tienne sans écrire de code, et partage-la.

### Les sauvegardes de la nuit

Dans l'écran **Services** : chaque sauvegarde avec son résultat, sa dernière exécution et la prochaine. Une alerte part quand l'une échoue ou ne tourne pas. En lecture seule : NetCockpit ne lance, n'arrête et ne modifie jamais une sauvegarde.

- **Proxmox VE** : rien à faire, les sauvegardes (vzdump) sont lues avec le jeton de la virtualisation. Les VM qui ne sont dans aucun job sont listées.
- **Veeam Backup & Replication** (version 11 ou plus) : dans Veeam, *Users and Roles*, donne le rôle **Backup Viewer** à un compte de service, sans deuxième facteur. Puis `./setup.sh --configure`, avec le compte écrit `DOMAINE/compte`. La machine de supervision doit joindre le port 9419 du serveur Veeam.
- **Proxmox Backup Server** : *Configuration → Access Control → API Token*, puis une permission sur `/` avec le rôle **Audit**, pour l'utilisateur et pour le jeton. Puis `./setup.sh --configure`.

### Poser des questions à la carte

Trois boutons en haut de la **Topologie**, et deux sur chaque fiche :

- **Chemin** : choisis deux équipements (en tapant leur nom ou en les cliquant sur la carte). La route s'allume, avec les ports, le trafic et l'équipement qui fait passer d'un VLAN à l'autre. Si un équipement ne répond pas, tu vois où ça s'arrête.
- **Et si ça tombe ?** : choisis un switch ou un hyperviseur et vois qui serait coupé. Sans choix, la liste des équipements dont dépend le plus de monde. C'est une simulation : rien n'est coupé.
- **Rejouer** : les pannes et les retours des dernières 24 h, 7 ou 30 jours, rejoués sur la carte à partir du Journal.

Tout est calculé d'après les liaisons que NetCockpit voit (LLDP, CDP, SNMP). Une liaison qu'il ne voit pas est signalée, et un équipement dont le port est inconnu n'est pas compté. Les règles d'un pare-feu ne se lisent pas : le chemin peut exister et être bloqué.

### Le journal

L'écran **Journal** écrit tout seul ce qui change : un équipement apparaît, ne répond plus puis revient (avec la durée), change de prise ou d'adresse, une VM est éteinte, un équipement n'est plus vu depuis une semaine. Chaque fiche a son propre historique. Un ping perdu ou un scan incomplet n'est pas noté, un poste éteint le soir non plus. Les deux premières heures, NetCockpit apprend ce qui est déjà là et n'annonce aucun nouvel équipement. Gardé 6 mois dans `data/history.json`, sur ta machine seulement.

### À améliorer

Écran **Alertes**, onglet **À améliorer** : ce que NetCockpit sait déjà et qui mérite un coup d'œil. Telnet ouvert, page d'administration sans HTTPS, système qui ne reçoit plus de mises à jour de sécurité (ou bientôt plus), communauté SNMP d'usine, VLAN réglés différemment aux deux bouts d'une liaison, VM dans aucune sauvegarde. Ce n'est pas un scan de sécurité : aucun mot de passe n'est essayé et rien de plus n'est envoyé sur le réseau. **Masquer** met un point de côté dans ton navigateur.

## 11. Mettre à jour sans rien perdre

```bash
cd /root/netcockpit          # TOUJOURS le dossier où NetCockpit est déjà installé
./setup.sh --update          # passe à la dernière version publiée, puis met tout à jour
```

Sans git (installation par archive) : décompresse la nouvelle version DANS ce même dossier, puis lance `./setup.sh`.

**Tu reçois seulement les versions publiées** (celles de la page [Releases](https://github.com/B2ZO0/netcockpit/releases), testées sur un vrai réseau), jamais le travail en cours :

- `./setup.sh --update` passe à la **dernière version publiée** et affiche son numéro et ses changements.
- Il ne revient **jamais en arrière**. Si ton dossier est déjà plus récent que la dernière version publiée (c'est le cas si tu as installé NetCockpit depuis la branche principale avant la 1.2), il le dit et ne change rien : tu passeras tout seul à la prochaine version publiée. Même chose si tu as fait tes propres commits : ils ne sont jamais effacés.
- Pour **tester** le travail en cours (sur une machine de test, pas sur ta supervision de production) : `./setup.sh --update --edge`, qui suit la branche `main` comme avant.

- Ton `.env` (mots de passe, VMware, Telegram) et ton `config/cockpit.yml` (bâtiments, réseaux) **ne sont jamais écrasés** : ils ne font pas partie du projet téléchargé.
- `setup.sh` les copie dans `backups/<date>/` avant chaque lancement (les 10 dernières copies sont gardées).
- L'historique, la base Zabbix et Grafana sont dans des volumes Docker : ils restent.
- L'image du cockpit est **téléchargée toute prête** (`ghcr.io/b2zo0/netcockpit`), exactement celle du code téléchargé : rien à compiler. Si elle ne peut pas être téléchargée, elle est construite sur la machine, comme avant.
- Si tu décompresses par erreur la mise à jour dans **un autre dossier**, `setup.sh` le détecte et s'arrête sans rien modifier, en te donnant le bon dossier.

## 12. Dépannage

| Ce que tu vois | Cause probable et solution |
|---|---|
| Le cockpit affiche « Site A », « 10.10.0.x », DC01, DC02 | C'est la configuration d'exemple de la démo. Relance `./setup.sh --configure`. |
| Un réseau n'apparaît pas | Il n'est déclaré dans aucun bâtiment : `./setup.sh --configure`. Vérifie aussi que la VM le joint : `ping <une IP de ce réseau>`. |
| Le graphe du réseau est vide dans Grafana, ou la cible `cockpit` est en panne dans Prometheus | Prometheus et Grafana lisent le cockpit avec leur propre clé (`COCKPIT_METRICS_KEY` dans `.env`). Si tu l'as modifiée ou vidée : supprime la ligne et lance `./setup.sh`, qui crée une nouvelle clé et la donne aux trois. |
| Changer le mot de passe du cockpit | Dans `.env`, modifie la ligne `COCKPIT_PASSWORD=` (`nano .env`), puis `./setup.sh`. Les sessions ouvertes se ferment : chacun se reconnecte avec le nouveau mot de passe. |
| Pastille Zabbix rouge juste après l'installation | Zabbix crée sa base : attends 3 minutes. |
| Pastille Zabbix rouge qui ne passe jamais au vert | Le mot de passe de `.env` ne correspond plus à la base, souvent parce que `.env` a été recréé (installation dans un autre dossier). Remets l'ancien `.env` depuis `backups/<date>/` ou l'ancien dossier, puis `./setup.sh`. Sinon : `docker compose logs --tail 50 zabbix-server zabbix-web`. |
| Pastille vCenter rouge | Le motif s'affiche sous la pastille. Le plus souvent : mauvais mot de passe, ou compte sans le rôle Lecture seule propagé. `docker compose logs cockpit \| grep -i vcenter`. |
| VMware « non configuré » alors qu'il l'était | `grep ^VCENTER .env` : si c'est vide, remets l'ancien `.env` depuis `backups/<date>/`, ou refais `./setup.sh --configure`. |
| Des machines affichées par leur IP | Pas de zone DNS inverse : renseigne les DNS internes dans l'assistant. Les PC Windows sont nommés via NetBIOS de toute façon. |
| Un serveur Windows « en panne » alors qu'il tourne | Il bloque le ping : l'installeur de l'agent ouvre la règle « Echo Request ». |
| L'installation Windows dit « Impossible de protéger le dossier C:\ProgramData\NetCockpit » et n'a pas écrit le jeton | Le dossier a été créé par un autre compte ou un autre programme et n'a pas pu être repris pour les administrateurs. Regarde ce qu'il contient ; s'il ne vient pas de NetCockpit, supprime-le, puis relance la commande d'installation. |
| L'installation Windows dit « Impossible de donner au fichier … agent-token ses propres droits » | Le jeton a été retiré, l'agent n'a pas été configuré avec. Relance la commande d'installation ; si le message revient, supprime le dossier `C:\ProgramData\NetCockpit` et relance-la. Le message « Le service Alloy tourne sous le compte …, introuvable » veut dire que le service Alloy a été mis sous un compte que Windows ne trouve plus : remets-le sous « Système local » (services.msc) et relance. |
| L'agent d'un serveur n'envoie rien ; l'installation a dit « La supervision refuse cet agent » | Jeton des agents absent ou faux. Relance la commande d'installation avec `--token` (Linux) ou `-Token` (Windows) et la valeur de `grep AGENT_TOKEN= .env` sur la VM de supervision. |
| « Image toute prête indisponible : construction sur cette machine » | La machine n'accède pas à `ghcr.io` (proxy, filtrage), la version vient d'être publiée il y a quelques minutes, ou le processeur n'est ni amd64 ni arm64. Rien à faire : l'image est construite sur place, c'est juste plus long. Pour toujours la construire sur place : `COCKPIT_IMAGE=build` dans `.env`. |
| `setup.sh` s'arrête avec « NetCockpit tourne déjà depuis le dossier … » | Tu l'as lancé depuis un autre dossier : va dans celui indiqué et relance-le là. |

Toujours bloqué ? Ouvre une [issue](https://github.com/B2ZO0/netcockpit/issues) avec la sortie de `docker compose ps` et de `docker compose logs --tail 50 cockpit` (sans mots de passe ni IP publiques).
