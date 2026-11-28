"""Recoupe les empreintes de Pyodide avec l'archive publiée sur le GitHub de Pyodide.

    python web/recouper_pyodide_github.py [--archive pyodide-core-314.0.3.tar.bz2]

Source indépendante de jsDelivr et de npm : l'archive « pyodide-core » de la version 314.0.3,
publiée par le projet Pyodide sur GitHub. Étapes :
  1. téléchargement de l'archive (ou lecture de --archive) ;
  2. vérification de son SHA-256 contre l'empreinte publiée par GitHub pour ce fichier
     (champ « digest » de l'API des versions, recopié ci-dessous) ;
  3. lecture des 5 fichiers chargés au démarrage DANS l'archive, sans extraction ;
  4. comparaison de leur SHA-256 avec web/pyodide-314.0.3.sha256.
Code de sortie 0 si tout concorde, 3 sinon (chaque désaccord est affiché, rien n'est corrigé).
Bibliothèque standard uniquement ; seul accès réseau : le téléchargement de l'archive.
"""

import argparse
import hashlib
import shutil
import sys
import tarfile
import tempfile
import urllib.request
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE / "web"))

from construire import empreintes_pyodide  # noqa: E402

ARCHIVE = "pyodide-core-314.0.3.tar.bz2"
URL_ARCHIVE = f"https://github.com/pyodide/pyodide/releases/download/314.0.3/{ARCHIVE}"
# Empreinte publiée par GitHub (https://api.github.com/repos/pyodide/pyodide/releases/tags/314.0.3,
# champ assets[].digest de pyodide-core-314.0.3.tar.bz2, 6 757 808 octets), relevée le 28/11/2026.
ARCHIVE_SHA256 = "49b651e9f406f9a9fb1b4db3bf61d871791a0415649fb7b113fe346c5ddb58bb"


def sha256_fichier(chemin: Path) -> str:
    h = hashlib.sha256()
    with chemin.open("rb") as f:
        for bloc in iter(lambda: f.read(1 << 20), b""):
            h.update(bloc)
    return h.hexdigest()


def recouper(archive: Path) -> tuple[list[tuple[str, str, str]], list[str]]:
    """(lignes du tableau : fichier, empreinte lue dans l'archive, verdict), problèmes."""
    problemes = []
    if sha256_fichier(archive) != ARCHIVE_SHA256:
        return [], [f"{archive.name} : SHA-256 différent de l'empreinte publiée par GitHub ({ARCHIVE_SHA256})"]
    lignes = []
    with tarfile.open(archive, "r:bz2") as t:
        membres = {m.name.split("/", 1)[-1]: m for m in t.getmembers() if m.isfile()}
        for nom, reference in empreintes_pyodide().items():
            membre = membres.get(nom)
            if membre is None:
                problemes.append(f"{nom} : absent de l'archive")
                lignes.append((nom, "absent", "DÉSACCORD"))
                continue
            lue = hashlib.sha256(t.extractfile(membre).read()).hexdigest()
            accord = lue == reference
            lignes.append((nom, lue, "accord" if accord else "DÉSACCORD"))
            if not accord:
                problemes.append(f"{nom} : {lue} dans l'archive GitHub, {reference} dans la référence")
    return lignes, problemes


def main(argv=None) -> int:
    parseur = argparse.ArgumentParser(description="Recoupe les empreintes de Pyodide avec l'archive GitHub.")
    parseur.add_argument("--archive", help=f"{ARCHIVE} déjà téléchargée (sinon : téléchargement)")
    args = parseur.parse_args(argv)
    with tempfile.TemporaryDirectory() as temporaire:
        archive = Path(args.archive) if args.archive else Path(temporaire) / ARCHIVE
        if not args.archive:
            with urllib.request.urlopen(URL_ARCHIVE, timeout=600) as reponse, archive.open("wb") as f:
                shutil.copyfileobj(reponse, f)
        lignes, problemes = recouper(archive)
    for nom, empreinte, verdict in lignes:
        print(f"{nom:20} {empreinte}  {verdict}")
    for p in problemes:
        print(f"Désaccord : {p}", file=sys.stderr)
    if problemes:
        return 3
    print(f"Archive GitHub {ARCHIVE} vérifiée ; les 5 empreintes concordent avec la référence.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
