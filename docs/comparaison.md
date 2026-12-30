# NetCockpit comparé aux autres outils de supervision

[English](comparison.md)

NetCockpit ne remplace pas Zabbix, Prometheus ou Grafana : il les installe et ajoute par-dessus une page qui dit si le réseau va bien. Cette page t'aide à choisir, y compris quand un autre outil est le meilleur choix.

| Si tu veux… | Regarde |
|---|---|
| Une page qui dit ce qui ne va pas, pour une petite équipe, installée en une commande | **NetCockpit** |
| Une carte qui répond : le chemin entre deux équipements, qui est coupé si un switch tombe, la panne de la nuit rejouée | **NetCockpit** |
| Une supervision profonde et très configurable d'un grand parc, avec des années de modèles de la communauté | **Zabbix** |
| La supervision SNMP de beaucoup d'équipements de beaucoup de marques, éprouvée sur du vrai matériel | **LibreNMS** |
| Un produit commercial avec un contrat de support | **PRTG** |
| Seulement savoir si des sites et des services répondent | **Uptime Kuma** |

## Une alternative libre à PRTG

PRTG est un produit commercial. NetCockpit est gratuit, sous licence MIT, et couvre les besoins courants d'une petite entreprise : disponibilité, serveurs, machines virtuelles, switches, alertes et un écran au mur. Il n'a pas de contrat de support, et il est beaucoup plus jeune.

## NetCockpit ou LibreNMS

LibreNMS lit les équipements réseau en SNMP et en connaît énormément. NetCockpit marche aussi sans aucun accès aux switches : il lit les données CDP et LLDP vues par les hyperviseurs et les serveurs, et ajoute le SNMP quand tu l'as. Pour un réseau avec beaucoup de switches et de routeurs, LibreNMS est aujourd'hui le choix le plus sûr.

## NetCockpit ou Zabbix

Pas besoin de choisir : NetCockpit peut installer Zabbix, y déclarer les équipements importants et montrer ses alertes à côté des autres. Si tu as déjà Zabbix, NetCockpit ajoute la carte et le résumé.

## NetCockpit ou Uptime Kuma

Uptime Kuma vérifie que des services répondent, et il est très simple à lancer. NetCockpit montre aussi où est le problème sur le réseau et ce qui en dépend, et demande une machine plus grosse (2 vCPU, 4 Go de RAM).

## Ce que NetCockpit ne fait pas encore

- Il est jeune : la première version date de novembre 2026.
- Plusieurs intégrations n'ont été testées que sur des simulateurs. Le [tableau de compatibilité](../README.fr.md) dit lesquelles.
- Il ne change jamais rien sur le réseau : aucune configuration poussée, c'est voulu.

Essaie sans rien installer : [démo en ligne](https://b2zo0.github.io/netcockpit/).
