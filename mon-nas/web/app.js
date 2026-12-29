"use strict";
const $app = document.getElementById("app");
const SVG = "http://www.w3.org/2000/svg";

// ---------- petits outils

function el(tag, props = {}, ...enfants) {
  const svg = ["svg", "path", "circle", "line", "text"].includes(tag);
  const n = svg ? document.createElementNS(SVG, tag) : document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (v == null || v === false) continue;
    if (k.startsWith("on")) n.addEventListener(k.slice(2), v);
    else n.setAttribute(k, v === true ? "" : v);
  }
  n.append(...enfants.flat(3).filter(e => e != null && e !== false));
  return n;
}
const TRACES = {
  dossiers: "M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z",
  disque: "M5 4h14l2 10v6H3v-6zM3 14h18M17 17v.01",
  mobile: "M8 3h8a1 1 0 0 1 1 1v16a1 1 0 0 1-1 1H8a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1zM11 18h2",
  finder: "M4 5h16v11H4zM9 20h6M12 16v4", sortie: "M14 4h4a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2h-4M10 8l-4 4 4 4M6 12h9",
  cpu: "M7 7h10v10H7zM10 3v4M14 3v4M10 17v4M14 17v4M3 10h4M3 14h4M17 10h4M17 14h4", ram: "M3 8h18v8H3zM7 16v3M12 16v3M17 16v3M8 11v2M12 11v2M16 11v2",
  reseau: "M4 9a12 12 0 0 1 16 0M7 12.5a8 8 0 0 1 10 0M10 16a3.5 3.5 0 0 1 4 0M12 19v.01", batterie: "M3 8h15v8H3zM21 11v2M6 11v2M9 11v2M12 11v2",
  cloche: "M6 16v-5a6 6 0 0 1 12 0v5l2 2H4zM10 21h4",
  lien: "M10 14a4 4 0 0 0 6 .4l3-3a4 4 0 0 0-5.7-5.7l-1.5 1.5M14 10a4 4 0 0 0-6-.4l-3 3a4 4 0 0 0 5.7 5.7l1.5-1.5", copier: "M9 9h11v11H9zM5 15H4V4h11v1",
  fleche: "M8 16l8-8M9 8h7v7", dossier: "M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z",
  plus: "M12 5v14M5 12h14", croix: "M6 6l12 12M18 6L6 18", points: "M12 5v.01M12 12v.01M12 19v.01",
  envoi: "M12 16V5M7 10l5-5 5 5M5 19h14", grille: "M4 4h6v6H4zM14 4h6v6h-6zM4 14h6v6H4zM14 14h6v6h-6z",
  liste: "M4 6h16M4 12h16M4 18h16", corbeille: "M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13", telecharger: "M12 4v11M7 10l5 5 5-5M5 20h14",
  crayon: "M4 20l1-4L16 5l3 3L8 19z", gauche: "M15 5l-7 7 7 7", droite: "M9 5l7 7-7 7", alerte: "M12 4l9 16H3zM12 10v4M12 17v.01",
  image: "M4 5h16v14H4zM4 16l5-5 4 4 2-2 5 5M15 9v.01", video: "M4 6h11v12H4zM15 11l5-3v8l-5-3",
  son: "M9 18V6l10-2v12M9 18a2.5 2.5 0 1 1-5 0 2.5 2.5 0 0 1 5 0M19 16a2.5 2.5 0 1 1-5 0 2.5 2.5 0 0 1 5 0",
  pdf: "M6 3h8l4 4v14H6zM14 3v4h4M9 12h6M9 16h6", fichier: "M6 3h8l4 4v14H6zM14 3v4h4", retour: "M9 7L4 12l5 5M4 12h11a5 5 0 0 1 5 5",
};
const icone = nom => el("svg", {class: "i", viewBox: "0 0 24 24", "aria-hidden": "true"}, el("path", {d: TRACES[nom]}));
const iconeDossier = () => icone("dossier");
const bouton = (ico, libelle, action, classe = "", props = {}) =>
  el("button", {type: "button", class: "bt " + classe, onclick: action, "aria-label": libelle, title: libelle, ...props}, icone(ico), el("span", {}, libelle));
const boutonIcone = (ico, libelle, action, classe = "") =>
  el("button", {type: "button", class: "bt " + classe, onclick: action, "aria-label": libelle, title: libelle}, icone(ico));

function taille(o) {
  if (o == null) return "";
  const u = ["o", "Ko", "Mo", "Go", "To"];
  let i = 0;
  while (o >= 1000 && i < 4) { o /= 1000; i++; }
  return o.toLocaleString("fr-FR", {maximumFractionDigits: i > 2 && o < 100 ? 1 : 0}) + " " + u[i];
}
const decoupe = t => { const i = t.lastIndexOf(" "); return [t.slice(0, i), t.slice(i + 1)]; };
const memoire = o => (o / 1024 ** 3).toLocaleString("fr-FR", {maximumFractionDigits: 1}) + " Go";
const jour = s => new Date(s * 1000).toLocaleDateString("fr-FR", {day: "numeric", month: "short", year: "numeric"});
function duree(s) {
  const j = Math.floor(s / 86400), h = Math.floor(s % 86400 / 3600), m = Math.floor(s % 3600 / 60);
  return j ? `${j} j ${h} h` : h ? `${h} h ${m} min` : `${m} min`;
}
const memo = {
  lire(k, d) { try { return localStorage.getItem(k) || d; } catch { return d; } },
  ecrire(k, v) { try { localStorage.setItem(k, v); } catch { /* navigation privée */ } },
};

async function api(chemin, corps) {
  let r;
  try {
    r = await fetch("/api/" + chemin, corps === undefined ? {} :
      {method: "POST", headers: {"X-Mon-NAS": "1", "Content-Type": "application/json"}, body: JSON.stringify(corps)});
  } catch { throw new Error("Le NAS ne répond pas."); }
  const v = await r.json().catch(() => ({}));
  if (r.status === 401 && chemin !== "connexion") { pageConnexion(); throw new Error(""); }
  if (!r.ok) throw Object.assign(new Error(v.erreur || "Quelque chose n'a pas marché."), {lien: v.lien});
  return v;
}
const urlFichier = (c, dl) => `/api/fichier?chemin=${encodeURIComponent(c)}${dl ? "&dl=1" : ""}`;
const urlMini = (e, grand) => `/api/miniature?chemin=${encodeURIComponent(e.chemin)}&m=${e.modifie}${grand ? "&grand=1" : ""}`;
const lien = c => "#/fichiers/" + c.split("/").map(encodeURIComponent).join("/");

function message(texte, action, libelle, duree) {
  if (!texte) return;
  const m = el("div", {class: "message"}, el("span", {}, texte),
    action && el("button", {type: "button", class: "bt", onclick() { m.remove(); action(); }}, libelle),
    boutonIcone("croix", "Fermer ce message", () => m.remove(), "fermer"));
  document.getElementById("messages").append(m);
  setTimeout(() => m.remove(), duree || (action ? 9000 : 5000));
  return m;
}
const surMobile = () => matchMedia("(max-width:760px)").matches;

// Une action a échoué. Le détail va dans les notifications ; sur mobile, seul un rappel court s'affiche.
let rappel = null;
function signaler(texte) {
  if (!texte) return;
  centre.noter(texte);
  if (!surMobile()) { message(texte, null, null, 8000); return; }
  if (rappel) rappel.remove();
  rappel = message("Action non terminée", () => centre.ouvrir(), "Détails", 4000);
}
const essayer = f => async (...a) => { try { await f(...a); } catch (e) { signaler(e.message); } };

function dialogue(titre, contenu, classe = "") {
  const d = el("dialog", {class: classe, "aria-label": titre}, contenu);
  d.addEventListener("close", () => d.remove());
  d.addEventListener("click", e => { if (e.target === d) d.close(); });
  document.body.append(d);
  d.showModal();
  return d;
}
function formulaire(titre, champs, libelle, action) {
  const erreur = el("p", {class: "erreur", role: "alert"});
  const entrees = champs.map(c => el("input", {class: "champ", name: c.nom, value: c.valeur || "", placeholder: c.exemple, required: true, autocomplete: "off", autocapitalize: c.brut ? "none" : null}));
  const d = dialogue(titre, el("form", {async onsubmit(e) {
    e.preventDefault();
    try { await action(...entrees.map(i => i.value.trim())); d.close(); } catch (x) { erreur.textContent = x.message; }
  }}, el("h2", {}, titre), champs.map((c, i) => el("label", {}, c.libelle, entrees[i])), erreur,
  el("div", {class: "actions"}, el("button", {type: "button", class: "bt", onclick: () => d.close()}, "Annuler"), el("button", {class: "bt plein"}, libelle))));
  entrees[0].focus();
  const point = entrees[0].value.lastIndexOf(".");
  entrees[0].setSelectionRange(0, point > 0 && !champs[0].dossier ? point : entrees[0].value.length);
}

// ---------- connexion

function pageConnexion() {
  arreterSuivi();
  document.querySelectorAll("dialog").forEach(d => d.close());
  const erreur = el("p", {class: "erreur", role: "alert"});
  const mdp = el("input", {class: "champ", type: "password", autocomplete: "current-password", required: true, "aria-label": "Mot de passe", placeholder: "Mot de passe"});
  const go = el("button", {class: "bt plein"}, "Se connecter");
  $app.replaceChildren(el("div", {class: "entree"}, el("img", {class: "fond", src: "/relief.webp", alt: ""}), el("form", {async onsubmit(e) {
    e.preventDefault();
    go.disabled = true;
    try { await api("connexion", {motdepasse: mdp.value}); router(); }
    catch (x) { erreur.textContent = x.message; mdp.select(); }
    go.disabled = false;
  }}, el("h1", {}, "Mon NAS"), el("p", {class: "doux"}, "Tes photos, rushes et dossiers, où que tu sois."), mdp, erreur, go)));
  mdp.focus();
}

// ---------- cadre commun

function cadre(vue, contenu) {
  const onglet = (id, href, ico, nom) => el("a", {class: "onglet", href, "aria-label": nom, "aria-current": vue === id ? "page" : null}, icone(ico), el("span", {}, nom));
  $app.replaceChildren(
    el("header", {class: "barre"},
      el("a", {class: "marque", href: "#/", "aria-label": "Mon NAS, accueil"}, el("img", {src: "/icone.png", alt: ""}), el("span", {}, "Mon NAS")),
      el("nav", {class: "onglets", "aria-label": "Navigation"},
        onglet("accueil", "#/", "grille", "Tableau de bord"), onglet("fichiers", "#/fichiers", "dossiers", "Fichiers"), onglet("galeries", "#/galeries", "image", "Galeries"), onglet("corbeille", "#/corbeille", "corbeille", "Corbeille")),
      el("div", {class: "a-droite"}, centre.bouton(), boutonIcone("sortie", "Se déconnecter", essayer(async () => { await api("deconnexion", {}); centre.oublier(); pousser.couper(false).catch(() => {}); pageConnexion(); }), "rond"))),
    el("main", {class: vue}, contenu));
  if (vue !== "accueil") centre.relever();
}

// ---------- notifications sur l'écran verrouillé

const pousser = (() => {
  const possible = () => isSecureContext && "serviceWorker" in navigator && "PushManager" in window && "Notification" in window;
  const iphone = /iPhone|iPad/.test(navigator.userAgent) || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
  const GENRES = [["alertes", "Problèmes", "disque débranché ou plein, coupure de courant, batterie"], ["securite", "Sécurité", "connexions, essais ratés, fichiers partagés téléchargés"], ["nouveautes", "Nouveautés", "sélection d'un client, disque à ajouter, mise à jour"]];
  const abonnement = async () => { const e = await navigator.serviceWorker.getRegistration("/"); return e ? e.pushManager.getSubscription() : null; };
  const envoyerA = (a, genres) => api("push/abonner", {abonnement: a.toJSON(), genres});

  async function activer() {
    if (await Notification.requestPermission() !== "granted") throw new Error("Tu as refusé les notifications. Autorise-les pour Mon NAS dans les réglages de ton appareil, puis réessaie.");
    await navigator.serviceWorker.register("/sw.js");
    const e = await navigator.serviceWorker.ready, {cle} = await api("push/etat", {});
    const octets = Uint8Array.from(atob(cle.replace(/-/g, "+").replace(/_/g, "/")), c => c.charCodeAt(0));
    let a = await e.pushManager.getSubscription();
    if (a) await a.unsubscribe();  // la clé du NAS a pu changer
    a = await e.pushManager.subscribe({userVisibleOnly: true, applicationServerKey: octets});
    await envoyerA(a, GENRES.map(g => g[0]));
    memo.ecrire("push", "oui");
  }
  async function couper(serveur = true) {
    memo.ecrire("push", "");
    if (!possible()) return;
    const a = await abonnement();
    if (a) { if (serveur) await api("push/retirer", {url: a.endpoint}).catch(() => {}); await a.unsubscribe(); }
  }

  function bloc() {
    const boite = el("section", {class: "pousser"});
    const erreur = el("p", {class: "erreur", role: "alert"});
    const agir = f => async ev => {
      const b = ev.currentTarget;
      b.disabled = true;
      erreur.textContent = "";
      try { await f(); } catch (e) { erreur.textContent = e.message; }
      b.disabled = false;
    };
    const bt = (t, f, c = "cadre") => el("button", {type: "button", class: "bt " + c, onclick: agir(f)}, t);
    const aide = t => boite.replaceChildren(el("h3", {}, "Sur cet appareil"), el("p", {class: "passe"}, t));
    async function dessiner() {
      if (!isSecureContext) return aide("Pour recevoir des notifications, ouvre Mon NAS avec son adresse en https.");
      if (!possible()) return aide(iphone ? "Pour recevoir des notifications sur l'écran verrouillé, ajoute Mon NAS à l'écran d'accueil (Partager, puis Sur l'écran d'accueil), ouvre-le depuis son icône et reviens ici. Il faut iOS 16.4 ou plus récent."
        : "Cette fenêtre ne peut pas recevoir de notifications en arrière-plan. Active-les depuis Safari ou Chrome.");
      let genres = null, a = null;
      try { a = await abonnement(); if (a) genres = (await api("push/etat", {url: a.endpoint})).genres; } catch (e) { return aide(e.message || "Reconnecte-toi."); }
      if (!genres) return boite.replaceChildren(el("h3", {}, "Sur cet appareil"), el("div", {class: "passe colonne"}, el("p", {}, "Être prévenu sur l'écran verrouillé quand un disque se débranche, que le courant est coupé ou que quelqu'un se connecte."), erreur, bt("Activer les notifications", async () => { await activer(); await dessiner(); }, "plein")));
      const cases = GENRES.map(([id, nom, detail]) => el("label", {class: "case"}, el("input", {type: "checkbox", value: id, checked: genres.includes(id), onchange: agir(async () => {
        await envoyerA(a, [...boite.querySelectorAll("input:checked")].map(i => i.value));
      })}), el("span", {}, nom, el("span", {class: "sous"}, detail))));
      boite.replaceChildren(el("h3", {}, "Sur cet appareil"), el("div", {class: "passe colonne"}, cases, erreur, el("div", {class: "rangee"},
        bt("Envoyer un essai", async () => { await api("push/tester", {url: a.endpoint}); }), bt("Désactiver", async () => { await couper(); await dessiner(); }, ""))));
    }
    dessiner();
    return boite;
  }
  if (possible()) {
    navigator.serviceWorker.addEventListener("message", e => { if (e.data === "notifications" && !document.querySelector(".entree")) centre.ouvrir(); });
    if (memo.lire("push", "")) navigator.serviceWorker.register("/sw.js").catch(() => {});
  }
  return {bloc, couper};
})();

