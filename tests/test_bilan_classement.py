"""Étape 3, lot A : rattachement des comptes de bilan (classes 1 à 5) et classement.

Les rattachements attendus viennent du plan validé (étape 3) et des corrections de
l'utilisateur (448, 4458, 4686, 4687, 44562). Les montants sont calculés à la main
en commentaire.
"""

from decimal import Decimal
from pathlib import Path

import pytest

from controle_financier.actions import action_suggeree
from controle_financier.bilan import classer_comptes_bilan
from controle_financier.configuration import MASSES_BILAN, charger_configuration
from controle_financier.sortie import analyser
from test_configuration import MINIMAL, charger_texte, codes
from test_correction import DATE, ecrire
from test_sig import PETITE_BALANCE, construire

CHEMIN = Path(__file__).parent.parent / "config" / "plan_sig.toml"
CONFIG = charger_configuration(CHEMIN).configuration

# --------------------------------------------------------------------------
# Balance de l'exemple du plan : comptes de gestion de PETITE_BALANCE (résultat
# 137 000 − 124 700 = 12 300) + comptes de bilan de solde net 12 300 :
# débits 117 600 + 20 300 (5121 porté à 28 300) = 137 900 ; crédits 125 600.
# --------------------------------------------------------------------------
GESTION = [l for l in PETITE_BALANCE if l[0][0] in "67"]
BILAN = [
    ("211", "Terrains", "20000", "0"),
    ("2154", "Matériel industriel", "50000", "0"),
    ("2815", "Amortissements du matériel", "0", "15000"),
    ("275", "Dépôts et cautionnements", "1000", "0"),
    ("101", "Capital", "0", "40000"),
    ("1061", "Réserve légale", "0", "4000"),
    ("164", "Emprunts", "0", "30000"),
    ("1688", "Intérêts courus sur emprunts", "0", "300"),
    ("151", "Provisions pour risques", "0", "2000"),
    ("37", "Stock de marchandises", "9000", "0"),
    ("31", "Stock de matières premières", "4000", "0"),
    ("397", "Dépréciation des stocks de marchandises", "0", "500"),
    ("411", "Clients", "18000", "0"),
    ("491", "Dépréciation des comptes clients", "0", "1000"),
    ("4191", "Avances reçues des clients", "0", "600"),
    ("401", "Fournisseurs", "0", "12000"),
    ("404", "Fournisseurs d'immobilisations", "0", "3000"),
    ("409", "Fournisseurs débiteurs", "400", "0"),
    ("421", "Personnel, rémunérations dues", "0", "2500"),
    ("431", "Sécurité sociale", "0", "1800"),
    ("44566", "TVA déductible sur biens et services", "1200", "0"),
    ("44571", "TVA collectée", "0", "3500"),
    ("444", "État, impôt sur les bénéfices", "0", "900"),
    ("486", "Charges constatées d'avance", "700", "0"),
    ("462", "Créances sur cessions d'immobilisations", "2000", "0"),
    ("455", "Associés, comptes courants", "0", "5000"),
    ("503", "Valeurs mobilières de placement", "3000", "0"),
    ("5121", "Banque A", "28300", "0"),
    ("5122", "Banque B (découvert)", "0", "1500"),
    ("519", "Concours bancaires courants", "0", "2000"),
    ("53", "Caisse", "300", "0"),
]
BALANCE_BILAN = GESTION + BILAN


def classement(lignes):
    return classer_comptes_bilan(construire(lignes), CONFIG)


def par_compte(r):
    return {c.numero_compte: c for c in r.comptes}


def totaux_par_masse(r):
    totaux = {m: Decimal("0") for m in MASSES_BILAN}
    for c in r.comptes:
        totaux[CONFIG.postes_bilan[c.poste].masse] += c.montant
    return totaux


# ==========================================================================
# Configuration réelle : rattachements
# ==========================================================================


def test_fichier_plan_sig_contient_la_section_bilan():
    # Garde-fou : [bilan] est facultative pour le chargement, mais la configuration réelle doit l'avoir.
    import tomllib
    with CHEMIN.open("rb") as f:
        donnees = tomllib.load(f)
    assert "bilan" in donnees and donnees["bilan"]["postes"]


