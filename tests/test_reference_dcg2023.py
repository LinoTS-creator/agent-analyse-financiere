"""Validation de la configuration sur un sujet officiel : DCG 2023, UE6 (finance d'entreprise),
cas MARINE SERVICES, dossier 1.

Source : sujet DCG 2023 UE6, documents 1 à 6 (bilan, compte de résultat, SIG, ratios, bilan
fonctionnel, CAF), et corrigé officiel de la session 2023.

La balance tests/donnees/dcg2023_marine_services.csv a été reconstituée à partir du bilan et des
SIG du sujet : 81 comptes, équilibrée à 5 326 000 €, résultat 12 000 €.

Chaque attendu ci-dessous vient du sujet ou du corrigé ; le calcul à la main est écrit à côté.
Trois conventions du sujet diffèrent de notre configuration (voir la dernière partie).
"""

import re
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

import pytest

from controle_financier.sortie import analyser

RACINE = Path(__file__).parent.parent
BALANCE = RACINE / "tests" / "donnees" / "dcg2023_marine_services.csv"
CONFIG = RACINE / "config" / "plan_sig.toml"
REGLES = RACINE / "config" / "diagnostic.toml"
DATE = "2026-12-03T10:00:00+01:00"
TOLERANCE = Decimal("0.01")


def d(texte):
    return Decimal(texte)


def egal(obtenu, attendu):
    """écart = obtenu − attendu, toléré à 0,01 €."""
    return abs(d(obtenu) - d(attendu)) <= TOLERANCE


@pytest.fixture(scope="module")
def r():
    return analyser(BALANCE, CONFIG, DATE, REGLES)


# ==========================================================================
# Balance
# ==========================================================================


def test_balance_equilibree_sans_anomalie_bloquante(r):
    e = r["equilibre"]
    assert (e["total_debit"], e["total_credit"], e["ecart"]) == ("5326000.00", "5326000.00", "0.00")
    assert e["nombre_lignes"] == 81 and e["equilibree"] is True
    assert r["statut_global"] == "ok" and r["anomalies"] == []


# ==========================================================================
# SIG (document 3 du sujet)
# ==========================================================================
# Marge commerciale = 707 − (607 + 6037) = 1 930 000 − (945 000 − 70 000)         = 1 055 000
# Production        = 701 + 72 = 388 200 + 25 000 (pas de 713)                    =   413 200
# VA = 1 055 000 + 413 200 − (601 30 000 + 606 69 000 + 613 150 000 + 624 150 000)
#    = 1 468 200 − 399 000                                                          = 1 069 200
# EBE = VA + 74 52 000 − 635 50 000 − 641 520 000 − 645 235 000                    =   316 200
# RE  = EBE + 781 10 000 + 791 35 000 + 75 50 000 − 6811 155 000 − 6815 5 000 − 65 55 000
#     = 316 200 + 95 000 − 215 000                                                  =   196 200
# RF  = 762 2 500 + 767 1 500 − 661 140 000 − 686 32 000                           =  −168 000
# RCAI = 196 200 − 168 000                                                          =    28 200
# RExc = 771 3 000 + 775 12 800 + 777 10 000 + 787 10 000 − 671 4 500 − 675 5 000 − 687 33 000
#      = 35 800 − 42 500                                                            =    −6 700
# RN = 28 200 − 6 700 − 695 9 500                                                   =    12 000

SIG_ATTENDUS = {
    "marge_commerciale": "1055000",
    "production_exercice": "413200",
    "valeur_ajoutee": "1069200",
    "excedent_brut_exploitation": "316200",
    "resultat_exploitation": "196200",
    "resultat_financier": "-168000",
    "resultat_courant_avant_impot": "28200",
    "resultat_exceptionnel": "-6700",
    "resultat_net": "12000",
}


@pytest.mark.parametrize("code, attendu", SIG_ATTENDUS.items())
def test_sig_du_sujet(r, code, attendu):
    assert egal(r["sig"][code]["montant"], attendu), (code, r["sig"][code]["montant"], attendu)


# ==========================================================================
# CAF (document 6 du sujet) : 199 200 par les deux méthodes
# ==========================================================================
# Additive : RN 12 000 + dotations (6811 155 000 + 6815 5 000 + 686 32 000 + 687 33 000)
#            + VNC cédée 675 5 000 − reprises (781 10 000 + 787 10 000)
#            − cessions 775 12 800 − quote-part de subventions 777 10 000
#          = 12 000 + 230 000 − 42 800                                              =   199 200
# Soustractive : EBE 316 200 + 791 35 000 + 75 50 000 − 65 55 000
#                + produits financiers encaissables (762 2 500 + 767 1 500) − 661 140 000
#                + 771 3 000 − 671 4 500 − 695 9 500                                =   199 200


