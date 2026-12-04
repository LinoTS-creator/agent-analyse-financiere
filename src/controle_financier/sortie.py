"""Assemblage du résultat JSON et commande en ligne.

Ordre d'exécution :
  charger_configuration, charger_regles → lire_balance → controler_equilibre
  → controler_cloture → calculer_sig → calculer_caf → controler_soldes_anormaux
  → calculer_bilan_fonctionnel → controles_croises (résultat net, CAF, trésorerie nette)
  → calculer_ratios → evaluer_diagnostic

Règles de sortie (version_format 1.4) :
- dès qu'il existe une anomalie bloquante, « sig », « caf », « bilan_fonctionnel »,
  « ratios » et « diagnostic » valent null ;
- montants écrits avec montant_en_texte ("1234.50") ;
- anomalies triées par gravité (bloquante, avertissement, information),
  puis par ligne (anomalies sans ligne en premier), puis par code ;
- chaque anomalie porte un identifiant stable (code:compte:champ, sans le
  numéro de ligne) et une action_suggeree (actions.py) — version_format 1.1 ;
- sortie déterministe : même fichier + même configuration + même date
  → même JSON, octet pour octet (la date est un paramètre, jamais lue ici) ;
- balance N−1 facultative (version_format 1.3) : mêmes contrôles et calculs, sans
  diagnostic, dans « exercice_precedent » (avec ses propres statut et anomalies),
  puis « comparaison » (comparaison.py). Le code de sortie est le plus grave des deux statuts ;
- fichier d'informations complémentaires facultatif (version_format 1.4) : avec les deux
  balances, « tableau_financement » (financement.py, partie 1 et contrôles). Ses anomalies
  (avertissements) vont dans la liste de l'exercice N.

Commande : python -m controle_financier balance.csv [--precedente balance_n_1.csv]
           [--informations informations.toml] -o resultat.json
           [--config …] [--diagnostic …]
Codes de sortie : 0 = ok, 1 = avertissements, 2 = bloquant.
"""

import argparse
import hashlib
import json
import sys
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

from controle_financier import __version__
from controle_financier.actions import action_suggeree
from controle_financier.anomalies import Anomalie, Gravite, creer_anomalie, identifiants_stables, statut_global
from controle_financier.bilan import BilanFonctionnel, calculer_bilan_fonctionnel, comptes_effets_escomptes
from controle_financier.balance import controler_equilibre, lire_balance
from controle_financier.caf import calculer_caf
from controle_financier.comparaison import (CONVENTION_POURCENTAGE, Exercice, LigneComparaison, ResultatComparaison,
                                            comparer)
from controle_financier.cloture import controler_cloture
from controle_financier.configuration import charger_configuration
from controle_financier.controles import LIBELLE_TRESORERIE_NETTE, ResultatControle, controle_tresorerie_nette, controles_croises
from controle_financier.diagnostic import DIAGNOSTIC_PAR_DEFAUT, charger_regles, evaluer_diagnostic
from controle_financier.financement import TableauFinancement, calculer_tableau_financement, non_calcule
from controle_financier.informations import ResultatInformations, lire_informations
from controle_financier.ratios import ResultatRatios, calculer_ratios
from controle_financier.montants import montant_en_texte
from controle_financier.sig import MontantSIG, calculer_sig
from controle_financier.soldes import controler_soldes_anormaux

VERSION_FORMAT = "1.4"   # 1.1 : identifiant stable, champ et action_suggeree ; 1.2 : bilan, ratios, diagnostic ;
                         # 1.3 : balance N−1 (meta.balance_precedente, exercice_precedent) et comparaison ;
                         # 1.4 : tableau de financement (meta.informations_complementaires) ; partie 2 au lot F2
CONFIG_PAR_DEFAUT = Path(__file__).resolve().parents[2] / "config" / "plan_sig.toml"
CODES_SORTIE = {"ok": 0, "avertissements": 1, "bloquant": 2}
CODE_ERREUR_OPTIONS = 3   # options de la commande invalides (remplace le code 2 d'argparse)
_ORDRE_GRAVITE = {Gravite.BLOQUANTE: 0, Gravite.AVERTISSEMENT: 1, Gravite.INFORMATION: 2}
_ETATS_CLOTURE = {
    "SOLDE_COMPTE_12": "solde_compte_12",
    "BALANCE_DEJA_CLOTUREE": "balance_deja_cloturee",
    "AUCUN_FLUX_GESTION": "aucun_flux_gestion",
}