def test_configuration_reelle_valide_avec_bilan():
    r = charger_configuration(CHEMIN)
    assert r.anomalies == ()
    assert CONFIG.bilan_configure
    assert CONFIG.classes_bilan == ("1", "2", "3", "4", "5")
    assert CONFIG.bilan_resultat == "resultat_net"


@pytest.mark.parametrize("compte, poste, inverse", [
    # emplois stables
    ("2154", "immobilisations_corporelles", None), ("205", "immobilisations_incorporelles", None),
    ("275", "immobilisations_financieres", None), ("4816", "charges_a_repartir", None),
    # ressources stables
    ("101", "capitaux_propres", None), ("109", "capitaux_propres", None), ("120", "capitaux_propres", None),
    ("129", "capitaux_propres", None), ("131", "capitaux_propres", None), ("145", "capitaux_propres", None),
    ("2815", "amortissements_depreciations", None), ("397", "amortissements_depreciations", None),
    ("491", "amortissements_depreciations", None), ("590", "amortissements_depreciations", None),
    ("151", "provisions_risques_charges", None), ("164", "dettes_financieres", None),
    ("169", "dettes_financieres", None),
    # actif circulant d'exploitation
    ("37", "stocks", None), ("31", "stocks", None), ("355", "stocks", None),
    ("409", "fournisseurs_debiteurs", "dettes_fournisseurs"),
    ("411", "creances_clients", "avances_recues_clients"), ("418", "creances_clients", "avances_recues_clients"),
    ("425", "autres_creances_exploitation", "dettes_sociales"),
    ("44566", "autres_creances_exploitation", "dettes_fiscales_exploitation"),
    ("44567", "autres_creances_exploitation", "dettes_fiscales_exploitation"),
    ("4458", "autres_creances_exploitation", "dettes_fiscales_exploitation"),       # selon le sens du solde
    ("486", "charges_constatees_avance", None),
    # actif circulant hors exploitation
    ("44562", "creances_hors_exploitation", None),                                    # TVA sur immobilisations
    ("441", "creances_hors_exploitation", None), ("4562", "creances_hors_exploitation", None),
    ("462", "creances_hors_exploitation", None), ("465", "creances_hors_exploitation", None),
    ("467", "creances_hors_exploitation", "dettes_hors_exploitation"),
    ("4687", "creances_hors_exploitation", None), ("476", "creances_hors_exploitation", None),
    # trésorerie active
    ("503", "valeurs_mobilieres_placement", None), ("512", "disponibilites", "concours_bancaires"),
    ("53", "disponibilites", None), ("54", "disponibilites", None),
    # passif circulant d'exploitation
    ("401", "dettes_fournisseurs", "fournisseurs_debiteurs"), ("408", "dettes_fournisseurs", "fournisseurs_debiteurs"),
    ("4191", "avances_recues_clients", "creances_clients"), ("421", "dettes_sociales", "autres_creances_exploitation"),
    ("431", "dettes_sociales", "autres_creances_exploitation"),
    ("4455", "dettes_fiscales_exploitation", "autres_creances_exploitation"),
    ("44571", "dettes_fiscales_exploitation", "autres_creances_exploitation"),
    ("447", "dettes_fiscales_exploitation", "autres_creances_exploitation"),
    ("448", "dettes_fiscales_exploitation", "autres_creances_exploitation"),
    ("487", "produits_constates_avance", None),
    # passif circulant hors exploitation
    ("1688", "dettes_hors_exploitation", None), ("269", "dettes_hors_exploitation", None),
    ("404", "dettes_hors_exploitation", None), ("405", "dettes_hors_exploitation", None),
    ("444", "dettes_hors_exploitation", "creances_hors_exploitation"),
    ("455", "dettes_hors_exploitation", "creances_hors_exploitation"),
    ("457", "dettes_hors_exploitation", None), ("4686", "dettes_hors_exploitation", None),
    ("477", "dettes_hors_exploitation", None), ("509", "dettes_hors_exploitation", None),
    # trésorerie passive
    ("519", "concours_bancaires", None),
])
def test_rattachement_par_racine_la_plus_longue(compte, poste, inverse):
    r = CONFIG.rattachement_bilan(compte)
    assert (r.poste, r.si_solde_inverse) == (poste, inverse)


