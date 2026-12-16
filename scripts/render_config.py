#!/usr/bin/env python3
"""Génère, à partir du .env : secrets/alertmanager.yml, secrets/snmp-auth.yml, secrets/agent-gateway.conf et
secrets/cockpit-metrics.key (bibliothèque standard uniquement). Les fichiers YAML produits sont du JSON, qui est du YAML valide.

secrets/ est en 700 : les autres utilisateurs de la machine ne peuvent pas l'ouvrir. Les fichiers sont en 644 car les
conteneurs (Alertmanager, SNMP exporter) tournent sous un autre utilisateur et les lisent par un montage du fichier lui-même,
qui ne passe pas par le dossier."""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def load_env(path):
    env = {}
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        v = v.strip()
        if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
            v = v[1:-1]
        env[k.strip()] = v
    return env


def build(env):
    receiver = {"name": "notifications"}
    channels = []
    global_cfg = {"resolve_timeout": "5m"}

    if env.get("TELEGRAM_BOT_TOKEN") and env.get("TELEGRAM_CHAT_ID"):
        try:
            chat_id = int(env["TELEGRAM_CHAT_ID"])
        except ValueError:
            sys.exit("TELEGRAM_CHAT_ID doit être un nombre (ex. 123456789 ou -1001234567890)")
        receiver["telegram_configs"] = [{
            "bot_token": env["TELEGRAM_BOT_TOKEN"], "chat_id": chat_id, "parse_mode": "HTML",
            "message": '{{ template "telegram.msg" . }}', "send_resolved": True,
        }]
        channels.append("Telegram")

    if env.get("DISCORD_WEBHOOK_URL"):
        receiver["discord_configs"] = [{
            "webhook_url": env["DISCORD_WEBHOOK_URL"],
            "title": '{{ template "discord.title" . }}',
            "message": '{{ template "discord.msg" . }}', "send_resolved": True,
        }]
        channels.append("Discord")

    if env.get("ALERT_EMAIL_TO") and env.get("SMTP_SMARTHOST"):
        global_cfg.update({"smtp_smarthost": env["SMTP_SMARTHOST"],
                           "smtp_from": env.get("SMTP_FROM") or env["ALERT_EMAIL_TO"].split(",")[0],
                           "smtp_require_tls": not env["SMTP_SMARTHOST"].endswith(":25")})
        if env.get("SMTP_USER"):
            global_cfg.update({"smtp_auth_username": env["SMTP_USER"],
                               "smtp_auth_password": env.get("SMTP_PASSWORD", "")})
        receiver["email_configs"] = [{
            "to": env["ALERT_EMAIL_TO"], "send_resolved": True,
            "headers": {"Subject": '{{ template "email.subject" . }}'},
        }]
        channels.append("Email")

    briefing = briefing_receiver(receiver)
    notify_info = env.get("NOTIFY_INFO", "true").lower() == "true"
    config = {
        "global": global_cfg,
        "templates": ["/etc/alertmanager/templates/*.tmpl"],
        "route": {
            "receiver": "notifications",
            "group_by": ["alertname", "node", "instance"],
            "group_wait": "30s",
            "group_interval": "5m",
            "repeat_interval": "4h",
            "routes": [
                # Le brief du matin (cockpit/app/briefing.py) : un groupe par envoi, envoyé tout de suite, jamais répété
                {"matchers": [f'alertname="{BRIEFING}"'], "receiver": "briefing" if briefing else "null",
                 "group_by": ["alertname", "briefing"], "group_wait": "0s", "group_interval": "5m", "repeat_interval": "24h"},
                {"matchers": ['severity="none"'], "receiver": "null"},
                {"matchers": ['severity="info"'], "receiver": "notifications" if notify_info else "null",
                 "repeat_interval": "24h"},
            ],
        },
        "inhibit_rules": [
            # Un firewall/routeur critique tombe : on ne notifie pas tout ce qui est derrière
            {"source_matchers": ['alertname="EquipementCritiqueInjoignable"', 'role=~"firewall|router"'],
             "target_matchers": ['alertname=~"EquipementInjoignable|LatenceElevee|PertesDePaquets|AgentMuet"']},
            {"source_matchers": ['alertname="ESXiDeconnecte"'],
             "target_matchers": ['alertname=~"EquipementInjoignable|AgentMuet|VMEteinte"']},
            {"source_matchers": ['alertname="InternetCoupe"'],
             "target_matchers": ['alertname=~"LatenceElevee|PertesDePaquets"', 'role="internet"']},
            # Une alerte critique masque la même alerte en warning
            {"source_matchers": ['severity="critical"'], "target_matchers": ['severity="warning"'],
             "equal": ["alertname", "node", "instance"]},
        ],
        "receivers": [{"name": "null"}, receiver] + ([briefing] if briefing else []),
    }
    return config, channels