def test_caf_du_sujet_par_les_deux_methodes(r):
    assert egal(r["caf"]["additive"]["montant"], "199200")
    assert egal(r["caf"]["soustractive"]["montant"], "199200")


# ==========================================================================
# Ratios (document 4 du sujet, qui arrondit à 0,1 point)
# ==========================================================================
# CA = 707 1 930 000 + 701 388 200 = 2 318 200
# Taux de marge commerciale = 1 055 000 ÷ 1 930 000 = 54,663… %  → 54,66 % (sujet : 54,7 %)
# Taux d'EBE               =   316 200 ÷ 2 318 200 = 13,639… %  → 13,64 % (sujet : 13,6 %)
# Rentabilité nette        =    12 000 ÷ 2 318 200 =  0,517… %  →  0,52 % (sujet :  0,5 %)


@pytest.mark.parametrize("code, attendu, sujet", [
    ("taux_marge_commerciale", "54.66", "54.7"),
    ("taux_ebe", "13.64", "13.6"),
    ("rentabilite_nette", "0.52", "0.5"),
])
def test_ratios_du_sujet(r, code, attendu, sujet):
    valeur = r["ratios"][code]["valeur"]
    assert valeur == attendu
    assert d(valeur).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP) == d(sujet)


# ==========================================================================
# Bilan fonctionnel, configuration officielle du projet
# ==========================================================================
# Ressources stables = CP 630 000 + résultat 12 000 + amortissements et dépréciations 510 000
#                      + provisions 65 000 + dettes financières 765 000              = 1 982 000
#   (CP = 250 000 + 20 000 + 50 000 + 14 000 + 90 000 + 22 000 − 109 50 000 + 13 000
#         + 80 000 + 145 141 000 = 630 000 ;
#    amortissements et dépréciations = 50 000 + 20 000 + 50 000 + 340 000 + 397 40 000 + 491 10 000)
# Emplois stables = incorporelles 165 000 + corporelles 780 000 + financières 26 000 = 971 000
# FR = 1 982 000 − 971 000                                                           = 1 011 000 (= corrigé)
# Actif circulant d'exploitation = stocks 710 000 + 4091 9 000 + 411 853 000 + 486 8 000 = 1 580 000
# Passif circulant d'exploitation = 401 187 000 + 4191 12 000 + 421/431 85 000
#                                   + 447/4457 55 000 + 487 3 000                       =   342 000
# BFRE = 1 580 000 − 342 000                                                         = 1 238 000
# Actif hors exploitation  = 4562 20 000 + 467 10 000 + 476 30 000                   =    60 000
# Passif hors exploitation = 1688 12 000 + 404 2 000 + 444 5 000 + 477 45 000       =    64 000
# BFRHE = 60 000 − 64 000                                                            =    −4 000
# TN = FR − BFR = 1 011 000 − 1 234 000                                              =  −223 000
# TN = trésorerie active (503 11 000 + 512 66 000) − passive (519 300 000)           =  −223 000


def test_bilan_fonctionnel_configuration_officielle(r):
    b = r["bilan_fonctionnel"]
    assert egal(b["fr"], "1011000")
    assert egal(b["bfre"], "1238000")
    assert egal(b["bfrhe"], "-4000")
    assert egal(b["tresorerie_nette"]["par_fr_moins_bfr"], "-223000")
    assert egal(b["tresorerie_nette"]["par_tresorerie_active_moins_passive"], "-223000")
    assert all(c["statut"] == "conforme" for c in r["controles_croises"])


# ==========================================================================
# Rapprochement avec le corrigé : trois conventions du sujet
# ==========================================================================
# Corrigé : BFRE 1 243 000 ; BFRHE 22 000 ; TN −254 000.
# 1. VMP 11 000 : hors exploitation dans le sujet, trésorerie active chez nous.
# 2. Effets escomptés non échus 20 000 : le sujet les réintègre (créances clients et concours
#    bancaires) ; une balance ne les contient pas (limite documentée dans le README).
# 3. Écarts de conversion actif 30 000 et passif 45 000 : exploitation dans le sujet,
#    hors exploitation chez nous.
# Écarts attendus (corrigé − nous) :
#   BFRE  : +20 000 (escomptés) + 30 000 (476) − 45 000 (477)        =  +5 000
#   BFRHE : +11 000 (VMP) − 30 000 (476) + 45 000 (477)              = +26 000
#   TN    : −11 000 (VMP) − 20 000 (escomptés)                       = −31 000 (31 000 en valeur absolue)