// ---------- liens de partage

async function copier(texte, bouton) {
  try { await navigator.clipboard.writeText(texte); }
  catch {  // sans https, seule l'ancienne méthode existe
    const z = el("textarea", {class: "invisible"});
    z.value = texte;
    (document.querySelector("dialog[open]:last-of-type") || document.body).append(z);
    z.select();
    document.execCommand("copy");
    z.remove();
  }
  const avant = bouton.textContent;
  bouton.textContent = "Copié";
  setTimeout(() => { bouton.textContent = avant; }, 1500);
}
const echeance = t => new Date(t * 1000).toLocaleString("fr-FR", {weekday: "long", day: "numeric", month: "long", hour: "2-digit", minute: "2-digit"});

function partager(fichier, apresActivation) {
  const corps = el("div"), erreur = el("p", {class: "erreur", role: "alert"});
  const d = dialogue(fichier ? "Partager un fichier" : "Liens de partage", corps, "large");
  const fermer = (t = "Fermer") => el("button", {type: "button", class: "bt", onclick: () => d.close()}, t);
  const lancer = async (b, f) => {
    b.disabled = true;
    erreur.replaceChildren();
    try { await f(); } catch (e) { erreur.replaceChildren(e.message, e.lien ? el("a", {href: e.lien, target: "_blank", rel: "noopener noreferrer", class: "lien"}, " Ouvrir la page d'autorisation") : ""); }
    b.disabled = false;
  };
  const suite = r => { if (apresActivation) { d.close(); apresActivation(); } else if (fichier) choisir(); else lister(r); };

  function presenter() {
    const mdp = el("input", {class: "champ", type: "password", autocomplete: "current-password", required: true});
    const go = el("button", {class: "bt plein"}, "Activer les liens");
    corps.replaceChildren(el("form", {onsubmit(e) { e.preventDefault(); lancer(go, async () => suite(await api("partages/activer", {actif: true, motdepasse: mdp.value}))); }},
      el("h2", {}, "Activer les liens de partage"),
      el("p", {}, "Un lien permet à quelqu'un d'extérieur de voir une galerie ou de télécharger un fichier précis, sans compte ni Tailscale."),
      el("ul", {class: "notes"}, ["C'est la seule fonction qui rend une partie du NAS visible depuis Internet. Le tableau de bord et tes autres fichiers restent privés.",
        "Chaque lien a son propre mot de passe et une date de fin.", "L'accès s'ouvre avec le premier lien et se referme tout seul après le dernier."].map(t => el("li", {}, t))),
      el("label", {}, "Mot de passe du NAS", mdp), erreur, el("div", {class: "actions"}, fermer("Annuler"), go)));
    mdp.focus();
  }
  function choisir() {
    const go = el("button", {class: "bt plein"}, "Créer le lien");
    const durees = [[1, "1 jour"], [3, "3 jours"], [7, "7 jours"], [30, "30 jours"]].map(([v, t]) => el("label", {class: "duree"}, el("input", {type: "radio", name: "jours", value: v, checked: v === 3}), el("span", {}, t)));
    corps.replaceChildren(el("form", {onsubmit(e) { e.preventDefault(); const jours = Number(new FormData(e.target).get("jours")); lancer(go, async () => montrer(await api("partages/creer", {chemin: fichier.chemin, jours}))); }},
      el("h2", {}, "Partager ce fichier"), el("p", {class: "doux"}, `${fichier.nom}, ${taille(fichier.taille)}`),
      el("fieldset", {}, el("legend", {}, "Le lien fonctionne pendant"), el("div", {class: "durees"}, durees)), erreur, el("div", {class: "actions"}, fermer("Annuler"), go)));
  }
  function montrer(l) {
    const ligne = (nom, v) => { const b = el("button", {type: "button", class: "bt cadre", onclick: () => copier(v, b)}, "Copier"); return el("div", {class: "a-copier"}, el("div", {}, el("p", {class: "sous"}, nom), el("p", {class: "valeur-copie"}, v)), b); };
    corps.replaceChildren(el("h2", {}, "Le lien est prêt"), el("p", {class: "doux"}, `Valable jusqu'au ${echeance(l.fin)}.`), ligne("Lien", l.url), ligne("Mot de passe", l.motdepasse),
      el("p", {class: "aide"}, "Envoie le mot de passe par un autre moyen que le lien, par exemple le lien par mail et le mot de passe par SMS. Note-le maintenant : il ne sera plus affiché."),
      el("p", {class: "doux aide"}, "Pour le tout premier lien, compte jusqu'à dix minutes avant qu'il s'ouvre partout."),
      el("div", {class: "actions"}, el("button", {type: "button", class: "bt gauche", onclick: async () => lister(await api("partages"))}, "Voir tous les liens"),
        navigator.share && el("button", {type: "button", class: "bt cadre", onclick: () => navigator.share({title: l.nom, url: l.url}).catch(() => {})}, "Envoyer le lien"), el("button", {type: "button", class: "bt plein", onclick: () => d.close()}, "Terminé")));
  }
  function lister(r) {
    corps.replaceChildren(el("h2", {}, "Liens de partage"),
      r.liens.length ? el("ul", {class: "lignes-disques"}, r.liens.map(l => { const c = el("button", {type: "button", class: "bt cadre", onclick: () => copier(l.url, c)}, "Copier"), s = el("button", {type: "button", class: "bt", onclick: () => lancer(s, async () => lister(await api("partages/supprimer", {id: l.id})))}, "Supprimer");
        return el("li", {}, el("div", {class: "texte"}, el("b", {}, l.nom), el("p", {class: "sous num"}, l.disponible ? `Jusqu'au ${echeance(l.fin)}. ${l.recus ? `Téléchargé ${l.recus} fois` : "Pas encore téléchargé"}.` : "Ne fonctionne plus : le fichier a changé ou n'est plus là.")), el("div", {class: "boutons"}, l.disponible && c, s)); }))
        : el("p", {class: "vide"}, "Aucun lien actif. Rien n'est visible depuis Internet."), erreur,
      el("div", {class: "actions"}, (() => { const b = el("button", {type: "button", class: "bt gauche danger", onclick: () => lancer(b, async () => { await api("partages/activer", {actif: false}); presenter(); })}, "Tout supprimer et désactiver"); return b; })(), fermer()),
      r.liens.length > 0 || el("p", {class: "sous"}, "Désactiver supprime aussi tes galeries clients et les sélections reçues."));
  }
  api("partages").then(r => { if (!r.actif) presenter(); else suite(r); }).catch(e => { erreur.textContent = e.message; corps.replaceChildren(erreur, el("div", {class: "actions"}, fermer())); });
}

// ---------- notifications

const centre = (() => {
  const lireListe = k => { try { const v = JSON.parse(memo.lire(k, "[]")); return Array.isArray(v) ? v : []; } catch { return []; } };
  const garder = (k, v) => memo.ecrire(k, JSON.stringify(v));
  let actives = [], journal = lireListe("notif-journal"), vues = new Set(lireListe("notif-vues")), masquees = new Set(lireListe("notif-masquees"));
  let etat = null, panneau = null, dessinee = "", panne = false, releve = 0, abonne = () => {};
  const compteur = el("span", {class: "compteur num", hidden: true});
  const cloche = el("button", {type: "button", class: "bt rond cloche", onclick: () => ouvrir()}, icone("cloche"), compteur);

  // Chaque alerte a une clé stable : fermée, elle ne revient que si le problème disparaît puis se reproduit.
  function analyser(e) {
    const l = [], b = e.batterie, ajoute = (cle, texte) => l.push({cle, genre: "alerte", texte});
    const x = e.connexion, ts = x && x.tailscale;
    if (x && !x.internet) ajoute("internet", "Le NAS n'a plus accès à Internet. Vérifie la box.");
    if (ts && !ts.ok && x.internet) ajoute("tailscale", `Le NAS n'est plus joignable à distance. ${ts.raison} Ouvre-le sur l'ancien MacBook.`);
    if (ts && ts.expire && ts.expire - e.heure < 14 * 86400) ajoute("cle", `La clé Tailscale du NAS expire le ${jour(ts.expire)}. Désactive son expiration dans la console Tailscale, sinon tu perdras l'accès à distance.`);
    for (const n of e.absents || []) ajoute("absent:" + n, `« ${n} » n'est pas branché. Vérifie son câble et son alimentation.`);
    if (b && !b.secteur) ajoute("secteur", "Le MacBook n'est plus sur secteur : il s'éteindra quand la batterie sera vide.");
    if (b && b.sante && b.sante.etat && !["Good", "Normal"].includes(b.sante.etat))
      ajoute("batterie", "macOS signale une batterie à faire contrôler. Si le trackpad se soulève ou si le châssis se déforme, débranche le Mac et ne l'utilise plus.");
    for (const d of e.disques || []) {
      if (d.smart === "Failing") ajoute("smart:" + d.nom, `Le disque « ${d.nom} » annonce une panne (SMART). Copie tes fichiers ailleurs dès maintenant.`);
      if (d.utilise / d.total > .92) ajoute("plein:" + d.nom, `Le disque « ${d.nom} » est presque plein.`);
    }
    if (e.maj) l.unshift({cle: "maj:" + e.maj.version, genre: "maj", version: e.maj.version});
    for (const n of e.nouveaux || []) l.unshift({cle: "nouveau:" + n, genre: "disque", nom: n});
    return l;
  }
  function changer() {
    if (etat && !panne) {  // sans relevé récent, on ne sait pas ce qui est réglé
      const cles = new Set(actives.map(a => a.cle));
      vues = new Set([...vues].filter(c => cles.has(c)));
      masquees = new Set([...masquees].filter(c => cles.has(c)));
      garder("notif-vues", [...vues]);
      garder("notif-masquees", [...masquees]);
    }
    const n = liste().filter(a => !vues.has(a.cle)).length + journal.filter(j => !j.vu).length;
    compteur.textContent = n > 9 ? "9+" : n;
    compteur.hidden = !n;
    const nom = n ? `Notifications, ${n} non lue${n > 1 ? "s" : ""}` : "Notifications";
    cloche.setAttribute("aria-label", nom);
    cloche.title = nom;
    if (panneau) dessiner();
    abonne();
  }
  const PANNE = {cle: "panne", genre: "alerte", texte: "Le NAS ne répond pas. Vérifie que le MacBook est allumé et que Tailscale est actif sur cet appareil. Nouvel essai automatique."};
  const liste = () => panne ? [PANNE, ...actives] : actives;

  function maj(e) { etat = e; panne = false; releve = Date.now(); actives = analyser(e); changer(); }
  function couper() { if (!panne) { panne = true; vues.delete("panne"); masquees.delete("panne"); changer(); } }
  function noter(texte) {
    const j = journal[0];
    if (j && j.texte === texte && Date.now() - j.t < 60000) { j.t = Date.now(); j.vu = !!panneau; }
    else journal = [{t: Date.now(), texte, vu: !!panneau}, ...journal].slice(0, 30);
    garder("notif-journal", journal);
    changer();
  }
  function oublier() {  // rien ne reste sur un appareil dont on s'est déconnecté
    actives = []; journal = []; etat = null; panne = false; releve = 0;
    garder("notif-journal", journal);
    changer();
  }
  function masquer(cle) { masquees.add(cle); vues.add(cle); changer(); }
  async function relever() {  // hors du tableau de bord, un relevé par minute suffit
    if (Date.now() - releve < 55000 || document.hidden || document.querySelector(".entree")) return;
    releve = Date.now();
    try { const e = await api("etat"); if (e.disques) maj(e); } catch { /* la page affichée signale déjà ses propres erreurs */ }
  }
  setInterval(relever, 60000);

  // La même carte sert sur le tableau de bord et dans le panneau
  function carteNotif(a, fermable) {
    const fermer = fermable && boutonIcone("croix", "Fermer cette alerte", () => masquer(a.cle), "fermer");
    if (a.genre === "alerte") return el("div", {class: "alerte", role: fermable ? "alert" : null}, icone("alerte"), el("p", {}, a.texte), fermer);
    const quitter = () => { if (panneau) panneau.close(); };
    if (a.genre === "maj") return el("div", {class: "nouveau"}, el("p", {}, el("b", {}, `Version ${a.version}`), " disponible pour Mon NAS."),
      el("div", {}, el("button", {type: "button", class: "bt plein", onclick() { quitter(); mettreAJour(etat); }}, "Voir"), fermer));
    return el("div", {class: "nouveau"}, el("p", {}, el("b", {}, a.nom), " est branché. L'ajouter au NAS ?"), el("div", {},
      el("button", {type: "button", class: "bt plein", onclick: essayer(async () => { await api("disques/ajouter", {nom: a.nom}); quitter(); message(`« ${a.nom} » est sur le NAS.`); router(); })}, "Ajouter"),
      el("button", {type: "button", class: "bt", onclick: essayer(async () => { await api("disques/ignorer", {nom: a.nom}); actives = actives.filter(x => x !== a); changer(); })}, "Ignorer")));
  }
  function quand(t) {
    const d = new Date(t), h = d.toLocaleTimeString("fr-FR", {hour: "2-digit", minute: "2-digit"});
    return d.toDateString() === new Date().toDateString() ? `Aujourd'hui, ${h}` : `${d.toLocaleDateString("fr-FR", {day: "numeric", month: "long"})}, ${h}`;
  }
  function dessiner() {
    const l = liste(), cle = JSON.stringify([l, journal.map(j => j.t)]);
    if (cle === dessinee) return;
    dessinee = cle;
    const effacer = n => { journal = n; garder("notif-journal", journal); changer(); };
    panneau.querySelector(".contenu").replaceChildren(...[
      !l.length && !journal.length && el("p", {class: "vide"}, "Rien à signaler."),
      l.length && el("section", {}, el("h3", {}, "En ce moment"), l.map(a => carteNotif(a, false))),
      journal.length && el("section", {}, el("div", {class: "entete-journal"}, el("h3", {}, "Messages passés"), el("button", {type: "button", class: "bt", onclick: () => effacer([])}, "Tout effacer")),
        journal.map(j => el("div", {class: "passe"}, el("div", {}, el("p", {}, j.texte), el("p", {class: "sous num"}, quand(j.t))),
          boutonIcone("croix", "Effacer ce message", () => effacer(journal.filter(x => x !== j)), "fermer")))),
    ].filter(Boolean));
  }
  function ouvrir() {
    if (panneau) return;
    panneau = dialogue("Notifications", [el("header", {}, el("h2", {}, "Notifications"), boutonIcone("croix", "Fermer", () => panneau.close(), "fermer")), el("div", {class: "defile"}, el("div", {class: "contenu"}), pousser.bloc())], "centre");
    dessinee = "";
    dessiner();
    for (const a of liste()) vues.add(a.cle);
    journal.forEach(j => { j.vu = true; });
    garder("notif-journal", journal);
    changer();
    panneau.addEventListener("close", () => { panneau = null; });
  }
  changer();
  return {bouton: () => cloche, oublier, maj, couper, noter, relever, ouvrir, suivre: f => { abonne = f; },
    etat: () => etat, visibles: () => liste().filter(a => !masquees.has(a.cle)), toutes: liste, carte: a => carteNotif(a, a.genre !== "disque")};
})();

