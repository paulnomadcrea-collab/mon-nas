#!/usr/bin/env python3
"""Mon NAS : tableau de bord et explorateur de fichiers pour un Mac utilisé comme NAS.

Python standard uniquement (3.7 ou plus récent), aucune dépendance.
    python3 serveur.py --configurer   choisir le dossier et le mot de passe
    python3 serveur.py                démarrer le serveur
"""
import base64
import errno
import getpass
import hashlib
import hmac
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

VERSION = "2.1"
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
    if r.returncode:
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
envois = set()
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
        for _ in range(40):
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
    try:
        p = subprocess.run(["curl", "-q", "-fsS", "--proto", "=https", "--tlsv1.2", "--connect-timeout", "10",
                            "--max-time", "90", "--max-filesize", str(maximum), DEPOT + chemin],
                           stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=100)
    except (OSError, subprocess.SubprocessError):
        return None
    return p.stdout if p.returncode == 0 and len(p.stdout) <= maximum else None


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


def installer_annonce(code):
    annonce = nouveautes.annonce
    if not annonce:
        raise Erreur(404, "Il n'y a pas de nouvelle version à installer.")
    corps = telecharger("versions/mon-nas-%s.zip" % annonce["version"], TAILLE_MAJ)
    if corps is None:
        raise Erreur(502, "Le téléchargement depuis GitHub a échoué. Réessaie plus tard.")
    saisi = re.sub(r"[^A-Z2-7]", "", str(code).upper())
    if not hmac.compare_digest(saisi.encode(), code_controle(corps).encode()):
        print("%s Code de contrôle refusé pour la version %s" % (
            time.strftime("%Y-%m-%d %H:%M"), annonce["version"]), flush=True)
        raise Erreur(403, "Le code ne correspond pas à cette version. Rien n'a été installé. "
                          "Si tu l'as bien copié, n'insiste pas et demande à Claude de vérifier le dépôt.")
    return mettre_a_jour(corps, False, annonce["version"])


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
STATIQUES = {"/": "index.html", "/app.js": "app.js", "/style.css": "style.css", "/relief.webp": "relief.webp", "/police.woff2": "police.woff2",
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
        self.entetes(200, type_, len(corps), [
            ("Cache-Control", "no-cache"),
            ("Content-Security-Policy", "default-src 'self'; img-src 'self' data: blob:; "
                                        "object-src 'none'; base-uri 'none'; form-action 'self'")])
        self.wfile.write(corps)

    def fichier(self, chemin, telecharger=False, cache="private, no-cache"):
        try:
            f = open(chemin, "rb")
        except IsADirectoryError:
            raise Erreur(400, "C'est un dossier.")
        with f:
            taille = os.fstat(f.fileno()).st_size
            nom = os.path.basename(chemin)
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
                if not bloc:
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
            self.json({"erreur": e.message}, e.code)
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
            print("%s Mot de passe refusé pour %s" % (time.strftime("%Y-%m-%d %H:%M"), ip), flush=True)
            raise Erreur(403, "Mot de passe incorrect.")
        return ip

    def connexion(self):
        ip = self.verifier_mdp(str(self.corps().get("motdepasse", "")))
        self.close_connection = False
        self.json({"ok": True}, extra=[self.cookie(sessions.ouvrir(ip), DUREE_SESSION)])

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
        self.json(mettre_a_jour(corps, "json" in self.headers.get("Content-Type", "")))

    def chercher_maj(self, q):
        if time.time() - nouveautes.dernier > 10 and not nouveautes.chercher():
            raise Erreur(502, "GitHub ne répond pas ou l'annonce est illisible. Réessaie plus tard.")
        self.json({"maj": nouveautes.annonce})

    def installer_maj(self, q):
        self.controler_maj()
        self.json(installer_annonce(q["code"]))

    def revenir_maj(self, q):
        self.controler_maj()
        self.json(revenir())

    def deconnexion(self, q):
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
        if reste > place(base):
            raise Erreur(507, "Il n'y a plus assez de place sur ce disque.")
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
    print("Configuration enregistrée.")


class Serveur(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 64

    def handle_error(self, request, client_address):
        if not isinstance(sys.exc_info()[1], (ConnectionError, socket.timeout)):
            super().handle_error(request, client_address)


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
        sessions, mesures, nouveautes = Sessions(), Mesures(), Nouveautes()
        threading.Thread(target=nettoyer_cache, daemon=True).start()
        threading.Thread(target=verifier_acces, daemon=True).start()
        try:  # bloque la mise en veille sur secteur tant que le serveur tourne
            subprocess.Popen(["caffeinate", "-i", "-s", "-w", str(os.getpid())])
        except OSError:
            print("caffeinate est introuvable : la mise en veille n'est pas bloquée.", flush=True)
        print("Mon NAS écoute sur le port %d" % config()["port"], flush=True)
        Serveur(("127.0.0.1" if config().get("prive") else "0.0.0.0", config()["port"]), Requete).serve_forever()
