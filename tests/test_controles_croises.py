"""Tests de controles_croises.

Convention : écart = obtenu − attendu ; conforme si |écart| ≤ 0,01 € (bornes incluses).
- Résultat net : attendu = classe 7 − classe 6 (sur la balance), obtenu = RN des SIG.
- CAF : attendu = CAF soustractive, obtenu = CAF additive.

Les calculs étant exacts, un écart ne peut venir que d'une erreur. Pour tester
les écarts de 0,01 et 0,02, on part des vrais résultats de la petite balance
et on décale volontairement le montant « obtenu » (dataclasses.replace).
"""

from dataclasses import replace
from decimal import Decimal
from pathlib import Path

import pytest

from controle_financier.anomalies import Gravite, creer_anomalie
from controle_financier.caf import calculer_caf
from controle_financier.configuration import charger_configuration
from controle_financier.controles import controles_croises, produits_moins_charges
from controle_financier.sig import calculer_sig
from test_sig import PETITE_BALANCE, construire

CONFIG = charger_configuration(Path(__file__).parent.parent / "config" / "plan_sig.toml").configuration
BALANCE = construire(PETITE_BALANCE)
SIG = calculer_sig(BALANCE, CONFIG)
CAF = calculer_caf(BALANCE, CONFIG)


def decaler_resultat_net(resultat_sig, decalage):
    """Copie des SIG avec un résultat net décalé de `decalage` (erreur simulée)."""
    rn = resultat_sig.sig["resultat_net"]
    sig = dict(resultat_sig.sig, resultat_net=replace(rn, montant=rn.montant + Decimal(decalage)))
    return replace(resultat_sig, sig=sig)


def decaler_caf_additive(resultat_caf, decalage):
    add = resultat_caf.caf["additive"]
    caf = dict(resultat_caf.caf, additive=replace(add, montant=add.montant + Decimal(decalage)))
    return replace(resultat_caf, caf=caf)


def par_code(resultat):
    return {c.code: c for c in resultat.controles}


# --------------------------------------------------------------------------
# Cas conforme (petite balance)
# --------------------------------------------------------------------------


def test_produits_moins_charges_calcule_sur_la_balance():
    # 137 000 − 124 700 = 12 300 (calcul détaillé en tête de test_sig.py)
    assert produits_moins_charges(BALANCE, CONFIG) == Decimal("12300")


def test_petite_balance_deux_controles_conformes():
    r = controles_croises(BALANCE, CONFIG, SIG, CAF)
    assert r.anomalies == ()
    c = par_code(r)
    assert (c["resultat_net"].statut, c["resultat_net"].conforme) == ("conforme", True)
    assert (c["caf"].statut, c["caf"].conforme) == ("conforme", True)


def test_controle_resultat_net_attendu_obtenu_ecart():
    c = par_code(controles_croises(BALANCE, CONFIG, SIG, CAF))["resultat_net"]
    assert (c.attendu, c.obtenu, c.ecart) == (Decimal("12300"), Decimal("12300"), Decimal("0"))


def test_controle_caf_attendu_obtenu_ecart():
    c = par_code(controles_croises(BALANCE, CONFIG, SIG, CAF))["caf"]
    assert (c.attendu, c.obtenu, c.ecart) == (Decimal("14500"), Decimal("14500"), Decimal("0"))


def test_controle_en_perte_conforme():
    from test_sig import remplacer

    b = construire(remplacer(remplacer(PETITE_BALANCE, "641", debit="50000"), "512", debit="2300"))
    r = controles_croises(b, CONFIG, calculer_sig(b, CONFIG), calculer_caf(b, CONFIG))
    c = par_code(r)
    # RN −7 700 ; CAF −5 500 (calculs en tête de test_sig.py et test_caf.py)
    assert (c["resultat_net"].attendu, c["resultat_net"].conforme) == (Decimal("-7700"), True)
    assert (c["caf"].attendu, c["caf"].conforme) == (Decimal("-5500"), True)


# --------------------------------------------------------------------------
# Écart de 0,01 : conforme ; écart de 0,02 : non conforme
# --------------------------------------------------------------------------


@pytest.mark.parametrize("decalage", ["0.01", "-0.01"])
def test_resultat_net_ecart_d_un_centime_conforme(decalage):
    # obtenu = 12 300 ± 0,01 ; écart = obtenu − 12 300 = ±0,01 ≤ 0,01
    r = controles_croises(BALANCE, CONFIG, decaler_resultat_net(SIG, decalage), CAF)
    c = par_code(r)["resultat_net"]
    assert (c.ecart, c.conforme, c.statut) == (Decimal(decalage), True, "conforme")
    assert r.anomalies == ()


