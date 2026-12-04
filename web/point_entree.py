"""Point d'entrée Python de la page web (exécuté par Pyodide dans le navigateur).

C'est le SEUL code propre à la page côté Python : il écrit le CSV reçu dans le système de
fichiers en mémoire, puis appelle exactement les mêmes fonctions que la commande
`python -m controle_financier` (analyser, vers_json). Aucun calcul n'est refait ici.

Dans le paquet construit par web/construire.py, ce fichier est à la racine, à côté de src/
et de config/ : la configuration et les règles du diagnostic sont trouvées par les chemins
par défaut du code (CONFIG_PAR_DEFAUT, DIAGNOSTIC_PAR_DEFAUT), comme pour la commande.

Les données restent dans le navigateur : rien n'est envoyé nulle part.
"""

import shutil
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

try:
    import controle_financier  # noqa: F401  (installé : dépôt de développement)
except ImportError:            # paquet de la page : src/ à côté de ce fichier
    sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from controle_financier.diagnostic import DIAGNOSTIC_PAR_DEFAUT
from controle_financier.sortie import CONFIG_PAR_DEFAUT, analyser, resultat_erreur_interne, vers_json

NOM_PAR_DEFAUT = "balance.csv"
# Configurations que la page peut choisir (liste fermée : jamais un chemin reçu du navigateur).
CONFIGURATIONS = {
    "outil": CONFIG_PAR_DEFAUT,                                                # config/plan_sig.toml
    "sujet_dcg2023": CONFIG_PAR_DEFAUT.parent / "plan_sig_conventions_dcg2023.toml",   # conventions du sujet
}


def chemin_configuration(nom) -> Path:
    """« outil » (ou absent) → config/plan_sig.toml ; « sujet_dcg2023 » → les conventions du sujet."""
    nom = absent_si_null(nom) or "outil"
    if nom not in CONFIGURATIONS:
        raise ValueError(f"configuration inconnue : {nom!r} (attendu : {', '.join(CONFIGURATIONS)})")
    return CONFIGURATIONS[nom]


def nom_de_fichier(nom: str) -> str:
    """Nom inscrit dans meta.fichier : le dernier élément du nom reçu, jamais un chemin."""
    nom = Path(str(nom).replace("\\", "/")).name.strip()
    return nom if nom not in ("", ".", "..") else NOM_PAR_DEFAUT


def date_maintenant() -> str:
    """Même date par défaut que la commande : maintenant, en UTC, à la seconde."""
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def en_octets(contenu) -> bytes:
    """Octets reçus de Python (bytes) ou du navigateur (Uint8Array, vu par Pyodide comme un JsProxy)."""
    if hasattr(contenu, "to_bytes"):
        contenu = contenu.to_bytes()
    return bytes(contenu)


def absent_si_null(valeur):
    """Dans Pyodide, le null de JavaScript arrive en objet JsNull (et non en None) : None pour les deux."""
    return None if valeur is None or type(valeur).__name__ == "JsNull" else valeur


def _ecrire(dossier: Path, sous_dossier: str, nom, contenu) -> Path | None:
    """Écrit un fichier reçu dans son propre sous-dossier (deux fichiers de même nom ne s'écrasent pas)."""
    if contenu is None:
        return None
    (dossier / sous_dossier).mkdir()
    chemin = dossier / sous_dossier / nom_de_fichier(nom)
    chemin.write_bytes(en_octets(contenu))
    return chemin


def analyser_texte(nom: str, contenu: bytes, date_execution: str | None = None,
                   nom_precedente: str | None = None, contenu_precedente=None,
                   nom_informations: str | None = None, contenu_informations=None,
                   configuration: str | None = None) -> str:
    """Analyse le CSV `contenu` (octets) et renvoie le texte JSON, identique à celui de la commande
    `python -m controle_financier <nom> --date <date_execution> [--precedente <nom_precedente>]
    [--informations <nom_informations>] [--config <configuration>]` (sans date : maintenant, en UTC).
    configuration : « outil » (par défaut) ou « sujet_dcg2023 » (CONFIGURATIONS)."""
    config = chemin_configuration(configuration)
    date_execution = absent_si_null(date_execution) or date_maintenant()
    nom_precedente, contenu_precedente = absent_si_null(nom_precedente), absent_si_null(contenu_precedente)
    nom_informations, contenu_informations = absent_si_null(nom_informations), absent_si_null(contenu_informations)
    dossier = Path(tempfile.mkdtemp(prefix="analyse_"))
    try:
        chemin = _ecrire(dossier, "n", nom, contenu)
        precedente = _ecrire(dossier, "n_1", nom_precedente or "balance_n_1.csv", contenu_precedente)
        informations = _ecrire(dossier, "informations", nom_informations or "informations.toml", contenu_informations)
        try:
            resultat = analyser(chemin, config, date_execution, DIAGNOSTIC_PAR_DEFAUT, precedente, informations)
        except Exception as erreur:   # comme la commande : jamais de traceback, une anomalie ERREUR_INTERNE
            resultat = resultat_erreur_interne(chemin, config, date_execution, erreur, DIAGNOSTIC_PAR_DEFAUT)
        return vers_json(resultat)
    finally:
        shutil.rmtree(dossier, ignore_errors=True)


def _modules_de_la_page():
    if str(Path(__file__).resolve().parent) not in sys.path:      # vue_page.py et vue_demo.py sont à côté
        sys.path.insert(0, str(Path(__file__).resolve().parent))


def analyser_pour_la_page(nom: str, contenu, date_execution: str | None = None,
                          nom_precedente: str | None = None, contenu_precedente=None,
                          nom_informations: str | None = None, contenu_informations=None,
                          cas: str | None = None, configuration: str | None = None) -> str:
    """Pour la page : {"json": texte JSON de l'analyse (à télécharger), "vue": blocs à afficher}.

    Balance N−1 et fichier d'informations facultatifs. cas = "dcg2023" : la vue ajoute le
    rapprochement avec le corrigé officiel (web/reference_dcg2023.py). configuration : voir analyser_texte."""
    import json

    _modules_de_la_page()
    from vue_page import vue

    texte = analyser_texte(nom, contenu, date_execution, nom_precedente, contenu_precedente,
                           nom_informations, contenu_informations, configuration)
    return json.dumps({"json": texte, "vue": vue(json.loads(texte), absent_si_null(cas))}, ensure_ascii=False)


def vue_demo_texte(texte_deroule: str) -> str:
    """Onglet Boucle : texte JSON d'un déroulé (site/demos/<nom>.json) → texte JSON des étapes."""
    import json

    _modules_de_la_page()
    from vue_demo import vue_demo

    return json.dumps(vue_demo(json.loads(texte_deroule)), ensure_ascii=False)


def verifier_demo_texte(texte_deroule: str, simulation: str = "aucune") -> str:
    """Onglet Boucle : vérifie le journal enregistré (ou une version modifiée) avec verifier_journal."""
    import json

    _modules_de_la_page()
    from vue_demo import verifier

    return json.dumps(verifier(json.loads(texte_deroule), simulation), ensure_ascii=False)
