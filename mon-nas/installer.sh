#!/bin/bash
# Installe Mon NAS. À lancer sur l'ancien MacBook, celui qui sert de NAS.
#   bash installer.sh                  installer ou mettre à jour
#   bash installer.sh --reconfigurer   changer de disque ou de mot de passe
#   bash installer.sh --securiser      n'accepter que le HTTPS, par Tailscale
#   bash installer.sh --interne        ajouter le disque interne de ce Mac comme stockage
#   bash installer.sh --sans-interne   ne plus l'afficher (les fichiers restent en place)
#   bash installer.sh --ouvrir         rouvrir l'accès http sur le réseau local
#   bash installer.sh --desinstaller   tout retirer (tes fichiers ne sont pas touchés)
set -euo pipefail

ICI="$(cd "$(dirname "$0")" && pwd)"
DEST="$HOME/Library/Application Support/Mon NAS"
NOM="local.mon-nas.serveur"
AGENT="$HOME/Library/LaunchAgents/$NOM.plist"
JOURNAL="$HOME/Library/Logs/mon-nas.log"
DOMAINE="gui/$(id -u)"

[ "$(uname)" = "Darwin" ] || { echo "Ce script se lance sur un Mac." >&2; exit 1; }

arreter() {
  launchctl bootout "$DOMAINE/$NOM" 2>/dev/null || true
  sleep 1
}

if [ "${1:-}" = "--desinstaller" ]; then
  arreter
  TS="/Applications/Tailscale.app/Contents/MacOS/Tailscale"
  if [ -x "$TS" ] && [ -f "$DEST/donnees/partage-actif.json" ]; then  # referme l'accès public des liens de partage
    TAILSCALE_BE_CLI=1 "$TS" funnel --https=8443 off >/dev/null 2>&1 || true
  fi
  rm -f "$AGENT" "$JOURNAL"
  rm -rf "$DEST" "$HOME/Library/Caches/Mon NAS"
  echo "Mon NAS est désinstallé. Les fichiers de ton disque sont intacts."
  exit 0
fi

# Python : celui des outils Apple, sinon celui déjà installé
if xcode-select -p >/dev/null 2>&1 && /usr/bin/python3 -c '' 2>/dev/null; then
  PY=/usr/bin/python3
else
  PY=""
  for p in /opt/homebrew/bin/python3 /usr/local/bin/python3; do
    if [ -x "$p" ]; then PY="$p"; break; fi
  done
fi
if [ -z "$PY" ]; then
  echo "Il manque Python. macOS va te proposer d'installer les outils de ligne de commande :"
  echo "accepte, attends la fin, puis relance ce script."
  xcode-select --install || true
  exit 1
fi
"$PY" -c 'import sys; sys.exit(sys.version_info < (3, 7))' || {
  echo "Python est trop ancien ($("$PY" --version)). Installe une version récente depuis python.org." >&2
  exit 1
}