# ---------------------------------------------------------------------------
# Conversion en dictionnaires JSON
# ---------------------------------------------------------------------------


def _formule_vers_dict(f: MontantSIG) -> dict:
    return {
        "libelle": f.libelle,
        "type": f.type,
        "montant": montant_en_texte(f.montant),
        "composantes": [
            {"element": c.element, "signe": "+" if c.signe > 0 else "-", "montant": montant_en_texte(c.montant)}
            for c in f.composantes
        ],
        "comptes": [
            {
                "numero_compte": d.numero_compte,
                "libelle": d.libelle,
                "solde": montant_en_texte(d.solde),
                "contribution": montant_en_texte(d.contribution),
                "ligne": d.ligne,
            }
            for d in f.comptes
        ],
    }


def _texte(m):
    return None if m is None else montant_en_texte(m)


def _bilan_vers_dict(b: BilanFonctionnel) -> dict:
    return {
        "resultat_exercice": _texte(b.resultat_exercice),
        "masses": {
            code: {
                "libelle": m.libelle,
                "cote": m.cote,
                "montant": _texte(m.montant),
                "resultat_exercice": _texte(m.resultat_exercice),
                "postes": [
                    {
                        "code": p.code,
                        "libelle": p.libelle,
                        "montant": _texte(p.montant),
                        "comptes": [
                            {
                                "numero_compte": c.numero_compte,
                                "libelle": c.libelle,
                                "solde": _texte(c.solde),
                                "montant": _texte(c.montant),
                                "solde_inverse": c.inverse,
                                "ligne": c.ligne,
                            }
                            for c in p.comptes
                        ],
                    }
                    for p in m.postes
                ],
            }
            for code, m in b.masses.items()
        },
        "fr": _texte(b.fr),
        "bfre": _texte(b.bfre),
        "bfrhe": _texte(b.bfrhe),
        "bfr": _texte(b.bfr),
        "tresorerie_nette": {
            "par_fr_moins_bfr": _texte(b.tresorerie_nette_fr_bfr),
            "par_tresorerie_active_moins_passive": _texte(b.tresorerie_nette_tresorerie),
        },
    }


def _ratios_vers_dict(r: ResultatRatios) -> dict:
    return {
        code: {
            "libelle": x.libelle,
            "unite": x.unite,
            "formule": x.formule,
            "numerateur": _texte(x.numerateur),
            "denominateur": _texte(x.denominateur),
            "multiplicateur": _texte(x.multiplicateur),
            "valeur": _texte(x.valeur),        # arrondie à 2 décimales seulement ici (ROUND_HALF_UP)
        }
        for code, x in r.ratios.items()
    }


def _anomalies_vers_json(anomalies: list[Anomalie], configuration) -> list[dict]:
    """Identifiants attribués dans l'ordre de production (déterministe), PUIS tri pour l'affichage.

    Chaque anomalie : identifiant, les champs de Anomalie.vers_dict(), champ, action_suggeree.
    """
    paires = list(zip(identifiants_stables(anomalies), anomalies))
    paires.sort(key=lambda p: (_ORDRE_GRAVITE[p[1].gravite], p[1].ligne or 0, p[1].code))
    return [
        {
            "identifiant": identifiant,
            **a.vers_dict(),
            "champ": a.champ,
            "action_suggeree": action_suggeree(a, configuration),
        }
        for identifiant, a in paires
    ]


def _non_executes() -> list[dict]:
    return [
        ResultatControle("resultat_net", "Résultat net des SIG = produits (classe 7) − charges (classe 6)",
                         "non_execute", None, None, None, None).vers_dict(),
        ResultatControle("caf", "CAF additive = CAF soustractive", "non_execute", None, None, None, None).vers_dict(),
        ResultatControle("tresorerie_nette", LIBELLE_TRESORERIE_NETTE,
                         "non_execute", None, None, None, None).vers_dict(),
    ]


def _empreinte(chemin: str | Path) -> str | None:
    """SHA-256 du fichier, ou None s'il est absent ou illisible."""
    octets = _lire_octets(Path(chemin))
    return hashlib.sha256(octets).hexdigest() if octets is not None else None