CORRIGE = {"bfre": d("1243000"), "bfrhe": d("22000"), "tn": d("-254000")}
EFFETS_ESCOMPTES = d("20000")      # sujet, hors balance


def _solde(numero):
    for ligne in BALANCE.read_text(encoding="utf-8").splitlines()[1:]:
        compte, _, debit, credit = ligne.split(";")
        if compte == numero:
            return d(debit) - d(credit)
    raise KeyError(numero)


def test_ecarts_avec_le_corrige_expliques_par_les_trois_conventions(r):
    b = r["bilan_fonctionnel"]
    vmp, eca, ecp = _solde("503"), _solde("476"), -_solde("477")
    assert (vmp, eca, ecp) == (d("11000"), d("30000"), d("45000"))
    ecart_bfre = CORRIGE["bfre"] - d(b["bfre"])
    ecart_bfrhe = CORRIGE["bfrhe"] - d(b["bfrhe"])
    ecart_tn = CORRIGE["tn"] - d(b["tresorerie_nette"]["par_fr_moins_bfr"])
    assert ecart_bfre == EFFETS_ESCOMPTES + eca - ecp == d("5000")
    assert ecart_bfrhe == vmp - eca + ecp == d("26000")
    assert ecart_tn == -(vmp + EFFETS_ESCOMPTES) == d("-31000")


CONFIG_SUJET = RACINE / "config" / "plan_sig_conventions_dcg2023.toml"
ENTETE_SUJET = """\
# =============================================================================
# plan_sig_conventions_dcg2023.toml : configuration de l'outil avec les conventions du sujet
# DCG 2023 UE6 (cas MARINE SERVICES). FICHIER GÉNÉRÉ, ne pas modifier à la main :
# c'est config/plan_sig.toml transformé par tests/test_reference_dcg2023.py
# (texte_configuration_du_sujet), et un test vérifie qu'il est à jour.
# Conventions du sujet : VMP (503) en actif hors exploitation ; écarts de conversion
# actif (476) et passif (477) en exploitation. Tout le reste est identique.
# Utilisée par la page web (option « Conventions du sujet » du cas DCG 2023) et par les
# tests de référence.
# =============================================================================

"""


def texte_configuration_du_sujet() -> str:
    """config/plan_sig.toml avec les conventions 1 et 3 du sujet : 503 en actif hors exploitation,
    476 en actif d'exploitation, 477 en passif d'exploitation ; version « <version>-conventions-dcg2023 »."""
    texte = CONFIG.read_text(encoding="utf-8")
    l476 = '  { racine = "476",   commentaire = "Différences de conversion actif" },\n'
    l477 = '  { racine = "477",  commentaire = "Différences de conversion passif" },\n'
    repere = "# ------------------------------------------------------------- trésorerie active"
    assert texte.count(l476) == texte.count(l477) == texte.count(repere) == 1
    texte = texte.replace(l476, "").replace(l477, "").replace(repere, '''\
[bilan.postes.vmp_hors_exploitation]
libelle = "VMP classées hors exploitation (convention du sujet DCG 2023)"
masse = "actif_circulant_hors_exploitation"
ligne_tableau_financement = "autres_debiteurs"   # lot F2 : clé obligatoire avec [tableau_financement]
racines = [{ racine = "503", commentaire = "Actions" }]

[bilan.postes.ecarts_conversion_actif_exploitation]
libelle = "Écarts de conversion actif en exploitation (convention du sujet DCG 2023)"
masse = "actif_circulant_exploitation"
ligne_tableau_financement = "creances_exploitation"   # lot F2 : clé obligatoire avec [tableau_financement]
racines = [{ racine = "476", commentaire = "Différences de conversion actif" }]

[bilan.postes.ecarts_conversion_passif_exploitation]
libelle = "Écarts de conversion passif en exploitation (convention du sujet DCG 2023)"
masse = "passif_circulant_exploitation"
ligne_tableau_financement = "dettes_exploitation"   # lot F2 : clé obligatoire avec [tableau_financement]
racines = [{ racine = "477", commentaire = "Différences de conversion passif" }]

''' + repere)
    version = re.search(r'^version_configuration = "([^"]+)".*$', texte, re.M)
    texte = texte.replace(version.group(0), f'version_configuration = "{version.group(1)}-conventions-dcg2023"'
                                            "   # configuration de l'outil + conventions du sujet DCG 2023")
    return ENTETE_SUJET + texte


