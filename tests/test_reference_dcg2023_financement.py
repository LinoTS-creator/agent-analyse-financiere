"""Tableau de financement, partie 1, validé sur le sujet DCG 2023, UE6, cas MARINE SERVICES (2022).

Sources : document 5 (opérations de 2022), document 6 (tableau de financement) et question 4 du
corrigé officiel (distributions, remboursements, autres capitaux propres).
Balances : tests/donnees/dcg2023_marine_services.csv (2022) et dcg2023_marine_services_2021.csv.
Informations : tests/donnees/dcg2023_marine_services_informations.toml.

Ce qui vient des balances (validé de façon indépendante) : CAF, augmentation de capital, autres
capitaux propres, distributions, remboursements, et la variation du FR des bilans fonctionnels.
Ce qui vient du fichier d'informations, recopié du sujet (documents 5 et 6) : nouveaux emprunts,
acquisitions, cessions. Ces lignes-là ne sont donc pas une validation indépendante ; elles le
deviennent par le contrôle de la variation du FR.

Acquisitions corporelles « non vérifiables » : le sujet ne donne pas la valeur brute des
immobilisations corporelles cédées. Variation brute = 780 000 − 645 000 = 135 000 ; pour retrouver
202 000 d'acquisitions, il faudrait 67 000 de valeur brute cédée. Or les amortissements des biens
cédés valent 155 000 (dotations) − 95 000 (variation des amortissements : 460 000 − 365 000)
= 60 000, et la valeur comptable cédée 5 000 : 65 000 au plus. Écart de 2 000 € inexpliqué par le
sujet ; plutôt que de déduire 67 000 de l'attendu, le contrôle est « non vérifiable ».
"""

from decimal import Decimal
from pathlib import Path

import pytest

from controle_financier.sortie import analyser

RACINE = Path(__file__).parent.parent
DONNEES = RACINE / "tests" / "donnees"
CONFIG = RACINE / "config" / "plan_sig.toml"
REGLES = RACINE / "config" / "diagnostic.toml"
DATE = "2026-12-04T10:00:00+01:00"
TOLERANCE = Decimal("0.01")


def egal(obtenu, attendu):
    """écart = obtenu − attendu, toléré à 0,01 €."""
    return abs(Decimal(obtenu) - Decimal(attendu)) <= TOLERANCE


@pytest.fixture(scope="module")
def r():
    return analyser(DONNEES / "dcg2023_marine_services.csv", CONFIG, DATE, REGLES,
                    fichier_precedent=DONNEES / "dcg2023_marine_services_2021.csv",
                    fichier_informations=DONNEES / "dcg2023_marine_services_informations.toml")


@pytest.fixture(scope="module")
def t(r):
    return r["tableau_financement"]


def lignes(t):
    p = t["partie_1"]
    return {x["code"]: x for x in p["emplois"] + p["ressources"]}


def test_tableau_calcule_sans_anomalie(r, t):
    assert (t["calcule"], t["raison"], t["statut"], t["message"]) == (True, None, "conforme", None)
    assert r["statut_global"] == "ok" and r["anomalies"] == []


# ==========================================================================
# Document 6, partie 1
# ==========================================================================
DOCUMENT_6 = {
    # emplois
    "distributions": "20000",
    "acquisitions_incorporelles": "45000",
    "acquisitions_corporelles": "202000",
    "acquisitions_financieres": "13500",
    "charges_a_repartir": "0",
    "reduction_capitaux_propres": "0",
    "remboursements_dettes_financieres": "90000",
    # ressources
    "caf": "199200",
    "cessions_incorporelles": "0",
    "cessions_corporelles": "12800",
    "cessions_financieres": "7500",
    "augmentation_capital": "50000",
    "augmentation_autres_capitaux_propres": "90000",
    "augmentation_dettes_financieres": "360000",
}


@pytest.mark.parametrize("code, attendu", DOCUMENT_6.items())
def test_lignes_du_document_6(t, code, attendu):
    assert egal(lignes(t)[code]["montant"], attendu)


