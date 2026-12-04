// Onglet « Analyse » : dépôt d'un CSV (avec, en option, la balance N−1 et le fichier d'informations),
// balance d'exemple ou cas DCG 2023, affichage de la vue préparée
// en Python (web/vue_page.py), téléchargement du JSON.
// Onglet « Boucle de correction » : déroulé pas à pas d'une démo enregistrée, mis en forme
// en Python (web/vue_demo.py), et vérification de son journal par verifier_journal.
// Tout le texte est affiché avec textContent : rien de ce qui vient du fichier n'est
// interprété comme du HTML.

import { demarrer } from "./moteur.mjs";

const DATE_EXEMPLE = "2026-01-15T09:00:00+01:00"; // date de docs/exemple_sortie.json
const DATE_DCG = "2026-12-04T10:00:00+01:00"; // date de web/reference_dcg2023.py
const FICHIERS_DCG = {
  balance: "dcg2023_marine_services.csv",
  precedente: "dcg2023_marine_services_2021.csv",
  informations: "dcg2023_marine_services_informations.toml",
};
const element = (id) => document.getElementById(id);

let moteur = null;
let dernierJson = null;
let dernierNom = null;
let dernierCas = null; // "dcg" quand le cas DCG 2023 est affiché (le sélecteur de configuration le relance)
let deroule = null; // { nom, texte, vue, position }

function creer(balise, texte, classe) {
  const noeud = document.createElement(balise);
  if (texte !== undefined && texte !== null) noeud.textContent = texte;
  if (classe) noeud.className = classe;
  return noeud;
}

function message(texte, classe) {
  const zone = element("message");
  zone.textContent = texte;
  zone.className = "message" + (classe ? " " + classe : "");
}

// --- Affichage de la vue -------------------------------------------------

function tableau(bloc) {
  const conteneur = creer("div", null, "defilement");
  conteneur.tabIndex = 0; // défilement horizontal au clavier sur téléphone
  conteneur.setAttribute("role", "region");
  conteneur.setAttribute("aria-label", bloc.entetes.join(", "));
  const table = creer("table");
  const tete = creer("thead");
  const ligneTete = creer("tr");
  bloc.entetes.forEach((entete, i) => {
    const cellule = creer("th", entete);
    cellule.scope = "col";
    if (bloc.numeriques.includes(i)) cellule.className = "nombre";
    ligneTete.append(cellule);
  });
  tete.append(ligneTete);
  const corps = creer("tbody");
  const fortes = bloc.fortes ?? [];
  bloc.lignes.forEach((ligne, numero) => {
    const tr = creer("tr", null, fortes.includes(numero) ? "ligne-forte" : null);
    ligne.forEach((valeur, i) => tr.append(creer("td", valeur, bloc.numeriques.includes(i) ? "nombre" : null)));
    corps.append(tr);
  });
  table.append(tete, corps);
  conteneur.append(table);
  return conteneur;
}

function blocs(liste, niveau) {
  const fragment = document.createDocumentFragment();
  for (const bloc of liste) {
    if (bloc.type === "paragraphe") {
      fragment.append(creer("p", bloc.texte, bloc.classe));
    } else if (bloc.type === "tableau") {
      fragment.append(tableau(bloc));
    } else if (bloc.type === "sous_section") {
      const details = creer("details", null, "sous-section");
      const resume = creer("summary");
      resume.append(creer("h" + Math.min(niveau + 1, 6), bloc.titre));
      details.append(resume, blocs(bloc.blocs, niveau + 1));
      fragment.append(details);
    }
  }
  return fragment;
}

// Chiffres clés : une tuile par montant, avec un indicateur sobre (texte + forme, pas seulement la couleur).
function tuiles(liste) {
  const grille = creer("ul", null, "tuiles");
  grille.setAttribute("aria-label", "Chiffres clés");
  for (const tuile of liste) {
    const carte = creer("li", null, "tuile etat-" + tuile.etat);
    carte.append(creer("p", tuile.libelle, "tuile-libelle"), creer("p", tuile.valeur, "tuile-valeur"),
      creer("p", tuile.indication, "tuile-indication"));
    grille.append(carte);
  }
  return grille;
}

