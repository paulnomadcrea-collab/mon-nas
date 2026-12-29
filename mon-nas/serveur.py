#!/usr/bin/env python3
"""Mon NAS : tableau de bord et explorateur de fichiers pour un Mac utilisé comme NAS.

Python standard uniquement (3.7 ou plus récent), aucune dépendance.
    python3 serveur.py --configurer   choisir le dossier et le mot de passe
    python3 serveur.py                démarrer le serveur
"""
import base64
import calendar
import errno
import getpass
import hashlib
import hmac
import html
import io
import ipaddress
import json
import mimetypes
import os
import plistlib
import re
import secrets
import shutil
import socket
import stat
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unicodedata
import urllib.error
import urllib.request
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, urlsplit

VERSION = "2.12"
DEPOT = "https://raw.githubusercontent.com/paulnomadcrea-collab/mon-nas/main/"
ICI = os.path.dirname(os.path.abspath(__file__))
WEB = os.path.join(ICI, "web")
DONNEES = os.environ.get("MON_NAS_DONNEES") or os.path.expanduser(
    "~/Library/Application Support/Mon NAS/donnees")
CACHE = os.environ.get("MON_NAS_CACHE") or os.path.expanduser("~/Library/Caches/Mon NAS")
VOLUMES = os.environ.get("MON_NAS_VOLUMES") or "/Volumes"
CORBEILLE = ".corbeille-mon-nas"
ITERATIONS = 300000
DUREE_SESSION = 30 * 86400

IMAGES_WEB = {".jpg", ".jpeg", ".png", ".gif", ".webp"}
IMAGES = IMAGES_WEB | {".heic", ".heif", ".tif", ".tiff", ".bmp", ".psd", ".dng", ".cr2", ".cr3",
                       ".nef", ".arw", ".orf", ".raf", ".rw2"}
VIDEOS = {".mp4", ".mov", ".m4v", ".webm", ".avi", ".mkv", ".mts"}
SONS = {".mp3", ".m4a", ".wav", ".aac", ".flac"}
# Seuls ces types s'affichent dans le navigateur ; tout le reste est téléchargé.
EN_LIGNE = IMAGES_WEB | {".mp4", ".mov", ".m4v", ".webm", ".pdf"} | SONS

verrou = threading.RLock()


# ---------------------------------------------------------------- stockage JSON

def lire_json(nom, defaut):
    try:
        with open(os.path.join(DONNEES, nom), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return defaut


def ecrire_json(nom, valeur):
    os.makedirs(DONNEES, mode=0o700, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=DONNEES)  # mkstemp crée le fichier en 0600
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(valeur, f, ensure_ascii=False, indent=1)
    os.replace(tmp, os.path.join(DONNEES, nom))


# ---------------------------------------------------------------- mot de passe et sessions

def hacher(mdp, sel):
    return hashlib.pbkdf2_hmac("sha256", mdp.encode("utf-8"), bytes.fromhex(sel), ITERATIONS).hex()


def empreinte(jeton):
    return hashlib.sha256(jeton.encode()).hexdigest()


class Sessions:
    def __init__(self):
        self.actives = lire_json("sessions.json", {})
        self.echecs = {}

    def bloque(self, ip):
        with verrou:
            recents = [t for t in self.echecs.get(ip, []) if time.time() - t < 300]
            self.echecs[ip] = recents
            return len(recents) >= 6

    def echec(self, ip):
        with verrou:
            self.echecs.setdefault(ip, []).append(time.time())

    def ouvrir(self, ip):
        jeton = secrets.token_urlsafe(32)
        with verrou:
            self.echecs.pop(ip, None)
            maintenant = time.time()
            self.actives = {k: v for k, v in self.actives.items() if v > maintenant}
            self.actives[empreinte(jeton)] = maintenant + DUREE_SESSION
            ecrire_json("sessions.json", self.actives)
        return jeton

    def valide(self, jeton):
        return bool(jeton) and self.actives.get(empreinte(jeton), 0) > time.time()

    def fermer(self, jeton):
        with verrou:
            self.actives.pop(empreinte(jeton), None)
            ecrire_json("sessions.json", self.actives)


# ---------------------------------------------------------------- mesures du système

def commande(*args, delai=15):
    try:
        r = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=delai)
        return r.stdout
    except (OSError, subprocess.SubprocessError):
        return b""


def texte(*args, **kw):
    return commande(*args, **kw).decode("utf-8", "replace")


def lire_cpu(sortie):
    m = re.findall(r"CPU usage:.*?([\d.,]+)% idle", sortie)
    return round(100 - float(m[-1].replace(",", ".")), 1) if m else None


def lire_ram(vm_stat, total):
    if not total:
        return None
    page = re.search(r"page size of (\d+)", vm_stat)
    page = int(page.group(1)) if page else 4096
    pages = dict(re.findall(r'^"?([^":\n]+)"?:\s+(\d+)\.', vm_stat, re.M))
    noms = ("Pages active", "Pages wired down", "Pages occupied by compressor")
    if noms[0] not in pages:
        return None
    return {"utilise": min(total, sum(int(pages.get(n, 0)) for n in noms) * page), "total": total}


def lire_reseau(netstat, interface):
    for ligne in netstat.splitlines():
        c = ligne.split()
        if len(c) >= 10 and c[0].rstrip("*") == interface and c[2].startswith("<Link"):
            try:
                return int(c[-5]), int(c[-2])  # octets reçus, envoyés
            except ValueError:
                return None
    return None


def lire_ports(sortie):
    """{"en0": "Wi-Fi", "en5": "USB 10/100/1000 LAN"} d'après networksetup."""
    return {d: p for p, d in re.findall(r"Hardware Port: (.+)\nDevice: (\S+)", sortie)}


def lire_wifi(airport):
    """(débit en Mbit/s, qualité du signal)"""
    debit, rssi = (re.search(r"%s: (-?\d+)" % c, airport) for c in ("lastTxRate", "agrCtlRSSI"))
    force = int(rssi.group(1)) if rssi else 0
    qualite = None if force >= 0 else "bon" if force >= -62 else "moyen" if force >= -73 else "faible"
    return int(debit.group(1)) if debit and int(debit.group(1)) > 0 else None, qualite


def detail_wifi(airport):
    """Tout ce qui sert à choisir la place du Mac et la bande de la box."""
    def champ(nom, motif=r"-?\d+"):
        m = re.search(r"^\s*%s: (%s)" % (nom, motif), airport, re.M)
        return m.group(1) if m else None
    force, bruit = int(champ("agrCtlRSSI") or 0), int(champ("agrCtlNoise") or 0)
    if force >= 0:
        return None
    canal = (champ("channel", r"[\d,-]+") or "").split(",")
    numero_canal = int(canal[0]) if canal[0].isdigit() else None
    debit, qualite = lire_wifi(airport)
    return {"force": force, "bruit": bruit if bruit < 0 else None, "canal": numero_canal, "debit": debit, "qualite": qualite,
            "bande": None if numero_canal is None else "5 GHz" if numero_canal > 14 else "2,4 GHz",
            "largeur": int(canal[1]) if len(canal) > 1 and canal[1].isdigit() else 20}


def lire_internet(sortie):
    """Résultat de networkQuality, l'outil d'Apple. On lit le texte, où l'unité est écrite, plutôt que le JSON."""
    def debit(sens):
        m = re.findall(sens + r"(?:link|load) capacity:\s*([\d.]+)\s*([KMG]?)bps", sortie, re.I)
        return round(float(m[-1][0]) * {"": 1e-6, "K": 1e-3, "M": 1, "G": 1000}[m[-1][1].upper()], 1) if m else None
    delai = re.findall(r"Idle Latency:\s*([\d.]+)\s*milli", sortie, re.I)
    v = {"recu": debit("Down"), "envoye": debit("Up"), "delai": round(float(delai[-1])) if delai else None}
    return v if v["recu"] is not None and v["envoye"] is not None else None


def lire_ethernet(ifconfig):
    m = re.search(r"media: .*?\((\d+)(G?)base", ifconfig, re.I)
    return int(m.group(1)) * (1000 if m.group(2) else 1) if m else None


def lire_batterie(pmset):
    m = re.search(r"(\d+)%;\s*([^;]+);", pmset)
    if not m:
        return None
    return {"niveau": int(m.group(1)), "secteur": "AC Power" in pmset,
            "charge": m.group(2).strip() == "charging"}


def lire_sante_batterie(brut):
    try:
        for bloc in json.loads(brut or b"{}").get("SPPowerDataType", []):
            sante = bloc.get("sppower_battery_health_info")
            if sante:
                return {"cycles": sante.get("sppower_battery_cycle_count"),
                        "etat": sante.get("sppower_battery_health")}
    except (ValueError, AttributeError):
        pass
    return None


class Mesures:
    """Relève les mesures seulement quand quelqu'un regarde, pour ménager un vieux Mac."""

    def __init__(self):
        self.valeurs = {}
        self.vu = 0
        self.reveil = threading.Event()
        self.lent = {}
        self.dernier_reseau = None
        threading.Thread(target=self.boucle, daemon=True).start()

    def etat(self):
        self.vu = time.time()
        self.reveil.set()
        return dict(self.valeurs)

    def memo(self, cle, duree, fonction):
        quand, valeur = self.lent.get(cle, (0, None))
        if time.time() - quand > duree:
            valeur = fonction()
            self.lent[cle] = (time.time(), valeur)
        return valeur

    def boucle(self):
        while True:
            if time.time() - self.vu > 20:
                self.reveil.clear()
                self.dernier_reseau = None
                self.reveil.wait()
            try:
                self.relever()
            except Exception as e:  # une mesure ratée ne doit pas arrêter la boucle
                print("Mesure impossible :", e, file=sys.stderr, flush=True)
            time.sleep(2)

    def relever(self):
        v = {}
        interface = self.memo("interface", 60, lambda: (
            re.search(r"interface: (\S+)", texte("route", "-n", "get", "default")) or [None, None])[1])
        octets = lire_reseau(texte("netstat", "-ibn"), interface) if interface else None
        instant = time.time()
        v["reseau"] = None
        if octets:
            v["reseau"] = {"interface": interface, "recu": 0, "envoye": 0}
            if self.dernier_reseau and self.dernier_reseau[0] == interface:
                _, t, r, e = self.dernier_reseau
                ecart = max(instant - t, 0.1)
                v["reseau"]["recu"] = max(0, round((octets[0] - r) / ecart))
                v["reseau"]["envoye"] = max(0, round((octets[1] - e) / ecart))
            self.dernier_reseau = (interface, instant) + octets
        total = self.memo("ram", 1e9, lambda: int(texte("sysctl", "-n", "hw.memsize").strip() or 0))
        v["ram"] = lire_ram(texte("vm_stat"), total)
        v["batterie"] = lire_batterie(texte("pmset", "-g", "batt"))
        if v["batterie"]:
            v["batterie"]["sante"] = self.memo("sante", 3600, lambda: lire_sante_batterie(
                commande("system_profiler", "SPPowerDataType", "-json", delai=40)))
        m = re.search(r"sec = (\d+)", texte("sysctl", "-n", "kern.boottime"))
        v["demarre"] = int(m.group(1)) if m else None
        v["disques"] = self.disques()
        v["finder"] = self.memo("smb", 20, port_smb)
        v["cpu"] = self.valeurs.get("cpu")
        self.valeurs = dict(v)
        v["cpu"] = lire_cpu(texte("top", "-l", "2", "-n", "0", "-s", "1"))
        self.valeurs = v

    def disques(self):
        chemins = ["/System/Volumes/Data" if os.path.isdir("/System/Volumes/Data") else "/"] + volumes()
        liens = [(n, volume_de(d) or chemins[0]) for n, d in stockages() if present(d)]
        resultat = []
        for i, chemin in enumerate(chemins):
            try:
                u = shutil.disk_usage(chemin)
            except OSError:
                continue
            info = infos_volume(chemin)
            if info.get("image"):
                continue
            noms = [n for n, v in liens if v == chemin]
            resultat.append({
                "nom": "MacBook (disque interne)" if i == 0 else os.path.basename(chemin), "interne": i == 0,
                "total": u.total, "utilise": u.total - u.free, "partage": bool(noms), "stockages": noms,
                "format": info.get("format"), "smart": info.get("smart")})
        return resultat


def port_smb():
    try:
        with socket.create_connection(("127.0.0.1", 445), 1):
            return True
    except OSError:
        return False


# ---------------------------------------------------------------- fichiers

