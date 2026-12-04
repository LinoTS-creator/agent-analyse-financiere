"""Catalogue des actions suggérées (champ action_suggeree de chaque anomalie).

Mêmes règles que le catalogue des anomalies :
- liste FERMÉE de types d'action ;
- chaque code d'anomalie a exactement UN type d'action, lu ici et jamais
  choisi au moment de la création ;
- un code absent du catalogue est une erreur.

action_suggeree est calculée par Python, jamais par une IA. Les comptes cibles
possibles viennent de la configuration (cibles de ventilation, racines de même
classe pour un reclassement).

Version 1 : seules les anomalies BLOQUANTES de type VENTILER ou RECLASSER
peuvent être corrigées par un agent (correction_par_agent_autorisee = true).
"""

from enum import Enum

from controle_financier.anomalies import CATALOGUE, Anomalie, Gravite
from controle_financier.configuration import Configuration
from controle_financier.montants import montant_en_texte


class TypeAction(str, Enum):
    VENTILER = "VENTILER"                # répartir un compte global sur ses sous-comptes
    RECLASSER = "RECLASSER"              # déplacer le solde d'un compte vers un autre de même classe
    VERIFIER_SAISIE = "VERIFIER_SAISIE"  # contrôler une donnée dans les pièces (humain)
    COMPLETER = "COMPLETER"              # ajouter une donnée absente (humain)
    ESCALADER = "ESCALADER"              # aucun agent n'a le droit de corriger
    AUCUNE = "AUCUNE"                    # rien à corriger


TYPES_CORRIGEABLES_PAR_AGENT = frozenset({TypeAction.VENTILER, TypeAction.RECLASSER})

# Code d'anomalie → type d'action. Tout code du catalogue d'anomalies doit y figurer.
CATALOGUE_ACTIONS: dict[str, TypeAction] = {
    # Lecture du fichier
    "FICHIER_ILLISIBLE":           TypeAction.ESCALADER,
    "ENCODAGE_WINDOWS_1252":       TypeAction.VERIFIER_SAISIE,
    "FICHIER_VIDE":                TypeAction.ESCALADER,
    "COLONNE_MANQUANTE":           TypeAction.COMPLETER,
    "EN_TETE_AMBIGU":              TypeAction.VERIFIER_SAISIE,
    "LIGNE_INCOMPLETE":            TypeAction.COMPLETER,
    "NUMERO_COMPTE_INVALIDE":      TypeAction.COMPLETER,
    "MONTANT_ILLISIBLE":           TypeAction.VERIFIER_SAISIE, # type = quoi faire ; autorisation agent = false (actions.py)
    "MONTANT_NEGATIF":             TypeAction.VERIFIER_SAISIE, # type = quoi faire ; autorisation agent = false (actions.py)
    "COMPTE_EN_DOUBLE":            TypeAction.VERIFIER_SAISIE, # type = quoi faire ; autorisation agent = false (actions.py)
    "LIGNE_A_ZERO":                TypeAction.AUCUNE,
    # Équilibre et état de la balance
    "BALANCE_DESEQUILIBREE":       TypeAction.VERIFIER_SAISIE, # type = quoi faire ; autorisation agent = false (actions.py)
    "BALANCE_DEJA_CLOTUREE":       TypeAction.ESCALADER,
    "SOLDE_COMPTE_12":             TypeAction.VERIFIER_SAISIE,
    "AUCUN_FLUX_GESTION":          TypeAction.ESCALADER,
    # Classement des comptes
    "CONFIG_INVALIDE":             TypeAction.ESCALADER,
    "CONFIG_CONFLIT_RACINE":       TypeAction.ESCALADER,
    "COMPTE_NON_CLASSE":           TypeAction.RECLASSER,
    "COMPTE_NON_CLASSE_SOLDE_NUL": TypeAction.AUCUNE,
    "COMPTE_A_VENTILER":           TypeAction.VENTILER,
    "COMPTE_BILAN_NON_CLASSE":     TypeAction.COMPLETER,     # racine à ajouter à la configuration (humain)
    "COMPTE_BILAN_NON_CLASSE_SOLDE_NUL": TypeAction.AUCUNE,
    "BILAN_NON_CONFIGURE":         TypeAction.AUCUNE,
    "RATIO_NON_CALCULABLE":        TypeAction.AUCUNE,
    "RATIOS_NON_CONFIGURES":       TypeAction.AUCUNE,
    "SOLDE_ANORMAL":               TypeAction.VERIFIER_SAISIE,
    # Tableau de financement (lot F1) : données saisies par un humain dans le fichier d'informations
    "INFORMATIONS_INVALIDES":      TypeAction.VERIFIER_SAISIE,
    "TABLEAU_FINANCEMENT_ECART":   TypeAction.VERIFIER_SAISIE,
    "REMBOURSEMENT_NEGATIF":       TypeAction.VERIFIER_SAISIE,
    # Contrôles croisés, outil
    "ECART_CONTROLE_CROISE":       TypeAction.ESCALADER,
    "ERREUR_INTERNE":              TypeAction.ESCALADER,
}

