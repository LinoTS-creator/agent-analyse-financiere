"""Tests de la comparaison N / N−1 (lot C1) : comparaison.py et son intégration dans sortie.py.

Balance N : la petite balance de test_sig.py (calculée à la main : RN 12 300, CAF 14 500,
marge commerciale 29 000, trésorerie 22 300).
Balances N−1 : des copies modifiées de un ou deux comptes, avec la contrepartie en banque (512)
pour rester équilibrées. Chaque attendu est calculé à la main en commentaire.

Formules (plan validé, décision A) :
  variation     = N − N−1 ;
  variation_pct = (N − N−1) ÷ N−1 × 100, N−1 AVEC SON SIGNE (convention du sujet DCG 2023) ;
  sens          = hausse / baisse / stable.
"""

from decimal import Decimal

from controle_financier.comparaison import ligne, variation_pourcentage
from controle_financier.sortie import _ligne_comparaison_vers_dict, analyser, main
from test_sig import PETITE_BALANCE, remplacer
from test_sortie import CONFIG, DATE, ecrire_csv

# N−1 : ventes de marchandises 60 000 au lieu de 70 000 ; banque 12 300 au lieu de 22 300.
PRECEDENTE = remplacer(remplacer(PETITE_BALANCE, "707", credit="60000"), "512", debit="12300")


def comparer_fichiers(tmp_path, n=PETITE_BALANCE, n_1=PRECEDENTE):
    return analyser(ecrire_csv(tmp_path, n, "n.csv"), CONFIG, DATE,
                    fichier_precedent=ecrire_csv(tmp_path, n_1, "n_1.csv"))


def par_code(r, categorie):
    return {x["code"]: x for x in r["comparaison"]["lignes"] if x["categorie"] == categorie}


# ==========================================================================
# Formules pures
# ==========================================================================


def test_variation_pourcentage_simple():
    # (125 000 − 115 000) ÷ 115 000 × 100 = 8,695 652… %
    assert variation_pourcentage(Decimal("125000"), Decimal("115000")).quantize(Decimal("0.000001")) == Decimal("8.695652")


def test_variation_pourcentage_n_1_negatif_signe_du_sujet():
    # Document 3 du sujet DCG 2023 : résultat financier −97 500 → −168 000, « Écart % » 72,3.
    # (−168 000 − (−97 500)) ÷ (−97 500) × 100 = −70 500 ÷ −97 500 × 100 = +72,307… %
    pct = variation_pourcentage(Decimal("-168000"), Decimal("-97500"))
    assert pct.quantize(Decimal("0.1")) == Decimal("72.3")
    l = ligne("sig", "resultat_financier", "Résultat financier", "€", Decimal("-168000"), Decimal("-97500"))
    assert l.sens == "baisse"                          # −168 000 < −97 500 : le sens lève l'ambiguïté
    assert l.variation == Decimal("-70500")


def test_variation_pourcentage_n_1_nul():
    l = ligne("rubrique", "x", "X", "€", Decimal("2000"), Decimal("0"))
    assert l.variation == Decimal("2000")
    assert l.variation_pct is None
    assert l.raison_pct == "n_1_nul"
    assert l.sens == "hausse"


def test_valeur_absente():
    l = ligne("ratio", "delai_clients", "Délai clients", "jours", None, Decimal("30"))
    assert (l.variation, l.variation_pct, l.raison_pct, l.sens) == (None, None, "valeur_absente", None)


def test_stable():
    l = ligne("sig", "x", "X", "€", Decimal("500"), Decimal("500"))
    assert (l.variation, l.variation_pct, l.sens) == (Decimal("0"), Decimal("0"), "stable")


def test_arrondi_a_l_ecriture_pile_sur_0_005():
    # (200,01 − 200) ÷ 200 × 100 = 0,005 % → arrondi commercial : "0.01" ; symétrique : "-0.01"
    hausse = _ligne_comparaison_vers_dict(ligne("sig", "x", "X", "€", Decimal("200.01"), Decimal("200")))
    baisse = _ligne_comparaison_vers_dict(ligne("sig", "x", "X", "€", Decimal("199.99"), Decimal("200")))
    assert hausse["variation_pct"] == "0.01"
    assert baisse["variation_pct"] == "-0.01"


def test_unite_de_variation_en_points_pour_un_ratio_en_pourcentage():
    assert ligne("ratio", "x", "X", "%", Decimal("1"), Decimal("2")).unite_variation == "points"
    assert ligne("ratio", "x", "X", "jours", Decimal("1"), Decimal("2")).unite_variation == "jours"


# ==========================================================================
# Intégration : deux balances
# ==========================================================================


def test_sans_balance_precedente_rien_ne_change(tmp_path):
    r = analyser(ecrire_csv(tmp_path, PETITE_BALANCE), CONFIG, DATE)
    assert r["comparaison"] is None
    assert r["exercice_precedent"] is None
    assert r["meta"]["balance_precedente"] is None


