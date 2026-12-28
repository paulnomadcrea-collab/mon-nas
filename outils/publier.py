#!/usr/bin/env python3
"""Prépare une version : python3 outils/publier.py "Nouveauté 1" "Nouveauté 2"

Crée versions/mon-nas-X.zip et version.json à partir de mon-nas/, puis affiche le code de contrôle.
Ce code se donne au propriétaire du NAS dans la conversation. Il ne doit JAMAIS être écrit dans ce dépôt.
"""
import base64
import hashlib
import json
import os
import re
import sys
import zipfile

os.chdir(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
notes = sys.argv[1:]
with open("mon-nas/serveur.py", encoding="utf-8") as f:
    version = re.search(r'^VERSION = "([\d.]+)"', f.read(), re.M).group(1)
cible = "versions/mon-nas-%s.zip" % version
if os.path.exists(cible):
    sys.exit("La version %s est déjà publiée : augmente VERSION dans mon-nas/serveur.py." % version)
if not notes:
    sys.exit("Indique au moins une nouveauté.")
fichiers = sorted(os.path.join(d, n) for d, _, ns in os.walk("mon-nas") for n in ns
                  if "__pycache__" not in d and not n.startswith("."))
os.makedirs("versions", exist_ok=True)
with zipfile.ZipFile(cible, "w", zipfile.ZIP_DEFLATED) as z:
    for chemin in fichiers:
        info = zipfile.ZipInfo(chemin, (2026, 1, 1, 0, 0, 0))
        info.compress_type, info.external_attr = zipfile.ZIP_DEFLATED, 0o644 << 16
        with open(chemin, "rb") as f:
            z.writestr(info, f.read())
with open("version.json", "w", encoding="utf-8") as f:
    json.dump({"version": version, "notes": notes}, f, ensure_ascii=False, indent=1)
with open(cible, "rb") as f:
    code = base64.b32encode(hashlib.sha256(f.read()).digest()).decode()[:20]
print("Version %s prête : %s" % (version, cible))
print("Code de contrôle : " + "-".join(code[i:i + 4] for i in range(0, 20, 4)))
print("Lien à donner : <adresse du NAS>/#/maj/%s/%s" % (version, "-".join(code[i:i + 4] for i in range(0, 20, 4))))
