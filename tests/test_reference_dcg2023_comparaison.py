"""Comparaison N / N−1 validée sur le sujet DCG 2023, UE6, cas MARINE SERVICES (2022 / 2021).

Sources : documents 1 à 5 du sujet (bilans et SIG 2021 et 2022, tableau de bord, informations).

La balance 2021 (tests/donnees/dcg2023_marine_services_2021.csv) a été reconstituée à partir des
documents 1, 2, 3 et 5 (colonnes 2021), avec les mêmes choix de comptes que pour 2022 :
69 comptes, 4 317 500 € au débit et au crédit, résultat 33 000 €. Relue et validée.

Hypothèses (validées), car le sujet ne donne pas ces détails :
- 607 = 710 000 et 6037 = 0 (pas de ligne 6037 : une ligne à zéro serait signalée LIGNE_A_ZERO) :
  le stock de marchandises au 31/12/2020 n'est pas connu. Conséquence : le délai fournisseurs et
  la rotation des stocks 2021 ne sont PAS testés ;
- dettes fiscales et sociales 120 000 = 421 35 000 + 431 40 000 + 447 15 000 + 4457 30 000 ;
- autres achats et charges externes 275 500 = 606 55 500 + 613 110 000 + 624 110 000 ;
- dotations aux dépréciations de l'actif circulant 20 000 au compte 6817.
"""

from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

import pytest

from controle_financier.sortie import analyser

RACINE = Path(__file__).parent.parent
BALANCE_2022 = RACINE / "tests" / "donnees" / "dcg2023_marine_services.csv"
BALANCE_2021 = RACINE / "tests" / "donnees" / "dcg2023_marine_services_2021.csv"
CONFIG = RACINE / "config" / "plan_sig.toml"
REGLES = RACINE / "config" / "diagnostic.toml"
DATE = "2026-12-04T10:00:00+01:00"
TOLERANCE = Decimal("0.01")
DIXIEME = Decimal("0.1")


def egal(obtenu, attendu):
    """écart = obtenu − attendu, toléré à 0,01 €."""
    return abs(Decimal(obtenu) - Decimal(attendu)) <= TOLERANCE


def au_dixieme(texte):
    """Le sujet arrondit les % à 0,1 (arrondi commercial)."""
    return Decimal(texte).quantize(DIXIEME, rounding=ROUND_HALF_UP)


@pytest.fixture(scope="module")
def r():
    return analyser(BALANCE_2022, CONFIG, DATE, REGLES, fichier_precedent=BALANCE_2021)


def lignes(r, categorie):
    return {x["code"]: x for x in r["comparaison"]["lignes"] if x["categorie"] == categorie}


def test_balance_2021_equilibree_sans_anomalie(r):
    p = r["exercice_precedent"]
    e = p["equilibre"]
    assert (e["total_debit"], e["total_credit"], e["ecart"]) == ("4317500.00", "4317500.00", "0.00")
    assert e["nombre_lignes"] == 69
    assert p["statut_global"] == "ok" and p["anomalies"] == []
    assert r["comparaison"]["calculee"] is True


# ==========================================================================
# SIG 2021 : colonne 2021 du document 3
# ==========================================================================
#   CA  = 1 730 000 + 330 000 = 2 060 000
#   MC  = 1 730 000 − 710 000 = 1 020 000
#   Production = 330 000 (ni production stockée ni immobilisée en 2021)
#   VA  = 1 020 000 + 330 000 − (25 000 + 275 500) = 1 049 500
#   EBE = 1 049 500 − 45 000 − 500 000 − 225 000 = 279 500
#   RE  = 279 500 + 50 000 − 40 000 + 10 000 + 25 000 − 130 000 − 20 000 − 30 000 = 144 500
#   RF  = 2 500 − 100 000 = −97 500
#   RCAI = 144 500 − 97 500 = 47 000
#   R. exc. = 7 000 + 20 000 + 50 000 − 20 000 − 10 000 − 48 000 = −1 000
#   RN  = 47 000 − 1 000 − 13 000 = 33 000
SIG_2021 = {
    "marge_commerciale": "1020000",
    "production_exercice": "330000",
    "valeur_ajoutee": "1049500",
    "excedent_brut_exploitation": "279500",
    "resultat_exploitation": "144500",
    "resultat_financier": "-97500",
    "resultat_courant_avant_impot": "47000",
    "resultat_exceptionnel": "-1000",
    "resultat_net": "33000",
}


