"""Ratios (étape 3, lot C).

Les formules sont ici, en Python ; les listes de comptes, les paramètres (taux de TVA,
nombre de jours) et la correspondance des éléments ([ratios.elements] : rubriques, SIG,
méthode de CAF) sont dans la section [ratios] de config/plan_sig.toml. Aucun code de
rubrique ou de SIG n'est écrit ici.

    CA  = ventes de marchandises + production vendue
    CP  = poste [bilan] poste_capitaux_propres + résultat des SIG ([bilan] resultat)
    DF  = postes [bilan] postes_dettes_financieres (emprunts seuls)
    CAF = méthode désignée par [ratios.elements] caf (dans plan_sig.toml : la CAF calculée depuis l'EBE)

    taux_marge_commerciale      marge commerciale ÷ ventes de marchandises × 100   (%)  « taux de marque »
    taux_ebe                    EBE ÷ CA × 100                                       (%)
    part_personnel_va           charges de personnel ÷ VA × 100                      (%)
    part_ebe_va                 EBE ÷ VA × 100                                       (%)
    rentabilite_nette           résultat net ÷ CA × 100                              (%)
    caf_sur_ca                  CAF ÷ CA × 100                                       (%)
    autonomie_financiere        CP ÷ (CP + DF) × 100                                 (%)  ≥ 50 % ⇔ DF ≤ CP
    capacite_remboursement      DF ÷ CAF                                             (années)
    delai_clients               clients ÷ (CA × (1 + TVA)) × jours                   (jours)
    delai_fournisseurs          fournisseurs ÷ (achats HT × (1 + TVA)) × jours       (jours)
        clients = comptes clients DÉBITEURS seulement, fournisseurs = comptes fournisseurs
        CRÉDITEURS seulement, pris compte par compte dans le classement du bilan (un 401
        débiteur est une avance versée, pas une dette en moins) ; clients bruts (491 non déduit).
    rotation_stocks_marchandises stock moyen ÷ coût d'achat des marchandises vendues × jours (jours)
    rotation_stocks_matieres    stock moyen ÷ consommation de matières × jours       (jours)

Stock moyen = (SI + SF) ÷ 2 ; SF = solde des comptes de stock ; SI = SF + solde du compte
de variation de stock (sans compte de variation, SI = SF).

Dénominateur ≤ 0 : valeur None et RATIO_NON_CALCULABLE (information, champ = code du
ratio). Un numérateur négatif reste permis (un EBE négatif donne un taux négatif).
Calcul en précision complète (28 chiffres significatifs) ; l'arrondi à 2 décimales ne se
fait qu'en sortie (montant_en_texte).

Rien n'est calculé (ratios = None, avec une raison) si : pas de section [ratios]
(anomalie RATIOS_NON_CONFIGURES, information), une
anomalie bloquante existe, le bilan fonctionnel n'est pas calculé, ou les SIG ou la CAF
ne sont pas calculés.
"""

from dataclasses import dataclass
from decimal import Context, Decimal, localcontext

from controle_financier.anomalies import Anomalie, Gravite, creer_anomalie
from controle_financier.balance import Balance
from controle_financier.bilan import NUMERO_EFFETS_ESCOMPTES, BilanFonctionnel, CompteClasse
from controle_financier.caf import ResultatCAF
from controle_financier.configuration import Configuration
from controle_financier.montants import arrondir_centime, montant_en_texte
from controle_financier.sig import ResultatSIG

ZERO = Decimal("0")
CENT = Decimal("100")
UN = Decimal("1")
DEUX = Decimal("2")
PRECISION = Context(prec=28)
CODES_RATIOS = (
    "taux_marge_commerciale", "taux_ebe", "part_personnel_va", "part_ebe_va", "rentabilite_nette",
    "caf_sur_ca", "autonomie_financiere", "capacite_remboursement", "delai_clients",
    "delai_fournisseurs", "rotation_stocks_marchandises", "rotation_stocks_matieres",
)
UNITES_RATIOS = {code: "%" for code in CODES_RATIOS[:7]} | {"capacite_remboursement": "années"} | \
    {code: "jours" for code in CODES_RATIOS[8:]}