// Cascade des SIG en SVG (createElementNS, jamais de HTML interprété). Les positions (0 à 1)
// sont calculées en Python ; ici, on ne fait que les placer selon la largeur disponible.
const SVG = "http://www.w3.org/2000/svg";

function svg(balise, attributs, texte) {
  const noeud = document.createElementNS(SVG, balise);
  for (const [nom, valeur] of Object.entries(attributs)) noeud.setAttribute(nom, String(valeur));
  if (texte !== undefined) noeud.textContent = texte;
  return noeud;
}

// Écran large : trois colonnes (libellé, barres, montant), avec traits de liaison.
// Écran étroit : le libellé sur une ligne, puis la barre et son montant ; pas de traits de liaison
// (ils traverseraient les libellés).
function dessinerCascade(conteneur, cascade) {
  const largeur = Math.max(280, Math.floor(conteneur.clientWidth));
  const colonnes = largeur >= 640;
  const marge = 8;
  const barre = colonnes ? 18 : 14;
  const ligne = colonnes ? 30 : 42;
  const libelles = colonnes ? Math.min(330, Math.round(largeur * 0.36)) : 0;   // colonne des libellés
  const montants = colonnes ? 110 : 96;                                        // colonne des montants
  const gauche = marge + libelles;
  const droite = largeur - marge - montants - 12;
  const hautBarre = colonnes ? (ligne - barre) / 2 : 19;
  const hauteur = cascade.etapes.length * ligne + marge;
  const echelle = (position) => gauche + Number(position) * (droite - gauche);
  const dessin = svg("svg", { width: largeur, height: hauteur, viewBox: `0 0 ${largeur} ${hauteur}`, "aria-hidden": "true",
    focusable: "false", class: "cascade-svg" + (colonnes ? "" : " etroit") });
  const zero = echelle(cascade.zero);
  cascade.etapes.forEach((etape, i) => {
    const haut = i * ligne + marge;
    const debut = echelle(etape.debut);
    const fin = Math.max(echelle(etape.fin), debut + 2);  // une variation minuscule reste visible
    const fort = etape.type.endsWith("total") ? " fort" : "";
    const yLibelle = colonnes ? haut + ligne / 2 + 4.5 : haut + 12;
    const yMontant = colonnes ? yLibelle : haut + hautBarre + barre - 2;
    if (i % 2 === 0) dessin.append(svg("rect", { x: 0, y: haut, width: largeur, height: ligne, class: "cascade-rayure" }));
    dessin.append(
      svg("text", { x: marge, y: yLibelle, class: "cascade-libelle" + fort }, etape.libelle),
      svg("text", { x: largeur - marge, y: yMontant, "text-anchor": "end", class: "cascade-montant" + fort }, etape.texte),
      svg("rect", { x: debut, y: haut + hautBarre, width: fin - debut, height: barre, rx: 2, class: "barre barre-" + etape.type }),
      svg("line", { x1: zero, x2: zero, y1: haut + hautBarre - 2, y2: haut + hautBarre + barre + 2, class: "axe-zero" }),
    );
    if (colonnes && i < cascade.etapes.length - 1) {          // trait de liaison vers l'étape suivante
      const cumul = etape.type === "baisse" ? debut : fin;
      dessin.append(svg("line", { x1: cumul, x2: cumul, y1: haut + hautBarre + barre, y2: haut + ligne + hautBarre,
        class: "liaison" }));
    }
  });
  conteneur.replaceChildren(dessin);
}

let observateurCascade = null;

function blocCascade(cascade) {
  const section = creer("section", null, "carte-bloc");
  section.setAttribute("aria-labelledby", "titre-cascade");
  const titre = creer("h2", cascade.titre);
  titre.id = "titre-cascade";
  const resume = creer("p", cascade.resume, "explication");
  const dessin = creer("div", null, "cascade");
  const tableauDetails = creer("details", null, "sous-section");
  const resumeTableau = creer("summary");
  resumeTableau.append(creer("h3", "Montants de la cascade (tableau)"));
  tableauDetails.append(resumeTableau, tableau(cascade.tableau));
  section.append(titre, resume, dessin, tableauDetails);
  if (observateurCascade) observateurCascade.disconnect();
  observateurCascade = new ResizeObserver(() => dessinerCascade(dessin, cascade));
  observateurCascade.observe(dessin);
  return section;
}