def test_totaux_et_variation_du_fr(t):
    # Emplois : 20 000 + 45 000 + 202 000 + 13 500 + 90 000 = 370 500
    # Ressources : 199 200 + 12 800 + 7 500 + 50 000 + 90 000 + 360 000 = 719 500
    # Variation du FR : 719 500 − 370 500 = 349 000 (ressource nette)
    p = t["partie_1"]
    assert egal(p["total_emplois"], "370500")
    assert egal(p["total_ressources"], "719500")
    assert egal(p["variation_fr"], "349000") and p["sens_variation_fr"] == "ressource_nette"


def test_variation_du_fr_identique_aux_bilans(r, t):
    # FR 2022 = 1 011 000 (corrigé, question 2) ; FR 2021 = 662 000 (calcul à la main,
    # tests/test_reference_dcg2023_comparaison.py) ; 1 011 000 − 662 000 = 349 000.
    c = next(x for x in t["controles"] if x["code"] == "variation_fr")
    assert c["statut"] == "conforme"
    assert egal(c["attendu"], "349000") and egal(c["obtenu"], "349000") and egal(c["ecart"], "0")
    assert egal(r["bilan_fonctionnel"]["fr"], "1011000")
    assert egal(r["exercice_precedent"]["bilan_fonctionnel"]["fr"], "662000")


# ==========================================================================
# Question 4 du corrigé : les trois montants retrouvés à partir des balances
# ==========================================================================


def test_distributions_du_corrige(t):
    # Corrigé : 33 000 − (14 000 + 90 000 + 22 000 − 12 000 − 80 000 − 22 000) − (13 000 − 12 000) = 20 000
    x = lignes(t)["distributions"]
    assert x["source"] == "balances_et_informations"
    assert [d["montant"] for d in x["detail"]] == [
        "33000.00",                  # résultat 2021
        "126000.00", "114000.00",    # réserves 2022 (14 000 + 90 000 + 22 000) et 2021 (12 000 + 80 000 + 22 000)
        "13000.00", "12000.00",      # report à nouveau
        "0.00", "0.00",              # résultat en instance d'affectation (12)
        "0.00",                      # incorporations de réserves
    ]
    assert egal(x["montant"], "20000")


def test_remboursements_du_corrige(t):
    # Corrigé : dettes financières stables 2021 = 807 600 − 304 000 − 8 600 = 495 000 ;
    # 2022 = 1 077 000 − 300 000 − 12 000 = 765 000 ; 765 000 − 360 000 − 495 000 = −90 000 → 90 000.
    x = lignes(t)["remboursements_dettes_financieres"]
    assert [d["montant"] for d in x["detail"]] == ["495000.00", "360000.00", "765000.00"]
    assert egal(x["montant"], "90000")


def test_autres_capitaux_propres_du_corrige(t):
    # Corrigé : nouvelle subvention 80 000 au bilan + quote-part virée au résultat 10 000 = 90 000.
    x = lignes(t)["augmentation_autres_capitaux_propres"]
    assert [d["montant"] for d in x["detail"]] == ["80000.00", "0.00", "10000.00"]
    assert egal(x["montant"], "90000")


def test_augmentation_de_capital(t):
    # (250 000 + 20 000 − 50 000 non appelé) − 170 000 = 50 000 (document 6)
    x = lignes(t)["augmentation_capital"]
    assert [d["montant"] for d in x["detail"]] == ["220000.00", "170000.00", "0.00"]
    assert egal(x["montant"], "50000")


# ==========================================================================
# Contrôles
# ==========================================================================