@dataclass(frozen=True)
class Ratio:
    code: str
    libelle: str
    unite: str                       # "%", "années" ou "jours"
    formule: str
    numerateur: Decimal
    denominateur: Decimal
    multiplicateur: Decimal          # 100, 1 ou le nombre de jours
    valeur: Decimal | None           # numérateur ÷ dénominateur × multiplicateur ; None si dénominateur ≤ 0

    @property
    def valeur_arrondie(self) -> Decimal | None:
        """Valeur affichée : 2 décimales, au plus proche, demi vers l'extérieur (ROUND_HALF_UP)."""
        return None if self.valeur is None else arrondir_centime(self.valeur)


@dataclass(frozen=True)
class ResultatRatios:
    calcule: bool
    raison: str | None               # None si calculé ; sinon ratios_non_configures, anomalie_bloquante,
                                     # bilan_non_calcule ou sig_non_calcule
    ratios: dict[str, Ratio] | None  # dans l'ordre de la docstring
    anomalies: tuple[Anomalie, ...]  # RATIO_NON_CALCULABLE


def somme_comptes(balance: Balance, racines: tuple[str, ...]) -> Decimal:
    """Somme des soldes (débit − crédit) des comptes qui commencent par l'une des racines."""
    return sum((l.solde for l in balance.lignes if l.numero_compte.startswith(racines)), ZERO)


def comptes_de_tiers(bilan: BilanFonctionnel, racines: tuple[str, ...], sens: str) -> tuple[CompteClasse, ...]:
    """Comptes du classement du bilan qui commencent par l'une des racines et dont le solde est
    du sens demandé : « debiteur » (solde > 0) ou « crediteur » (solde < 0)."""
    return tuple(
        c for m in bilan.masses.values() for p in m.postes for c in p.comptes
        if c.numero_compte.startswith(racines) and (c.solde > 0 if sens == "debiteur" else c.solde < 0)
    )


def _montant_poste(bilan: BilanFonctionnel, code: str) -> Decimal:
    return next(p.montant for m in bilan.masses.values() for p in m.postes if p.code == code)


def _ratio(code, libelle, unite, formule, numerateur, denominateur, multiplicateur) -> Ratio:
    valeur = None
    if denominateur > 0:
        with localcontext(PRECISION):
            valeur = numerateur / denominateur * multiplicateur
    return Ratio(code, libelle, unite, formule, numerateur, denominateur, multiplicateur, valeur)


