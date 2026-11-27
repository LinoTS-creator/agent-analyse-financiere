"""Étape 3, lot C : ratios, RATIO_NON_CALCULABLE, et clés de configuration des ratios.

Valeurs attendues calculées à la main en commentaire (arrondi à 2 décimales, au plus proche).
"""

from decimal import Decimal, localcontext
from pathlib import Path

import pytest

from controle_financier.actions import action_suggeree
from controle_financier.anomalies import creer_anomalie
from controle_financier.bilan import calculer_bilan_fonctionnel
from controle_financier.caf import calculer_caf
from controle_financier.montants import arrondir_centime
from controle_financier.ratios import calculer_ratios
from controle_financier.sig import calculer_sig
from test_bilan_classement import BALANCE_BILAN, BILAN_MINIMAL, CHEMIN, CONFIG
from test_configuration import MINIMAL, charger_texte, codes
from test_sig import construire

D = Decimal
TEXTE_REEL = CHEMIN.read_text(encoding="utf-8")


def ratios_de(lignes, config=CONFIG, anomalies=(), lignes_exclues=0):
    balance = construire(lignes, lignes_exclues=lignes_exclues)
    sig, caf = calculer_sig(balance, config), calculer_caf(balance, config)
    bilan = calculer_bilan_fonctionnel(balance, config, sig, anomalies)
    return calculer_ratios(balance, config, sig, caf, bilan, anomalies)


def arrondis(r):
    return {code: None if x.valeur is None else arrondir_centime(x.valeur) for code, x in r.ratios.items()}


def remplacer(lignes, compte, nouvelle):
    """Remplace la ligne du compte (ou la retire si nouvelle est None)."""
    resultat = [l for l in lignes if l[0] != compte]
    return resultat + ([nouvelle] if nouvelle else [])


# ==========================================================================
# Exemple du plan
# ==========================================================================
# SIG : MC 29 000 ; VA 59 500 ; EBE 17 700 ; résultat net 12 300 ; CAF 14 500.
# CA = 70 000 (707) + 55 000 (701) = 125 000. Charges de personnel 42 000.
# CP = 44 000 (101 + 1061) + 12 300 = 56 300 ; DF = 30 000 (164 ; 1688 hors exploitation).
#
#  1. taux de marge  = 29 000 ÷ 70 000 × 100        = 41,428… → 41,43 %
#  2. taux d'EBE     = 17 700 ÷ 125 000 × 100       = 14,16 %
#  3. personnel / VA = 42 000 ÷ 59 500 × 100        = 70,588… → 70,59 %
#  4. EBE / VA       = 17 700 ÷ 59 500 × 100        = 29,747… → 29,75 %
#  5. rentabilité    = 12 300 ÷ 125 000 × 100       = 9,84 %
#  6. CAF / CA       = 14 500 ÷ 125 000 × 100       = 11,60 %
#  7. autonomie      = 56 300 ÷ 86 300 × 100        = 65,237… → 65,24 %
#  8. remboursement  = 30 000 ÷ 14 500              = 2,068… → 2,07 ans
#  9. délai clients  = 18 000 ÷ (125 000 × 1,2) × 360 = 18 000 ÷ 150 000 × 360 = 43,20 j
# 10. délai fourn.   = 12 000 ÷ (65 500 × 1,2) × 360  = 12 000 ÷ 78 600 × 360  = 54,961… → 54,96 j
#     achats HT = 607 40 000 − 6097 1 000 + 601 15 000 + 606 3 000 + 613 6 000 + 622 2 500 = 65 500
# 11. marchandises : SF = 9 000 (37) ; SI = 9 000 + 2 000 (6037) = 11 000 ; moyen 10 000 ;
#     10 000 ÷ 41 000 × 360 = 87,804… → 87,80 j
# 12. matières : SF = 4 000 (31) ; SI = 4 000 − 500 (6031 créditeur) = 3 500 ; moyen 3 750 ;
#     consommation = 601 15 000 − 6031 500 = 14 500 ; 3 750 ÷ 14 500 × 360 = 93,103… → 93,10 j

ATTENDUS_EXEMPLE = {
    "taux_marge_commerciale": D("41.43"), "taux_ebe": D("14.16"), "part_personnel_va": D("70.59"),
    "part_ebe_va": D("29.75"), "rentabilite_nette": D("9.84"), "caf_sur_ca": D("11.60"),
    "autonomie_financiere": D("65.24"), "capacite_remboursement": D("2.07"), "delai_clients": D("43.20"),
    "delai_fournisseurs": D("54.96"), "rotation_stocks_marchandises": D("87.80"),
    "rotation_stocks_matieres": D("93.10"),
}


