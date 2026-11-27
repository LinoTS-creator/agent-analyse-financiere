"""Étape 3, lot B : bilan fonctionnel (masses, FR, BFRE, BFRHE, BFR, trésorerie nette)
et contrôle croisé « tresorerie_nette ».

Tous les résultats attendus sont calculés à la main dans les commentaires.
"""

from decimal import Decimal

import pytest

from controle_financier.actions import action_suggeree
from controle_financier.anomalies import creer_anomalie
from controle_financier.bilan import CompteClasse, assembler_bilan, calculer_bilan_fonctionnel, classer_comptes_bilan
from controle_financier.controles import controle_tresorerie_nette
from controle_financier.sig import ResultatSIG, calculer_sig
from test_bilan_classement import BALANCE_BILAN, BILAN, CONFIG, GESTION
from test_configuration import MINIMAL, charger_texte
from test_sig import construire

D = Decimal
SIG_ABSENT = ResultatSIG(False, None, None, ())


def bilan_de(lignes, config=CONFIG, anomalies=()):
    balance = construire(lignes)
    return calculer_bilan_fonctionnel(balance, config, calculer_sig(balance, config), anomalies)


def montants(b):
    return (b.fr, b.bfre, b.bfrhe, b.bfr, b.tresorerie_nette_fr_bfr, b.tresorerie_nette_tresorerie)


def tout_a_null(b):
    return (b.calcule, b.resultat_exercice, b.masses) == (False, None, None) and montants(b) == (None,) * 6


# ==========================================================================
# Exemple du plan (balance du lot A + résultat 12 300 des SIG)
# ==========================================================================
#
# Masses (lot A, sans le résultat) :
#   emplois stables       71 000   ressources stables       92 500
#   actif circ. exploit.  33 300   passif circ. exploit.    20 400
#   actif circ. hors exp.  2 000   passif circ. hors exp.    9 200
#   trésorerie active     31 600   trésorerie passive        3 500
# Résultat de l'exercice (SIG) : 137 000 − 124 700 = 12 300, ajouté aux ressources
# stables : 92 500 + 12 300 = 104 800.
#   FR    = 104 800 − 71 000 = 33 800
#   BFRE  =  33 300 − 20 400 = 12 900
#   BFRHE =   2 000 −  9 200 = −7 200
#   BFR   =  12 900 −  7 200 =  5 700
#   TN (1) = FR − BFR = 33 800 − 5 700 = 28 100
#   TN (2) = 31 600 − 3 500           = 28 100   → écart 0


def test_exemple_du_plan_fr_bfr_tresorerie():
    b = bilan_de(BALANCE_BILAN)
    assert (b.calcule, b.raison, b.anomalies) == (True, None, ())
    assert b.resultat_exercice == D("12300")
    assert montants(b) == (D("33800"), D("12900"), D("-7200"), D("5700"), D("28100"), D("28100"))


def test_exemple_du_plan_montant_des_masses_resultat_compris():
    b = bilan_de(BALANCE_BILAN)
    assert {code: m.montant for code, m in b.masses.items()} == {
        "emplois_stables": D("71000"),
        "ressources_stables": D("104800"),              # 92 500 + résultat 12 300
        "actif_circulant_exploitation": D("33300"),
        "passif_circulant_exploitation": D("20400"),
        "actif_circulant_hors_exploitation": D("2000"),
        "passif_circulant_hors_exploitation": D("9200"),
        "tresorerie_active": D("31600"),
        "tresorerie_passive": D("3500"),
    }


def test_resultat_ajoute_aux_seules_ressources_stables():
    b = bilan_de(BALANCE_BILAN)
    assert b.masses["ressources_stables"].resultat_exercice == D("12300")
    assert all(m.resultat_exercice is None for code, m in b.masses.items() if code != "ressources_stables")


def test_tracabilite_chaque_compte_une_fois_et_sommes_justes():
    b = bilan_de(BALANCE_BILAN)
    vus = [c.numero_compte for m in b.masses.values() for p in m.postes for c in p.comptes]
    assert sorted(vus) == sorted(l[0] for l in BILAN)                        # 31 comptes, chacun une fois
    for m in b.masses.values():
        for p in m.postes:
            assert p.montant == sum((c.montant for c in p.comptes), D(0))
            assert CONFIG.postes_bilan[p.code].masse == m.code
        assert m.montant == sum((p.montant for p in m.postes), D(0)) + (m.resultat_exercice or D(0))


def test_detail_des_postes_de_l_exemple():
    postes = {p.code: p.montant for m in bilan_de(BALANCE_BILAN).masses.values() for p in m.postes}
    assert postes["capitaux_propres"] == D("44000")                # 40 000 + 4 000 (résultat à part)
    assert postes["amortissements_depreciations"] == D("16500")    # 15 000 + 500 + 1 000
    assert postes["dettes_financieres"] == D("30000")              # 164 (1688 en hors exploitation)
    assert postes["disponibilites"] == D("28600")                  # 28 300 + 300
    assert postes["concours_bancaires"] == D("3500")               # 5122 créditeur 1 500 + 519 2 000
    assert postes["charges_a_repartir"] == D("0")                  # poste présent même sans compte


