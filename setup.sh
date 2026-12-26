#!/usr/bin/env bash
# NetCockpit : installation, configuration et mise à jour. Relançable à volonté, ne perd jamais tes réglages.
#   ./setup.sh               installe ou met à jour (l'assistant se lance tout seul la première fois)
#   ./setup.sh --update      passe à la dernière version publiée puis met à jour, sans toucher à tes réglages ni à l'historique
#   ./setup.sh --update --edge   pour les testeurs : suit le travail en cours de la branche main (pas en production)
#   ./setup.sh --configure   relance l'assistant : ajouter un bâtiment, changer d'adressage, connecter VMware...
#   ./setup.sh --light       installation légère : cockpit, scan et carte seulement (petite machine, Raspberry Pi)
#   ./setup.sh --full        ajoute métriques, historique, Grafana et notifications à une installation légère, sans réinstaller
#   ./setup.sh --report      ce que NetCockpit a reconnu (marques, versions, nombres), sans adresse ni nom, à coller dans un ticket
#   ./setup.sh --yes         sans questions (valeurs détectées automatiquement)
#   ./setup.sh --fresh       repart de zéro même si une ancienne installation existe (déconseillé)
set -euo pipefail
cd "$(dirname "$0")"

FR=""; [[ "${LANG:-}${LANGUAGE:-}" == fr* ]] && FR=1
say() { if [[ -n "$FR" ]]; then printf '%s\n' "$1"; else printf '%s\n' "$2"; fi; }
ok() { printf '\033[32m✔\033[0m %s\n' "$(say "$1" "$2")"; }
warn() { printf '\033[33m!\033[0m %s\n' "$(say "$1" "$2")"; }
die() { printf '\n\033[31m✖\033[0m %s\n\n' "$(say "$1" "$2")"; exit 1; }

CONFIGURE=""; YES=""; FRESH=""; UPDATE=""; EDGE=""; MODE=""; REPORT=""; REST=()
for a in "$@"; do
  case "$a" in
    --update) UPDATE=1 ;;
    --edge) UPDATE=1; EDGE=1 ;;
    --configure) CONFIGURE=1; REST+=("$a") ;;
    --light|--full) MODE="${a#--}"; REST+=("$a") ;;
    --yes|-y) YES=1; REST+=("$a") ;;
    --fresh) FRESH=1 ;;
    --report) REPORT=1 ;;
    -h|--help) sed -n '2,11p' "$0"; exit 0 ;;
    *) die "Option inconnue : $a (voir ./setup.sh --help)" "Unknown option: $a (see ./setup.sh --help)" ;;
  esac
done

command -v docker >/dev/null || die "Docker manque : curl -fsSL https://get.docker.com | sh" "Docker is missing: curl -fsSL https://get.docker.com | sh"
docker compose version >/dev/null 2>&1 || die "Le plugin « docker compose » manque." "The docker compose plugin is missing."
# Docker doit répondre avant toute décision : juste après son installation ou sa mise à jour il redémarre, et les garde-fous
# plus bas ne verraient pas une installation déjà en place.
for i in $(seq 1 "${NETCOCKPIT_DOCKER_WAIT:-30}"); do docker ps >/dev/null 2>&1 && break; sleep 1; done
docker ps >/dev/null 2>&1 || die "Docker ne répond pas, je ne touche à rien. Vérifie : systemctl status docker (et lance ce script en root, ou avec un compte du groupe docker)." \
                                 "Docker does not answer, nothing was changed. Check: systemctl status docker (and run this script as root, or with an account in the docker group)."
command -v python3 >/dev/null || die "python3 manque : apt install python3" "python3 is missing: apt install python3"