function blocDiagnostic(diagnostic) {
  const section = creer("section", null, "carte-bloc");
  section.setAttribute("aria-labelledby", "titre-diagnostic");
  const titre = creer("h2", "Points d'attention");
  titre.id = "titre-diagnostic";
  section.append(titre, creer("p", diagnostic.avertissement, "explication"));
  if (diagnostic.aucun) section.append(creer("p", diagnostic.aucun, "succes"));
  const liste = creer("ul", null, "cartes");
  for (const carte of diagnostic.cartes) {
    const item = creer("li", null, "carte-diagnostic solidite-" + carte.solidite);
    const entete = creer("div", null, "carte-entete");
    entete.append(creer("h3", carte.titre), creer("span", carte.solidite_texte, "badge badge-" + carte.solidite));
    const valeurs = creer("dl", null, "carte-valeurs");
    for (const condition of carte.conditions) {
      const groupe = creer("div");
      groupe.append(creer("dt", condition.indicateur), creer("dd", condition.valeur, "nombre-fort"), creer("dd", condition.seuil, "seuil"));
      valeurs.append(groupe);
    }
    const constat = creer("p");
    constat.append(creer("strong", "Constat : "), document.createTextNode(carte.constat));
    const piste = creer("p");
    piste.append(creer("strong", "Piste : "), document.createTextNode(carte.piste));
    item.append(entete, valeurs, constat, piste);
    liste.append(item);
  }
  section.append(liste);
  return section;
}

// Comparaison N / N−1, tableau de financement, rapprochement avec le corrigé : blocs préparés en Python.
function blocAnnexe(annexe) {
  const section = creer("section", null, "carte-bloc");
  section.setAttribute("aria-labelledby", "titre-" + annexe.id);
  const titre = creer("h2", annexe.titre);
  titre.id = "titre-" + annexe.id;
  section.append(titre, blocs(annexe.blocs, 2));
  return section;
}

function afficher(vue) {
  const zone = element("resultat");
  zone.replaceChildren();
  const statut = creer("p", "Statut global : " + vue.statut.texte, "bandeau statut-" + vue.statut.code);
  zone.append(statut);
  if (vue.chiffres_cles.length) zone.append(tuiles(vue.chiffres_cles));
  if (vue.cascade) zone.append(blocCascade(vue.cascade));
  if (vue.diagnostic) zone.append(blocDiagnostic(vue.diagnostic));
  for (const annexe of vue.annexes) zone.append(blocAnnexe(annexe));
  zone.append(creer("h2", "Détail des calculs", "titre-detail"));
  for (const section of vue.sections) {
    const details = creer("details", null, "section");
    details.id = "section-" + section.id;
    details.open = section.ouvert;
    const resume = creer("summary");
    resume.append(creer("h3", section.titre));
    details.append(resume, blocs(section.blocs, 3));
    zone.append(details);
  }
}

// --- Actions -------------------------------------------------------------

function analyser(nom, octets, date, extras = {}) {
  message("Analyse en cours…");
  try {
    const reponse = moteur.analyser(nom, octets, date, extras);
    dernierJson = reponse.json;
    dernierNom = nom;
    dernierCas = extras.cas === "dcg2023" ? "dcg" : null;
    afficher(reponse.vue);
    element("telecharger").disabled = false;
    const autres = [extras.nomPrecedente, extras.nomInformations].filter(Boolean);
    const configuration = extras.cas === "dcg2023"
      ? (extras.configuration === "outil" ? " (configuration de l'outil)" : " (conventions du sujet)") : "";
    message(`Analyse de « ${nom} »${autres.length ? " avec « " + autres.join(" » et « ") + " »" : ""} terminée${configuration}.`, "succes");
  } catch (erreur) {
    message("Erreur inattendue pendant l'analyse : " + erreur.message, "erreur");
  }
}

const octetsDe = async (fichier) => new Uint8Array(await fichier.arrayBuffer());

// Les trois dépôts : la balance N est obligatoire ; la balance N−1 et les informations, facultatives.
// Chaque changement relance l'analyse avec ce qui est choisi.
async function surFichiers() {
  const n = element("fichier").files[0];
  const precedente = element("fichier-precedent").files[0];
  const informations = element("fichier-informations").files[0];
  if (!n) {
    if (precedente || informations) message("Choisissez aussi la balance de l'exercice N.", "attention");
    return;
  }
  const extras = {};
  if (precedente) Object.assign(extras, { nomPrecedente: precedente.name, precedente: await octetsDe(precedente) });
  if (informations) Object.assign(extras, { nomInformations: informations.name, informations: await octetsDe(informations) });
  analyser(n.name, await octetsDe(n), null, extras);
}