def test_controle_tresorerie_nette_conforme_sur_l_exemple():
    c, anomalies = controle_tresorerie_nette(bilan_de(BALANCE_BILAN))
    assert (c.code, c.statut, c.attendu, c.obtenu, c.ecart, c.conforme) == \
        ("tresorerie_nette", "conforme", D("28100"), D("28100"), D("0"), True)
    assert anomalies == ()


def test_calcul_deterministe():
    assert bilan_de(BALANCE_BILAN) == bilan_de(BALANCE_BILAN)


# ==========================================================================
# Autres situations
# ==========================================================================


def test_fr_negatif_avec_bfr_negatif():
    # Type grande distribution, résultat nul (aucun compte de gestion) :
    # débits 50 000 + 5 000 + 1 000 + 14 000 = 70 000 ; crédits 10 000 + 20 000 + 40 000 = 70 000.
    lignes = [("215", "Matériel", "50000", "0"), ("101", "Capital", "0", "10000"),
              ("164", "Emprunts", "0", "20000"), ("37", "Stock de marchandises", "5000", "0"),
              ("411", "Clients", "1000", "0"), ("401", "Fournisseurs", "0", "40000"),
              ("512", "Banque", "14000", "0")]
    b = assembler_bilan(classer_comptes_bilan(construire(lignes), CONFIG).comptes, CONFIG, D("0"))
    # FR = 30 000 − 50 000 = −20 000 ; BFRE = 6 000 − 40 000 = −34 000 ; BFRHE = 0 ; BFR = −34 000
    # TN (1) = −20 000 − (−34 000) = 14 000 ; TN (2) = 14 000 − 0 = 14 000
    assert montants(b) == (D("-20000"), D("-34000"), D("0"), D("-34000"), D("14000"), D("14000"))
    assert controle_tresorerie_nette(b)[0].statut == "conforme"


def test_tresorerie_nette_negative():
    # Débits 60 000 + 8 000 + 40 000 = 108 000 ; crédits 50 000 + 20 000 + 13 000 + 25 000 = 108 000.
    lignes = [("215", "Matériel", "60000", "0"), ("101", "Capital", "0", "50000"),
              ("164", "Emprunts", "0", "20000"), ("37", "Stock de marchandises", "8000", "0"),
              ("411", "Clients", "40000", "0"), ("401", "Fournisseurs", "0", "13000"),
              ("519", "Concours bancaires courants", "0", "25000")]
    b = assembler_bilan(classer_comptes_bilan(construire(lignes), CONFIG).comptes, CONFIG, D("0"))
    # FR = 70 000 − 60 000 = 10 000 ; BFRE = 48 000 − 13 000 = 35 000 ; BFR = 35 000
    # TN (1) = 10 000 − 35 000 = −25 000 ; TN (2) = 0 − 25 000 = −25 000
    assert montants(b) == (D("10000"), D("35000"), D("0"), D("35000"), D("-25000"), D("-25000"))
    c, _ = controle_tresorerie_nette(b)
    assert (c.statut, c.attendu, c.obtenu) == ("conforme", D("-25000"), D("-25000"))


def test_controle_non_conforme_simule_en_retirant_un_poste():
    # On retire le poste « stocks » (37 : 9 000 + 31 : 4 000 = 13 000) des comptes classés,
    # comme si la configuration l'oubliait sans que le classement le signale.
    comptes = tuple(c for c in classer_comptes_bilan(construire(BALANCE_BILAN), CONFIG).comptes
                    if c.poste != "stocks")
    b = assembler_bilan(comptes, CONFIG, D("12300"))
    # BFRE = 20 300 − 20 400 = −100 ; BFR = −100 − 7 200 = −7 300 ; FR inchangé 33 800
    # obtenu = 33 800 − (−7 300) = 41 100 ; attendu = 28 100 ; écart = 41 100 − 28 100 = +13 000
    c, anomalies = controle_tresorerie_nette(b)
    assert (c.statut, c.attendu, c.obtenu, c.ecart, c.conforme) == \
        ("non_conforme", D("28100"), D("41100"), D("13000"), False)
    assert [(a.code, a.gravite.value, a.champ) for a in anomalies] == \
        [("ECART_CONTROLE_CROISE", "bloquante", "tresorerie_nette")]
    assert (anomalies[0].attendu, anomalies[0].obtenu, anomalies[0].ecart) == (D("28100"), D("41100"), D("13000"))
    assert action_suggeree(anomalies[0], CONFIG)["type"] == "ESCALADER"


