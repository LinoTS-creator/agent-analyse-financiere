"""Calcul des soldes intermédiaires de gestion (SIG).

Étapes :
1. Chaque compte de gestion (classes 6 et 7) est rattaché à une rubrique par
   la racine la plus longue (plan_sig.toml). Compte sans racine →
   COMPTE_NON_CLASSE (bloquant) si son solde est non nul, COMPTE_NON_CLASSE_SOLDE_NUL
   (information) si son solde vaut exactement 0 ; compte de la rubrique
   « a_ventiler » → COMPTE_A_VENTILER.
   Dans les deux cas, le compte n'entre dans aucun montant.
2. Montant d'une rubrique : somme des soldes (débit − crédit) de ses comptes
   pour une charge, somme des (crédit − débit) pour un produit.
3. Les SIG sont calculés dans l'ordre du fichier : chaque composante est une
   rubrique ou un SIG déjà calculé, multipliée par +1 ou −1.

Traçabilité : chaque rubrique et chaque SIG garde la liste des comptes qui le
composent, avec leur solde et leur contribution signée. La somme des
contributions est toujours égale au montant.

Sécurité : sur une balance partielle (lignes exclues à la lecture), rien n'est
calculé (calcule = False, sig = None) : on ne calcule jamais de SIG sur une
balance incomplète.
"""

from dataclasses import dataclass
from decimal import Decimal

from controle_financier.anomalies import Anomalie, creer_anomalie
from controle_financier.balance import Balance
from controle_financier.configuration import Configuration, Formule
from controle_financier.montants import montant_en_texte

ZERO = Decimal("0")


@dataclass(frozen=True)
class DetailCompte:
    numero_compte: str
    libelle: str
    solde: Decimal          # débit − crédit, tel que dans la balance
    contribution: Decimal   # ce que le compte apporte au montant (signe compris)
    ligne: int


@dataclass(frozen=True)
class MontantRubrique:
    code: str
    libelle: str
    nature: str
    montant: Decimal
    comptes: tuple[DetailCompte, ...]


@dataclass(frozen=True)
class ComposanteCalculee:
    element: str
    signe: int
    montant: Decimal        # montant de l'élément AVANT application du signe


@dataclass(frozen=True)
class MontantSIG:
    code: str
    libelle: str
    type: str
    montant: Decimal
    composantes: tuple[ComposanteCalculee, ...]
    comptes: tuple[DetailCompte, ...]


@dataclass(frozen=True)
class ResultatSIG:
    calcule: bool
    rubriques: dict[str, MontantRubrique] | None
    sig: dict[str, MontantSIG] | None      # dans l'ordre de la configuration
    anomalies: tuple[Anomalie, ...]


def evaluer_formule(
    formule: Formule,
    rubriques: dict[str, MontantRubrique],
    deja_calcules: dict[str, MontantSIG],
) -> MontantSIG:
    """Calcule une formule (SIG ou CAF) à partir des rubriques et des SIG déjà calculés."""
    total = ZERO
    composantes: list[ComposanteCalculee] = []
    comptes: list[DetailCompte] = []
    for c in formule.composantes:
        source = rubriques[c.element] if c.element in rubriques else deja_calcules[c.element]
        total += c.signe * source.montant
        composantes.append(ComposanteCalculee(c.element, c.signe, source.montant))
        comptes.extend(
            DetailCompte(d.numero_compte, d.libelle, d.solde, c.signe * d.contribution, d.ligne)
            for d in source.comptes
        )
    return MontantSIG(formule.code, formule.libelle, formule.type, total, tuple(composantes), tuple(comptes))


def calculer_sig(balance: Balance, configuration: Configuration) -> ResultatSIG:
    if balance.partielle:
        return ResultatSIG(False, None, None, ())

    anomalies: list[Anomalie] = []
    comptes_par_rubrique: dict[str, list[DetailCompte]] = {code: [] for code in configuration.rubriques}

    for l in balance.lignes:
        if not configuration.est_compte_de_gestion(l.numero_compte):
            continue  # comptes de bilan (classes 1 à 5) : hors SIG
        code = configuration.rubrique_du_compte(l.numero_compte)
        if code is None and l.solde == 0:
            anomalies.append(creer_anomalie(
                "COMPTE_NON_CLASSE_SOLDE_NUL",
                f"Le compte {l.numero_compte} « {l.libelle} » n'est rattaché à aucune rubrique, "
                "mais son solde est nul : aucun SIG n'est faussé. Ajoutez sa racine dans "
                "config/plan_sig.toml s'il peut être mouvementé un autre exercice.",
                compte=l.numero_compte,
                obtenu=l.solde,
                ligne=l.ligne,
            ))
            continue
        if code is None:
            anomalies.append(creer_anomalie(
                "COMPTE_NON_CLASSE",
                f"Le compte {l.numero_compte} « {l.libelle} » (solde {montant_en_texte(l.solde)}) "
                "n'est rattaché à aucune rubrique. Ajoutez sa racine dans config/plan_sig.toml, "
                "ou corrigez le numéro de compte dans la balance.",
                compte=l.numero_compte,
                obtenu=l.solde,
                ligne=l.ligne,
            ))
            continue
        rubrique = configuration.rubriques[code]
        if rubrique.nature == "a_ventiler":
            anomalies.append(creer_anomalie(
                "COMPTE_A_VENTILER",
                f"Le compte {l.numero_compte} « {l.libelle} » (solde {montant_en_texte(l.solde)}) "
                "est un compte global qui ne permet pas de savoir à quel SIG il appartient. "
                "Ventilez-le sur les sous-comptes prévus (voir le commentaire de la racine "
                "dans config/plan_sig.toml).",
                compte=l.numero_compte,
                obtenu=l.solde,
                ligne=l.ligne,
            ))
            continue
        contribution = l.solde if rubrique.nature == "charge" else -l.solde
        comptes_par_rubrique[code].append(
            DetailCompte(l.numero_compte, l.libelle, l.solde, contribution, l.ligne)
        )

    rubriques = {
        code: MontantRubrique(
            code, r.libelle, r.nature,
            sum((d.contribution for d in comptes_par_rubrique[code]), ZERO),
            tuple(comptes_par_rubrique[code]),
        )
        for code, r in configuration.rubriques.items()
        if r.nature != "a_ventiler"
    }

    sig: dict[str, MontantSIG] = {}
    for formule in configuration.sig:
        sig[formule.code] = evaluer_formule(formule, rubriques, sig)

    return ResultatSIG(True, rubriques, sig, tuple(anomalies))
