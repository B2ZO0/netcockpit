# NetCockpit compared with other monitoring tools

[Français](comparaison.md)

NetCockpit is not a replacement for Zabbix, Prometheus or Grafana: it installs them and adds one page on top that says whether the network is fine. This page helps you choose, including when another tool is the better choice.

| If you want… | Look at |
|---|---|
| One page that says what is wrong, for a small team, installed with one command | **NetCockpit** |
| A map that answers: the path between two devices, who is cut off if a switch fails, last night's outage replayed | **NetCockpit** |
| Deep, highly configurable monitoring of a large fleet, with years of community templates | **Zabbix** |
| SNMP monitoring of many network devices from many makers, proven on real hardware | **LibreNMS** |
| A commercial product with a support contract | **PRTG** |
| Only to know whether websites and services answer | **Uptime Kuma** |

## Open-source alternative to PRTG

PRTG is a commercial product. NetCockpit is free under the MIT licence and covers the usual needs of a small company: availability, servers, virtual machines, switches, alerts and a screen for the wall. It does not come with a support contract, and it is much younger.

## NetCockpit or LibreNMS

LibreNMS reads network devices over SNMP and knows a very wide range of them. NetCockpit also works without any access to the switches: it reads the CDP and LLDP data seen by hypervisors and servers, and adds SNMP when you have it. For a network of many switches and routers, LibreNMS is the safer choice today.

## NetCockpit or Zabbix

You do not have to choose: NetCockpit can install Zabbix, declare the important devices in it and show its alerts next to the others. If you already run Zabbix, NetCockpit adds the map and the summary.

## NetCockpit or Uptime Kuma

Uptime Kuma checks that services answer and is very easy to run. NetCockpit also shows where the problem is on the network and what depends on it, and needs a larger machine (2 vCPU, 4 GB RAM).

## What NetCockpit does not do yet

- It is young: the first version was published in November 2026.
- Several integrations have only been tested on simulators. The [compatibility table](../README.md#-tested-with) says which ones.
- It never changes anything on the network: no configuration push, by design.

Try it without installing anything: [online demo](https://b2zo0.github.io/netcockpit/).