# ------------------------------------------------------------------ --report : lecture seule, rien n'est changé ni envoyé
if [[ -n "$REPORT" ]]; then
  [[ -f .env ]] || die "NetCockpit n'est pas installé dans ce dossier." "NetCockpit is not installed in this folder."
  os=$(. /etc/os-release 2>/dev/null; echo "${PRETTY_NAME:-unknown}")
  docker compose exec -T cockpit python /app/app/report.py "Version=$(git describe --tags --always 2>/dev/null || echo unknown)" "System=$os, $(uname -m)" \
    "Docker=$(docker version --format '{{.Server.Version}}' 2>/dev/null)" "Memory=$(awk '/MemTotal/{printf "%.0f GB", $2/1048576}' /proc/meminfo 2>/dev/null)" \
    || die "Le cockpit ne répond pas encore : attends une minute, ou regarde docker compose logs cockpit." "The cockpit does not answer yet: wait a minute, or see docker compose logs cockpit."
  say "Relis-le, puis colle-le ici : https://github.com/B2ZO0/netcockpit/issues/new?template=works.yml" "Read it through, then paste it here: https://github.com/B2ZO0/netcockpit/issues/new?template=works.yml"
  exit 0
fi

# ------------------------------------------------------------------ --update : passe à la dernière version publiée, puis relance ce script (nouvelle version)
# Tes réglages (.env, config/cockpit.yml) ne font pas partie du dépôt : git ne peut pas les écraser. L'historique est dans des volumes Docker.
# Jamais en arrière, jamais le travail en cours de main (sauf --edge) : voir scripts/update.sh.
if [[ -n "$UPDATE" ]]; then
  [[ -f scripts/update.sh ]] || die "scripts/update.sh manque : ce dossier est incomplet. Télécharge la dernière version et décompresse-la DANS ce dossier." \
                                    "scripts/update.sh is missing: this folder is incomplete. Download the latest version and extract it INTO this folder."
  bash scripts/update.sh ${EDGE:+--edge} || exit 1
  export NETCOCKPIT_UPDATING=1   # la nouvelle version de ce script télécharge aussi les images de la pile (étape 5)
  exec ./setup.sh ${REST[@]+"${REST[@]}"}
fi

HOST_IP=$(ip -4 route get 1.1.1.1 2>/dev/null | awk '{for(i=1;i<=NF;i++) if($i=="src"){print $(i+1); exit}}' || true)
rand() { python3 -c "import secrets,string;print(''.join(secrets.choice(string.ascii_letters+string.digits) for _ in range(24)))"; }
envget() { grep -E "^$1=" .env 2>/dev/null | tail -1 | cut -d= -f2- | sed -e "s/^[\"']//" -e "s/[\"']\$//"; }
HERE=$(pwd -P)
# nom du projet Docker, lu dans docker-compose.yml lui-même : « docker compose config » échoue tant que .env manque,
# justement quand il faut reconnaître une installation existante (volumes supervision_…)
PROJ=$(awk '/^name:/{print $2; exit}' docker-compose.yml 2>/dev/null || true)
PROJ=${PROJ:-$(basename "$HERE" | tr '[:upper:]' '[:lower:]' | tr -cd 'a-z0-9_-')}

# ------------------------------------------------------------------ légère ou complète : l'option donnée, sinon le réglage du .env, sinon complète
WAS=""; if [[ -f .env ]]; then WAS=$(envget INSTALL_MODE || true); WAS=${WAS:-full}; fi   # réglage absent : installation d'avant la 1.3, complète
MODE=${MODE:-${WAS:-full}}
[[ "$MODE" == light || "$MODE" == full ]] || die "INSTALL_MODE (.env) : light ou full, pas « $MODE »." "INSTALL_MODE in .env: light or full, not \"$MODE\"."
LIGHT=""; [[ "$MODE" == light ]] && LIGHT=1
# première installation de la pile complète : il faut la place, même si un cockpit léger tourne déjà ici
NEED_GB=""
if [[ -z "$WAS" ]]; then NEED_GB=10; [[ -n "$LIGHT" ]] && NEED_GB=2
elif [[ "$WAS" == light && -z "$LIGHT" ]]; then NEED_GB=10; fi