@pytest.mark.parametrize("compte", ["18", "181", "471", "472", "473", "474", "475", "488", "58", "580", "24", "25"])
def test_comptes_volontairement_non_rattaches(compte):
    assert CONFIG.rattachement_bilan(compte) is None


def test_tous_les_postes_inverses_sont_de_l_autre_cote():
    for r in CONFIG.index_racines_bilan.values():
        if r.si_solde_inverse:
            assert CONFIG.postes_bilan[r.poste].cote != CONFIG.postes_bilan[r.si_solde_inverse].cote, r


def test_chaque_masse_a_au_moins_un_poste():
    assert {p.masse for p in CONFIG.postes_bilan.values()} == set(MASSES_BILAN)


# ==========================================================================
# Validation de la section [bilan] (configuration minimale de test_configuration)
# ==========================================================================

BILAN_MINIMAL = '''
[bilan]
classes = ["1", "5"]
resultat = "marge"
poste_capitaux_propres = "capitaux"
postes_dettes_financieres = ["emprunts"]
[bilan.postes.capitaux]
libelle = "Capitaux"
masse = "ressources_stables"
racines = [{ racine = "10", commentaire = "" }]
[bilan.postes.emprunts]
libelle = "Emprunts"
masse = "ressources_stables"
racines = [{ racine = "16", commentaire = "" }]
[bilan.postes.banque]
libelle = "Banque"
masse = "tresorerie_active"
racines = [{ racine = "512", commentaire = "", si_solde_inverse = "decouvert" }]
[bilan.postes.decouvert]
libelle = "Découvert"
masse = "tresorerie_passive"
racines = [{ racine = "519", commentaire = "" }]
'''


def test_bilan_minimal_valide(tmp_path):
    r = charger_texte(tmp_path, MINIMAL + BILAN_MINIMAL)
    assert r.anomalies == ()
    assert r.configuration.rattachement_bilan("5121").si_solde_inverse == "decouvert"


def test_section_bilan_facultative(tmp_path):
    r = charger_texte(tmp_path, MINIMAL)
    assert r.anomalies == () and not r.configuration.bilan_configure


@pytest.mark.parametrize("avant, apres, extrait", [
    ('masse = "tresorerie_passive"', 'masse = "tresorerie"', "masse « tresorerie » inconnue"),
    ('racine = "519"', 'racine = "51x"', "que des chiffres"),
    ('racine = "519"', 'racine = "419"', "n'est pas d'une classe de bilan"),
    ('si_solde_inverse = "decouvert"', 'si_solde_inverse = "inconnu"', "n'est pas un poste de bilan"),
    ('si_solde_inverse = "decouvert"', 'si_solde_inverse = "banque"', "du même côté"),
    ('resultat = "marge"', 'resultat = "benefice"', "ne désigne aucun SIG"),
    ('classes = ["1", "5"]', 'classes = ["1", "6"]', "une classe est soit de gestion, soit de bilan"),
    ('classes = ["1", "5"]', 'classes = ["15"]', "classes à un chiffre"),
])
def test_bilan_invalide_refuse(tmp_path, avant, apres, extrait):
    texte = (MINIMAL + BILAN_MINIMAL).replace(avant, apres)
    assert apres in texte
    r = charger_texte(tmp_path, texte)
    assert "CONFIG_INVALIDE" in codes(r) and r.configuration is None
    assert any(extrait in a.message for a in r.anomalies), [a.message for a in r.anomalies]


def test_meme_racine_dans_deux_postes_conflit(tmp_path):
    texte = (MINIMAL + BILAN_MINIMAL).replace('racines = [{ racine = "519", commentaire = "" }]',
                                              'racines = [{ racine = "512", commentaire = "" }]')
    r = charger_texte(tmp_path, texte)
    assert codes(r) == ["CONFIG_CONFLIT_RACINE"] and r.anomalies[0].compte == "512"


def test_bilan_sans_poste_refuse(tmp_path):
    r = charger_texte(tmp_path, MINIMAL + '[bilan]\nclasses = ["1"]\nresultat = "marge"\n')
    assert codes(r) == ["CONFIG_INVALIDE"]


# ==========================================================================
# Classement compte par compte
# ==========================================================================


