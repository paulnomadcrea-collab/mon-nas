#!/bin/bash
# Installe l'app Mon NAS sur le Mac depuis lequel tu te connectes au NAS.
#   bash installer.sh                  installer ou mettre à jour
#   bash installer.sh --desinstaller   retirer l'app et ses réglages
set -euo pipefail

ICI="$(cd "$(dirname "$0")" && pwd)"
ID="local.mon-nas.mac"
APP="$HOME/Applications/Mon NAS.app"

[ "$(uname)" = "Darwin" ] || { echo "Ce script se lance sur un Mac." >&2; exit 1; }

retirer_app() {
  osascript -e "if application id \"$ID\" is running then tell application id \"$ID\" to quit" >/dev/null 2>&1 || true
  [ -e "$APP" ] || return 0
  if [ "$(defaults read "$APP/Contents/Info" CFBundleIdentifier 2>/dev/null || true)" = "$ID" ]; then
    rm -rf "$APP"
  else
    mv "$APP" "$HOME/.Trash/Mon NAS (ancienne $(date +%H%M%S)).app"
  fi
}

if [ "${1:-}" = "--desinstaller" ]; then
  retirer_app
  defaults delete "$ID" 2>/dev/null || true
  echo "L'app Mon NAS est retirée de ce Mac. Le NAS et ses fichiers ne changent pas."
  exit 0
fi

if [ "$(sw_vers -productVersion | cut -d. -f1)" -lt 13 ]; then
  echo "Cette app demande macOS 13 ou plus récent." >&2
  exit 1
fi
if ! xcode-select -p >/dev/null 2>&1 || ! xcrun --find swiftc >/dev/null 2>&1; then
  echo "Il manque les outils de ligne de commande d'Apple, qui servent à fabriquer l'app."
  echo "Accepte leur installation, attends la fin, puis relance ce script."
  xcode-select --install || true
  exit 1
fi

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
NEUVE="$TMP/Mon NAS.app"
mkdir -p "$NEUVE/Contents/MacOS" "$NEUVE/Contents/Resources" "$TMP/icone.iconset" "$HOME/Applications"

echo "Fabrication de l'app, une minute environ…"
if ! xcrun swiftc -swift-version 5 -parse-as-library -O -target "$(uname -m)-apple-macos13.0" \
     -o "$NEUVE/Contents/MacOS/MonNAS" "$ICI/MonNAS.swift" 2>"$TMP/journal"; then
  grep -A3 "error:" "$TMP/journal" >&2 || cat "$TMP/journal" >&2
  echo "La fabrication a échoué. Copie les lignes ci-dessus et envoie-les à Claude." >&2
  exit 1
fi

for t in 16 32 128 256; do
  sips -z $t $t "$ICI/icone.png" --out "$TMP/icone.iconset/icon_${t}x${t}.png" >/dev/null
  sips -z $((t * 2)) $((t * 2)) "$ICI/icone.png" --out "$TMP/icone.iconset/icon_${t}x${t}@2x.png" >/dev/null
done
iconutil -c icns "$TMP/icone.iconset" -o "$NEUVE/Contents/Resources/icone.icns"

cat > "$NEUVE/Contents/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>CFBundleIdentifier</key><string>$ID</string>
<key>CFBundleName</key><string>Mon NAS</string>
<key>CFBundleExecutable</key><string>MonNAS</string>
<key>CFBundleIconFile</key><string>icone</string>
<key>CFBundlePackageType</key><string>APPL</string>
<key>CFBundleShortVersionString</key><string>1.3</string>
<key>CFBundleVersion</key><string>4</string>
<key>CFBundleDevelopmentRegion</key><string>fr</string>
<key>LSMinimumSystemVersion</key><string>13.0</string>
<key>NSHighResolutionCapable</key><true/>
<key>NSLocalNetworkUsageDescription</key><string>Mon NAS se connecte à ton ancien MacBook sur ton réseau.</string>
<key>NSAppTransportSecurity</key><dict><key>NSAllowsArbitraryLoads</key><true/></dict>
</dict></plist>
PLIST
codesign --force --sign - "$NEUVE"

retirer_app
mv "$NEUVE" "$APP"
echo "C'est prêt : l'app est dans le dossier Applications de ton compte."
open "$APP"
