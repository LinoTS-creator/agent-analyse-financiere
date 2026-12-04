"""Comparaison N / N−1 (lot C1) : montant N, montant N−1, variation en valeur et en %.

Formules (validées) :
  variation      = N − N−1, calculée sur les valeurs EXACTES (l'arrondi au centime,
                   ROUND_HALF_UP, n'a lieu qu'à l'écriture du JSON) ;
  variation_pct  = (N − N−1) ÷ N−1 × 100, en divisant par N−1 AVEC SON SIGNE, comme la
                   colonne « Écart % » du sujet DCG 2023 UE6 (document 3) : un résultat
                   financier qui passe de −97 500 à −168 000 donne +72,3 %.
                   Non calculée (None) si N−1 = 0 ou si une valeur manque ;
  sens           = « hausse » si N > N−1, « baisse » si N < N−1, « stable » si N = N−1.
                   Il lève l'ambiguïté du % quand N−1 est négatif.

Pour un ratio, la variation est exprimée dans son unité : en points pour un ratio en %,
en jours ou en années sinon (champ unite_variation).

Lignes comparées, dans cet ordre :
  chiffre_affaires  ventes de marchandises + production vendue (éléments de [ratios.elements]) ;
  sig               les SIG, dans l'ordre de la configuration ;
  rubrique          les rubriques des SIG non nulles sur au moins un des deux exercices ;
  caf               la CAF (méthode soustractive ; les deux méthodes sont égales, contrôle croisé) ;
  bilan_masse, bilan_poste, bilan_indicateur (FR, BFRE, BFRHE, BFR, trésorerie nette) ;
  ratio             les 12 ratios.

Fonction pure : aucune lecture de fichier, aucune date.
"""

from dataclasses import dataclass
from decimal import Decimal

from controle_financier.balance import Balance
from controle_financier.bilan import BilanFonctionnel
from controle_financier.caf import ResultatCAF
from controle_financier.configuration import Configuration
from controle_financier.ratios import ResultatRatios
from controle_financier.sig import ResultatSIG

ZERO = Decimal("0")
CENT = Decimal("100")
CONVENTION_POURCENTAGE = "(N − N−1) ÷ N−1 × 100, N−1 pris avec son signe (convention du sujet DCG 2023 UE6)"
UNITE_EUROS = "€"
METHODE_CAF = "soustractive"
INDICATEURS_BILAN = (
    ("fr", "Fonds de roulement net global"),
    ("bfre", "Besoin en fonds de roulement d'exploitation"),
    ("bfrhe", "Besoin en fonds de roulement hors exploitation"),
    ("bfr", "Besoin en fonds de roulement"),
    ("tresorerie_nette", "Trésorerie nette"),
)


@dataclass(frozen=True)
class LigneComparaison:
    categorie: str
    code: str
    libelle: str
    unite: str
    unite_variation: str
    n: Decimal | None
    n_1: Decimal | None
    variation: Decimal | None
    variation_pct: Decimal | None
    raison_pct: str | None       # None si calculée ; sinon "n_1_nul" ou "valeur_absente"
    sens: str | None             # "hausse", "baisse", "stable" ; None si une valeur manque


@dataclass(frozen=True)
class ResultatComparaison:
    calculee: bool
    raison: str | None           # None si calculée ; sinon exercice_bloquant, exercice_precedent_bloquant
    lignes: tuple[LigneComparaison, ...]


@dataclass(frozen=True)
class Exercice:
    """Ce qu'il faut d'un exercice pour le comparer (objets déjà calculés)."""
    bloquant: bool
    sig: ResultatSIG | None
    caf: ResultatCAF | None
    bilan: BilanFonctionnel | None
    ratios: ResultatRatios | None
    balance: Balance | None = None          # pour le tableau de financement (lot F1)


def variation_pourcentage(n: Decimal, n_1: Decimal) -> Decimal | None:
    """(N − N−1) ÷ N−1 × 100, N−1 avec son signe ; None si N−1 = 0."""
    if n_1 == ZERO:
        return None
    return (n - n_1) / n_1 * CENT


def sens_variation(n: Decimal, n_1: Decimal) -> str:
    if n > n_1:
        return "hausse"
    if n < n_1:
        return "baisse"
    return "stable"