// ---------- tableau de bord

let minuteur = null, generation = 0;
const historique = [];
function arreterSuivi() { vueActuelle = null; clearTimeout(minuteur); minuteur = null; generation++; }

function carte(ico, titre, {action, ouvrir, classe = ""} = {}) {
  const sous = el("p", {class: "sous num"}, "\u00a0"), valeur = el("span", {class: "valeur num"}, "–"), unite = el("span", {class: "unite"});
  const dessin = el("div", {class: "dessin", "aria-hidden": "true"});
  return {
    noeud: el("section", {class: "carte " + classe},
      el("div", {class: "haut"}, el("span", {class: "pastille"}, icone(ico)), action && el("a", {class: "aller", href: action[1], "aria-label": action[0], title: action[0]}, icone("fleche")),
        ouvrir && el("button", {type: "button", class: "aller", onclick: ouvrir[1], "aria-label": ouvrir[0], title: ouvrir[0]}, icone("fleche"))),
      el("h2", {}, titre), sous, el("div", {class: "bas"}, el("p", {}, valeur, unite), dessin)),
    maj(v, u, s, ...d) { valeur.textContent = v; unite.textContent = u; sous.textContent = s || "\u00a0"; dessin.replaceChildren(...d); },
  };
}
function trace(series, max, classes) {
  const L = 120, H = 44, n = 40;
  return el("svg", {viewBox: `0 0 ${L} ${H}`, class: "ligne"}, series.map((s, k) => {
    const p = s.slice(-n), pts = p.map((v, i) => [(n - p.length + i) * (L - 8) / (n - 1) + 2, H - 4 - v / max * (H - 10)]);
    const [x, y] = pts[pts.length - 1];
    return [el("path", {class: classes[k], d: pts.map((q, i) => (i ? "L" : "M") + q[0].toFixed(1) + " " + q[1].toFixed(1)).join("")}), el("circle", {class: classes[k], cx: x, cy: y, r: 3})];
  }));
}

