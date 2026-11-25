"""Tests de calculer_caf sur la petite balance de test_sig.py.

=============================================================================
CALCUL À LA MAIN — PETITE BALANCE (SIG validés : EBE 17 700, RN 12 300)
=============================================================================

MÉTHODE SOUSTRACTIVE (à partir de l'EBE) — formule [caf.soustractive]
   EBE                                                         17 700
 + transferts de charges d'exploitation (791)                 +   600
 + autres produits de gestion courante (758)                  +   200
 − autres charges de gestion courante (651)                   −   400
 + quote-part de bénéfice en commun (755)                     +     0
 − quote-part de perte en commun (655)                        −     0
 + produits financiers (762)                                  +   900
 + transferts de charges financières (796)                    +     0
 − charges financières (661)                                  − 1 200
 + produits exceptionnels encaissables (771, 772, 778)        +     0
 + transferts de charges exceptionnelles (797)                +     0
 − charges exceptionnelles décaissables                       −   300
     (le 300 est un 671 dans la petite balance ; un 678 serait traité pareil :
      charge décaissable. Ce n'est PAS un 687, qui serait une dotation,
      charge calculée exclue de la CAF soustractive.)
 − participation des salariés (691)                           −     0
 − impôts sur les bénéfices (695)                             − 3 000
 = CAF soustractive
   17 700 + 600 = 18 300 ; + 200 = 18 500 ; − 400 = 18 100 ; + 900 = 19 000 ;
   − 1 200 = 17 800 ; − 300 = 17 500 ; − 3 000 = 14 500
   CAF soustractive = 14 500

   NON pris en compte (non encaissables / non décaissables) :
   781 reprises (800), 6811 dotations (5 000), 775 produit de cession (5 000),
   777 QP subventions (1 000), 675 VNC des actifs cédés (4 000).

MÉTHODE ADDITIVE (à partir du résultat net) — formule [caf.additive]
   Résultat net                                                12 300
 + dotations d'exploitation (6811)                            + 5 000
 + dotations financières (686)                                +     0
 + dotations exceptionnelles (687)                            +     0
 − reprises d'exploitation (781)                              −   800
 − reprises financières (786)                                 −     0
 − reprises exceptionnelles (787)                             −     0
 + VNC des éléments d'actif cédés (675)                       + 4 000
 − produits des cessions d'éléments d'actif (775)             − 5 000
 − quote-part des subventions d'investissement (777)          − 1 000
 = CAF additive
   12 300 + 5 000 = 17 300 ; − 800 = 16 500 ; + 4 000 = 20 500 ;
   − 5 000 = 15 500 ; − 1 000 = 14 500
   CAF additive = 14 500

CONTRÔLE : 14 500 − 14 500 = 0 ≤ 0,01 → les deux méthodes concordent.

VARIANTE EN PERTE (641 = 50 000, soit +20 000 de charges de personnel, décaissables)
   Soustractive : EBE −2 300 → −2 300 + 600 + 200 − 400 + 900 − 1 200 − 300 − 3 000 = −5 500
   Additive     : RN −7 700 → −7 700 + 5 000 − 800 + 4 000 − 5 000 − 1 000 = −5 500
   CAF = −5 500 (insuffisance d'autofinancement) ; écart 0.

VARIANTE 6096 CRÉDITEUR DE 500 (voir test_sig.py : EBE 18 200, RN 12 800)
   Le RRR obtenu est encaissable (il diminue une charge décaissable) :
   Soustractive : 18 200 + 600 + 200 − 400 + 900 − 1 200 − 300 − 3 000 = 15 000
   Additive     : 12 800 + 5 000 − 800 + 4 000 − 5 000 − 1 000 = 15 000
=============================================================================
"""

from decimal import Decimal
from pathlib import Path

import pytest

from controle_financier.caf import calculer_caf
from controle_financier.configuration import charger_configuration
from controle_financier.montants import ecart_acceptable
from test_sig import PETITE_BALANCE, VARIANTE_6096, construire, remplacer

CONFIG = charger_configuration(Path(__file__).parent.parent / "config" / "plan_sig.toml").configuration


@pytest.fixture(scope="module")
def resultat():
    return calculer_caf(construire(PETITE_BALANCE), CONFIG)


@pytest.fixture(scope="module")
def resultat_perte():
    lignes = remplacer(remplacer(PETITE_BALANCE, "641", debit="50000"), "512", debit="2300")
    return calculer_caf(construire(lignes), CONFIG)


# --------------------------------------------------------------------------
# Petite balance bénéficiaire
# --------------------------------------------------------------------------


