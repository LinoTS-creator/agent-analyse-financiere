"""Lot F1 : tableau de financement, partie 1 (financement.py et son intégration dans sortie.py).

Deux petites balances fictives, avant affectation, calculées à la main.

N−1 : capital 10 000, réserve 1 000, report à nouveau 500, emprunt 8 000, matériel 15 000
      (amorti 3 000), banque 11 500 ; ventes 20 000, achats 14 000, dotation 2 000.
      Résultat N−1 = 20 000 − 14 000 − 2 000 = 4 000.
      FR N−1 = (10 000 + 1 000 + 500 + 4 000) + 3 000 + 8 000 − 15 000 = 11 500.

Opérations de N : affectation du résultat N−1 (dividende 1 000, réserve +2 500, report +500) ;
      augmentation de capital en numéraire 5 000 ; subvention reçue 2 000 (quote-part virée 200) ;
      nouvel emprunt 4 000, remboursement 3 000 (emprunt 8 000 + 4 000 − 3 000 = 9 000) ;
      acquisition de matériel 7 000 ; cession d'un matériel (valeur brute 2 000, amorti 1 500,
      VNC 500) pour 800 ; dotation 2 500 (amortissements 3 000 + 2 500 − 1 500 = 4 000).
      Ventes 25 000, achats 16 000. Résultat N = 25 000 + 800 + 200 − 16 000 − 2 500 − 500 = 7 000.
      CAF N = 7 000 + 2 500 − 800 + 500 − 200 = 9 000 (soustractive : EBE 25 000 − 16 000 = 9 000).
      Banque N = 11 500 + 9 000 + 800 + 5 000 + 2 000 + 4 000 − 1 000 − 7 000 − 3 000 = 21 300.
      FR N = (15 000 + 3 500 + 1 000 + 1 800 + 7 000) + 4 000 + 9 000 − 20 000 = 21 300.

Partie 1 attendue :
  emplois    distributions 4 000 − 2 500 − 500 = 1 000 ; acquisitions corporelles 7 000 ;
             remboursements 8 000 + 4 000 − 9 000 = 3 000              total 11 000
  ressources CAF 9 000 ; cessions corporelles 800 ; capital 15 000 − 10 000 = 5 000 ;
             autres capitaux propres 1 800 − 0 + 200 = 2 000 ; emprunts 4 000   total 20 800
  variation du FR = 20 800 − 11 000 = 9 800 = 21 300 − 11 500 (FR N − FR N−1).
"""

from decimal import Decimal

import pytest

from controle_financier.sortie import analyser, main
from test_sortie import CONFIG, DATE, ecrire_csv

D = Decimal

PRECEDENTE = [
    ("101", "Capital", "0", "10000"),
    ("1061", "Réserve légale", "0", "1000"),
    ("110", "Report à nouveau", "0", "500"),
    ("164", "Emprunt", "0", "8000"),
    ("2154", "Matériel", "15000", "0"),
    ("2815", "Amortissements du matériel", "0", "3000"),
    ("512", "Banque", "11500", "0"),
    ("607", "Achats de marchandises", "14000", "0"),
    ("6811", "Dotations aux amortissements", "2000", "0"),
    ("707", "Ventes de marchandises", "0", "20000"),
]
COURANTE = [
    ("101", "Capital", "0", "15000"),
    ("1061", "Réserve légale", "0", "3500"),
    ("110", "Report à nouveau", "0", "1000"),
    ("131", "Subvention d'investissement", "0", "1800"),
    ("164", "Emprunt", "0", "9000"),
    ("2154", "Matériel", "20000", "0"),
    ("2815", "Amortissements du matériel", "0", "4000"),
    ("512", "Banque", "21300", "0"),
    ("607", "Achats de marchandises", "16000", "0"),
    ("6811", "Dotations aux amortissements", "2500", "0"),
    ("675", "VNC des éléments cédés", "500", "0"),
    ("707", "Ventes de marchandises", "0", "25000"),
    ("775", "Produits des cessions", "0", "800"),
    ("777", "Quote-part de subvention virée", "0", "200"),
]
INFORMATIONS = '''version_informations = "1"
[financement]
nouveaux_emprunts = "4000"
dividendes_mis_en_paiement = "1000"
[immobilisations.incorporelles]
acquisitions = "0"
valeur_brute_cedee = "0"
[immobilisations.corporelles]
acquisitions = "7000"
prix_cession = "800"
valeur_brute_cedee = "2000"
[immobilisations.financieres]
acquisitions = "0"
valeur_brute_cedee = "0"
'''


