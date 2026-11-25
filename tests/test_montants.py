"""Tests de montants.py.

Les valeurs attendues sont recopiées du texte d'entrée ou calculées à la main
(le calcul est écrit en commentaire quand il y en a un).
"""

from decimal import Decimal

import pytest

from controle_financier.montants import (
    MontantIllisible,
    arrondir_centime,
    ecart,
    ecart_acceptable,
    lire_montant,
    montant_en_texte,
)

# --------------------------------------------------------------------------
# lire_montant : formats acceptés
# --------------------------------------------------------------------------


def test_montant_format_francais_virgule_decimale():
    assert lire_montant("1234,56") == Decimal("1234.56")


def test_montant_format_anglais_point_decimal():
    assert lire_montant("1234.56") == Decimal("1234.56")


def test_montant_francais_et_anglais_donnent_le_meme_decimal():
    assert lire_montant("98765,43") == lire_montant("98765.43")


@pytest.mark.parametrize(
    "texte",
    [
        "1 234,56",        # espace normale
        "1 234,56",   # espace insécable U+00A0
        "1 234,56",   # espace fine insécable U+202F
    ],
    ids=["espace_normale", "espace_insecable", "espace_fine_insecable"],
)
def test_montant_avec_separateur_de_milliers_accepte(texte):
    assert lire_montant(texte) == Decimal("1234.56")


def test_montant_avec_plusieurs_groupes_de_milliers():
    assert lire_montant("1 234 567,89") == Decimal("1234567.89")


def test_montant_negatif_avec_separateur_de_milliers():
    assert lire_montant("-1 234,50") == Decimal("-1234.50")


def test_montant_entier_sans_decimales():
    assert lire_montant("1500") == Decimal("1500")


def test_montant_avec_une_seule_decimale():
    assert lire_montant("12,5") == Decimal("12.5")


def test_montant_negatif_est_lu_negatif():
    # La lecture ne refuse pas le signe moins : c'est lire_balance qui
    # produira l'anomalie MONTANT_NEGATIF, avec le numéro de compte.
    assert lire_montant("-45,10") == Decimal("-45.10")


def test_montant_avec_signe_plus():
    assert lire_montant("+3,00") == Decimal("3.00")


def test_montant_entoure_d_espaces_est_lu():
    assert lire_montant("  250,00  ") == Decimal("250.00")


@pytest.mark.parametrize("texte", ["", "   ", None], ids=["vide", "espaces", "none"])
def test_cellule_vide_vaut_zero(texte):
    assert lire_montant(texte) == Decimal("0")


def test_montant_lu_est_un_decimal_et_non_un_float():
    assert isinstance(lire_montant("0,10"), Decimal)


def test_addition_exacte_sans_erreur_de_float():
    # Avec des float : 0.1 + 0.2 = 0.30000000000000004. Avec Decimal : 0.3 exact.
    assert lire_montant("0,1") + lire_montant("0,2") == Decimal("0.3")


# --------------------------------------------------------------------------
# lire_montant : formats refusés
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "texte",
    [
        "1.234,56",    # point de milliers + virgule décimale : ambigu
        "1,234.56",    # virgule de milliers + point décimal : ambigu
        "12,34,56",    # deux virgules
        "1.234",       # 3 décimales : peut-être 1 234 € avec point de milliers
        "1,234",       # idem avec virgule
        "1 23,45",     # groupe de milliers mal formé
        "12 34,56",    # groupe de milliers de 2 chiffres
        "1 2345,00",   # groupe de milliers de 4 chiffres
        "12 345 6,00", # dernier groupe de 1 chiffre
        "abc",
        "12 €",
        "1e3",         # notation scientifique
        "NaN",
        "Infinity",
        ",5",          # pas de chiffre avant la virgule
        "5,",          # virgule sans décimale
        "(12,50)",     # négatif comptable entre parenthèses : non accepté
        "--5",
        "5-",          # signe moins à la fin
    ],
)
def test_montant_illisible_est_refuse(texte):
    with pytest.raises(MontantIllisible):
        lire_montant(texte)