def _meta(fichier: Path, date_execution: str, encodage, configuration, chemin_configuration,
          regles, chemin_diagnostic) -> dict:
    return {
        "version_format": VERSION_FORMAT,
        "version_outil": __version__,
        "referentiel": configuration.referentiel if configuration else None,
        "version_configuration": configuration.version if configuration else None,
        "sha256_configuration": _empreinte(chemin_configuration),
        "version_diagnostic": regles.version if regles else None,
        "sha256_diagnostic": _empreinte(chemin_diagnostic),
        "fichier": fichier.name,
        "sha256": _empreinte(fichier),
        "encodage": encodage,
        "date_execution": date_execution,
    }


def _lire_octets(fichier: Path) -> bytes | None:
    try:
        return fichier.read_bytes()
    except OSError:
        return None


# ---------------------------------------------------------------------------
# Analyse complète
# ---------------------------------------------------------------------------


@dataclass
class _AnalyseExercice:
    """Résultat de l'analyse d'UNE balance (N ou N−1), avant mise en forme finale."""
    anomalies: list[Anomalie]
    encodage: str | None
    parties: dict          # equilibre, cloture, sig, caf, bilan_fonctionnel, ratios, diagnostic, controles_croises
    exercice: Exercice     # objets calculés, pour la comparaison


def _analyser_balance(fichier: Path, config, anomalies: list[Anomalie],
                      effets_escomptes: Decimal = Decimal("0")) -> _AnalyseExercice:
    """Contrôles et calculs d'une balance ; « anomalies » contient déjà celles de la configuration.

    « effets_escomptes » : effets escomptés non échus du fichier d'informations, ajoutés au bilan
    fonctionnel (bilan.comptes_effets_escomptes) ; 0 sans fichier d'informations.

    Le diagnostic n'est pas évalué ici : il attend la comparaison N / N−1 (règles d'évolution).
    """
    lecture = lire_balance(fichier)
    anomalies.extend(lecture.anomalies)
    balance = lecture.balance

    equilibre = cloture = sig = caf = bilan_json = ratios_json = None
    controles = _non_executes()
    res_sig = res_caf = bilan = ratios = None

    if balance is not None:
        res_equilibre = controler_equilibre(balance)
        anomalies.extend(res_equilibre.anomalies)
        equilibre = res_equilibre.vers_dict()

        if config is not None:
            anomalies_cloture = controler_cloture(balance, config)
            anomalies.extend(anomalies_cloture)
            cloture = {
                "execute": True,
                "etat": _ETATS_CLOTURE[anomalies_cloture[0].code] if anomalies_cloture else "normale",
            }

            res_sig = calculer_sig(balance, config)
            anomalies.extend(res_sig.anomalies)
            res_caf = calculer_caf(balance, config)
            anomalies.extend(controler_soldes_anormaux(balance, config))
            bilan = calculer_bilan_fonctionnel(balance, config, res_sig, tuple(anomalies),
                                               comptes_effets_escomptes(config, effets_escomptes))
            anomalies.extend(bilan.anomalies)       # comptes de bilan non rattachés, BILAN_NON_CONFIGURE

            res_controles = controles_croises(balance, config, res_sig, res_caf, tuple(anomalies))
            anomalies.extend(res_controles.anomalies)
            controle_tn, anomalies_tn = controle_tresorerie_nette(bilan)
            anomalies.extend(anomalies_tn)
            controles = [c.vers_dict() for c in (*res_controles.controles, controle_tn)]

            ratios = calculer_ratios(balance, config, res_sig, res_caf, bilan, tuple(anomalies))
            anomalies.extend(ratios.anomalies)      # RATIO_NON_CALCULABLE, RATIOS_NON_CONFIGURES

            if bilan.calcule:
                bilan_json = _bilan_vers_dict(bilan)
            if ratios.calcule:
                ratios_json = _ratios_vers_dict(ratios)

            if res_sig.calcule:
                sig = {code: _formule_vers_dict(s) for code, s in res_sig.sig.items()}
            if res_caf.calcule:
                caf = {methode: _formule_vers_dict(f) for methode, f in res_caf.caf.items()}

    bloquant = statut_global(anomalies) == "bloquant"
    if bloquant:
        # règle : rien de calculé (SIG, CAF, bilan, ratios, diagnostic) dès qu'une anomalie est bloquante
        sig = caf = bilan_json = ratios_json = None
    return _AnalyseExercice(
        anomalies,
        balance.encodage if balance else None,
        {
            "equilibre": equilibre,
            "cloture": cloture,
            "sig": sig,
            "caf": caf,
            "bilan_fonctionnel": bilan_json,
            "ratios": ratios_json,
            "diagnostic": None,                     # rempli par analyser(), après la comparaison
            "controles_croises": controles,
        },
        Exercice(bloquant, res_sig, res_caf, bilan, ratios, balance),
    )


