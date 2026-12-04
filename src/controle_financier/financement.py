"""Tableau de financement (lots F1 et F2) : partie 1 (emplois, ressources, variation du FR) et
partie 2 (variation du fonds de roulement : exploitation, hors exploitation, trésorerie).

Modèle du PCG. Entrées : les deux exercices déjà analysés (balance, SIG, CAF, bilan fonctionnel)
et le fichier d'informations complémentaires (informations.py). Montants exacts en Decimal ;
l'arrondi au centime n'a lieu qu'à l'écriture du JSON.

Formules (plan validé ; « Δ x » = x de N − x de N−1 ; comptes créditeurs pris en positif) :
  EMPLOIS
  distributions        = résultat N−1 − Δ réserves (106) − Δ report à nouveau (11)
                         − Δ résultat en instance d'affectation (12) − incorporations de réserves
  acquisitions         = montants du fichier d'informations (incorporelles, corporelles, financières)
  charges à répartir   = fichier d'informations (0 par défaut)
  réduction des capitaux propres = fichier d'informations (0 par défaut)
  remboursements       = dettes financières stables N−1 + nouveaux emprunts − dettes financières stables N
  RESSOURCES
  CAF                  = CAF de N (méthode soustractive)
  cessions             = fichier d'informations (prix de cession ; cessions ou réductions financières)
  augmentation de capital = Δ (101 + 104 + 108 − 109) − incorporations de réserves
  autres capitaux propres = Δ subventions d'investissement nettes (13) + quote-part virée de N (777)
  augmentation des dettes financières = nouveaux emprunts (fichier d'informations)
  variation du FR      = ressources − emplois (ressource nette si positive, emploi net sinon)

Contrôles (écart = obtenu − attendu, tolérance 0,01 €) :
  variation_fr         variation de la partie 1 = FR(N) − FR(N−1) des bilans fonctionnels ;
  prix_cession_775     prix de cession incorporelles + corporelles ≤ solde du 775 de N ;
  acquisitions_<nature>  acquisitions − valeur brute cédée = variation brute du poste ;
                       « non_verifiable » si la valeur brute cédée n'est pas fournie ;
  dividendes           montant du fichier = distributions déduites des balances (s'il est fourni) ;
  remboursements       remboursement négatif signalé (nouveaux emprunts probablement sous-estimés).
  partie_2             A + B + C = −(FR(N) − FR(N−1)) des bilans fonctionnels (contrôle de calcul).

Partie 2 (lot F2), à partir des bilans fonctionnels N et N−1 (valeurs brutes, effets escomptés
non échus compris) : chaque poste du circulant et de la trésorerie porte une ligne du modèle du
PCG (clé ligne_tableau_financement). Variation d'une ligne = somme des variations (N − N−1) de
ses postes. À l'actif, une hausse est un besoin et une baisse un dégagement ; au passif, une
hausse est un dégagement et une baisse un besoin. Solde de chaque groupe = dégagements − besoins
(A exploitation, B hors exploitation, C trésorerie) ; A + B + C = − variation du FR.

Un contrôle en écart produit TABLEAU_FINANCEMENT_ECART ; un remboursement négatif,
REMBOURSEMENT_NEGATIF (avertissements : le calcul est fait, la donnée saisie est à vérifier).

Fonction pure : aucune lecture de fichier, aucune date.
"""

from dataclasses import dataclass
from decimal import Decimal

from controle_financier.anomalies import Anomalie, creer_anomalie
from controle_financier.comparaison import Exercice
from controle_financier.configuration import LIGNES_PARTIE_2, MASSES_BILAN, MASSES_PARTIE_2, NATURES_IMMOBILISATIONS, Configuration
from controle_financier.informations import InformationsComplementaires
from controle_financier.montants import ecart, ecart_acceptable, montant_en_texte
from controle_financier.ratios import somme_comptes

ZERO = Decimal("0")
METHODE_CAF = "soustractive"
LIBELLES_NATURES = {"incorporelles": "incorporelles", "corporelles": "corporelles", "financieres": "financières"}


@dataclass(frozen=True)
class Detail:
    libelle: str
    montant: Decimal