def test_message_montant_illisible_cite_le_texte_fautif():
    with pytest.raises(MontantIllisible, match="1.234,56"):
        lire_montant("1.234,56")


# --------------------------------------------------------------------------
# arrondir_centime : arrondi commercial (ROUND_HALF_UP)
# --------------------------------------------------------------------------


def test_arrondi_commercial_demi_centime_vers_le_haut():
    # 2,345 → 2,35. (L'arrondi « bancaire » donnerait 2,34 : ce test les distingue.)
    assert arrondir_centime(Decimal("2.345")) == Decimal("2.35")


def test_arrondi_commercial_negatif_s_eloigne_de_zero():
    # −2,345 → −2,35 (le demi-centime s'éloigne de zéro).
    assert arrondir_centime(Decimal("-2.345")) == Decimal("-2.35")


def test_arrondi_sous_le_demi_centime_vers_le_bas():
    assert arrondir_centime(Decimal("2.344")) == Decimal("2.34")


def test_arrondi_ne_change_pas_un_montant_deja_au_centime():
    assert arrondir_centime(Decimal("10.20")) == Decimal("10.20")


# --------------------------------------------------------------------------
# ecart et tolérance de 0,01 € (inclusive)
# --------------------------------------------------------------------------


def test_ecart_est_obtenu_moins_attendu():
    # 100,02 − 100,00 = +0,02
    assert ecart(Decimal("100.00"), Decimal("100.02")) == Decimal("0.02")


def test_ecart_negatif_si_obtenu_inferieur():
    # 99,98 − 100,00 = −0,02
    assert ecart(Decimal("100.00"), Decimal("99.98")) == Decimal("-0.02")


def test_ecart_nul_accepte():
    assert ecart_acceptable(Decimal("100.00"), Decimal("100.00"))


def test_ecart_d_un_centime_accepte():
    # |100,01 − 100,00| = 0,01 ≤ 0,01 → accepté (borne incluse)
    assert ecart_acceptable(Decimal("100.00"), Decimal("100.01"))


def test_ecart_d_un_centime_en_moins_accepte():
    # |99,99 − 100,00| = 0,01 ≤ 0,01 → accepté
    assert ecart_acceptable(Decimal("100.00"), Decimal("99.99"))


def test_ecart_de_deux_centimes_refuse():
    # |100,02 − 100,00| = 0,02 > 0,01 → refusé
    assert not ecart_acceptable(Decimal("100.00"), Decimal("100.02"))


def test_ecart_de_deux_centimes_en_moins_refuse():
    # |99,98 − 100,00| = 0,02 > 0,01 → refusé
    assert not ecart_acceptable(Decimal("100.00"), Decimal("99.98"))


def test_ecart_juste_au_dessus_d_un_centime_refuse():
    # |100,011 − 100,00| = 0,011 > 0,01 → refusé (pas d'arrondi avant comparaison)
    assert not ecart_acceptable(Decimal("100.00"), Decimal("100.011"))


# --------------------------------------------------------------------------
# montant_en_texte : format de sortie JSON
# --------------------------------------------------------------------------


def test_texte_de_sortie_toujours_deux_decimales():
    assert montant_en_texte(Decimal("1234.5")) == "1234.50"


def test_texte_de_sortie_entier():
    assert montant_en_texte(Decimal("1500")) == "1500.00"


def test_texte_de_sortie_negatif():
    assert montant_en_texte(Decimal("-12.5")) == "-12.50"


def test_texte_de_sortie_arrondi_commercial():
    assert montant_en_texte(Decimal("2.345")) == "2.35"


def test_texte_de_sortie_pas_de_zero_negatif():
    # −0,004 arrondi au centime = −0,00 → écrit "0.00"
    assert montant_en_texte(Decimal("-0.004")) == "0.00"
