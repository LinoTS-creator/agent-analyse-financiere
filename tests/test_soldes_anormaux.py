"""Tests de controler_soldes_anormaux.

Règle : classe 6 normalement débitrice (solde > 0), classe 7 normalement
créditrice (solde < 0), solde = débit − crédit. Exceptions de plan_sig.toml :
603, 609, 619, 629, 6989, 699, 709, 713. Bilan non contrôlé.
"""

from decimal import Decimal
from pathlib import Path

import pytest

from controle_financier.anomalies import Gravite
from controle_financier.balance import Balance, LigneBalance
from controle_financier.configuration import charger_configuration
from controle_financier.soldes import controler_soldes_anormaux

CONFIG = charger_configuration(Path(__file__).parent.parent / "config" / "plan_sig.toml").configuration


def une_ligne(compte, debit, credit):
    return Balance((LigneBalance(compte, "Libellé", Decimal(debit), Decimal(credit), ligne=2),), encodage="utf-8")


def test_charge_creditrice_avertissement():
    # 641 : 0 − 500 = −500 → créditeur, classe 6 normalement débitrice
    a = controler_soldes_anormaux(une_ligne("641", "0", "500"), CONFIG)
    assert [x.code for x in a] == ["SOLDE_ANORMAL"]
    assert (a[0].gravite, a[0].compte, a[0].obtenu, a[0].ligne) == (Gravite.AVERTISSEMENT, "641", Decimal("-500"), 2)
    assert "créditeur de 500.00" in a[0].message


def test_produit_debiteur_avertissement():
    # 707 : 300 − 0 = +300 → débiteur, classe 7 normalement créditrice
    a = controler_soldes_anormaux(une_ligne("707", "300", "0"), CONFIG)
    assert [x.code for x in a] == ["SOLDE_ANORMAL"]
    assert "débiteur de 300.00" in a[0].message


@pytest.mark.parametrize("compte, debit, credit", [("641", "500", "0"), ("707", "0", "300")])
def test_solde_de_sens_normal_aucune_anomalie(compte, debit, credit):
    assert controler_soldes_anormaux(une_ligne(compte, debit, credit), CONFIG) == ()


@pytest.mark.parametrize("compte", ["641", "707"])
def test_solde_nul_jamais_anormal(compte):
    assert controler_soldes_anormaux(une_ligne(compte, "100", "100"), CONFIG) == ()


@pytest.mark.parametrize(
    "compte, debit, credit",
    [
        ("6037", "0", "1000"),   # variation de stock créditrice (stock en hausse)
        ("6031", "0", "500"),
        ("6097", "0", "1000"),   # RRR obtenus créditeurs
        ("6098", "0", "100"),
        ("619", "0", "200"),     # RRR obtenus sur services extérieurs
        ("6291", "0", "200"),
        ("6989", "0", "300"),    # produits d'intégration fiscale
        ("699", "0", "400"),     # produit de report en arrière des déficits
        ("7097", "500", "0"),    # RRR accordés débiteurs
        ("7098", "500", "0"),
        ("7135", "800", "0"),    # production stockée négative (déstockage)
    ],
)
def test_exceptions_de_la_configuration_pas_d_anomalie(compte, debit, credit):
    assert controler_soldes_anormaux(une_ligne(compte, debit, credit), CONFIG) == ()


def test_698_hors_exception_6989_controle():
    # 698 (intégration fiscale, charge) créditeur : 6989 est une exception, pas 698.
    a = controler_soldes_anormaux(une_ligne("6981", "0", "100"), CONFIG)
    assert [x.code for x in a] == ["SOLDE_ANORMAL"]


@pytest.mark.parametrize("compte, debit, credit", [("512", "0", "1000"), ("401", "500", "0"), ("101", "100", "0")])
def test_comptes_de_bilan_non_controles(compte, debit, credit):
    assert controler_soldes_anormaux(une_ligne(compte, debit, credit), CONFIG) == ()


def test_compte_non_classe_controle_quand_meme():
    # 682 n'a pas de racine, mais c'est un compte de classe 6 : son sens est contrôlé.
    a = controler_soldes_anormaux(une_ligne("682", "0", "50"), CONFIG)
    assert [x.code for x in a] == ["SOLDE_ANORMAL"]


def test_petite_balance_aucun_solde_anormal():
    # Petite balance de test_sig.py : 6097 créditeur et 6031 créditeur sont des exceptions.
    from test_sig import PETITE_BALANCE, construire

    assert controler_soldes_anormaux(construire(PETITE_BALANCE), CONFIG) == ()


def test_un_centime_de_sens_inverse_detecte():
    # 641 : 0 − 0,01 = −0,01 → anormal (aucune tolérance)
    a = controler_soldes_anormaux(une_ligne("641", "0", "0.01"), CONFIG)
    assert len(a) == 1
