// Onglet « Analyse » : dépôt d'un CSV ou balance d'exemple, affichage de la vue préparée
// en Python (web/vue_page.py), téléchargement du JSON.
// Onglet « Boucle de correction » : déroulé pas à pas d'une démo enregistrée, mis en forme
// en Python (web/vue_demo.py), et vérification de son journal par verifier_journal.
// Tout le texte est affiché avec textContent : rien de ce qui vient du fichier n'est
// interprété comme du HTML.

import { demarrer } from "./moteur.mjs";

const DATE_EXEMPLE = "2026-01-15T09:00:00+01:00"; // date de docs/exemple_sortie.json
const element = (id) => document.getElementById(id);

let moteur = null;
let dernierJson = null;
let dernierNom = null;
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
  for (const ligne of bloc.lignes) {
    const tr = creer("tr");
    ligne.forEach((valeur, i) => tr.append(creer("td", valeur, bloc.numeriques.includes(i) ? "nombre" : null)));
    corps.append(tr);
  }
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

function afficher(vue) {
  const zone = element("resultat");
  zone.replaceChildren();
  const statut = creer("p", "Statut global : " + vue.statut.texte, "bandeau statut-" + vue.statut.code);
  zone.append(statut);
  for (const section of vue.sections) {
    const details = creer("details", null, "section");
    details.id = "section-" + section.id;
    details.open = section.ouvert;
    const resume = creer("summary");
    resume.append(creer("h2", section.titre));
    details.append(resume, blocs(section.blocs, 2));
    zone.append(details);
  }
}

// --- Actions -------------------------------------------------------------

function analyser(nom, octets, date) {
  message("Analyse en cours…");
  try {
    const reponse = moteur.analyser(nom, octets, date);
    dernierJson = reponse.json;
    dernierNom = nom;
    afficher(reponse.vue);
    element("telecharger").disabled = false;
    message(`Analyse de « ${nom} » terminée.`, "succes");
  } catch (erreur) {
    message("Erreur inattendue pendant l'analyse : " + erreur.message, "erreur");
  }
}

async function surFichier(evenement) {
  const fichier = evenement.target.files[0];
  if (!fichier) return;
  analyser(fichier.name, new Uint8Array(await fichier.arrayBuffer()), null);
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
  element("fichier").addEventListener("change", surFichier);
  element("exemple").addEventListener("click", surExemple);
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
  element("fichier").disabled = false;
  element("exemple").disabled = false;
  etatVerification();
}

initialiser();