let demande = null; // "exemple" ou "dcg" : bouton du haut cliqué avant la fin du chargement du moteur

function surEssayer(quoi) {
  montrerOnglet("analyse", false);
  if (moteur === null) {
    demande = quoi;
    message(quoi === "dcg" ? "Le cas DCG 2023 sera analysé dès que le moteur de calcul sera chargé."
      : "La balance d'exemple sera analysée dès que le moteur de calcul sera chargé.");
    element("message").scrollIntoView({ behavior: "smooth", block: "center" });
    return;
  }
  (quoi === "dcg" ? surDcg() : surExemple()).then(() => element("resultat").scrollIntoView({ behavior: "smooth", block: "start" }));
}

async function lireDuSite(chemin) {
  const reponse = await fetch(chemin);
  if (!reponse.ok) throw new Error(`« ${chemin} » introuvable (${reponse.status})`);
  return new Uint8Array(await reponse.arrayBuffer());
}

// Cas DCG 2023 : les deux balances du sujet et son fichier d'informations, servis par le site,
// avec la configuration choisie (« sujet_dcg2023 » par défaut, ou « outil »).
async function surDcg() {
  try {
    const [balance, precedente, informations] = await Promise.all(
      [FICHIERS_DCG.balance, FICHIERS_DCG.precedente, FICHIERS_DCG.informations].map((nom) => lireDuSite("dcg2023/" + nom)));
    analyser(FICHIERS_DCG.balance, balance, DATE_DCG, {
      nomPrecedente: FICHIERS_DCG.precedente, precedente,
      nomInformations: FICHIERS_DCG.informations, informations, cas: "dcg2023",
      configuration: element("configuration-dcg").value,
    });
  } catch (erreur) {
    message("Cas DCG 2023 indisponible : " + erreur.message, "erreur");
  }
}

async function surExemple() {
  const reponse = await fetch("exemple_balance.csv");
  if (!reponse.ok) {
    message("Balance d'exemple introuvable.", "erreur");
    return;
  }
  analyser("exemple_balance.csv", new Uint8Array(await reponse.arrayBuffer()), DATE_EXEMPLE);
}

function surTelecharger() {
  if (dernierJson === null) return;
  const nom = dernierNom === "exemple_balance.csv" ? "exemple_sortie.json" : dernierNom.replace(/\.[^.]*$/, "") + "_analyse.json";
  const lien = document.createElement("a");
  lien.href = URL.createObjectURL(new Blob([dernierJson], { type: "application/json" }));
  lien.download = nom;
  document.body.append(lien);
  lien.click();
  lien.remove();
  URL.revokeObjectURL(lien.href);
}

// --- Onglets ------------------------------------------------------------------

const ONGLETS = ["analyse", "boucle"];

function montrerOnglet(nom, focus) {
  for (const autre of ONGLETS) {
    const onglet = element("onglet-" + autre);
    const actif = autre === nom;
    onglet.setAttribute("aria-selected", String(actif));
    onglet.tabIndex = actif ? 0 : -1;
    element("panneau-" + autre).hidden = !actif;
    if (actif && focus) onglet.focus();
  }
  if (nom === "boucle" && deroule === null) chargerDemo();
}

function surToucheOnglet(evenement) {
  const i = ONGLETS.indexOf(evenement.target.id.replace("onglet-", ""));
  if (evenement.key === "ArrowRight" || evenement.key === "ArrowLeft") {
    const pas = evenement.key === "ArrowRight" ? 1 : -1;
    montrerOnglet(ONGLETS[(i + pas + ONGLETS.length) % ONGLETS.length], true);
    evenement.preventDefault();
  }
}

// --- Boucle de correction ------------------------------------------------------