# Contraintes (codes stables) que toute correction du type doit respecter.
CONTRAINTES: dict[TypeAction, tuple[str, ...]] = {
    TypeAction.VENTILER: (
        "PREUVE_OBLIGATOIRE", "CIBLES_AUTORISEES", "SOMME_EGALE_SOLDE_SOURCE",
        "TOTAUX_DEBIT_CREDIT_INCHANGES", "RESULTAT_NET_INCHANGE",
    ),
    TypeAction.RECLASSER: (
        "PREUVE_OBLIGATOIRE", "CIBLES_AUTORISEES", "MEME_CLASSE", "MONTANT_EGAL_SOLDE_SOURCE",
        "TOTAUX_DEBIT_CREDIT_INCHANGES", "RESULTAT_NET_INCHANGE",
    ),
}

DESCRIPTION_CONTRAINTES: dict[str, str] = {
    "PREUVE_OBLIGATOIRE": "Chaque opération cite sa preuve : identifiant de ligne et libellé de la balance. "
                          "Sans indice dans les données, pas d'opération : une question à un humain.",
    "CIBLES_AUTORISEES": "Les comptes cibles commencent par une racine de comptes_cibles_possibles.",
    "SOMME_EGALE_SOLDE_SOURCE": "La somme des montants ventilés est égale au solde du compte source, sans tolérance.",
    "MONTANT_EGAL_SOLDE_SOURCE": "Le montant reclassé est égal au solde du compte source, sans tolérance.",
    "MEME_CLASSE": "Le compte cible est de la même classe que le compte source.",
    "TOTAUX_DEBIT_CREDIT_INCHANGES": "Les totaux de débit et de crédit de la balance sont inchangés, sans tolérance.",
    "RESULTAT_NET_INCHANGE": "Le résultat net (produits − charges calculé sur la balance) est inchangé, sans tolérance.",
}


def type_action(code: str) -> TypeAction:
    if code not in CATALOGUE_ACTIONS:
        raise ValueError(f"Code d'anomalie sans action : {code!r}. Ajoutez-le à CATALOGUE_ACTIONS d'actions.py.")
    return CATALOGUE_ACTIONS[code]


def action_suggeree(anomalie: Anomalie, configuration: Configuration | None) -> dict:
    """Action suggérée, au format JSON stable (toujours les mêmes clés)."""
    t = type_action(anomalie.code)
    cibles: tuple[str, ...] = ()
    if configuration is not None and anomalie.compte:
        if t is TypeAction.VENTILER:
            cibles = configuration.cibles_de_ventilation(anomalie.compte)
        elif t is TypeAction.RECLASSER:
            cibles = configuration.racines_de_reclassement(anomalie.compte)
    autorisee = (
        t in TYPES_CORRIGEABLES_PAR_AGENT
        and anomalie.gravite is Gravite.BLOQUANTE
        and bool(cibles)            # sans cible permise, aucun agent ne peut corriger
    )
    return {
        "type": t.value,
        "comptes_concernes": [anomalie.compte] if anomalie.compte else [],
        "comptes_cibles_possibles": list(cibles),
        "montant": None if anomalie.obtenu is None else montant_en_texte(anomalie.obtenu),
        "ligne": anomalie.ligne,
        "colonne": anomalie.champ if anomalie.champ in ("debit", "credit") else None,
        "contraintes": list(CONTRAINTES.get(t, ())),
        "correction_par_agent_autorisee": autorisee,
    }


def codes_sans_action() -> set[str]:
    """Codes du catalogue d'anomalies absents du catalogue d'actions (doit être vide)."""
    return set(CATALOGUE) - set(CATALOGUE_ACTIONS)