@pytest.mark.parametrize("code, attendu", SIG_2021.items())
def test_sig_2021_du_document_3(r, code, attendu):
    assert egal(r["exercice_precedent"]["sig"][code]["montant"], attendu)
    assert egal(lignes(r, "sig")[code]["n_1"], attendu)


def test_chiffre_affaires_2021(r):
    ca = lignes(r, "chiffre_affaires")["chiffre_affaires"]
    assert egal(ca["n_1"], "2060000") and egal(ca["n"], "2318200")


# ==========================================================================
# Colonne « Écart % » du document 3 (arrondie à 0,1)
# ==========================================================================
#   CA     (2 318 200 − 2 060 000) ÷ 2 060 000 = 12,53 %  → 12,5
#   MC     (1 055 000 − 1 020 000) ÷ 1 020 000 =  3,43 %  →  3,4
#   Prod.  (413 200 − 330 000) ÷ 330 000       = 25,21 %  → 25,2
#   VA     (1 069 200 − 1 049 500) ÷ 1 049 500 =  1,88 %  →  1,9
#   EBE    (316 200 − 279 500) ÷ 279 500       = 13,13 %  → 13,1
#   RE     (196 200 − 144 500) ÷ 144 500       = 35,78 %  → 35,8
#   RF     (−168 000 + 97 500) ÷ (−97 500)     = 72,31 %  → 72,3, sens « baisse »
#   RCAI   (28 200 − 47 000) ÷ 47 000          = −40,00 % → −40,0
#   R.exc. (−6 700 + 1 000) ÷ (−1 000)         = 570,00 % → 570,0, sens « baisse »
#   RN     (12 000 − 33 000) ÷ 33 000          = −63,64 % → −63,6
ECARTS_DOCUMENT_3 = [
    ("chiffre_affaires", "chiffre_affaires", "12.5", "hausse"),
    ("sig", "marge_commerciale", "3.4", "hausse"),
    ("sig", "production_exercice", "25.2", "hausse"),
    ("sig", "valeur_ajoutee", "1.9", "hausse"),
    ("sig", "excedent_brut_exploitation", "13.1", "hausse"),
    ("sig", "resultat_exploitation", "35.8", "hausse"),
    ("sig", "resultat_financier", "72.3", "baisse"),
    ("sig", "resultat_courant_avant_impot", "-40.0", "baisse"),
    ("sig", "resultat_exceptionnel", "570.0", "baisse"),
    ("sig", "resultat_net", "-63.6", "baisse"),
]


@pytest.mark.parametrize("categorie, code, ecart_pct, sens", ECARTS_DOCUMENT_3)
def test_ecart_pourcentage_du_document_3(r, categorie, code, ecart_pct, sens):
    x = lignes(r, categorie)[code]
    assert au_dixieme(x["variation_pct"]) == Decimal(ecart_pct)
    assert x["sens"] == sens


# ==========================================================================
# CAF et bilan fonctionnel 2021 (calculs à la main : absents du sujet)
# ==========================================================================


def test_caf_2021_par_les_deux_methodes(r):
    # Additive : RN 33 000 + dotations (130 000 + 20 000 + 30 000 + 48 000 = 228 000)
    #            − reprises (10 000 + 50 000 = 60 000) − produits de cession 20 000 + VNC cédée 10 000
    #            = 191 000 (aucune quote-part de subvention en 2021).
    # Soustractive : EBE 279 500 + autres produits 50 000 − autres charges 40 000 + transferts 25 000
    #            + produits financiers 2 500 − intérêts 100 000 + produits exc. de gestion 7 000
    #            − charges exc. de gestion 20 000 − impôt 13 000 = 191 000.
    caf = r["exercice_precedent"]["caf"]
    assert egal(caf["additive"]["montant"], "191000")
    assert egal(caf["soustractive"]["montant"], "191000")
    ligne = lignes(r, "caf")["caf"]
    # 2022 : 199 200 (document 6) ; variation 8 200
    assert egal(ligne["n_1"], "191000") and egal(ligne["variation"], "8200")


def test_fr_2021_et_variation_du_fr(r):
    # Ressources stables 2021 = capitaux propres 487 000 + amortissements et dépréciations 425 000
    #   + provisions 40 000 + dettes financières stables (807 600 − 304 000 − 8 600 = 495 000)
    #   = 1 447 000 ; emplois stables (brut) = 785 000 ; FR = 662 000.
    # Variation = 1 011 000 − 662 000 = 349 000 (document 6 : variation du FR, ressource nette).
    fr = lignes(r, "bilan_indicateur")["fr"]
    assert egal(r["exercice_precedent"]["bilan_fonctionnel"]["fr"], "662000")
    assert egal(fr["n_1"], "662000") and egal(fr["n"], "1011000")
    assert egal(fr["variation"], "349000") and fr["sens"] == "hausse"


