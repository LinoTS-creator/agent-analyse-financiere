"""Commande : python -m controle_financier.correction balance.csv -d dossier_execution

Lance la boucle de correction avec les VRAIS agents (API Claude). Chaque appel est
payant : ne pas lancer sans l'accord de l'utilisateur.

Codes de sortie : 0 = succès, 1 = escalade, 2 = erreur, 3 = options invalides ou
clé API absente (aucun fichier n'est alors créé).
"""

import argparse
import sys
from datetime import datetime, timezone
from pathlib import Path

from controle_financier.sortie import CONFIG_PAR_DEFAUT

CODES = {"succes": 0, "escalade": 1, "erreur": 2}
CODE_OPTIONS_OU_CLE = 3


class _ErreurOptions(Exception):
    pass


class _Parseur(argparse.ArgumentParser):
    def error(self, message):
        raise _ErreurOptions(message)


def main(argv=None) -> int:
    parseur = _Parseur(prog="python -m controle_financier.correction",
                       description="Boucle de correction avec les agents de l'API Claude (appels payants).")
    parseur.add_argument("balance")
    parseur.add_argument("-d", "--dossier", required=True, help="dossier d'exécution NEUF")
    parseur.add_argument("--config", default=str(CONFIG_PAR_DEFAUT))
    parseur.add_argument("--date", help="date inscrite (défaut : maintenant, UTC)")
    parseur.add_argument("--run-id", help="identifiant de l'exécution (défaut : dérivé de la date)")
    parseur.add_argument("--plafond-tokens", type=int, default=200_000)
    try:
        args = parseur.parse_args(argv)
    except _ErreurOptions as e:
        print(f"Erreur d'options : {e}", file=sys.stderr)
        return CODE_OPTIONS_OU_CLE

    from controle_financier.correction.agents_api import AgentAPI, CleAPIAbsente, creer_client

    try:
        client = creer_client()          # AVANT tout fichier : arrêt clair si la clé manque
    except CleAPIAbsente as e:
        print(str(e), file=sys.stderr)
        return CODE_OPTIONS_OU_CLE

    from controle_financier.correction.boucle import ParametresBoucle, corriger

    date = args.date or datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    run_id = args.run_id or "run-" + "".join(c for c in date if c.isdigit())[:14]
    resultat = corriger(Path(args.balance), Path(args.config), Path(args.dossier), AgentAPI(client),
                        ParametresBoucle(run_id, date, plafond_tokens=args.plafond_tokens))
    print(f"{resultat.statut} ({resultat.raison}) — rapport : {Path(args.dossier) / 'rapport.json'}")
    return CODES[resultat.statut]


if __name__ == "__main__":
    sys.exit(main())