def test_controles_sur_le_sujet(t):
    c = {x["code"]: x for x in t["controles"]}
    # Prix de cession 0 + 12 800 ≤ 775 (12 800)
    assert (c["prix_cession_775"]["statut"], c["prix_cession_775"]["attendu"]) == ("conforme", "12800.00")
    # Incorporelles : 165 000 − 120 000 = 45 000 = 45 000 − 0
    assert (c["acquisitions_incorporelles"]["statut"], c["acquisitions_incorporelles"]["attendu"]) == \
        ("conforme", "45000.00")
    # Financières : (15 000 + 11 000) − (5 000 + 15 000) = 6 000 = 13 500 − 7 500
    assert (c["acquisitions_financieres"]["statut"], c["acquisitions_financieres"]["attendu"]) == \
        ("conforme", "6000.00")
    # Corporelles : variation brute 135 000 ; valeur brute cédée absente du sujet (écart de 2 000 €, en-tête)
    assert (c["acquisitions_corporelles"]["statut"], c["acquisitions_corporelles"]["attendu"]) == \
        ("non_verifiable", "135000.00")
    # Dividendes du document 6 (20 000) = distributions déduites des balances
    assert c["dividendes"]["statut"] == "conforme"
    assert c["remboursements"]["statut"] == "conforme"


# ==========================================================================
# Partie 2 (lot F2) : document 6, avec les conventions du sujet
# ==========================================================================
# Conventions du sujet (configuration_du_sujet, tests/test_reference_dcg2023.py) : VMP hors
# exploitation, écarts de conversion actif et passif en exploitation ; plus les effets escomptés
# non échus du document 5 (20 000 en 2022, 0 en 2021), donnés par le fichier d'informations.
#
# A exploitation
#   stocks (brut)       (5 000 + 5 000 + 700 000) − (5 000 + 5 000 + 630 000) = 70 000       besoin
#   avances versées     9 000 − 5 000 = 4 000                                                besoin
#   créances            clients 853 000 − 643 000 = 210 000 ; charges constatées d'avance
#                       8 000 − 7 000 = 1 000 ; écarts de conversion actif +30 000 ;
#                       effets escomptés +20 000                          = 261 000          besoin
#   avances reçues      12 000 − 0 = 12 000                                                  dégagement
#   dettes              fournisseurs 187 000 − 221 400 = −34 400 ; fiscales et sociales
#                       140 000 − 120 000 = +20 000 ; produits constatés d'avance +1 000 ;
#                       écarts de conversion passif +45 000               = 31 600           dégagement
#   A = (12 000 + 31 600) − (70 000 + 4 000 + 261 000) = 43 600 − 335 000 = −291 400
# B hors exploitation
#   autres débiteurs    créances diverses 10 000 − 20 000 = −10 000 ; capital appelé non versé
#                       +20 000 ; VMP 11 000 − 2 000 = +9 000             = 19 000           besoin
#   autres créditeurs   fournisseurs d'immobilisations 2 000 − 7 000 = −5 000 ; impôt sur les
#                       bénéfices 5 000 − 16 000 = −11 000 ; intérêts courus 12 000 − 8 600
#                       = +3 400                                          = −12 600          besoin 12 600
#   B = 0 − 31 600 = −31 600
# C trésorerie
#   disponibilités      66 000 − 24 000 = 42 000                                             besoin
#   concours bancaires  (300 000 + 20 000) − 304 000 = 16 000                                dégagement
#   C = 16 000 − 42 000 = −26 000
# A + B + C = −349 000 = −variation du FR.
from test_reference_dcg2023 import configuration_du_sujet  # noqa: E402

DOCUMENT_6_PARTIE_2 = {
    "exploitation": ({"stocks": ("70000", "0"), "avances_versees": ("4000", "0"),
                      "creances_exploitation": ("261000", "0"), "avances_recues": ("0", "12000"),
                      "dettes_exploitation": ("0", "31600")}, "335000", "43600", "-291400"),
    "hors_exploitation": ({"autres_debiteurs": ("19000", "0"), "autres_crediteurs": ("12600", "0")},
                          "31600", "0", "-31600"),
    "tresorerie": ({"disponibilites": ("42000", "0"), "concours_bancaires": ("0", "16000")},
                   "42000", "16000", "-26000"),
}


@pytest.fixture(scope="module")
def r_sujet(tmp_path_factory):
    config = configuration_du_sujet(tmp_path_factory.mktemp("config_sujet"))
    return analyser(DONNEES / "dcg2023_marine_services.csv", config, DATE, REGLES,
                    fichier_precedent=DONNEES / "dcg2023_marine_services_2021.csv",
                    fichier_informations=DONNEES / "dcg2023_marine_services_informations.toml")