def _ligne_comparaison_vers_dict(x: LigneComparaison) -> dict:
    return {
        "categorie": x.categorie,
        "code": x.code,
        "libelle": x.libelle,
        "unite": x.unite,
        "unite_variation": x.unite_variation,
        "n": _texte(x.n),
        "n_1": _texte(x.n_1),
        "variation": _texte(x.variation),
        "variation_pct": _texte(x.variation_pct),   # arrondie à 2 décimales seulement ici (ROUND_HALF_UP)
        "raison_pct": x.raison_pct,
        "sens": x.sens,
    }


def _comparaison_vers_dict(c: ResultatComparaison) -> dict:
    return {
        "calculee": c.calculee,
        "raison": c.raison,
        "convention_pourcentage": CONVENTION_POURCENTAGE,
        "lignes": [_ligne_comparaison_vers_dict(x) for x in c.lignes],
    }


def _ligne_financement_vers_dict(x) -> dict:
    return {
        "code": x.code,
        "libelle": x.libelle,
        "montant": _texte(x.montant),
        "source": x.source,
        "formule": x.formule,
        "detail": [{"libelle": d.libelle, "montant": _texte(d.montant)} for d in x.detail],
    }


def _tableau_vers_dict(t: TableauFinancement) -> dict:
    p = t.partie_1
    return {
        "calcule": t.calcule,
        "raison": t.raison,
        "statut": t.statut,
        "ecart_variation_fr": _texte(t.ecart_variation_fr),
        "message": t.message,
        "partie_1": None if p is None else {
            "emplois": [_ligne_financement_vers_dict(x) for x in p.emplois],
            "ressources": [_ligne_financement_vers_dict(x) for x in p.ressources],
            "total_emplois": _texte(p.total_emplois),
            "total_ressources": _texte(p.total_ressources),
            "variation_fr": _texte(p.variation_fr),
            "sens_variation_fr": p.sens,
        },
        "partie_2": None if t.partie_2 is None else {
            "groupes": [
                {
                    "code": g.code,
                    "libelle": g.libelle,
                    "lignes": [
                        {
                            "code": x.code,
                            "libelle": x.libelle,
                            "besoin": _texte(x.besoin),
                            "degagement": _texte(x.degagement),
                            "postes": [
                                {"code": v.code, "libelle": v.libelle, "n_1": _texte(v.n_1), "n": _texte(v.n),
                                 "variation": _texte(v.variation)}
                                for v in x.postes
                            ],
                        }
                        for x in g.lignes
                    ],
                    "total_besoins": _texte(g.total_besoins),
                    "total_degagements": _texte(g.total_degagements),
                    "solde": _texte(g.solde),
                }
                for g in t.partie_2.groupes
            ],
            "total": _texte(t.partie_2.total),
        },
        "controles": [
            {"code": c.code, "libelle": c.libelle, "statut": c.statut, "attendu": _texte(c.attendu),
             "obtenu": _texte(c.obtenu), "ecart": _texte(c.ecart), "motif": c.motif}
            for c in t.controles
        ],
    }


def _calculer_tableau(config, n: Exercice, precedent: Exercice | None,
                      lecture: ResultatInformations | None) -> TableauFinancement:
    """Partie 1 du tableau de financement, ou la raison pour laquelle elle n'est pas calculée."""
    if config is None or config.tableau_financement is None:
        return non_calcule("non_configure")
    if precedent is None:
        return non_calcule("balance_precedente_absente")
    if lecture is None:
        return non_calcule("informations_absentes")
    if lecture.informations is None:
        return non_calcule("informations_invalides")
    if n.bloquant:
        return non_calcule("exercice_bloquant")
    if precedent.bloquant:
        return non_calcule("exercice_precedent_bloquant")
    for e in (n, precedent):
        if not (e.sig and e.sig.calcule and e.caf and e.caf.calcule and e.bilan and e.bilan.calcule):
            return non_calcule("calculs_non_disponibles")
    return calculer_tableau_financement(config, n, precedent, lecture.informations)