def calculer_ratios(
    balance: Balance,
    configuration: Configuration,
    resultat_sig: ResultatSIG,
    resultat_caf: ResultatCAF,
    bilan: BilanFonctionnel,
    anomalies_precedentes: tuple[Anomalie, ...] = (),
) -> ResultatRatios:
    p = configuration.ratios
    if p is None:
        return ResultatRatios(False, "ratios_non_configures", None, (creer_anomalie(
            "RATIOS_NON_CONFIGURES",
            "La configuration n'a pas de section [ratios] : les ratios ne sont pas calculés. "
            "Ajoutez la section [ratios] (voir config/plan_sig.toml).",
        ),))
    if any(a.gravite is Gravite.BLOQUANTE for a in tuple(anomalies_precedentes) + bilan.anomalies):
        return ResultatRatios(False, "anomalie_bloquante", None, ())
    if not bilan.calcule:
        return ResultatRatios(False, "bilan_non_calcule", None, ())
    if not (resultat_sig.calcule and resultat_caf.calcule):
        return ResultatRatios(False, "sig_non_calcule", None, ())

    # Chaque élément des formules, lu par son code dans [ratios.elements].
    e = p.elements
    rub = {code: r.montant for code, r in resultat_sig.rubriques.items()}
    sig = {code: s.montant for code, s in resultat_sig.sig.items()}
    ventes_marchandises = rub[e["ventes_marchandises"]]
    charges_personnel = rub[e["charges_personnel"]]
    cout_marchandises = rub[e["cout_achat_marchandises_vendues"]]
    ca = ventes_marchandises + rub[e["production_vendue"]]
    marge, va, ebe, resultat_net = (sig[e[k]] for k in ("marge_commerciale", "valeur_ajoutee", "ebe", "resultat_net"))
    caf = resultat_caf.caf[e["caf"]].montant
    cp = _montant_poste(bilan, configuration.poste_capitaux_propres) + bilan.resultat_exercice
    df = sum((_montant_poste(bilan, c) for c in configuration.postes_dettes_financieres), ZERO)
    ttc = UN + p.taux_tva
    r = p.racines
    clients = sum((c.solde for c in comptes_de_tiers(bilan, r["comptes_clients"], "debiteur")), ZERO)
    # Effets escomptés non échus (fichier d'informations, ajoutés à l'actif par bilan.py) : comptés
    # dans les créances clients du délai (méthode DCG). Sans fichier d'informations : 0, rien ne change.
    effets = sum((c.montant for m in bilan.masses.values() if m.cote == "actif" for p in m.postes
                  for c in p.comptes if c.numero_compte == NUMERO_EFFETS_ESCOMPTES), ZERO)
    clients_delai = "clients débiteurs" + (
        " + effets escomptés non échus (information complémentaire)" if effets else "")
    fournisseurs = -sum((c.solde for c in comptes_de_tiers(bilan, r["comptes_fournisseurs"], "crediteur")), ZERO)

    sf_marchandises = somme_comptes(balance, r["stock_marchandises"])
    si_marchandises = sf_marchandises + somme_comptes(balance, r["variation_stock_marchandises"])
    sf_matieres = somme_comptes(balance, r["stock_matieres"])
    si_matieres = sf_matieres + somme_comptes(balance, r["variation_stock_matieres"])

    liste = [
        _ratio("taux_marge_commerciale", "Taux de marge commerciale (taux de marque)", "%",
               "marge commerciale ÷ ventes de marchandises × 100",
               marge, ventes_marchandises, CENT),
        _ratio("taux_ebe", "Taux d'EBE", "%", "EBE ÷ CA × 100", ebe, ca, CENT),
        _ratio("part_personnel_va", "Part du personnel dans la valeur ajoutée", "%",
               "charges de personnel ÷ VA × 100", charges_personnel, va, CENT),
        _ratio("part_ebe_va", "Part de l'EBE dans la valeur ajoutée", "%", "EBE ÷ VA × 100", ebe, va, CENT),
        _ratio("rentabilite_nette", "Rentabilité nette", "%", "résultat net ÷ CA × 100", resultat_net, ca, CENT),
        _ratio("caf_sur_ca", "CAF sur chiffre d'affaires", "%", "CAF ÷ CA × 100", caf, ca, CENT),
        _ratio("autonomie_financiere", "Autonomie financière", "%",
               "capitaux propres ÷ (capitaux propres + dettes financières) × 100", cp, cp + df, CENT),
        _ratio("capacite_remboursement", "Capacité de remboursement", "années",
               "dettes financières ÷ CAF", df, caf, UN),
        _ratio("delai_clients", "Délai de paiement des clients", "jours",
               f"({clients_delai}) ÷ (CA × (1 + {p.taux_tva})) × {p.jours}" if effets else
               f"clients débiteurs ÷ (CA × (1 + {p.taux_tva})) × {p.jours}", clients + effets, ca * ttc, p.jours),
        _ratio("delai_fournisseurs", "Délai de paiement des fournisseurs", "jours",
               f"fournisseurs créditeurs ÷ (achats HT × (1 + {p.taux_tva})) × {p.jours}",
               fournisseurs, somme_comptes(balance, r["comptes_achats_ht"]) * ttc, p.jours),
        _ratio("rotation_stocks_marchandises", "Rotation des stocks de marchandises", "jours",
               f"(SI + SF) ÷ 2 ÷ coût d'achat des marchandises vendues × {p.jours}",
               (si_marchandises + sf_marchandises) / DEUX, cout_marchandises, p.jours),
        _ratio("rotation_stocks_matieres", "Rotation des stocks de matières", "jours",
               f"(SI + SF) ÷ 2 ÷ consommation de matières × {p.jours}",
               (si_matieres + sf_matieres) / DEUX, somme_comptes(balance, r["consommation_matieres"]), p.jours),
    ]

    anomalies = tuple(
        creer_anomalie(
            "RATIO_NON_CALCULABLE",
            f"Ratio « {x.libelle} » non calculable : son dénominateur vaut {montant_en_texte(x.denominateur)} "
            f"(il doit être strictement positif). Formule : {x.formule}.",
            obtenu=x.denominateur, champ=x.code,
        )
        for x in liste if x.valeur is None
    )
    assert tuple(x.code for x in liste) == CODES_RATIOS and all(x.unite == UNITES_RATIOS[x.code] for x in liste)
    return ResultatRatios(True, None, {x.code: x for x in liste}, anomalies)