def test_exemple_du_plan_douze_ratios():
    r = ratios_de(BALANCE_BILAN)
    assert (r.calcule, r.raison, r.anomalies) == (True, None, ())
    assert arrondis(r) == ATTENDUS_EXEMPLE                      # même ordre, mêmes valeurs


def test_exemple_numerateurs_et_denominateurs_traces():
    x = ratios_de(BALANCE_BILAN).ratios
    assert (x["autonomie_financiere"].numerateur, x["autonomie_financiere"].denominateur) == (D("56300"), D("86300"))
    assert (x["delai_fournisseurs"].numerateur, x["delai_fournisseurs"].denominateur) == (D("12000"), D("78600"))
    assert (x["rotation_stocks_matieres"].numerateur, x["rotation_stocks_matieres"].denominateur) == (D("3750"), D("14500"))
    assert (x["delai_clients"].multiplicateur, x["taux_ebe"].multiplicateur) == (D("360"), D("100"))
    assert [x[c].unite for c in ("taux_ebe", "capacite_remboursement", "delai_clients")] == ["%", "années", "jours"]


def test_precision_complete_arrondi_seulement_en_sortie():
    v = ratios_de(BALANCE_BILAN).ratios["taux_marge_commerciale"].valeur
    assert v == D("41.42857142857142857142857143")              # 28 chiffres significatifs, pas 41.43
    assert arrondir_centime(v) == D("41.43")


def test_precision_independante_du_contexte_decimal_ambiant():
    with localcontext() as ctx:
        ctx.prec = 4
        v = ratios_de(BALANCE_BILAN).ratios["taux_marge_commerciale"].valeur
    assert v == D("41.42857142857142857142857143")


# ==========================================================================
# Cas particuliers
# ==========================================================================
# Personnel + 30 000 (641 : 60 000), banque 5121 : 28 300 − 30 000 = −1 700 (créditrice).
PERSONNEL_EN_PLUS = remplacer(remplacer(BALANCE_BILAN, "641", ("641", "Rémunérations du personnel", "60000", "0")),
                              "5121", ("5121", "Banque A", "0", "1700"))


def test_ebe_negatif_donne_un_taux_negatif_pas_null():
    # EBE = 17 700 − 30 000 = −12 300 ; −12 300 ÷ 125 000 × 100 = −9,84 %
    # EBE / VA = −12 300 ÷ 59 500 × 100 = −20,672… → −20,67 % ; personnel / VA = 72 000 ÷ 59 500 = 121,01 %
    a = arrondis(ratios_de(PERSONNEL_EN_PLUS))
    assert (a["taux_ebe"], a["part_ebe_va"], a["part_personnel_va"]) == (D("-9.84"), D("-20.67"), D("121.01"))


def test_caf_negative_capacite_de_remboursement_null():
    # CAF = 14 500 − 30 000 = −15 500 ≤ 0 → capacité null ; CAF / CA = −15 500 ÷ 125 000 = −12,40 %
    # Autonomie : CP = 44 000 + (12 300 − 30 000) = 26 300 ; 26 300 ÷ 56 300 = 46,713… → 46,71 %
    r = ratios_de(PERSONNEL_EN_PLUS)
    a = arrondis(r)
    assert (a["capacite_remboursement"], a["caf_sur_ca"], a["autonomie_financiere"]) == (None, D("-12.40"), D("46.71"))
    assert [(x.code, x.gravite.value, x.champ, x.obtenu) for x in r.anomalies] == \
        [("RATIO_NON_CALCULABLE", "information", "capacite_remboursement", D("-15500"))]
    assert action_suggeree(r.anomalies[0], CONFIG)["type"] == "AUCUNE"


def test_va_nulle_parts_dans_la_va_null():
    # Achats non stockés + 59 500 (606 : 62 500) : VA = 59 500 − 59 500 = 0 → les deux parts dans la VA null.
    # CAF = 14 500 − 59 500 = −45 000 → capacité null aussi. Banque : 28 300 − 59 500 = −31 200.
    lignes = remplacer(remplacer(BALANCE_BILAN, "606", ("606", "Achats non stockés", "62500", "0")),
                       "5121", ("5121", "Banque A", "0", "31200"))
    r = ratios_de(lignes)
    a = arrondis(r)
    assert (a["part_personnel_va"], a["part_ebe_va"], a["capacite_remboursement"]) == (None, None, None)
    assert r.ratios["part_personnel_va"].denominateur == D("0")
    assert [x.champ for x in r.anomalies] == ["part_personnel_va", "part_ebe_va", "capacite_remboursement"]
    assert a["taux_ebe"] == D("-33.44")                          # EBE −41 800 ÷ 125 000 × 100


