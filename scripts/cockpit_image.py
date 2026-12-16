#!/usr/bin/env python3
"""Choisit l'image toute prête du cockpit qui correspond au code de ce dossier (utilisé par setup.sh et par la CI).

  python3 scripts/cockpit_image.py         affiche l'image à télécharger, ou rien = construire l'image sur place
  python3 scripts/cockpit_image.py --tag   affiche seulement l'étiquette du dossier cockpit/ (tree-<empreinte>)

L'étiquette est l'empreinte git du dossier cockpit/ : elle ne change que si le code du cockpit change,
et la même empreinte donne toujours la même image. La CI publie chaque image sous cette étiquette.

Réglage COCKPIT_IMAGE (dans .env) :
  auto (défaut)                 image officielle si le dossier cockpit/ n'a pas été modifié, sinon construction locale
  build                         toujours construire sur cette machine (réseau sans accès à ghcr.io, code modifié…)
  registre/nom                  ton propre registre (miroir) ; l'étiquette est choisie automatiquement
  registre/nom:étiquette        cette image précise, telle quelle
Bibliothèque standard uniquement.
"""
import os
import re
import subprocess
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_REPO = "ghcr.io/b2zo0/netcockpit"
# Publié avec chaque version par .github/workflows/release.yml : l'empreinte de l'image construite pour ce code
PIN_URL = "https://github.com/B2ZO0/netcockpit/releases/download/{version}/cockpit-image.txt"
BUILD_WORDS = {"build", "local", "off", "no", "false", "0"}


def _git(root, *args):
    try:
        out = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.SubprocessError):
        return None
    return out.stdout.strip() if out.returncode == 0 else None


def cockpit_tag(root=ROOT):
    """Étiquette de l'image pour le dossier cockpit/ tel qu'il est dans le dernier commit, ou None (pas de git)."""
    tree = _git(root, "rev-parse", "HEAD:cockpit")
    if not tree or len(tree) < 12:
        return None
    return "tree-" + tree[:12]


def cockpit_unchanged(root=ROOT):
    """Vrai si le dossier cockpit/ est exactement celui du dernier commit (rien de modifié ni d'ajouté à la main)."""
    status = _git(root, "status", "--porcelain", "--untracked-files=all", "--", "cockpit")
    return status == ""


def _download(url):
    with urllib.request.urlopen(url, timeout=10) as r:  # nosec B310 - fixed https address above
        return r.read(2000).decode("utf-8", "replace")


def released_digest(root=ROOT, download=_download):
    """Sur une version publiée (étiquette vX.Y.Z) : l'empreinte de son image, « sha256:… », écrite dans la version sur GitHub.
    L'image est alors désignée par son contenu : une étiquette déplacée sur ghcr.io n'y change rien.
    None entre deux versions, pour une version d'avant la 1.3, ou sans accès à github.com : l'étiquette sert, comme avant."""
    tags = [t for t in (_git(root, "tag", "--points-at", "HEAD") or "").split() if re.fullmatch(r"v\d+\.\d+\.\d+", t)]
    tree = cockpit_tag(root)
    if not tags or not tree:
        return None
    try:
        text = download(PIN_URL.format(version=sorted(tags)[-1]))
    except (OSError, ValueError):
        return None
    m = re.fullmatch(r"(tree-[0-9a-f]{12}) (sha256:[0-9a-f]{64})", text.strip())
    return m.group(2) if m and m.group(1) == tree else None


def choose(setting, root=ROOT):
    """Image à télécharger pour ce réglage COCKPIT_IMAGE, ou "" pour construire sur place."""
    value = (setting or "").strip() or "auto"
    if value.lower() in BUILD_WORDS:
        return ""
    if value.lower() == "auto":
        digest = released_digest(root) if cockpit_unchanged(root) else None
        if digest:
            return f"{DEFAULT_REPO}@{digest}"
        repo = DEFAULT_REPO
    else:
        last = value.rsplit("/", 1)[-1]
        if ":" in last or "@" in value:
            return value          # étiquette ou empreinte précise : utilisée telle quelle
        repo = value
    if not cockpit_unchanged(root):
        return ""                 # code du cockpit modifié ou pas installé avec git : l'image officielle ne lui correspondrait pas
    tag = cockpit_tag(root)
    return f"{repo}:{tag}" if tag else ""


def main(argv):
    if "--tag" in argv:
        tag = cockpit_tag()
        if not tag:
            print("cockpit_image: not a git checkout", file=sys.stderr)
            return 1
        print(tag)
        return 0
    print(choose(os.environ.get("COCKPIT_IMAGE", "")))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