function afficherEtape(focus) {
  const etapes = deroule.vue.etapes;
  const etape = etapes[deroule.position];
  element("position").textContent = `Étape ${deroule.position + 1} sur ${etapes.length} : ${etape.titre}`;
  const zone = element("etape");
  zone.replaceChildren(creer("h2", etape.titre), blocs(etape.blocs, 2));
  element("precedent").disabled = deroule.position === 0;
  element("suivant").disabled = deroule.position === etapes.length - 1;
  if (focus) zone.focus();
}

// Les étapes sont pré-rendues en Python à la construction (demos/<nom>.vue.json) : elles
// s'affichent tout de suite, sans attendre Pyodide. Seule la vérification du journal l'attend.
async function chargerDemo() {
  const nom = element("choix-demo").value;
  element("resultat-verification").replaceChildren();
  try {
    const reponse = await fetch(`demos/${nom}.vue.json`);
    if (!reponse.ok) throw new Error(`démo « ${nom} » introuvable (${reponse.status})`);
    deroule = { nom, texte: null, vue: await reponse.json(), position: 0 };
    afficherEtape(false);
    etatVerification();
  } catch (erreur) {
    element("position").textContent = "Impossible de charger la démonstration : " + erreur.message;
  }
}

function etatVerification() {
  const pret = moteur !== null && deroule !== null;
  element("verifier").disabled = !pret;
  element("simulation").disabled = !pret;
  element("attente-verification").textContent = moteur === null ? "Vérification disponible dès que le moteur est chargé." : "";
}

function deplacer(pas) {
  if (deroule === null) return;
  deroule.position = Math.max(0, Math.min(deroule.vue.etapes.length - 1, deroule.position + pas));
  afficherEtape(true);
}

async function surVerifier() {
  if (deroule === null || moteur === null) return;
  if (deroule.texte === null) {                      // le journal brut n'est chargé que pour la vérification
    const reponse = await fetch(`demos/${deroule.nom}.json`);
    deroule.texte = await reponse.text();
  }
  const resultat = moteur.verifierDemo(deroule.texte, element("simulation").value);
  const zone = element("resultat-verification");
  zone.replaceChildren(
    creer("p", `${resultat.simulation_texte} (${resultat.evenements} événements, ${resultat.objets} objets) : ${resultat.texte}`,
      resultat.integre ? "bandeau statut-ok" : "bandeau statut-bloquant"),
    blocs(resultat.blocs, 2),
  );
}

async function initialiser() {
  for (const nom of ONGLETS) {
    element("onglet-" + nom).addEventListener("click", () => montrerOnglet(nom, false));
    element("onglet-" + nom).addEventListener("keydown", surToucheOnglet);
  }
  element("choix-demo").addEventListener("change", chargerDemo);
  element("precedent").addEventListener("click", () => deplacer(-1));
  element("suivant").addEventListener("click", () => deplacer(1));
  element("verifier").addEventListener("click", surVerifier);
  for (const id of ["fichier", "fichier-precedent", "fichier-informations"]) element(id).addEventListener("change", surFichiers);
  element("exemple").addEventListener("click", surExemple);
  element("dcg").addEventListener("click", surDcg);
  element("configuration-dcg").addEventListener("change", () => { if (moteur !== null && dernierCas === "dcg") surDcg(); });
  element("essayer").addEventListener("click", () => surEssayer("exemple"));
  element("essayer-dcg").addEventListener("click", () => surEssayer("dcg"));
  element("telecharger").addEventListener("click", surTelecharger);
  element("choix-demo").disabled = false;            // les étapes pré-rendues n'attendent pas le moteur
  const chargement = element("chargement");
  const debut = performance.now();
  try {
    moteur = await demarrer();
  } catch (erreur) {
    chargement.textContent = "Le moteur de calcul n'a pas pu démarrer : " + erreur.message;
    chargement.className = "chargement erreur";
    return;
  }
  const secondes = ((performance.now() - debut) / 1000).toFixed(1).replace(".", ",");
  chargement.textContent = `Moteur de calcul prêt (démarré en ${secondes} s).`;
  chargement.className = "chargement pret";
  for (const id of ["fichier", "fichier-precedent", "fichier-informations", "exemple", "dcg"]) element(id).disabled = false;
  etatVerification();
  if (demande !== null) {
    const quoi = demande;
    demande = null;
    await (quoi === "dcg" ? surDcg() : surExemple());
    element("resultat").scrollIntoView({ behavior: "smooth", block: "start" });
  }
}

initialiser();
