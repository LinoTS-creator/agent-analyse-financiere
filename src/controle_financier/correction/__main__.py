"""Commande : python -m controle_financier.correction [--agent api|manuel] balance.csv -d dossier_execution
          ou : python -m controle_financier.correction --demo succes|escalade|libelle_piege [-d dossier]

--agent api (défaut) : boucle de correction avec les VRAIS agents (API Claude). Chaque
appel est payant : ne pas lancer sans l'accord de l'utilisateur.
--agent manuel : AUCUN appel à l'API, aucune clé nécessaire. Chaque requête est écrite
dans travail/<run_id>/attente/<n>_<role>_requete.json et la commande attend la réponse
écrite à la main dans <n>_<role>_reponse.json (voir manuel.py).
--demo NOM : démonstration gratuite (agent factice, aucun réseau), rejouée depuis son
journal et comparée octet pour octet (voir demos.py). Code 0 si la démo a montré ce
qu'elle doit montrer et que le rejeu est identique, 2 sinon.
--effort low|medium|high : effort des rôles Opus (agent api seulement ; défaut high).

Codes de sortie : 0 = succès, 1 = escalade, 2 = erreur, 3 = options invalides ou
clé API absente (aucun fichier n'est alors créé).
"""

import argparse
import sys
from datetime import datetime, timezone
from pathlib import Path

from controle_financier.correction.agents_api import EFFORTS_AUTORISES   # sans le SDK (import tardif)
from controle_financier.correction.demos import DEMOS
from controle_financier.diagnostic import DIAGNOSTIC_PAR_DEFAUT
from controle_financier.sortie import CONFIG_PAR_DEFAUT

CODES = {"succes": 0, "escalade": 1, "erreur": 2}
CODE_OPTIONS_OU_CLE = 3


class _ErreurOptions(Exception):
    pass


class _Parseur(argparse.ArgumentParser):
    def error(self, message):
        raise _ErreurOptions(message)


def _incompatibilites(args) -> str | None:
    if args.demo:
        autres = [nom for nom, valeur in (("balance", args.balance), ("--effort", args.effort),
                                          ("--delai-max", args.delai_max), ("--date", args.date),
                                          ("--run-id", args.run_id)) if valeur is not None]
        if args.agent != "api":
            autres.append("--agent")
        if autres:
            return f"--demo ne se combine pas avec {', '.join(autres)} (la démo fixe balance, agent et date)."
        return None
    if args.balance is None or args.dossier is None:
        return "indiquer la balance et le dossier d'exécution (-d), ou une démo (--demo)."
    if args.agent == "manuel" and args.effort is not None:
        return "--effort ne s'applique qu'à l'agent api."
    return None


def _demo(args) -> int:
    from controle_financier.correction.demos import lancer_demo, resume

    dossier = Path(args.dossier) if args.dossier else Path(args.travail) / f"demo_{args.demo}"
    try:
        resultat = lancer_demo(args.demo, dossier, Path(args.config), Path(args.diagnostic))
    except FileExistsError as e:
        print(f"Erreur d'options : {e}", file=sys.stderr)
        return CODE_OPTIONS_OU_CLE
    print(resume(resultat))
    return 0 if resultat.reussie else CODES["erreur"]


def main(argv=None) -> int:
    parseur = _Parseur(prog="python -m controle_financier.correction",
                       description="Boucle de correction avec les agents de l'API Claude (appels payants).")
    parseur.add_argument("balance", nargs="?")
    parseur.add_argument("-d", "--dossier", help="dossier d'exécution NEUF (démo : défaut <travail>/demo_<nom>)")
    parseur.add_argument("--config", default=str(CONFIG_PAR_DEFAUT))
    parseur.add_argument("--diagnostic", default=str(DIAGNOSTIC_PAR_DEFAUT),
                         help="fichier des règles du diagnostic (absent ou invalide : CONFIG_INVALIDE, escalade)")
    parseur.add_argument("--date", help="date inscrite (défaut : maintenant, UTC)")
    parseur.add_argument("--run-id", help="identifiant de l'exécution (défaut : dérivé de la date)")
    parseur.add_argument("--plafond-tokens", type=int, default=200_000)
    parseur.add_argument("--agent", choices=("api", "manuel"), default="api",
                         help="api : appels payants ; manuel : réponses écrites à la main, sans API")
    parseur.add_argument("--travail", default="travail",
                         help="agent manuel : dossier de travail (requêtes et réponses dans <travail>/<run_id>/attente)")
    parseur.add_argument("--delai-max", type=float, default=None,
                         help="agent manuel : secondes d'attente au plus par réponse (défaut : sans limite)")
    parseur.add_argument("--effort", choices=EFFORTS_AUTORISES,
                         help="agent api : effort des rôles analyste, correcteur, cohérence (défaut : high)")
    parseur.add_argument("--demo", choices=DEMOS, help="démonstration gratuite, sans réseau")
    try:
        args = parseur.parse_args(argv)
    except _ErreurOptions as e:
        print(f"Erreur d'options : {e}", file=sys.stderr)
        return CODE_OPTIONS_OU_CLE

    probleme = _incompatibilites(args)
    if probleme:
        print(f"Erreur d'options : {probleme}", file=sys.stderr)
        return CODE_OPTIONS_OU_CLE
    if args.demo:
        return _demo(args)

    date = args.date or datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    run_id = args.run_id or "run-" + "".join(c for c in date if c.isdigit())[:14]

    if args.agent == "manuel":
        from controle_financier.correction.manuel import AgentManuel

        attente = Path(args.travail) / run_id / "attente"
        try:
            agent = AgentManuel(attente, delai_max=args.delai_max,
                                annoncer=lambda message: print(message, file=sys.stderr, flush=True))
        except ValueError as e:
            print(f"Erreur d'options : {e}", file=sys.stderr)
            return CODE_OPTIONS_OU_CLE
        print(f"Agent manuel : aucun appel à l'API. Requêtes et réponses dans {attente}", file=sys.stderr)
    else:
        from controle_financier.correction.agents_api import AgentAPI, CleAPIAbsente, creer_client

        try:
            client = creer_client()          # AVANT tout fichier : arrêt clair si la clé manque
        except CleAPIAbsente as e:
            print(str(e), file=sys.stderr)
            return CODE_OPTIONS_OU_CLE
        agent = AgentAPI(client, effort=args.effort)

    from controle_financier.correction.boucle import ParametresBoucle, corriger

    try:
        resultat = corriger(Path(args.balance), Path(args.config), Path(args.dossier), agent,
                            ParametresBoucle(run_id, date, plafond_tokens=args.plafond_tokens),
                            Path(args.diagnostic))
    except KeyboardInterrupt:
        print("Interrompu : le journal de cette exécution est incomplet.", file=sys.stderr)
        return CODES["erreur"]
    print(f"{resultat.statut} ({resultat.raison}) — rapport : {Path(args.dossier) / 'rapport.json'}")
    return CODES[resultat.statut]


if __name__ == "__main__":
    sys.exit(main())