@dataclass(frozen=True)
class LigneFinancement:
    code: str
    libelle: str
    montant: Decimal
    source: str                      # "balances", "informations" ou "balances_et_informations"
    formule: str
    detail: tuple[Detail, ...]


@dataclass(frozen=True)
class ControleFinancement:
    code: str
    libelle: str
    statut: str                      # conforme, ecart, non_verifiable, non_fourni, negatif
    attendu: Decimal | None
    obtenu: Decimal | None
    ecart: Decimal | None
    motif: str | None


@dataclass(frozen=True)
class Partie1:
    emplois: tuple[LigneFinancement, ...]
    ressources: tuple[LigneFinancement, ...]
    total_emplois: Decimal
    total_ressources: Decimal
    variation_fr: Decimal            # ressources − emplois
    sens: str                        # "ressource_nette" ou "emploi_net"


GROUPES_PARTIE_2 = {
    "exploitation": "Variations « exploitation »",
    "hors_exploitation": "Variations « hors exploitation »",
    "tresorerie": "Variations « trésorerie »",
}


@dataclass(frozen=True)
class PosteVariation:
    code: str
    libelle: str
    n_1: Decimal
    n: Decimal
    variation: Decimal               # N − N−1, dans le sens du côté du poste


@dataclass(frozen=True)
class LignePartie2:
    code: str
    libelle: str
    besoin: Decimal                  # 0 si dégagement
    degagement: Decimal              # 0 si besoin
    postes: tuple[PosteVariation, ...]


@dataclass(frozen=True)
class GroupePartie2:
    code: str
    libelle: str
    lignes: tuple[LignePartie2, ...]
    total_besoins: Decimal
    total_degagements: Decimal
    solde: Decimal                   # dégagements − besoins


@dataclass(frozen=True)
class Partie2:
    groupes: tuple[GroupePartie2, ...]
    total: Decimal                   # A + B + C


MESSAGE_NON_CONFORME = ("Le tableau ne boucle pas : une information complémentaire manque ou est fausse "
                        "(cession, acquisition, emprunt).")


@dataclass(frozen=True)
class TableauFinancement:
    calcule: bool
    raison: str | None               # None si calculé ; sinon le motif
    partie_1: Partie1 | None
    controles: tuple[ControleFinancement, ...]
    anomalies: tuple[Anomalie, ...]
    # Statut : « conforme » si la variation du FR de la partie 1 = FR(N) − FR(N−1) des bilans,
    # « non_conforme » sinon (avec l'écart et MESSAGE_NON_CONFORME) ; None si non calculé.
    statut: str | None = None
    ecart_variation_fr: Decimal | None = None
    message: str | None = None
    partie_2: Partie2 | None = None


def non_calcule(raison: str) -> TableauFinancement:
    return TableauFinancement(False, raison, None, (), ())


def _credit(exercice: Exercice, racines: tuple[str, ...]) -> Decimal:
    """Somme des soldes créditeurs (crédit − débit) des comptes des racines."""
    return -somme_comptes(exercice.balance, racines)


def _poste(exercice: Exercice, code: str) -> Decimal:
    for masse in exercice.bilan.masses.values():
        for poste in masse.postes:
            if poste.code == code:
                return poste.montant
    return ZERO


def _racines(racines: tuple[str, ...]) -> str:
    return ", ".join(racines)