@pytest.mark.parametrize("montant, statut", [("0.01", "conforme"), ("0.02", "non_conforme")])
def test_tolerance_d_un_centime_bornes_incluses(montant, statut):
    # Un emploi stable fictif de 0,01 (ou 0,02) compté en trop : FR et TN (1) baissent d'autant.
    # écart = obtenu − attendu = 28 099,99 − 28 100 = −0,01 (ou −0,02).
    comptes = classer_comptes_bilan(construire(BALANCE_BILAN), CONFIG).comptes + (
        CompteClasse("2999", "fictif", None, D(montant), "immobilisations_corporelles", D(montant), False),)
    c, anomalies = controle_tresorerie_nette(assembler_bilan(comptes, CONFIG, D("12300")))
    assert (c.statut, c.ecart, len(anomalies)) == (statut, -D(montant), 0 if statut == "conforme" else 1)


def test_mauvais_resultat_ajoute_detecte():
    # Résultat 12 000 au lieu de 12 300 : FR et TN (1) baissent de 300 ; écart = −300.
    comptes = classer_comptes_bilan(construire(BALANCE_BILAN), CONFIG).comptes
    c, anomalies = controle_tresorerie_nette(assembler_bilan(comptes, CONFIG, D("12000")))
    assert (c.statut, c.ecart) == ("non_conforme", D("-300"))
    assert [a.code for a in anomalies] == ["ECART_CONTROLE_CROISE"]


# ==========================================================================
# Bilan non calculé : tout à null
# ==========================================================================


def test_balance_partielle_tout_a_null():
    balance = construire(BALANCE_BILAN, lignes_exclues=1)
    b = calculer_bilan_fonctionnel(balance, CONFIG, calculer_sig(balance, CONFIG))
    assert tout_a_null(b) and (b.raison, b.anomalies) == ("balance_partielle", ())
    c, anomalies = controle_tresorerie_nette(b)
    assert (c.statut, c.attendu, c.obtenu, c.ecart, c.conforme, anomalies) == \
        ("non_execute", None, None, None, None, ())


def test_anomalie_bloquante_deja_connue_tout_a_null():
    bloquante = creer_anomalie("COMPTE_NON_CLASSE", "Rattachez le compte 6458.", compte="6458")
    b = bilan_de(BALANCE_BILAN, anomalies=(bloquante,))
    assert tout_a_null(b) and (b.raison, b.anomalies) == ("anomalie_bloquante", ())
    c, anomalies = controle_tresorerie_nette(b)
    assert (c.statut, c.attendu, c.obtenu, c.ecart, c.conforme, anomalies) == \
        ("non_concluant", None, None, None, None, ())


def test_avertissement_seul_n_empeche_pas_le_calcul():
    avertissement = creer_anomalie("SOLDE_ANORMAL", "Vérifiez le compte 641.", compte="641")
    assert bilan_de(BALANCE_BILAN, anomalies=(avertissement,)).fr == D("33800")


def test_compte_de_bilan_non_classe_tout_a_null():
    lignes = [l for l in BALANCE_BILAN if l[0] != "5121"] + [
        ("5121", "Banque A", "28250", "0"), ("471", "Compte d'attente", "50", "0")]      # 28 300 − 50
    b = bilan_de(lignes)
    assert tout_a_null(b) and b.raison == "anomalie_bloquante"
    assert [a.code for a in b.anomalies] == ["COMPTE_BILAN_NON_CLASSE"]
    assert controle_tresorerie_nette(b)[0].statut == "non_concluant"


def test_resultat_des_sig_non_calcule_tout_a_null():
    b = calculer_bilan_fonctionnel(construire(BALANCE_BILAN), CONFIG, SIG_ABSENT)
    assert tout_a_null(b) and b.raison == "resultat_non_calcule"
    assert controle_tresorerie_nette(b)[0].statut == "non_execute"


def test_bilan_non_configure_signale_en_information(tmp_path):
    config = charger_texte(tmp_path, MINIMAL).configuration
    b = bilan_de(GESTION + BILAN, config=config)
    assert tout_a_null(b) and b.raison == "bilan_non_configure"
    assert [(a.code, a.gravite.value) for a in b.anomalies] == [("BILAN_NON_CONFIGURE", "information")]
    assert action_suggeree(b.anomalies[0], config)["type"] == "AUCUNE"
    assert controle_tresorerie_nette(b)[0].statut == "non_execute"


def test_bilan_non_configure_signale_meme_sur_balance_partielle(tmp_path):
    config = charger_texte(tmp_path, MINIMAL).configuration
    balance = construire(BALANCE_BILAN, lignes_exclues=1)
    b = calculer_bilan_fonctionnel(balance, config, SIG_ABSENT)
    assert b.raison == "bilan_non_configure" and [a.code for a in b.anomalies] == ["BILAN_NON_CONFIGURE"]