def tableau(tmp_path, informations=INFORMATIONS, n=COURANTE, n_1=PRECEDENTE, config=CONFIG):
    chemin = tmp_path / "informations.toml"
    chemin.write_text(informations, encoding="utf-8")
    return analyser(ecrire_csv(tmp_path, n, "n.csv"), config, DATE,
                    fichier_precedent=ecrire_csv(tmp_path, n_1, "n_1.csv"), fichier_informations=chemin)


def montants(lignes):
    return {x["code"]: x["montant"] for x in lignes}


def controles(r):
    return {c["code"]: c for c in r["tableau_financement"]["controles"]}


def codes(r):
    """Codes hors informations : ces balances sans stock rendent un ratio de rotation non calculable
    (RATIO_NON_CALCULABLE, information, sans effet sur le statut)."""
    return [a["code"] for a in r["anomalies"] if a["gravite"] != "information"]


# ==========================================================================
# Cas nominal
# ==========================================================================


def test_partie_1_calculee_a_la_main(tmp_path):
    r = tableau(tmp_path)
    t = r["tableau_financement"]
    assert (t["calcule"], t["raison"]) == (True, None)
    p = t["partie_1"]
    assert montants(p["emplois"]) == {
        "distributions": "1000.00", "acquisitions_incorporelles": "0.00", "acquisitions_corporelles": "7000.00",
        "acquisitions_financieres": "0.00", "charges_a_repartir": "0.00", "reduction_capitaux_propres": "0.00",
        "remboursements_dettes_financieres": "3000.00",
    }
    assert montants(p["ressources"]) == {
        "caf": "9000.00", "cessions_incorporelles": "0.00", "cessions_corporelles": "800.00",
        "cessions_financieres": "0.00", "augmentation_capital": "5000.00",
        "augmentation_autres_capitaux_propres": "2000.00", "augmentation_dettes_financieres": "4000.00",
    }
    assert (p["total_emplois"], p["total_ressources"], p["variation_fr"], p["sens_variation_fr"]) == \
        ("11000.00", "20800.00", "9800.00", "ressource_nette")
    assert all(c["statut"] == "conforme" for c in t["controles"])
    assert (t["statut"], t["ecart_variation_fr"], t["message"]) == ("conforme", "0.00", None)
    assert codes(r) == [] and r["statut_global"] == "ok"


def test_controles_du_cas_nominal(tmp_path):
    c = controles(tableau(tmp_path))
    assert list(c) == ["variation_fr", "prix_cession_775", "acquisitions_incorporelles", "acquisitions_corporelles",
                       "acquisitions_financieres", "dividendes", "remboursements",
                       "partie_2"]                                  # lot F2 : contrôle de la partie 2
    # FR N − FR N−1 = 21 300 − 11 500 = 9 800
    assert (c["variation_fr"]["attendu"], c["variation_fr"]["obtenu"], c["variation_fr"]["ecart"]) == \
        ("9800.00", "9800.00", "0.00")
    # Prix de cession 800 ≤ 775 de N (800)
    assert (c["prix_cession_775"]["attendu"], c["prix_cession_775"]["obtenu"]) == ("800.00", "800.00")
    # Variation brute du matériel 20 000 − 15 000 = 5 000 = acquisitions 7 000 − valeur brute cédée 2 000
    assert (c["acquisitions_corporelles"]["attendu"], c["acquisitions_corporelles"]["obtenu"]) == ("5000.00", "5000.00")
    assert (c["dividendes"]["attendu"], c["dividendes"]["obtenu"]) == ("1000.00", "1000.00")
    assert c["remboursements"]["obtenu"] == "3000.00"


