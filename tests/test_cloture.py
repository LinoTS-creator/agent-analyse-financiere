"""Tests de controler_cloture. « Soldé » = solde exactement égal à 0."""

from decimal import Decimal
from pathlib import Path

import pytest

from controle_financier.anomalies import Gravite
from controle_financier.balance import Balance, LigneBalance
from controle_financier.cloture import controler_cloture
from controle_financier.configuration import charger_configuration

CONFIG = charger_configuration(Path(__file__).parent.parent / "config" / "plan_sig.toml").configuration
CODES_CLOTURE = {"SOLDE_COMPTE_12", "BALANCE_DEJA_CLOTUREE", "AUCUN_FLUX_GESTION"}


def balance(*lignes):
    return Balance(
        tuple(LigneBalance(c, "", Decimal(d), Decimal(k), ligne=i + 2) for i, (c, d, k) in enumerate(lignes)),
        encodage="utf-8",
    )


def codes(anomalies):
    return [a.code for a in anomalies]


# Briques de balances
GESTION = [("607", "100", "0"), ("707", "0", "150")]          # classes 6 et 7 mouvementées
GESTION_SOLDEE = [("607", "100", "100"), ("707", "50", "50")]  # présentes mais soldées (solde 0)
COMPTE_12 = [("120", "0", "50")]                               # 120 créditeur de 50
COMPTE_12_SOLDE = [("120", "50", "50")]                        # 120 soldé
BILAN = [("512", "50", "0"), ("101", "0", "0")]


def test_cas_normal_gestion_mouvementee_sans_12_aucune_anomalie():
    assert controler_cloture(balance(*GESTION, *BILAN), CONFIG) == ()


def test_cas_normal_avec_12_solde_a_zero_aucune_anomalie():
    assert controler_cloture(balance(*GESTION, *COMPTE_12_SOLDE, *BILAN), CONFIG) == ()


def test_gestion_mouvementee_et_12_avec_solde_avertissement():
    a = controler_cloture(balance(*GESTION, *COMPTE_12, *BILAN), CONFIG)
    assert codes(a) == ["SOLDE_COMPTE_12"]
    assert (a[0].gravite, a[0].compte, a[0].obtenu) == (Gravite.AVERTISSEMENT, "120", Decimal("-50"))


def test_deux_comptes_12_avec_solde_deux_avertissements():
    a = controler_cloture(balance(*GESTION, ("120", "0", "50"), ("129", "30", "0")), CONFIG)
    assert codes(a) == ["SOLDE_COMPTE_12", "SOLDE_COMPTE_12"]
    assert [x.compte for x in a] == ["120", "129"]


def test_gestion_soldee_et_12_avec_solde_balance_deja_cloturee():
    a = controler_cloture(balance(*GESTION_SOLDEE, *COMPTE_12, *BILAN), CONFIG)
    assert codes(a) == ["BALANCE_DEJA_CLOTUREE"]
    assert (a[0].gravite, a[0].compte) == (Gravite.BLOQUANTE, "120")


def test_gestion_absente_et_12_avec_solde_balance_deja_cloturee():
    a = controler_cloture(balance(*COMPTE_12, *BILAN), CONFIG)
    assert codes(a) == ["BALANCE_DEJA_CLOTUREE"]


def test_gestion_soldee_sans_12_aucun_flux_gestion():
    a = controler_cloture(balance(*GESTION_SOLDEE, *BILAN), CONFIG)
    assert codes(a) == ["AUCUN_FLUX_GESTION"]
    assert a[0].gravite is Gravite.BLOQUANTE


def test_gestion_absente_sans_12_aucun_flux_gestion():
    a = controler_cloture(balance(*BILAN), CONFIG)
    assert codes(a) == ["AUCUN_FLUX_GESTION"]


def test_gestion_absente_et_12_solde_a_zero_aucun_flux_gestion():
    a = controler_cloture(balance(*COMPTE_12_SOLDE, *BILAN), CONFIG)
    assert codes(a) == ["AUCUN_FLUX_GESTION"]


def test_solde_d_un_centime_n_est_pas_solde():
    # 607 : 100,00 − 99,99 = 0,01 ≠ 0 → mouvementé (aucune tolérance)
    a = controler_cloture(balance(("607", "100.00", "99.99"), *COMPTE_12), CONFIG)
    assert codes(a) == ["SOLDE_COMPTE_12"]


def test_12_avec_un_centime_de_solde_est_detecte():
    # 129 : 0,01 − 0 = 0,01 ≠ 0
    a = controler_cloture(balance(*GESTION, ("129", "0.01", "0")), CONFIG)
    assert codes(a) == ["SOLDE_COMPTE_12"]


@pytest.mark.parametrize(
    "lignes",
    [
        GESTION + BILAN,
        GESTION + COMPTE_12 + BILAN,
        GESTION + COMPTE_12_SOLDE + BILAN,
        GESTION_SOLDEE + COMPTE_12 + BILAN,
        GESTION_SOLDEE + BILAN,
        COMPTE_12 + BILAN,
        BILAN,
        GESTION + [("120", "0", "50"), ("129", "30", "0")],
        GESTION_SOLDEE + [("120", "0", "50"), ("129", "30", "0")],
    ],
    ids=[
        "normal", "gestion+12", "gestion+12_solde", "soldee+12", "soldee", "absente+12",
        "bilan_seul", "gestion+deux_12", "soldee+deux_12",
    ],
)
def test_les_trois_codes_de_cloture_s_excluent_mutuellement(lignes):
    trouves = set(codes(controler_cloture(balance(*lignes), CONFIG))) & CODES_CLOTURE
    assert len(trouves) <= 1
