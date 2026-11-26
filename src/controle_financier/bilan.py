"""Bilan fonctionnel (étape 3) — lot A : classement des comptes de bilan.

Chaque compte des classes de bilan ([bilan] classes, 1 à 5) est rattaché au poste de
la racine la plus longue (config/plan_sig.toml, section [bilan.postes]). Le montant
est exprimé dans le sens du côté du poste :
    côté actif  (emplois stables, actif circulant, trésorerie active) : débit − crédit ;
    côté passif (ressources stables, passif circulant, trésorerie passive) : crédit − débit.
Si ce montant est NÉGATIF et que la racine prévoit « si_solde_inverse », le compte va
dans ce poste de l'autre côté, avec un montant positif. Le choix se fait COMPTE PAR
COMPTE (5121 débiteur → disponibilités, 5122 créditeur → concours bancaires), jamais
sur le total d'une racine. Sans si_solde_inverse, un montant négatif DIMINUE le poste
(déduction voulue : 109, 119, 129, 139, 169).

Un compte de bilan rattaché à aucune racine : COMPTE_BILAN_NON_CLASSE (bloquante), ou
COMPTE_BILAN_NON_CLASSE_SOLDE_NUL (information) si son solde est exactement nul.
Le calcul des masses, du FR, du BFR et de la trésorerie vient au lot B.
"""

from dataclasses import dataclass
from decimal import Decimal

from controle_financier.anomalies import Anomalie, creer_anomalie
from controle_financier.balance import Balance
from controle_financier.configuration import Configuration
from controle_financier.montants import montant_en_texte


@dataclass(frozen=True)
class CompteClasse:
    numero_compte: str
    libelle: str
    ligne: int | None
    solde: Decimal              # débit − crédit, tel que dans la balance
    poste: str                  # poste retenu (après un éventuel solde inverse)
    montant: Decimal            # dans le sens du côté du poste retenu
    inverse: bool               # True si le compte a basculé dans le poste « si_solde_inverse »


@dataclass(frozen=True)
class ResultatClassement:
    execute: bool               # False : balance partielle ou bilan non configuré
    comptes: tuple[CompteClasse, ...]
    anomalies: tuple[Anomalie, ...]


def classer_comptes_bilan(balance: Balance, configuration: Configuration) -> ResultatClassement:
    if balance.partielle or not configuration.bilan_configure:
        return ResultatClassement(False, (), ())
    comptes: list[CompteClasse] = []
    anomalies: list[Anomalie] = []
    for l in balance.lignes:
        if not configuration.est_compte_de_bilan(l.numero_compte):
            continue
        rattachement = configuration.rattachement_bilan(l.numero_compte)
        if rattachement is None:
            if l.solde == 0:
                anomalies.append(creer_anomalie(
                    "COMPTE_BILAN_NON_CLASSE_SOLDE_NUL",
                    f"Le compte de bilan {l.numero_compte} « {l.libelle} » n'est rattaché à aucun poste, "
                    "mais son solde est nul : le bilan fonctionnel n'est pas faussé.",
                    compte=l.numero_compte, obtenu=l.solde, ligne=l.ligne,
                ))
            else:
                anomalies.append(creer_anomalie(
                    "COMPTE_BILAN_NON_CLASSE",
                    f"Le compte de bilan {l.numero_compte} « {l.libelle} » (solde {montant_en_texte(l.solde)}) "
                    "n'est rattaché à aucun poste du bilan fonctionnel. Ajoutez sa racine dans la section "
                    "[bilan.postes] de config/plan_sig.toml, ou corrigez le numéro de compte. Un compte "
                    "d'attente (471 à 475), de liaison (18) ou de virements internes (58) doit être soldé "
                    "après inventaire.",
                    compte=l.numero_compte, obtenu=l.solde, ligne=l.ligne,
                ))
            continue
        poste = configuration.postes_bilan[rattachement.poste]
        montant = l.solde if poste.cote == "actif" else -l.solde
        inverse = montant < 0 and rattachement.si_solde_inverse is not None
        comptes.append(CompteClasse(
            l.numero_compte, l.libelle, l.ligne, l.solde,
            rattachement.si_solde_inverse if inverse else poste.code,
            -montant if inverse else montant,
            inverse,
        ))
    return ResultatClassement(True, tuple(comptes), tuple(anomalies))