def test_chaque_ligne_a_sa_formule_sa_source_et_son_detail(tmp_path):
    p = tableau(tmp_path)["tableau_financement"]["partie_1"]
    lignes = {x["code"]: x for x in p["emplois"] + p["ressources"]}
    for x in lignes.values():
        assert list(x) == ["code", "libelle", "montant", "source", "formule", "detail"]
        assert x["source"] in ("balances", "informations", "balances_et_informations")
        assert x["formule"] and x["detail"]
    assert lignes["caf"]["source"] == "balances"
    assert lignes["acquisitions_corporelles"]["source"] == "informations"
    assert lignes["remboursements_dettes_financieres"]["detail"] == [
        {"libelle": "Dettes financières stables N−1", "montant": "8000.00"},
        {"libelle": "Nouveaux emprunts (informations)", "montant": "4000.00"},
        {"libelle": "Dettes financières stables N", "montant": "9000.00"},
    ]
    assert [d["montant"] for d in lignes["distributions"]["detail"]] == [
        "4000.00", "3500.00", "1000.00", "1000.00", "500.00", "0.00", "0.00", "0.00"]
    assert "(101, 104, 108, 109)" in lignes["augmentation_capital"]["formule"]


def test_meta_informations(tmp_path):
    m = tableau(tmp_path)["meta"]["informations_complementaires"]
    assert m["fichier"] == "informations.toml" and len(m["sha256"]) == 64


# ==========================================================================
# Contrôles en écart
# ==========================================================================


def test_acquisition_oubliee_revelee_par_la_variation_du_fr(tmp_path):
    # Acquisitions corporelles 0 au lieu de 7 000 (valeur brute cédée non fournie) :
    # emplois 11 000 − 7 000 = 4 000 ; variation de la partie 1 = 20 800 − 4 000 = 16 800 ;
    # attendu (bilans) 9 800 ; écart = 16 800 − 9 800 = 7 000.
    infos = INFORMATIONS.replace('acquisitions = "7000"', 'acquisitions = "0"').replace('valeur_brute_cedee = "2000"\n', "")
    r = tableau(tmp_path, infos)
    c = controles(r)["variation_fr"]
    assert (c["statut"], c["attendu"], c["obtenu"], c["ecart"]) == ("ecart", "9800.00", "16800.00", "7000.00")
    assert controles(r)["acquisitions_corporelles"]["statut"] == "non_verifiable"
    # Le tableau ne doit pas avoir l'air fiable : statut non conforme, écart et phrase.
    t = r["tableau_financement"]
    assert (t["statut"], t["ecart_variation_fr"], t["message"]) == (
        "non_conforme", "7000.00",
        "Le tableau ne boucle pas : une information complémentaire manque ou est fausse "
        "(cession, acquisition, emprunt).")
    a = [x for x in r["anomalies"] if x["code"] == "TABLEAU_FINANCEMENT_ECART"]
    assert [(x["identifiant"], x["gravite"], x["ecart"]) for x in a] == [
        ("TABLEAU_FINANCEMENT_ECART:-:variation_fr", "avertissement", "7000.00")]
    assert r["statut_global"] == "avertissements"


