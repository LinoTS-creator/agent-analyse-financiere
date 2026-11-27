// Onglet « Analyse » : dépôt d'un CSV ou balance d'exemple, affichage de la vue préparée
// en Python (web/vue_page.py), téléchargement du JSON.
// Tout le texte est affiché avec textContent : rien de ce qui vient du fichier n'est
// interprété comme du HTML.

import { demarrer } from "./moteur.mjs";

const DATE_EXEMPLE = "2026-01-15T09:00:00+01:00"; // date de docs/exemple_sortie.json
const element = (id) => document.getElementById(id);

let moteur = null;
let dernierJson = null;
let dernierNom = null;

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

async function initialiser() {
  element("fichier").addEventListener("change", surFichier);
  element("exemple").addEventListener("click", surExemple);
  element("telecharger").addEventListener("click", surTelecharger);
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
}

initialiser();