def test_sans_ventes_de_marchandises_taux_de_marge_null():
    # 707 retiré (70 000) ; banque 28 300 − 70 000 = −41 700. Ventes de marchandises = 0 → taux de marge null.
    # CA = 55 000 ; CAF = 14 500 − 70 000 = −55 500 → capacité null.
    # MC = 0 − 41 000 = −41 000, donc VA = 56 500 − 41 000 − 26 000 = −10 500 ≤ 0 → les deux parts dans la VA null.
    lignes = remplacer(remplacer(BALANCE_BILAN, "707", None), "5121", ("5121", "Banque A", "0", "41700"))
    r = ratios_de(lignes)
    a = arrondis(r)
    assert a["taux_marge_commerciale"] is None
    assert [x.champ for x in r.anomalies] == ["taux_marge_commerciale", "part_personnel_va", "part_ebe_va",
                                              "capacite_remboursement"]
    assert a["delai_clients"] == D("98.18")                      # 18 000 ÷ (55 000 × 1,2) × 360 = 98,181…


def test_sans_compte_de_variation_de_stock_si_egal_sf():
    # 6037 retiré (2 000) ; banque 28 300 + 2 000 = 30 300. SI = SF = 9 000 ; stock moyen 9 000.
    # Coût d'achat des marchandises vendues = 40 000 − 1 000 = 39 000 ; 9 000 ÷ 39 000 × 360 = 83,076… → 83,08 j
    lignes = remplacer(remplacer(BALANCE_BILAN, "6037", None), "5121", ("5121", "Banque A", "30300", "0"))
    x = ratios_de(lignes).ratios["rotation_stocks_marchandises"]
    assert (x.numerateur, x.denominateur, arrondir_centime(x.valeur)) == (D("9000"), D("39000"), D("83.08"))


def test_denominateur_negatif_aussi_null():
    # Même règle pour un dénominateur < 0 que pour un dénominateur nul (vu avec la CAF négative) ;
    # ici l'autonomie a CP + DF > 0 : calculée.
    r = ratios_de(PERSONNEL_EN_PLUS)
    assert r.ratios["capacite_remboursement"].denominateur < 0 and r.ratios["capacite_remboursement"].valeur is None


# ==========================================================================
# Tout à null
# ==========================================================================


def tout_a_null(r, raison):
    return (r.calcule, r.raison, r.ratios, r.anomalies) == (False, raison, None, ())


def test_anomalie_bloquante_deja_connue_tout_a_null():
    bloquante = creer_anomalie("COMPTE_NON_CLASSE", "Rattachez le compte 6458.", compte="6458")
    assert tout_a_null(ratios_de(BALANCE_BILAN, anomalies=(bloquante,)), "anomalie_bloquante")


def test_ecart_de_controle_croise_tout_a_null():
    ecart = creer_anomalie("ECART_CONTROLE_CROISE", "Écart.", champ="tresorerie_nette")
    assert tout_a_null(ratios_de(BALANCE_BILAN, anomalies=(ecart,)), "anomalie_bloquante")


def test_compte_de_bilan_non_classe_tout_a_null():
    lignes = remplacer(BALANCE_BILAN, "5121", ("5121", "Banque A", "28250", "0")) + [
        ("471", "Compte d'attente", "50", "0")]
    assert tout_a_null(ratios_de(lignes), "anomalie_bloquante")


def test_balance_partielle_tout_a_null():
    assert tout_a_null(ratios_de(BALANCE_BILAN, lignes_exclues=1), "bilan_non_calcule")


def test_sans_section_ratios_tout_a_null_et_signale(tmp_path):
    # Modifié à la validation du lot C : l'absence de [ratios] est signalée par RATIOS_NON_CONFIGURES.
    config = charger_texte(tmp_path, MINIMAL + BILAN_MINIMAL).configuration
    assert config.ratios is None
    r = ratios_de(BALANCE_BILAN, config=config)
    assert (r.calcule, r.raison, r.ratios) == (False, "ratios_non_configures", None)
    assert [(a.code, a.gravite.value) for a in r.anomalies] == [("RATIOS_NON_CONFIGURES", "information")]
    assert action_suggeree(r.anomalies[0], config)["type"] == "AUCUNE"


def test_fichier_plan_sig_contient_la_section_ratios():
    import tomllib
    donnees = tomllib.loads(TEXTE_REEL)
    assert "ratios" in donnees and donnees["ratios"]["elements"]


# ==========================================================================
# Configuration : postes des ratios dans [bilan] et section [ratios]
# ==========================================================================