def test_chiffre_affaires_sig_et_caf(tmp_path):
    r = comparer_fichiers(tmp_path)
    assert r["comparaison"]["calculee"] is True
    assert r["comparaison"]["raison"] is None
    ca = par_code(r, "chiffre_affaires")["chiffre_affaires"]
    # CA N = 70 000 + 55 000 = 125 000 ; N−1 = 60 000 + 55 000 = 115 000
    # variation 10 000 ; % = 10 000 ÷ 115 000 × 100 = 8,6956… → 8.70
    assert (ca["n"], ca["n_1"], ca["variation"], ca["variation_pct"], ca["sens"]) == \
        ("125000.00", "115000.00", "10000.00", "8.70", "hausse")

    sig = par_code(r, "sig")
    # Marge commerciale N = 70 000 − (40 000 + 2 000 − 1 000) = 29 000 ; N−1 = 60 000 − 41 000 = 19 000
    # % = 10 000 ÷ 19 000 × 100 = 52,631… → 52.63
    mc = sig["marge_commerciale"]
    assert (mc["n"], mc["n_1"], mc["variation"], mc["variation_pct"]) == ("29000.00", "19000.00", "10000.00", "52.63")
    # RN N = 12 300 ; N−1 = 2 300 (l'impôt, saisi, ne change pas) ; % = 10 000 ÷ 2 300 × 100 = 434,78…
    rn = sig["resultat_net"]
    assert (rn["n"], rn["n_1"], rn["variation_pct"]) == ("12300.00", "2300.00", "434.78")
    assert list(sig) == list(r["sig"])                 # tous les SIG, dans l'ordre de la configuration

    caf = par_code(r, "caf")["caf"]
    # CAF N = 14 500 ; N−1 = 14 500 − 10 000 = 4 500 ; % = 10 000 ÷ 4 500 × 100 = 222,22…
    assert (caf["n"], caf["n_1"], caf["variation_pct"]) == ("14500.00", "4500.00", "222.22")


def test_rubriques_nulles_les_deux_annees_absentes(tmp_path):
    r = comparer_fichiers(tmp_path)
    rubriques = par_code(r, "rubrique")
    assert all(x["n"] != "0.00" or x["n_1"] != "0.00" for x in rubriques.values())
    # Ventes de marchandises : 70 000 contre 60 000 ; % = 10 000 ÷ 60 000 × 100 = 16,666… → 16.67
    assert rubriques["ventes_marchandises"]["variation_pct"] == "16.67"
    assert "participation_salaries" not in rubriques     # nulle en N et en N−1


def test_rubrique_nulle_en_n_1(tmp_path):
    # N−1 sans subvention d'exploitation (740) : banque 12 300 − 2 000 = 10 300.
    precedente = [x for x in PRECEDENTE if x[0] != "740"]
    precedente = remplacer(precedente, "512", debit="10300")
    sub = par_code(comparer_fichiers(tmp_path, n_1=precedente), "rubrique")["subventions_exploitation"]
    assert (sub["n"], sub["n_1"], sub["variation"], sub["variation_pct"], sub["raison_pct"], sub["sens"]) == \
        ("2000.00", "0.00", "2000.00", None, "n_1_nul", "hausse")


def test_resultat_n_1_negatif_convention_du_sujet(tmp_path):
    # N−1 : ventes de marchandises 50 000 → RN N−1 = 12 300 − 20 000 = −7 700 ; banque 22 300 − 20 000 = 2 300.
    precedente = remplacer(remplacer(PETITE_BALANCE, "707", credit="50000"), "512", debit="2300")
    rn = par_code(comparer_fichiers(tmp_path, n_1=precedente), "sig")["resultat_net"]
    # % = (12 300 − (−7 700)) ÷ (−7 700) × 100 = 20 000 ÷ −7 700 × 100 = −259,74… ; sens « hausse »
    assert (rn["n_1"], rn["variation"], rn["variation_pct"], rn["sens"]) == ("-7700.00", "20000.00", "-259.74", "hausse")


def test_bilan(tmp_path):
    r = comparer_fichiers(tmp_path)
    ind = par_code(r, "bilan_indicateur")
    assert list(ind) == ["fr", "bfre", "bfrhe", "bfr", "tresorerie_nette"]
    # Trésorerie nette = banque : 22 300 contre 12 300 ; % = 10 000 ÷ 12 300 × 100 = 81,30…
    # FR = capital 10 000 + résultat (12 300 ; 2 300) = 22 300 contre 12 300 (aucun emploi stable)
    for code in ("fr", "tresorerie_nette"):
        assert (ind[code]["n"], ind[code]["n_1"], ind[code]["variation_pct"]) == ("22300.00", "12300.00", "81.30")
    assert ind["bfr"]["n"] == ind["bfr"]["n_1"] == "0.00"
    assert ind["bfr"]["raison_pct"] == "n_1_nul"
    masses = par_code(r, "bilan_masse")
    assert list(masses) == list(r["bilan_fonctionnel"]["masses"])
    postes = par_code(r, "bilan_poste")
    assert (postes["disponibilites"]["n"], postes["disponibilites"]["n_1"]) == ("22300.00", "12300.00")