@pytest.mark.parametrize("decalage", ["0.02", "-0.02"])
def test_resultat_net_ecart_de_deux_centimes_non_conforme(decalage):
    # obtenu = 12 300 ± 0,02 ; écart = ±0,02 > 0,01
    r = controles_croises(BALANCE, CONFIG, decaler_resultat_net(SIG, decalage), CAF)
    c = par_code(r)["resultat_net"]
    assert (c.ecart, c.conforme, c.statut) == (Decimal(decalage), False, "non_conforme")
    assert [a.code for a in r.anomalies] == ["ECART_CONTROLE_CROISE"]
    a = r.anomalies[0]
    assert a.gravite is Gravite.BLOQUANTE
    assert (a.attendu, a.obtenu, a.ecart) == (Decimal("12300"), Decimal("12300") + Decimal(decalage), Decimal(decalage))


def test_caf_ecart_d_un_centime_conforme():
    # obtenu (additive) = 14 500,01 ; attendu (soustractive) = 14 500 ; écart = +0,01
    r = controles_croises(BALANCE, CONFIG, SIG, decaler_caf_additive(CAF, "0.01"))
    c = par_code(r)["caf"]
    assert (c.ecart, c.conforme) == (Decimal("0.01"), True)
    assert r.anomalies == ()


def test_caf_ecart_de_deux_centimes_non_conforme():
    # obtenu = 14 499,98 ; écart = 14 499,98 − 14 500 = −0,02
    r = controles_croises(BALANCE, CONFIG, SIG, decaler_caf_additive(CAF, "-0.02"))
    c = par_code(r)["caf"]
    assert (c.ecart, c.conforme, c.statut) == (Decimal("-0.02"), False, "non_conforme")
    assert [a.code for a in r.anomalies] == ["ECART_CONTROLE_CROISE"]
    assert "CAF" in r.anomalies[0].message


def test_un_controle_non_conforme_n_affecte_pas_l_autre():
    r = controles_croises(BALANCE, CONFIG, decaler_resultat_net(SIG, "5"), CAF)
    c = par_code(r)
    assert (c["resultat_net"].conforme, c["caf"].conforme) == (False, True)


# --------------------------------------------------------------------------
# Balance partielle : contrôles non exécutés
# --------------------------------------------------------------------------


def test_balance_partielle_controles_non_executes():
    b = construire(PETITE_BALANCE, lignes_exclues=1)
    r = controles_croises(b, CONFIG, calculer_sig(b, CONFIG), calculer_caf(b, CONFIG))
    assert r.anomalies == ()
    for c in r.controles:
        assert c.statut == "non_execute"
        assert (c.attendu, c.obtenu, c.ecart, c.conforme) == (None, None, None, None)


# --------------------------------------------------------------------------
# Anomalie bloquante existante : non concluant
# --------------------------------------------------------------------------


def test_anomalie_bloquante_existante_rend_les_controles_non_concluants():
    # Un 600 non classé (bloquant) : il compte dans classe 7 − classe 6 (attendu
    # 12 300 − 320 = 11 980) mais pas dans le RN des SIG (12 300) → écart +320,
    # expliqué par l'anomalie : pas de ECART_CONTROLE_CROISE, conforme = None.
    b = construire(PETITE_BALANCE + [("600", "Compte inconnu", "320", "0")])
    sig = calculer_sig(b, CONFIG)
    r = controles_croises(b, CONFIG, sig, calculer_caf(b, CONFIG), anomalies_precedentes=sig.anomalies)
    c = par_code(r)["resultat_net"]
    assert (c.statut, c.conforme) == ("non_concluant", None)
    assert (c.attendu, c.obtenu, c.ecart) == (Decimal("11980"), Decimal("12300"), Decimal("320"))
    assert r.anomalies == ()


def test_avertissement_existant_ne_rend_pas_non_concluant():
    avert = (creer_anomalie("SOLDE_ANORMAL", "Vérifiez."),)
    r = controles_croises(BALANCE, CONFIG, SIG, CAF, anomalies_precedentes=avert)
    assert {c.statut for c in r.controles} == {"conforme"}


# --------------------------------------------------------------------------
# Format JSON
# --------------------------------------------------------------------------


def test_format_json_d_un_controle():
    d = par_code(controles_croises(BALANCE, CONFIG, SIG, CAF))["caf"].vers_dict()
    assert d == {
        "code": "caf",
        "libelle": "CAF additive = CAF soustractive",
        "statut": "conforme",
        "attendu": "14500.00",
        "obtenu": "14500.00",
        "ecart": "0.00",
        "conforme": True,
    }


def test_format_json_controle_non_execute_a_null():
    b = construire(PETITE_BALANCE, lignes_exclues=1)
    r = controles_croises(b, CONFIG, calculer_sig(b, CONFIG), calculer_caf(b, CONFIG))
    d = r.controles[0].vers_dict()
    assert (d["statut"], d["attendu"], d["ecart"], d["conforme"]) == ("non_execute", None, None, None)
