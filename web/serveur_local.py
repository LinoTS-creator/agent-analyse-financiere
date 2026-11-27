"""Serveur local pour essayer la page : python web/serveur_local.py [--port 8000] [--dossier site]

N'écoute que sur 127.0.0.1 (votre ordinateur, jamais le réseau), sert le dossier construit par
web/construire.py et fixe les types MIME dont la page a besoin (.mjs en JavaScript, .wasm en
application/wasm). Comme GitHub Pages, il n'ajoute AUCUN en-tête de sécurité : la CSP testée
est donc bien celle de la balise <meta> de index.html. Bibliothèque standard uniquement.
"""

import argparse
import functools
import http.server
import sys
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
TYPES = {".mjs": "text/javascript", ".js": "text/javascript", ".wasm": "application/wasm",
         ".json": "application/json", ".csv": "text/csv", ".zip": "application/zip",
         ".css": "text/css", ".html": "text/html"}


class Gestionnaire(http.server.SimpleHTTPRequestHandler):
    extensions_map = {**http.server.SimpleHTTPRequestHandler.extensions_map, **TYPES}

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")      # toujours la dernière construction
        super().end_headers()


def creer_serveur(dossier: Path, port: int) -> http.server.ThreadingHTTPServer:
    """Serveur sur 127.0.0.1 seulement (port 0 : un port libre choisi par le système)."""
    return http.server.ThreadingHTTPServer(("127.0.0.1", port), functools.partial(Gestionnaire, directory=str(dossier)))


def main(argv=None) -> int:
    parseur = argparse.ArgumentParser(description="Sert la page construite sur http://127.0.0.1:<port>/.")
    parseur.add_argument("--port", type=int, default=8000)
    parseur.add_argument("--dossier", default=str(RACINE / "site"))
    args = parseur.parse_args(argv)
    dossier = Path(args.dossier)
    if not (dossier / "index.html").is_file():
        print(f"Erreur : {dossier}/index.html absent. Lancez d'abord : python web/construire.py", file=sys.stderr)
        return 3
    serveur = creer_serveur(dossier, args.port)
    print(f"Page servie sur http://127.0.0.1:{args.port}/ (Ctrl+C pour arrêter)", flush=True)
    try:
        serveur.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
