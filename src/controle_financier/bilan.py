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

Lot B : calcul du bilan fonctionnel (calculer_bilan_fonctionnel).
    masse = somme des montants de ses postes ; le résultat de l'exercice (SIG désigné
            par [bilan] resultat) s'ajoute aux ressources stables : il n'est pas encore
            dans le compte 12 d'une balance avant clôture.
    FR    = ressources stables − emplois stables
    BFRE  = actif circulant d'exploitation − passif circulant d'exploitation
    BFRHE = actif circulant hors exploitation − passif circulant hors exploitation
    BFR   = BFRE + BFRHE
    trésorerie nette (1) = FR − BFR
    trésorerie nette (2) = trésorerie active − trésorerie passive
Les deux trésoreries sont comparées par le contrôle croisé « tresorerie_nette »
(controles.py). Rien n'est calculé (calcule = False, tous les montants à None) si :
    - la configuration n'a pas de section [bilan] (anomalie BILAN_NON_CONFIGURE, information) ;
    - la balance est partielle ;
    - une anomalie bloquante existe (déjà connue, ou levée par le classement) ;
    - le résultat des SIG n'est pas calculé.
"""

from dataclasses import dataclass, replace
from decimal import Decimal

from controle_financier.anomalies import Anomalie, Gravite, creer_anomalie
from controle_financier.balance import Balance
from controle_financier.configuration import MASSES_BILAN, Configuration
from controle_financier.montants import montant_en_texte
from controle_financier.sig import ResultatSIG

ZERO = Decimal("0")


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


# ===========================================================================
# Lot B : masses, FR, BFR, trésorerie nette
# ===========================================================================

LIBELLES_MASSES = {
    "emplois_stables": "Emplois stables",
    "ressources_stables": "Ressources stables",
    "actif_circulant_exploitation": "Actif circulant d'exploitation",
    "passif_circulant_exploitation": "Passif circulant d'exploitation",
    "actif_circulant_hors_exploitation": "Actif circulant hors exploitation",
    "passif_circulant_hors_exploitation": "Passif circulant hors exploitation",
    "tresorerie_active": "Trésorerie active",
    "tresorerie_passive": "Trésorerie passive",
}
assert set(LIBELLES_MASSES) == set(MASSES_BILAN)


@dataclass(frozen=True)
class PosteCalcule:
    code: str
    libelle: str
    montant: Decimal                    # somme des montants de ses comptes
    comptes: tuple[CompteClasse, ...]   # dans l'ordre de la balance


@dataclass(frozen=True)
class MasseCalculee:
    code: str
    libelle: str
    cote: str                           # "actif" ou "passif"
    montant: Decimal                    # somme des postes (+ résultat pour les ressources stables)
    postes: tuple[PosteCalcule, ...]    # dans l'ordre de la configuration
    resultat_exercice: Decimal | None   # seulement pour les ressources stables


@dataclass(frozen=True)
class BilanFonctionnel:
    calcule: bool
    raison: str | None                  # None si calculé ; sinon bilan_non_configure, balance_partielle,
                                        # anomalie_bloquante ou resultat_non_calcule
    resultat_exercice: Decimal | None
    masses: dict[str, MasseCalculee] | None
    fr: Decimal | None
    bfre: Decimal | None
    bfrhe: Decimal | None
    bfr: Decimal | None
    tresorerie_nette_fr_bfr: Decimal | None        # FR − BFR                                → « obtenu »
    tresorerie_nette_tresorerie: Decimal | None    # trésorerie active − trésorerie passive  → « attendu »
    anomalies: tuple[Anomalie, ...]


def _non_calcule(raison: str, anomalies=()) -> BilanFonctionnel:
    return BilanFonctionnel(False, raison, None, None, None, None, None, None, None, None, tuple(anomalies))


def assembler_bilan(
    comptes: tuple[CompteClasse, ...], configuration: Configuration, resultat_exercice: Decimal
) -> BilanFonctionnel:
    """Fonction pure : des comptes classés (lot A) et du résultat de l'exercice au bilan fonctionnel."""
    masses: dict[str, MasseCalculee] = {}
    for masse, cote in MASSES_BILAN.items():
        postes = []
        for poste in configuration.postes_bilan.values():
            if poste.masse != masse:
                continue
            siens = tuple(c for c in comptes if c.poste == poste.code)
            postes.append(PosteCalcule(poste.code, poste.libelle, sum((c.montant for c in siens), ZERO), siens))
        resultat = resultat_exercice if masse == "ressources_stables" else None
        montant = sum((p.montant for p in postes), ZERO) + (resultat or ZERO)
        masses[masse] = MasseCalculee(masse, LIBELLES_MASSES[masse], cote, montant, tuple(postes), resultat)

    m = {code: masse.montant for code, masse in masses.items()}
    fr = m["ressources_stables"] - m["emplois_stables"]
    bfre = m["actif_circulant_exploitation"] - m["passif_circulant_exploitation"]
    bfrhe = m["actif_circulant_hors_exploitation"] - m["passif_circulant_hors_exploitation"]
    bfr = bfre + bfrhe
    return BilanFonctionnel(
        True, None, resultat_exercice, masses, fr, bfre, bfrhe, bfr,
        fr - bfr, m["tresorerie_active"] - m["tresorerie_passive"], (),
    )


