"""Contrôle des soldes anormaux (avertissement SOLDE_ANORMAL).

Limité aux classes listées dans [regles] sens_normal de plan_sig.toml :
classe 6 normalement débitrice, classe 7 normalement créditrice.
Les comptes de bilan (classes 1 à 5) ne sont pas contrôlés pour l'instant.

Un compte est anormal si son solde est non nul ET de sens inverse au sens
normal de sa classe, sauf si sa racine figure dans exceptions_solde_anormal
(603, 609, 619, 629, 6989, 699, 709, 713 : soldes inverses normaux).
Un solde nul n'est jamais anormal.
"""

from controle_financier.anomalies import Anomalie, creer_anomalie
from controle_financier.balance import Balance
from controle_financier.configuration import Configuration
from controle_financier.montants import montant_en_texte


def controler_soldes_anormaux(balance: Balance, configuration: Configuration) -> tuple[Anomalie, ...]:
    anomalies: list[Anomalie] = []
    for l in balance.lignes:
        sens = configuration.sens_normal.get(l.numero_compte[:1])
        if sens is None or l.solde == 0:
            continue
        if l.numero_compte.startswith(configuration.exceptions_solde_anormal):
            continue
        anormal = (sens == "debiteur" and l.solde < 0) or (sens == "crediteur" and l.solde > 0)
        if not anormal:
            continue
        sens_trouve = "créditeur" if l.solde < 0 else "débiteur"
        sens_attendu = "débiteur" if sens == "debiteur" else "créditeur"
        anomalies.append(creer_anomalie(
            "SOLDE_ANORMAL",
            f"Le compte {l.numero_compte} « {l.libelle} » est {sens_trouve} de "
            f"{montant_en_texte(abs(l.solde))} alors qu'un compte de classe {l.numero_compte[0]} "
            f"est normalement {sens_attendu}. Vérifiez une éventuelle inversion débit/crédit, "
            "une erreur d'imputation, ou utilisez le sous-compte prévu (ex. RRR en 609x/709x).",
            compte=l.numero_compte,
            obtenu=l.solde,
            ligne=l.ligne,
        ))
    return tuple(anomalies)