def test_remboursement_negatif_signale(tmp_path):
    # Nouveaux emprunts 0 au lieu de 4 000 : remboursements = 8 000 + 0 − 9 000 = −1 000.
    # Emplois 11 000 − 4 000 = 7 000 ; ressources 20 800 − 4 000 = 16 800 ; variation 9 800 : conforme.
    r = tableau(tmp_path, INFORMATIONS.replace('nouveaux_emprunts = "4000"', 'nouveaux_emprunts = "0"'))
    c = controles(r)
    assert (c["remboursements"]["statut"], c["remboursements"]["obtenu"]) == ("negatif", "-1000.00")
    assert c["variation_fr"]["statut"] == "conforme"
    assert codes(r) == ["REMBOURSEMENT_NEGATIF"]
    assert any("sous-estimés" in a["message"] for a in r["anomalies"])


def test_prix_de_cession_superieur_au_775(tmp_path):
    # Prix 900 > 775 (800) : écart 900 − 800 = 100 ; la variation du FR est aussi en écart de 100.
    r = tableau(tmp_path, INFORMATIONS.replace('prix_cession = "800"', 'prix_cession = "900"'))
    c = controles(r)["prix_cession_775"]
    assert (c["statut"], c["attendu"], c["obtenu"], c["ecart"]) == ("ecart", "800.00", "900.00", "100.00")
    assert codes(r) == ["TABLEAU_FINANCEMENT_ECART", "TABLEAU_FINANCEMENT_ECART"]


def test_prix_de_cession_inferieur_au_775_conforme(tmp_path):
    # 775 peut aussi contenir le prix de titres cédés : seul le dépassement est signalé.
    # (La variation du FR, elle, est en écart de −100 : le prix saisi est trop faible.)
    r = tableau(tmp_path, INFORMATIONS.replace('prix_cession = "800"', 'prix_cession = "700"'))
    assert controles(r)["prix_cession_775"]["statut"] == "conforme"
    assert controles(r)["variation_fr"]["ecart"] == "-100.00"


def test_acquisitions_en_ecart_avec_la_valeur_brute_cedee(tmp_path):
    # Valeur brute cédée 1 000 : 7 000 − 1 000 = 6 000 ≠ variation brute 5 000 ; écart 1 000.
    r = tableau(tmp_path, INFORMATIONS.replace('valeur_brute_cedee = "2000"', 'valeur_brute_cedee = "1000"'))
    c = controles(r)["acquisitions_corporelles"]
    assert (c["statut"], c["attendu"], c["obtenu"], c["ecart"]) == ("ecart", "5000.00", "6000.00", "1000.00")


def test_acquisitions_non_verifiables_sans_valeur_brute_cedee(tmp_path):
    r = tableau(tmp_path, INFORMATIONS.replace('valeur_brute_cedee = "2000"\n', ""))
    c = controles(r)["acquisitions_corporelles"]
    assert (c["statut"], c["attendu"], c["obtenu"], c["ecart"]) == ("non_verifiable", "5000.00", None, None)
    assert "valeur brute des immobilisations cédées non fournie" in c["motif"]
    assert codes(r) == []                                   # non vérifiable n'est pas une anomalie


def test_dividendes_en_ecart_et_non_fournis(tmp_path):
    r = tableau(tmp_path, INFORMATIONS.replace('dividendes_mis_en_paiement = "1000"', 'dividendes_mis_en_paiement = "1500"'))
    c = controles(r)["dividendes"]
    assert (c["statut"], c["attendu"], c["obtenu"], c["ecart"]) == ("ecart", "1500.00", "1000.00", "-500.00")
    # Le montant retenu reste celui des balances.
    assert montants(r["tableau_financement"]["partie_1"]["emplois"])["distributions"] == "1000.00"
    r = tableau(tmp_path, INFORMATIONS.replace('dividendes_mis_en_paiement = "1000"\n', ""))
    assert controles(r)["dividendes"]["statut"] == "non_fourni"


