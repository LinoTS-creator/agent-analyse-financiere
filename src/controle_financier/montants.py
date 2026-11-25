"""Montants en euros : lecture depuis le texte, arrondi, tolérance d'écart.

Règles :
- Tous les montants sont des Decimal, jamais des float : 0,1 + 0,2 vaut
  exactement 0,3 (avec des float, on obtiendrait 0,30000000000000004).
- Aucun arrondi pendant les calculs. On arrondit au centime uniquement
  pour la sortie, avec l'arrondi commercial (0,005 → 0,01).
- Deux montants sont considérés égaux si leur écart est inférieur ou égal
  à 0,01 € (tolérance inclusive).
"""

import re
from decimal import ROUND_HALF_UP, Decimal

CENTIME = Decimal("0.01")
TOLERANCE = Decimal("0.01")

# Séparateurs de milliers acceptés : espace normale, espace insécable (U+00A0)
# et espace fine insécable (U+202F), qu'Excel utilise souvent.
SEPARATEURS_MILLIERS = (" ", " ", " ")

# Forme d'un montant une fois les espaces de milliers retirées :
# signe facultatif, chiffres, puis éventuellement une virgule ou un point
# suivi de 1 ou 2 décimales.
_FORME_MONTANT = re.compile(r"[+-]?\d+(?:[.,]\d{1,2})?")

# Forme des groupes de milliers : 1 à 3 chiffres, puis des groupes de 3.
_FORME_GROUPES = re.compile(r"[+-]?\d{1,3}(?:[ ]\d{3})+(?:[.,]\d{1,2})?")


class MontantIllisible(ValueError):
    """Le texte ne peut pas être lu comme un montant sans ambiguïté."""


def lire_montant(texte: str) -> Decimal:
    """Convertit le texte d'une cellule en Decimal, sans arrondi.

    Accepte « 1234,56 », « 1234.56 », « 1 234,56 » (espace, U+00A0 ou U+202F),
    « -45,10 », « 1500 ». Une cellule vide vaut 0.

    Refuse (MontantIllisible) tout ce qui est ambigu ou suspect :
    - virgule ET point dans le même montant (« 1.234,56 », « 1,234.56 ») ;
    - plus de 2 décimales (« 1.234 » pourrait être 1 234 € écrit avec un
      point de milliers : on refuse plutôt que de lire 1,234 €) ;
    - groupes de milliers mal formés (« 1 23,45 ») ;
    - lettres, symbole €, notation scientifique, etc.
    """
    if texte is None:
        return Decimal("0")
    brut = texte.strip()
    if brut == "":
        return Decimal("0")

    if "," in brut and "." in brut:
        raise MontantIllisible(
            f"« {texte} » contient à la fois une virgule et un point : "
            "impossible de savoir lequel est le séparateur décimal."
        )

    # On ramène les trois sortes d'espaces à une espace normale.
    normalise = brut
    for sep in SEPARATEURS_MILLIERS:
        normalise = normalise.replace(sep, " ")

    if " " in normalise and not _FORME_GROUPES.fullmatch(normalise):
        raise MontantIllisible(
            f"« {texte} » : les espaces doivent séparer des groupes de 3 chiffres "
            "(exemple : 1 234 567,89)."
        )
    sans_espaces = normalise.replace(" ", "")

    if not _FORME_MONTANT.fullmatch(sans_espaces):
        raise MontantIllisible(
            f"« {texte} » n'est pas un montant lisible : attendu des chiffres, "
            "avec au plus une virgule ou un point suivi de 1 ou 2 décimales."
        )

    return Decimal(sans_espaces.replace(",", "."))


def arrondir_centime(montant: Decimal) -> Decimal:
    """Arrondit au centime avec l'arrondi commercial (0,005 → 0,01 ; −0,005 → −0,01)."""
    return montant.quantize(CENTIME, rounding=ROUND_HALF_UP)


def ecart(attendu: Decimal, obtenu: Decimal) -> Decimal:
    """Écart signé = obtenu − attendu (positif si l'on obtient plus que prévu)."""
    return obtenu - attendu


def ecart_acceptable(attendu: Decimal, obtenu: Decimal, tolerance: Decimal = TOLERANCE) -> bool:
    """Vrai si |obtenu − attendu| ≤ tolérance (0,01 € par défaut, bornes incluses)."""
    return abs(ecart(attendu, obtenu)) <= tolerance


def montant_en_texte(montant: Decimal) -> str:
    """Texte pour la sortie JSON : arrondi au centime, point décimal, toujours 2 décimales.

    Exemple : Decimal("1234.5") → "1234.50". On écrit du texte et non un
    nombre JSON pour que le lecteur ne le transforme pas en float approximatif.
    Un zéro négatif (ex. −0,004 arrondi) est écrit "0.00", jamais "-0.00".
    """
    arrondi = arrondir_centime(montant)
    if arrondi == 0:
        arrondi = Decimal("0.00")
    return f"{arrondi:.2f}"