def calculer_partie_2(configuration: Configuration, n: Exercice, precedent: Exercice) -> Partie2:
    """Partie 2 à partir des deux bilans fonctionnels (fonction pure)."""
    precedents = {p.code: p.montant for m in precedent.bilan.masses.values() for p in m.postes}
    postes_par_ligne: dict[str, list[PosteVariation]] = {code: [] for code in LIGNES_PARTIE_2}
    for masse in n.bilan.masses.values():
        if masse.code not in MASSES_PARTIE_2:
            continue
        for poste in masse.postes:
            ligne = configuration.postes_bilan[poste.code].ligne_tableau_financement
            avant = precedents.get(poste.code, ZERO)
            postes_par_ligne[ligne].append(
                PosteVariation(poste.code, poste.libelle, avant, poste.montant, poste.montant - avant))

    groupes: list[GroupePartie2] = []
    for groupe, libelle_groupe in GROUPES_PARTIE_2.items():
        lignes: list[LignePartie2] = []
        for code, (groupe_ligne, masse, libelle) in LIGNES_PARTIE_2.items():
            if groupe_ligne != groupe:
                continue
            variation = sum((x.variation for x in postes_par_ligne[code]), ZERO)
            if MASSES_BILAN[masse] == "actif":          # hausse d'un actif : besoin
                besoin, degagement = (variation, ZERO) if variation >= ZERO else (ZERO, -variation)
            else:                                       # hausse d'un passif : dégagement
                besoin, degagement = (ZERO, variation) if variation >= ZERO else (-variation, ZERO)
            lignes.append(LignePartie2(code, libelle, besoin, degagement, tuple(postes_par_ligne[code])))
        besoins = sum((x.besoin for x in lignes), ZERO)
        degagements = sum((x.degagement for x in lignes), ZERO)
        groupes.append(GroupePartie2(groupe, libelle_groupe, tuple(lignes), besoins, degagements, degagements - besoins))
    return Partie2(tuple(groupes), sum((g.solde for g in groupes), ZERO))