def test_balance_de_l_exemple_equilibree():
    # Débits : gestion 126 200 (classe 6 débitrice) + bilan 137 900 = 264 100.
    # Crédits : gestion 138 500 (137 000 de produits + 6097 1 000 + 6031 500) + bilan 125 600 = 264 100.
    b = construire(BALANCE_BILAN)
    assert sum((l.debit for l in b.lignes), Decimal(0)) == Decimal("264100")
    assert sum((l.credit for l in b.lignes), Decimal(0)) == Decimal("264100")


def test_exemple_du_plan_classement_complet_et_totaux_par_masse():
    r = classement(BALANCE_BILAN)
    assert r.execute and r.anomalies == ()
    assert len(r.comptes) == len(BILAN)                     # chaque compte de bilan classé une fois
    # Calculs à la main (exemple du plan, résultat de l'exercice NON compris : il vient des SIG au lot B)
    assert totaux_par_masse(r) == {
        "emplois_stables": Decimal("71000"),                  # 20 000 + 50 000 + 1 000
        "ressources_stables": Decimal("92500"),               # 40 000 + 4 000 + 16 500 + 2 000 + 30 000
        "actif_circulant_exploitation": Decimal("33300"),     # 9 000 + 4 000 + 18 000 + 400 + 1 200 + 700
        "passif_circulant_exploitation": Decimal("20400"),    # 12 000 + 600 + 2 500 + 1 800 + 3 500
        "actif_circulant_hors_exploitation": Decimal("2000"), # 462
        "passif_circulant_hors_exploitation": Decimal("9200"),# 3 000 + 900 + 5 000 + 300
        "tresorerie_active": Decimal("31600"),                # 3 000 + 28 300 + 300
        "tresorerie_passive": Decimal("3500"),                # 1 500 + 2 000
    }
    # Actif 71 000 + 33 300 + 2 000 + 31 600 = 137 900 ; passif 92 500 + 20 400 + 9 200 + 3 500 = 125 600 ;
    # différence 12 300 = résultat de l'exercice (classe 7 − classe 6).
    t = totaux_par_masse(r)
    actif = sum(t[m] for m, cote in MASSES_BILAN.items() if cote == "actif")
    passif = sum(t[m] for m, cote in MASSES_BILAN.items() if cote == "passif")
    assert (actif, passif, actif - passif) == (Decimal("137900"), Decimal("125600"), Decimal("12300"))


def test_amortissements_et_depreciations_en_ressources_stables_montant_positif():
    c = par_compte(classement(BALANCE_BILAN))
    for compte, montant in (("2815", "15000"), ("397", "500"), ("491", "1000")):
        assert (c[compte].poste, c[compte].montant) == ("amortissements_depreciations", Decimal(montant))


def test_banque_debitrice_et_banque_creditrice_classees_compte_par_compte():
    c = par_compte(classement(BALANCE_BILAN))
    assert (c["5121"].poste, c["5121"].montant, c["5121"].inverse) == ("disponibilites", Decimal("28300"), False)
    assert (c["5122"].poste, c["5122"].montant, c["5122"].inverse) == ("concours_bancaires", Decimal("1500"), True)


def test_fournisseur_debiteur_bascule_a_l_actif():
    lignes = GESTION + [l for l in BILAN if l[0] != "5121"] + [
        ("401DUPONT", "Fournisseur DUPONT (avoir à recevoir)", "250", "0"),
        ("5121", "Banque A", "28050", "0"),                  # 28 300 − 250 : balance toujours équilibrée
    ]
    c = par_compte(classement(lignes))
    assert (c["401DUPONT"].poste, c["401DUPONT"].montant) == ("fournisseurs_debiteurs", Decimal("250"))
    assert (c["401"].poste, c["401"].montant) == ("dettes_fournisseurs", Decimal("12000"))


def test_tva_a_regulariser_selon_le_sens_du_solde_compte_par_compte():
    lignes = [("44586", "TVA sur factures non parvenues", "120", "0"),
              ("44587", "TVA sur factures à établir", "0", "80"),
              ("512", "Banque", "0", "40")]
    c = par_compte(classement(lignes))
    assert (c["44586"].poste, c["44586"].montant) == ("autres_creances_exploitation", Decimal("120"))
    assert (c["44587"].poste, c["44587"].montant) == ("dettes_fiscales_exploitation", Decimal("80"))
    assert (c["512"].poste, c["512"].montant) == ("concours_bancaires", Decimal("40"))