def configuration_du_sujet(tmp_path=None):
    """Configuration avec les conventions du sujet : le fichier versionné (lot F3 ; avant, une copie
    écrite dans tmp_path). test_configuration_du_sujet_a_jour vérifie qu'il suit config/plan_sig.toml."""
    return CONFIG_SUJET


def test_configuration_du_sujet_a_jour():
    # Si ce test échoue après une modification de config/plan_sig.toml, régénérer le fichier :
    #   python -c "import sys; sys.path.insert(0, 'tests'); from test_reference_dcg2023 import *;
    #              CONFIG_SUJET.write_text(texte_configuration_du_sujet(), encoding='utf-8')"
    assert CONFIG_SUJET.read_text(encoding="utf-8") == texte_configuration_du_sujet()
    from controle_financier.configuration import charger_configuration
    r = charger_configuration(CONFIG_SUJET)
    assert r.anomalies == ()
    assert r.configuration.version.endswith("-conventions-dcg2023")


# Avec les conventions 1 et 3 du sujet :
#   BFRE  = 1 238 000 + 30 000 − 45 000          = 1 223 000
#   BFRHE = −4 000 + 11 000 − 30 000 + 45 000    =    22 000 (= corrigé)
#   TN    = −223 000 − 11 000                    =  −234 000
# Reste l'écart des effets escomptés : BFRE 1 243 000 − 1 223 000 = 20 000 ;
#                                      TN −254 000 − (−234 000) = −20 000.


def test_avec_les_conventions_du_sujet_seul_reste_l_ecart_des_effets_escomptes(tmp_path):
    r = analyser(BALANCE, configuration_du_sujet(tmp_path), DATE, REGLES)
    assert r["statut_global"] == "ok" and r["anomalies"] == []
    b = r["bilan_fonctionnel"]
    assert egal(b["fr"], "1011000")
    assert egal(b["bfre"], "1223000")
    assert egal(b["bfrhe"], "22000")
    assert egal(b["tresorerie_nette"]["par_fr_moins_bfr"], "-234000")
    assert egal(b["tresorerie_nette"]["par_tresorerie_active_moins_passive"], "-234000")
    assert CORRIGE["bfre"] - d(b["bfre"]) == EFFETS_ESCOMPTES
    assert CORRIGE["bfrhe"] - d(b["bfrhe"]) == 0
    assert CORRIGE["tn"] - d(b["tresorerie_nette"]["par_fr_moins_bfr"]) == -EFFETS_ESCOMPTES


# ==========================================================================
# Diagnostic
# ==========================================================================
# Capacité de remboursement = 164 765 000 ÷ CAF 199 200 = 3,840… ans           → 3,84 (> 3)
# Autonomie financière = (CP 630 000 + résultat 12 000) ÷ (642 000 + 765 000)
#                      = 642 000 ÷ 1 407 000 = 45,629… %                       → 45,63 % (< 50)
# Délai clients = 411 853 000 ÷ (2 318 200 × 1,20) × 360
#               = 853 000 ÷ 2 781 840 × 360 = 110,388… jours                   → 110,39 (> 60)
# Rotation des marchandises : SI = SF 700 000 − hausse de stock 70 000 (6037 créditeur) = 630 000 ;
#   stock moyen (630 000 + 700 000) ÷ 2 = 665 000 ; coût d'achat 945 000 − 70 000 = 875 000 ;
#   665 000 ÷ 875 000 × 360 = 273,60 jours                                      → 273,60 (> 90)
# Trésorerie nette −223 000 (< 0).


@pytest.mark.parametrize("regle, indicateur, valeur", [
    ("TRESORERIE_NETTE_NEGATIVE", "tresorerie_nette", "-223000.00"),
    ("CAPACITE_REMBOURSEMENT_ELEVEE", "capacite_remboursement", "3.84"),
    ("AUTONOMIE_FINANCIERE_FAIBLE", "autonomie_financiere", "45.63"),
    ("DELAI_CLIENTS_ELEVE", "delai_clients", "110.39"),
    ("ROTATION_STOCKS_MARCHANDISES_LENTE", "rotation_stocks_marchandises", "273.60"),
])
def test_regles_de_diagnostic_declenchees(r, regle, indicateur, valeur):
    points = {p["regle"]: p for p in r["diagnostic"]["points_attention"]}
    assert regle in points
    assert [(c["indicateur"], c["valeur"]) for c in points[regle]["conditions"]] == [(indicateur, valeur)]
    if indicateur != "tresorerie_nette":
        assert r["ratios"][indicateur]["valeur"] == valeur