def calculer_tableau_financement(
    configuration: Configuration, n: Exercice, precedent: Exercice, informations: InformationsComplementaires,
) -> TableauFinancement:
    """Parties 1 et 2 du tableau de financement et leurs contrôles. Les exercices doivent être calculés."""
    p = configuration.tableau_financement
    r = p.racines
    info = informations
    immo = info.immobilisations

    # ------------------------------------------------------------- distributions
    rn_precedent = precedent.sig.sig[configuration.sig_resultat_net].montant
    reserves = (_credit(n, r["reserves"]), _credit(precedent, r["reserves"]))
    report = (_credit(n, r["report_a_nouveau"]), _credit(precedent, r["report_a_nouveau"]))
    instance = (_credit(n, r["resultat_en_instance"]), _credit(precedent, r["resultat_en_instance"]))
    distributions = (rn_precedent - (reserves[0] - reserves[1]) - (report[0] - report[1])
                     - (instance[0] - instance[1]) - info.incorporations_reserves_au_capital)

    # ------------------------------------------------------------- remboursements
    df_n = sum((_poste(n, c) for c in configuration.postes_dettes_financieres), ZERO)
    df_p = sum((_poste(precedent, c) for c in configuration.postes_dettes_financieres), ZERO)
    remboursements = df_p + info.nouveaux_emprunts - df_n

    # ------------------------------------------------------------- capitaux propres
    capital = (_credit(n, r["capital"]), _credit(precedent, r["capital"]))
    augmentation_capital = capital[0] - capital[1] - info.incorporations_reserves_au_capital
    subventions = (_credit(n, r["subventions_investissement"]), _credit(precedent, r["subventions_investissement"]))
    quote_part = _credit(n, r["quote_part_subventions"])
    autres_capitaux_propres = subventions[0] - subventions[1] + quote_part

    caf = n.caf.caf[METHODE_CAF].montant
    noms_df = ", ".join(configuration.postes_dettes_financieres)

    emplois = (
        LigneFinancement(
            "distributions", "Distributions mises en paiement", distributions, "balances_et_informations",
            f"résultat N−1 − Δ réserves ({_racines(r['reserves'])}) − Δ report à nouveau ({_racines(r['report_a_nouveau'])}) "
            f"− Δ résultat en instance d'affectation ({_racines(r['resultat_en_instance'])}) − incorporations de réserves au capital",
            (Detail("Résultat de l'exercice N−1 (SIG de la balance N−1)", rn_precedent),
             Detail("Réserves N", reserves[0]), Detail("Réserves N−1", reserves[1]),
             Detail("Report à nouveau N", report[0]), Detail("Report à nouveau N−1", report[1]),
             Detail("Résultat en instance d'affectation N", instance[0]),
             Detail("Résultat en instance d'affectation N−1", instance[1]),
             Detail("Incorporations de réserves au capital (informations)", info.incorporations_reserves_au_capital)),
        ),
        *(LigneFinancement(
            f"acquisitions_{nature}", f"Acquisitions d'immobilisations {LIBELLES_NATURES[nature]}",
            immo[nature].acquisitions, "informations", "montant du fichier d'informations complémentaires",
            (Detail(f"Acquisitions d'immobilisations {LIBELLES_NATURES[nature]} (informations)", immo[nature].acquisitions),),
        ) for nature in NATURES_IMMOBILISATIONS),
        LigneFinancement(
            "charges_a_repartir", "Charges à répartir sur plusieurs exercices", info.charges_a_repartir, "informations",
            "montant du fichier d'informations complémentaires (0 par défaut)",
            (Detail("Charges à répartir (informations)", info.charges_a_repartir),),
        ),
        LigneFinancement(
            "reduction_capitaux_propres", "Réduction des capitaux propres", info.reduction_capitaux_propres, "informations",
            "montant du fichier d'informations complémentaires (0 par défaut)",
            (Detail("Réduction des capitaux propres (informations)", info.reduction_capitaux_propres),),
        ),
        LigneFinancement(
            "remboursements_dettes_financieres", "Remboursements de dettes financières", remboursements,
            "balances_et_informations",
            f"dettes financières stables N−1 + nouveaux emprunts − dettes financières stables N (postes : {noms_df})",
            (Detail("Dettes financières stables N−1", df_p),
             Detail("Nouveaux emprunts (informations)", info.nouveaux_emprunts),
             Detail("Dettes financières stables N", df_n)),
        ),
    )
    ressources = (
        LigneFinancement(
            "caf", "Capacité d'autofinancement", caf, "balances", f"CAF de l'exercice N (méthode {METHODE_CAF})",
            (Detail(f"CAF N, méthode {METHODE_CAF}", caf),),
        ),
        *(LigneFinancement(
            f"cessions_{nature}",
            ("Cessions ou réductions d'immobilisations financières" if nature == "financieres"
             else f"Cessions d'immobilisations {LIBELLES_NATURES[nature]}"),
            immo[nature].cessions, "informations",
            ("montant du fichier d'informations complémentaires" if nature == "financieres"
             else "prix de cession, fichier d'informations complémentaires"),
            (Detail(f"Cessions {LIBELLES_NATURES[nature]} (informations)", immo[nature].cessions),),
        ) for nature in NATURES_IMMOBILISATIONS),
        LigneFinancement(
            "augmentation_capital", "Augmentation de capital ou apports", augmentation_capital,
            "balances_et_informations",
            f"Δ capital, primes et apports nets du capital souscrit non appelé ({_racines(r['capital'])}) "
            "− incorporations de réserves au capital",
            (Detail("Capital et primes nets N", capital[0]), Detail("Capital et primes nets N−1", capital[1]),
             Detail("Incorporations de réserves au capital (informations)", info.incorporations_reserves_au_capital)),
        ),
        LigneFinancement(
            "augmentation_autres_capitaux_propres", "Augmentation des autres capitaux propres", autres_capitaux_propres,
            "balances",
            f"Δ subventions d'investissement nettes ({_racines(r['subventions_investissement'])}) "
            f"+ quote-part virée au résultat de N ({_racines(r['quote_part_subventions'])})",
            (Detail("Subventions d'investissement nettes N", subventions[0]),
             Detail("Subventions d'investissement nettes N−1", subventions[1]),
             Detail("Quote-part virée au résultat de N", quote_part)),
        ),
        LigneFinancement(
            "augmentation_dettes_financieres", "Augmentation des dettes financières", info.nouveaux_emprunts,
            "informations", "nouveaux emprunts, fichier d'informations complémentaires",
            (Detail("Nouveaux emprunts (informations)", info.nouveaux_emprunts),),
        ),
    )
    total_emplois = sum((x.montant for x in emplois), ZERO)
    total_ressources = sum((x.montant for x in ressources), ZERO)
    variation = total_ressources - total_emplois
    partie = Partie1(emplois, ressources, total_emplois, total_ressources, variation,
                     "ressource_nette" if variation >= ZERO else "emploi_net")

    partie_2 = calculer_partie_2(configuration, n, precedent)
    controles, anomalies = _controles(configuration, n, precedent, info, partie, distributions, remboursements,
                                      partie_2)
    boucle = next(c for c in controles if c.code == "variation_fr")
    conforme = boucle.statut == "conforme"
    return TableauFinancement(True, None, partie, controles, anomalies,
                              "conforme" if conforme else "non_conforme", boucle.ecart,
                              None if conforme else MESSAGE_NON_CONFORME, partie_2)


