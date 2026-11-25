"""Contrôle de l'état de clôture de la balance (à appeler avant calculer_sig).

Deux questions, avec « soldé » = solde EXACTEMENT égal à 0 (sans tolérance) :
- A. Un compte de gestion (classes 6 et 7) est-il mouvementé (solde ≠ 0) ?
- B. Un compte 12x (120, 129) a-t-il un solde ≠ 0 ?

| A (gestion mouvementée) | B (12x avec solde) | Résultat                               |
|-------------------------|--------------------|----------------------------------------|
| oui                     | oui                | SOLDE_COMPTE_12 (avertissement)        |
| oui                     | non                | rien : cas normal                      |
| non                     | oui                | BALANCE_DEJA_CLOTUREE (bloquante)      |
| non                     | non                | AUCUN_FLUX_GESTION (bloquante)         |

Les quatre cas s'excluent par construction : un fichier ne peut jamais
recevoir deux de ces trois codes à la fois.
"""

from controle_financier.anomalies import Anomalie, creer_anomalie
from controle_financier.balance import Balance
from controle_financier.configuration import Configuration
from controle_financier.montants import montant_en_texte


def controler_cloture(balance: Balance, configuration: Configuration) -> tuple[Anomalie, ...]:
    """Renvoie 0 ou plusieurs anomalies, toujours d'un seul des trois codes de clôture."""
    gestion_mouvementee = any(
        configuration.est_compte_de_gestion(l.numero_compte) and l.solde != 0
        for l in balance.lignes
    )
    comptes_12 = [
        l for l in balance.lignes
        if configuration.est_compte_12(l.numero_compte) and l.solde != 0
    ]
    classes = " et ".join(configuration.classes_gestion)

    if gestion_mouvementee and comptes_12:
        return tuple(
            creer_anomalie(
                "SOLDE_COMPTE_12",
                f"Le compte {l.numero_compte} a un solde de {montant_en_texte(l.solde)} : le résultat N−1 "
                "n'est sans doute pas encore affecté. Vérifiez l'affectation du résultat "
                "(réserves, report à nouveau, dividendes).",
                compte=l.numero_compte,
                obtenu=l.solde,
                ligne=l.ligne,
            )
            for l in comptes_12
        )

    if not gestion_mouvementee and comptes_12:
        liste = ", ".join(l.numero_compte for l in comptes_12)
        return (creer_anomalie(
            "BALANCE_DEJA_CLOTUREE",
            f"Les comptes de classes {classes} sont tous soldés alors que {liste} a un solde : "
            "la balance a été prise après les écritures de clôture. Fournissez la balance "
            "après inventaire, AVANT clôture.",
            compte=comptes_12[0].numero_compte if len(comptes_12) == 1 else None,
            obtenu=comptes_12[0].solde if len(comptes_12) == 1 else None,
            ligne=comptes_12[0].ligne if len(comptes_12) == 1 else None,
        ),)

    if not gestion_mouvementee:
        return (creer_anomalie(
            "AUCUN_FLUX_GESTION",
            f"Aucun compte de gestion mouvementé (classes {classes} soldées ou absentes) et "
            "aucun compte 12x avec un solde : balance d'ouverture, balance après affectation "
            "ou mauvais fichier. Fournissez la balance après inventaire de l'exercice.",
        ),)

    return ()