def test_ratio_variation_en_points(tmp_path):
    r = comparer_fichiers(tmp_path)
    tmc = par_code(r, "ratio")["taux_marge_commerciale"]
    # N = 29 000 ÷ 70 000 × 100 = 41,428 571… ; N−1 = 19 000 ÷ 60 000 × 100 = 31,666 666…
    # variation (valeurs exactes) = 9,761 904… points → 9.76 ;
    # % = (29/70 − 19/60) ÷ (19/60) × 100 = (1 740 ÷ 1 330 − 1) × 100 = 30,827… → 30.83
    assert (tmc["n"], tmc["n_1"], tmc["variation"], tmc["unite_variation"], tmc["variation_pct"]) == \
        ("41.43", "31.67", "9.76", "points", "30.83")
    assert list(par_code(r, "ratio")) == list(r["ratios"])


def test_exercice_precedent_et_meta(tmp_path):
    r = comparer_fichiers(tmp_path)
    assert r["meta"]["balance_precedente"]["fichier"] == "n_1.csv"
    assert len(r["meta"]["balance_precedente"]["sha256"]) == 64
    p = r["exercice_precedent"]
    assert list(p) == ["statut_global", "equilibre", "cloture", "sig", "caf", "bilan_fonctionnel", "ratios",
                       "controles_croises", "anomalies"]
    assert p["sig"]["resultat_net"]["montant"] == "2300.00"
    assert "diagnostic" not in p                          # le diagnostic ne porte que sur N


def test_balance_n_1_bloquante(tmp_path):
    # N−1 avec un compte 600 non classé (bloquant) ; banque 12 300 − 320 = 11 980.
    precedente = remplacer(PRECEDENTE, "512", debit="11980") + [("600", "Compte inconnu", "320", "0")]
    r = comparer_fichiers(tmp_path, n_1=precedente)
    assert r["comparaison"] == {"calculee": False, "raison": "exercice_precedent_bloquant",
                                "convention_pourcentage": r["comparaison"]["convention_pourcentage"], "lignes": []}
    assert r["exercice_precedent"]["statut_global"] == "bloquant"
    assert r["exercice_precedent"]["sig"] is None
    assert [a["code"] for a in r["exercice_precedent"]["anomalies"]] == ["COMPTE_NON_CLASSE"]
    assert r["sig"] is not None                           # l'analyse de N est inchangée
    assert r["statut_global"] == analyser(ecrire_csv(tmp_path, PETITE_BALANCE, "seule.csv"), CONFIG, DATE)["statut_global"]


def test_balance_n_bloquante(tmp_path):
    n = remplacer(PETITE_BALANCE, "512", debit="21980") + [("600", "Compte inconnu", "320", "0")]
    r = comparer_fichiers(tmp_path, n=n)
    assert (r["comparaison"]["calculee"], r["comparaison"]["raison"]) == (False, "exercice_bloquant")


def test_balance_n_1_introuvable(tmp_path):
    r = analyser(ecrire_csv(tmp_path, PETITE_BALANCE), CONFIG, DATE, fichier_precedent=tmp_path / "absente.csv")
    assert r["comparaison"]["raison"] == "exercice_precedent_bloquant"
    assert r["meta"]["balance_precedente"] == {"fichier": "absente.csv", "sha256": None, "encodage": None}


def test_commande_avec_balance_precedente(tmp_path):
    n, n_1 = ecrire_csv(tmp_path, PETITE_BALANCE, "n.csv"), ecrire_csv(tmp_path, PRECEDENTE, "n_1.csv")
    sortie = tmp_path / "r.json"
    code = main([str(n), "--precedente", str(n_1), "--date", DATE, "-o", str(sortie)])
    attendu = analyser(n, CONFIG, DATE, fichier_precedent=n_1)
    from controle_financier.sortie import CODES_SORTIE, vers_json
    assert code == CODES_SORTIE[attendu["statut_global"]]
    assert sortie.read_text(encoding="utf-8") == vers_json(attendu)     # déterministe, octet pour octet


def test_code_de_sortie_le_plus_grave_des_deux(tmp_path):
    precedente = remplacer(PRECEDENTE, "512", debit="11980") + [("600", "Compte inconnu", "320", "0")]
    n, n_1 = ecrire_csv(tmp_path, PETITE_BALANCE, "n.csv"), ecrire_csv(tmp_path, precedente, "n_1.csv")
    assert main([str(n), "--precedente", str(n_1), "--date", DATE, "-o", str(tmp_path / "r.json")]) == 2