# ==========================================================================
# Ratios 2021 : document 4 (le sujet arrondit à 0,1 ou à l'unité)
# ==========================================================================
#   taux de marge commerciale   1 020 000 ÷ 1 730 000 × 100 = 58,959… → 58,96 (sujet : 59 %)
#   taux de marge brute d'exploitation (EBE ÷ CA) 279 500 ÷ 2 060 000 × 100 = 13,567… → 13,57 (sujet : 13,6 %)
#   taux de marge bénéficiaire (RN ÷ CA) 33 000 ÷ 2 060 000 × 100 = 1,601… → 1,60 (sujet : 1,6 %)
#   Ni le délai fournisseurs ni la rotation des stocks 2021 (stock 2020 inconnu, voir l'en-tête).
@pytest.mark.parametrize("code, attendu, sujet, precision", [
    ("taux_marge_commerciale", "58.96", "59", Decimal("1")),
    ("taux_ebe", "13.57", "13.6", DIXIEME),
    ("rentabilite_nette", "1.60", "1.6", DIXIEME),
])
def test_ratios_2021_du_document_4(r, code, attendu, sujet, precision):
    valeur = r["exercice_precedent"]["ratios"][code]["valeur"]
    assert valeur == attendu
    assert Decimal(valeur).quantize(precision, rounding=ROUND_HALF_UP) == Decimal(sujet)
    assert lignes(r, "ratio")[code]["n_1"] == attendu


def test_variation_du_taux_de_marge_commerciale(r):
    # 1 055 000 ÷ 1 930 000 × 100 = 54,663 2… ; 1 020 000 ÷ 1 730 000 × 100 = 58,959 5…
    # variation sur les valeurs exactes = −4,296 3… points → −4,30
    x = lignes(r, "ratio")["taux_marge_commerciale"]
    assert (x["n"], x["n_1"], x["variation"], x["unite_variation"], x["sens"]) == \
        ("54.66", "58.96", "-4.30", "points", "baisse")


# ==========================================================================
# Règles d'évolution du diagnostic (lot C2) : les deux se déclenchent sur le sujet
# ==========================================================================
#   BAISSE_TAUX_MARGE_COMMERCIALE : −4,30 points < −2 (voir le test précédent)
#   BAISSE_RESULTAT_NET : (12 000 − 33 000) ÷ 33 000 × 100 = −63,636… → −63,64 % < −50,
#                         résultat 2021 = 33 000 > 0, donc la règle est évaluée.
def test_regles_d_evolution_declenchees_sur_le_sujet(r):
    points = {p["regle"]: p for p in r["diagnostic"]["points_attention"]}
    marge = points["BAISSE_TAUX_MARGE_COMMERCIALE"]["conditions"]
    assert marge == [{"indicateur": "taux_marge_commerciale", "mesure": "variation", "valeur": "-4.30",
                      "operateur": "<", "seuil": "-2.00", "unite": "points"}]
    resultat = points["BAISSE_RESULTAT_NET"]["conditions"]
    assert resultat == [{"indicateur": "resultat_net", "mesure": "variation_pct", "valeur": "-63.64",
                         "operateur": "<", "seuil": "-50.00", "unite": "%"}]
    assert points["BAISSE_RESULTAT_NET"]["constat"] == (
        "Le résultat net passe de 33 000,00 € à 12 000,00 €, soit une variation de -63,64 %, "
        "au-delà du repère de -50 %.")
    assert not [x for x in r["diagnostic"]["regles_non_evaluees"]
                if x["regle"] in ("BAISSE_TAUX_MARGE_COMMERCIALE", "BAISSE_RESULTAT_NET")]


def test_regles_sur_un_exercice_inchangees_avec_la_balance_2021(r):
    # Les cinq points d'attention de tests/test_reference_dcg2023.py restent, avec les mêmes valeurs.
    seul = analyser(BALANCE_2022, CONFIG, DATE, REGLES)["diagnostic"]["points_attention"]
    avec = [p for p in r["diagnostic"]["points_attention"]
            if p["regle"] not in ("BAISSE_TAUX_MARGE_COMMERCIALE", "BAISSE_RESULTAT_NET")]
    assert avec == seul and len(seul) == 5