# ------------------------------------------------------------------ espace disque : là où Docker range images et volumes
# Debian « partitions séparées » donne souvent un /var de 2 Go : l'installation planterait en plein téléchargement.
# Avec le stockage containerd (Docker 29+, pilote « overlayfs »), les images sont dans /var/lib/containerd.
disk_check() {
  local dirs=() d free min="" where=""
  d=$(docker info -f '{{.DockerRootDir}}' 2>/dev/null || true); [[ -n "$d" ]] && dirs+=("$d")
  [[ "$(docker info -f '{{.Driver}}' 2>/dev/null || true)" == overlayfs && -d /var/lib/containerd ]] && dirs+=(/var/lib/containerd)
  for d in ${dirs[@]+"${dirs[@]}"}; do
    free=$(df -Pk "$d" 2>/dev/null | awk 'NR==2{print int($4/1048576)}' || true)
    [[ -z "$free" ]] && continue
    if [[ -z "$min" || "$free" -lt "$min" ]]; then min=$free; where=$d; fi
  done
  [[ -z "$min" ]] && return 0
  local want_fr="disque de 30 Go minimum" want_en="a 30 GB disk minimum"
  if [[ -n "$LIGHT" ]]; then want_fr="installation légère" want_en="light install"; fi
  if [[ -n "$NEED_GB" && "$min" -lt "$NEED_GB" && -z "${NETCOCKPIT_SKIP_DISK_CHECK:-}" ]]; then
    die "Pas assez de place pour Docker : ${min} Go libres dans $where (il en faut au moins ${NEED_GB}, ${want_fr}).
  Vérifie avec : df -h $where
  Si ton disque est découpé (un petit /var et un grand /home), déplace les données Docker vers la grande partition :
  https://github.com/B2ZO0/netcockpit/blob/main/docs/installation.md#not-enough-disk-space
  Pour passer outre (à tes risques) : NETCOCKPIT_SKIP_DISK_CHECK=1 ./setup.sh" \
        "Not enough space for Docker: ${min} GB free in $where (at least ${NEED_GB} GB needed, ${want_en}).
  Check with: df -h $where
  If your disk is split (a small /var and a large /home), move Docker's data to the large partition:
  https://github.com/B2ZO0/netcockpit/blob/main/docs/installation.md#not-enough-disk-space
  To skip this check (at your own risk): NETCOCKPIT_SKIP_DISK_CHECK=1 ./setup.sh"
  elif [[ -z "$LIGHT" && "$min" -lt 5 ]]; then
    warn "Seulement ${min} Go libres dans $where : l'historique risque de remplir le disque (df -h $where)." \
         "Only ${min} GB free in $where: history may fill the disk (df -h $where)."
  fi
}
disk_check

# ------------------------------------------------------------------ garde-fous : ne jamais écraser une installation existante
for svc in cockpit netmap; do
  other=$(docker ps -a --filter "label=com.docker.compose.service=$svc" --format '{{.Label "com.docker.compose.project.working_dir"}}' 2>/dev/null | sort -u | grep -vxF "$HERE" | head -1 || true)
  if [[ -n "$other" && -z "$FRESH" ]]; then
    die "NetCockpit tourne déjà depuis le dossier $other.
  Pour mettre à jour, décompresse la nouvelle version DANS ce dossier-là (il contient ton .env et ta config), puis lance ./setup.sh depuis ce dossier.
  Ce dossier-ci ($HERE) n'a pas été modifié." \
        "NetCockpit is already running from $other.
  To upgrade, extract the new version INTO that folder (it holds your .env and your config) and run ./setup.sh from there.
  This folder ($HERE) was not changed."
  fi