BRIEFING = "BriefDuMatin"


def briefing_receiver(receiver):
    """Mêmes canaux que les alertes, avec les modèles du brief (alertmanager/templates/notif.tmpl) et sans « résolu »."""
    out = {"name": "briefing"}
    for c in receiver.get("telegram_configs", []):
        out.setdefault("telegram_configs", []).append(dict(c, message='{{ template "briefing.telegram" . }}', send_resolved=False))
    for c in receiver.get("discord_configs", []):
        out.setdefault("discord_configs", []).append(dict(c, title='{{ template "briefing.title" . }}',
                                                          message='{{ template "briefing.text" . }}', send_resolved=False))
    for c in receiver.get("email_configs", []):
        out.setdefault("email_configs", []).append(dict(c, headers={"Subject": '{{ template "briefing.title" . }}'},
                                                        html='{{ template "briefing.html" . }}',
                                                        text='{{ template "briefing.text" . }}', send_resolved=False))
    return out if len(out) > 1 else None


TOKEN_RE = re.compile(r"[A-Za-z0-9_-]{16,128}")


def agent_gateway(env):
    """Contrôle du jeton d'agent pour la passerelle nginx : $agent_denied vaut 0 si l'envoi est accepté.
    AGENT_AUTH=required (défaut) : le bon jeton seulement. optional (installations d'avant le jeton) : aussi sans jeton,
    jamais avec un mauvais. Le jeton est contrôlé avant d'être écrit : rien d'autre qu'une valeur ne peut entrer dans nginx."""
    token = env.get("AGENT_TOKEN", "")
    if not TOKEN_RE.fullmatch(token):
        sys.exit("AGENT_TOKEN (.env) doit faire 16 à 128 caractères parmi A-Z a-z 0-9 _ - : supprime la ligne et relance ./setup.sh, "
                 "il en génère un nouveau. / AGENT_TOKEN in .env must be 16 to 128 characters (A-Z a-z 0-9 _ -): "
                 "delete the line and run ./setup.sh again, it creates a new one.")
    mode = (env.get("AGENT_AUTH") or "required").strip().lower()
    if mode not in ("required", "optional"):
        sys.exit(f"AGENT_AUTH (.env) : required ou optional, pas « {mode} ». / AGENT_AUTH in .env: required or optional, not \"{mode}\".")
    lines = ["# Généré par scripts/render_config.py (AGENT_TOKEN et AGENT_AUTH du .env) : ne pas modifier à la main",
             f"# AGENT_AUTH={mode}",
             "map $http_authorization $agent_denied {",
             "    default 1;"]
    if mode == "optional":
        lines.append('    "" 0;   # agents installés avant le jeton : à réinstaller, puis AGENT_AUTH=required')
    lines += [f'    "~^Bearer {token}$" 0;   # expression régulière : la casse compte', "}", ""]
    return "\n".join(lines), mode


def metrics_key(env):
    """Clé avec laquelle Prometheus lit /metrics (COCKPIT_METRICS_KEY). Contrôlée comme le jeton des agents : la même
    valeur part dans l'en-tête que Grafana envoie, rien d'autre qu'une valeur simple ne doit y entrer."""
    key = env.get("COCKPIT_METRICS_KEY", "")
    if not TOKEN_RE.fullmatch(key):
        sys.exit("COCKPIT_METRICS_KEY (.env) doit faire 16 à 128 caractères parmi A-Z a-z 0-9 _ - : supprime la ligne et "
                 "relance ./setup.sh, il en génère une nouvelle. / COCKPIT_METRICS_KEY in .env must be 16 to 128 "
                 "characters (A-Z a-z 0-9 _ -): delete the line and run ./setup.sh again, it creates a new one.")
    return key