echo "Installation de Mon NAS sur $(scutil --get ComputerName)"
arreter
mkdir -p "$DEST/web" "$HOME/Library/LaunchAgents" "$HOME/Library/Logs"
if [ "$ICI" != "$DEST" ]; then  # lancé depuis le dossier installé : rien à copier
  cp "$ICI/serveur.py" "$ICI/installer.sh" "$ICI/LISEZMOI.txt" "$DEST/"
  rm -f "$DEST"/web/*
  cp "$ICI"/web/* "$DEST/web/"
fi

if [ ! -f "$DEST/donnees/config.json" ] || [ "${1:-}" = "--reconfigurer" ]; then
  "$PY" "$DEST/serveur.py" --configurer
fi

# Démarrage à l'ouverture de session. Python est lancé directement : c'est à lui que macOS
# accorde l'accès au disque.
"$PY" - "$AGENT" "$NOM" "$PY" "$DEST/serveur.py" "$JOURNAL" <<'PYTHON'
import plistlib, sys
agent, nom, py, serveur, journal = sys.argv[1:]
with open(agent, "wb") as f:
    plistlib.dump({
        "Label": nom,
        "ProgramArguments": [py, serveur],
        "EnvironmentVariables": {"PATH": "/usr/bin:/bin:/usr/sbin:/sbin"},
        "RunAtLoad": True, "KeepAlive": True, "ThrottleInterval": 10,
        "StandardOutPath": journal, "StandardErrorPath": journal}, f)
PYTHON
rm -f "$JOURNAL"
launchctl bootstrap "$DOMAINE" "$AGENT"

# Attend le résultat du test d'accès au disque écrit par le serveur
acces() {
  local e=""
  for _ in $(seq 1 60); do
    e="$(awk '/^ACCES /{e=$2} END{print e}' "$JOURNAL" 2>/dev/null || true)"
    if [ -n "$e" ]; then break; fi
    sleep 1
  done
  echo "${e:-inconnu}"
}

echo "Vérification de l'accès au disque. Si macOS te demande l'autorisation, accepte."
ETAT="$(acces)"
if [ "$ETAT" = "bloque" ]; then
  PYAPP="$("$PY" "$DEST/serveur.py" --executable)"
  echo
  echo "macOS bloque l'accès au disque. Deux fenêtres vont s'ouvrir :"
  echo "  1. Dans « Accès complet au disque », clique sur le cadenas et entre ton mot de passe."
  echo "  2. Depuis le Finder, glisse « $(basename "$PYAPP") » dans la liste, puis vérifie qu'il est coché."
  open "x-apple.systempreferences:com.apple.preference.security?Privacy_AllFiles" || true
  open -R "$PYAPP" || true
  read -r -p "Quand c'est fait, appuie sur Entrée ici : " _
  arreter
  rm -f "$JOURNAL"
  launchctl bootstrap "$DOMAINE" "$AGENT"
  ETAT="$(acces)"
fi
case "$ETAT" in
  ok) echo "Accès au disque : autorisé." ;;
  bloque) echo "macOS bloque toujours l'accès. Redémarre le MacBook, puis relance ce script." ;;
  droits) echo "Ton compte n'a pas les droits sur le disque : sélectionne-le dans le Finder, fais Cmd + I"
          echo "et coche « Ignorer les autorisations de ce volume »." ;;
  absent) echo "Le disque partagé n'est pas branché." ;;
  *) echo "Je n'ai pas pu vérifier l'accès au disque." ;;
esac

reglage() {
  "$PY" -c 'import json,sys; print(json.load(open(sys.argv[1])).get(sys.argv[2]) or "")' "$DEST/donnees/config.json" "$1"
}
PORT="$(reglage port)"

attendre() {
  for _ in 1 2 3 4 5 6 7 8 9 10; do
    if curl -fs -m 5 -o /dev/null "http://127.0.0.1:$PORT/"; then return 0; fi
    sleep 1
  done
  echo "Le serveur n'a pas démarré. Dernières lignes du journal :" >&2
  tail -n 20 "$JOURNAL" >&2 || true
  exit 1
}
redemarrer() {
  arreter
  launchctl bootstrap "$DOMAINE" "$AGENT"
  attendre
}
attendre

if [ "${1:-}" = "--interne" ]; then
  INTERNE="$HOME/Stockage NAS"
  mkdir -p "$INTERNE"
  "$PY" "$DEST/serveur.py" --interne "$INTERNE"
  redemarrer
  echo "Le disque interne est ajouté. Ses fichiers sont dans « Stockage NAS », dans ton dossier personnel."
  echo "Espace libre : $(df -h "$INTERNE" | awk 'NR==2{print $4}'). 15 Go restent toujours réservés à macOS."
fi
if [ "${1:-}" = "--sans-interne" ]; then
  "$PY" "$DEST/serveur.py" --interne ""
  redemarrer
  echo "Le disque interne n'apparaît plus. Ses fichiers sont toujours dans « Stockage NAS »."
fi
if [ "${1:-}" = "--ouvrir" ]; then
  "$PY" "$DEST/serveur.py" --ouvrir
  redemarrer
  echo "L'accès http est rouvert sur ton réseau local."
fi

if [ "${1:-}" = "--securiser" ]; then
  TS="${MON_NAS_TAILSCALE:-/Applications/Tailscale.app/Contents/MacOS/Tailscale}"
  [ -x "$TS" ] || { echo "Tailscale n'est pas installé dans Applications. Rien n'a changé." >&2; exit 1; }
  NOM_TS="$(TAILSCALE_BE_CLI=1 "$TS" status --json 2>/dev/null \
    | "$PY" -c 'import json,sys; print(json.load(sys.stdin)["Self"]["DNSName"].rstrip("."))' 2>/dev/null || true)"
  [ -n "$NOM_TS" ] || { echo "Tailscale n'est pas connecté. Ouvre-le, connecte-toi, puis relance. Rien n'a changé." >&2; exit 1; }
  echo
  echo "Activation du HTTPS. Si une adresse s'affiche, ouvre-la et accepte."
  TAILSCALE_BE_CLI=1 "$TS" serve --bg "$PORT" || { echo "Tailscale a refusé. Rien n'a changé." >&2; exit 1; }
  echo "Test de https://$NOM_TS (jusqu'à deux minutes la première fois)…"
  OK=""
  for _ in 1 2 3 4 5 6 7 8; do
    if curl -fs -m 15 "https://$NOM_TS/manifest.webmanifest" 2>/dev/null | grep -q '"Mon NAS"'; then OK=1; break; fi
    sleep 3
  done
  if [ -z "$OK" ]; then
    echo "L'adresse HTTPS ne répond pas encore : je laisse l'accès actuel ouvert pour ne pas te bloquer." >&2
    echo "Vérifie que MagicDNS et HTTPS sont activés sur https://login.tailscale.com/admin/dns, puis relance." >&2
    exit 1
  fi
  "$PY" "$DEST/serveur.py" --securiser "$NOM_TS"
  redemarrer
  echo "Accès http fermé : le serveur n'accepte plus que le HTTPS, par Tailscale."

  # Contrôles en lecture seule : rien n'est modifié ici
  echo
  echo "Contrôle de ce Mac :"
  if /usr/libexec/ApplicationFirewall/socketfilterfw --getglobalstate 2>/dev/null | grep -qi "enabled"; then
    echo "  OK        pare-feu actif"
  else
    echo "  À FAIRE   pare-feu : Préférences Système > Sécurité et confidentialité > Coupe-feu"
  fi
  if [ "$(defaults read /Library/Preferences/SystemConfiguration/com.apple.smb.server AllowGuestAccess 2>/dev/null || echo 0)" = "1" ]; then
    echo "  À FAIRE   accès invité : Préférences Système > Utilisateurs et groupes > Utilisateur invité, décoche l'accès aux dossiers partagés"
  else
    echo "  OK        pas d'accès invité aux dossiers partagés"
  fi
  if nc -z -G 1 127.0.0.1 22 >/dev/null 2>&1; then
    echo "  À VOIR    session à distance (SSH) active : désactive-la dans Partage si tu ne t'en sers pas"
  else
    echo "  OK        session à distance (SSH) désactivée"
  fi
  if nc -z -G 1 127.0.0.1 5900 >/dev/null 2>&1; then
    echo "  À VOIR    partage d'écran actif : désactive-le dans Partage si tu ne t'en sers pas"
  else
    echo "  OK        partage d'écran désactivé"
  fi
fi

echo
if [ "$(reglage prive)" = "True" ]; then
  echo "C'est prêt. Depuis tes appareils où Tailscale est actif :"
  echo "    https://$(reglage https)"
else
  echo "C'est prêt. Depuis n'importe quel appareil de ton réseau :"
  echo "    http://$(scutil --get LocalHostName).local:$PORT"
  IP="$(ipconfig getifaddr "$(route -n get default 2>/dev/null | awk '/interface:/{print $2}')" 2>/dev/null || true)"
  if [ -n "$IP" ]; then echo "    http://$IP:$PORT"; fi
fi
open "http://127.0.0.1:$PORT/"