class Erreur(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code, self.message = code, message


def refus(e):
    """EPERM : protection de macOS. EACCES : droits ordinaires du fichier ou du dossier."""
    if e.errno == errno.EPERM:
        return Erreur(403, "macOS bloque l'accès au disque. Sur l'ancien MacBook, relance installer.sh : "
                           "il te guidera pour donner l'autorisation.")
    return Erreur(403, "Ton compte n'a pas les droits sur cet élément. Sur l'ancien MacBook, sélectionne le disque "
                       "dans le Finder, fais Cmd + I et coche « Ignorer les autorisations de ce volume ».")


def executable():
    """L'application que macOS doit autoriser : Python.app pour un Python installé en framework."""
    app = os.path.join(sys.base_prefix, "Resources", "Python.app")
    return app if os.path.isdir(app) else os.path.realpath(sys.executable)


def verifier_acces():
    """Touche le disque dès le démarrage, pour que macOS pose sa question tout de suite."""
    etat = "absent"
    try:
        for _, dossier in stockages():
            if present(dossier):
                os.listdir(dossier)
                etat = "ok"
        volume = volume_de(config()["racine"])
        if volume and not config().get("racine_uuid") and os.path.ismount(volume):
            modifier_config(racine_uuid=infos_volume(volume).get("uuid"))
    except PermissionError as e:
        etat = "bloque" if e.errno == errno.EPERM else "droits"
    except OSError:
        etat = "absent"
    print("ACCES %s" % etat, flush=True)


class ErreurLien(Erreur):
    """Erreur que l'on règle en ouvrant une page."""

    def __init__(self, code, message, lien):
        super().__init__(code, message)
        self.lien = lien


_config = None


def config():
    global _config
    if _config is None:
        _config = lire_json("config.json", {})
    return _config


MARGE_INTERNE = 15 * 1000 ** 3  # place toujours laissée à macOS sur le disque du Mac


INTERNE = os.path.expanduser("~/Stockage NAS")
INTERNE_NOM = "MacBook"


def modifier_config(**valeurs):
    global _config
    with verrou:
        _config = dict(config(), **valeurs)
        ecrire_json("config.json", _config)


def volumes():
    """Disques montés dans /Volumes, sans le disque de démarrage."""
    try:
        noms = sorted(n for n in os.listdir(VOLUMES) if n[0] != ".")
    except OSError:
        return []
    chemins = [os.path.join(VOLUMES, n) for n in noms]
    return [c for c in chemins if not os.path.islink(c) and os.path.ismount(c)]


_infos = {}


def infos_volume(chemin):
    """Ce que diskutil sait d'un volume, gardé dix minutes tant que c'est le même disque."""
    try:
        # macOS réutilise les numéros de disque : la date de création et la taille lèvent le doute
        etat, taille = os.stat(chemin), os.statvfs(chemin)
        cle = (chemin, etat.st_dev, getattr(etat, "st_birthtime", 0), taille.f_blocks)
    except OSError:
        return {}
    quand, valeur = _infos.get(cle, (0, None))
    if time.time() - quand > 600:
        try:
            d = plistlib.loads(commande("diskutil", "info", "-plist", chemin))
        except Exception:
            d = {}
        valeur = {"format": d.get("FilesystemUserVisibleName") or d.get("FilesystemName"),
                  "smart": d.get("SMARTStatus"), "uuid": d.get("VolumeUUID") or d.get("DiskUUID"),
                  "image": d.get("BusProtocol") == "Disk Image", "lecture_seule": d.get("WritableVolume") is False}
        if d:
            _infos[cle] = (time.time(), valeur)
    return valeur


def volume_de(chemin):
    """/Volumes/Nom pour un chemin situé sur un disque externe, sinon None."""
    if not chemin.startswith(VOLUMES + "/"):
        return None
    return os.path.join(VOLUMES, chemin[len(VOLUMES) + 1:].split("/")[0])


def present(dossier):
    """Vrai si le disque est monté. Un dossier vide oublié dans /Volumes ne compte pas :
    y écrire remplirait le disque interne sans prévenir."""
    volume = volume_de(dossier)
    return os.path.isdir(dossier) and (volume is None or os.path.ismount(volume))


def suivre(chemin, uuid):
    """Retrouve un disque que macOS a monté sous un autre nom, comme « Photos 1 »."""
    volume = volume_de(chemin)
    if not uuid or volume is None:
        return chemin
    if os.path.ismount(volume) and infos_volume(volume).get("uuid") in (uuid, None):
        return chemin
    for v in volumes():
        if infos_volume(v).get("uuid") == uuid:
            return v + chemin[len(volume):]
    return chemin if not os.path.ismount(volume) else os.path.join(VOLUMES, ".absent", os.path.basename(chemin))


def stockages():
    """[(nom affiché, dossier)] : le disque principal, les disques ajoutés, puis le disque interne."""
    c = config()
    liste = [(c.get("racine_nom") or os.path.basename(c["racine"].rstrip("/")) or "Disque", suivre(c["racine"], c.get("racine_uuid")))]
    liste += [(a["nom"], suivre(a["chemin"], a.get("uuid"))) for a in c.get("autres", [])]
    if c.get("interne"):
        liste.append((nom_unique(INTERNE_NOM, [n for n, _ in liste]), c["interne"]))
    return liste


def nom_unique(nom, pris):
    candidat, n = nom, 2
    while candidat in pris:
        candidat, n = "%s %d" % (nom, n), n + 1
    return candidat


def disques_disponibles():
    """Disques branchés qui ne sont pas encore sur le NAS."""
    utilises = {volume_de(d) for _, d in stockages()}
    libres = []
    for v in volumes():
        info = infos_volume(v)
        if v in utilises or info.get("image"):
            continue
        try:
            u = shutil.disk_usage(v)
        except OSError:
            continue
        machine = any(os.path.exists(os.path.join(v, n)) for n in ("Backups.backupdb", "backup_manifest.plist"))
        libres.append({"nom": os.path.basename(v), "libre": u.free, "total": u.total, "format": info.get("format"),
                       "lecture_seule": bool(info.get("lecture_seule")), "time_machine": machine,
                       "ignore": (info.get("uuid") or v) in config().get("ignores", [])})
    return libres


def etat_disques():
    c, liste = config(), []
    for nom, dossier in stockages():
        interne = dossier == c.get("interne")
        la = present(dossier)
        u = shutil.disk_usage(dossier) if la else None
        liste.append({"nom": nom, "interne": interne, "present": la, "libre": u.free if u else None,
                      "total": u.total if u else None})
    return {"ajoutes": liste, "disponibles": disques_disponibles(), "interne": bool(c.get("interne"))}


def ajouter_disque(nom):
    volume = os.path.join(VOLUMES, nom)
    if nom not in [d["nom"] for d in disques_disponibles()]:
        raise Erreur(404, "Ce disque n'est plus branché, ou il est déjà sur le NAS.")
    os.listdir(volume)  # déclenche si besoin la demande d'autorisation de macOS
    with verrou:
        affiche = nom_unique(nom, [n for n, _ in stockages()] + [INTERNE_NOM])
        modifier_config(autres=config().get("autres", []) + [
            {"nom": affiche, "chemin": volume, "uuid": infos_volume(volume).get("uuid")}])
    return etat_disques()


def ajouter_interne():
    os.makedirs(INTERNE, exist_ok=True)
    modifier_config(interne=INTERNE)
    return etat_disques()


def ignorer_disque(nom):
    volume = os.path.join(VOLUMES, nom)
    if volume in volumes():
        cle = infos_volume(volume).get("uuid") or volume
        modifier_config(ignores=(config().get("ignores", []) + [cle])[-50:])
    return {"ok": True}


def retirer_disque(nom):
    """Enlève un disque du NAS. Ses fichiers ne sont pas touchés."""
    with verrou:
        c, liste = config(), stockages()
        noms = [n for n, _ in liste]
        if nom not in noms:
            raise Erreur(404, "Ce disque n'est pas sur le NAS.")
        if len(liste) == 1:
            raise Erreur(400, "C'est le seul disque du NAS : ajoutes-en un autre avant de le retirer.")
        autres = list(c.get("autres", []))
        rang = noms.index(nom)
        ignores = c.get("ignores", [])
        if rang == 0:
            retire = c.get("racine_uuid") or c["racine"]
            if autres:
                suivant = autres.pop(0)
                modifier_config(racine=suivant["chemin"], racine_nom=suivant["nom"], racine_uuid=suivant.get("uuid"), autres=autres,
                                ignores=ignores + [retire])
            else:
                modifier_config(racine=c["interne"], racine_nom=INTERNE_NOM, racine_uuid=None, interne="", ignores=ignores + [retire])
        elif rang <= len(autres):
            a = autres.pop(rang - 1)
            modifier_config(autres=autres, ignores=ignores + [a.get("uuid") or a["chemin"]])
        else:
            modifier_config(interne="")
    return etat_disques()


def ejecter_disque(nom):
    volume = volume_de(dict(stockages()).get(nom, ""))
    if not volume or not os.path.ismount(volume):
        raise Erreur(400, "Ce disque ne peut pas être éjecté.")
    try:
        r = subprocess.run(["diskutil", "eject", volume], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=60)
    except (OSError, subprocess.SubprocessError):
        raise Erreur(500, "L'éjection n'a pas abouti. Réessaie dans un instant.")
    if not r.returncode:
        veille.ejectes.add(nom)  # débranché volontairement : inutile de prévenir
    else:
        raise Erreur(409, "Le disque est encore utilisé. Ferme les fichiers ouverts depuis ce disque, puis réessaie.")
    return etat_disques()


def base_presente(nom, dossier):
    if not present(dossier):
        raise Erreur(503, "« %s » n'est pas branché sur le NAS." % nom)
    return os.path.realpath(dossier)


def bases():
    """[(préfixe, dossier réel)] des stockages présents. Le préfixe est vide s'il n'y en a qu'un."""
    liste = stockages()
    return [(nom if len(liste) > 1 else "", os.path.realpath(d)) for nom, d in liste if present(d)]


def resoudre_dans(base, reste):
    reel = os.path.realpath(os.path.join(base, reste.strip("/")))
    if reel != base and not reel.startswith(base.rstrip("/") + "/"):
        raise Erreur(403, "Ce chemin est en dehors du dossier partagé.")
    if CORBEILLE in os.path.relpath(reel, base).split(os.sep):
        raise Erreur(403, "Passe par la corbeille pour ces fichiers.")
    return reel


def situer(relatif):
    """Sépare un chemin reçu du navigateur en (préfixe, dossier réel du stockage, reste)."""
    if "\0" in relatif:
        raise Erreur(400, "Chemin invalide.")
    relatif, liste = relatif.strip("/"), stockages()
    if len(liste) == 1:
        return "", base_presente(*liste[0]), relatif
    premier, _, reste = relatif.partition("/")
    if not premier:
        raise Erreur(400, "Ouvre d'abord l'un des disques.")
    for nom, dossier in liste:
        if nom == premier:
            return nom, base_presente(nom, dossier), reste
    raise Erreur(404, "Ce dossier n'existe plus.")


def resoudre(relatif):
    """Transforme un chemin reçu du navigateur en chemin réel, toujours sous un stockage."""
    _, base, reste = situer(relatif)
    return resoudre_dans(base, reste)


def afficher(prefixe, base, chemin):
    """Chemin réel -> chemin montré au navigateur."""
    rel = os.path.relpath(chemin, base)
    return prefixe if rel == "." else os.path.join(prefixe, rel)


def resoudre_element(relatif):
    """Comme resoudre(), mais sans suivre un éventuel lien final, et jamais un stockage entier."""
    prefixe, base, reste = situer(relatif)
    if not reste.strip("/"):
        raise Erreur(400, "Un disque entier ne peut pas être modifié.")
    nom = nom_valide(os.path.basename(reste))
    chemin = os.path.join(resoudre_dans(base, os.path.dirname(reste)), nom)
    if not os.path.lexists(chemin):
        raise Erreur(404, "Ce fichier n'existe plus.")
    return prefixe, base, chemin


def place(base):
    """Octets que l'on peut encore envoyer sur ce stockage."""
    interne = config().get("interne")
    marge = MARGE_INTERNE if interne and base == os.path.realpath(interne) else 200 * 1024 ** 2
    return max(0, shutil.disk_usage(base).free - marge)


def nom_valide(nom):
    nom = nom.strip()
    if not nom or nom.startswith(".") or "/" in nom or "\0" in nom or len(nom.encode()) > 240:
        raise Erreur(400, "Ce nom n'est pas valide.")
    return nom


def nom_libre(dossier, nom):
    base, ext = os.path.splitext(nom)
    candidat, n = nom, 2
    while os.path.lexists(os.path.join(dossier, candidat)):
        candidat = "%s (%d)%s" % (base, n, ext)
        n += 1
    return os.path.join(dossier, candidat)


def genre(nom):
    ext = os.path.splitext(nom)[1].lower()
    for g, liste in (("image", IMAGES), ("video", VIDEOS), ("son", SONS)):
        if ext in liste:
            return g
    return "pdf" if ext == ".pdf" else "fichier"


def fiche(entree, prefixe, base):
    try:
        s = entree.stat()
        dossier = entree.is_dir()
    except OSError:
        return None
    return {"nom": entree.name, "chemin": afficher(prefixe, base, entree.path),
            "genre": "dossier" if dossier else genre(entree.name),
            "taille": None if dossier else s.st_size, "modifie": int(s.st_mtime)}


def lister(relatif):
    if len(stockages()) > 1 and not relatif.strip("/"):
        return {"chemin": "", "stockages": True, "elements": [
            {"nom": n, "chemin": n, "genre": "dossier", "disque": True, "present": present(d), "interne": d == config().get("interne"),
             "taille": None, "modifie": 0} for n, d in stockages()]}
    prefixe, base, reste = situer(relatif)
    chemin = resoudre_dans(base, reste)
    try:
        with os.scandir(chemin) as it:
            elements = [fiche(e, prefixe, base) for e in it if not e.name.startswith(".")]
    except PermissionError as e:
        raise refus(e)
    except NotADirectoryError:
        raise Erreur(400, "Ce n'est pas un dossier.")
    except FileNotFoundError:
        raise Erreur(404, "Ce dossier n'existe plus.")
    return {"chemin": afficher(prefixe, base, chemin),
            "elements": [e for e in elements if e]}


def normaliser(s):
    return "".join(c for c in unicodedata.normalize("NFD", s.lower()) if not unicodedata.combining(c))


def chercher(q):
    mots, fin = normaliser(q).split(), time.time() + 8
    trouves, pile, complet = [], [(p, b, b) for p, b in reversed(bases())], True
    while pile and mots:
        if time.time() > fin or len(trouves) >= 300:
            complet = False
            break
        try:
            prefixe, base, dossier = pile.pop()
            with os.scandir(dossier) as it:
                for e in it:
                    if e.name.startswith("."):
                        continue
                    if e.is_dir(follow_symlinks=False):
                        pile.append((prefixe, base, e.path))
                    if all(m in normaliser(e.name) for m in mots):
                        f = fiche(e, prefixe, base)
                        if f:
                            trouves.append(f)
        except OSError:
            continue
    return {"elements": trouves, "complet": complet}


def corbeille_dossier(base, creer=False):
    """Chaque stockage a sa corbeille : jeter un fichier ne le copie jamais d'un disque à l'autre."""
    d = os.path.join(base, CORBEILLE)
    if os.path.islink(d):
        raise Erreur(500, "La corbeille est inutilisable.")
    if creer:
        os.makedirs(d, exist_ok=True)
    return d


def jeter(relatif):
    _, base, chemin = resoudre_element(relatif)
    ident = "%d-%s" % (time.time(), secrets.token_hex(4))
    case = os.path.join(corbeille_dossier(base, creer=True), ident)
    os.makedirs(os.path.join(case, "contenu"))
    with open(os.path.join(case, "origine.json"), "w", encoding="utf-8") as f:
        json.dump({"chemin": os.path.relpath(chemin, base), "date": int(time.time())}, f)
    try:
        os.rename(chemin, os.path.join(case, "contenu", os.path.basename(chemin)))
    except OSError:
        shutil.rmtree(case, ignore_errors=True)
        raise
    return {"id": ident}


def case_corbeille(ident):
    if not re.match(r"^\d+-[0-9a-f]{8}$", ident or ""):
        raise Erreur(400, "Élément inconnu.")
    for prefixe, base in bases():
        case = os.path.join(corbeille_dossier(base), ident)
        if not os.path.isdir(case):
            continue
        try:
            with open(os.path.join(case, "origine.json"), encoding="utf-8") as f:
                origine = json.load(f)
            return prefixe, base, case, origine, os.listdir(os.path.join(case, "contenu"))[0]
        except (OSError, ValueError, IndexError):
            break
    raise Erreur(404, "Cet élément n'est plus dans la corbeille.")


def lister_corbeille():
    resultat = []
    idents = [i for _, base in bases() if os.path.isdir(corbeille_dossier(base)) for i in os.listdir(corbeille_dossier(base))]
    for ident in sorted(idents, reverse=True):
        try:
            prefixe, _, case, origine, nom = case_corbeille(ident)
        except Erreur:
            continue
        resultat.append({"id": ident, "nom": nom, "chemin": os.path.join(prefixe, origine["chemin"]), "date": origine["date"],
                         "genre": "dossier" if os.path.isdir(os.path.join(case, "contenu", nom))
                         else genre(nom)})
    return {"elements": resultat}


def restaurer(ident):
    prefixe, base, case, origine, nom = case_corbeille(ident)
    try:
        cible = resoudre_dans(base, os.path.dirname(origine["chemin"]))
        if not os.path.isdir(cible):
            cible = base
    except Erreur:
        cible = base
    with verrou:
        arrivee = nom_libre(cible, nom)
        os.rename(os.path.join(case, "contenu", nom), arrivee)
    shutil.rmtree(case, ignore_errors=True)
    return {"chemin": afficher(prefixe, base, arrivee)}


atelier = threading.Semaphore(2)


def vignette(chemin, taille):
    """Fabrique un aperçu JPEG/PNG avec les outils fournis par macOS (sips lit aussi les RAW)."""
    g = genre(chemin)
    if g not in ("image", "video", "pdf"):
        raise Erreur(404, "Pas d'aperçu pour ce type de fichier.")
    s = os.stat(chemin)
    cle = hashlib.sha256(("%s|%d|%d|%d" % (chemin, s.st_mtime_ns, s.st_size, taille)).encode()).hexdigest()
    ext = ".jpg" if g == "image" else ".png"
    sortie = os.path.join(CACHE, cle + ext)
    if not os.path.exists(sortie):
        os.makedirs(CACHE, mode=0o700, exist_ok=True)
        with atelier, tempfile.TemporaryDirectory(dir=CACHE) as tmp:
            if g == "image":
                produit = os.path.join(tmp, "v.jpg")
                commande("sips", "-s", "format", "jpeg", "-s", "formatOptions", "75", "-Z", str(taille),
                         chemin, "--out", produit, delai=60)
            else:
                commande("qlmanage", "-t", "-s", str(taille), "-o", tmp, chemin, delai=60)
                produits = [n for n in os.listdir(tmp) if n.endswith(".png")]
                produit = os.path.join(tmp, produits[0]) if produits else ""
            if not produit or not os.path.exists(produit):
                raise Erreur(404, "Aperçu impossible.")
            os.replace(produit, sortie)
    return sortie


def nettoyer_cache(maximum=2 * 1024 ** 3):
    try:
        fichiers = [(e.stat().st_mtime, e.stat().st_size, e.path) for e in os.scandir(CACHE) if e.is_file()]
    except OSError:
        return
    total = sum(f[1] for f in fichiers)
    for _, taille, chemin in sorted(fichiers):
        if total <= maximum:
            break
        try:
            os.remove(chemin)
            total -= taille
        except OSError:
            pass


# ---------------------------------------------------------------- mise à jour

OBLIGATOIRES = {"serveur.py", "installer.sh", "web/index.html", "web/app.js", "web/style.css"}
CHEMIN_MAJ = re.compile(r"^(serveur\.py|installer\.sh|LISEZMOI\.txt|web/[A-Za-z0-9_-][A-Za-z0-9._-]*)$")
PRECEDENT = os.path.join(ICI, "precedent")
TAILLE_MAJ = 20 * 1024 ** 2
QUALITE = os.environ.get("MON_NAS_QUALITE") or "/usr/bin/networkQuality"
test_internet = threading.Lock()
TAILLE_TEST = 256 * 1024 ** 2
envois = set()
reserves = {}  # envois en cours : disque et octets encore attendus
jetons_maj = {}


def lire_paquet(corps, est_json):
    """Renvoie {chemin: octets} depuis le .zip, ou depuis le dossier déjà décompressé par le navigateur."""
    bruts = {}
    try:
        if est_json:
            for nom, contenu in json.loads(corps)["fichiers"].items():
                bruts[nom] = base64.b64decode(contenu)
        else:
            with zipfile.ZipFile(io.BytesIO(corps)) as z:
                infos = [i for i in z.infolist() if not i.is_dir()]
                if len(infos) > 200 or sum(i.file_size for i in infos) > TAILLE_MAJ:
                    raise ValueError
                bruts = {i.filename: z.read(i) for i in infos}
    except (ValueError, KeyError, AttributeError, TypeError, RuntimeError, zipfile.BadZipFile):
        raise Erreur(400, "Ce fichier n'est pas une mise à jour de Mon NAS.")
    fichiers = {}
    for nom, contenu in bruts.items():
        court = nom.split("/", 1)[1] if nom.startswith("mon-nas") and "/" in nom else nom
        if CHEMIN_MAJ.match(court):
            fichiers[court] = contenu
    if not OBLIGATOIRES <= set(fichiers) or b"MonNAS" not in fichiers["serveur.py"]:
        if any(n.endswith("MonNAS.swift") for n in bruts):
            raise Erreur(400, "C'est l'app de ton Mac (mon-nas-mac). Ici, il faut le fichier mon-nas.zip.")
        raise Erreur(400, "Ce fichier n'est pas une mise à jour de Mon NAS.")
    return fichiers


def essayer_version(dossier):
    """Démarre la nouvelle version à part, sur un autre port, avant de toucher à l'actuelle."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    p = subprocess.Popen([sys.executable, os.path.join(dossier, "serveur.py"), "--essai", str(port)],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         env=dict(os.environ, MON_NAS_DONNEES=DONNEES, PYTHONDONTWRITEBYTECODE="1"))
    try:
        for _ in range(120):  # un vieux Mac chargé peut mettre du temps à démarrer Python
            time.sleep(.25)
            if p.poll() is not None:
                return False
            try:
                with urllib.request.urlopen("http://127.0.0.1:%d/" % port, timeout=2) as rep:
                    page = rep.status == 200
                urllib.request.urlopen("http://127.0.0.1:%d/api/etat" % port, timeout=2)
            except urllib.error.HTTPError as e:
                return page and e.code == 401
            except OSError:
                continue
        return False
    finally:
        p.kill()
        p.wait()


def copier_version(source, cible):
    for nom in ("serveur.py", "installer.sh", "LISEZMOI.txt"):
        if os.path.isfile(os.path.join(source, nom)):
            shutil.copyfile(os.path.join(source, nom), os.path.join(cible, nom + ".nouveau"))
            os.replace(os.path.join(cible, nom + ".nouveau"), os.path.join(cible, nom))
    web, neuf, vieux = (os.path.join(cible, n) for n in ("web", "web.nouveau", "web.ancien"))
    for d in (neuf, vieux):
        shutil.rmtree(d, ignore_errors=True)
    shutil.copytree(os.path.join(source, "web"), neuf)
    if os.path.isdir(web):
        os.rename(web, vieux)
    os.rename(neuf, web)
    shutil.rmtree(vieux, ignore_errors=True)


def version_de(dossier):
    try:
        with open(os.path.join(dossier, "serveur.py"), encoding="utf-8") as f:
            m = re.search(r'^VERSION = "([\w.]+)"', f.read(), re.M)
        return m.group(1) if m else "plus ancienne"
    except OSError:
        return None


def redemarrer():
    """launchd relance le serveur dès qu'il s'arrête."""
    def fin():
        time.sleep(1)
        os._exit(0)
    threading.Thread(target=fin, daemon=True).start()


def installer_version(source):
    with verrou:
        if envois:
            raise Erreur(409, "Un envoi de fichiers est en cours. Attends qu'il se termine, puis réessaie.")
        if not essayer_version(source):
            raise Erreur(422, "Cette version ne démarre pas sur ce Mac. Rien n'a été changé.")
        neuve = version_de(source)
        with tempfile.TemporaryDirectory(dir=ICI, prefix=".garde-") as garde:
            copier_version(ICI, garde)
            copier_version(source, ICI)
            shutil.rmtree(PRECEDENT, ignore_errors=True)
            shutil.copytree(garde, PRECEDENT)
        redemarrer()
    print("%s Version %s installée" % (time.strftime("%Y-%m-%d %H:%M"), neuve), flush=True)
    return {"version": neuve}


def telecharger(chemin, maximum):
    """Lit un fichier du dépôt avec curl, qui utilise les certificats de macOS. Aucune redirection suivie."""
    for essai in range(2):
        try:
            p = subprocess.run(["curl", "-q", "-fsS", "--proto", "=https", "--tlsv1.2", "--connect-timeout", "8",
                                "--max-time", "60", "--max-filesize", str(maximum), DEPOT + chemin],
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=70)
        except (OSError, subprocess.SubprocessError) as e:
            print("Téléchargement de %s : %s" % (chemin, type(e).__name__), flush=True)
            return None
        if p.returncode == 0 and len(p.stdout) <= maximum:
            return p.stdout
        print("Téléchargement de %s : %s" % (chemin, p.stderr.decode("utf-8", "replace").strip()[:300]), flush=True)
        time.sleep(1)
    return None


def numero(version):
    return tuple(int(n) for n in version.split("."))


def code_controle(corps):
    """Empreinte courte du paquet (100 bits). Elle est transmise hors de GitHub, dans la conversation."""
    return base64.b32encode(hashlib.sha256(corps).digest()).decode()[:20]


class Nouveautes:
    """Cherche une fois par jour une version plus récente. N'installe jamais rien de lui-même."""

    def __init__(self):
        self.annonce = None
        self.dernier = 0
        threading.Thread(target=self.boucle, daemon=True).start()

    def boucle(self):
        time.sleep(30)
        while True:
            self.chercher()
            time.sleep(86400)

    def chercher(self):
        """Renvoie False si le dépôt est injoignable ou son annonce illisible."""
        self.dernier = time.time()
        try:
            a = json.loads(telecharger("version.json", 20000) or b"")
            version, notes = a["version"], a.get("notes", [])
            if not re.match(r"^\d{1,4}(\.\d{1,4}){1,3}$", version) or not isinstance(notes, list):
                return False
        except (ValueError, KeyError, TypeError):
            return False
        plus_recente = numero(version) > numero(VERSION)
        self.annonce = {"version": version, "notes": [str(n)[:200] for n in notes[:12]]} if plus_recente else None
        return True


def verifier_code(corps, code, version):
    """Le code, donné hors de GitHub, désigne un seul paquet. Peu importe donc par où ce paquet est arrivé."""
    if not re.match(r"^\d{1,4}(\.\d{1,4}){1,3}$", version):
        raise Erreur(400, "Ce numéro de version n'est pas valable.")
    if numero(version) <= numero(VERSION):
        raise Erreur(409, "La version %s est déjà installée." % VERSION)
    if corps is None:
        return
    saisi = re.sub(r"[^A-Z2-7]", "", str(code).upper())
    if not hmac.compare_digest(saisi.encode(), code_controle(corps).encode()):
        print("%s Code de contrôle refusé pour la version %s" % (time.strftime("%Y-%m-%d %H:%M"), version), flush=True)
        raise Erreur(403, "Le code ne correspond pas à cette version. Rien n'a été installé. "
                          "Si tu l'as bien copié, n'insiste pas et demande à Claude de vérifier le dépôt.")


def installer_annonce(version, code):
    verifier_code(None, code, version)
    corps = telecharger("versions/mon-nas-%s.zip" % version, TAILLE_MAJ)
    if corps is None:
        raise Erreur(502, "Le NAS n'arrive pas à joindre GitHub.")
    verifier_code(corps, code, version)
    return mettre_a_jour(corps, False, version)


def mettre_a_jour(corps, est_json, attendue=None):
    fichiers = lire_paquet(corps, est_json)
    if attendue and ('VERSION = "%s"' % attendue).encode() not in fichiers["serveur.py"]:
        raise Erreur(422, "Ce paquet ne contient pas la version annoncée. Rien n'a été changé.")
    with tempfile.TemporaryDirectory(prefix="mon-nas-") as tmp:
        os.mkdir(os.path.join(tmp, "web"))
        for nom, contenu in fichiers.items():
            with open(os.path.join(tmp, nom), "wb") as f:
                f.write(contenu)
        return installer_version(tmp)


def revenir():
    if not os.path.isfile(os.path.join(PRECEDENT, "serveur.py")):
        raise Erreur(404, "Il n'y a pas de version précédente.")
    with tempfile.TemporaryDirectory(prefix="mon-nas-") as tmp:
        copie = os.path.join(tmp, "v")
        shutil.copytree(PRECEDENT, copie)
        return installer_version(copie)


# ---------------------------------------------------------------- notifications push
# Web Push avec la bibliothèque standard : VAPID (RFC 8292, ES256) et chiffrement du contenu (RFC 8291, 8188).
# Le service d'Apple, Google ou Mozilla transporte le message sans pouvoir le lire.

P = 2 ** 256 - 2 ** 224 + 2 ** 192 + 2 ** 96 - 1
N = 0xFFFFFFFF00000000FFFFFFFFFFFFFFFFBCE6FAADA7179E84F3B9CAC2FC632551
B = 0x5AC635D8AA3A93E7B3EBBD55769886BC651D06B0CC53B0F63BCE3C3E27D2604B
G = (0x6B17D1F2E12C4247F8BCE6E563A440F277037D812DEB33A0F4A13945D898C296,
     0x4FE342E2FE1A7F9B8EE7EB4A7C0F9E162BCE33576B315ECECBB6406837BF51F5)


def p256_doubler(a):
    x, y, z = a
    if not y or not z:
        return 0, 1, 0
    d, g = z * z % P, y * y % P
    b = x * g % P
    m = 3 * (x - d) * (x + d) % P
    x2 = (m * m - 8 * b) % P
    return x2, (m * (4 * b - x2) - 8 * g * g) % P, 2 * y * z % P


def p256_ajouter(a, b):
    if not a[2]:
        return b
    if not b[2]:
        return a
    z1, z2 = a[2] * a[2] % P, b[2] * b[2] % P
    u1, u2 = a[0] * z2 % P, b[0] * z1 % P
    s1, s2 = a[1] * z2 * b[2] % P, b[1] * z1 * a[2] % P
    if u1 == u2:
        return p256_doubler(a) if s1 == s2 else (0, 1, 0)
    h, t = u2 - u1, s2 - s1
    h2 = h * h % P
    h3, v = h * h2 % P, u1 * h2 % P
    x = (t * t - h3 - 2 * v) % P
    return x, (t * (v - x) - s1 * h3) % P, h * a[2] * b[2] % P


def p256_multiplier(k, point):
    q, a = (0, 1, 0), (point[0], point[1], 1)
    for bit in bin(k)[2:]:
        q = p256_doubler(q)
        if bit == "1":
            q = p256_ajouter(q, a)
    i = pow(q[2], P - 2, P)
    return q[0] * i * i % P, q[1] * i * i * i % P


def p256_octets(point):
    return b"\x04" + point[0].to_bytes(32, "big") + point[1].to_bytes(32, "big")


def p256_lire(octets):
    """Refuse tout ce qui n'est pas un vrai point de la courbe."""
    x, y = int.from_bytes(octets[1:33], "big"), int.from_bytes(octets[33:], "big")
    if len(octets) != 65 or octets[0] != 4 or x >= P or y >= P or (y * y - x * x * x + 3 * x - B) % P:
        raise ValueError("clé invalide")
    return x, y


def cle_aleatoire():
    return secrets.randbelow(N - 1) + 1


def ecdsa_signer(message, prive):
    e = int.from_bytes(hashlib.sha256(message).digest(), "big")
    while True:
        k = cle_aleatoire()
        x = p256_multiplier(k, G)[0] % N
        y = pow(k, N - 2, N) * (e + x * prive) % N
        if x and y:
            return x.to_bytes(32, "big") + y.to_bytes(32, "big")


def _boite_aes():
    p, q, boite = 1, 1, [0] * 256
    while True:
        p = p ^ (p << 1) & 255 ^ (27 if p & 128 else 0)
        for n in (1, 2, 4):
            q ^= q << n & 255
        if q & 128:
            q ^= 9
        boite[p] = q ^ (q << 1 | q >> 7) & 255 ^ (q << 2 | q >> 6) & 255 ^ (q << 3 | q >> 5) & 255 \
            ^ (q << 4 | q >> 4) & 255 ^ 99
        if p == 1:
            boite[0] = 99
            return boite


BOITE = _boite_aes()


def aes128_bloc(cle):
    """Prépare une clé AES-128 et renvoie la fonction qui chiffre un bloc."""
    mots, rcon = [list(cle[i:i + 4]) for i in range(0, 16, 4)], 1
    for i in range(4, 44):
        t = list(mots[-1])
        if i % 4 == 0:
            t = [BOITE[v] for v in t[1:] + t[:1]]
            t[0] ^= rcon
            rcon = rcon << 1 ^ (283 if rcon & 128 else 0)
        mots.append([a ^ b for a, b in zip(mots[i - 4], t)])
    tours = [sum(mots[i:i + 4], []) for i in range(0, 44, 4)]

    def double(v):
        return v << 1 ^ (283 if v & 128 else 0)

    def chiffrer(bloc):
        e = [a ^ b for a, b in zip(bloc, tours[0])]
        for tour in range(1, 11):
            e = [BOITE[e[(i + 4 * (i % 4)) % 16]] for i in range(16)]
            if tour < 10:
                m = []
                for c in range(0, 16, 4):
                    a = e[c:c + 4]
                    tout = a[0] ^ a[1] ^ a[2] ^ a[3]
                    m += [a[i] ^ tout ^ double(a[i] ^ a[(i + 1) % 4]) for i in range(4)]
                e = m
            e = [a ^ b for a, b in zip(e, tours[tour])]
        return bytes(e)
    return chiffrer


def aes128_gcm(cle, nonce, clair):
    bloc = aes128_bloc(cle)
    h = int.from_bytes(bloc(bytes(16)), "big")

    def flux(n):
        return bloc(nonce + n.to_bytes(4, "big"))

    chiffre = b"".join(bytes(a ^ b for a, b in zip(clair[i:i + 16], flux(2 + i // 16)))
                       for i in range(0, len(clair), 16))
    y = 0
    for i in list(range(0, len(chiffre), 16)) + [None]:
        b = (len(chiffre) * 8).to_bytes(16, "big") if i is None else chiffre[i:i + 16].ljust(16, b"\0")
        x, v, z = y ^ int.from_bytes(b, "big"), h, 0
        for n in range(127, -1, -1):
            if x >> n & 1:
                z ^= v
            v = v >> 1 ^ (0xE1 << 120 if v & 1 else 0)
        y = z
    return chiffre + bytes(a ^ b for a, b in zip(y.to_bytes(16, "big"), flux(1)))


def b64u(octets):
    return base64.urlsafe_b64encode(octets).decode().rstrip("=")


def de_b64u(texte_):
    return base64.urlsafe_b64decode(texte_ + "=" * (-len(texte_) % 4))


def chiffrer_push(clair, p256dh, auth, prive=None, sel=None):
    public = p256_lire(p256dh)
    prive, sel = prive or cle_aleatoire(), sel or os.urandom(16)
    ephemere = p256_octets(p256_multiplier(prive, G))

    def h(cle, donnees):
        return hmac.new(cle, donnees, hashlib.sha256).digest()

    partage = p256_multiplier(prive, public)[0].to_bytes(32, "big")
    ikm = h(h(auth, partage), b"WebPush: info\0" + p256dh + ephemere + b"\1")
    prk = h(sel, ikm)
    cle = h(prk, b"Content-Encoding: aes128gcm\0\1")[:16]
    nonce = h(prk, b"Content-Encoding: nonce\0\1")[:12]
    return sel + (4096).to_bytes(4, "big") + b"\x41" + ephemere + aes128_gcm(cle, nonce, clair + b"\2")


SERVICES_PUSH = re.compile(r"^https://([a-z0-9-]+\.)*(push\.apple\.com|fcm\.googleapis\.com|"
                           r"push\.services\.mozilla\.com|notify\.windows\.com)/[\x21-\x7e]+$")
GENRES = ("alertes", "securite", "nouveautes")


class Push:
    def __init__(self):
        self.verrou = threading.Lock()
        self.cle = lire_json("push-cle.json", {}).get("prive")
        if not self.cle:
            self.cle = "%064x" % cle_aleatoire()
            ecrire_json("push-cle.json", {"prive": self.cle})
        self.publique = b64u(p256_octets(p256_multiplier(int(self.cle, 16), G)))
        self.abonnes = lire_json("push-abonnes.json", [])

    def garder(self):
        ecrire_json("push-abonnes.json", self.abonnes)

    def abonner(self, abonnement, genres, session):
        try:
            url, cles = abonnement["endpoint"], abonnement["keys"]
            p256dh, auth = de_b64u(cles["p256dh"]), de_b64u(cles["auth"])
            p256_lire(p256dh)
            if len(auth) != 16 or len(url) > 1000 or not SERVICES_PUSH.match(url):
                raise ValueError
        except (KeyError, TypeError, ValueError, IndexError):
            raise Erreur(400, "Cet appareil n'a pas fourni d'abonnement valable.")
        genres = [g for g in GENRES if g in genres]
        with self.verrou:
            autres = [a for a in self.abonnes if a["url"] != url]
            self.abonnes = (autres + [{"url": url, "p256dh": cles["p256dh"], "auth": cles["auth"],
                                       "genres": genres, "session": session}])[-20:]
            self.garder()

    def retirer(self, test):
        with self.verrou:
            restants = [a for a in self.abonnes if not test(a)]
            if len(restants) != len(self.abonnes):
                self.abonnes = restants
                self.garder()

    def trouver(self, url):
        return next((a for a in self.abonnes if a["url"] == url), None)

    def poster(self, abonne, titre, corps, cle, urgent=False):
        """Code HTTP du service push, 0 s'il est injoignable. Un abonnement périmé est retiré."""
        u = urlsplit(abonne["url"])
        jeton = ".".join(b64u(json.dumps(p, separators=(",", ":")).encode()) for p in (
            {"typ": "JWT", "alg": "ES256"},
            {"aud": "https://" + u.netloc, "exp": int(time.time()) + 6 * 3600,
             "sub": "https://github.com/paulnomadcrea-collab/mon-nas"}))
        jeton += "." + b64u(ecdsa_signer(jeton.encode(), int(self.cle, 16)))
        clair = json.dumps({"titre": titre, "texte": corps[:400], "cle": cle}, ensure_ascii=False).encode()
        paquet = chiffrer_push(clair, de_b64u(abonne["p256dh"]), de_b64u(abonne["auth"]))
        with tempfile.TemporaryDirectory(prefix="mon-nas-push-") as tmp:  # dossier lisible par ce compte seulement
            with open(os.path.join(tmp, "corps"), "wb") as f:
                f.write(paquet)
            with open(os.path.join(tmp, "entetes"), "w", encoding="ascii") as f:
                f.write("Authorization: vapid t=%s, k=%s\nContent-Type: application/octet-stream\n"
                        "Content-Encoding: aes128gcm\nTTL: 86400\nUrgency: %s\nExpect:\n"
                        % (jeton, self.publique, "high" if urgent else "normal"))
            sortie = commande("curl", "-q", "-sS", "--proto", "=https", "--tlsv1.2", "--globoff", "--max-time", "20",
                              "-H", "@" + os.path.join(tmp, "entetes"), "--data-binary", "@" + os.path.join(tmp, "corps"),
                              "-o", "/dev/null", "-w", "%{http_code}", "--url", abonne["url"], delai=25)
        code = int(sortie) if sortie.strip().isdigit() else 0
        if code in (404, 410):
            self.retirer(lambda a: a["url"] == abonne["url"])
        elif not 200 <= code < 300:
            print("%s Notification non remise (%s, code %d)" % (time.strftime("%Y-%m-%d %H:%M"), u.netloc, code), flush=True)
        return code


class Veille:
    """Surveille le NAS toutes les minutes, même quand personne ne le regarde, et prévient les abonnés."""

    def __init__(self, pas=60, attente=180):
        self.pas, self.attente = pas, attente
        self.connus = set(lire_json("push-etat.json", []))  # problèmes déjà annoncés
        self.douteux = {}
        self.ejectes = set()
        self.fins = {}
        self.file = []
        self.smart = (0, [])
        self.reveil = threading.Event()
        threading.Thread(target=self.boucle, daemon=True).start()

    def annoncer(self, genre, titre, corps, cle, urgent=False, sauf=None):
        for a in list(push.abonnes):
            if genre in a["genres"] and a["session"] != sauf:
                self.file.append((time.time(), a["url"], titre, corps, cle, urgent))
        self.file = self.file[-60:]
        self.reveil.set()

    def vider(self):
        """Envoie la file. Sans Internet, chaque message est retenté pendant 24 heures."""
        attente, self.file = self.file, []
        for m in attente:
            abonne = push.trouver(m[1])
            if not abonne or time.time() - m[0] > 86400:
                continue
            code = push.poster(abonne, *m[2:])
            if code == 0 or code == 429 or code >= 500:
                self.file.append(m)

    def constater(self):
        """{clé: (genre, titre, texte, urgent, message de fin)}"""
        l = connexion.problemes() if connexion else {}
        for nom, dossier in stockages():
            if present(dossier):
                self.ejectes.discard(nom)
                u = shutil.disk_usage(dossier)
                # seuil de retour plus bas que le seuil d'alerte, pour ne pas prévenir en boucle
                if (u.total - u.free) / u.total > (.90 if "plein:" + nom in self.connus else .92):
                    l["plein:" + nom] = ("alertes", "Disque presque plein", "« %s » n'a plus que %d Go libres."
                                         % (nom, u.free // 10 ** 9), False, None)
            elif nom not in self.ejectes:
                l["absent:" + nom] = ("alertes", "Disque débranché", "« %s » n'est plus accessible. Vérifie son câble et "
                                      "son alimentation." % nom, True, "« %s » est de nouveau accessible." % nom)
        b = lire_batterie(texte("pmset", "-g", "batt"))
        if b and not b["secteur"]:
            l["secteur"] = ("alertes", "Le NAS n'est plus sur secteur", "Le MacBook tourne sur sa batterie, à %d %%."
                            % b["niveau"], True, "Le MacBook est de nouveau branché.")
            if b["niveau"] <= 20:
                l["batterie-faible"] = ("alertes", "Le NAS va bientôt s'éteindre", "Batterie à %d %%. Rebranche le MacBook."
                                        % b["niveau"], True, None)
        if time.time() - self.smart[0] > 3600:
            self.smart = (time.time(), [os.path.basename(v) for v in volumes() if infos_volume(v).get("smart") == "Failing"])
        for nom in self.smart[1]:
            l["smart:" + nom] = ("alertes", "Un disque annonce une panne", "Copie les fichiers de « %s » ailleurs dès "
                                 "maintenant." % nom, True, None)
        for d in disques_disponibles():
            if not d["ignore"] and not d["time_machine"]:
                l["nouveau:" + d["nom"]] = ("nouveautes", "Nouveau disque branché", "Ouvre Mon NAS pour ajouter « %s »."
                                            % d["nom"], False, None)
        if nouveautes.annonce:
            v = nouveautes.annonce["version"]
            l["maj:" + v] = ("nouveautes", "Mise à jour disponible", "La version %s de Mon NAS est prête." % v, False, None)
        return l

    def comparer(self, l):
        """Annonce ce qui dure depuis deux relevés, et la fin des problèmes importants."""
        avant = set(self.connus)
        for cle, (genre, titre, corps, urgent, fin) in l.items():
            if cle in self.connus:
                self.douteux.pop("fin:" + cle, None)
                continue
            self.douteux[cle] = self.douteux.get(cle, 0) + 1
            if self.douteux[cle] >= 2:
                self.connus.add(cle)
                self.fins[cle] = fin
                self.annoncer(genre, titre, corps, cle, urgent)
        for cle in [c for c in self.douteux if not c.startswith("fin:") and c not in l]:
            del self.douteux[cle]
        for cle in [c for c in self.connus if c not in l]:
            self.douteux["fin:" + cle] = self.douteux.get("fin:" + cle, 0) + 1
            if self.douteux["fin:" + cle] >= 2:
                self.connus.discard(cle)
                del self.douteux["fin:" + cle]
                nom = cle.partition(":")[2]
                fin = self.fins.pop(cle, None) or ("« %s » est de nouveau accessible." % nom if cle.startswith("absent:")
                                                   and nom in dict(stockages()) else None)
                if fin and nom not in self.ejectes:
                    self.annoncer("alertes", "C'est réglé", fin, cle)
        if self.connus != avant:
            ecrire_json("push-etat.json", sorted(self.connus))

    def boucle(self):
        time.sleep(self.attente)  # au démarrage du Mac, les disques mettent un moment à apparaître
        while True:
            try:
                self.comparer(self.constater())
            except Exception as e:  # la surveillance ne doit jamais s'arrêter
                print("Surveillance impossible :", e, file=sys.stderr, flush=True)
            fin = time.time() + self.pas
            while True:
                self.reveil.clear()
                try:
                    self.vider()
                except Exception as e:
                    print("Envoi impossible :", e, file=sys.stderr, flush=True)
                if not self.reveil.wait(max(0, fin - time.time())):
                    break


# ---------------------------------------------------------------- connexion du NAS

AIRPORT = os.environ.get("MON_NAS_AIRPORT") or "/System/Library/PrivateFrameworks/Apple80211.framework/Versions/Current/Resources/airport"
SONDES = [s.rsplit(":", 1) for s in (os.environ.get("MON_NAS_SONDES") or "captive.apple.com:443 one.one.one.one:443").split()]
TEMOIN = re.compile(r"^https://hc-ping\.com/[0-9a-fA-F]{8}(-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}$")


def heure(t):
    meme_jour = time.strftime("%Y%j", time.localtime(t)) == time.strftime("%Y%j")
    return time.strftime("%H:%M" if meme_jour else "%d/%m à %H:%M", time.localtime(t))


def duree_lisible(s):
    minutes = max(1, round(s / 60))
    if minutes < 60:
        return "%d min" % minutes
    if minutes < 2880:
        return "%d h %02d" % divmod(minutes, 60)
    return "%d jours" % round(minutes / 1440)


class GardienWifi:
    """Garde le Wi-Fi actif, et le relance s'il se fige alors que le Mac est éveillé (capot fermé, écran éteint)."""

    def __init__(self, pas=10):
        self.pas = pas
        self.carte = self.box = self.debut = None
        self.rates = self.relances = 0
        self.prochaine = 0
        self.a_repondu = False
        threading.Thread(target=self.boucle, daemon=True).start()

    def joint(self):
        if self.box and subprocess.run(["ping", "-c", "1", "-t", "2", self.box], stdout=subprocess.DEVNULL,
                                       stderr=subprocess.DEVNULL, timeout=8).returncode == 0:
            return True
        return connexion.internet()  # certaines box ignorent le ping

    def tour(self):
        route = texte("route", "-n", "get", "default")
        carte, box = (re.search(n + r": (\S+)", route) for n in ("interface", "gateway"))
        if carte:
            port = lire_ports(texte("networksetup", "-listallhardwareports")).get(carte.group(1), "")
            if "Wi-Fi" not in port and "AirPort" not in port:
                self.carte = self.debut = None  # Ethernet : rien à surveiller ici
                return
            self.carte = carte.group(1)
            self.box = box.group(1) if box else self.box
        if not self.carte:
            return
        if self.joint():
            if self.debut and self.relances:
                connexion.debut_panne = None  # même coupure : une seule ligne dans l'historique
                connexion.noter(self.debut, time.time(), "wifi")
            self.debut, self.rates, self.relances, self.prochaine, self.a_repondu = None, 0, 0, 0, True
            return
        self.debut = self.debut or time.time()
        self.rates += 1
        if self.rates >= 3 and self.a_repondu and time.time() >= self.prochaine:
            self.relancer()

    def relancer(self):
        if not re.search(r": On\b", texte("networksetup", "-getairportpower", self.carte)):
            return  # éteint exprès
        self.prochaine = time.time() + self.pas * min(180, 12 * 2 ** self.relances)
        self.relances += 1
        self.rates = 0
        print("%s Le Wi-Fi ne répond plus alors que le Mac est éveillé. Je le relance." % time.strftime("%Y-%m-%d %H:%M"), flush=True)
        ecrire_json("wifi.json", self.carte)
        try:
            texte("networksetup", "-setairportpower", self.carte, "off")
            time.sleep(self.pas * .3)
        finally:
            self.rallumer(self.carte)

    def rallumer(self, carte):
        for _ in range(5):
            sortie = texte("networksetup", "-setairportpower", carte, "on").strip()
            if re.search(r": On\b", texte("networksetup", "-getairportpower", carte)):
                ecrire_json("wifi.json", None)
                return
            time.sleep(self.pas * .2)
        print("Le Wi-Fi ne se rallume pas : %s" % sortie[:200], flush=True)

    def boucle(self):
        interrompu = lire_json("wifi.json", None)  # le programme s'est arrêté pendant une relance
        if interrompu:
            self.rallumer(str(interrompu))
        while True:
            try:
                self.tour()
            except Exception as e:
                print("Wi-Fi :", type(e).__name__, e, file=sys.stderr, flush=True)
            time.sleep(self.pas)


class Connexion:
    """Relève l'état du réseau chaque minute, retient les coupures et signale au témoin extérieur que tout va bien."""

    def __init__(self, pas=60):
        self.pas = pas
        self.etat = {}
        self.coupures = lire_json("coupures.json", [])
        self.pouls = lire_json("pouls.json", 0)
        self.rates = {"internet": 0, "tailscale": 0}
        self.debut_panne = None
        self.relance = 0
        self.temoin_envoi = 0
        self.temoin_ok = None
        self.temoin_message = None
        threading.Thread(target=self.boucle, daemon=True).start()

    def noter(self, debut, fin, cause):
        self.coupures = ([{"debut": int(debut), "fin": int(fin), "cause": cause}] + self.coupures)[:20]
        ecrire_json("coupures.json", self.coupures)

    def battre(self):
        """Un trou dans les relevés trahit une veille, un arrêt ou une coupure de courant."""
        maintenant, avant = time.time(), self.pouls
        self.pouls = maintenant
        ecrire_json("pouls.json", int(maintenant))
        if not avant or maintenant - avant < self.pas * 5:
            return
        m = re.search(r"sec = (\d+)", texte("sysctl", "-n", "kern.boottime"))
        redemarre = bool(m) and int(m.group(1)) > avant
        self.debut_panne = None
        self.noter(avant, maintenant, "arret" if redemarre else "veille")
        veille.annoncer("alertes", "Le NAS est de nouveau en ligne", "%s de %s à %s (%s)." % (
            "Il était éteint" if redemarre else "Il était en veille ou arrêté", heure(avant), heure(maintenant),
            duree_lisible(maintenant - avant)), "retour")

    def internet(self):
        for hote, port in SONDES:
            try:
                socket.create_connection((hote, int(port)), 5).close()
                return True
            except OSError:
                continue
        return False

    def tailscale(self):
        if not os.path.exists(TAILSCALE):
            return None
        _, sortie = tailscale("status", "--json", delai=15)
        try:
            v = json.loads(sortie[sortie.index("{"):])
            moi, etat = v.get("Self") or {}, v.get("BackendState")
        except (ValueError, AttributeError):
            return {"ok": False, "raison": "Tailscale est fermé sur le MacBook."}
        raison = {"NeedsLogin": "Tailscale est déconnecté de ton compte.", "Stopped": "Tailscale est désactivé sur le "
                  "MacBook.", "NeedsMachineAuth": "Ce MacBook attend d'être approuvé dans Tailscale."}.get(etat)
        if not raison and (etat not in (None, "Running") or moi.get("Online") is False):
            raison = "Tailscale n'arrive pas à se connecter."
        suffixe = str(v.get("MagicDNSSuffix") or "").strip(".").lower()
        appareils = [self.appareil(a) for a in (v.get("Peer") or {}).values() if isinstance(a, dict) and self.a_moi(a, suffixe)]
        expire = None
        try:
            expire = calendar.timegm(time.strptime(str(moi.get("KeyExpiry"))[:19], "%Y-%m-%dT%H:%M:%S"))
        except ValueError:
            pass
        return {"ok": not raison, "raison": raison, "expire": expire, "nom": self.appareil(moi)["nom"],
                "appareils": sorted(appareils, key=lambda a: (not a["en_ligne"], a["nom"]))[:30]}

    @staticmethod
    def a_moi(a, suffixe):
        """Écarte les relais que Tailscale ajoute lui-même quand un lien de partage ou une galerie est ouvert à Internet."""
        nom = str(a.get("DNSName") or "").strip(".").lower()
        if "funnel-ingress" in nom or "funnel-ingress" in str(a.get("HostName") or "").lower() or a.get("ShareeNode"):
            return False
        return not suffixe or nom.endswith("." + suffixe)

    @staticmethod
    def appareil(a):
        try:
            vu = calendar.timegm(time.strptime(str(a.get("LastSeen"))[:19], "%Y-%m-%dT%H:%M:%S"))
        except ValueError:
            vu = 0
        return {"nom": str(a.get("DNSName") or a.get("HostName") or "").split(".")[0][:60], "systeme": str(a.get("OS") or "")[:20],
                "ip": next((str(i) for i in a.get("TailscaleIPs") or [] if "." in str(i)), None),
                "relais": a.get("Active") is True and not a.get("CurAddr"), "en_ligne": a.get("Online") is True, "vu": vu if vu > 0 else None}

    def reconnecter(self, ts):
        """Relance Tailscale s'il a été fermé ou désactivé : sans lui, le NAS n'est plus joignable de l'extérieur."""
        if ts["ok"] or time.time() - self.relance < self.pas * 10:
            return
        if "désactivé" in ts["raison"]:
            action = [lambda: tailscale("up", delai=25)]
        elif "fermé" in ts["raison"]:
            action = [lambda: commande("open", "-g", "-j", "-a", TAILSCALE.split("/Contents/")[0], delai=20)]
        else:  # déconnecté du compte ou en attente d'accord : seul le propriétaire peut agir
            return
        self.relance = time.time()
        print("%s %s Je le relance." % (time.strftime("%Y-%m-%d %H:%M"), ts["raison"]), flush=True)
        action[0]()

    def relever(self):
        m = re.search(r"interface: (\S+)", texte("route", "-n", "get", "default"))
        carte, e = m.group(1) if m else None, {"type": None, "debit": None, "signal": None, "ip": None}
        if carte:
            port = lire_ports(texte("networksetup", "-listallhardwareports")).get(carte, "")
            sans_fil = "Wi-Fi" in port or "AirPort" in port
            e["type"] = "Wi-Fi" if sans_fil else "Ethernet"
            if sans_fil:
                e["debit"], e["signal"] = lire_wifi(texte(AIRPORT, "-I"))
            else:
                e["debit"] = lire_ethernet(texte("ifconfig", carte))
            e["ip"] = texte("ipconfig", "getifaddr", carte).strip() or None
        en_ligne, ts = self.internet(), self.tailscale()
        self.rates["internet"] = 0 if en_ligne else self.rates["internet"] + 1
        self.rates["tailscale"] = self.rates["tailscale"] + 1 if en_ligne and ts and not ts["ok"] else 0
        if ts and self.rates["tailscale"] >= 2:
            self.reconnecter(ts)
        # deux relevés d'affilée avant de parler de coupure
        e["internet"] = en_ligne or self.rates["internet"] < 2
        if ts and not ts["ok"] and self.rates["tailscale"] < 2 and en_ligne:
            ts = dict(ts, ok=True, raison=None)
        e["tailscale"] = ts
        e["releve"] = int(time.time())
        self.suivre_panne(en_ligne)
        self.etat = e

    def suivre_panne(self, en_ligne):
        if not en_ligne:
            self.debut_panne = self.debut_panne or time.time()
        elif self.debut_panne:
            debut, self.debut_panne = self.debut_panne, None
            duree = time.time() - debut
            if duree >= self.pas * 1.5:
                self.noter(debut, time.time(), "internet")
            if duree >= self.pas * 5:
                veille.annoncer("alertes", "Internet est revenu", "Le NAS était coupé d'Internet de %s à %s (%s)." % (
                    heure(debut), heure(time.time()), duree_lisible(duree)), "internet")

    def problemes(self):
        e, l = self.etat, {}
        ts = e.get("tailscale")
        if ts and not ts["ok"] and e["internet"]:
            l["tailscale"] = ("alertes", "Le NAS n'est plus joignable à distance", ts["raison"] + " Ouvre-le sur l'ancien "
                              "MacBook.", True, "Tailscale est reconnecté, le NAS est de nouveau joignable.")
        if ts and ts["expire"] and ts["expire"] - time.time() < 14 * 86400:
            jours = max(0, int((ts["expire"] - time.time()) // 86400))
            l["cle"] = ("alertes", "Accès à distance bientôt coupé", "La clé Tailscale du NAS expire dans %d jour%s. Désactive "
                        "son expiration dans la console Tailscale." % (jours, "s" if jours > 1 else ""), True, None)
        return l

    # --- témoin extérieur : c'est son silence qui déclenche l'alerte

    def appeler(self, url, fin=""):
        return commande("curl", "-q", "-sS", "--proto", "=https", "--tlsv1.2", "--max-time", "15", "-o", "/dev/null",
                        "-w", "%{http_code}", "--url", url + fin, delai=20).strip() == b"200"

    def temoigner(self):
        url = config().get("temoin")
        if not url or not self.etat.get("internet"):
            return
        ts = self.etat.get("tailscale")
        message = "" if not ts or ts["ok"] else "/fail"
        if message == self.temoin_message and time.time() - self.temoin_envoi < self.pas * 4.5:
            return
        self.temoin_ok = self.appeler(url, message)
        self.temoin_envoi = time.time()
        self.temoin_message = message if self.temoin_ok else None

    def regler_temoin(self, url):
        url = str(url).strip()
        if url:
            if not TEMOIN.match(url):
                raise Erreur(400, "Cette adresse n'est pas la bonne. Elle ressemble à https://hc-ping.com/ suivi d'un long code.")
            if not self.appeler(url):
                raise Erreur(502, "Healthchecks ne reconnaît pas cette adresse, ou le NAS n'arrive pas à le joindre.")
            self.temoin_ok, self.temoin_envoi, self.temoin_message = True, time.time(), ""
        modifier_config(temoin=url)

    def fiche(self):
        return dict(self.etat, coupures=self.coupures[:10], https=bool(config().get("prive")),
                    temoin=bool(config().get("temoin")), temoin_ok=self.temoin_ok) if self.etat else None

    def boucle(self):
        while True:
            for etape in (self.battre, self.relever, self.temoigner):
                try:
                    etape()
                except Exception as e:
                    print("Connexion :", type(e).__name__, e, file=sys.stderr, flush=True)
            time.sleep(self.pas)


# ---------------------------------------------------------------- liens de partage
# Le tableau de bord reste privé. Les fichiers partagés passent par un second serveur, minuscule, qui ne sait
# faire qu'une chose : remettre un fichier précis à qui possède le lien ET le mot de passe. Tailscale Funnel ne
# l'expose sur Internet (port 8443) que tant qu'il existe au moins un lien valable.

TAILSCALE = os.environ.get("MON_NAS_TAILSCALE") or "/Applications/Tailscale.app/Contents/MacOS/Tailscale"
PORT_FUNNEL = 8443
DUREES = (1, 3, 7, 30)
ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
ACCES_PARTAGE = 12 * 3600
ACCES_GALERIE = 7 * 86400


def tailscale(*args, delai=20):
    """(code, sortie). La commande est interrompue si elle attend une autorisation sur le site de Tailscale."""
    try:
        p = subprocess.Popen([TAILSCALE] + list(args), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT, env=dict(os.environ, TAILSCALE_BE_CLI="1"))
    except OSError:
        return 127, ""
    try:
        sortie, _ = p.communicate(timeout=delai)
    except subprocess.TimeoutExpired:
        p.kill()
        sortie, _ = p.communicate()
        return 124, sortie.decode("utf-8", "replace")
    return p.returncode, sortie.decode("utf-8", "replace")


class Partages:
    def __init__(self):
        self.verrou = threading.RLock()
        self.liens = lire_json("partages.json", [])
        self.actif = lire_json("partage-actif.json", False) is True
        self.serveur = None
        self.nom = ""
        self.echecs = {}
        self.acces = {}
        # Inconnu au démarrage : la première passe remet Tailscale en accord avec les liens.
        # Jamais activé : on ne touche pas à la configuration de Tailscale.
        self.ouvert = None if os.path.exists(os.path.join(DONNEES, "partage-actif.json")) else False
        threading.Thread(target=self.boucle, daemon=True).start()

    # --- liens

    def garder(self):
        ecrire_json("partages.json", self.liens)

    def valable(self, l):
        return self.actif and l["fin"] > time.time() and not l.get("pause")

    def trouver(self, jeton):
        cherche = empreinte(jeton)
        for l in list(self.liens):
            if hmac.compare_digest(empreinte(l["jeton"]), cherche) and self.valable(l):
                return l
        return None

    def fichier(self, l):
        """Chemin réel, seulement si c'est toujours exactement le fichier qui a été partagé."""
        try:
            # le nom du disque est gardé à part : le lien survit à l'ajout ou au retrait d'un autre disque
            base = base_presente(l["disque"], dict(stockages())[l["disque"]])
            chemin = os.path.join(resoudre_dans(base, os.path.dirname(l["reste"])), nom_valide(os.path.basename(l["reste"])))
            e = os.lstat(chemin)
        except (Erreur, OSError, KeyError):
            return None
        if not stat_fichier(e) or (e.st_size, e.st_mtime_ns) != (l["taille"], l["modifie"]):
            return None
        return chemin

    def creer(self, relatif, jours):
        if not self.actif:
            raise Erreur(409, "Active d'abord les liens de partage.")
        if jours not in DUREES:
            raise Erreur(400, "Durée inconnue.")
        _, base, chemin = resoudre_element(relatif)
        disque = next(n for n, d in stockages() if os.path.realpath(d) == base)
        e = os.lstat(chemin)
        if not stat_fichier(e):
            raise Erreur(400, "Seul un fichier peut être partagé, pas un dossier.")
        mdp, sel, hache = nouveau_mdp()
        lien = {"id": secrets.token_hex(6), "jeton": secrets.token_urlsafe(24), "disque": disque, "reste": os.path.relpath(chemin, base),
                "nom": os.path.basename(chemin), "taille": e.st_size, "modifie": e.st_mtime_ns,
                "cree": int(time.time()), "fin": int(time.time()) + jours * 86400,
                "sel": sel, "hache": hache, "recus": 0}
        self.ajouter(lien)
        print("%s Lien de partage créé pour %s" % (time.strftime("%Y-%m-%d %H:%M"), lien["nom"]), flush=True)
        return dict(self.fiche(lien), motdepasse=mdp)

    def ajouter(self, lien):
        with self.verrou:
            if len([l for l in self.liens if self.valable(l)]) >= 50:
                raise Erreur(409, "Il y a déjà 50 liens actifs. Supprime ceux qui ne servent plus.")
            self.liens.append(lien)
            self.garder()
        try:
            self.accorder()
        except Erreur:
            self.supprimer(lien["id"])
            raise

    def supprimer(self, ident):
        with self.verrou:
            self.liens = [l for l in self.liens if l["id"] != ident]
            self.garder()
        galeries.oublier(ident)
        self.acces = {k: v for k, v in self.acces.items() if v[0] != ident}
        try:
            self.accorder()
        except Erreur as e:  # le serveur public, lui, est déjà arrêté
            print("Fermeture de Funnel à refaire :", e.message, flush=True)

    def fiche(self, l):
        return {"id": l["id"], "nom": l["nom"], "disque": l["disque"], "fin": l["fin"], "recus": l["recus"],
                "disponible": self.fichier(l) is not None,
                "url": "https://%s:%d/p/%s" % (self.nom, PORT_FUNNEL, l["jeton"])}

    def etat(self):
        return {"actif": self.actif, "liens": [self.fiche(l) for l in reversed(self.liens) if self.valable(l) and l.get("type") != "galerie"]}

    # --- mot de passe du lien

    def bloque(self, l):
        with self.verrou:
            essais = [t for t in self.echecs.get(l["id"], []) if time.time() - t < 900]
            self.echecs[l["id"]] = essais
            return len(essais) >= 5

    def entrer(self, l, mdp):
        """Jeton d'accès de douze heures si le mot de passe est bon."""
        propre = re.sub(r"[^A-Z0-9]", "", mdp.upper()[:40])
        propre = "-".join(propre[i:i + 4] for i in range(0, len(propre), 4))
        galerie = l.get("type") == "galerie"
        if not hmac.compare_digest(hacher(propre, l["sel"]), l["hache"]):
            with self.verrou:
                self.echecs.setdefault(l["id"], []).append(time.time())
                l["rates"] = l.get("rates", 0) + 1
                rates = l["rates"]
                self.garder()
            if rates >= 20 and galerie:
                with self.verrou:
                    l["pause"] = True
                    self.garder()
                veille.annoncer("securite", "Galerie mise en pause", "Trop de mots de passe faux pour « %s ». Donne-lui un nouveau "
                                "mot de passe pour la rouvrir." % l["nom"], "lien:" + l["id"], True)
            elif rates >= 20:
                self.supprimer(l["id"])
                veille.annoncer("securite", "Lien de partage supprimé", "Trop de mots de passe faux pour « %s ». Le lien a "
                                "été supprimé par sécurité." % l["nom"], "lien:" + l["id"], True)
            return None
        acces = secrets.token_urlsafe(24)
        with self.verrou:
            self.acces = {k: v for k, v in self.acces.items() if v[1] > time.time()}
            self.acces[empreinte(acces)] = (l["id"], time.time() + (ACCES_GALERIE if galerie else ACCES_PARTAGE))
            if galerie:
                l["rates"], l["visites"] = 0, l.get("visites", 0) + 1
                self.garder()
        if galerie and l["visites"] == 1:
            veille.annoncer("securite", "Galerie ouverte", "« %s » vient d'être ouverte pour la première fois." % l["nom"],
                            "vue:" + l["id"])
        return acces

    def admis(self, l, acces):
        ident, fin = self.acces.get(empreinte(acces), (None, 0))
        return bool(acces) and ident == l["id"] and fin > time.time()

    def compter(self, l):
        with self.verrou:
            l["recus"] += 1
            premier = l["recus"] == 1
            self.garder()
        if premier:
            veille.annoncer("securite", "Fichier partagé téléchargé", "« %s » vient d'être téléchargé avec ton lien."
                            % l["nom"], "recu:" + l["id"])

    # --- ouverture et fermeture de la porte

    def hote(self):
        _, sortie = tailscale("status", "--json", delai=15)
        try:
            return json.loads(sortie[sortie.index("{"):])["Self"]["DNSName"].rstrip(".").lower()
        except (ValueError, KeyError, TypeError, AttributeError):
            return ""

    def funnel(self):
        """Ports ouverts sur Internet et leur destination, d'après Tailscale. None si la lecture échoue."""
        code, sortie = tailscale("serve", "status", "--json", delai=15)
        try:
            v = json.loads(sortie[sortie.index("{"):])
            ports = {}
            for cle, ouvert in (v.get("AllowFunnel") or {}).items():
                if ouvert:
                    ports[int(cle.rsplit(":", 1)[1])] = [h.get("Proxy") for h in (
                        (v.get("Web") or {}).get(cle) or {}).get("Handlers", {}).values()]
            return ports
        except (ValueError, KeyError, TypeError, AttributeError):
            return None if code else {}

    def accorder(self):
        """Ouvre si un lien est valable, ferme sinon."""
        with self.verrou:
            voulu = any(self.valable(l) for l in self.liens)
            if voulu and self.ouvert is not True:
                self.ouvrir()
            elif not voulu and self.ouvert is not False:
                self.fermer()

    def ouvrir(self):
        self.nom = self.hote()
        if not self.nom:
            raise Erreur(503, "Tailscale ne répond pas sur le NAS. Vérifie qu'il est ouvert et connecté.")
        if not self.serveur:
            self.serveur = ServeurPublic(("127.0.0.1", 0), RequetePublique)
            threading.Thread(target=self.serveur.serve_forever, daemon=True).start()
        cible = "http://127.0.0.1:%d" % self.serveur.server_address[1]
        code, sortie = tailscale("funnel", "--bg", "--https=%d" % PORT_FUNNEL, cible)
        page = re.search(r"https://login\.tailscale\.com/[A-Za-z0-9/?=&._-]+", sortie)
        ports = self.funnel()
        if ports is None or [cible] != [str(c).rstrip("/") for c in ports.get(PORT_FUNNEL, [])]:
            self.fermer()
            if page:
                raise ErreurLien(409, "Autorise d'abord Funnel sur le site de Tailscale, puis recommence.", page.group(0))
            print("Funnel refusé (code %d) : %s" % (code, sortie.strip()[-300:]), flush=True)
            raise Erreur(502, "Tailscale n'a pas pu ouvrir l'accès aux liens. Rien n'est exposé.")
        if set(ports) != {PORT_FUNNEL}:
            self.fermer()
            raise Erreur(409, "Tailscale expose déjà autre chose sur Internet depuis ce Mac. Par sécurité, je n'ouvre rien. "
                              "Ferme-le avec : tailscale funnel reset")
        self.ouvert = True

    def fermer(self):
        if self.serveur:
            ancien, self.serveur = self.serveur, None
            ancien.shutdown()
            ancien.server_close()
        if not os.path.exists(TAILSCALE):
            self.ouvert = False
            return
        ports = self.funnel()
        if ports is not None and PORT_FUNNEL not in ports:
            self.ouvert = False
            return
        tailscale("funnel", "--https=%d" % PORT_FUNNEL, "off")
        ports = self.funnel()
        if ports is None or PORT_FUNNEL in ports:
            self.ouvert = None  # à retenter
            raise Erreur(502, "Tailscale n'a pas confirmé la fermeture. Le NAS réessaie chaque minute.")
        self.ouvert = False

    def activer(self, actif):
        with self.verrou:
            self.actif = actif
            ecrire_json("partage-actif.json", actif)
            if not actif:
                for l in self.liens:
                    galeries.oublier(l["id"])
                self.liens, self.acces = [], {}
                self.garder()
        self.accorder()

    def boucle(self):
        time.sleep(5)
        while True:
            with self.verrou:
                # une galerie expirée reste dans le tableau de bord, avec les sélections reçues, jusqu'à sa suppression
                restants = [l for l in self.liens if l["fin"] > time.time() or l.get("type") == "galerie"]
                if len(restants) != len(self.liens):
                    self.liens = restants
                    self.garder()
            try:
                self.accorder()
            except Exception as e:
                print("Partage :", getattr(e, "message", e), flush=True)
            time.sleep(60)


def stat_fichier(e):
    return stat.S_ISREG(e.st_mode)


def nouveau_mdp():
    mdp = "-".join("".join(secrets.choice(ALPHABET) for _ in range(4)) for _ in range(3))
    sel = secrets.token_hex(16)
    return mdp, sel, hacher(mdp, sel)


# ---------------------------------------------------------------- galeries clients
#
# Une galerie montre les photos d'un dossier à quelqu'un d'extérieur. La liste est figée à la création : un fichier
# ajouté plus tard dans le dossier ne devient visible qu'après une actualisation demandée depuis le tableau de bord.

IMAGES_GALERIE = {".jpg", ".jpeg", ".png", ".webp", ".heic", ".heif", ".tif", ".tiff"}
VIDEOS_GALERIE = {".mp4", ".mov", ".m4v"}
DUREES_GALERIE = (7, 30, 90)
PETIT, GRAND = 800, 2048
MAX_GALERIE = 3000
VUES = os.path.join(CACHE, "galeries")


def cle_tri(chemin):
    return [[(0, int(m), "") if m.isdigit() else (1, 0, normaliser(m)) for m in re.split(r"(\d+)", x) if m]
            for x in chemin.split("/")]


def nettoyer_jpeg(d):
    """Retire d'un JPEG la position GPS et les autres métadonnées. Garde les couleurs et l'orientation.

    Renvoie (jpeg, largeur, hauteur), dimensions telles qu'affichées."""
    if d[:2] != b"\xff\xd8":
        raise ValueError("JPEG attendu")
    i, morceaux, sens, l, h = 2, [], 1, 0, 0
    while i + 4 <= len(d):
        if d[i] != 0xFF:
            raise ValueError("JPEG illisible")
        m = d[i + 1]
        if m == 0xFF:
            i += 1
            continue
        n = struct.unpack(">H", d[i + 2:i + 4])[0]
        bloc = d[i:i + 2 + n]
        if m == 0xDA:
            break
        if 0xC0 <= m <= 0xCF and m not in (0xC4, 0xC8, 0xCC):
            h, l = struct.unpack(">HH", bloc[5:9])
        if m == 0xE1 and bloc[4:10] == b"Exif\0\0":
            t = bloc[10:]
            o = "<" if t[:2] == b"II" else ">"
            try:
                ifd = struct.unpack(o + "I", t[4:8])[0]
                for k in range(struct.unpack(o + "H", t[ifd:ifd + 2])[0]):
                    e = t[ifd + 2 + 12 * k:ifd + 14 + 12 * k]
                    if struct.unpack(o + "H", e[:2])[0] == 0x0112:
                        sens = struct.unpack(o + "H", e[8:10])[0]
            except struct.error:
                pass
        if not (0xE1 <= m <= 0xEF and m not in (0xE2, 0xEE)) and m != 0xFE:  # garde le profil ICC et le bloc Adobe
            morceaux.append(bloc)
        i += 2 + n
    if not l or not h:
        raise ValueError("JPEG sans dimensions")
    exif = b""
    if 2 <= sens <= 8:
        t = b"Exif\0\0MM\0*\0\0\0\x08\0\x01\x01\x12\0\x03\0\0\0\x01" + struct.pack(">HH", sens, 0) + b"\0\0\0\0"
        exif = b"\xff\xe1" + struct.pack(">H", len(t) + 2) + t
    if sens >= 5:
        l, h = h, l
    return b"\xff\xd8" + exif + b"".join(morceaux) + d[i:], l, h


class Galeries:
    """Le contenu de chaque galerie. Le lien, son mot de passe et sa date de fin restent gérés par Partages."""

    def __init__(self):
        self.verrou = threading.RLock()
        self.contenus = {}
        self.en_cours = set()
        self.zips = threading.BoundedSemaphore(3)

    # --- contenu

    def contenu(self, ident):
        with self.verrou:
            if ident not in self.contenus:
                self.contenus[ident] = lire_json("galerie-%s.json" % ident, {"suivant": 0, "photos": [], "selections": []})
            return self.contenus[ident]

    def garder(self, ident):
        with self.verrou:
            if ident in self.contenus:
                ecrire_json("galerie-%s.json" % ident, self.contenus[ident])

    def oublier(self, ident):
        with self.verrou:
            self.contenus.pop(ident, None)
            if re.match(r"^[0-9a-f]{12}$", ident):
                try:
                    os.remove(os.path.join(DONNEES, "galerie-%s.json" % ident))
                except OSError:
                    pass
                shutil.rmtree(os.path.join(VUES, ident), ignore_errors=True)

    def parcourir(self, base, racine):
        """[(chemin relatif, taille, date)] des photos et vidéos. Ni lien symbolique, ni fichier caché, ni RAW."""
        trouves, pile = [], [("", 0)]
        while pile:
            sous, niveau = pile.pop()
            try:
                with os.scandir(os.path.join(racine, sous)) as it:
                    for e in it:
                        rel = os.path.join(sous, e.name)
                        if e.name.startswith(".") or e.is_symlink():
                            continue
                        if e.is_dir(follow_symlinks=False):
                            if niveau < 3:
                                pile.append((rel, niveau + 1))
                        elif os.path.splitext(e.name)[1].lower() in IMAGES_GALERIE | VIDEOS_GALERIE:
                            s = e.stat(follow_symlinks=False)
                            if stat_fichier(s) and s.st_size:
                                trouves.append((rel, s.st_size, s.st_mtime_ns))
            except PermissionError as x:
                raise refus(x)
            except FileNotFoundError:
                raise Erreur(404, "Ce dossier n'existe plus.")
            if len(trouves) > MAX_GALERIE:
                raise Erreur(400, "Ce dossier contient plus de %d photos. Fais plusieurs galeries." % MAX_GALERIE)
        if not trouves:
            raise Erreur(400, "Ce dossier ne contient ni photo ni vidéo à montrer. Les RAW ne sont pas pris en compte.")
        return sorted(trouves, key=lambda t: ("/" in t[0], cle_tri(t[0])))

    def racine(self, l):
        base = base_presente(l["disque"], dict(stockages())[l["disque"]])
        chemin = resoudre_dans(base, l["reste"])
        if not os.path.isdir(chemin):
            raise Erreur(404, "Le dossier de cette galerie n'existe plus.")
        return base, chemin

    def remplir(self, l):
        """Fige la liste actuelle du dossier. Une photo inchangée garde son numéro, donc les favoris restent justes."""
        trouves = self.parcourir(*self.racine(l))
        with self.verrou:
            c = self.contenu(l["id"])
            anciennes = {(p["r"], p["t"], p["m"]): p for p in c["photos"]}
            photos = []
            for t in trouves:
                p = anciennes.get(t)
                if not p:
                    p = {"i": c["suivant"], "r": t[0], "t": t[1], "m": t[2]}
                    c["suivant"] += 1
                photos.append(p)
            c["photos"] = photos
            self.garder(l["id"])
        self.preparer(l)

    def fichier(self, l, p):
        """Chemin réel, seulement si c'est toujours exactement la photo choisie."""
        try:
            base, racine = self.racine(l)
            chemin = os.path.join(resoudre_dans(base, os.path.join(l["reste"], os.path.dirname(p["r"]))),
                                  nom_valide(os.path.basename(p["r"])))
            e = os.lstat(chemin)
        except (Erreur, OSError, KeyError):
            return None
        return chemin if stat_fichier(e) and (e.st_size, e.st_mtime_ns) == (p["t"], p["m"]) else None

    # --- aperçus

    def vue(self, l, p, taille):
        """Aperçu JPEG sans métadonnées, fabriqué une fois puis gardé. Le petit est tiré du grand, bien plus vite."""
        dossier = os.path.join(VUES, l["id"])
        sortie = os.path.join(dossier, "%d-%d.jpg" % (p["i"], taille))
        if os.path.exists(sortie):
            return sortie
        source = self.fichier(l, p)
        if not source:
            raise Erreur(404, "Cette photo n'est plus là.")
        film = genre(source) == "video"
        if taille == PETIT and not film:
            source = self.vue(l, p, GRAND)
        os.makedirs(dossier, mode=0o700, exist_ok=True)
        if shutil.disk_usage(dossier).free < 3 * 1000 ** 3:
            raise Erreur(507, "Il ne reste plus assez de place sur le Mac pour les aperçus.")
        with atelier:
            if os.path.exists(sortie):
                return sortie
            with tempfile.TemporaryDirectory(dir=dossier) as tmp:
                if film:
                    commande("qlmanage", "-t", "-s", str(taille), "-o", tmp, source, delai=60)
                    images = [n for n in os.listdir(tmp) if n.endswith(".png")]
                    if not images:
                        raise Erreur(404, "Aperçu impossible.")
                    source = os.path.join(tmp, images[0])
                produit = os.path.join(tmp, "v.jpg")
                commande("sips", "-s", "format", "jpeg", "-s", "formatOptions", "72" if taille == PETIT else "82",
                         *([] if film else ["-Z", str(taille)]), source, "--out", produit, delai=90)
                try:
                    with open(produit, "rb") as f:
                        propre, p["l"], p["h"] = nettoyer_jpeg(f.read())
                except (OSError, ValueError, struct.error, IndexError):
                    raise Erreur(404, "Aperçu impossible.")
                with open(produit, "wb") as f:
                    f.write(propre)
                os.replace(produit, sortie)
        return sortie

    def preparer(self, l):
        with self.verrou:
            if l["id"] in self.en_cours:
                return
            self.en_cours.add(l["id"])
        threading.Thread(target=self.fabriquer, args=(l,), daemon=True).start()

    def fabriquer(self, l):
        try:
            faites = 0
            while l in partages.liens:
                p = next((p for p in list(self.contenu(l["id"])["photos"]) if "pret" not in p), None)
                if not p:
                    break
                try:
                    self.vue(l, p, PETIT)
                    p["pret"] = True
                except Erreur as e:
                    if e.code in (503, 507):  # disque débranché ou Mac plein : on reprendra
                        break
                    p["pret"] = False
                except Exception as e:
                    print("Galerie, aperçu impossible :", type(e).__name__, flush=True)
                    p["pret"] = False
                faites += 1
                if faites % 20 == 0:
                    self.garder(l["id"])
            self.garder(l["id"])
        finally:
            with self.verrou:
                self.en_cours.discard(l["id"])
            if l not in partages.liens:
                self.oublier(l["id"])

    # --- tableau de bord

    def reglages(self, q, l):
        titre = " ".join(str(q.get("titre", l.get("nom", ""))).split())[:90]
        if not titre:
            raise Erreur(400, "Donne un titre à la galerie.")
        theme, telecharger = q.get("theme", l.get("theme", "clair")), q.get("telecharger", l.get("telecharger", "web"))
        if theme not in ("clair", "nuit") or telecharger not in ("non", "web", "original"):
            raise Erreur(400, "Réglage inconnu.")
        couverture = q.get("couverture", l.get("couverture"))
        if couverture is not None and not isinstance(couverture, int):
            raise Erreur(400, "Couverture inconnue.")
        return {"nom": titre, "sous_titre": " ".join(str(q.get("sous_titre", l.get("sous_titre", ""))).split())[:120],
                "marque": " ".join(str(q.get("marque", l.get("marque", ""))).split())[:60],
                "theme": theme, "telecharger": telecharger, "favoris": bool(q.get("favoris", l.get("favoris", True))),
                "couverture": couverture}

    def creer(self, q):
        if not partages.actif:
            raise Erreur(409, "Active d'abord les liens de partage.")
        if q.get("jours") not in DUREES_GALERIE:
            raise Erreur(400, "Durée inconnue.")
        prefixe, base, chemin = resoudre_element(q["chemin"])
        if os.path.islink(chemin) or not os.path.isdir(chemin):
            raise Erreur(400, "Choisis un dossier.")
        disque = next(n for n, d in stockages() if os.path.realpath(d) == base)
        mdp, sel, hache = nouveau_mdp()
        l = dict(self.reglages(q, {}), type="galerie", id=secrets.token_hex(6), jeton=secrets.token_urlsafe(24), disque=disque,
                 reste=os.path.relpath(chemin, base), taille=0, modifie=0, cree=int(time.time()),
                 fin=int(time.time()) + q["jours"] * 86400, sel=sel, hache=hache, recus=0, visites=0)
        self.parcourir(base, chemin)  # refuse un dossier vide avant d'ouvrir quoi que ce soit
        partages.ajouter(l)
        try:
            self.remplir(l)
        except Exception:
            partages.supprimer(l["id"])
            raise
        ecrire_json("galerie-marque.json", l["marque"])
        print("%s Galerie créée : %s" % (time.strftime("%Y-%m-%d %H:%M"), l["nom"]), flush=True)
        return dict(self.fiche(l), motdepasse=mdp)

    def lien(self, ident):
        for l in partages.liens:
            if l["id"] == ident and l.get("type") == "galerie":
                return l
        raise Erreur(404, "Cette galerie n'existe plus.")

    def modifier(self, q):
        l = self.lien(q["id"])
        nouveaux = self.reglages(q, l)
        if "jours" in q:
            if q["jours"] not in DUREES_GALERIE:
                raise Erreur(400, "Durée inconnue.")
            nouveaux["fin"] = int(time.time()) + q["jours"] * 86400
        with partages.verrou:
            l.update(nouveaux)
            partages.garder()
        partages.accorder()
        ecrire_json("galerie-marque.json", l["marque"])
        return self.fiche(l)

    def changer_mdp(self, q):
        l = self.lien(q["id"])
        mdp, sel, hache = nouveau_mdp()
        with partages.verrou:
            l.update(sel=sel, hache=hache, rates=0, pause=False)
            partages.acces = {k: v for k, v in partages.acces.items() if v[0] != l["id"]}  # tout le monde doit le ressaisir
            partages.echecs.pop(l["id"], None)
            partages.garder()
        partages.accorder()
        return dict(self.fiche(l), motdepasse=mdp)

    def actualiser(self, q):
        l = self.lien(q["id"])
        avant = len(self.contenu(l["id"])["photos"])
        self.remplir(l)
        return dict(self.fiche(l), avant=avant)

    def oublier_selection(self, q):
        l = self.lien(q["id"])
        with self.verrou:
            c = self.contenu(l["id"])
            c["selections"] = [s for s in c["selections"] if s["nom"] != q["nom"]]
            self.garder(l["id"])
        return self.detail(l["id"])

    def couverture(self, l, photos):
        images = [p for p in photos if not self.film(p)] or photos
        choisie = [p for p in photos if p["i"] == l.get("couverture")]
        larges = [p for p in images[:40] if p.get("l", 0) > p.get("h", 0)]  # une photo en largeur remplit mieux l'écran
        return (choisie or larges or images or [None])[0]

    def film(self, p):
        return os.path.splitext(p["r"])[1].lower() in VIDEOS_GALERIE

    def fiche(self, l):
        c = self.contenu(l["id"])
        photos, a = c["photos"], self.couverture(l, c["photos"])
        prefixe = l["disque"] if len(stockages()) > 1 else ""
        dossier = os.path.join(prefixe, l["reste"])
        return {"id": l["id"], "nom": l["nom"], "sous_titre": l["sous_titre"], "marque": l["marque"], "theme": l["theme"],
                "telecharger": l["telecharger"], "favoris": l["favoris"], "couverture": a and a["i"], "dossier": dossier,
                "vignette": a and {"chemin": os.path.join(dossier, a["r"]), "modifie": a["m"] // 10 ** 9},
                "fin": l["fin"], "pause": bool(l.get("pause")), "ouverte": partages.valable(l),
                "present": present(dict(stockages()).get(l["disque"], "")), "photos": len(photos),
                "prets": sum("pret" in p for p in photos), "visites": l.get("visites", 0), "recus": l["recus"],
                "selections": len(c["selections"]), "url": "https://%s:%d/p/%s" % (partages.nom, PORT_FUNNEL, l["jeton"])}

    def etat(self):
        return {"actif": partages.actif, "marque": lire_json("galerie-marque.json", ""),
                "galeries": [self.fiche(l) for l in reversed(partages.liens) if l.get("type") == "galerie"]}

    def detail(self, ident):
        l = self.lien(ident)
        c, f = self.contenu(ident), self.fiche(l)
        noms = {p["i"]: p for p in c["photos"]}
        return dict(f, images=[{"i": p["i"], "nom": os.path.basename(p["r"]), "chemin": os.path.join(f["dossier"], p["r"]),
                                "modifie": p["m"] // 10 ** 9, "film": self.film(p)} for p in c["photos"]],
                    choix=[dict(s, photos=[i for i in s["photos"] if i in noms]) for s in c["selections"]])

    # --- visiteur

    def donnees(self, l):
        c = self.contenu(l["id"])
        a = self.couverture(l, c["photos"])
        return {"titre": l["nom"], "sous_titre": l["sous_titre"], "marque": l["marque"], "theme": l["theme"],
                "telecharger": l["telecharger"], "favoris": l["favoris"], "couverture": a and a["i"], "fin": l["fin"],
                "photos": [{"i": p["i"], "nom": os.path.basename(p["r"]), "s": p["r"].split("/")[0] if "/" in p["r"] else "",
                            "l": p.get("l") or 3, "h": p.get("h") or 2, "v": int(self.film(p)),
                            "t": p["t"] if l["telecharger"] == "original" or self.film(p) else 0}
                           for p in c["photos"] if p.get("pret") is not False]}

    def photo(self, l, numero_):
        for p in self.contenu(l["id"])["photos"]:
            if p["i"] == numero_:
                return p
        return None

    def recevoir(self, l, q):
        nom, mot = " ".join(str(q.get("nom", "")).split())[:60], str(q.get("mot", "")).strip()[:600]
        connues = {p["i"] for p in self.contenu(l["id"])["photos"]}
        choix = q.get("photos")
        if not nom or not isinstance(choix, list) or len(choix) > MAX_GALERIE:
            raise Erreur(400, "Indiquez votre nom et choisissez au moins une photo.")
        choix = sorted({i for i in choix if isinstance(i, int) and i in connues})
        if not choix:
            raise Erreur(400, "Choisissez au moins une photo.")
        with self.verrou:
            c = self.contenu(l["id"])
            autres = [s for s in c["selections"] if s["nom"].lower() != nom.lower()]
            if len(autres) >= 30:
                raise Erreur(409, "Cette galerie a déjà reçu trop de sélections.")
            c["selections"] = autres + [{"nom": nom, "mot": mot, "photos": choix, "date": int(time.time())}]
            self.garder(l["id"])
        veille.annoncer("nouveautes", "Sélection reçue", "%s a choisi %d photo%s dans « %s »." % (
            nom, len(choix), "s" if len(choix) > 1 else "", l["nom"]), "choix:%s:%d" % (l["id"], time.time()))


class Decoupe:
    """Sortie d'un zip dont la taille n'est pas connue d'avance : une coupure se voit côté visiteur."""

    def __init__(self, sortie):
        self.sortie, self.tampon = sortie, bytearray()

    def write(self, d):
        self.tampon += d
        if len(self.tampon) >= 1 << 17:
            self.flush()
        return len(d)

    def flush(self):
        if self.tampon:
            self.sortie.write(b"%x\r\n" % len(self.tampon) + bytes(self.tampon) + b"\r\n")
            self.tampon = bytearray()

    def fin(self):
        self.flush()
        self.sortie.write(b"0\r\n\r\n")


# ---------------------------------------------------------------- raccourcis

def raccourcis_valides(liste):
    if not isinstance(liste, list) or len(liste) > 60:
        raise Erreur(400, "Liste de raccourcis invalide.")
    propre = []
    for r in liste:
        nom, url = str(r.get("nom", "")).strip()[:40], str(r.get("url", "")).strip()[:500]
        if not nom or urlsplit(url).scheme not in ("http", "https") or not urlsplit(url).netloc:
            raise Erreur(400, "Un raccourci a besoin d'un nom et d'une adresse http(s).")
        propre.append({"nom": nom, "url": url})
    return propre


# ---------------------------------------------------------------- serveur HTTP

RESEAUX = [ipaddress.ip_network(r) for r in (
    "127.0.0.0/8", "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "169.254.0.0/16",
    "100.64.0.0/10",  # Tailscale
    "::1/128", "fc00::/7", "fe80::/10")]
STATIQUES = {"/": "index.html", "/app.js": "app.js", "/sw.js": "sw.js", "/style.css": "style.css", "/relief.webp": "relief.webp", "/police.woff2": "police.woff2",
             "/icone.png": "icone.png", "/manifest.webmanifest": "manifest.webmanifest"}


def reseau_autorise(ip):
    adresse = ipaddress.ip_address(ip.split("%")[0])
    adresse = getattr(adresse, "ipv4_mapped", None) or adresse
    return any(adresse in r for r in RESEAUX if r.version == adresse.version)


def hote_autorise(hote):
    """En mode sécurisé, seuls l'adresse Tailscale et le Mac lui-même sont acceptés."""
    nom = re.sub(r":\d+$", "", hote.strip().lower())
    return nom in ("localhost", "127.0.0.1") or nom.endswith(".ts.net")


class Requete(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version, sys_version = "MonNAS", ""
    timeout = 120
    POLITIQUE = ("default-src 'self'; img-src 'self' data: blob:; connect-src 'self' " + DEPOT + "; "
                 "object-src 'none'; base-uri 'none'; form-action 'self'")

    def log_message(self, *a):
        pass

    # --- réponses

    def entetes(self, code, type_, longueur, extra=()):
        self.send_response(code)
        self.send_header("Content-Type", type_)
        self.send_header("Content-Length", str(longueur))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "SAMEORIGIN")
        self.send_header("Referrer-Policy", "no-referrer")
        for cle, valeur in extra:
            self.send_header(cle, valeur)
        if self.close_connection:
            self.send_header("Connection", "close")
        self.end_headers()

    def json(self, valeur, code=200, extra=()):
        corps = json.dumps(valeur, ensure_ascii=False).encode("utf-8", "surrogateescape")
        self.entetes(code, "application/json; charset=utf-8", len(corps),
                     [("Cache-Control", "no-store")] + list(extra))
        self.wfile.write(corps)

    def statique(self, nom):
        with open(os.path.join(WEB, nom), "rb") as f:
            corps = f.read()
        type_ = {"js": "text/javascript; charset=utf-8", "css": "text/css; charset=utf-8",
                 "html": "text/html; charset=utf-8", "png": "image/png", "webp": "image/webp", "woff2": "font/woff2",
                 "webmanifest": "application/manifest+json"}[nom.rsplit(".", 1)[1]]
        self.entetes(200, type_, len(corps), [("Cache-Control", "no-cache"), ("Content-Security-Policy", self.POLITIQUE)])
        self.wfile.write(corps)

    def fichier(self, chemin, telecharger=False, cache="private, no-cache", continuer=None, nom=None):
        try:
            f = open(chemin, "rb")
        except IsADirectoryError:
            raise Erreur(400, "C'est un dossier.")
        with f:
            taille = os.fstat(f.fileno()).st_size
            nom = nom or os.path.basename(chemin)
            type_ = mimetypes.guess_type(nom)[0] or "application/octet-stream"
            if nom.lower().endswith((".mov", ".m4v")):
                type_ = "video/mp4"  # sinon Chrome refuse de lire les .mov en H.264
            if os.path.splitext(nom)[1].lower() not in EN_LIGNE:
                telecharger = True
            debut, fin, code = 0, taille - 1, 200
            m = re.match(r"^bytes=(\d*)-(\d*)$", self.headers.get("Range", ""))
            if m and (m.group(1) or m.group(2)):
                if m.group(1):
                    debut = int(m.group(1))
                    fin = min(int(m.group(2)), fin) if m.group(2) else fin
                else:
                    debut = max(0, taille - int(m.group(2)))
                if debut > fin:
                    self.entetes(416, "text/plain", 0, [("Content-Range", "bytes */%d" % taille)])
                    return
                code = 206
            extra = [("Accept-Ranges", "bytes"), ("Cache-Control", cache), ("Content-Disposition",
                     "%s; filename*=UTF-8''%s" % ("attachment" if telecharger else "inline",
                                                  quote(nom.encode("utf-8", "surrogateescape"), safe="")))]
            if code == 206:
                extra.append(("Content-Range", "bytes %d-%d/%d" % (debut, fin, taille)))
            reste = fin - debut + 1
            self.entetes(code, type_, reste, extra)
            f.seek(debut)
            while reste > 0:
                bloc = f.read(min(1 << 20, reste))
                if not bloc or (continuer and not continuer()):
                    self.close_connection = True
                    break
                self.wfile.write(bloc)
                reste -= len(bloc)

    # --- aiguillage

    def ip(self):
        """Adresse réelle de l'appareil : Tailscale relaie les requêtes depuis ce Mac et l'indique."""
        ip = self.client_address[0]
        relais = self.headers.get("X-Forwarded-For")
        if relais and ip in ("127.0.0.1", "::1"):
            return relais.split(",")[-1].strip()
        return ip

    def controler_origine(self):
        try:
            permis = reseau_autorise(self.client_address[0]) and reseau_autorise(self.ip())
        except ValueError:
            permis = False
        if self.headers.get("Tailscale-Funnel-Request"):  # accès public par Internet
            permis = False
        if config().get("prive") and not hote_autorise(self.headers.get("Host", "")):
            permis = False
        if not permis:
            self.close_connection = True
            raise Erreur(403, "Accès réservé à tes appareils.")

    def cookie(self, valeur, duree):
        chiffre = self.headers.get("X-Forwarded-Proto") == "https"
        return ("Set-Cookie", "nas=%s; HttpOnly; SameSite=Strict; Path=/; Max-Age=%d%s"
                % (valeur, duree, "; Secure" if chiffre else ""))

    def jeton(self):
        m = re.search(r"(?:^|;\s*)nas=([\w-]+)", self.headers.get("Cookie", ""))
        return m.group(1) if m else ""

    def corps(self):
        longueur = int(self.headers.get("Content-Length") or 0)
        if longueur > 200000:
            self.close_connection = True
            raise Erreur(413, "Requête trop longue.")
        try:
            valeur = json.loads(self.rfile.read(longueur) or b"{}")
        except ValueError:
            raise Erreur(400, "Requête illisible.")
        if not isinstance(valeur, dict):
            raise Erreur(400, "Requête illisible.")
        return valeur

    def traiter(self, methode):
        try:
            self.controler_origine()
            u = urlsplit(self.path)
            q = {k: v[0] for k, v in parse_qs(u.query).items()}
            if methode == "GET" and u.path in STATIQUES:
                return self.statique(STATIQUES[u.path])
            if methode != "GET":
                self.close_connection = True  # tant que le corps n'a pas été lu
                if self.headers.get("X-Mon-NAS") != "1":
                    raise Erreur(403, "Requête refusée.")
            if (methode, u.path) == ("POST", "/api/connexion"):
                return self.connexion()
            if not sessions.valide(self.jeton()):
                raise Erreur(401, "Connecte-toi pour continuer.")
            route = ROUTES.get((methode, u.path))
            if not route:
                raise Erreur(404, "Page inconnue.")
            if methode == "POST":
                q = self.corps()
                self.close_connection = False
            route(self, q)
        except Erreur as e:
            self.json(dict({"erreur": e.message}, **({"lien": e.lien} if isinstance(e, ErreurLien) else {})), e.code)
        except (BrokenPipeError, ConnectionResetError, socket.timeout):
            self.close_connection = True
        except KeyError:
            self.json({"erreur": "Il manque une information."}, 400)
        except FileNotFoundError:
            self.json({"erreur": "Ce fichier n'existe plus."}, 404)
        except PermissionError as e:
            self.json({"erreur": refus(e).message}, 403)
        except OSError as e:
            message = "Le disque est en lecture seule." if e.errno == 30 else "Erreur du disque : %s" % e.strerror
            self.json({"erreur": message}, 500)

    def do_GET(self):
        self.traiter("GET")

    def do_POST(self):
        self.traiter("POST")

    def do_PUT(self):
        self.traiter("PUT")

    def verifier_mdp(self, mdp):
        ip = self.ip()
        if sessions.bloque(ip):
            raise Erreur(429, "Trop d'essais. Réessaie dans cinq minutes.")
        c = config()
        if not hmac.compare_digest(hacher(mdp, c["sel"]), c["hache"]):
            sessions.echec(ip)
            if sessions.bloque(ip):
                veille.annoncer("securite", "Mots de passe refusés", "Six essais ratés depuis %s. Cet appareil est bloqué "
                                "cinq minutes." % ip, "blocage:" + ip, True)
            print("%s Mot de passe refusé pour %s" % (time.strftime("%Y-%m-%d %H:%M"), ip), flush=True)
            raise Erreur(403, "Mot de passe incorrect.")
        return ip

    def connexion(self):
        ip = self.verifier_mdp(str(self.corps().get("motdepasse", "")))
        self.close_connection = False
        jeton = sessions.ouvrir(ip)
        veille.annoncer("securite", "Nouvelle connexion au NAS", "Un appareil vient de se connecter (%s). Si ce n'est pas "
                        "toi, change le mot de passe du NAS." % ip, "connexion:" + ip, True)
        self.json({"ok": True}, extra=[self.cookie(jeton, DUREE_SESSION)])

    def activer_partages(self, q):
        """Ouvrir une porte vers Internet demande le mot de passe, la refermer non."""
        if q["actif"]:
            self.verifier_mdp(str(q.get("motdepasse", "")))
        partages.activer(bool(q["actif"]))
        self.json(partages.etat())

    def supprimer_galerie(self, q):
        partages.supprimer(galeries.lien(q["id"])["id"])
        self.json(galeries.etat())

    def supprimer_partage(self, q):
        partages.supprimer(q["id"])
        self.json(partages.etat())

    def wifi(self, q):
        """Mesure immédiate, pour voir le signal bouger pendant qu'on déplace le Mac."""
        m = re.search(r"interface: (\S+)", texte("route", "-n", "get", "default"))
        port = lire_ports(texte("networksetup", "-listallhardwareports")).get(m.group(1), "") if m else ""
        self.json({"wifi": detail_wifi(texte(AIRPORT, "-I")) if "Wi-Fi" in port or "AirPort" in port else None})

    def debit_recu(self, q):
        """Test de vitesse : des octets au hasard, rien n'est lu sur les disques."""
        bloc, reste = os.urandom(1 << 20), TAILLE_TEST
        self.entetes(200, "application/octet-stream", reste, [("Cache-Control", "no-store")])
        while reste > 0:
            self.wfile.write(bloc)
            reste -= len(bloc)

    def internet(self, q):
        self.json({"mesures": lire_json("internet.json", [])})

    def tester_internet(self, q):
        """Vitesse entre le NAS et Internet, mesurée par le NAS lui-même."""
        if not test_internet.acquire(blocking=False):
            raise Erreur(409, "Un test est déjà en cours.")
        try:
            v = lire_internet(texte(QUALITE, "-s", delai=90))
            if not v:
                raise Erreur(502, "Le test n'a pas abouti. Vérifie qu'Internet fonctionne sur le NAS, puis réessaie.")
            e = connexion.etat
            v.update(date=int(time.time()), type=e.get("type"), signal=e.get("signal"))
            ecrire_json("internet.json", ([v] + lire_json("internet.json", []))[:10])
        finally:
            test_internet.release()
        self.internet(q)

    def debit_envoi(self, q):
        """Test de vitesse : les octets reçus sont oubliés aussitôt."""
        reste = int(self.headers.get("Content-Length") or 0)
        if not 0 < reste <= TAILLE_TEST:
            raise Erreur(413, "Test trop gros.")
        while reste > 0:
            bloc = self.rfile.read(min(1 << 20, reste))
            if not bloc:
                raise ConnectionResetError
            reste -= len(bloc)
        self.close_connection = False
        self.json({"ok": True})

    def regler_temoin(self, q):
        connexion.regler_temoin(q["url"])
        self.json(connexion.fiche() or {})

    def push_abonner(self, q):
        push.abonner(q["abonnement"], q.get("genres") or [], empreinte(self.jeton()))
        self.json({"ok": True})

    def push_etat(self, q):
        a = push.trouver(q.get("url"))
        self.json({"cle": push.publique, "genres": a["genres"] if a else None})

    def push_retirer(self, q):
        push.retirer(lambda a: a["url"] == q["url"])
        self.json({"ok": True})

    def push_tester(self, q):
        a = push.trouver(q["url"])
        if not a:
            raise Erreur(404, "Cet appareil n'est plus abonné. Désactive puis réactive les notifications.")
        code = push.poster(a, "Mon NAS", "Les notifications fonctionnent sur cet appareil.", "essai", True)
        if not 200 <= code < 300:
            raise Erreur(502, "Le service de notifications est injoignable depuis le NAS." if not code else
                         "Le service de notifications a refusé l'envoi (code %d)." % code)
        self.json({"ok": True})

    def autoriser_maj(self, q):
        """Remplacer le programme demande le mot de passe, même avec une session ouverte."""
        self.verifier_mdp(str(q.get("motdepasse", "")))
        jeton = secrets.token_urlsafe(24)
        jetons_maj.clear()
        jetons_maj[jeton] = time.time() + 300
        self.json({"jeton": jeton})

    def controler_maj(self):
        if jetons_maj.pop(self.headers.get("X-Maj", ""), 0) < time.time():
            raise Erreur(403, "Saisis de nouveau ton mot de passe.")

    def recevoir_maj(self, q):
        self.controler_maj()
        longueur = int(self.headers.get("Content-Length") or 0)
        if not 0 < longueur <= TAILLE_MAJ * 1.4:
            raise Erreur(413, "Ce fichier n'est pas une mise à jour de Mon NAS.")
        corps = self.rfile.read(longueur)
        self.close_connection = False
        version = self.headers.get("X-Version")
        if version is not None:  # paquet téléchargé par le navigateur quand le NAS ne joint pas GitHub
            verifier_code(corps, self.headers.get("X-Code", ""), version)
            return self.json(mettre_a_jour(corps, False, version))
        self.json(mettre_a_jour(corps, "json" in self.headers.get("Content-Type", "")))

    def chercher_maj(self, q):
        if time.time() - nouveautes.dernier > 10 and not nouveautes.chercher():
            raise Erreur(502, "Le NAS n'arrive pas à joindre GitHub.")
        self.json({"maj": nouveautes.annonce})

    def installer_maj(self, q):
        self.controler_maj()
        self.json(installer_annonce(str(q["version"]), q["code"]))

    def revenir_maj(self, q):
        self.controler_maj()
        self.json(revenir())

    def deconnexion(self, q):
        moi = empreinte(self.jeton())
        push.retirer(lambda a: a["session"] == moi)
        sessions.fermer(self.jeton())
        self.json({"ok": True}, extra=[self.cookie("", 0)])

    def etat(self, q):
        v = mesures.etat()
        v["nom"] = socket.gethostname().replace(".local", "")
        v["absents"] = [n for n, d in stockages() if not present(d)]
        v["disque_present"] = not v["absents"]
        v["nouveaux"] = [d["nom"] for d in disques_disponibles() if not d["ignore"] and not d["time_machine"]]
        v["heure"] = time.time()
        v["version"] = VERSION
        v["precedente"] = version_de(PRECEDENT)
        v["maj"] = nouveautes.annonce
        v["connexion"] = connexion.fiche()
        v["partages"] = len([l for l in partages.liens if partages.valable(l) and l.get("type") != "galerie"])
        self.json(v)

    def envoyer(self, q):
        _, base, reste_chemin = situer(q.get("dossier", ""))
        dossier, nom = resoudre_dans(base, reste_chemin), nom_valide(q["nom"])
        if not os.path.isdir(dossier):
            raise Erreur(404, "Ce dossier n'existe plus.")
        for morceau in filter(None, q.get("sous", "").split("/")):  # dossier déposé en entier
            dossier = os.path.join(dossier, nom_valide(morceau))
        dossier = resoudre_dans(base, os.path.relpath(dossier, base))
        if "Content-Length" not in self.headers:
            raise Erreur(411, "Taille du fichier inconnue.")
        reste = int(self.headers["Content-Length"])
        if reste < 0:
            raise Erreur(400, "Taille du fichier inconnue.")
        attente = [base, reste]
        with verrou:  # plusieurs envois à la fois : ce qui reste à arriver compte comme déjà pris
            if reste > place(base) - sum(n for b, n in reserves.values() if b == base):
                raise Erreur(507, "Il n'y a plus assez de place sur ce disque.")
            reserves[id(attente)] = attente
        try:
            self.recevoir(q, dossier, nom, attente)
        finally:
            with verrou:
                reserves.pop(id(attente), None)

    def recevoir(self, q, dossier, nom, attente):
        reste = attente[1]
        try:
            os.makedirs(dossier, exist_ok=True)
        except FileExistsError:
            raise Erreur(409, "Un fichier porte déjà le nom de ce dossier.")
        fd, tmp = tempfile.mkstemp(prefix=".envoi-", dir=dossier)
        envois.add(tmp)
        try:
            with os.fdopen(fd, "wb") as f:
                while reste > 0:
                    bloc = self.rfile.read(min(1 << 20, reste))
                    if not bloc:
                        raise ConnectionResetError
                    f.write(bloc)
                    reste -= len(bloc)
                    attente[1] = reste
            os.chmod(tmp, 0o644)
            if q.get("date", "").isdigit():  # garde la date du fichier d'origine
                os.utime(tmp, (time.time(), int(q["date"]) / 1000))
            with verrou:
                arrivee = nom_libre(dossier, nom)
                os.rename(tmp, arrivee)
        except BaseException:
            if os.path.exists(tmp):
                os.remove(tmp)
            raise
        finally:
            envois.discard(tmp)
        self.close_connection = False
        self.json({"nom": os.path.basename(arrivee)})

    def creer_dossier(self, q):
        nom = nom_valide(q["nom"])
        chemin = os.path.join(resoudre(q.get("dossier", "")), nom)
        if os.path.lexists(chemin):
            raise Erreur(409, "Ce nom est déjà pris.")
        os.mkdir(chemin)
        self.json({"ok": True})

    def renommer(self, q):
        ancien = resoudre_element(q["chemin"])[2]
        nouveau = os.path.join(os.path.dirname(ancien), nom_valide(q["nom"]))
        with verrou:
            if os.path.lexists(nouveau) and not os.path.samefile(ancien, nouveau):
                raise Erreur(409, "Ce nom est déjà pris.")
            os.rename(ancien, nouveau)
        self.json({"ok": True})

    def deplacer(self, q):
        _, base, chemin = resoudre_element(q["chemin"])
        _, base_cible, reste = situer(q["vers"])
        cible = resoudre_dans(base_cible, reste)
        if base_cible != base:
            raise Erreur(400, "Pour passer d'un disque à l'autre, copie le fichier depuis le Finder.")
        if not os.path.isdir(cible):
            raise Erreur(404, "Ce dossier n'existe plus.")
        if (cible + "/").startswith(chemin + "/"):
            raise Erreur(400, "Un dossier ne peut pas aller dans lui-même.")
        prefixe = situer(q["chemin"])[0]
        if cible != os.path.dirname(chemin):
            with verrou:
                arrivee = nom_libre(cible, os.path.basename(chemin))
                os.rename(chemin, arrivee)
            chemin = arrivee
        self.json({"chemin": afficher(prefixe, base, chemin)})

    def vider(self, q):
        for e in lister_corbeille()["elements"]:
            shutil.rmtree(case_corbeille(e["id"])[2])
        self.json({"ok": True})

    def miniature(self, q):
        taille = 1800 if q.get("grand") else 360
        self.fichier(vignette(resoudre(q["chemin"]), taille), cache="private, max-age=86400")

    def garder_raccourcis(self, q):
        propre = raccourcis_valides(q["raccourcis"])
        with verrou:
            ecrire_json("raccourcis.json", propre)
        self.json(propre)


class RequetePublique(Requete):
    """Seule partie visible depuis Internet. Aucune route du tableau de bord n'existe ici."""

    server_version = "Partage"
    timeout = 30
    FIXES = {"/partage.css": "partage.css", "/police.woff2": "police.woff2", "/galerie.css": "galerie.css",
             "/galerie.js": "galerie.js"}
    POLITIQUE = "default-src 'none'"

    def page(self, titre, corps, code=200, extra=(), feuille="partage", politique=None):
        page = ("<!DOCTYPE html><html lang=fr><meta charset=utf-8><meta name=viewport content='width=device-width,"
                "initial-scale=1'><meta name=robots content='noindex,nofollow'><title>%s</title>"
                "<link rel=stylesheet href=/%s.css><main>%s</main></html>" % (html.escape(titre), feuille, corps)).encode()
        self.entetes(code, "text/html; charset=utf-8", len(page), [
            ("Cache-Control", "no-store"), ("X-Robots-Tag", "noindex, nofollow"),
            ("Content-Security-Policy", politique or "default-src 'none'; style-src 'self'; font-src 'self'; form-action 'self'; "
                                                     "base-uri 'none'; frame-ancestors 'none'")] + list(extra))
        if self.command != "HEAD":
            self.wfile.write(page)

    def refuser(self):
        self.page("Lien indisponible", "<h1>Ce lien n'est plus disponible</h1><p>Il a expiré, a été supprimé, ou le "
                  "fichier a changé. Un nouveau lien peut être demandé à la personne qui l'a envoyé.</p>", 404)

    def traiter(self, methode):
        self.close_connection = methode != "GET"
        try:
            if self.client_address[0] != "127.0.0.1" or not hote_autorise(self.headers.get("Host", "")):
                self.close_connection = True
                return self.refuser()
            chemin = urlsplit(self.path).path
            if methode == "GET" and chemin in self.FIXES:
                return self.statique(self.FIXES[chemin])
            m = re.match(r"^/p/([A-Za-z0-9_-]{32})(/fichier|/donnees|/selection|/zip|/[pgvt]/\d{1,6})?$", chemin)
            lien = partages.trouver(m.group(1)) if m and methode in ("GET", "POST") else None
            if lien and lien.get("type") == "galerie":
                return self.galerie(lien, methode, chemin[35:])
            reel = lien and partages.fichier(lien)
            if not reel:
                return self.refuser()
            base = "/p/" + m.group(1)
            if m.group(2) not in (None, "/fichier"):
                return self.refuser()
            if m.group(2) and methode == "GET":
                acces = re.search(r"(?:^|;\s*)partage=([\w-]+)", self.headers.get("Cookie", ""))
                if not partages.admis(lien, acces.group(1) if acces else ""):
                    return self.rediriger(base)
                if not re.match(r"^bytes=(?!0-)", self.headers.get("Range", "")):
                    partages.compter(lien)
                return self.fichier(reel, True, "no-store", lambda: lien in partages.liens and partages.valable(lien))
            if m.group(2):
                return self.refuser()
            erreur = ""
            if methode == "POST":
                longueur = int(self.headers.get("Content-Length") or 0)
                if not 0 < longueur <= 500:
                    return self.refuser()
                if partages.bloque(lien):
                    return self.formulaire(lien, "Trop d'essais. Nouvel essai possible dans un quart d'heure.", 429)
                saisi = parse_qs(self.rfile.read(longueur).decode("utf-8", "replace")).get("motdepasse", [""])[0]
                acces = partages.entrer(lien, saisi)
                if acces:
                    return self.rediriger(base + "/fichier", [("Set-Cookie", "partage=%s; HttpOnly; Secure; SameSite=Strict; "
                                                               "Path=%s; Max-Age=%d" % (acces, base, ACCES_PARTAGE))])
                erreur = "Ce mot de passe n'est pas le bon."
            return self.formulaire(lien, erreur, 403 if erreur else 200)
        except (BrokenPipeError, ConnectionResetError, socket.timeout):
            self.close_connection = True
        except Exception as e:
            print("Partage, requête en échec :", type(e).__name__, flush=True)
            self.close_connection = True

    # --- galeries

    def galerie(self, lien, methode, suite):
        base = "/p/" + lien["jeton"]
        acces = re.search(r"(?:^|;\s*)partage=([\w-]+)", self.headers.get("Cookie", ""))
        if not partages.admis(lien, acces.group(1) if acces else ""):
            if suite:
                return self.page("Accès expiré", "<h1>Saisissez à nouveau le mot de passe</h1>", 401)
            if methode == "GET":
                return self.entree(lien, "", 200)
            longueur = int(self.headers.get("Content-Length") or 0)
            if not 0 < longueur <= 500:
                return self.refuser()
            if partages.bloque(lien):
                return self.entree(lien, "Trop d'essais. Nouvel essai possible dans un quart d'heure.", 429)
            saisi = parse_qs(self.rfile.read(longueur).decode("utf-8", "replace")).get("motdepasse", [""])[0]
            acces = partages.entrer(lien, saisi)
            if not acces:
                return self.entree(lien, "Ce mot de passe n'est pas le bon.", 403)
            # Lax : le lien reste ouvert quand on y revient depuis un mail. Un autre site ne peut toujours rien envoyer.
            return self.rediriger(base, [("Set-Cookie", "partage=%s; HttpOnly; Secure; SameSite=Lax; Path=%s; Max-Age=%d"
                                          % (acces, base, ACCES_GALERIE))])
        if methode == "POST":
            if suite != "/selection" or not lien["favoris"] or self.headers.get("X-Galerie") != "1":
                return self.rediriger(base) if not suite else self.refuser()
            longueur = int(self.headers.get("Content-Length") or 0)
            if not 0 < longueur <= 40000:
                return self.refuser()
            try:
                galeries.recevoir(lien, json.loads(self.rfile.read(longueur).decode("utf-8")))
            except Erreur as e:
                return self.json({"erreur": e.message}, e.code)
            except (ValueError, AttributeError):
                return self.json({"erreur": "Sélection illisible."}, 400)
            return self.json({"ok": True})
        if not suite:
            return self.page(lien["nom"], "<noscript><p>Activez JavaScript pour voir cette galerie.</p></noscript>"
                             "<script src=/galerie.js></script>", feuille="galerie", politique=(
                                 "default-src 'none'; style-src 'self'; font-src 'self'; script-src 'self'; img-src 'self' blob:; "
                                 "media-src 'self'; connect-src 'self'; form-action 'none'; base-uri 'none'; frame-ancestors 'none'"))
        if suite == "/donnees":
            return self.json(galeries.donnees(lien))
        if suite == "/zip":
            return self.zip(lien)
        if suite[1:2] not in ("p", "g", "v", "t") or suite[2:3] != "/":
            return self.refuser()
        sorte, photo = suite[1], galeries.photo(lien, int(suite[3:]))
        try:
            if not photo:
                raise Erreur(404, "")
            continuer = lambda: lien in partages.liens and partages.valable(lien)
            if sorte in "pg":
                return self.fichier(galeries.vue(lien, photo, PETIT if sorte == "p" else GRAND), False, "private, max-age=86400")
            if sorte == "v":
                reel = galeries.film(photo) and galeries.fichier(lien, photo)
                if not reel:
                    raise Erreur(404, "")
                return self.fichier(reel, False, "private, no-cache", continuer)
            if lien["telecharger"] == "non":
                raise Erreur(403, "")
            reel, nom = self.a_telecharger(lien, photo)
            if not re.match(r"^bytes=(?!0-)", self.headers.get("Range", "")):
                self.recu(lien)
            return self.fichier(reel, True, "no-store", continuer, nom)
        except Erreur as e:
            return self.entetes(e.code, "text/plain", 0, [("Cache-Control", "no-store")])

    def a_telecharger(self, lien, photo):
        """(chemin réel, nom proposé) : l'original, ou la version web sans métadonnées."""
        nom = os.path.basename(photo["r"])
        if lien["telecharger"] == "original" or galeries.film(photo):
            reel = galeries.fichier(lien, photo)
            if not reel:
                raise Erreur(404, "")
            return reel, nom
        return galeries.vue(lien, photo, GRAND), os.path.splitext(nom)[0] + ".jpg"

    def recu(self, lien):
        with partages.verrou:
            lien["recus"] += 1
            partages.garder()

    def zip(self, lien):
        choix = parse_qs(urlsplit(self.path).query).get("photos", [""])[0]
        voulues = {int(n) for n in choix.split(",") if re.match(r"^\d{1,6}$", n)}
        photos = [p for p in galeries.contenu(lien["id"])["photos"] if p.get("pret") is not False and (not choix or p["i"] in voulues)]
        if lien["telecharger"] == "non" or not photos:
            return self.refuser()
        if not galeries.zips.acquire(blocking=False):
            return self.page("Un instant", "<h1>Trois téléchargements sont déjà en cours</h1><p>Réessayez dans quelques minutes.</p>", 503)
        try:
            self.recu(lien)
            self.close_connection = True
            self.send_response(200)
            for cle, valeur in (("Content-Type", "application/zip"), ("Transfer-Encoding", "chunked"), ("Cache-Control", "no-store"),
                                ("X-Content-Type-Options", "nosniff"), ("Referrer-Policy", "no-referrer"), ("Connection", "close"),
                                ("Content-Disposition", "attachment; filename*=UTF-8''%s.zip" % quote(re.sub(r"[/:\\\\]", "-", lien["nom"]), safe=""))):
                self.send_header(cle, valeur)
            self.end_headers()
            sortie, pris = Decoupe(self.wfile), set()
            with zipfile.ZipFile(sortie, "w", zipfile.ZIP_STORED, allowZip64=True) as z:
                for p in photos:
                    if not partages.valable(lien) or lien not in partages.liens:
                        raise ConnectionResetError  # galerie fermée entre-temps
                    try:
                        reel, nom = self.a_telecharger(lien, p)
                    except Erreur:
                        continue  # photo retirée du disque depuis
                    nom = os.path.join(os.path.dirname(p["r"]), nom)
                    tige, ext, n = os.path.splitext(nom)[0], os.path.splitext(nom)[1], 2
                    while nom.lower() in pris:
                        nom, n = "%s (%d)%s" % (tige, n, ext), n + 1
                    pris.add(nom.lower())
                    info = zipfile.ZipInfo(nom.encode("utf-8", "replace").decode("utf-8"),
                                           max((1980, 1, 1, 0, 0, 0), time.localtime(p["m"] // 10 ** 9)[:6]))
                    info.external_attr = 0o644 << 16
                    info.file_size = os.path.getsize(reel)
                    with open(reel, "rb") as f, z.open(info, "w") as d:
                        shutil.copyfileobj(f, d, 1 << 17)
            sortie.fin()
        finally:
            galeries.zips.release()

    def entree(self, lien, erreur, code):
        self.page(lien["nom"], "%s<h1>%s</h1>%s<form method=post><label for=m>Mot de passe</label><input id=m name=motdepasse "
                  "autocomplete=off autocapitalize=characters spellcheck=false maxlength=40 required autofocus>%s"
                  "<button>Voir les photos</button></form><p class=fin>Disponible jusqu'au %s</p>"
                  % ("<p class=doux>%s</p>" % html.escape(lien["marque"]) if lien["marque"] else "", html.escape(lien["nom"]),
                     "<p>%s</p>" % html.escape(lien["sous_titre"]) if lien["sous_titre"] else "",
                     "<p class=erreur role=alert>%s</p>" % erreur if erreur else "",
                     time.strftime("%d/%m/%Y", time.localtime(lien["fin"]))), code)

    def formulaire(self, lien, erreur, code):
        jour = time.strftime("%d/%m/%Y à %H:%M", time.localtime(lien["fin"]))
        self.page(lien["nom"], "<p class=doux>Fichier partagé</p><h1>%s</h1><p>%s. Disponible jusqu'au %s.</p>"
                  "<form method=post><label for=m>Mot de passe</label><input id=m name=motdepasse autocomplete=off "
                  "autocapitalize=characters spellcheck=false maxlength=40 required autofocus>%s"
                  "<button>Télécharger</button></form>"
                  % (html.escape(lien["nom"]), taille_lisible(lien["taille"]), jour,
                     "<p class=erreur role=alert>%s</p>" % erreur if erreur else ""), code)

    def rediriger(self, vers, extra=()):
        self.entetes(303, "text/plain", 0, [("Location", vers), ("Cache-Control", "no-store")] + list(extra))

    def do_DELETE(self):
        self.traiter("DELETE")

    do_HEAD = do_PATCH = do_OPTIONS = do_DELETE


def taille_lisible(o):
    for u in ("o", "Ko", "Mo", "Go"):
        if o < 1000 or u == "Go":
            return ("%.1f %s" % (o, u)).replace(".0 ", " ").replace(".", ",")
        o /= 1000


ROUTES = {
    ("POST", "/api/deconnexion"): Requete.deconnexion,
    ("GET", "/api/etat"): Requete.etat,
    ("GET", "/api/fichiers"): lambda s, q: s.json(lister(q.get("chemin", ""))),
    ("GET", "/api/recherche"): lambda s, q: s.json(chercher(q["q"])),
    ("GET", "/api/fichier"): lambda s, q: s.fichier(resoudre(q["chemin"]), bool(q.get("dl"))),
    ("GET", "/api/miniature"): Requete.miniature,
    ("PUT", "/api/fichier"): Requete.envoyer,
    ("POST", "/api/dossier"): Requete.creer_dossier,
    ("POST", "/api/renommer"): Requete.renommer,
    ("GET", "/api/place"): lambda s, q: s.json({"libre": place(situer(q.get("dossier", ""))[1])}),
    ("GET", "/api/wifi"): Requete.wifi,
    ("GET", "/api/internet"): Requete.internet,
    ("POST", "/api/internet"): Requete.tester_internet,
    ("GET", "/api/debit"): Requete.debit_recu,
    ("PUT", "/api/debit"): Requete.debit_envoi,
    ("POST", "/api/temoin"): Requete.regler_temoin,
    ("GET", "/api/partages"): lambda s, q: s.json(partages.etat()),
    ("POST", "/api/partages/activer"): Requete.activer_partages,
    ("POST", "/api/partages/creer"): lambda s, q: s.json(partages.creer(q["chemin"], q["jours"])),
    ("POST", "/api/partages/supprimer"): Requete.supprimer_partage,
    ("GET", "/api/galeries"): lambda s, q: s.json(galeries.etat()),
    ("GET", "/api/galeries/detail"): lambda s, q: s.json(galeries.detail(q["id"])),
    ("POST", "/api/galeries/creer"): lambda s, q: s.json(galeries.creer(q)),
    ("POST", "/api/galeries/modifier"): lambda s, q: s.json(galeries.modifier(q)),
    ("POST", "/api/galeries/motdepasse"): lambda s, q: s.json(galeries.changer_mdp(q)),
    ("POST", "/api/galeries/actualiser"): lambda s, q: s.json(galeries.actualiser(q)),
    ("POST", "/api/galeries/selection/supprimer"): lambda s, q: s.json(galeries.oublier_selection(q)),
    ("POST", "/api/galeries/supprimer"): Requete.supprimer_galerie,
    ("POST", "/api/push/etat"): Requete.push_etat,
    ("POST", "/api/push/abonner"): Requete.push_abonner,
    ("POST", "/api/push/retirer"): Requete.push_retirer,
    ("POST", "/api/push/tester"): Requete.push_tester,
    ("POST", "/api/maj/autoriser"): Requete.autoriser_maj,
    ("PUT", "/api/maj"): Requete.recevoir_maj,
    ("POST", "/api/maj/chercher"): Requete.chercher_maj,
    ("POST", "/api/maj/installer"): Requete.installer_maj,
    ("POST", "/api/maj/revenir"): Requete.revenir_maj,
    ("GET", "/api/disques"): lambda s, q: s.json(etat_disques()),
    ("POST", "/api/disques/ajouter"): lambda s, q: s.json(ajouter_disque(q["nom"])),
    ("POST", "/api/disques/interne"): lambda s, q: s.json(ajouter_interne()),
    ("POST", "/api/disques/ignorer"): lambda s, q: s.json(ignorer_disque(q["nom"])),
    ("POST", "/api/disques/retirer"): lambda s, q: s.json(retirer_disque(q["nom"])),
    ("POST", "/api/disques/ejecter"): lambda s, q: s.json(ejecter_disque(q["nom"])),
    ("POST", "/api/deplacer"): Requete.deplacer,
    ("POST", "/api/jeter"): lambda s, q: s.json(jeter(q["chemin"])),
    ("GET", "/api/corbeille"): lambda s, q: s.json(lister_corbeille()),
    ("POST", "/api/restaurer"): lambda s, q: s.json(restaurer(q["id"])),
    ("POST", "/api/vider"): Requete.vider,
    ("GET", "/api/raccourcis"): lambda s, q: s.json(lire_json("raccourcis.json", [])),
    ("POST", "/api/raccourcis"): Requete.garder_raccourcis,
}


# ---------------------------------------------------------------- configuration

def port_libre():
    for port in range(8080, 8100):
        with socket.socket() as s:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                s.bind(("", port))
                return port
            except OSError:
                continue
    sys.exit("Aucun port libre entre 8080 et 8099.")


def configurer():
    disques = [os.path.join(VOLUMES, n) for n in sorted(os.listdir(VOLUMES))
               if n[0] != "." and not os.path.islink(os.path.join(VOLUMES, n))]
    print("\nQuel disque veux-tu partager ?")
    for i, d in enumerate(disques, 1):
        print("  %d. %s" % (i, os.path.basename(d)))
    print("  Tu peux aussi glisser un dossier précis dans cette fenêtre.")
    while True:
        rep = input("Numéro ou dossier : ").strip()
        if rep.isdigit() and 1 <= int(rep) <= len(disques):
            choix = disques[int(rep) - 1]
        else:
            choix = os.path.expanduser(re.sub(r"\\(.)", r"\1", rep.strip("'\"")))
        if os.path.isabs(choix) and os.path.isdir(choix) and os.path.realpath(choix) != "/":
            break
        print("Je ne trouve pas ce dossier, réessaie.")
    while True:
        mdp = getpass.getpass("Choisis un mot de passe (10 caractères minimum, invisible) : ")
        if len(mdp) < 10:
            print("Trop court.")
        elif getpass.getpass("Encore une fois : ") != mdp:
            print("Les deux ne correspondent pas.")
        else:
            break
    sel = secrets.token_hex(16)
    ancienne = config()  # le port et le mode sécurisé survivent à une reconfiguration
    if volume_de(os.path.realpath(choix)) in [volume_de(a["chemin"]) for a in ancienne.get("autres", [])]:
        ancienne = dict(ancienne, autres=[a for a in ancienne["autres"]
                                          if volume_de(a["chemin"]) != volume_de(os.path.realpath(choix))])
    ecrire_json("config.json", dict(ancienne, racine=os.path.realpath(choix), racine_nom=None, racine_uuid=None, sel=sel, hache=hacher(mdp, sel),
                                    port=ancienne.get("port") or port_libre()))
    ecrire_json("sessions.json", {})
    ecrire_json("push-abonnes.json", [])  # nouveau mot de passe : chaque appareil devra se réabonner
    print("Configuration enregistrée.")


class Serveur(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 64

    def handle_error(self, request, client_address):
        if not isinstance(sys.exc_info()[1], (ConnectionError, socket.timeout)):
            super().handle_error(request, client_address)


class ServeurPublic(Serveur):
    """Soixante connexions au plus : au-delà, les suivantes sont refusées sans gêner le NAS."""

    def __init__(self, *a):
        self.places = threading.BoundedSemaphore(60)
        super().__init__(*a)

    def process_request(self, request, client_address):
        if not self.places.acquire(blocking=False):
            self.shutdown_request(request)
            return
        super().process_request(request, client_address)

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self.places.release()


if __name__ == "__main__":
    if "--essai" in sys.argv:
        sessions = Sessions()
        Serveur(("127.0.0.1", int(sys.argv[sys.argv.index("--essai") + 1])), Requete).serve_forever()
    elif "--executable" in sys.argv:
        print(executable())
    elif "--securiser" in sys.argv:
        ecrire_json("config.json", dict(config(), prive=True, https=sys.argv[sys.argv.index("--securiser") + 1]))
    elif "--interne" in sys.argv:
        ecrire_json("config.json", dict(config(), interne=sys.argv[sys.argv.index("--interne") + 1]))
    elif "--ouvrir" in sys.argv:
        ecrire_json("config.json", dict(config(), prive=False))
    elif "--configurer" in sys.argv:
        try:
            configurer()
        except (KeyboardInterrupt, EOFError):
            sys.exit("\nConfiguration annulée.")
    else:
        if not config().get("racine"):
            sys.exit("Lance d'abord : python3 serveur.py --configurer")
        sessions, push, mesures, nouveautes = Sessions(), Push(), Mesures(), Nouveautes()
        rythme = [float(v) for v in os.environ.get("MON_NAS_VEILLE", "60 180").split()]
        connexion = None
        veille = Veille(*rythme)
        connexion = Connexion(rythme[0])
        GardienWifi(rythme[0] / 6)
        galeries = Galeries()
        partages = Partages()
        for l in partages.liens:
            if l.get("type") == "galerie" and any("pret" not in p for p in galeries.contenu(l["id"])["photos"]):
                galeries.preparer(l)
        threading.Thread(target=nettoyer_cache, daemon=True).start()
        threading.Thread(target=verifier_acces, daemon=True).start()
        try:  # bloque la mise en veille sur secteur tant que le serveur tourne
            subprocess.Popen(["caffeinate", "-i", "-s", "-w", str(os.getpid())])
        except OSError:
            print("caffeinate est introuvable : la mise en veille n'est pas bloquée.", flush=True)
        print("Mon NAS écoute sur le port %d" % config()["port"], flush=True)
        Serveur(("127.0.0.1" if config().get("prive") else "0.0.0.0", config()["port"]), Requete).serve_forever()