def analyser(fichier: str | Path, chemin_configuration: str | Path, date_execution: str,
             chemin_diagnostic: str | Path = DIAGNOSTIC_PAR_DEFAUT,
             fichier_precedent: str | Path | None = None,
             fichier_informations: str | Path | None = None) -> dict:
    """Exécute tous les contrôles dans l'ordre et renvoie le résultat (dictionnaire JSON).

    Avec « fichier_precedent » (balance N−1) : la balance N−1 passe les mêmes contrôles et
    calculs (sans diagnostic) dans « exercice_precedent », puis « comparaison » est calculée.
    Avec « fichier_informations » (et la balance N−1) : « tableau_financement », partie 1.
    « statut_global » et « anomalies » restent ceux de l'exercice N ; ceux de N−1 sont dans
    « exercice_precedent ». Sans balance N−1 : « comparaison » et « exercice_precedent » valent null.
    """
    fichier = Path(fichier)
    anomalies: list[Anomalie] = []

    res_config = charger_configuration(chemin_configuration)
    anomalies.extend(res_config.anomalies)
    config = res_config.configuration

    res_regles = charger_regles(chemin_diagnostic)
    anomalies.extend(res_regles.anomalies)
    regles = res_regles.regles

    # Le fichier d'informations est lu d'abord : ses effets escomptés entrent dans les bilans.
    lecture_informations = None
    if fichier_informations is not None:
        fichier_informations = Path(fichier_informations)
        lecture_informations = lire_informations(fichier_informations)
    informations = lecture_informations.informations if lecture_informations else None
    effets = informations.effets_escomptes_non_echus if informations else None
    zero = Decimal("0")

    analyse = _analyser_balance(fichier, config, anomalies, effets[0] if effets else zero)

    comparaison = exercice_precedent = meta_precedente = resultat_comparaison = exercice_n_1 = None
    if fichier_precedent is not None:
        fichier_precedent = Path(fichier_precedent)
        precedente = _analyser_balance(fichier_precedent, config, [], effets[1] if effets else zero)
        meta_precedente = {
            "fichier": fichier_precedent.name,
            "sha256": _empreinte(fichier_precedent),
            "encodage": precedente.encodage,
        }
        parties = dict(precedente.parties)
        del parties["diagnostic"]               # le diagnostic ne porte que sur l'exercice N
        exercice_precedent = {
            "statut_global": statut_global(precedente.anomalies),
            **parties,
            "anomalies": _anomalies_vers_json(precedente.anomalies, config),
        }
        bloquant_n = analyse.exercice.bloquant or config is None
        resultat_comparaison = comparer(config, replace(analyse.exercice, bloquant=bloquant_n), precedente.exercice)
        comparaison = _comparaison_vers_dict(resultat_comparaison)
        exercice_n_1 = precedente.exercice

    tableau = meta_informations = None
    if fichier_informations is not None or fichier_precedent is not None:
        if lecture_informations is not None:
            anomalies.extend(lecture_informations.anomalies)
            meta_informations = {"fichier": fichier_informations.name, "sha256": lecture_informations.sha256}
        n = replace(analyse.exercice, bloquant=analyse.exercice.bloquant or config is None)
        resultat_tableau = _calculer_tableau(config, n, exercice_n_1, lecture_informations)
        anomalies.extend(resultat_tableau.anomalies)
        tableau = _tableau_vers_dict(resultat_tableau)

    e = analyse.exercice
    if regles is not None and e.bilan is not None and e.ratios is not None and not e.bloquant:
        analyse.parties["diagnostic"] = evaluer_diagnostic(
            regles, e.bilan, e.ratios, tuple(anomalies), resultat_comparaison).vers_dict()

    meta = _meta(fichier, date_execution, analyse.encodage, config, chemin_configuration, regles, chemin_diagnostic)
    meta["balance_precedente"] = meta_precedente
    meta["informations_complementaires"] = meta_informations
    return {
        "meta": meta,
        "statut_global": statut_global(anomalies),
        **analyse.parties,
        "comparaison": comparaison,
        "tableau_financement": tableau,
        "anomalies": _anomalies_vers_json(anomalies, config),
        "exercice_precedent": exercice_precedent,
    }