def test_incorporation_de_reserves(tmp_path):
    # Hypothèse : 1 000 de réserves incorporées au capital (balances inchangées).
    # Capital : 5 000 − 1 000 = 4 000 ; distributions : 1 000 − 1 000 = 0 ;
    # emplois et ressources baissent de 1 000 : variation du FR toujours 9 800.
    infos = INFORMATIONS.replace('[financement]\n', '[financement]\nincorporations_reserves_au_capital = "1000"\n')
    p = tableau(tmp_path, infos.replace('dividendes_mis_en_paiement = "1000"\n', ""))["tableau_financement"]["partie_1"]
    assert montants(p["ressources"])["augmentation_capital"] == "4000.00"
    assert montants(p["emplois"])["distributions"] == "0.00"
    assert p["variation_fr"] == "9800.00"


def test_variation_negative_emploi_net(tmp_path):
    # Acquisitions corporelles 30 000 (et valeur brute cédée non fournie) : emplois 11 000 + 23 000 = 34 000 ;
    # variation 20 800 − 34 000 = −13 200 : emploi net (contrôle de la variation du FR en écart).
    infos = INFORMATIONS.replace('acquisitions = "7000"', 'acquisitions = "30000"').replace('valeur_brute_cedee = "2000"\n', "")
    p = tableau(tmp_path, infos)["tableau_financement"]["partie_1"]
    assert (p["variation_fr"], p["sens_variation_fr"]) == ("-13200.00", "emploi_net")


# ==========================================================================
# Tableau non calculé : la raison est donnée
# ==========================================================================


def test_sans_balance_precedente_ni_informations(tmp_path):
    r = analyser(ecrire_csv(tmp_path, COURANTE), CONFIG, DATE)
    assert r["tableau_financement"] is None
    assert r["meta"]["informations_complementaires"] is None


def test_balance_precedente_sans_informations(tmp_path):
    r = analyser(ecrire_csv(tmp_path, COURANTE, "n.csv"), CONFIG, DATE,
                 fichier_precedent=ecrire_csv(tmp_path, PRECEDENTE, "n_1.csv"))
    assert r["tableau_financement"] == {"calcule": False, "raison": "informations_absentes", "statut": None,
                                        "ecart_variation_fr": None, "message": None,
                                        "partie_1": None, "partie_2": None,      # lot F2
                                        "controles": []}


def test_informations_sans_balance_precedente(tmp_path):
    chemin = tmp_path / "informations.toml"
    chemin.write_text(INFORMATIONS, encoding="utf-8")
    r = analyser(ecrire_csv(tmp_path, COURANTE), CONFIG, DATE, fichier_informations=chemin)
    assert r["tableau_financement"]["raison"] == "balance_precedente_absente"


def test_informations_invalides(tmp_path):
    r = tableau(tmp_path, INFORMATIONS.replace('"4000"', "4000"))
    assert r["tableau_financement"]["raison"] == "informations_invalides"
    assert codes(r) == ["INFORMATIONS_INVALIDES"]
    assert r["statut_global"] == "avertissements"
    assert r["sig"] is not None                              # l'analyse de N n'est pas touchée


def test_balance_precedente_bloquante(tmp_path):
    precedente = PRECEDENTE + [("600", "Compte inconnu", "320", "0")]
    precedente = [(c, l, "11180" if c == "512" else d, k) for c, l, d, k in precedente]
    r = tableau(tmp_path, n_1=precedente)
    assert r["tableau_financement"]["raison"] == "exercice_precedent_bloquant"


def test_configuration_sans_section(tmp_path):
    texte = CONFIG.read_text(encoding="utf-8")
    config = tmp_path / "config.toml"
    config.write_text(texte[:texte.index("[tableau_financement]")], encoding="utf-8")
    assert tableau(tmp_path, config=config)["tableau_financement"]["raison"] == "non_configure"


@pytest.mark.parametrize("remplacement, message", [
    ('reserves = ["106"]', "[tableau_financement] reserves doit être une liste non vide de racines"),
    ('reserves = ["606"]', "la racine 606 n'est pas de la classe 1"),
    ('reserves = ["106", "1061"]', "la racine 1061 est comprise dans 106"),
])
def test_section_de_configuration_invalide(tmp_path, remplacement, message):
    from controle_financier.configuration import charger_configuration
    texte = CONFIG.read_text(encoding="utf-8")
    valeur = "reserves = []" if remplacement == 'reserves = ["106"]' else remplacement
    config = tmp_path / "config.toml"
    config.write_text(texte.replace('reserves = ["106"]', valeur), encoding="utf-8")
    r = charger_configuration(config)
    assert r.configuration is None
    assert any(message in a.message for a in r.anomalies)