done
# grep lit la liste sans tube : avec pipefail, docker coupé par grep -q (nom trouvé) ferait échouer le test
if [[ ! -f .env && -z "$FRESH" ]] && grep -qE "^${PROJ}_(zabbix-db|grafana-data|prometheus-data|cockpit-data|netmap-data)$" < <(docker volume ls -q 2>/dev/null); then
  die "Une installation existe déjà (volumes Docker « ${PROJ}_… »), mais ce dossier n'a pas de fichier .env.
  Pour ne rien casser, je m'arrête : démarrer maintenant créerait de nouveaux mots de passe et une config vierge.
  → Remets ici ton ancien .env et ta config (config/cockpit.yml ou config/netmap.yml), depuis l'ancien dossier ou depuis backups/<date>/, puis relance ./setup.sh
  → Pour vraiment repartir de zéro : ./setup.sh --fresh (les anciens mots de passe Zabbix et Grafana ne fonctionneront plus)" \
      "An installation already exists (Docker volumes \"${PROJ}_…\") but this folder has no .env file.
  Stopping so that nothing breaks: starting now would create new passwords and an empty configuration.
  → Put your previous .env and config (config/cockpit.yml or config/netmap.yml) back here, from the old folder or from backups/<date>/, then run ./setup.sh again
  → To really start from scratch: ./setup.sh --fresh (the old Zabbix and Grafana passwords will no longer work)"
fi

# ------------------------------------------------------------------ 0. migration depuis la 1.0 (le cockpit s'appelait « netmap »)
if [[ -f config/netmap.yml && ! -f config/cockpit.yml ]]; then mv config/netmap.yml config/cockpit.yml; ok "config/netmap.yml renommé en config/cockpit.yml" "config/netmap.yml renamed to config/cockpit.yml"; fi
if [[ -f .env ]]; then sed -i -E '/^(NETMAP_[A-Z_]+|ENABLE_IPAM|IPAM_[A-Z_]+)=/d; /^# --- xoriin/d' .env; fi
if docker volume inspect "${PROJ}_netmap-data" >/dev/null 2>&1 && ! docker volume inspect "${PROJ}_cockpit-data" >/dev/null 2>&1; then
  docker volume create --label com.docker.compose.project="$PROJ" --label com.docker.compose.volume=cockpit-data "${PROJ}_cockpit-data" >/dev/null
  docker run --rm -v "${PROJ}_netmap-data:/from:ro" -v "${PROJ}_cockpit-data:/to" alpine sh -c 'cp -a /from/. /to/' >/dev/null 2>&1 \
    && ok "Historique du cockpit repris" "Cockpit history carried over" || true
fi

# ------------------------------------------------------------------ sauvegarde de tes réglages (10 dernières dans backups/)
if [[ -f .env ]]; then
  BK="backups/$(date +%Y%m%d-%H%M%S)"; mkdir -p "$BK"; chmod 700 backups
  cp -a .env "$BK"/; cp -a config/*.yml "$BK"/ 2>/dev/null || true
  ls -1d backups/*/ 2>/dev/null | head -n -10 | xargs -r rm -rf
  ok "Réglages sauvegardés dans $BK" "Settings backed up to $BK"
fi

# ------------------------------------------------------------------ 1. .env : création, ou ajout des nouveaux réglages (tes valeurs ne sont jamais modifiées)
NEW_ENV=""; [[ -f .env ]] || NEW_ENV=1
[[ -f .env ]] || { touch .env; chmod 600 .env; }
MANAGED='COMPOSE_PROFILES|GRAFANA_PUBLIC_URL|COCKPIT_PUBLIC_URL|ALERTMANAGER_PUBLIC_URL|ZABBIX_PUBLIC_URL|COCKPIT_ZABBIX_URL|COCKPIT_INSTALL_DIR|COCKPIT_BUILD'
sed -i -E "/^# --- (géré par setup.sh|managed by setup.sh)/d; /^(${MANAGED})=/d; /^COMPOSE_FILE=docker-compose\.light\.yml\$/d" .env   # un COMPOSE_FILE à toi reste
added=0
while IFS= read -r line; do
  [[ "$line" =~ ^([A-Z0-9_]+)=(.*)$ ]] || continue
  key="${BASH_REMATCH[1]}"; val="${BASH_REMATCH[2]}"
  grep -qE "^${key}=" .env && continue
  [[ "$val" == "__RANDOM__" ]] && val=$(rand)
  [[ "$key" == "PUBLIC_HOST" && -n "${HOST_IP:-}" ]] && val="$HOST_IP"
  # mise à jour d'une version sans jeton d'agent : les agents déjà installés n'en envoient pas, on ne les coupe pas
  [[ "$key" == "AGENT_AUTH" && -z "$NEW_ENV" ]] && val=optional
  # installation légère toute neuve : le jour où on passe à --full, Zabbix reste un choix à part (--configure)
  [[ "$key" == "ENABLE_ZABBIX" && -n "$NEW_ENV" && -n "${LIGHT:-}" ]] && val=false
  echo "${key}=${val}" >> .env; added=$((added + 1))
done < .env.example
[[ $added -gt 0 ]] && ok "${added} réglage(s) ajouté(s) au .env" "${added} setting(s) added to .env"
# une clé présente deux fois : on garde la dernière valeur non vide (celle que tu as ajoutée), à sa place
python3 - <<'PY'
import re
lines = open(".env", encoding="utf-8").read().splitlines()
last = {}
for i, l in enumerate(lines):
    m = re.match(r"^([A-Z0-9_]+)=(.*)$", l)
    if m and (m.group(2).strip() or m.group(1) not in last):
        last[m.group(1)] = i
out = [l for i, l in enumerate(lines) if not (re.match(r"^([A-Z0-9_]+)=", l) and last.get(l.split("=", 1)[0]) != i)]
open(".env", "w", encoding="utf-8").write("\n".join(out) + "\n")
PY
chmod 600 .env
sed -i "s/^INSTALL_MODE=.*/INSTALL_MODE=${MODE}/" .env
if [[ -n "$LIGHT" && "$WAS" == full ]]; then
  warn "Passage en installation légère : Prometheus, Loki, Grafana, Alertmanager et Zabbix s'arrêtent, plus aucune notification ne part.
  L'historique et les mots de passe sont gardés : ./setup.sh --full remet tout en route." \
       "Switching to the light install: Prometheus, Loki, Grafana, Alertmanager and Zabbix stop, no notification is sent any more.
  History and passwords are kept: ./setup.sh --full starts everything again."
fi

# la machine a changé d'adresse (ré-adressage) : PUBLIC_HOST suit, sauf si c'est un nom DNS
PH=$(envget PUBLIC_HOST)
if [[ -n "${HOST_IP:-}" && "$PH" =~ ^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+$ && "$PH" != "$HOST_IP" ]] && ! grep -q "inet ${PH}/" < <(ip -4 addr 2>/dev/null); then
  sed -i "s/^PUBLIC_HOST=.*/PUBLIC_HOST=${HOST_IP}/" .env
  warn "Cette machine a changé d'adresse : ${PH} → ${HOST_IP} (PUBLIC_HOST mis à jour). Réinstalle l'agent des serveurs avec la nouvelle adresse, ou utilise un nom DNS (voir docs/cas-pratiques.md)." \
       "This machine's address changed: ${PH} → ${HOST_IP} (PUBLIC_HOST updated). Reinstall the server agents with the new address, or use a DNS name (see docs/scenarios.md)."
fi

# ------------------------------------------------------------------ image du cockpit : téléchargée toute prête si possible, sinon construite ici
# scripts/cockpit_image.py donne l'image qui correspond exactement au code de ce dossier (COCKPIT_IMAGE dans .env, auto par défaut).
IMAGE_READY=""
cockpit_image() {
  [[ -n "$IMAGE_READY" ]] && return 0
  local ref t=()
  ref=$(COCKPIT_IMAGE="$(envget COCKPIT_IMAGE)" python3 scripts/cockpit_image.py 2>/dev/null || true)
  command -v timeout >/dev/null && t=(timeout 600)
  if [[ -n "$ref" ]]; then
    say "Téléchargement de l'image du cockpit…" "Downloading the cockpit image…"
    if ${t[@]+"${t[@]}"} docker pull -q "$ref" >/dev/null 2>&1 && docker tag "$ref" localhost/netcockpit/cockpit:local; then
      ok "Image du cockpit téléchargée, rien à construire ($ref)" "Cockpit image downloaded, nothing to build ($ref)"
      IMAGE_READY=1; return 0
    fi
    warn "Image toute prête indisponible (pas encore publiée, pas d'accès à ghcr.io, ou processeur non pris en charge) : construction sur cette machine" \
         "Ready-made image unavailable (not published yet, no access to ghcr.io, or unsupported CPU): building it on this machine"
  fi
  say "Construction de l'image du cockpit (quelques minutes la première fois)…" "Building the cockpit image (a few minutes the first time)…"
  docker compose build -q cockpit
  IMAGE_READY=1
}

# ------------------------------------------------------------------ 2. assistant : la première fois, sur demande, ou si la config est encore l'exemple
NEED_WIZARD=""
[[ ! -f config/cockpit.yml || -n "$CONFIGURE" ]] && NEED_WIZARD=1
grep -q "Site A (servers)" config/cockpit.yml 2>/dev/null && NEED_WIZARD=1
if [[ -n "$NEED_WIZARD" ]]; then
  say "Préparation de l'assistant…" "Preparing the setup assistant…"
  cockpit_image
  tty=(-i); [[ -t 0 && -z "$YES" ]] && tty=(-it)
  wl="en"; [[ -n "$FR" ]] && wl="fr"
  docker run --rm "${tty[@]}" --network host --user "$(id -u):$(id -g)" -v "$HERE:/work" -w /work \
    localhost/netcockpit/cockpit:local python /app/app/configure.py --lang "$wl" ${YES:+--yes} ${LIGHT:+--light} \
    || { [[ -f config/cockpit.yml ]] || die "Configuration annulée : rien n'a été démarré." "Setup cancelled: nothing was started."; }
fi

# ------------------------------------------------------------------ 3. valeurs calculées (bloc régénéré à chaque lancement)
PUBLIC_HOST=$(envget PUBLIC_HOST); PUBLIC_HOST=${PUBLIC_HOST:-${HOST_IP:-localhost}}
ZPORT=$(envget ZABBIX_WEB_PORT); ZPORT=${ZPORT:-8081}
profiles=()
[[ "$(envget ENABLE_ZABBIX)" == "true" && -z "$LIGHT" ]] && profiles+=(zabbix)
ZURL=""; [[ " ${profiles[*]} " == *" zabbix "* ]] && ZURL="http://127.0.0.1:${ZPORT}"
{
  echo "# --- managed by setup.sh: the lines below are rewritten on every run (your own settings above are never touched) ---"
  echo "COMPOSE_PROFILES=$(IFS=,; echo "${profiles[*]}")"
  [[ -n "$LIGHT" ]] && echo "COMPOSE_FILE=docker-compose.light.yml"   # seul le cockpit ; sans cette ligne : docker-compose.yml
  echo "GRAFANA_PUBLIC_URL=$([[ -z "$LIGHT" ]] && echo "http://${PUBLIC_HOST}:3000")"
  echo "COCKPIT_PUBLIC_URL=http://${PUBLIC_HOST}:8088"
  echo "ALERTMANAGER_PUBLIC_URL="   # Alertmanager n'écoute plus qu'en local (sécurité)
  echo "ZABBIX_PUBLIC_URL=$([[ -n "$ZURL" ]] && echo "http://${PUBLIC_HOST}:${ZPORT}")"
  echo "COCKPIT_ZABBIX_URL=${ZURL}"
  echo "COCKPIT_INSTALL_DIR=${HERE}"
  # la version affichée dans Personnaliser : l'étiquette publiée, sinon le commit et sa date
  echo "COCKPIT_BUILD=$( { git describe --tags --exact-match 2>/dev/null || git log -1 --format=%h_%cs 2>/dev/null || true; } | tr -cd 'A-Za-z0-9._-' | cut -c1-40)"
} >> .env

# ------------------------------------------------------------------ 4. configurations générées
if [[ -n "$LIGHT" ]]; then python3 scripts/render_config.py >/dev/null; else python3 scripts/render_config.py; fi   # prêt pour --full
COCKPIT_PUBLIC_URL="http://${PUBLIC_HOST}:8088" python3 scripts/gen_dashboards.py >/dev/null
mkdir -p data/targets
for f in icmp tcp http dns snmp; do [[ -s data/targets/$f.json ]] || echo "[]" > "data/targets/$f.json"; done
if [[ -n "$(envget VCENTER_URL)" && -n "$(envget VCENTER_PASSWORD)" ]]; then ok "VMware configuré ($(envget VCENTER_URL))" "VMware configured ($(envget VCENTER_URL))"
elif [[ -n "$(envget VCENTER_URL)" ]]; then warn "VMware : adresse enregistrée ($(envget VCENTER_URL)) mais pas de compte, donc pas connecté. ./setup.sh --configure pour ajouter le compte en lecture seule" "VMware: address saved ($(envget VCENTER_URL)) but no account, so not connected. ./setup.sh --configure to add the read-only account"
elif [[ -z "$(envget PROXMOX_URL)" ]]; then warn "Ni VMware ni Proxmox configuré : ./setup.sh --configure pour en connecter un" "Neither VMware nor Proxmox configured: ./setup.sh --configure to connect one"; fi
[[ -n "$(envget PROXMOX_URL)" && -n "$(envget PROXMOX_TOKEN_SECRET)" ]] && ok "Proxmox configuré ($(envget PROXMOX_URL))" "Proxmox configured ($(envget PROXMOX_URL))"
[[ " ${profiles[*]} " == *" zabbix "* ]] && ok "Zabbix activé (port ${ZPORT})" "Zabbix enabled (port ${ZPORT})"

# ------------------------------------------------------------------ 5. démarrage
cockpit_image
# Mise à jour : Prometheus, Grafana, Loki… passent aux versions testées avec cette version de NetCockpit, et les lignes
# suivies (PostgreSQL 16, Zabbix 7.0) reçoivent leurs correctifs. Jamais bloquant : les images déjà là restent utilisables.
if [[ -n "${NETCOCKPIT_UPDATING:-}" && -z "$LIGHT" ]]; then
  say "Téléchargement des versions de Prometheus, Grafana, Loki… prévues pour cette version" \
      "Downloading the Prometheus, Grafana, Loki… versions planned for this release"
  docker compose pull --quiet --ignore-buildable 2>/dev/null \
    || docker compose pull --quiet --ignore-pull-failures 2>/dev/null \
    || warn "Certaines images n'ont pas pu être téléchargées : celles déjà présentes sont gardées" \
            "Some images could not be downloaded: the ones already here are kept"
fi
# Passage en installation légère : les autres conteneurs ne sont plus dans le fichier compose, --remove-orphans les retire.
# Leurs volumes (historique) restent.
docker compose up -d --remove-orphans
if [[ -n "$LIGHT" ]]; then docker compose restart cockpit >/dev/null 2>&1 || true
else docker compose restart prometheus alertmanager agent-gateway cockpit >/dev/null 2>&1 || true; fi
# ancien nom de l'image locale (avant 1.2) : retiré, seul localhost/netcockpit/cockpit:local sert désormais
docker image rm netcockpit/cockpit:local >/dev/null 2>&1 || true

echo
ok "NetCockpit démarré" "NetCockpit is running"
if [[ -z "$LIGHT" && "$(envget AGENT_AUTH)" == "optional" ]]; then
  warn "Agents : le jeton n'est pas encore exigé (AGENT_AUTH=optional). Réinstalle l'agent de chaque serveur avec le jeton
  (écran « Mise en route » du cockpit), puis mets AGENT_AUTH=required dans .env et relance ./setup.sh" \
       "Agents: the token is not required yet (AGENT_AUTH=optional). Reinstall each server's agent with the token
  (\"Setup\" screen of the cockpit), then set AGENT_AUTH=required in .env and run ./setup.sh again"
fi
if [[ -n "$LIGHT" ]]; then
  if [[ -n "$FR" ]]; then cat <<EOF

  Cockpit (carte, inventaire, pannes)   http://${PUBLIC_HOST}:8088   mot de passe : $(envget COCKPIT_PASSWORD)

  Installation légère. Premier scan : 2 à 5 minutes, puis une vérification par minute de qui répond.
  Ajouter un bâtiment, changer d'adressage, connecter VMware ou Proxmox :  ./setup.sh --configure
  Ajouter métriques, historique, Grafana et notifications, sans réinstaller :  ./setup.sh --full
  Mettre à jour plus tard, sans rien perdre :  ./setup.sh --update
  Guide pas à pas : docs/demarrage.md
EOF
  else cat <<EOF

  Cockpit (map, inventory, outages)     http://${PUBLIC_HOST}:8088   password: $(envget COCKPIT_PASSWORD)

  Light install. First scan: 2 to 5 minutes, then a check every minute of who answers.
  Add a building, change addressing, connect VMware or Proxmox:  ./setup.sh --configure
  Add metrics, history, Grafana and notifications, without reinstalling:  ./setup.sh --full
  Update later, without losing anything:  ./setup.sh --update
  Step-by-step guide: docs/getting-started.md
EOF
  fi
elif [[ -n "$FR" ]]; then cat <<EOF

  Cockpit (carte, VMware, switchs, inventaire, alertes)   http://${PUBLIC_HOST}:8088   mot de passe : $(envget COCKPIT_PASSWORD)
  Grafana (historique)                                     http://${PUBLIC_HOST}:3000   admin / GRAFANA_ADMIN_PASSWORD (dans .env)
  Jeton des agents (installation sur les serveurs)         $(envget AGENT_TOKEN)
$([[ -n "$ZURL" ]] && echo "  Zabbix                                                   http://${PUBLIC_HOST}:${ZPORT}   Admin / ZABBIX_ADMIN_PASSWORD (dans .env)")

  Premier scan : 2 à 5 minutes. Zabbix : 2 à 3 minutes de plus au premier démarrage.
  Ajouter un bâtiment, changer d'adressage, connecter VMware, Proxmox ou Telegram :  ./setup.sh --configure
  Mettre à jour plus tard, sans rien perdre :  ./setup.sh --update
  Guide pas à pas : docs/demarrage.md · selon ta situation : docs/cas-pratiques.md
  Dans le cockpit, l'écran « Mise en route » (le drapeau) montre ce qu'il reste à faire.
EOF
else cat <<EOF

  Cockpit (map, VMware, switches, inventory, alerts)       http://${PUBLIC_HOST}:8088   password: $(envget COCKPIT_PASSWORD)
  Grafana (history)                                        http://${PUBLIC_HOST}:3000   admin / GRAFANA_ADMIN_PASSWORD (in .env)
  Agent token (to install agents on servers)               $(envget AGENT_TOKEN)
$([[ -n "$ZURL" ]] && echo "  Zabbix                                                   http://${PUBLIC_HOST}:${ZPORT}   Admin / ZABBIX_ADMIN_PASSWORD (in .env)")

  First scan: 2 to 5 minutes. Zabbix: 2 to 3 more minutes on first start.
  Add a building, change addressing, connect VMware, Proxmox or Telegram:  ./setup.sh --configure
  Update later, without losing anything:  ./setup.sh --update
  Step-by-step guide: docs/getting-started.md · by situation: docs/scenarios.md
  In the cockpit, the "Setup" screen (the flag) shows what is left to do.
EOF
fi