def resultat_erreur_interne(
    fichier: str | Path, chemin_configuration: str | Path, date_execution: str, erreur: BaseException,
    chemin_diagnostic: str | Path = DIAGNOSTIC_PAR_DEFAUT,
) -> dict:
    """Résultat minimal quand une exception imprévue empêche l'analyse.

    Pas de traceback, mais le type et le message de l'exception sont donnés
    pour permettre le diagnostic.
    """
    fichier = Path(fichier)
    anomalie = creer_anomalie(
        "ERREUR_INTERNE",
        f"Erreur interne de l'outil. Type : {type(erreur).__name__}. Message : {erreur}. "
        "Aucun résultat n'est fiable. Signalez ce message avec le fichier analysé.",
    )
    meta = _meta(fichier, date_execution, None, None, chemin_configuration, None, chemin_diagnostic)
    meta["balance_precedente"] = None
    meta["informations_complementaires"] = None
    return {
        "meta": meta,
        "statut_global": "bloquant",
        "equilibre": None,
        "cloture": None,
        "sig": None,
        "caf": None,
        "bilan_fonctionnel": None,
        "ratios": None,
        "diagnostic": None,
        "controles_croises": _non_executes(),
        "comparaison": None,
        "tableau_financement": None,
        "anomalies": _anomalies_vers_json([anomalie], None),
        "exercice_precedent": None,
    }


def vers_json(resultat: dict) -> str:
    """Texte JSON stable : indentation fixe, accents conservés, ordre des clés conservé, fin de ligne finale."""
    return json.dumps(resultat, ensure_ascii=False, indent=2) + "\n"


# ---------------------------------------------------------------------------
# Commande en ligne
# ---------------------------------------------------------------------------


class _ErreurOptions(Exception):
    """Options de la commande invalides."""


class _Parseur(argparse.ArgumentParser):
    """argparse quitte avec le code 2 en cas d'erreur d'options : on le remplace par le code 3."""

    def error(self, message: str):
        raise _ErreurOptions(message)


def main(argv: list[str] | None = None) -> int:
    parseur = _Parseur(
        prog="python -m controle_financier",
        description="Contrôle d'une balance comptable : équilibre, clôture, SIG, CAF, bilan fonctionnel, "
                    "ratios, diagnostic, contrôles croisés. "
                    "Codes de sortie : 0 ok, 1 avertissements, 2 bloquant, 3 erreur d'options.",
    )
    parseur.add_argument("balance", help="fichier CSV de la balance (séparateur point-virgule)")
    parseur.add_argument("--precedente", help="fichier CSV de la balance de l'exercice précédent (N−1), pour la comparaison")
    parseur.add_argument("--informations", help="fichier TOML des informations complémentaires (tableau de financement)")
    parseur.add_argument("-o", "--sortie", help="fichier JSON à écrire (par défaut : sortie standard)")
    parseur.add_argument("--config", default=str(CONFIG_PAR_DEFAUT), help="fichier de configuration TOML")
    parseur.add_argument("--diagnostic", default=str(DIAGNOSTIC_PAR_DEFAUT), help="fichier des règles du diagnostic (TOML)")
    parseur.add_argument("--date", help="date d'exécution à inscrire (par défaut : maintenant, en UTC)")
    try:
        args = parseur.parse_args(argv)
    except _ErreurOptions as erreur:
        print(parseur.format_usage().rstrip(), file=sys.stderr)
        print(f"Erreur d'options : {erreur}", file=sys.stderr)
        return CODE_ERREUR_OPTIONS

    date = args.date or datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    try:
        resultat = analyser(args.balance, args.config, date, args.diagnostic, args.precedente, args.informations)
    except Exception as erreur:  # jamais de traceback : l'erreur devient une anomalie
        resultat = resultat_erreur_interne(args.balance, args.config, date, erreur, args.diagnostic)

    texte = vers_json(resultat)
    if args.sortie:
        try:
            Path(args.sortie).write_text(texte, encoding="utf-8", newline="\n")
        except OSError as erreur:
            print(f"Impossible d'écrire « {args.sortie} » : {erreur.strerror}.", file=sys.stderr)
            return CODES_SORTIE["bloquant"]
    else:
        sys.stdout.write(texte)
    return code_de_sortie(resultat)


def code_de_sortie(resultat: dict) -> int:
    """Le plus grave des statuts de N et de N−1 (une balance N−1 bloquante ne passe pas inaperçue)."""
    statuts = [resultat["statut_global"]]
    if resultat.get("exercice_precedent"):
        statuts.append(resultat["exercice_precedent"]["statut_global"])
    return max(CODES_SORTIE[s] for s in statuts)