def snmp_v3(env):
    """Compte « v3 » de snmp-exporter, avec les mêmes réglages que le cockpit (cockpit/app/snmp.py, v3_account)."""
    if not env.get("SNMP_V3_USER", "").strip():
        return {}
    clean = lambda v, d: re.sub(r"[^A-Z0-9]", "", (v or d).upper())
    auth, priv = clean(env.get("SNMP_V3_AUTH_PROTOCOL"), "SHA"), clean(env.get("SNMP_V3_PRIV_PROTOCOL"), "AES")
    auth, priv = {"SHA1": "SHA"}.get(auth, auth), {"AES128": "AES"}.get(priv, priv)
    a, x = env.get("SNMP_V3_AUTH_PASSWORD", ""), env.get("SNMP_V3_PRIV_PASSWORD", "")
    if auth not in ("MD5", "SHA", "SHA224", "SHA256", "SHA384", "SHA512") or priv not in ("DES", "AES", "AES192", "AES256", "AES192C", "AES256C") \
            or (a and len(a) < 8) or (x and (len(x) < 8 or not a)):
        print("! SNMPv3 ignoré : protocole inconnu, ou mot de passe de moins de 8 caractères (SNMP_V3_* dans .env). / "
              "SNMPv3 ignored: unknown protocol, or a password under 8 characters (SNMP_V3_* in .env).", file=sys.stderr)
        return {}
    out = {"version": 3, "username": env["SNMP_V3_USER"].strip(), "security_level": "authPriv" if a and x else "authNoPriv" if a else "noAuthNoPriv"}
    if a:
        out.update(auth_protocol=auth, password=a)
        if x:
            out.update(priv_protocol=priv, priv_password=x)
    return {"v3": out}


def _write(path, text):
    path.write_text(text, encoding="utf-8")
    path.chmod(0o644)


def render(root):
    env_path = root / ".env"
    if not env_path.exists():
        sys.exit("Fichier .env introuvable : lance ./setup.sh")
    env = load_env(env_path)
    secrets = root / "secrets"
    secrets.mkdir(exist_ok=True)
    secrets.chmod(0o700)

    config, channels = build(env)
    _write(secrets / "alertmanager.yml", "# Généré par scripts/render_config.py à partir du .env : ne pas modifier à la main\n"
           + json.dumps(config, indent=2, ensure_ascii=False) + "\n")
    print(f"Alertmanager configuré. Canaux : {', '.join(channels) if channels else 'aucun (renseigne le .env)'}")
    auth = {"auths": {"site": {"version": 2, "community": env.get("SNMP_COMMUNITY") or "public"}, **snmp_v3(env)}}
    _write(secrets / "snmp-auth.yml", "# Généré par scripts/render_config.py (SNMP_COMMUNITY du .env)\n" + json.dumps(auth, indent=2) + "\n")
    gateway, mode = agent_gateway(env)
    _write(secrets / "agent-gateway.conf", gateway)
    print("Agents : jeton exigé" if mode == "required" else "Agents : jeton accepté mais pas encore exigé (AGENT_AUTH=optional)")
    _write(secrets / "cockpit-metrics.key", metrics_key(env))   # Prometheus lit ce fichier à chaque collecte

    # Copies des versions précédentes, lisibles par tous les utilisateurs de la machine : retirées.
    for old in (root / "alertmanager" / "alertmanager.yml", root / "snmp" / "auth.yml"):
        try:
            old.unlink(missing_ok=True)
        except OSError as e:
            print(f"! {old} n'a pas pu être supprimé ({e}) : supprime-le à la main, il contient des secrets")
    try:
        (root / "snmp").rmdir()
    except OSError:
        pass


def main():
    render(ROOT)

if __name__ == "__main__":
    main()