def test_poste_d_immobilisations_inconnu(tmp_path):
    from controle_financier.configuration import charger_configuration
    texte = CONFIG.read_text(encoding="utf-8")
    config = tmp_path / "config.toml"
    config.write_text(texte.replace('financieres = "immobilisations_financieres"', 'financieres = "stocks"'),
                      encoding="utf-8")
    assert any("le poste « stocks » n'est pas en emplois stables" in a.message
               for a in charger_configuration(config).anomalies)


def test_commande_avec_informations(tmp_path):
    chemin = tmp_path / "informations.toml"
    chemin.write_text(INFORMATIONS, encoding="utf-8")
    n, n_1 = ecrire_csv(tmp_path, COURANTE, "n.csv"), ecrire_csv(tmp_path, PRECEDENTE, "n_1.csv")
    sortie = tmp_path / "r.json"
    code = main([str(n), "--precedente", str(n_1), "--informations", str(chemin), "--date", DATE, "-o", str(sortie)])
    from controle_financier.sortie import vers_json
    assert code == 0
    assert sortie.read_text(encoding="utf-8") == vers_json(
        analyser(n, CONFIG, DATE, fichier_precedent=n_1, fichier_informations=chemin))


# ==========================================================================
# Lot F2 : partie 2 et effets escomptés non échus
# ==========================================================================
# Mêmes opérations, avec des tiers ; seule la trésorerie change en contrepartie : le FR est inchangé.
#   N−1 : clients 1 000, fournisseurs 2 000, concours bancaires 1 500 ;
#         banque 11 500 − 1 000 + 2 000 + 1 500 = 14 000.
#   N   : clients 3 000, fournisseurs 1 000, fournisseur d'immobilisations 500 ;
#         banque 21 300 − 3 000 + 1 000 + 500 = 19 800.
# Partie 2 :
#   A  créances 3 000 − 1 000 = +2 000 (besoin) ; dettes 1 000 − 2 000 = −1 000 (besoin 1 000)
#      A = 0 − 3 000 = −3 000
#   B  autres créditeurs (404) +500 (dégagement)                   B = +500
#   C  disponibilités 19 800 − 14 000 = +5 800 (besoin) ;
#      concours 0 − 1 500 = −1 500 (besoin 1 500)                  C = −7 300
#   A + B + C = −3 000 + 500 − 7 300 = −9 800 = −(21 300 − 11 500).
TIERS_N_1 = [("411", "Clients", "1000", "0"), ("401", "Fournisseurs", "0", "2000"),
             ("519", "Concours bancaires", "0", "1500")]
TIERS_N = [("411", "Clients", "3000", "0"), ("401", "Fournisseurs", "0", "1000"),
           ("404", "Fournisseurs d'immobilisations", "0", "500")]
PRECEDENTE_TIERS = [(c, l, "14000" if c == "512" else d, k) for c, l, d, k in PRECEDENTE] + TIERS_N_1
COURANTE_TIERS = [(c, l, "19800" if c == "512" else d, k) for c, l, d, k in COURANTE] + TIERS_N
EFFETS = '\n[effets_escomptes_non_echus]\nn = "600"\nn_1 = "0"\n'


def partie_2(r):
    p = r["tableau_financement"]["partie_2"]
    return {g["code"]: g for g in p["groupes"]}, p["total"]


def lignes_2(groupe):
    return {x["code"]: (x["besoin"], x["degagement"]) for x in groupe["lignes"]}