def test_compte_de_sens_inverse_sans_poste_inverse_diminue_le_poste():
    lignes = [("101", "Capital", "0", "50000"), ("109", "Capital souscrit non appelé", "10000", "0"),
              ("169", "Primes de remboursement des obligations", "500", "0"), ("512", "Banque", "39500", "0")]
    c = par_compte(classement(lignes))
    assert (c["109"].poste, c["109"].montant, c["109"].inverse) == ("capitaux_propres", Decimal("-10000"), False)
    assert (c["169"].poste, c["169"].montant) == ("dettes_financieres", Decimal("-500"))


def test_compte_a_solde_nul_reste_dans_son_poste():
    c = par_compte(classement([("512", "Banque", "100", "100")]))
    assert (c["512"].poste, c["512"].montant, c["512"].inverse) == ("disponibilites", Decimal("0"), False)


def test_comptes_de_gestion_et_classes_8_9_ignores_par_le_classement():
    r = classement(GESTION + [("801", "Engagements donnés", "1000", "0")])
    assert r.comptes == () and r.anomalies == ()


def test_balance_partielle_non_classee():
    r = classer_comptes_bilan(construire(BALANCE_BILAN, lignes_exclues=1), CONFIG)
    assert (r.execute, r.comptes, r.anomalies) == (False, (), ())


def test_bilan_non_configure_non_execute(tmp_path):
    config = charger_texte(tmp_path, MINIMAL).configuration
    r = classer_comptes_bilan(construire(BALANCE_BILAN), config)
    assert (r.execute, r.comptes, r.anomalies) == (False, (), ())


# ==========================================================================
# Compte de bilan non rattaché
# ==========================================================================


def test_compte_d_attente_non_solde_bloquant():
    lignes = GESTION + [l for l in BILAN if l[0] != "5121"] + [
        ("471", "Compte d'attente", "50", "0"), ("5121", "Banque A", "28250", "0")]
    r = classement(lignes)
    assert [a.code for a in r.anomalies] == ["COMPTE_BILAN_NON_CLASSE"]
    a = r.anomalies[0]
    assert (a.gravite.value, a.compte, a.obtenu) == ("bloquante", "471", Decimal("50"))
    assert "471" not in par_compte(r)
    action = action_suggeree(a, CONFIG)
    assert (action["type"], action["correction_par_agent_autorisee"]) == ("COMPLETER", False)


def test_compte_non_rattache_a_solde_nul_information():
    r = classement([("58", "Virements internes", "300", "300"), ("512", "Banque", "0", "0")])
    assert [(a.code, a.gravite.value) for a in r.anomalies] == [("COMPTE_BILAN_NON_CLASSE_SOLDE_NUL", "information")]
    assert action_suggeree(r.anomalies[0], CONFIG)["type"] == "AUCUNE"


def test_analyse_complete_compte_de_bilan_non_classe_rend_tout_nul(tmp_path):
    lignes = [l for l in BALANCE_BILAN if l[0] != "5121"] + [
        ("5121", "Banque A", "28250", "0"), ("471", "Compte d'attente", "50", "0")]      # 28 300 − 50
    r = analyser(ecrire(tmp_path / "b.csv", lignes), CHEMIN, DATE)
    assert r["equilibre"]["equilibree"]
    assert r["statut_global"] == "bloquant"
    assert (r["sig"], r["caf"]) == (None, None)
    assert [a["code"] for a in r["anomalies"] if a["gravite"] == "bloquante"] == ["COMPTE_BILAN_NON_CLASSE"]
    assert {c["statut"] for c in r["controles_croises"]} == {"non_concluant"}


def test_analyse_complete_de_l_exemple_sans_anomalie_de_bilan(tmp_path):
    r = analyser(ecrire(tmp_path / "b.csv", BALANCE_BILAN), CHEMIN, DATE)
    assert r["statut_global"] == "ok", [a["code"] for a in r["anomalies"]]
    assert r["sig"]["resultat_net"]["montant"] == "12300.00"
