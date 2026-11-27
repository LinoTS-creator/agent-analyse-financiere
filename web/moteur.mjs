// Moteur de calcul de la page : démarre Pyodide (servi par le site lui-même), décompresse
// paquet.zip (le code Python du projet) et appelle point_entree.analyser_pour_la_page.
// Aucun calcul en JavaScript ; aucune requête vers un autre site.

import { loadPyodide } from "./pyodide/pyodide.mjs";

const DOSSIER_APPLICATION = "/home/pyodide/application";

export async function demarrer() {
  const pyodide = await loadPyodide({ indexURL: new URL("./pyodide/", import.meta.url).href });
  const reponse = await fetch(new URL("./paquet.zip", import.meta.url));
  if (!reponse.ok) {
    throw new Error(`paquet.zip introuvable (${reponse.status})`);
  }
  pyodide.unpackArchive(await reponse.arrayBuffer(), "zip", { extractDir: DOSSIER_APPLICATION });
  pyodide.runPython(`import sys\nsys.path.insert(0, ${JSON.stringify(DOSSIER_APPLICATION)})`);
  const pointEntree = pyodide.pyimport("point_entree");

  return {
    // octets : Uint8Array du fichier ; date : texte ISO, ou null pour « maintenant, en UTC ».
    analyser(nom, octets, date) {
      return JSON.parse(pointEntree.analyser_pour_la_page(nom, octets, date ?? null));
    },
    // Onglet Boucle : texte du déroulé enregistré → étapes mises en forme par Python.
    vueDemo(texteDeroule) {
      return JSON.parse(pointEntree.vue_demo_texte(texteDeroule));
    },
    // Vérification du journal enregistré (simulation : « aucune » ou une modification simulée).
    verifierDemo(texteDeroule, simulation) {
      return JSON.parse(pointEntree.verifier_demo_texte(texteDeroule, simulation));
    },
  };
}
