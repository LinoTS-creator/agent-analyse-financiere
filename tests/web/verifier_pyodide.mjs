// Test « web » : charge la page construite (site/) sous Node, avec le moteur de la page
// (site/moteur.mjs) et Pyodide 314.0.3 copié dans site/pyodide/ (empreintes vérifiées).
//
//   node tests/web/verifier_pyodide.mjs <site> <balance.csv> <date> <sortie_exemple.json> <sortie_resultats.json> <date_dcg>
//
// Écrit le JSON de l'analyse de la balance (à comparer octet pour octet à docs/exemple_sortie.json)
// et, pour chaque démo, les étapes mises en forme par Python dans Pyodide et les vérifications
// du journal ; et, pour le cas DCG 2023 (lot F3), le JSON et la vue obtenus avec les trois fichiers
// de site/dcg2023/, exactement comme le bouton « Analyser le cas DCG 2023 ».
// La comparaison est faite par tests/test_web_pyodide.py.
// Node n'applique pas de CSP : le démarrage sous la CSP se vérifie dans un navigateur.

import { readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { pathToFileURL } from "node:url";

const [site, balance, date, sortieExemple, sortieResultats, dateDcg] = process.argv.slice(2);
const { demarrer } = await import(pathToFileURL(join(site, "moteur.mjs")).href);

const debut = performance.now();
const moteur = await demarrer({ indexURL: join(site, "pyodide") + "/", paquet: new Uint8Array(readFileSync(join(site, "paquet.zip"))) });
// (un Buffer de Node est refusé par unpackArchive : on passe un vrai Uint8Array, comme la page)
const demarrageMs = Math.round(performance.now() - debut);

writeFileSync(sortieExemple, moteur.analyserTexte("exemple_balance.csv", new Uint8Array(readFileSync(balance)), date), "utf8");

const SIMULATIONS = ["aucune", "evenement_modifie", "objet_modifie", "fin_coupee", "falsification_recalculee"];
const resultats = { version_python: moteur.version, demarrage_ms: demarrageMs, vues: {}, verifications: {} };
for (const nom of ["succes", "escalade", "libelle_piege"]) {
  const texte = readFileSync(join(site, "demos", `${nom}.json`), "utf8");
  resultats.vues[nom] = moteur.vueDemo(texte);
  resultats.verifications[nom] = Object.fromEntries(
    SIMULATIONS.map((s) => [s, moteur.verifierDemo(texte, s).blocs[0].lignes.map((l) => l[1])]),
  );
}
resultats.vue_exemple = moteur.analyser("exemple_balance.csv", new Uint8Array(readFileSync(balance)), date).vue;

const DCG = ["dcg2023_marine_services.csv", "dcg2023_marine_services_2021.csv", "dcg2023_marine_services_informations.toml"];
const [n, n1, infos] = DCG.map((nom) => new Uint8Array(readFileSync(join(site, "dcg2023", nom))));
const extras = { nomPrecedente: DCG[1], precedente: n1, nomInformations: DCG[2], informations: infos };
resultats.json_dcg = moteur.analyserTexte(DCG[0], n, dateDcg, extras);
resultats.vue_dcg = moteur.analyser(DCG[0], n, dateDcg, { ...extras, cas: "dcg2023" }).vue;
resultats.json_dcg_sujet = moteur.analyserTexte(DCG[0], n, dateDcg, { ...extras, configuration: "sujet_dcg2023" });
writeFileSync(sortieResultats, JSON.stringify(resultats), "utf8");
