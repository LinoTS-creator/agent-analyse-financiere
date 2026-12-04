// Moteur de calcul de la page : démarre Pyodide (servi par le site lui-même), décompresse
// paquet.zip (le code Python du projet) et appelle les fonctions de point_entree.py.
// Aucun calcul en JavaScript ; aucune requête vers un autre site.
//
// Le même module sert au test « web » sous Node (tests/web/verifier_pyodide.mjs) : on lui passe
// alors le dossier de Pyodide et le contenu de paquet.zip, lus sur le disque.

// Pyodide est importé DYNAMIQUEMENT, dans demarrer() : si son chargement échoue, l'erreur est
// rattrapée par la page (message affiché) et le reste de la page fonctionne (onglets, étapes
// pré-rendues). Un import statique bloquerait tout le JavaScript de la page.

const DOSSIER_APPLICATION = "/home/pyodide/application";

// options.module   : adresse de pyodide.mjs (défaut : ./pyodide/pyodide.mjs à côté de ce module) ;
// options.indexURL : dossier de Pyodide (défaut : ./pyodide/ à côté de ce module) ;
// options.paquet   : contenu de paquet.zip (ArrayBuffer ou Uint8Array ; défaut : téléchargé à côté).
export async function demarrer(options = {}) {
  const { loadPyodide } = await import(options.module ?? "./pyodide/pyodide.mjs");
  const pyodide = await loadPyodide({ indexURL: options.indexURL ?? new URL("./pyodide/", import.meta.url).href });
  let paquet = options.paquet;
  if (paquet === undefined) {
    const reponse = await fetch(new URL("./paquet.zip", import.meta.url));
    if (!reponse.ok) {
      throw new Error(`paquet.zip introuvable (${reponse.status})`);
    }
    paquet = await reponse.arrayBuffer();
  }
  pyodide.unpackArchive(paquet, "zip", { extractDir: DOSSIER_APPLICATION });
  pyodide.runPython(`import sys\nsys.path.insert(0, ${JSON.stringify(DOSSIER_APPLICATION)})`);
  const pointEntree = pyodide.pyimport("point_entree");

  return {
    version: pyodide.runPython("import sys; sys.version.split()[0]"),
    // octets : Uint8Array du fichier ; date : texte ISO, ou null pour « maintenant, en UTC ».
    // extras (facultatif) : { nomPrecedente, precedente, nomInformations, informations, cas, configuration }
    // (balance N−1 et fichier d'informations en Uint8Array ; cas : "dcg2023" pour le rapprochement ;
    // configuration : "outil" ou "sujet_dcg2023").
    analyser(nom, octets, date, extras = {}) {
      return JSON.parse(pointEntree.analyser_pour_la_page(nom, octets, date ?? null,
        extras.nomPrecedente ?? null, extras.precedente ?? null,
        extras.nomInformations ?? null, extras.informations ?? null, extras.cas ?? null,
        extras.configuration ?? null));
    },
    // Texte JSON de l'analyse seul (pour comparer avec la commande, octet pour octet).
    analyserTexte(nom, octets, date, extras = {}) {
      return pointEntree.analyser_texte(nom, octets, date ?? null,
        extras.nomPrecedente ?? null, extras.precedente ?? null,
        extras.nomInformations ?? null, extras.informations ?? null, extras.configuration ?? null);
    },
    // Étapes d'une démo mises en forme par Python (la page affiche la version pré-rendue
    // à la construction ; le test « web » vérifie qu'elle est identique à celle-ci).
    vueDemo(texteDeroule) {
      return JSON.parse(pointEntree.vue_demo_texte(texteDeroule));
    },
    // Vérification du journal enregistré (simulation : « aucune » ou une modification simulée).
    verifierDemo(texteDeroule, simulation) {
      return JSON.parse(pointEntree.verifier_demo_texte(texteDeroule, simulation));
    },
  };
}