NUMERO_EFFETS_ESCOMPTES = "EENE"
LIBELLE_EFFETS_ESCOMPTES = "Effets escomptés non échus (information complémentaire)"


def comptes_effets_escomptes(configuration: Configuration, montant: Decimal) -> tuple[CompteClasse, ...]:
    """Retraitement des effets escomptés non échus (lot F2), donnés par le fichier d'informations :
    le montant s'ajoute aux créances clients (actif d'exploitation) ET aux concours bancaires
    (trésorerie passive). Le BFRE et la trésorerie passive augmentent d'autant ; le FR ne change pas.
    Deux lignes marquées « information complémentaire » (numéro EENE, sans ligne de fichier) ;
    rien si le montant est nul ou si la section [tableau_financement] est absente."""
    p = configuration.tableau_financement
    if p is None or montant == ZERO:
        return ()
    return (
        CompteClasse(NUMERO_EFFETS_ESCOMPTES, LIBELLE_EFFETS_ESCOMPTES, None, montant,
                     p.poste_effets_escomptes_actif, montant, False),
        CompteClasse(NUMERO_EFFETS_ESCOMPTES, LIBELLE_EFFETS_ESCOMPTES, None, -montant,
                     p.poste_effets_escomptes_passif, montant, False),
    )


def calculer_bilan_fonctionnel(
    balance: Balance,
    configuration: Configuration,
    resultat_sig: ResultatSIG,
    anomalies_precedentes: tuple[Anomalie, ...] = (),
    complements: tuple[CompteClasse, ...] = (),
) -> BilanFonctionnel:
    """Classe les comptes (lot A) puis calcule le bilan. Voir la docstring du module.

    Les anomalies renvoyées sont celles du classement (et BILAN_NON_CONFIGURE),
    pas celles de `anomalies_precedentes`. « complements » : comptes ajoutés hors balance
    (effets escomptés non échus, comptes_effets_escomptes), placés après ceux de la balance.
    """
    if not configuration.bilan_configure:
        return _non_calcule("bilan_non_configure", [creer_anomalie(
            "BILAN_NON_CONFIGURE",
            "La configuration n'a pas de section [bilan] : le bilan fonctionnel, le FR, le BFR et la "
            "trésorerie nette ne sont pas calculés. Ajoutez la section [bilan] (voir config/plan_sig.toml).",
        )])
    classement = classer_comptes_bilan(balance, configuration)
    if not classement.execute:
        return _non_calcule("balance_partielle")
    tout = tuple(anomalies_precedentes) + classement.anomalies
    if any(a.gravite is Gravite.BLOQUANTE for a in tout):
        return _non_calcule("anomalie_bloquante", classement.anomalies)
    if not resultat_sig.calcule:
        return _non_calcule("resultat_non_calcule", classement.anomalies)
    resultat = resultat_sig.sig[configuration.bilan_resultat].montant
    bilan = assembler_bilan(classement.comptes + tuple(complements), configuration, resultat)
    return replace(bilan, anomalies=classement.anomalies)
