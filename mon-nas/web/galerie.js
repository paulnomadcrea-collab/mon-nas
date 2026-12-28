"use strict";
// Page publique d'une galerie. Aucune fonction du tableau de bord ici.
(async () => {
  const base = location.pathname.replace(/\/$/, "");
  const el = (tag, props = {}, ...enfants) => {
    const n = document.createElement(tag);
    for (const [k, v] of Object.entries(props)) {
      if (v == null || v === false) continue;
      if (k.startsWith("on")) n.addEventListener(k.slice(2), v); else n.setAttribute(k, v === true ? "" : v);
    }
    n.append(...enfants.flat(3).filter(e => e != null && e !== false));
    return n;
  };
  const TRACES = {coeur: "M12 20s-7.5-4.6-7.5-10.2A4.3 4.3 0 0 1 12 7a4.3 4.3 0 0 1 7.500 2.800C19.500 15.400 12 20 12 20z", bas: "M12 4v11M7 10l5 5 5-5M5 20h14",
    croix: "M6 6l12 12M18 6L6 18", gauche: "M15 5l-7 7 7 7", droite: "M9 5l7 7-7 7", lecture: "M7 5l12 7-12 7z"};
  const icone = nom => {
    const s = document.createElementNS("http://www.w3.org/2000/svg", "svg"), p = document.createElementNS("http://www.w3.org/2000/svg", "path");
    s.setAttribute("viewBox", "0 0 24 24"); s.setAttribute("aria-hidden", "true"); p.setAttribute("d", TRACES[nom]); s.append(p);
    return s;
  };
  const taille = o => { const u = ["o", "Ko", "Mo", "Go"]; let i = 0; while (o >= 1000 && i < 3) { o /= 1000; i++; } return o.toLocaleString("fr-FR", {maximumFractionDigits: i > 2 ? 1 : 0}) + " " + u[i]; };
  const chapitre = s => s.replace(/^\d{1,2}[ ._-]+(?=\S)/, "");  // « 2 Cérémonie » : le numéro ne sert qu'à ranger
  const pluriel = (n, un, des) => `${n} ${n > 1 ? des : un}`;
  let avisEnCours;
  function avis(t) {
    clearTimeout(avisEnCours); document.getElementById("avis")?.remove();
    const a = el("div", {id: "avis", role: "status"}, t);
    (document.querySelector("dialog[open]") || document.body).append(a);
    avisEnCours = setTimeout(() => a.remove(), 4500);
  }
  const panne = t => document.body.replaceChildren(el("main", {class: "panne"}, el("p", {}, t), el("p", {}, el("button", {class: "bt plein", onclick: () => location.reload()}, "Réessayer"))));

  let g;
  try {
    const r = await fetch(base + "/donnees", {cache: "no-store"});
    if (r.status === 401) return location.reload();
    if (!r.ok) throw 0;
    g = await r.json();
  } catch { return panne("La galerie est momentanément indisponible. Réessayez dans quelques minutes."); }
  document.documentElement.classList.toggle("nuit", g.theme === "nuit");

  // ---------- chargement des images : six à la fois, une nouvelle tentative en cas d'échec
  const attente = [];
  let actives = 0;
  function suivante() {
    while (actives < 6 && attente.length) {
      const {img, url, essai, devant} = attente.shift();
      actives++;
      const fin = ok => {
        actives--;
        img.onload = img.onerror = null;
        if (ok) img.classList.add("la");
        else if (essai < 3) setTimeout(() => { attente.push({img, url, essai: essai + 1, devant}); suivante(); }, 1200 * (essai + 1));
        suivante();
      };
      img.onload = () => fin(true); img.onerror = () => fin(false);
      img.src = url + (essai ? "?e=" + essai : "");
    }
  }
  const charger = (img, url, devant) => { attente[devant ? "unshift" : "push"]({img, url, essai: 0}); suivante(); };
  const veille = new IntersectionObserver(v => { for (const x of v) if (x.isIntersecting) { veille.unobserve(x.target); charger(x.target, x.target.dataset.u); } }, {rootMargin: "700px"});

  // ---------- favoris, gardés dans ce navigateur jusqu'à l'envoi
  const cle = "favoris:" + base;
  let favoris = new Set();
  try { favoris = new Set(JSON.parse(localStorage.getItem(cle) || "[]")); } catch { /* navigation privée */ }
  favoris = new Set(g.photos.map(p => p.i).filter(i => favoris.has(i)));
  const compte = el("span"), voirFavoris = el("button", {type: "button", class: "bt coeur", "aria-pressed": "false", onclick: () => afficher(!filtre)}, icone("coeur"), compte);
  let filtre = false;
  function marquer() {
    compte.textContent = favoris.size || "";
    voirFavoris.setAttribute("aria-label", favoris.size ? `Voir mes ${pluriel(favoris.size, "favori", "favoris")}` : "Mes favoris");
    for (const b of document.querySelectorAll("[data-coeur]")) b.setAttribute("aria-pressed", favoris.has(Number(b.dataset.coeur)));
  }
  function basculer(i) {
    if (!favoris.delete(i)) favoris.add(i);
    try { localStorage.setItem(cle, JSON.stringify([...favoris])); } catch { /* navigation privée */ }
    marquer();
    if (filtre && !document.querySelector("dialog[open]")) afficher(true);
  }
  const coeur = i => el("button", {type: "button", class: "coeur", "data-coeur": i, "aria-pressed": String(favoris.has(i)), "aria-label": "Favori", onclick: e => basculer(Number(e.currentTarget.dataset.coeur))}, icone("coeur"));

  // ---------- grille
  const contenu = el("div", {class: "contenu"}), parties = el("div", {class: "parties"});
  const noms = [...new Set(g.photos.map(p => p.s))];
  function grille(photos) {
    return el("ul", {class: "photos"}, photos.map(p => {
      const img = el("img", {alt: "", decoding: "async", "data-u": `${base}/p/${p.i}`});
      const c = el("li", {class: "photo"}, el("button", {type: "button", "aria-label": `${p.v ? "Lire" : "Agrandir"} ${p.nom}`, onclick: () => visionner(photos, photos.indexOf(p))}, img), p.v && el("span", {class: "film"}, icone("lecture")), g.favoris && coeur(p.i));
      c.style.setProperty("--r", Math.max(.4, Math.min(3, p.l / p.h)).toFixed(4));
      veille.observe(img);
      return c;
    }));
  }
  const versPhotos = behavior => scrollTo({top: document.querySelector(".couverture").offsetHeight, behavior});  // la barre est collante : viser son point de départ
  function afficher(seulement) {
    const changement = filtre !== seulement;
    filtre = seulement;
    voirFavoris.setAttribute("aria-pressed", seulement);
    parties.hidden = false;
    if (seulement) {
      const l = g.photos.filter(p => favoris.has(p.i));
      contenu.replaceChildren(el("div", {class: "choix"}, el("h2", {}, l.length ? pluriel(l.length, "favori", "favoris") : "Mes favoris"),
        el("button", {type: "button", class: "bt", onclick: () => afficher(false)}, "Toutes les photos"),
        l.length > 0 && g.telecharger !== "non" && el("a", {class: "bt", href: `${base}/zip?photos=${l.map(p => p.i).join(",")}`}, icone("bas"), "Télécharger"),
        l.length > 0 && el("button", {type: "button", class: "bt plein", onclick: envoyer}, "Envoyer ma sélection")),
        l.length ? grille(l) : el("p", {class: "vide"}, "Touchez le cœur d'une photo pour l'ajouter ici, puis envoyez votre sélection."));
    } else contenu.replaceChildren(...noms.map((s, n) => el("section", {class: "partie", id: "partie-" + n}, s && el("h2", {}, chapitre(s)), grille(g.photos.filter(p => p.s === s)))));
    if (changement) versPhotos("instant");
  }

  // ---------- plein écran
  function visionner(liste, i) {
    const compteur = el("p"), scene = el("div", {class: "scene"}), c = g.favoris && coeur(0), avant = document.activeElement;
    if (c) c.classList.add("bt");
    const bas = g.telecharger !== "non" && el("a", {class: "bt", "aria-label": "Télécharger", title: "Télécharger", onclick: enregistrer}, icone("bas"));
    const d = el("dialog", {class: "visionneuse", "aria-label": "Photo en plein écran"}, el("header", {}, compteur, c, bas, el("button", {type: "button", class: "bt", "aria-label": "Fermer", onclick: () => d.close()}, icone("croix"))), scene);
    const fleche = (s, nom, pas) => el("button", {type: "button", class: "fleche " + s, "aria-label": nom, onclick: () => montrer(pas)}, icone(s === "g" ? "gauche" : "droite"));
    function montrer(pas) {
      i = (i + pas + liste.length) % liste.length;
      const p = liste[i];
      compteur.textContent = `${i + 1} / ${liste.length}`;
      if (c) { c.dataset.coeur = p.i; c.setAttribute("aria-pressed", favoris.has(p.i)); }
      if (bas) { bas.href = `${base}/t/${p.i}`; bas.setAttribute("download", ""); }
      const fleches = liste.length > 1 ? [fleche("g", "Précédente", -1), fleche("d", "Suivante", 1)] : [];
      if (p.v) {
        const v = el("video", {src: `${base}/v/${p.i}`, poster: `${base}/g/${p.i}`, controls: true, playsinline: true, autoplay: true});
        v.addEventListener("error", () => scene.replaceChildren(el("p", {}, "Ce navigateur ne sait pas lire cette vidéo." + (bas ? " Vous pouvez la télécharger." : "")), ...fleches));
        scene.replaceChildren(v, ...fleches);
      } else {
        const petite = el("img", {src: `${base}/p/${p.i}`, alt: ""}), grande = el("img", {alt: p.nom, decoding: "async"});
        grande.addEventListener("load", () => petite.remove());
        grande.src = `${base}/g/${p.i}`;
        scene.replaceChildren(petite, grande, ...fleches);
        const v = liste[(i + 1) % liste.length];
        if (!v.v) grande.addEventListener("load", () => { new Image().src = `${base}/g/${v.i}`; }, {once: true});
      }
    }
    // Sur téléphone, la feuille de partage propose « Enregistrer l'image » ; ailleurs, téléchargement ordinaire.
    async function enregistrer(e) {
      const p = liste[i];
      if (p.v || !matchMedia("(hover:none)").matches || !navigator.canShare) return;
      e.preventDefault();
      try {
        const r = await fetch(`${base}/t/${p.i}`);
        if (!r.ok) throw 0;
        const b = await r.blob(), f = new File([b], g.telecharger === "web" ? p.nom.replace(/\.[^.]+$/, ".jpg") : p.nom, {type: b.type});
        if (!navigator.canShare({files: [f]})) throw 0;
        await navigator.share({files: [f]});
      } catch (x) { if (!x || x.name !== "AbortError") location.href = `${base}/t/${p.i}`; }
    }
    d.addEventListener("keydown", k => { if (k.target.tagName === "VIDEO" || liste.length < 2) return; if (k.key === "ArrowLeft") montrer(-1); if (k.key === "ArrowRight") montrer(1); });
    let x0 = null, y0 = 0;
    scene.addEventListener("touchstart", t => { x0 = t.touches.length === 1 && !(visualViewport && visualViewport.scale > 1.05) ? t.touches[0].clientX : null; y0 = t.touches[0].clientY; }, {passive: true});
    scene.addEventListener("touchend", t => {
      if (x0 == null || liste.length < 2 || t.target.tagName === "VIDEO") return;
      const dx = t.changedTouches[0].clientX - x0, dy = t.changedTouches[0].clientY - y0;
      if (Math.abs(dx) > 50 && Math.abs(dx) > Math.abs(dy) * 1.3) montrer(dx > 0 ? -1 : 1);
    });
    d.addEventListener("close", () => { d.remove(); if (filtre) afficher(true); if (avant && avant.isConnected) avant.focus({preventScroll: true}); });
    document.body.append(d);
    d.showModal();
    montrer(0);
  }

  function boite(titre, ...dedans) {
    const d = el("dialog", {class: "boite", "aria-label": titre}, el("h2", {}, titre), dedans);
    d.addEventListener("close", () => d.remove());
    d.addEventListener("click", e => { if (e.target === d) d.close(); });
    document.body.append(d);
    d.showModal();
    return d;
  }
  function envoyer() {
    let nomConnu = "";
    try { nomConnu = localStorage.getItem("nom") || ""; } catch { /* navigation privée */ }
    const nom = el("input", {required: true, maxlength: 60, autocomplete: "name", value: nomConnu}), mot = el("textarea", {rows: 3, maxlength: 600}), erreur = el("p", {class: "erreur", role: "alert"}), go = el("button", {class: "bt plein"}, "Envoyer");
    const d = boite("Envoyer ma sélection", el("form", {async onsubmit(e) {
      e.preventDefault(); go.disabled = true; erreur.textContent = "";
      try {
        const r = await fetch(base + "/selection", {method: "POST", headers: {"X-Galerie": "1", "Content-Type": "application/json"}, body: JSON.stringify({nom: nom.value, mot: mot.value, photos: [...favoris]})});
        if (!r.ok) throw new Error(((await r.json().catch(() => ({}))).erreur) || "L'envoi n'a pas marché. Réessayez.");
        try { localStorage.setItem("nom", nom.value.trim()); } catch { /* navigation privée */ }
        d.close(); avis("Votre sélection est envoyée. Merci !");
      } catch (x) { erreur.textContent = x instanceof TypeError ? "La connexion a été coupée. Réessayez." : x.message; go.disabled = false; }
    }}, el("p", {class: "doux"}, `${pluriel(favoris.size, "photo choisie", "photos choisies")}. Un nouvel envoi avec le même nom remplace le précédent.`),
      el("label", {}, "Votre nom", nom), el("label", {}, "Message (facultatif)", mot), erreur,
      el("div", {class: "actions"}, el("button", {type: "button", class: "bt", onclick: () => d.close()}, "Annuler"), go)));
    nom.focus();
  }
  function toutTelecharger() {
    const poids = g.photos.reduce((s, p) => s + p.t, 0);
    const d = boite("Tout télécharger", el("p", {class: "doux"}, `${pluriel(g.photos.length, "fichier", "fichiers")} dans une archive .zip${g.telecharger === "original" ? `, environ ${taille(poids)}` : ", en format web"}. Gardez cette page ouverte jusqu'à la fin.`),
      el("div", {class: "actions"}, el("button", {type: "button", class: "bt", onclick: () => d.close()}, "Annuler"), el("a", {class: "bt plein", href: base + "/zip", onclick: () => setTimeout(() => d.close(), 300)}, "Télécharger")));
  }

  // ---------- page
  const fond = el("img", {alt: ""});
  const jour = new Date(g.fin * 1000).toLocaleDateString("fr-FR", {day: "numeric", month: "long", year: "numeric"});
  document.body.replaceChildren(
    el("header", {class: "couverture"}, fond, el("p", {}, g.marque), el("div", {}, el("h1", {}, g.titre), g.sous_titre && el("p", {class: "sous"}, g.sous_titre), el("a", {class: "entrer", href: "#photos", onclick(e) { e.preventDefault(); versPhotos("auto"); }}, "Voir les photos"))),
    el("nav", {id: "photos", "aria-label": "Galerie"}, parties, g.favoris && voirFavoris, g.telecharger !== "non" && el("button", {type: "button", class: "bt", "aria-label": "Tout télécharger", onclick: toutTelecharger}, icone("bas"), el("span", {class: "mot"}, "Tout télécharger"))),
    contenu,
    el("footer", {}, el("span", {}, g.marque), el("span", {}, `Disponible jusqu'au ${jour}`)));
  const reels = noms.filter(Boolean);
  parties.append(...(reels.length > 1 || (reels.length && noms.includes("")) ? noms.map((s, n) => el("a", {href: "#partie-" + n, onclick(e) { e.preventDefault(); if (filtre) afficher(false); document.getElementById("partie-" + n).scrollIntoView(); }}, chapitre(s) || "Photos")) : [el("a", {href: "#photos", onclick(e) { e.preventDefault(); if (filtre) afficher(false); }}, g.titre)]));
  if (g.couverture != null) charger(fond, `${base}/g/${g.couverture}`, true);
  afficher(false);
  marquer();
  if (!g.photos.length) contenu.replaceChildren(el("p", {class: "vide"}, "Les photos arrivent bientôt."));
  addEventListener("scroll", () => {
    if (filtre) return;
    let ici = 0;
    document.querySelectorAll(".partie").forEach((s, n) => { if (s.getBoundingClientRect().top < 160) ici = n; });
    [...parties.children].forEach((a, n) => a.classList.toggle("ici", n === ici));
  }, {passive: true});
})();
