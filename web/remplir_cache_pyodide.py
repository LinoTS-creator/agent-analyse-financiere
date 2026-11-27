"""Remplit le cache local de Pyodide : python web/remplir_cache_pyodide.py [--cache DOSSIER] [--depuis DOSSIER]

Télécharge les 5 fichiers de Pyodide 314.0.3 chargés au démarrage (13,5 Mo) depuis le paquet
npm servi par jsDelivr, ou les copie depuis un dossier déjà téléchargé (--depuis), puis
vérifie CHAQUE empreinte contre web/pyodide-314.0.3.sha256. Un fichier d'empreinte différente
est supprimé et le script s'arrête avec le code 3. Le cache (défaut : cache/pyodide-314.0.3)
n'est jamais versionné.

C'est le seul script du projet qui accède au réseau, et seulement quand on le lance soi-même ;
la page elle-même ne fait aucun appel externe. Bibliothèque standard uniquement.
"""

import argparse
import hashlib
import shutil
import sys
import urllib.request
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE / "web"))

from construire import CACHE_PYODIDE, empreintes_pyodide  # noqa: E402

SOURCE = "https://cdn.jsdelivr.net/npm/pyodide@314.0.3/"


def remplir(cache: Path, depuis: Path | None = None, ouvrir=urllib.request.urlopen) -> list[str]:
    """Remplit `cache` ; renvoie les problèmes (liste vide = les 5 fichiers sont vérifiés)."""
    cache.mkdir(parents=True, exist_ok=True)
    problemes = []
    for nom, attendue in empreintes_pyodide().items():
        cible = cache / nom
        if cible.is_file() and hashlib.sha256(cible.read_bytes()).hexdigest() == attendue:
            continue                                            # déjà présent et vérifié
        if depuis is not None:
            shutil.copyfile(depuis / nom, cible)
        else:
            with ouvrir(SOURCE + nom, timeout=600) as reponse, cible.open("wb") as f:
                shutil.copyfileobj(reponse, f)
        if hashlib.sha256(cible.read_bytes()).hexdigest() != attendue:
            cible.unlink()
            problemes.append(f"{nom} : empreinte différente de la référence, fichier supprimé")
    return problemes


def main(argv=None) -> int:
    parseur = argparse.ArgumentParser(description="Remplit le cache local de Pyodide (fichiers vérifiés).")
    parseur.add_argument("--cache", default=str(CACHE_PYODIDE))
    parseur.add_argument("--depuis", help="dossier contenant déjà les 5 fichiers (pas de téléchargement)")
    args = parseur.parse_args(argv)
    problemes = remplir(Path(args.cache), Path(args.depuis) if args.depuis else None)
    for p in problemes:
        print(f"Erreur : {p}", file=sys.stderr)
    if problemes:
        return 3
    print(f"Cache vérifié : 5 fichiers dans {args.cache}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
