"""Mesure le poids des fichiers d'un dossier : python web/mesurer_poids.py dossier [fichier …]

Pour chaque fichier : taille brute et taille compressée en gzip (niveau 6, celui des serveurs
web courants ; mtime=0 pour un résultat stable). Sans liste, tous les fichiers du dossier.
C'est une estimation de ce qui transite si le serveur compresse le fichier ; ce que GitHub
Pages compresse réellement se vérifie après le déploiement (en-tête Content-Encoding).
Bibliothèque standard uniquement.
"""

import gzip
import sys
from pathlib import Path


def mesurer(dossier: Path, noms: list[str] | None = None) -> list[tuple[str, int, int]]:
    dossier = Path(dossier)
    chemins = [dossier / n for n in noms] if noms else sorted(p for p in dossier.rglob("*") if p.is_file())
    resultats = []
    for p in chemins:
        octets = p.read_bytes()
        resultats.append((p.relative_to(dossier).as_posix(), len(octets), len(gzip.compress(octets, 6, mtime=0))))
    return resultats


def en_mo(octets: int) -> str:
    return f"{octets / 1_000_000:.2f} Mo".replace(".", ",")


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if not argv:
        print(__doc__.splitlines()[0], file=sys.stderr)
        return 3
    resultats = mesurer(Path(argv[0]), argv[1:] or None)
    for nom, brut, compresse in resultats:
        print(f"{nom:28} {brut:>11} octets ({en_mo(brut)})   gzip : {compresse:>11} ({en_mo(compresse)})")
    total_brut = sum(r[1] for r in resultats)
    total_gzip = sum(r[2] for r in resultats)
    print(f"{'total':28} {total_brut:>11} octets ({en_mo(total_brut)})   gzip : {total_gzip:>11} ({en_mo(total_gzip)})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