def test_partie_2_calculee_a_la_main(tmp_path):
    r = tableau(tmp_path, n=COURANTE_TIERS, n_1=PRECEDENTE_TIERS)
    g, total = partie_2(r)
    assert list(g) == ["exploitation", "hors_exploitation", "tresorerie"]
    assert lignes_2(g["exploitation"]) == {
        "stocks": ("0.00", "0.00"), "avances_versees": ("0.00", "0.00"),
        "creances_exploitation": ("2000.00", "0.00"), "avances_recues": ("0.00", "0.00"),
        "dettes_exploitation": ("1000.00", "0.00"),
    }
    assert (g["exploitation"]["total_besoins"], g["exploitation"]["total_degagements"], g["exploitation"]["solde"]) == \
        ("3000.00", "0.00", "-3000.00")
    assert lignes_2(g["hors_exploitation"]) == {"autres_debiteurs": ("0.00", "0.00"), "autres_crediteurs": ("0.00", "500.00")}
    assert g["hors_exploitation"]["solde"] == "500.00"
    assert lignes_2(g["tresorerie"]) == {"disponibilites": ("5800.00", "0.00"), "concours_bancaires": ("1500.00", "0.00")}
    assert g["tresorerie"]["solde"] == "-7300.00"
    assert total == "-9800.00"
    c = controles(r)["partie_2"]
    assert (c["statut"], c["attendu"], c["obtenu"]) == ("conforme", "-9800.00", "-9800.00")
    assert r["tableau_financement"]["partie_1"]["variation_fr"] == "9800.00"       # partie 1 inchangée


def test_partie_2_detail_par_poste(tmp_path):
    g, _ = partie_2(tableau(tmp_path, n=COURANTE_TIERS, n_1=PRECEDENTE_TIERS))
    dettes = next(x for x in g["exploitation"]["lignes"] if x["code"] == "dettes_exploitation")
    fournisseurs = next(p for p in dettes["postes"] if p["code"] == "dettes_fournisseurs")
    assert (fournisseurs["n_1"], fournisseurs["n"], fournisseurs["variation"]) == ("2000.00", "1000.00", "-1000.00")
    assert {p["code"] for p in dettes["postes"]} == {
        "dettes_fournisseurs", "dettes_sociales", "dettes_fiscales_exploitation", "produits_constates_avance"}


def test_effets_escomptes_ajoutes_au_bilan_et_a_la_partie_2(tmp_path):
    # 600 d'effets escomptés non échus en N (0 en N−1) : clients +600 et concours +600.
    #   BFRE +600 ; trésorerie nette −600 ; FR inchangé.
    #   Partie 2 : créances 2 000 + 600 = 2 600 (besoin) → A = −3 600 ;
    #   concours 600 − 1 500 = −900 (besoin 900) → C = −5 800 − 900 = −6 700 ;
    #   A + B + C = −3 600 + 500 − 6 700 = −9 800 (inchangé).
    sans = tableau(tmp_path, n=COURANTE_TIERS, n_1=PRECEDENTE_TIERS)
    avec = tableau(tmp_path, INFORMATIONS + EFFETS, n=COURANTE_TIERS, n_1=PRECEDENTE_TIERS)
    b0, b1 = sans["bilan_fonctionnel"], avec["bilan_fonctionnel"]
    assert D(b1["bfre"]) - D(b0["bfre"]) == D("600")
    assert D(b1["tresorerie_nette"]["par_tresorerie_active_moins_passive"]) - \
        D(b0["tresorerie_nette"]["par_tresorerie_active_moins_passive"]) == D("-600")
    assert b1["fr"] == b0["fr"]
    g, total = partie_2(avec)
    assert lignes_2(g["exploitation"])["creances_exploitation"] == ("2600.00", "0.00")
    assert lignes_2(g["tresorerie"])["concours_bancaires"] == ("900.00", "0.00")
    assert (g["exploitation"]["solde"], g["tresorerie"]["solde"], total) == ("-3600.00", "-6700.00", "-9800.00")