function accueil() {
  arreterSuivi();
  const moi = generation;
  const titre = el("h1", {}, "Mon NAS"), date = el("p", {class: "doux"}), avis = el("div", {class: "avis"});
  const repere = el("p", {class: "repere"});
  const liaisons = el("svg", {class: "liaisons", viewBox: "0 0 1300 705", "aria-hidden": "true"}), postes = el("ul", {class: "postes", "aria-label": "Appareils reliés au NAS"});
  let reseauDessine = "";

  // Le NAS au sommet, les autres appareils Tailscale autour de la montagne
  function dessinerReseau(ts) {
    const tous = ts && ts.ok ? ts.appareils || [] : [], cle = JSON.stringify(tous.map(a => [a.nom, a.en_ligne, a.systeme]));
    if (cle === reseauDessine) return;
    reseauDessine = cle;
    const montres = tous.length > 4 ? tous.slice(0, 3) : tous, places = [[21, 78], [79, 78], [22, 30], [78, 30]];
    const noeuds = montres.map(a => ({nom: a.nom || a.ip || "Appareil", etat: a.en_ligne ? "En ligne" : "Hors ligne", actif: a.en_ligne, ico: a.systeme === "iOS" || a.systeme === "android" ? "mobile" : "finder"}));
    if (tous.length > 4) { const r = tous.slice(3); noeuds.push({nom: `${r.length} autres`, etat: pluriel(r.filter(a => a.en_ligne).length, "en ligne", "en ligne"), actif: r.some(a => a.en_ligne), ico: "reseau"}); }
    const S = [617, 62];
    liaisons.replaceChildren(...noeuds.flatMap((n, i) => {
      const x = places[i][0] * 13, y = places[i][1] * 7.05, d = `M${S[0]} ${S[1]}Q${(S[0] + x) / 2 + (x - S[0]) * .22} ${(S[1] + y) / 2 - 70} ${x} ${y}`;
      return [el("path", {class: n.actif ? "halo" : "halo discret", d}), el("path", {class: n.actif ? "actif" : "", d})];
    }), ...(noeuds.length ? [el("circle", {cx: S[0], cy: S[1], r: 11})] : []));
    postes.replaceChildren(...noeuds.map((n, i) => {
      const li = el("li", {}, el("button", {type: "button", class: "poste" + (n.actif ? " actif" : ""), onclick: () => voirConnexion(), title: n.nom}, icone(n.ico), el("span", {}, el("b", {}, n.nom), el("small", {}, n.etat))));
      [li.style.left, li.style.top] = places[i].map(v => v + "%");  // la CSP refuse l'attribut style
      return li;
    }));
  }
  const espace = carte("disque", "Espace libre", {classe: "degrade", action: ["Ouvrir les fichiers", "#/fichiers"]});
  const cpu = carte("cpu", "Processeur"), ram = carte("ram", "Mémoire"), reseau = carte("reseau", "Réseau", {ouvrir: ["Voir la connexion du NAS", () => voirConnexion()]}), batterie = carte("batterie", "Batterie");
  const finder = carte("finder", "Partage Finder", {action: ["Ouvrir dans le Finder", `smb://${location.hostname}`]});
  const groupes = el("div", {class: "groupes"}), racc = el("div", {class: "raccourcis"});
  let gestion = false, liste = [], blocs = [], dernier = null;

  function horloge() {
    const n = new Date(), d = n.toLocaleDateString("fr-FR", {weekday: "long", day: "numeric", month: "long"});
    date.textContent = `${d[0].toUpperCase() + d.slice(1)}, ${n.toLocaleTimeString("fr-FR", {hour: "2-digit", minute: "2-digit"})}`;
  }

  function afficher(e) {
    dernier = e;
    historique.push({cpu: e.cpu || 0, recu: e.reseau ? e.reseau.recu : 0, envoye: e.reseau ? e.reseau.envoye : 0});
    if (historique.length > 60) historique.shift();

    const partages = (e.disques || []).filter(d => d.partage), libre = partages.reduce((s, d) => s + d.total - d.utilise, 0);
    const [lv, lu] = decoupe(taille(libre));
    espace.maj(partages.length ? lv : "–", partages.length ? lu : "", partages.length > 1 ? `Sur ${partages.length} disques partagés` : partages.length ? `Sur ${partages[0].nom}` : "Disque non branché");

    const barres = historique.slice(-18).map(h => { const b = el("i"); b.style.height = Math.max(6, h.cpu) + "%"; return b; });
    cpu.maj(e.cpu == null ? "–" : Math.round(e.cpu), "%", e.cpu == null ? "Mesure en cours" : e.cpu > 85 ? "Très sollicité" : e.cpu > 50 ? "Sollicité" : "Tranquille", el("div", {class: "barres"}, barres));
    if (e.ram) {
      const p = e.ram.utilise / e.ram.total * 100;
      ram.maj(Math.round(p), "%", `${memoire(e.ram.utilise)} sur ${memoire(e.ram.total)}`, el("div", {class: "points"}, [10, 30, 50, 70, 90].map(s => el("i", {class: p >= s ? "plein" : ""}))));
    }
    const [rv, ru] = decoupe(taille(e.reseau ? e.reseau.recu : 0));
    const max = Math.max(1e5, ...historique.flatMap(h => [h.recu, h.envoye]));
    reseau.maj(rv, ru + "/s reçus", etatReseau(e), trace([historique.map(h => h.envoye), historique.map(h => h.recu)], max, ["pale", "fort"]));
    const b = e.batterie;
    if (b) {
      const niveau = el("i");
      niveau.style.width = b.niveau + "%";
      batterie.maj(b.niveau, "%", [b.secteur ? "Sur secteur" : "Débranchée", b.sante && b.sante.cycles != null && `${b.sante.cycles} cycles`].filter(Boolean).join(", "), el("div", {class: "reglette"}, niveau));
    } else batterie.maj("–", "", "Aucune batterie");
    finder.maj(e.finder ? "Actif" : "Inactif", "", e.finder ? "Les disques s'ouvrent sur ton Mac" : "À activer dans Partage");
    repere.replaceChildren(el("b", {}, e.nom), e.demarre ? `Allumé depuis ${duree(e.heure - e.demarre)}` : "En ligne");
    repere.hidden = false;
    dessinerReseau(e.connexion && e.connexion.tailscale);
    version.textContent = `Mon NAS, version ${e.version}`;
    liens.hidden = !e.partages;
    liens.lastChild.textContent = pluriel(e.partages, "lien de partage actif", "liens de partage actifs");
    for (const g of blocs) g.maj(e);

    centre.maj(e);
  }

  function dessinerAvis() {
    const l = centre.visibles(), n = l.filter(a => a.genre === "alerte").length, cachees = centre.toutes().some(a => a.genre === "alerte") && !n;
    liaisons.parentNode && liaisons.parentNode.classList.toggle("coupe", l.some(a => a.cle === "panne"));
    if (dernier || n) titre.textContent = l.some(a => a.cle === "panne") ? "NAS injoignable" : surMobile() ? "Mon NAS" /* les alertes passent par la cloche */ : n > 1 ? `${n} points à vérifier` : n ? "Un point à vérifier" : cachees ? "NAS en service" : "Tout fonctionne";
    const cle = JSON.stringify(l);
    if (cle === avis.dataset.cle) return;  // ne pas redessiner sous le doigt
    avis.dataset.cle = cle;
    avis.replaceChildren(...l.map(centre.carte));
  }
  centre.suivre(() => { if (moi === generation) dessinerAvis(); });

  // Un groupe par stockage : la carte du disque, puis ses dossiers
  function groupe(nom, href, rang, dossiers, vide) {
    const c = {nom: el("h3", {}, nom), detail: el("p", {class: "sous"}, "\u00a0"), v: el("span", {class: "valeur num"}, "–"), libre: el("p", {class: "num"}), barre: el("i"), pied: el("p", {class: "sous num"}, "\u00a0")};
    const carteDisque = el("a", {class: "disque " + ["lagon", "braise", "prune", "mousse"][rang % 4], href, draggable: "false", "data-depot": nom, "data-nom": nom || "Disque"},
      el("div", {class: "entete"}, el("span", {class: "pastille"}, icone("disque")), el("div", {}, c.nom, c.detail)),
      el("div", {class: "bas"}, el("p", {}, c.v, el("span", {class: "unite"}, "% utilisés")), c.libre),
      el("div", {class: "piste"}, c.barre), c.pied);
    blocs.push({maj(e) {
      const d = (e.disques || []).find(x => nom ? x.stockages.includes(nom) : x.partage);
      if (!d) { c.v.textContent = "–"; c.libre.textContent = "Non branché"; c.barre.style.width = "0"; return; }
      if (!nom) c.nom.textContent = d.nom;
      const p = d.utilise / d.total * 100;
      c.detail.textContent = [d.format, d.smart === "Verified" ? "SMART correct" : d.smart === "Failing" ? "SMART en échec" : null].filter(Boolean).join(", ") || "Stockage";
      c.v.textContent = p > 0 && p < 1 ? "<1" : Math.round(p);
      c.libre.replaceChildren(el("span", {class: "sous"}, "Libre"), taille(d.total - d.utilise));
      c.barre.style.width = Math.max(p, 1.5) + "%";
      c.pied.textContent = `${taille(d.utilise)} sur ${taille(d.total)}`;
    }});
    return el("div", {class: "groupe"}, carteDisque,
      el("div", {class: "dossiers"}, dossiers.length ? dossiers.map(d => el("a", {class: "dossier", href: lien(d.chemin), draggable: "false", "data-depot": d.chemin, "data-nom": d.nom}, iconeDossier(), el("span", {class: "nom"}, d.nom))) : el("p", {class: "rien"}, vide)));
  }
  const garder = l => trier(l).filter(e => e.genre === "dossier").slice(0, 12);

  function dessinerRaccourcis() {
    racc.replaceChildren(...liste.map((r, i) => gestion
      ? el("button", {type: "button", class: "raccourci", "aria-label": `Retirer ${r.nom}`, onclick: essayer(async () => {
        liste = await api("raccourcis", {raccourcis: liste.filter((_, j) => j !== i)});
        if (!liste.length) gestion = false;
        dessinerRaccourcis();
      })}, r.nom, icone("croix"))
      : el("a", {class: "raccourci", href: r.url, target: "_blank", rel: "noopener noreferrer"}, r.nom, icone("fleche"))),
    el("button", {type: "button", class: "raccourci creux", onclick: ajouter}, icone("plus"), "Ajouter un raccourci"));
    modifier.hidden = !liste.length;
    modifier.textContent = gestion ? "Terminé" : "Modifier";
  }
  function ajouter() {
    formulaire("Ajouter un raccourci", [{nom: "nom", libelle: "Nom", exemple: "Ma box", dossier: true}, {nom: "url", libelle: "Adresse", exemple: "http://192.168.1.1", brut: true}], "Ajouter", async (nom, url) => {
      if (!/^[a-z]+:\/\//i.test(url)) url = "http://" + url;
      liste = await api("raccourcis", {raccourcis: [...liste, {nom, url}]});
      dessinerRaccourcis();
    });
  }
  const modifier = el("button", {type: "button", class: "bt clair", onclick() { gestion = !gestion; dessinerRaccourcis(); }}, "Modifier");
  repere.hidden = true;
  const version = el("p", {class: "num"}, "Mon NAS");
  const liens = el("button", {type: "button", class: "raccourci creux liens-actifs", hidden: true, onclick: () => partager()}, icone("lien"), el("span", {class: "num"}));

  cadre("accueil", [
    el("div", {class: "scene-haute"},
      el("div", {class: "hero"}, titre, date, avis, el("div", {class: "relief"}, el("div", {class: "massif"}, el("img", {src: "/relief.webp", alt: ""}), liaisons, repere, postes))),
      el("div", {class: "cartes"}, espace.noeud, cpu.noeud, ram.noeud, reseau.noeud, batterie.noeud, finder.noeud)),
    el("div", {class: "bandeau"}, el("div", {class: "dedans"},
      el("div", {class: "section"}, el("h2", {}, "Disques et dossiers"), el("button", {type: "button", class: "bt clair", onclick: gererDisques}, "Gérer les disques")), groupes, liens,
      el("div", {class: "section"}, el("h2", {}, "Raccourcis"), modifier), racc,
      el("footer", {class: "pied"}, version, el("button", {type: "button", class: "bt clair", onclick: () => mettreAJour(dernier || {})}, "Mettre à jour"))))]);

  dessinerRaccourcis();
  api("raccourcis").then(l => { liste = l; dessinerRaccourcis(); }).catch(() => {});
  (async () => {
    try {
      const r = await api("fichiers?chemin=");
      const vide = "Aucun dossier ici pour l'instant.";
      const noeuds = !r.stockages ? [groupe("", "#/fichiers", 0, garder(r.elements), vide)]
        : await Promise.all(r.elements.map(async (d, i) => {
          try { return groupe(d.nom, lien(d.chemin), i, garder((await api("fichiers?chemin=" + encodeURIComponent(d.chemin))).elements), vide); }
          catch (e) { return groupe(d.nom, lien(d.chemin), i, [], e.message); }
        }));
      groupes.replaceChildren(...noeuds);
      if (dernier) for (const g of blocs) g.maj(dernier);
    } catch (e) { if (e.message) groupes.replaceChildren(el("p", {class: "rien"}, e.message)); }
  })();

  let echecs = 0;
  (async function suivre() {
    horloge();
    let attente = 3000;
    if (!document.hidden) {
      try {
        const e = await api("etat");
        if (moi !== generation) return;
        if (e.disques) afficher(e); else attente = 700;
        echecs = 0;
      } catch (x) {
        if (moi !== generation) return;
        if (++echecs === 3) centre.couper();  // un téléphone qui se réveille rate souvent le premier essai
      }
    }
    minuteur = setTimeout(suivre, attente);
  })();
}

// ---------- mise à jour

const enBase64 = f => new Promise((ok, non) => { const l = new FileReader(); l.onload = () => ok(l.result.split(",")[1] || ""); l.onerror = non; l.readAsDataURL(f); });

const DEPOT = "https://raw.githubusercontent.com/paulnomadcrea-collab/mon-nas/main/";
const plusRecente = (a, b) => { const x = a.split(".").map(Number), y = String(b).split(".").map(Number); for (let i = 0; i < 4; i++) if ((x[i] || 0) !== (y[i] || 0)) return (x[i] || 0) > (y[i] || 0); return false; };
async function depuisGitHub(chemin) {
  try { const r = await fetch(DEPOT + chemin, {cache: "no-store", credentials: "omit", signal: AbortSignal.timeout ? AbortSignal.timeout(90000) : undefined}); if (r.ok) return r; } catch { /* message commun plus bas */ }
  throw new Error("Ni le NAS ni cet appareil n'arrivent à joindre GitHub. Vérifie la connexion Internet, puis réessaie.");
}

// lien = {version, code} quand on arrive par le lien donné par Claude : il ne reste que le mot de passe à saisir
function mettreAJour(etat, lien) {
  let paquet = null, occupe = false, annonce = lien ? {version: lien.version, notes: []} : etat.maj;
  const erreur = el("p", {class: "erreur", role: "alert"}), info = el("p", {role: "status"});
  const mdp = el("input", {class: "champ", type: "password", autocomplete: "current-password", required: true});
  const code = el("input", {class: "champ num", autocomplete: "off", autocapitalize: "characters", spellcheck: "false", value: lien ? lien.code : "", placeholder: "XXXX-XXXX-XXXX-XXXX-XXXX", oninput: activer});
  const choix = el("input", {type: "file", accept: ".zip,application/zip", hidden: true, onchange() { if (choix.files[0]) retenir(choix.files[0]); }});
  const depot = el("button", {type: "button", class: "depot-maj", onclick: () => choix.click()}, icone("envoi"), el("span", {}, "Dépose mon-nas.zip ici, ou clique pour le choisir"));
  const go = el("button", {class: "bt plein", disabled: true}, "Installer");
  const source = el("div");
  const d = dialogue("Mettre à jour Mon NAS", el("form", {async onsubmit(ev) {
    ev.preventDefault();
    if (annonce) lancer("installer", {corps: JSON.stringify({version: annonce.version, code: code.value}), type: "application/json"});
    else if (paquet) lancer("", {corps: paquet.corps, type: paquet.type});
  }}, source, el("label", {}, "Mot de passe du NAS", mdp), erreur, info,
    el("div", {class: "actions"}, etat.precedente && el("button", {type: "button", class: "bt gauche", onclick: () => mdp.reportValidity() && lancer("revenir")}, `Revenir à la version ${etat.precedente}`),
      el("button", {type: "button", class: "bt", onclick: () => d.close()}, "Annuler"), go)));
  d.addEventListener("cancel", e => { if (occupe) e.preventDefault(); });
  function activer() { go.disabled = annonce ? code.value.replace(/[^a-z2-7]/gi, "").length !== 20 : !paquet; }
  function presenter() {
    source.replaceChildren(...(annonce ? [
      el("h2", {}, `Version ${annonce.version} disponible`), el("p", {class: "doux"}, `Version installée : ${etat.version}`),
      annonce.notes.length && el("ul", {class: "notes"}, annonce.notes.map(n => el("li", {}, n))),
      !lien && el("label", {}, "Code de contrôle", code),
      lien ? el("p", {class: "sous"}, "Saisis ton mot de passe, le reste est déjà rempli. Continue seulement si ce lien vient de ta conversation avec Claude.") : el("p", {class: "sous"}, "Copie celui que Claude t'a donné dans votre conversation. N'utilise jamais un code trouvé ailleurs, même s'il apparaît dans les nouveautés ci-dessus."),
      !lien && el("button", {type: "button", class: "lien", onclick() { annonce = null; presenter(); }}, "Installer plutôt depuis un fichier"),
    ] : [
      el("h2", {}, "Mettre à jour Mon NAS"), el("p", {class: "doux"}, `Version installée : ${etat.version || "inconnue"}. Le NAS cherche une nouvelle version chaque jour.`),
      el("button", {type: "button", class: "lien", onclick: chercher}, "Chercher maintenant"), depot, choix,
    ]).filter(Boolean));
    activer();
  }
  async function chercher() {
    erreur.textContent = "";
    info.textContent = "Recherche…";
    try {
      try { annonce = (await api("maj/chercher", {})).maj; }
      catch (e) {
        if (!e.message) throw e;
        const a = await (await depuisGitHub("version.json")).json();
        annonce = /^\d{1,4}(\.\d{1,4}){1,3}$/.test(a.version) && plusRecente(a.version, etat.version) ? {version: a.version, notes: (a.notes || []).slice(0, 12).map(n => String(n).slice(0, 200))} : null;
      }
      info.textContent = annonce ? "" : "Tu as la dernière version."; if (annonce) presenter(); }
    catch (e) { info.textContent = ""; erreur.textContent = e.message; }
  }
  presenter();

  function retenir(f) {
    erreur.textContent = "";
    if (!/\.zip$/i.test(f.name)) { erreur.textContent = "Il faut le fichier mon-nas.zip, ou le dossier mon-nas s'il est déjà décompressé."; return; }
    pret(f.name, f, "application/zip");
  }
  function pret(nom, corps, type) { paquet = {corps, type}; depot.lastChild.textContent = nom; depot.classList.add("rempli"); activer(); mdp.focus(); }

  depot.addEventListener("dragover", e => { e.preventDefault(); e.stopPropagation(); e.dataTransfer.dropEffect = "copy"; depot.classList.add("survol"); });
  depot.addEventListener("dragleave", () => depot.classList.remove("survol"));
  depot.addEventListener("drop", async e => {
    e.preventDefault();
    e.stopPropagation();
    depot.classList.remove("survol");
    const i = e.dataTransfer.items[0], entree = i && i.webkitGetAsEntry && i.webkitGetAsEntry(), f = e.dataTransfer.files[0];
    if (!entree || !entree.isDirectory) { if (f) retenir(f); return; }
    try {  // Safari décompresse parfois le .zip tout seul
      const liste = [], fichiers = {};
      await parcourir(entree, "", liste);
      if (liste.length > 200) throw new Error();
      for (const x of liste) fichiers[`${x.sous}/${x.f.name}`.replace(/^[^/]*\//, "")] = await enBase64(x.f);
      pret(entree.name, JSON.stringify({fichiers}), "application/json");
    } catch { erreur.textContent = "Impossible de lire ce dossier."; }
  });

  async function lancer(action, envoi) {
    if (occupe) return;
    occupe = true;
    erreur.textContent = "";
    info.textContent = "Vérification de la nouvelle version…";
    d.querySelectorAll("button, input").forEach(b => { b.disabled = true; });
    try {
      const envoyer = async (action, envoi, plus) => {
        const {jeton} = await api("maj/autoriser", {motdepasse: mdp.value});
        return fetch(action ? "/api/maj/" + action : "/api/maj", {method: action ? "POST" : "PUT", headers: {"X-Mon-NAS": "1", "X-Maj": jeton, "Content-Type": envoi ? envoi.type : "application/json", ...plus}, body: envoi ? envoi.corps : "{}"});
      };
      let r = await envoyer(action, envoi);
      if (action === "installer" && r.status === 502) {  // le NAS ne joint pas GitHub : cet appareil télécharge à sa place, le NAS contrôle le code
        info.textContent = "Le NAS ne joint pas GitHub, cet appareil télécharge à sa place…";
        const zip = await (await depuisGitHub(`versions/mon-nas-${annonce.version}.zip`)).blob();
        r = await envoyer("", {corps: zip, type: "application/zip"}, {"X-Version": annonce.version, "X-Code": code.value});
      }
      const v = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(v.erreur || "La mise à jour a échoué. Rien n'a été changé.");
      info.textContent = "Installation faite. Le NAS redémarre…";
      arreterSuivi();
      await new Promise(ok => setTimeout(ok, 2500));
      for (let i = 0; i < 40; i++) {
        try { if ((await fetch("/manifest.webmanifest", {cache: "no-store"})).ok) { location.reload(); return; } } catch { /* pas encore prêt */ }
        await new Promise(ok => setTimeout(ok, 1500));
      }
      info.textContent = "";
      erreur.textContent = "Le NAS tarde à revenir. Recharge la page dans une minute.";
    } catch (e) {
      info.textContent = "";
      erreur.textContent = e.message;
      d.querySelectorAll("button, input").forEach(b => { b.disabled = false; });
      activer();
      mdp.select();
    }
    occupe = false;
  }
}

// ---------- connexion du NAS

const debitLien = m => !m ? "" : m >= 1000 ? `${(m / 1000).toLocaleString("fr-FR", {maximumFractionDigits: 1})} Gbit/s` : `${m} Mbit/s`;
function etatReseau(e) {
  const x = e.connexion;
  if (!x) return `Envoi ${taille(e.reseau ? e.reseau.envoye : 0)}/s`;
  if (!x.type) return "Aucun réseau";
  if (!x.internet) return `${x.type}, sans Internet`;
  if (x.tailscale && !x.tailscale.ok) return `${x.type}, Tailscale coupé`;
  return [x.type, x.signal ? `signal ${x.signal}` : debitLien(x.debit)].filter(Boolean).join(", ");
}
// Signal en direct, conseils et test de vitesse entre cet appareil et le NAS
function conseilsWifi(w) {
  if (!w) return ["Le NAS est branché en Ethernet : c'est la liaison la plus rapide et la plus stable."];
  const l = [], cinq = w.bande === "5 GHz";
  if (w.force < -73) l.push("Le signal est trop faible. Rapproche le MacBook de la box en regardant la valeur monter : vise -60 dBm ou mieux.");
  else if (w.force < -62) l.push("Le signal est moyen. Quelques mètres de moins, ou un mur de moins, peuvent changer beaucoup.");
  if (!cinq && w.bande) l.push(w.force >= -65 ? "Tu es en 2,4 GHz alors que le signal est bon : passe sur le réseau 5 GHz de la box, bien plus rapide de près." : "Tu es en 2,4 GHz. Une fois rapproché, passe sur le réseau 5 GHz de la box.");
  if (cinq && w.largeur < 80 && w.force >= -65) l.push(`La box utilise un canal de ${w.largeur} MHz. Si elle le permet, choisis 80 MHz dans ses réglages Wi-Fi 5 GHz.`);
  if (w.bruit && w.force - w.bruit < 25 && w.force >= -73) l.push("Il y a beaucoup de parasites. Éloigne le disque USB et son câble du MacBook, ou change le canal de la box.");
  return l.length ? l : ["Le Wi-Fi est bien réglé. Pour aller plus vite, il faut un câble Ethernet."];
}
async function mesurerReception(suivre) {
  const arret = new AbortController(), r = await fetch("/api/debit", {cache: "no-store", signal: arret.signal});
  if (!r.ok) throw new Error("Le test n'a pas pu démarrer.");
  const lecteur = r.body.getReader();
  let n = 0, debut = 0;
  for (;;) {
    const {done, value} = await lecteur.read();
    if (done) break;
    if (!debut) { debut = performance.now(); continue; }
    n += value.length;
    const s = (performance.now() - debut) / 1000;
    if (s > .3) suivre(n / s);
    if (s > 6) break;
  }
  arret.abort();
  return n / Math.max(.001, (performance.now() - debut) / 1000);
}
function mesurerEnvoi(suivre) {
  const bloc = new Uint8Array(1 << 20);
  for (let i = 0; i < bloc.length; i += 65536) crypto.getRandomValues(bloc.subarray(i, i + 65536));
  const corps = new Blob(Array(192).fill(bloc));
  return new Promise((ok, non) => {
    const x = new XMLHttpRequest();
    let debut = 0, base = 0, v = 0;
    const fin = () => { x.onabort = null; ok(v); };
    x.open("PUT", "/api/debit");
    x.setRequestHeader("X-Mon-NAS", "1");
    x.upload.onprogress = e => {
      if (!debut) { debut = performance.now(); base = e.loaded; return; }
      const s = (performance.now() - debut) / 1000;
      if (s > .3) { v = (e.loaded - base) / s; suivre(v); }
      if (s > 6) { x.abort(); fin(); }
    };
    x.onload = () => { if (!v) v = corps.size / Math.max(.001, (performance.now() - depart) / 1000); return x.status === 200 ? fin() : non(new Error("Le test a été refusé.")); };
    x.onerror = () => non(new Error("La liaison a été coupée pendant le test."));
    const depart = performance.now();
    x.send(corps);
  });
}
// Test de vitesse Internet lancé par le NAS, avec l'historique pour comparer
function testInternet() {
  const nombre = v => v.toLocaleString("fr-FR", {maximumFractionDigits: v < 10 ? 1 : 0});
  const recu = el("b", {class: "num"}, "–"), envoye = el("b", {class: "num"}, "–"), info = el("p", {class: "sous", role: "status"}, "Le test part du NAS, pas de cet appareil. Compte une trentaine de secondes."), erreur = el("p", {class: "erreur", role: "alert"}), passe = el("ul", {class: "coupures"});
  const go = el("button", {type: "button", class: "bt cadre", async onclick() {
    go.disabled = true; erreur.textContent = ""; recu.textContent = envoye.textContent = "…"; info.textContent = "Mesure en cours sur le NAS…";
    try { montrer((await api("internet", {})).mesures); } catch (e) { recu.textContent = envoye.textContent = "–"; info.textContent = ""; erreur.textContent = e.message; }
    go.disabled = false;
  }}, "Tester Internet");
  function montrer(l) {
    const m = l[0];
    if (!m) return;
    recu.textContent = nombre(m.recu) + " Mbit/s"; envoye.textContent = nombre(m.envoye) + " Mbit/s";
    info.textContent = `${m.delai ? `Temps de réponse : ${m.delai} ms. ` : ""}Hors de chez toi, tu peux récupérer tes fichiers à ${nombre(m.envoye / 8)} Mo/s au mieux.`;
    passe.replaceChildren(...l.map(x => el("li", {}, el("span", {class: "num"}, `${nombre(x.recu)} / ${nombre(x.envoye)} Mbit/s`), el("span", {class: "sous num"}, [new Date(x.date * 1000).toLocaleString("fr-FR", {day: "numeric", month: "short", hour: "2-digit", minute: "2-digit"}), x.type, x.signal && `signal ${x.signal}`].filter(Boolean).join(", ")))));
  }
  api("internet").then(r => montrer(r.mesures)).catch(() => {});
  return el("section", {class: "internet"}, el("h3", {}, "Vitesse Internet du NAS"), el("div", {class: "vitesses"}, el("div", {}, el("span", {class: "sous"}, "Réception"), recu), el("div", {}, el("span", {class: "sous"}, "Envoi"), envoye)), info, erreur, go, passe);
}
function optimiser(versInternet) {
  const valeur = el("p", {class: "signal num"}, "–"), detail = el("p", {class: "sous num"}, "Mesure en cours…"), jauge = el("i"), conseils = el("ul", {class: "notes"}), erreur = el("p", {class: "erreur", role: "alert"});
  const recu = el("b", {class: "num"}, "–"), envoye = el("b", {class: "num"}, "–"), bilan = el("p", {class: "sous"}, "Le test dure douze secondes et n'écrit rien sur tes disques.");
  const go = el("button", {type: "button", class: "bt cadre", onclick: tester}, "Tester la vitesse"), internet = testInternet();
  const d = dialogue("Optimiser la liaison", el("div", {}, el("h2", {}, "Optimiser la liaison"), el("div", {class: "mesure"}, valeur, el("div", {class: "reglette"}, jauge), detail), conseils,
    el("h3", {}, "Vitesse entre cet appareil et le NAS"), el("div", {class: "vitesses"}, el("div", {}, el("span", {class: "sous"}, "Du NAS vers ici"), recu), el("div", {}, el("span", {class: "sous"}, "D'ici vers le NAS"), envoye)), bilan, erreur, go, internet,
    el("div", {class: "actions"}, el("button", {type: "button", class: "bt plein", onclick: () => d.close()}, "Fermer"))), "large");
  if (versInternet) requestAnimationFrame(() => internet.scrollIntoView({block: "start"}));
  let vu = "", mesure = false;
  async function tester() {
    go.disabled = true; mesure = true; erreur.textContent = ""; recu.textContent = envoye.textContent = "–";
    const pose = n => v => { n.textContent = taille(v) + "/s"; };
    try { pose(recu)(await mesurerReception(pose(recu))); pose(envoye)(await mesurerEnvoi(pose(envoye))); bilan.textContent = "Déplace le MacBook ou change de réseau, puis relance le test pour comparer."; }
    catch (e) { if (d.isConnected) erreur.textContent = e.message; }
    mesure = false; go.disabled = false;
  }
  (async function suivre() {
    if (!d.isConnected) return;
    if (!mesure) try {
      const {wifi: w} = await api("wifi");
      valeur.textContent = w ? `${w.force} dBm` : "Ethernet";
      detail.textContent = w ? ["Signal " + w.qualite, w.bande, w.canal && `canal ${w.canal}`, debitLien(w.debit)].filter(Boolean).join(", ") : "Liaison par câble";
      jauge.style.width = (w ? Math.min(100, Math.max(4, (w.force + 90) * 2.5)) : 100) + "%";
      const l = conseilsWifi(w), cle = l.join();
      if (cle !== vu) { vu = cle; conseils.replaceChildren(...l.map(t => el("li", {}, t))); }
    } catch (e) { detail.textContent = e.message; }
    setTimeout(suivre, 2000);
  })();
}

const SYSTEMES = {macOS: "Mac", iOS: "iPhone ou iPad", windows: "Windows", linux: "Linux", android: "Android"};
const CAUSES = {arret: "NAS éteint", veille: "NAS en veille ou arrêté", internet: "Internet coupé", wifi: "Wi-Fi figé, relancé tout seul"};

function voirConnexion() {
  const corps = el("div"), erreur = el("p", {class: "erreur", role: "alert"});
  const d = dialogue("Connexion du NAS", corps, "large");
  let vu = "", reglage = false;
  const ligne = (ok, nom, detail, ...suite) => el("li", {}, el("span", {class: "temoin " + (ok === null ? "" : ok ? "bon" : "mauvais")}), el("div", {class: "texte"}, el("b", {}, nom), el("p", {class: "sous num"}, detail)), suite.length ? el("div", {class: "boutons"}, suite) : null);
  const lancer = async (b, f) => { b.disabled = true; erreur.textContent = ""; try { await f(); } catch (e) { erreur.textContent = e.message; } b.disabled = false; };

  function dessiner() {
    const e = centre.etat();
    if (reglage || !d.isConnected) return;
    const x = e && e.connexion;
    if (!x) { corps.replaceChildren(el("h2", {}, "Connexion du NAS"), el("p", {class: "vide"}, "Premier relevé en cours…")); return; }
    const cle = JSON.stringify([x.type, x.debit, x.signal, x.ip, x.internet, x.tailscale, x.https, x.temoin, x.temoin_ok, x.coupures]);
    if (cle === vu) return;
    vu = cle;
    const ts = x.tailscale;
    corps.replaceChildren(el("h2", {}, "Connexion du NAS"), el("ul", {class: "lignes-disques"},
      ligne(!!x.type && x.signal !== "faible", x.type || "Aucun réseau", [x.signal && `Signal ${x.signal}`, debitLien(x.debit), x.ip].filter(Boolean).join(", ") || "Vérifie le câble ou le Wi-Fi", el("button", {type: "button", class: "bt cadre", onclick: () => { d.close(); optimiser(); }}, x.type === "Wi-Fi" ? "Optimiser" : "Tester")),
      ligne(x.internet, "Internet", x.internet ? "Connecté" : "Coupé. Vérifie la box.", el("button", {type: "button", class: "bt cadre", onclick: () => { d.close(); optimiser(true); }}, "Tester")),
      ligne(ts ? ts.ok : null, "Accès à distance", !ts ? "Tailscale n'est pas installé" : !ts.ok ? ts.raison : ts.expire ? `Tailscale connecté, clé valable jusqu'au ${jour(ts.expire)}` : "Tailscale connecté, sans expiration"),
      ligne(x.https ? true : null, "Tableau de bord", x.https ? "Accès chiffré uniquement" : "Aussi accessible en http sur le réseau local"),
      ligne(x.temoin ? x.temoin_ok !== false : null, "Alerte hors ligne", !x.temoin ? "Pas encore configurée" : x.temoin_ok === false ? "Healthchecks ne répond pas" : "Active, avec Healthchecks", el("button", {type: "button", class: "bt cadre", onclick: regler}, x.temoin ? "Modifier" : "Configurer"))),
    ts && ts.ok && (ts.appareils || []).length ? el("section", {}, el("h3", {}, "Tes appareils sur Tailscale"), el("ul", {class: "lignes-disques"},
      ligne(true, ts.nom || "NAS", "Ce NAS"),
      ts.appareils.map(a => ligne(a.en_ligne ? true : null, a.nom || a.ip, [SYSTEMES[a.systeme] || a.systeme, a.en_ligne ? (a.relais ? "en ligne par un relais, plus lent" : "en ligne") : a.vu ? `vu le ${jour(a.vu)}` : "hors ligne", a.ip].filter(Boolean).join(", ")))),
      el("p", {class: "doux aide"}, "Sur iPhone, l'app Tailscale peut se connecter toute seule : ouvre ses réglages, puis VPN On Demand.")) : "",
    el("h3", {}, "Dernières coupures"),
    x.coupures.length ? el("ul", {class: "coupures"}, x.coupures.map(c => el("li", {}, el("span", {}, CAUSES[c.cause] || c.cause), el("span", {class: "sous num"}, `${new Date(c.debut * 1000).toLocaleString("fr-FR", {day: "numeric", month: "short", hour: "2-digit", minute: "2-digit"})}, pendant ${duree(Math.max(60, c.fin - c.debut))}`))))
      : el("p", {class: "doux aide"}, "Aucune coupure relevée pour l'instant."),
    el("div", {class: "actions"}, el("button", {type: "button", class: "bt plein", onclick: () => d.close()}, "Fermer")));
  }
  function regler() {
    reglage = true;
    erreur.textContent = "";
    const actif = centre.etat().connexion.temoin;
    const url = el("input", {class: "champ", type: "url", autocomplete: "off", autocapitalize: "none", spellcheck: "false", placeholder: "https://hc-ping.com/…", required: true});
    const go = el("button", {class: "bt plein"}, "Activer l'alerte"), stop = el("button", {type: "button", class: "bt gauche danger", onclick: () => lancer(stop, () => garder(""))}, "Désactiver");
    const garder = async v => { const x = await api("temoin", {url: v}); centre.etat().connexion = x; retour(); };
    const retour = () => { reglage = false; vu = ""; dessiner(); };
    corps.replaceChildren(el("form", {onsubmit(e) { e.preventDefault(); lancer(go, () => garder(url.value)); }}, el("h2", {}, "Alerte quand le NAS est hors ligne"),
      el("p", {}, "Un NAS éteint ne peut pas te prévenir. Il envoie donc un signe de vie toutes les cinq minutes à Healthchecks, un service gratuit, qui t'écrit s'il ne reçoit plus rien."),
      el("ol", {class: "notes"}, el("li", {}, "Crée un compte sur ", el("a", {class: "lien", href: "https://healthchecks.io", target: "_blank", rel: "noopener noreferrer"}, "healthchecks.io"), "."),
        el("li", {}, "Ajoute une surveillance avec Period : 5 minutes et Grace Time : 10 minutes."), el("li", {}, "Copie son adresse, qui commence par https://hc-ping.com/, et colle-la ici.")),
      el("label", {}, "Adresse de la surveillance", url), el("p", {class: "sous"}, "Ce service voit seulement que le NAS est en ligne et l'adresse Internet de ta box. Aucun fichier, aucun nom."), erreur,
      el("div", {class: "actions"}, actif && stop, el("button", {type: "button", class: "bt", onclick: retour}, "Retour"), go)));
  }
  dessiner();
  const minuterie = setInterval(() => { if (d.isConnected) dessiner(); else clearInterval(minuterie); }, 1000);
}

// ---------- gestion des disques

function gererDisques() {
  const corps = el("div"), d = dialogue("Disques du NAS", [el("h2", {}, "Disques du NAS"), corps, el("div", {class: "actions"}, el("button", {type: "button", class: "bt plein", onclick: () => d.close()}, "Terminé"))], "large");
  let vu = "", change = false, occupe = false;
  const agir = (chemin, donnees, texte) => async () => {
    if (occupe) return;
    occupe = true;
    corps.classList.add("attente");
    try { afficher(await api("disques/" + chemin, donnees)); change = true; if (texte) message(texte); } catch (e) { erreur.textContent = e.message; }
    corps.classList.remove("attente");
    occupe = false;
  };
  const erreur = el("p", {class: "erreur", role: "alert"});
  const ligne = (nom, detail, ...boutons) => el("li", {}, el("span", {class: "pastille"}, icone("disque")), el("div", {class: "texte"}, el("b", {}, nom), el("p", {class: "sous num"}, detail)), el("div", {class: "boutons"}, boutons));
  const b = (libelle, f, classe = "cadre") => el("button", {type: "button", class: "bt " + classe, onclick: f}, libelle);
  function retirer(x) {
    const c = dialogue(`Retirer ${x.nom}`, [el("h2", {}, `Retirer « ${x.nom} » du NAS ?`), el("p", {}, "Ses fichiers restent sur le disque. Tu pourras l'ajouter de nouveau quand tu veux."),
      el("div", {class: "actions"}, el("button", {class: "bt", onclick: () => c.close()}, "Annuler"), el("button", {class: "bt plein", onclick() { c.close(); agir("retirer", {nom: x.nom})(); }}, "Retirer"))]);
  }
  function afficher(r) {
    const cle = JSON.stringify(r);
    if (cle === vu) return;
    vu = cle;
    erreur.textContent = "";
    corps.replaceChildren(erreur, el("ul", {class: "lignes-disques"}, r.ajoutes.map(x => ligne(x.nom, x.present ? `${taille(x.libre)} libres sur ${taille(x.total)}` : "Non branché",
        x.present && !x.interne && b("Éjecter", agir("ejecter", {nom: x.nom}, `Tu peux débrancher « ${x.nom} ».`)),
        r.ajoutes.length > 1 && b("Retirer", () => retirer(x), "")))),
      el("h3", {}, "À ajouter"),
      r.disponibles.length || !r.interne ? el("ul", {class: "lignes-disques"},
        r.disponibles.map(x => ligne(x.nom, [`${taille(x.libre)} libres sur ${taille(x.total)}`, x.format, x.time_machine && "sauvegarde Time Machine", x.lecture_seule && "lecture seule sur ce Mac"].filter(Boolean).join(", "),
          !x.time_machine && b("Ajouter", agir("ajouter", {nom: x.nom}, `« ${x.nom} » est sur le NAS.`), "plein"))),
        !r.interne && ligne("Disque interne du MacBook", "Un dossier « Stockage NAS » réservé au NAS", b("Ajouter", agir("interne", {}, "Le disque interne est sur le NAS."), "plein"))) : "",
      el("p", {class: "doux aide"}, "Branche un disque au MacBook : il apparaît ici en quelques secondes."));
  }
  (async function suivre() {
    if (!d.isConnected) return;
    if (!occupe) try { const r = await api("disques"); if (!occupe && d.isConnected) afficher(r); } catch (e) { erreur.textContent = e.message; if (!erreur.isConnected) corps.replaceChildren(erreur); }
    setTimeout(suivre, 3000);
  })();
  d.addEventListener("close", () => { if (change) router(); });
}

// ---------- envoi de fichiers

let vueActuelle = null, enCours = null;

const lireDossier = lecteur => new Promise((ok, non) => lecteur.readEntries(ok, non));
const lireFichier = entree => new Promise((ok, non) => entree.file(ok, non));
async function parcourir(entree, sous, sortie) {
  if (entree.name.startsWith(".")) return;  // .DS_Store et autres fichiers cachés
  if (entree.isFile) { sortie.push({f: await lireFichier(entree), sous}); return; }
  const lecteur = entree.createReader(), ici = sous ? `${sous}/${entree.name}` : entree.name;
  for (let lot; (lot = await lireDossier(lecteur)).length;) for (const e of lot) await parcourir(e, ici, sortie);
}

// Écarte ce qui est déjà là à l'identique (nom, taille et date) : un dépôt interrompu peut être refait.
async function dejaPresents(liste, dossier) {
  const connus = new Map();
  for (const sous of new Set(liste.map(x => x.sous))) {
    const c = [dossier, sous].filter(Boolean).join("/");
    try { connus.set(sous, new Map((await api("fichiers?chemin=" + encodeURIComponent(c))).elements.map(e => [e.nom.normalize(), e]))); } catch { /* dossier pas encore créé */ }
  }
  return liste.filter(({f, sous}) => {
    const e = connus.get(sous) && connus.get(sous).get(f.name.normalize());
    return !(e && e.taille === f.size && Math.abs(e.modifie - f.lastModified / 1000) < 2);
  });
}

function televerser({f, sous}, dossier, progres) {
  const x = new XMLHttpRequest();
  const fin = new Promise((ok, non) => {
    x.open("PUT", `/api/fichier?dossier=${encodeURIComponent(dossier)}&sous=${encodeURIComponent(sous)}&nom=${encodeURIComponent(f.name)}&date=${Math.round(f.lastModified)}`);
    x.setRequestHeader("X-Mon-NAS", "1");
    x.upload.onprogress = e => progres(e.loaded);
    x.onload = () => { if (x.status === 200) return ok(); let r = {}; try { r = JSON.parse(x.responseText); } catch { /* réponse vide */ } non(new Error(r.erreur || "envoi refusé")); };
    x.onerror = () => non(Object.assign(new Error("connexion interrompue"), {reseau: true}));
    x.onabort = () => non(new Error(""));
    x.send(f);
  });
  return {fin, arreter: () => x.abort()};
}

const pluriel = (n, un, plusieurs) => `${n} ${n > 1 ? plusieurs : un}`;

async function envoyer(liste, dossier) {
  const tous = liste.length;
  if (!tous) return message("Il n'y a aucun fichier à envoyer.");
  try {
    liste = await dejaPresents(liste, dossier);
    const besoin = liste.reduce((s, x) => s + x.f.size, 0), {libre} = await api("place?dossier=" + encodeURIComponent(dossier));
    if (besoin > libre) return signaler(`Pas assez de place : il faut ${taille(besoin)}, il reste ${taille(libre)}.`);
  } catch (e) { return signaler(e.message); }
  const ignores = tous - liste.length;
  if (!liste.length) return message(tous > 1 ? "Ces fichiers sont déjà sur le NAS." : "Ce fichier est déjà sur le NAS.");

  if (!enCours) {  // un seul bandeau de progression, même après plusieurs dépôts
    const t = el("span", {class: "num"}), p = el("progress", {max: 1, value: 0, "aria-label": "Progression de l'envoi"});
    const e = enCours = {file: [], total: 0, nombre: 0, fait: 0, numero: 0, reussis: 0, ignores: 0, finis: 0, t, p, arret: false, actifs: new Map()};
    e.noeud = el("div", {class: "message"}, t, p, el("button", {class: "bt", onclick() { e.arret = true; for (const envoi of e.actifs.keys()) envoi.arreter(); }}, "Arrêter"));
    document.getElementById("messages").append(e.noeud);
    setTimeout(vider);
  }
  enCours.file.push(...liste.map(x => ({x, dossier})));
  enCours.total += liste.reduce((s, x) => s + x.f.size, 0);
  enCours.nombre += liste.length;
  enCours.ignores += ignores;
}

// Trois fichiers à la fois : sur une liaison lointaine, chaque fichier perd du temps à démarrer.
const PARALLELES = 3;

async function vider() {
  const e = enCours, erreurs = [], retenir = ev => ev.preventDefault(), releves = [];
  addEventListener("beforeunload", retenir);
  function montrer() {
    const partis = [...e.actifs.values()].reduce((s, a) => s + a.partis, e.fait), t = performance.now();
    e.p.value = partis / (e.total || 1);
    // vitesse sur les dix dernières secondes
    if (!releves.length || t - releves[releves.length - 1].t > 400) releves.push({t, partis});
    while (releves.length > 2 && t - releves[0].t > 10000) releves.shift();
    const ecart = (t - releves[0].t) / 1000, vitesse = ecart > 1.5 ? (partis - releves[0].partis) / ecart : 0;
    const reste = vitesse > 0 ? (e.total - partis) / vitesse : 0;
    e.t.textContent = `${Math.min(e.numero, e.nombre)} sur ${e.nombre}` + (vitesse > 0 ? `, ${taille(vitesse)}/s` : "") + (reste > 60 ? `, ${duree(reste)}` : "");
  }
  async function ouvrier() {
    while (e.file.length && !e.arret) {
      const {x, dossier} = e.file.shift(), a = {partis: 0};
      e.numero++;
      for (let essai = 1; ; essai++) {  // une coupure de Wi-Fi ne fait plus échouer l'envoi : le fichier repart quand la liaison revient
        a.partis = 0;
        // le fichier a pu arriver en entier juste avant la coupure
        if (essai > 1) try { if (!(await dejaPresents([x], dossier)).length) { e.reussis++; break; } } catch { /* liaison pas encore revenue */ }
        const envoi = televerser(x, dossier, n => { a.partis = Math.min(n, x.f.size); montrer(); });
        e.actifs.set(envoi, a);
        montrer();
        let echec = null;
        try { await envoi.fin; } catch (err) { echec = err; }
        e.actifs.delete(envoi);
        if (!echec) { e.reussis++; break; }
        if (echec.reseau && essai < 5 && !e.arret) { await new Promise(ok => setTimeout(ok, essai * 3000)); if (!e.arret) continue; }
        else if (echec.message) erreurs.push(`${x.f.name} : ${echec.message}`);
        break;
      }
      e.fait += x.f.size;
      montrer();
      if (vueActuelle && ++e.finis % 25 === 0) vueActuelle.recharger();
    }
  }
  // un nouveau dépôt peut arriver pendant que les derniers fichiers partent
  while (e.file.length && !e.arret) await Promise.all(Array.from({length: PARALLELES}, ouvrier));
  if (vueActuelle) vueActuelle.recharger();
  removeEventListener("beforeunload", retenir);
  enCours = null;
  e.noeud.remove();
  if (erreurs.length === 1) signaler(erreurs[0]);
  else if (erreurs.length) signaler(`${erreurs.length} fichiers n'ont pas pu être envoyés. ${erreurs.slice(0, 5).join(" ; ")}${erreurs.length > 5 ? "…" : ""}`);
  const bilan = [e.reussis && pluriel(e.reussis, "fichier envoyé", "fichiers envoyés"), e.ignores && `${e.ignores} déjà sur le NAS`].filter(Boolean).join(", ");
  if (bilan) message(bilan + ".");
}

// Dépôt : sur un dossier ou un disque visé, sinon dans le dossier affiché
let glisse = null, visee = null;
const cadreDepot = el("div", {id: "depot", hidden: true}, el("p", {}));
document.body.append(cadreDepot);

function cible(ev) {
  const n = ev.target instanceof Element && ev.target.closest("[data-depot]");
  if (n) return {n, chemin: n.dataset.depot, nom: n.dataset.nom};
  if (!glisse && vueActuelle && vueActuelle.peut()) return {n: null, chemin: vueActuelle.chemin, nom: vueActuelle.chemin.split("/").pop() || "Fichiers"};
  return null;
}
function viser(c, affiche) {
  const bandeau = affiche && cadreDepot.hidden && document.querySelector(".bandeau");
  if (bandeau) bandeau.scrollIntoView({behavior: matchMedia("(prefers-reduced-motion:reduce)").matches ? "auto" : "smooth", block: "end"});
  if (visee && visee !== (c && c.n)) visee.classList.remove("visee");
  visee = c && c.n;
  if (visee) visee.classList.add("visee");
  cadreDepot.hidden = !affiche;
  cadreDepot.classList.toggle("plein", !!c && !c.n);
  cadreDepot.firstChild.textContent = c ? `${glisse ? "Déplacer" : "Déposer"} dans « ${c.nom} »` : "Vise un disque ou un dossier";
}
const accepte = ev => !document.querySelector("dialog, .entree") && (glisse || [...ev.dataTransfer.types].includes("Files"));

addEventListener("dragstart", ev => {
  const n = ev.target instanceof Element && ev.target.closest("[data-element]");
  if (!n) return ev.preventDefault();
  glisse = {chemin: n.dataset.element, nom: n.dataset.nom};
  ev.dataTransfer.effectAllowed = "move";
  ev.dataTransfer.setData("text/plain", glisse.nom);
});
addEventListener("dragend", () => { glisse = null; viser(null, false); });
addEventListener("dragover", ev => {
  ev.preventDefault();  // sinon le navigateur ouvrirait le fichier déposé
  if (!accepte(ev)) { ev.dataTransfer.dropEffect = "none"; return; }
  let c = cible(ev);
  if (c && glisse && (c.chemin === glisse.chemin || c.chemin === glisse.chemin.split("/").slice(0, -1).join("/"))) c = null;
  ev.dataTransfer.dropEffect = !c ? "none" : glisse ? "move" : "copy";
  viser(c, true);
});
addEventListener("dragleave", ev => { if (!ev.relatedTarget) viser(null, false); });
addEventListener("drop", essayer(async ev => {
  ev.preventDefault();
  const c = accepte(ev) && cible(ev), objet = glisse;
  glisse = null;
  viser(null, false);
  if (!c) return;
  if (objet) {
    const avant = objet.chemin.split("/").slice(0, -1).join("/");
    if (c.chemin === objet.chemin || c.chemin === avant) return;
    const {chemin} = await api("deplacer", {chemin: objet.chemin, vers: c.chemin});
    if (vueActuelle) vueActuelle.recharger();
    message(`« ${objet.nom} » est dans « ${c.nom} ».`, essayer(async () => { await api("deplacer", {chemin, vers: avant}); if (vueActuelle) vueActuelle.recharger(); }), "Annuler");
    return;
  }
  // À lire avant tout await : le navigateur vide la liste ensuite
  const entrees = [...ev.dataTransfer.items].filter(i => i.kind === "file").map(i => i.webkitGetAsEntry ? i.webkitGetAsEntry() : null);
  const simples = [...ev.dataTransfer.files], liste = [];
  if (entrees.length && entrees.every(Boolean)) for (const e of entrees) await parcourir(e, "", liste);
  else liste.push(...simples.map(f => ({f, sous: ""})));
  await envoyer(liste, c.chemin);
}));

// ---------- fichiers

const trier = l => [...l].sort((a, b) => (b.genre === "dossier") - (a.genre === "dossier") || a.nom.localeCompare(b.nom, "fr", {numeric: true, sensitivity: "base"}));

function apercu(e) {
  const boite = el("span", {class: "apercu"}, e.disque ? icone("disque") : e.genre === "dossier" ? iconeDossier() : icone(e.genre));
  if (["image", "video", "pdf"].includes(e.genre) && e.modifie) {
    const veille = new IntersectionObserver(v => {
      if (!v[0].isIntersecting) return;
      veille.disconnect();
      const img = el("img", {alt: "", decoding: "async"});
      img.addEventListener("load", () => boite.replaceChildren(img));
      img.src = urlMini(e);
    }, {rootMargin: "300px"});
    veille.observe(boite);
  }
  return boite;
}

async function fichiers(chemin) {
  arreterSuivi();
  const moi = generation;
  let creer, envoi, racineCommune = false, elements = [], mode = memo.lire("affichage", "grille");
  const grille = el("ul", {class: "grille"}), infos = el("p", {class: "doux"}), zone = el("div", {}, infos, grille);
  const morceaux = chemin ? chemin.split("/") : [];
  const choix = el("input", {type: "file", multiple: true, hidden: true, onchange() { envoyer([...choix.files].map(f => ({f, sous: ""})), chemin); choix.value = ""; }});
  let attente;
  const recherche = el("input", {class: "champ", type: "search", placeholder: "Chercher dans tout le NAS", "aria-label": "Chercher dans tout le NAS", oninput() {
    clearTimeout(attente);
    attente = setTimeout(charger, 350);
  }});
  const vue = el("button", {type: "button", class: "bt", onclick() { mode = mode === "grille" ? "liste" : "grille"; memo.ecrire("affichage", mode); dessiner(); }});

  cadre("fichiers", [el("div", {class: "outils"},
    el("nav", {class: "fil", "aria-label": "Emplacement"}, morceaux.length ? el("a", {href: "#/fichiers"}, "Fichiers") : el("b", {}, "Fichiers"),
      morceaux.map((m, i) => ["/", i === morceaux.length - 1 ? el("b", {}, m) : el("a", {href: lien(morceaux.slice(0, i + 1).join("/")), draggable: "false", "data-depot": morceaux.slice(0, i + 1).join("/"), "data-nom": m}, m)]).flat()),
    recherche, vue,
    creer = bouton("dossiers", "Nouveau dossier", () => formulaire("Nouveau dossier", [{nom: "nom", libelle: "Nom", dossier: true}], "Créer", async nom => { await api("dossier", {dossier: chemin, nom}); charger(); }), "cadre"),
    envoi = bouton("envoi", "Envoyer", () => choix.click(), "plein"), choix), zone]);

  if (!chemin) recherche.after(el("button", {type: "button", class: "bt cadre", onclick: () => partager(), "aria-label": "Liens de partage"}, icone("lien"), el("span", {}, "Liens de partage")),
    el("button", {type: "button", class: "bt cadre", onclick: gererDisques, "aria-label": "Gérer les disques"}, icone("disque"), el("span", {}, "Gérer les disques")));
  vueActuelle = {chemin, recharger: () => moi === generation && charger(), peut: () => !racineCommune};

  let demande = 0;
  async function charger() {
    const q = recherche.value.trim(), n = ++demande;
    try {
      const r = await api(q.length > 1 ? "recherche?q=" + encodeURIComponent(q) : "fichiers?chemin=" + encodeURIComponent(chemin));
      if (moi !== generation || n !== demande) return;
      elements = trier(r.elements);
      if (q.length <= 1) creer.hidden = envoi.hidden = racineCommune = !!r.stockages;
      infos.textContent = q.length > 1 ? `${elements.length} résultat${elements.length > 1 ? "s" : ""}${r.complet ? "" : " (liste incomplète, précise ta recherche)"}` : "";
      dessiner(q.length > 1);
    } catch (e) {
      if (moi === generation && n === demande) { infos.textContent = ""; grille.replaceChildren(el("li", {class: "vide"}, e.message)); }
    }
  }
  function dessiner(enRecherche = recherche.value.trim().length > 1) {
    grille.classList.toggle("liste", mode === "liste");
    const l = mode === "liste" ? "Afficher en grille" : "Afficher en liste";
    vue.replaceChildren(icone(mode === "liste" ? "grille" : "liste"));
    vue.setAttribute("aria-label", l); vue.title = l;
    zone.querySelector(".vide")?.remove();
    grille.replaceChildren(...elements.map(e => {
      const detail = enRecherche ? e.chemin.split("/").slice(0, -1).join("/") || "Fichiers" : e.disque ? (e.present ? "Stockage" : "Non branché") : e.genre === "dossier" ? jour(e.modifie) : `${taille(e.taille)} · ${jour(e.modifie)}`;
      const dedans = [apercu(e), el("span", {class: "infos"}, el("span", {class: "nom", title: e.nom}, e.nom), el("span", {class: "doux num"}, detail))];
      return el("li", {class: "element", draggable: e.disque ? null : "true", "data-element": e.disque ? null : e.chemin, "data-nom": e.nom, "data-depot": e.genre === "dossier" ? e.chemin : null},
        e.genre === "dossier" ? el("a", {class: "ouvrir", href: lien(e.chemin)}, dedans) : el("button", {type: "button", class: "ouvrir", onclick: () => ouvrir(e)}, dedans),
        !e.disque && boutonIcone("points", `Actions pour ${e.nom}`, () => menu(e), "plus"));
    }));
    if (!elements.length) zone.append(el("p", {class: "vide"}, enRecherche ? "Aucun fichier ne porte ce nom." : "Ce dossier est vide. Glisse des fichiers ou des dossiers ici."));
  }

  const jeter = essayer(async e => {
    const {id} = await api("jeter", {chemin: e.chemin});
    if (moi === generation) charger();
    message(`« ${e.nom} » est dans la corbeille.`, essayer(async () => { await api("restaurer", {id}); if (moi === generation) charger(); }), "Annuler");
  });
  function menu(e) {
    const fermer = f => () => { d.close(); f(); };
    const d = dialogue(e.nom, [el("h2", {}, e.nom), el("div", {class: "menu"},
      e.genre !== "dossier" && el("a", {class: "bt", href: urlFichier(e.chemin, true), download: e.nom, onclick: () => d.close()}, icone("telecharger"), "Télécharger"),
      e.genre !== "dossier" && el("button", {class: "bt", onclick: fermer(() => partager(e))}, icone("lien"), "Partager avec un lien"),
      e.genre === "dossier" && el("button", {class: "bt", onclick: fermer(() => creerGalerie(e.chemin))}, icone("image"), "Créer une galerie client"),
      el("button", {class: "bt", onclick: fermer(() => formulaire("Renommer", [{nom: "nom", libelle: "Nouveau nom", valeur: e.nom, dossier: e.genre === "dossier"}], "Renommer", async nom => { await api("renommer", {chemin: e.chemin, nom}); charger(); }))}, icone("crayon"), "Renommer"),
      el("button", {class: "bt danger", onclick: fermer(() => jeter(e))}, icone("corbeille"), "Mettre à la corbeille"))]);
  }

  function ouvrir(e) {
    const voir = x => ["image", "video", "son", "pdf"].includes(x.genre);
    if (!voir(e)) return menu(e);
    const visibles = elements.filter(voir);
    let i = visibles.indexOf(e);
    const nom = el("p"), scene = el("div", {class: "scene"}), dl = el("a", {class: "bt", "aria-label": "Télécharger", title: "Télécharger"}, icone("telecharger"));
    function montrer(pas) {
      i = (i + pas + visibles.length) % visibles.length;
      const x = visibles[i], url = urlFichier(x.chemin);
      nom.textContent = x.nom;
      dl.href = urlFichier(x.chemin, true);
      const rate = () => scene.replaceChildren(el("p", {class: "vide"}, "Aperçu impossible ici. Télécharge le fichier pour l'ouvrir."));
      scene.replaceChildren(
        x.genre === "image" ? el("img", {src: urlMini(x, true), alt: x.nom, onerror() { if (/\.(jpe?g|png|gif|webp)$/i.test(x.nom) && !this.dataset.brut) { this.dataset.brut = 1; this.src = url; } else rate(); }}) :
        x.genre === "video" ? el("video", {src: url, controls: true, autoplay: true, playsinline: true, onerror: rate}) :
        x.genre === "son" ? el("audio", {src: url, controls: true, autoplay: true, onerror: rate}) : el("iframe", {src: url, title: x.nom}));
    }
    const d = dialogue(e.nom, [el("header", {}, nom, visibles.length > 1 && [boutonIcone("gauche", "Précédent", () => montrer(-1)), boutonIcone("droite", "Suivant", () => montrer(1))], dl, boutonIcone("croix", "Fermer", () => d.close())), scene], "vue");
    d.addEventListener("keydown", k => {
      if (["VIDEO", "AUDIO"].includes(k.target.tagName) || visibles.length < 2) return;
      if (k.key === "ArrowLeft") montrer(-1);
      if (k.key === "ArrowRight") montrer(1);
    });
    let x0 = null;
    scene.addEventListener("touchstart", t => { x0 = t.touches.length === 1 ? t.touches[0].clientX : null; }, {passive: true});
    scene.addEventListener("touchend", t => {
      if (x0 == null || visibles.length < 2 || visibles[i].genre !== "image") return;
      const dx = t.changedTouches[0].clientX - x0;
      if (Math.abs(dx) > 60) montrer(dx > 0 ? -1 : 1);
    });
    montrer(0);
  }

  charger();
}

// ---------- galeries clients

const ligneCopie = (nom, v) => { const b = el("button", {type: "button", class: "bt cadre", onclick: () => copier(v, b)}, "Copier"); return el("div", {class: "a-copier"}, el("div", {}, el("p", {class: "sous"}, nom), el("p", {class: "valeur-copie"}, v)), b); };
const choixListe = (nom, titre, options, actuel) => el("fieldset", {}, el("legend", {}, titre), el("div", {class: "durees"}, options.map(([v, t]) => el("label", {class: "duree"}, el("input", {type: "radio", name: nom, value: v, checked: v === actuel}), el("span", {}, t)))));
const interrupteur = (nom, titre, actuel) => el("label", {class: "coche"}, el("input", {type: "checkbox", name: nom, checked: actuel}), el("span", {}, titre));
const TELECHARGER = [["non", "Aucun"], ["web", "Format web"], ["original", "Originaux"]];

function etatGalerie(g) {
  if (g.pause) return "En pause, trop de mots de passe faux";
  if (g.fin * 1000 < Date.now()) return "Expirée";
  if (!g.present) return "Disque non branché";
  if (g.prets < g.photos) return `Préparation ${g.prets} sur ${g.photos}`;
  return `En ligne jusqu'au ${jour(g.fin)}`;
}
const vignetteGalerie = g => el("span", {class: "apercu"}, g.vignette && g.present ? el("img", {alt: "", src: urlMini(g.vignette, true), loading: "lazy"}) : icone("image"));

function identifiants(g, titre) {
  const d = dialogue(titre, [el("h2", {}, titre), el("p", {class: "doux"}, `Valable jusqu'au ${echeance(g.fin)}.`), ligneCopie("Lien", g.url), ligneCopie("Mot de passe", g.motdepasse),
    el("p", {class: "aide"}, "Note le mot de passe maintenant, il ne sera plus affiché. Envoie-le par un autre moyen que le lien, par exemple par SMS."),
    el("p", {class: "doux aide"}, "Le NAS prépare les aperçus. Attends la fin avant d'envoyer le lien, surtout pour une grande série."),
    el("div", {class: "actions"}, navigator.share && el("button", {type: "button", class: "bt gauche", onclick: () => navigator.share({title: g.nom, text: g.nom, url: g.url}).catch(() => {})}, "Envoyer le lien"),
      el("button", {type: "button", class: "bt plein", onclick: () => d.close()}, "Terminé"))], "large");
  d.addEventListener("close", () => { if (location.hash === "#/galeries/" + g.id) galerie(g.id); else location.hash = "#/galeries/" + g.id; });
}

function reglagesGalerie(g, titreFenetre, bouton, action, plus) {
  const erreur = el("p", {class: "erreur", role: "alert"}), go = el("button", {class: "bt plein"}, bouton);
  const champ = (nom, titre, valeur, exemple, props = {}) => el("label", {}, titre, el("input", {class: "champ", name: nom, value: valeur || "", placeholder: exemple, autocomplete: "off", ...props}));
  const d = dialogue(titreFenetre, el("form", {async onsubmit(e) {
    e.preventDefault();
    const f = new FormData(e.target), q = {titre: f.get("titre"), sous_titre: f.get("sous_titre"), marque: f.get("marque"), theme: f.get("theme"), telecharger: f.get("telecharger"), favoris: f.has("favoris")};
    if (f.get("jours")) q.jours = Number(f.get("jours"));
    go.disabled = true; erreur.replaceChildren();
    try { const r = await action(q); d.close(); if (plus) plus(r); }
    catch (x) { erreur.replaceChildren(x.message, x.lien ? el("a", {href: x.lien, target: "_blank", rel: "noopener noreferrer", class: "lien"}, " Ouvrir la page d'autorisation") : ""); go.disabled = false; }
  }}, el("h2", {}, titreFenetre), g.dossier && el("p", {class: "doux"}, g.dossier),
    champ("titre", "Titre", g.nom, "Mariage de Léa et Tom", {required: true, maxlength: 90}), champ("sous_titre", "Date ou lieu (facultatif)", g.sous_titre, "12 juin 2027, Colmar", {maxlength: 120}),
    champ("marque", "Ton nom ou ta marque (facultatif)", g.marque, "Studio Horizon", {maxlength: 60}),
    choixListe("theme", "Ambiance", [["clair", "Claire"], ["nuit", "Sombre"]], g.theme || "clair"),
    choixListe("telecharger", "Téléchargement autorisé", TELECHARGER, g.telecharger || "web"),
    el("p", {class: "sous"}, "Le format web fait 2048 pixels, sans position GPS. Les originaux gardent toutes leurs métadonnées, y compris le lieu. Les vidéos sont toujours fournies telles quelles."),
    interrupteur("favoris", "Le client peut choisir ses favoris et t'envoyer sa sélection", g.favoris !== false),
    choixListe("jours", g.id ? "Prolonger à partir d'aujourd'hui" : "En ligne pendant", [...(g.id ? [["", "Ne pas changer"]] : []), [7, "7 jours"], [30, "30 jours"], [90, "90 jours"]], g.id ? "" : 30),
    erreur, el("div", {class: "actions"}, el("button", {type: "button", class: "bt", onclick: () => d.close()}, "Annuler"), go)), "large");
}
const creerGalerie = essayer(async chemin => {
  const e = await api("galeries");
  if (!e.actif) return partager(null, () => creerGalerie(chemin));
  reglagesGalerie({nom: chemin.split("/").pop(), dossier: chemin, marque: e.marque}, "Nouvelle galerie", "Créer la galerie", q => api("galeries/creer", {...q, chemin}), r => identifiants(r, "La galerie est créée"));
});

// Choix du dossier depuis l'écran Galeries
function choisirDossier() {
  const liste = el("div", {class: "menu defile-dossiers"}), titre = el("p", {class: "doux"}), go = el("button", {type: "button", class: "bt plein", disabled: true, onclick() { d.close(); creerGalerie(ici); }}, "Choisir ce dossier");
  let ici = "";
  const d = dialogue("Choisir un dossier", [el("h2", {}, "Quel dossier montrer ?"), titre, liste, el("div", {class: "actions"}, el("button", {type: "button", class: "bt", onclick: () => d.close()}, "Annuler"), go)], "large");
  async function aller(chemin) {
    try {
      const r = await api("fichiers?chemin=" + encodeURIComponent(chemin)), l = trier(r.elements.filter(e => e.genre === "dossier")), n = r.elements.filter(e => ["image", "video"].includes(e.genre)).length;
      ici = chemin;
      titre.textContent = chemin ? `${chemin}, ${pluriel(n, "photo ou vidéo", "photos et vidéos")}` : "Ouvre le dossier de tes photos. Ses sous-dossiers deviendront des chapitres.";
      go.disabled = !chemin || !!r.stockages || (!n && !l.length);
      liste.replaceChildren(...[chemin && el("button", {type: "button", class: "bt", onclick: () => aller(chemin.split("/").slice(0, -1).join("/"))}, icone("retour"), "Dossier précédent"),
        ...l.map(e => el("button", {type: "button", class: "bt", disabled: e.disque && !e.present, onclick: () => aller(e.chemin)}, icone(e.disque ? "disque" : "dossier"), el("span", {class: "coupe"}, e.nom)))].filter(Boolean));
      if (!chemin && l.length === 1 && l[0].disque) aller(l[0].chemin);
    } catch (x) { titre.textContent = x.message; }
  }
  aller("");
}

function suivreGaleries(moi, charger) {
  const t = setInterval(() => { if (moi !== generation) clearInterval(t); else if (!document.hidden && !document.querySelector("dialog")) charger(); }, 5000);
}

async function galeries() {
  arreterSuivi();
  const moi = generation, liste = el("ul", {class: "grille galeries"}), vide = el("div", {class: "vide", hidden: true});
  cadre("galeries", [el("div", {class: "outils"}, el("div", {class: "fil"}, el("b", {}, "Galeries")), bouton("plus", "Nouvelle galerie", choisirDossier, "plein")), liste, vide]);
  const charger = async () => {
    try {
      const {galeries: l} = await api("galeries");
      if (moi !== generation) return;
      vide.hidden = l.length > 0;
      vide.replaceChildren(el("p", {}, "Montre un dossier de photos à un client avec un lien et un mot de passe. Il les voit en grand, choisit ses favoris et les télécharge si tu l'autorises."));
      const c = JSON.stringify(l);
      if (c === liste.dataset.cle) return;
      liste.dataset.cle = c;
      liste.replaceChildren(...l.map(g => el("li", {class: "element" + (g.ouverte ? "" : " fermee")}, el("a", {class: "ouvrir", href: "#/galeries/" + g.id}, vignetteGalerie(g),
        el("span", {class: "infos"}, el("span", {class: "nom"}, g.nom), el("span", {class: "doux num"}, etatGalerie(g)), g.selections > 0 && el("span", {class: "doux num"}, pluriel(g.selections, "sélection reçue", "sélections reçues")))))));
    } catch (e) { if (moi === generation && e.message && !liste.children.length) { vide.hidden = false; vide.replaceChildren(el("p", {}, e.message)); } }
  };
  await charger();
  suivreGaleries(moi, charger);
}

async function galerie(id) {
  arreterSuivi();
  const moi = generation, corps = el("div");
  cadre("galeries", [corps]);
  let cle = "", g;
  async function charger() {
    try { g = await api("galeries/detail?id=" + id); }
    catch (e) { if (moi === generation && e.message) corps.replaceChildren(el("p", {class: "vide"}, e.message)); return; }
    if (moi !== generation) return;
    const nouvelle = JSON.stringify({...g, prets: g.prets === g.photos});
    if (nouvelle !== cle) { cle = nouvelle; dessiner(); }
    else corps.querySelector("dd").textContent = etatGalerie(g);  // l'avancement seul : la page ne bouge pas
  }
  const agir = f => essayer(async () => { await f(); await charger(); });
  function dessiner() {
    const copie = el("button", {type: "button", class: "bt plein", onclick: () => copier(g.url, copie)}, "Copier le lien");
    corps.replaceChildren(
      el("div", {class: "outils"}, el("nav", {class: "fil", "aria-label": "Emplacement"}, el("a", {href: "#/galeries"}, "Galeries"), "/", el("b", {}, g.nom)),
        bouton("crayon", "Modifier", () => reglagesGalerie(g, "Modifier la galerie", "Enregistrer", q => api("galeries/modifier", {...q, id}), charger), "cadre"),
        g.ouverte && el("a", {class: "bt cadre", href: g.url, target: "_blank", rel: "noopener noreferrer", "aria-label": "Voir comme le client"}, icone("fleche"), el("span", {}, "Voir comme le client")),
        g.ouverte && copie),
      el("div", {class: "fiche-galerie"}, vignetteGalerie(g), el("div", {},
        el("dl", {}, [["État", etatGalerie(g)], ["Contenu", pluriel(g.photos, "photo ou vidéo", "photos et vidéos")], ["Dossier", g.dossier], ["Ouvertures", String(g.visites)], ["Téléchargements", g.telecharger === "non" ? "Non autorisés" : `${g.recus}, ${g.telecharger === "web" ? "format web" : "originaux"}`]].map(([a, b]) => [el("dt", {}, a), el("dd", {class: "num"}, b)])),
        el("div", {class: "boutons-galerie"},
          el("button", {type: "button", class: "bt cadre", onclick: agir(async () => { const r = await api("galeries/actualiser", {id}); message(r.photos === r.avant ? "La liste des photos est à jour." : `${pluriel(r.photos, "photo", "photos")} dans la galerie, ${r.avant} avant.`); })}, "Actualiser les photos"),
          el("button", {type: "button", class: "bt cadre", onclick: () => confirmer("Changer le mot de passe ?", "L'ancien ne fonctionnera plus et les personnes déjà entrées devront saisir le nouveau.", "Changer", async () => identifiants(await api("galeries/motdepasse", {id}), "Nouveau mot de passe"))}, "Nouveau mot de passe"),
          el("button", {type: "button", class: "bt cadre danger", onclick: () => confirmer("Supprimer la galerie ?", "Le lien et les sélections reçues disparaissent. Tes photos restent sur le NAS.", "Supprimer", async () => { await api("galeries/supprimer", {id}); location.hash = "#/galeries"; })}, "Supprimer")))),
      el("p", {class: "sous aide"}, "La liste est figée : une photo ajoutée au dossier reste privée tant que tu n'as pas touché « Actualiser les photos »."),
      g.favoris && el("section", {class: "bloc-galerie"}, el("h2", {}, "Sélections reçues"), g.choix.length ? g.choix.map(selection) : el("p", {class: "doux"}, "Aucune pour l'instant. Tu peux être prévenu en activant « Nouveautés » dans les notifications.")),
      el("section", {class: "bloc-galerie"}, el("h2", {}, "Photo de couverture"), el("p", {class: "doux"}, "Touche une photo pour la mettre en couverture."),
        el("div", {class: "planche"}, g.images.filter(x => !x.film).slice(0, 300).map(x => el("button", {type: "button", "aria-label": `Mettre ${x.nom} en couverture`, "aria-pressed": String(x.i === g.couverture), onclick: agir(() => api("galeries/modifier", {id, couverture: x.i}))}, apercu({...x, genre: "image"}))))));
  }
  function selection(s) {
    const images = s.photos.map(i => g.images.find(x => x.i === i)), sans = images.map(x => x.nom.replace(/\.[^.]+$/, ""));
    const b = el("button", {type: "button", class: "bt cadre", onclick: () => copier(sans.join(", "), b)}, "Copier les noms");
    return el("article", {class: "selection"}, el("div", {class: "entete-selection"}, el("div", {}, el("h3", {}, s.nom), el("p", {class: "sous num"}, `${pluriel(images.length, "photo", "photos")}, le ${jour(s.date)}`)), b,
      boutonIcone("croix", `Supprimer la sélection de ${s.nom}`, () => confirmer("Supprimer cette sélection ?", `Celle de ${s.nom} ne sera plus visible ici.`, "Supprimer", async () => { await api("galeries/selection/supprimer", {id, nom: s.nom}); await charger(); }))),
      s.mot && el("p", {class: "mot"}, s.mot), el("div", {class: "planche petite"}, images.map(x => el("span", {title: x.nom}, x.film ? el("span", {class: "apercu"}, icone("video")) : apercu({...x, genre: "image"})))));
  }
  await charger();
  suivreGaleries(moi, charger);
}
function confirmer(titre, texte, libelle, action) {
  const erreur = el("p", {class: "erreur", role: "alert"}), go = el("button", {type: "button", class: "bt plein", async onclick() { go.disabled = true; try { await action(); d.close(); } catch (e) { erreur.textContent = e.message; go.disabled = false; } }}, libelle);
  const d = dialogue(titre, [el("h2", {}, titre), el("p", {}, texte), erreur, el("div", {class: "actions"}, el("button", {type: "button", class: "bt", onclick: () => d.close()}, "Annuler"), go)]);
}

// ---------- corbeille

async function corbeille() {
  arreterSuivi();
  const moi = generation, liste = el("ul", {class: "grille liste"}), vide = el("p", {class: "vide", hidden: true}, "La corbeille est vide.");
  let nombre = 0;
  const vider = el("button", {type: "button", class: "bt cadre danger", hidden: true, onclick() {
    const d = dialogue("Vider la corbeille", [el("h2", {}, "Vider la corbeille ?"), el("p", {}, `${nombre} élément${nombre > 1 ? "s seront supprimés" : " sera supprimé"} définitivement, sans récupération possible.`),
      el("div", {class: "actions"}, el("button", {class: "bt", onclick: () => d.close()}, "Annuler"), el("button", {class: "bt plein", onclick: essayer(async () => { d.close(); await api("vider", {}); charger(); })}, "Supprimer définitivement"))]);
  }}, "Vider la corbeille");
  cadre("corbeille", [el("div", {class: "outils"}, el("div", {class: "fil"}, el("b", {}, "Corbeille")), vider), liste, vide]);
  const charger = essayer(async () => {
    const {elements} = await api("corbeille");
    if (moi !== generation) return;
    nombre = elements.length;
    vider.hidden = !nombre;
    vide.hidden = !!nombre;
    liste.replaceChildren(...elements.map(e => el("li", {class: "element"}, el("div", {class: "ouvrir"}, apercu(e),
      el("span", {class: "infos"}, el("span", {class: "nom"}, e.nom), el("span", {class: "doux"}, `${e.chemin.split("/").slice(0, -1).join("/") || "Fichiers"} · jeté le ${jour(e.date)}`)),
      bouton("retour", "Restaurer", essayer(async () => { const r = await api("restaurer", {id: e.id}); message(`Restauré : ${r.chemin}`); charger(); }))))));
  });
  charger();
}

// ---------- navigation

function router() {
  document.querySelectorAll("dialog").forEach(d => d.close());
  const h = location.hash;
  scrollTo(0, 0);
  const m = h.match(/^#\/maj\/(\d{1,4}(?:\.\d{1,4}){1,3})\/([A-Z2-7]{4}(?:-[A-Z2-7]{4}){4})$/);
  if (m) ouvrirMaj(m);
  else if (h.startsWith("#/fichiers")) fichiers(h.slice(11).split("/").map(decodeURIComponent).join("/"));
  else if (h === "#/corbeille") corbeille();
  else if (h === "#/galeries") galeries();
  else if (/^#\/galeries\/[0-9a-f]{12}$/.test(h)) galerie(h.slice(11));
  else accueil();
}
// lien de mise à jour : #/maj/2.6/XXXX-XXXX-XXXX-XXXX-XXXX
async function ouvrirMaj(m) {
  let e;
  try { e = await api("etat"); } catch { return; }  // non connecté : la page de connexion s'affiche et reprend ensuite ce lien
  history.replaceState(null, "", "#/");
  accueil();
  if (plusRecente(m[1], e.version)) mettreAJour(e, {version: m[1], code: m[2]});
  else dialogue("Mon NAS est à jour", el("div", {}, el("h2", {}, "C'est déjà fait"), el("p", {}, `La version ${e.version} est installée.`)));
}
addEventListener("hashchange", router);
if (location.hash === "#/?notifications") { history.replaceState(null, "", "/#/"); router(); centre.ouvrir(); } else router();