def _comparer(code: str, libelle: str, attendu: Decimal, obtenu: Decimal) -> ControleFinancement:
    conforme = ecart_acceptable(attendu, obtenu)
    return ControleFinancement(code, libelle, "conforme" if conforme else "ecart", attendu, obtenu,
                               ecart(attendu, obtenu), None)


def _controles(configuration, n, precedent, info, partie, distributions, remboursements, partie_2):
    p = configuration.tableau_financement
    controles: list[ControleFinancement] = []

    controles.append(_comparer(
        "variation_fr", "Variation du FR de la partie 1 = FR(N) − FR(N−1) des bilans fonctionnels",
        n.bilan.fr - precedent.bilan.fr, partie.variation_fr))

    produits = _credit(n, p.racines["produits_cession"])
    prix = info.immobilisations["incorporelles"].cessions + info.immobilisations["corporelles"].cessions
    conforme = prix <= produits + Decimal("0.01")
    controles.append(ControleFinancement(
        "prix_cession_775",
        f"Prix de cession des immobilisations incorporelles et corporelles ≤ produits de cession "
        f"({_racines(p.racines['produits_cession'])}) de N",
        "conforme" if conforme else "ecart", produits, prix, ecart(produits, prix), None))

    for nature in NATURES_IMMOBILISATIONS:
        poste = p.postes_immobilisations[nature]
        variation_brute = _poste(n, poste) - _poste(precedent, poste)
        donnees = info.immobilisations[nature]
        libelle = (f"Acquisitions − valeur brute cédée = variation brute des immobilisations "
                   f"{LIBELLES_NATURES[nature]} (poste {poste})")
        if donnees.valeur_brute_cedee is None:
            controles.append(ControleFinancement(
                f"acquisitions_{nature}", libelle, "non_verifiable", variation_brute, None, None,
                "valeur brute des immobilisations cédées non fournie dans le fichier d'informations"))
        else:
            controles.append(_comparer(f"acquisitions_{nature}", libelle, variation_brute,
                                       donnees.acquisitions - donnees.valeur_brute_cedee))

    if info.dividendes_mis_en_paiement is None:
        controles.append(ControleFinancement(
            "dividendes", "Dividendes du fichier d'informations = distributions déduites des balances",
            "non_fourni", None, distributions, None, "dividendes non fournis dans le fichier d'informations"))
    else:
        controles.append(_comparer(
            "dividendes", "Dividendes du fichier d'informations = distributions déduites des balances",
            info.dividendes_mis_en_paiement, distributions))

    controles.append(ControleFinancement(
        "remboursements", "Remboursements de dettes financières positifs ou nuls",
        "conforme" if remboursements >= ZERO else "negatif", None, remboursements, None, None))

    controles.append(_comparer(
        "partie_2", "Partie 2 : A + B + C = −(FR(N) − FR(N−1)) des bilans fonctionnels",
        -(n.bilan.fr - precedent.bilan.fr), partie_2.total))

    anomalies: list[Anomalie] = []
    for c in controles:
        if c.statut == "ecart":
            anomalies.append(creer_anomalie(
                "TABLEAU_FINANCEMENT_ECART",
                f"Tableau de financement, contrôle « {c.code} » : {c.libelle}. Attendu {montant_en_texte(c.attendu)}, "
                f"obtenu {montant_en_texte(c.obtenu)}. Vérifier le fichier d'informations complémentaires.",
                attendu=c.attendu, obtenu=c.obtenu, champ=c.code))
        elif c.statut == "negatif":
            anomalies.append(creer_anomalie(
                "REMBOURSEMENT_NEGATIF",
                f"Remboursements de dettes financières négatifs ({montant_en_texte(c.obtenu)}) : les nouveaux "
                "emprunts du fichier d'informations semblent sous-estimés.",
                obtenu=c.obtenu, champ="remboursements"))
    return tuple(controles), tuple(anomalies)
