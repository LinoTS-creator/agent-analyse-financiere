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


def analyser_texte(nom: str, contenu: bytes, date_execution: str | None = None) -> str:
    """Analyse le CSV `contenu` (octets) et renvoie le texte JSON, identique à celui de la commande
    `python -m controle_financier <nom> --date <date_execution>` (sans date : maintenant, en UTC)."""
    date_execution = date_execution or date_maintenant()
    dossier = Path(tempfile.mkdtemp(prefix="analyse_"))
    try:
        chemin = dossier / nom_de_fichier(nom)
        chemin.write_bytes(en_octets(contenu))
        try:
            resultat = analyser(chemin, CONFIG_PAR_DEFAUT, date_execution, DIAGNOSTIC_PAR_DEFAUT)
        except Exception as erreur:   # comme la commande : jamais de traceback, une anomalie ERREUR_INTERNE
            resultat = resultat_erreur_interne(chemin, CONFIG_PAR_DEFAUT, date_execution, erreur, DIAGNOSTIC_PAR_DEFAUT)
        return vers_json(resultat)
    finally:
        shutil.rmtree(dossier, ignore_errors=True)


def _modules_de_la_page():
    if str(Path(__file__).resolve().parent) not in sys.path:      # vue_page.py et vue_demo.py sont à côté
        sys.path.insert(0, str(Path(__file__).resolve().parent))


def analyser_pour_la_page(nom: str, contenu, date_execution: str | None = None) -> str:
    """Pour la page : {"json": texte JSON de l'analyse (à télécharger), "vue": blocs à afficher}."""
    import json

    _modules_de_la_page()
    from vue_page import vue

    texte = analyser_texte(nom, contenu, date_execution)
    return json.dumps({"json": texte, "vue": vue(json.loads(texte))}, ensure_ascii=False)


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