def test_effets_escomptes_marques_information_complementaire(tmp_path):
    r = tableau(tmp_path, INFORMATIONS + EFFETS, n=COURANTE_TIERS, n_1=PRECEDENTE_TIERS)
    masses = r["bilan_fonctionnel"]["masses"]
    clients = next(p for p in masses["actif_circulant_exploitation"]["postes"] if p["code"] == "creances_clients")
    concours = next(p for p in masses["tresorerie_passive"]["postes"] if p["code"] == "concours_bancaires")
    for poste in (clients, concours):
        eene = [c for c in poste["comptes"] if c["numero_compte"] == "EENE"]
        assert [(c["libelle"], c["montant"], c["ligne"]) for c in eene] == [
            ("Effets escomptés non échus (information complémentaire)", "600.00", None)]
    # N−1 : 0 → aucune ligne ajoutée.
    precedent = r["exercice_precedent"]["bilan_fonctionnel"]["masses"]
    assert not [c for m in precedent.values() for p in m["postes"] for c in p["comptes"] if c["numero_compte"] == "EENE"]


def test_sans_fichier_d_informations_bilan_inchange(tmp_path):
    seul = analyser(ecrire_csv(tmp_path, COURANTE_TIERS, "n.csv"), CONFIG, DATE)
    avec = tableau(tmp_path, INFORMATIONS + EFFETS, n=COURANTE_TIERS, n_1=PRECEDENTE_TIERS)
    assert not [c for m in seul["bilan_fonctionnel"]["masses"].values() for p in m["postes"] for c in p["comptes"]
                if c["numero_compte"] == "EENE"]
    assert D(avec["bilan_fonctionnel"]["bfre"]) - D(seul["bilan_fonctionnel"]["bfre"]) == D("600")


def test_effets_escomptes_de_n_1_dans_le_bilan_n_1(tmp_path):
    # n_1 = 400 : bilan N−1 BFRE +400 ; partie 2 : créances 2 600 − 400 = 2 200 (besoin).
    infos = INFORMATIONS + EFFETS.replace('n_1 = "0"', 'n_1 = "400"')
    r = tableau(tmp_path, infos, n=COURANTE_TIERS, n_1=PRECEDENTE_TIERS)
    g, total = partie_2(r)
    assert lignes_2(g["exploitation"])["creances_exploitation"] == ("2200.00", "0.00")
    # concours : (0 + 600) − (1 500 + 400) = −1 300 (besoin 1 300)
    assert lignes_2(g["tresorerie"])["concours_bancaires"] == ("1300.00", "0.00")
    assert total == "-9800.00"


@pytest.mark.parametrize("avant, apres, message", [
    ('ligne_tableau_financement = "stocks"', 'ligne_tableau_financement = "stock"', "« stock », inconnue"),
    ('ligne_tableau_financement = "stocks"', 'ligne_tableau_financement = "dettes_exploitation"',
     "qui est une ligne de la masse « passif_circulant_exploitation »"),
    ('ligne_tableau_financement = "stocks"\n', "",
     "Le poste de bilan « stocks » (masse « actif_circulant_exploitation ») n'a pas de ligne_tableau_financement"),
    ('poste_effets_escomptes_actif = "creances_clients"', 'poste_effets_escomptes_actif = "disponibilites"',
     "le poste « disponibilites » n'est pas en « actif_circulant_exploitation »"),
])
def test_configuration_de_la_partie_2_invalide(tmp_path, avant, apres, message):
    from controle_financier.configuration import charger_configuration
    texte = CONFIG.read_text(encoding="utf-8")
    assert texte.count(avant) == 1
    config = tmp_path / "config.toml"
    config.write_text(texte.replace(avant, apres), encoding="utf-8")
    r = charger_configuration(config)
    assert r.configuration is None
    assert any(message in a.message for a in r.anomalies), [a.message for a in r.anomalies]