def test_caf_soustractive_egale_au_calcul_a_la_main(resultat):
    assert resultat.caf["soustractive"].montant == Decimal("14500")


def test_caf_additive_egale_au_calcul_a_la_main(resultat):
    assert resultat.caf["additive"].montant == Decimal("14500")


def test_caf_additive_et_soustractive_concordent_a_un_centime_pres(resultat):
    assert ecart_acceptable(resultat.caf["soustractive"].montant, resultat.caf["additive"].montant)


def test_methodes_de_caf_dans_l_ordre(resultat):
    assert list(resultat.caf) == ["soustractive", "additive"]


def test_caf_soustractive_part_de_l_ebe(resultat):
    premiere = resultat.caf["soustractive"].composantes[0]
    assert (premiere.element, premiere.signe, premiere.montant) == (
        "excedent_brut_exploitation", 1, Decimal("17700"),
    )


def test_caf_additive_part_du_resultat_net(resultat):
    premiere = resultat.caf["additive"].composantes[0]
    assert (premiere.element, premiere.signe, premiere.montant) == ("resultat_net", 1, Decimal("12300"))


def test_caf_additive_composantes_du_calcul_a_la_main(resultat):
    non_nulles = [(c.element, c.signe, c.montant) for c in resultat.caf["additive"].composantes if c.montant != 0]
    assert non_nulles == [
        ("resultat_net", 1, Decimal("12300")),
        ("dotations_exploitation", 1, Decimal("5000")),
        ("reprises_exploitation", -1, Decimal("800")),
        ("valeur_comptable_actifs_cedes", 1, Decimal("4000")),
        ("produits_cession_actifs", -1, Decimal("5000")),
        ("quote_part_subventions_investissement", -1, Decimal("1000")),
    ]


def test_caf_soustractive_charge_exceptionnelle_671_deduite(resultat):
    c = [x for x in resultat.caf["soustractive"].composantes if x.element == "charges_exceptionnelles_decaissables"]
    assert [(x.signe, x.montant) for x in c] == [(-1, Decimal("300"))]


def contributions_nettes(formule):
    r = {}
    for d in formule.comptes:
        r[d.numero_compte] = r.get(d.numero_compte, Decimal("0")) + d.contribution
    return {k: v for k, v in r.items() if v != 0}


def test_caf_soustractive_exclut_les_elements_calcules(resultat):
    # Les comptes non encaissables / non décaissables n'ont AUCUNE contribution nette.
    nettes = contributions_nettes(resultat.caf["soustractive"])
    for compte in ("781", "6811", "775", "777", "675"):
        assert compte not in nettes, compte


@pytest.mark.parametrize("methode", ["soustractive", "additive"])
def test_somme_des_contributions_par_compte_egale_la_caf(resultat, methode):
    f = resultat.caf[methode]
    assert sum((d.contribution for d in f.comptes), Decimal("0")) == f.montant


def test_contributions_nettes_par_compte_identiques_dans_les_deux_methodes(resultat):
    # Plus fort que l'égalité des totaux : chaque compte apporte la même chose aux deux CAF.
    assert contributions_nettes(resultat.caf["soustractive"]) == contributions_nettes(resultat.caf["additive"])


def test_caf_calculee(resultat):
    assert resultat.calcule


# --------------------------------------------------------------------------
# Entreprise en perte
# --------------------------------------------------------------------------


def test_caf_en_perte_soustractive(resultat_perte):
    assert resultat_perte.caf["soustractive"].montant == Decimal("-5500")


def test_caf_en_perte_additive(resultat_perte):
    assert resultat_perte.caf["additive"].montant == Decimal("-5500")


def test_caf_en_perte_les_deux_methodes_concordent(resultat_perte):
    assert ecart_acceptable(resultat_perte.caf["soustractive"].montant, resultat_perte.caf["additive"].montant)


# --------------------------------------------------------------------------
# Variante 6096 créditeur de 500
# --------------------------------------------------------------------------


@pytest.mark.parametrize("methode", ["soustractive", "additive"])
def test_variante_6096_caf_15000_par_les_deux_methodes(methode):
    r = calculer_caf(construire(VARIANTE_6096), CONFIG)
    assert r.caf[methode].montant == Decimal("15000")


# --------------------------------------------------------------------------
# Balance incomplète, déterminisme
# --------------------------------------------------------------------------


def test_balance_partielle_calcule_faux_et_caf_none():
    r = calculer_caf(construire(PETITE_BALANCE, lignes_exclues=1), CONFIG)
    assert r.calcule is False
    assert r.caf is None


def test_caf_deterministe():
    b = construire(PETITE_BALANCE)
    assert calculer_caf(b, CONFIG) == calculer_caf(b, CONFIG)