def test_configuration_reelle_postes_et_parametres_des_ratios():
    assert CONFIG.poste_capitaux_propres == "capitaux_propres"
    assert CONFIG.postes_dettes_financieres == ("dettes_financieres",)
    assert (CONFIG.ratios.taux_tva, CONFIG.ratios.jours) == (D("0.20"), D("360"))
    assert CONFIG.ratios.racines["comptes_clients"] == ("411", "413", "416", "418")


@pytest.mark.parametrize("avant, apres, extrait", [
    ('poste_capitaux_propres = "capitaux"', 'poste_capitaux_propres = "fonds_propres"',
     "poste_capitaux_propres : « fonds_propres » n'est pas un poste de bilan"),
    ('postes_dettes_financieres = ["emprunts"]', 'postes_dettes_financieres = ["emprunt"]',
     "postes_dettes_financieres : « emprunt » n'est pas un poste de bilan"),
    ('postes_dettes_financieres = ["emprunts"]', 'postes_dettes_financieres = ["banque"]',
     "pas en ressources stables"),
    ('postes_dettes_financieres = ["emprunts"]', 'postes_dettes_financieres = ["capitaux"]', "deux fois"),
    ('postes_dettes_financieres = ["emprunts"]', 'postes_dettes_financieres = []', "liste non vide"),
    ('poste_capitaux_propres = "capitaux"\n', '', "doit contenir poste_capitaux_propres"),
])
def test_postes_des_ratios_invalides_refuses(tmp_path, avant, apres, extrait):
    texte = (MINIMAL + BILAN_MINIMAL).replace(avant, apres)
    assert texte != MINIMAL + BILAN_MINIMAL
    r = charger_texte(tmp_path, texte)
    assert "CONFIG_INVALIDE" in codes(r) and r.configuration is None
    assert any(extrait in a.message for a in r.anomalies), [a.message for a in r.anomalies]


@pytest.mark.parametrize("avant, apres, extrait", [
    ('poste_capitaux_propres = "capitaux_propres"', 'poste_capitaux_propres = "capital"', "n'est pas un poste de bilan"),
    ('taux_tva = "0.20"', 'taux_tva = "0,20"', "taux_tva doit être un texte décimal"),
    ('taux_tva = "0.20"', 'taux_tva = 0.20', "taux_tva doit être un texte décimal"),
    ('jours = 360', 'jours = 0', "jours doit être un entier positif"),
    ('comptes_clients = ["411", "413", "416", "418"]', 'comptes_clients = ["41", "411"]', "411 est comprise dans 41"),
    ('comptes_clients = ["411", "413", "416", "418"]', 'comptes_clients = ["611"]', "n'est pas d'une classe de bilan"),
    ('stock_marchandises = ["37"]', 'stock_marchandises = []', "liste non vide"),
    ('variation_stock_matieres = ["6031", "6032"]', 'variation_stock_matieres = ["31"]', "n'est pas d'une classe de gestion"),
])
def test_configuration_reelle_modifiee_refusee(tmp_path, avant, apres, extrait):
    assert TEXTE_REEL.count(avant) == 1
    r = charger_texte(tmp_path, TEXTE_REEL.replace(avant, apres))
    assert r.configuration is None
    assert any(extrait in a.message for a in r.anomalies), [a.message for a in r.anomalies]


def test_section_ratios_sans_bilan_refusee(tmp_path):
    ratios = TEXTE_REEL[TEXTE_REEL.index("\n[ratios]\n"):]
    r = charger_texte(tmp_path, MINIMAL + ratios)
    messages = [a.message for a in r.anomalies]
    assert r.configuration is None
    assert any("exige la section [bilan]" in m for m in messages)
    # Modifié à la validation du lot C : les codes passent par [ratios.elements].
    assert any("ventes_marchandises = « ventes_marchandises » n'est pas une rubrique utilisable" in m for m in messages)


# ==========================================================================
# Validation du lot C : arrondi, correspondance des éléments, délais compte par compte
# ==========================================================================


def test_arrondi_d_une_demie_au_troisieme_chiffre_vers_le_haut():
    # 758 + 75 931,25 (produits divers : 76 131,25) ; banque 28 300 + 75 931,25 = 104 231,25.
    # Résultat net = 12 300 + 75 931,25 = 88 231,25 ; 88 231,25 ÷ 125 000 × 100 = 70,585 exactement.
    lignes = remplacer(remplacer(BALANCE_BILAN, "758", ("758", "Produits divers", "0", "76131.25")),
                       "5121", ("5121", "Banque A", "104231.25", "0"))
    x = ratios_de(lignes).ratios["rentabilite_nette"]
    assert x.valeur == D("70.585")
    assert x.valeur_arrondie == D("70.59")                       # ROUND_HALF_UP, pas 70,58 (arrondi bancaire)