def ligne(categorie: str, code: str, libelle: str, unite: str, n: Decimal | None, n_1: Decimal | None) -> LigneComparaison:
    """Une ligne de comparaison ; fonction pure."""
    unite_variation = "points" if unite == "%" else unite
    if n is None or n_1 is None:
        return LigneComparaison(categorie, code, libelle, unite, unite_variation, n, n_1, None, None, "valeur_absente", None)
    pct = variation_pourcentage(n, n_1)
    return LigneComparaison(
        categorie, code, libelle, unite, unite_variation, n, n_1, n - n_1, pct,
        "n_1_nul" if pct is None else None, sens_variation(n, n_1),
    )


def _chiffre_affaires(configuration: Configuration, sig: ResultatSIG) -> Decimal | None:
    if configuration.ratios is None:
        return None
    e = configuration.ratios.elements
    return sig.rubriques[e["ventes_marchandises"]].montant + sig.rubriques[e["production_vendue"]].montant


def _lignes_resultat(configuration: Configuration, n: Exercice, p: Exercice) -> list[LigneComparaison]:
    lignes: list[LigneComparaison] = []
    if not (n.sig and n.sig.calcule and p.sig and p.sig.calcule):
        return lignes
    if configuration.ratios is not None:
        lignes.append(ligne("chiffre_affaires", "chiffre_affaires",
                            "Chiffre d'affaires (ventes de marchandises + production vendue)", UNITE_EUROS,
                            _chiffre_affaires(configuration, n.sig), _chiffre_affaires(configuration, p.sig)))
    for code, s in n.sig.sig.items():
        lignes.append(ligne("sig", code, s.libelle, UNITE_EUROS, s.montant, p.sig.sig[code].montant))
    for code, r in n.sig.rubriques.items():
        precedent = p.sig.rubriques[code].montant
        if r.montant != ZERO or precedent != ZERO:
            lignes.append(ligne("rubrique", code, r.libelle, UNITE_EUROS, r.montant, precedent))
    if n.caf and n.caf.calcule and p.caf and p.caf.calcule:
        lignes.append(ligne("caf", "caf", "Capacité d'autofinancement", UNITE_EUROS,
                            n.caf.caf[METHODE_CAF].montant, p.caf.caf[METHODE_CAF].montant))
    return lignes


def _lignes_bilan(n: BilanFonctionnel | None, p: BilanFonctionnel | None) -> list[LigneComparaison]:
    if not (n and n.calcule and p and p.calcule):
        return []
    lignes: list[LigneComparaison] = []
    for code, masse in n.masses.items():
        lignes.append(ligne("bilan_masse", code, masse.libelle, UNITE_EUROS, masse.montant, p.masses[code].montant))
    for code, masse in n.masses.items():
        precedents = {x.code: x.montant for x in p.masses[code].postes}
        for poste in masse.postes:
            lignes.append(ligne("bilan_poste", poste.code, poste.libelle, UNITE_EUROS,
                                poste.montant, precedents.get(poste.code, ZERO)))
    valeurs_n = {"fr": n.fr, "bfre": n.bfre, "bfrhe": n.bfrhe, "bfr": n.bfr,
                 "tresorerie_nette": n.tresorerie_nette_tresorerie}
    valeurs_p = {"fr": p.fr, "bfre": p.bfre, "bfrhe": p.bfrhe, "bfr": p.bfr,
                 "tresorerie_nette": p.tresorerie_nette_tresorerie}
    for code, libelle in INDICATEURS_BILAN:
        lignes.append(ligne("bilan_indicateur", code, libelle, UNITE_EUROS, valeurs_n[code], valeurs_p[code]))
    return lignes


def _lignes_ratios(n: ResultatRatios | None, p: ResultatRatios | None) -> list[LigneComparaison]:
    if not (n and n.calcule and p and p.calcule):
        return []
    return [ligne("ratio", code, r.libelle, r.unite, r.valeur, p.ratios[code].valeur) for code, r in n.ratios.items()]


def comparer(configuration: Configuration, n: Exercice, precedent: Exercice) -> ResultatComparaison:
    """Compare l'exercice N à l'exercice N−1 (même configuration)."""
    if n.bloquant:
        return ResultatComparaison(False, "exercice_bloquant", ())
    if precedent.bloquant:
        return ResultatComparaison(False, "exercice_precedent_bloquant", ())
    lignes = (*_lignes_resultat(configuration, n, precedent),
              *_lignes_bilan(n.bilan, precedent.bilan),
              *_lignes_ratios(n.ratios, precedent.ratios))
    return ResultatComparaison(True, None, lignes)