@pytest.mark.parametrize("groupe", DOCUMENT_6_PARTIE_2)
def test_partie_2_du_document_6(r_sujet, groupe):
    lignes_attendues, besoins, degagements, solde = DOCUMENT_6_PARTIE_2[groupe]
    g = next(x for x in r_sujet["tableau_financement"]["partie_2"]["groupes"] if x["code"] == groupe)
    obtenues = {x["code"]: (x["besoin"], x["degagement"]) for x in g["lignes"]}
    assert set(obtenues) == set(lignes_attendues)
    for code, (besoin, degagement) in lignes_attendues.items():
        assert egal(obtenues[code][0], besoin) and egal(obtenues[code][1], degagement), code
    assert egal(g["total_besoins"], besoins) and egal(g["total_degagements"], degagements)
    assert egal(g["solde"], solde)


def test_partie_2_total_egal_a_moins_la_variation_du_fr(r_sujet):
    t = r_sujet["tableau_financement"]
    assert egal(t["partie_2"]["total"], "-349000")
    assert egal(t["partie_1"]["variation_fr"], "349000")
    c = {x["code"]: x for x in t["controles"]}
    assert c["partie_2"]["statut"] == c["variation_fr"]["statut"] == "conforme"
    assert t["statut"] == "conforme"
    assert r_sujet["statut_global"] == "ok" and r_sujet["anomalies"] == []


def test_bilan_avec_conventions_et_effets_escomptes_egal_au_corrige(r_sujet):
    # Corrigé, question 2 : FRNG 1 011 000 ; BFRE 1 630 000 − 387 000 = 1 243 000 ;
    # BFRHE 41 000 − 19 000 = 22 000 ; TN 66 000 − 320 000 = −254 000 (par les deux calculs).
    # Avant les effets escomptés : BFRE 1 223 000 et TN −234 000 (tests/test_reference_dcg2023.py).
    b = r_sujet["bilan_fonctionnel"]
    assert egal(b["fr"], "1011000")
    assert egal(b["bfre"], "1243000")
    assert egal(b["bfrhe"], "22000")
    assert egal(b["tresorerie_nette"]["par_fr_moins_bfr"], "-254000")
    assert egal(b["tresorerie_nette"]["par_tresorerie_active_moins_passive"], "-254000")


def test_partie_2_avec_notre_configuration_boucle_aussi(t):
    # Avec notre configuration (VMP en trésorerie, écarts de conversion hors exploitation), les
    # lignes diffèrent du document 6, mais A + B + C vaut toujours −349 000.
    assert egal(t["partie_2"]["total"], "-349000")
    assert next(x for x in t["controles"] if x["code"] == "partie_2")["statut"] == "conforme"


# ==========================================================================
# Délai clients avec les effets escomptés (méthode DCG)
# ==========================================================================


def test_delai_clients_avec_effets_escomptes(r):
    # (853 000 + 20 000) ÷ (2 318 200 × 1,2) × 360 = 873 000 ÷ 2 781 840 × 360 = 112,979… → 112,98 jours
    x = r["ratios"]["delai_clients"]
    assert (x["numerateur"], x["denominateur"], x["valeur"]) == ("873000.00", "2781840.00", "112.98")
    assert "effets escomptés non échus (information complémentaire)" in x["formule"]


def test_delai_clients_sans_fichier_d_informations_inchange():
    # 853 000 ÷ 2 781 840 × 360 = 110,388… → 110,39 jours (tests/test_reference_dcg2023.py)
    x = analyser(DONNEES / "dcg2023_marine_services.csv", CONFIG, DATE, REGLES)["ratios"]["delai_clients"]
    assert (x["numerateur"], x["valeur"]) == ("853000.00", "110.39")
    assert x["formule"] == "clients débiteurs ÷ (CA × (1 + 0.20)) × 360"