def test_arrondi_d_une_demie_negative_vers_l_exterieur():
    # 651 + 100 531,25 (redevances : 100 931,25) ; banque 28 300 − 100 531,25 = −72 231,25 (créditrice).
    # Résultat net = 12 300 − 100 531,25 = −88 231,25 ; ÷ 125 000 × 100 = −70,585 exactement → −70,59.
    lignes = remplacer(remplacer(BALANCE_BILAN, "651", ("651", "Redevances", "100931.25", "0")),
                       "5121", ("5121", "Banque A", "0", "72231.25"))
    x = ratios_de(lignes).ratios["rentabilite_nette"]
    assert (x.valeur, x.valeur_arrondie) == (D("-70.585"), D("-70.59"))


def test_fournisseur_debiteur_ne_change_pas_le_delai_fournisseurs():
    # 401DUPONT débiteur 250 (avance versée) ; banque 28 300 − 250 = 28 050.
    # Fournisseurs créditeurs seulement : 12 000 (inchangé) → 12 000 ÷ 78 600 × 360 = 54,96 j.
    lignes = remplacer(BALANCE_BILAN, "5121", ("5121", "Banque A", "28050", "0")) + [
        ("401DUPONT", "Fournisseur DUPONT (avance)", "250", "0")]
    x = ratios_de(lignes).ratios["delai_fournisseurs"]
    assert (x.numerateur, x.valeur_arrondie) == (D("12000"), D("54.96"))


def test_client_crediteur_ne_change_pas_le_delai_clients():
    # 411MARTIN créditeur 300 (client qui a trop payé) ; banque 28 300 + 300 = 28 600.
    # Clients débiteurs seulement : 18 000 (inchangé) → 43,20 j.
    lignes = remplacer(BALANCE_BILAN, "5121", ("5121", "Banque A", "28600", "0")) + [
        ("411MARTIN", "Client MARTIN (trop-perçu)", "0", "300")]
    x = ratios_de(lignes).ratios["delai_clients"]
    assert (x.numerateur, x.valeur_arrondie) == (D("18000"), D("43.20"))


def test_aucun_code_de_rubrique_ou_de_sig_dans_ratios_py():
    import controle_financier.ratios as module
    source = Path(module.__file__).read_text(encoding="utf-8")
    for code in ("excedent_brut_exploitation", "soustractive", "sig_resultat_net"):
        assert code not in source, code


def test_sig_renomme_dans_tout_le_fichier_memes_ratios(tmp_path):
    # Si l'on renomme l'EBE partout dans le TOML (formules, CAF, [ratios.elements]), rien ne change.
    texte = TEXTE_REEL.replace("excedent_brut_exploitation", "ebe_renomme")
    config = charger_texte(tmp_path, texte).configuration
    assert config is not None and config.ratios.elements["ebe"] == "ebe_renomme"
    assert arrondis(ratios_de(BALANCE_BILAN, config=config)) == ATTENDUS_EXEMPLE


@pytest.mark.parametrize("avant, apres, extrait", [
    ('ebe = "excedent_brut_exploitation"', 'ebe = "ebe"', "ebe = « ebe » n'est pas un SIG"),
    ('ebe = "excedent_brut_exploitation"', 'ebe = "charges_personnel"', "n'est pas un SIG"),
    ('charges_personnel = "charges_personnel"', 'charges_personnel = "valeur_ajoutee"', "n'est pas une rubrique utilisable"),
    ('charges_personnel = "charges_personnel"', 'charges_personnel = "a_ventiler"', "n'est pas une rubrique utilisable"),
    ('caf = "soustractive"', 'caf = "directe"', "n'est pas une méthode de CAF"),
    ('caf = "soustractive"', 'caf = "soustractive"\nmarge_brute = "marge_commerciale"', "« marge_brute » est inconnu"),
    ('production_vendue = "production_vendue"', '', "l'élément « production_vendue » est absent"),
])
def test_table_des_elements_invalide_refusee(tmp_path, avant, apres, extrait):
    debut = TEXTE_REEL.index("[ratios.elements]")
    assert TEXTE_REEL[debut:].count(avant) == 1
    texte = TEXTE_REEL[:debut] + TEXTE_REEL[debut:].replace(avant, apres)
    r = charger_texte(tmp_path, texte)
    assert r.configuration is None
    assert any(extrait in a.message for a in r.anomalies), [a.message for a in r.anomalies]
