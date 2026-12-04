"""Tests du chargement de la configuration.

Les rattachements attendus viennent de plan_sig.toml validé (version 0.3).
"""

from pathlib import Path

import pytest

from controle_financier.configuration import charger_configuration

CONFIG = Path(__file__).parent.parent / "config" / "plan_sig.toml"


@pytest.fixture(scope="module")
def config():
    r = charger_configuration(CONFIG)
    assert r.anomalies == (), [a.message for a in r.anomalies]
    return r.configuration


# --------------------------------------------------------------------------
# Fichier réel
# --------------------------------------------------------------------------


def test_configuration_reelle_chargee_sans_anomalie(config):
    assert config.referentiel == "PCG_historique"
    assert config.version == "1.2"   # SEUL test qui vérifie le numéro exact (1.0 : validée sur le sujet DCG 2023 UE6 ; 1.1 : section [tableau_financement], lot F1 ; 1.2 : partie 2 et effets escomptés, lot F2)
    assert config.sig_resultat_net == "resultat_net"


def test_ordre_des_sig_conserve(config):
    assert [s.code for s in config.sig] == [
        "marge_commerciale", "production_exercice", "valeur_ajoutee",
        "excedent_brut_exploitation", "resultat_exploitation", "resultat_financier",
        "resultat_courant_avant_impot", "resultat_exceptionnel", "resultat_net",
    ]


@pytest.mark.parametrize(
    "compte, rubrique",
    [
        ("607", "cout_achat_marchandises_vendues"),
        ("6097", "cout_achat_marchandises_vendues"),   # 6097 l'emporte sur 609
        ("60971", "cout_achat_marchandises_vendues"),  # sous-compte de 6097
        ("609", "a_ventiler"),
        ("6098", "a_ventiler"),                        # 6098 non affecté → à ventiler
        ("6093", "a_ventiler"),                        # hors PCG, capté par 609
        ("7098", "production_vendue"),                 # correction : activités annexes
        ("709", "a_ventiler"),
        ("603", "a_ventiler"),
        ("6037", "cout_achat_marchandises_vendues"),
        ("6031", "consommations_tiers"),
        ("65", "autres_charges_exploitation"),
        ("6551", "quote_part_perte_commune"),          # 655 l'emporte sur 65
        ("7551", "quote_part_benefice_commun"),        # 755 l'emporte sur 75
        ("6211", "consommations_tiers"),               # 621 reste en consommations
        ("6989", "impots_benefices"),
        ("699", "impots_benefices"),
        ("7135", "production_stockee"),
        ("775", "produits_cession_actifs"),
    ],
)
def test_racine_la_plus_longue_l_emporte(config, compte, rubrique):
    assert config.rubrique_du_compte(compte) == rubrique


@pytest.mark.parametrize("compte", ["600", "682", "692", "782", "798", "79", "6"])
def test_compte_sans_racine_non_classe(config, compte):
    assert config.rubrique_du_compte(compte) is None


def test_comptes_de_gestion_et_comptes_12(config):
    assert config.est_compte_de_gestion("607") and config.est_compte_de_gestion("707")
    assert not config.est_compte_de_gestion("512")
    assert config.est_compte_12("120") and config.est_compte_12("1290")
    assert not config.est_compte_12("121") and not config.est_compte_12("106")


# --------------------------------------------------------------------------
# Configurations fautives (petits fichiers TOML écrits dans le test)
# --------------------------------------------------------------------------

MINIMAL = """
referentiel = "test"
version_configuration = "t"
[regles]
classes_a_classer = ["6", "7"]
sens_normal = { "6" = "debiteur", "7" = "crediteur" }
sig_resultat_net = "marge"
[rubriques.ventes]
libelle = "Ventes"
nature = "produit"
racines = [{ racine = "70", commentaire = "" }]
[rubriques.achats]
libelle = "Achats"
nature = "charge"
racines = [{ racine = "60", commentaire = "" }]
[[sig]]
code = "marge"
type = "sig_pcg"
libelle = "Marge"
composantes = [{ element = "ventes", signe = "+" }, { element = "achats", signe = "-" }]
[caf.soustractive]
composantes = [{ element = "marge", signe = "+" }]
[caf.additive]
composantes = [{ element = "marge", signe = "+" }]
"""


def charger_texte(tmp_path, texte):
    chemin = tmp_path / "config.toml"
    chemin.write_text(texte, encoding="utf-8")
    return charger_configuration(chemin)


def codes(r):
    return [a.code for a in r.anomalies]


def test_configuration_minimale_valide(tmp_path):
    r = charger_texte(tmp_path, MINIMAL)
    assert r.anomalies == ()


def test_meme_racine_dans_deux_rubriques_conflit_bloquant(tmp_path):
    texte = MINIMAL.replace('racines = [{ racine = "60", commentaire = "" }]',
                            'racines = [{ racine = "60", commentaire = "" }, { racine = "70", commentaire = "" }]')
    r = charger_texte(tmp_path, texte)
    assert codes(r) == ["CONFIG_CONFLIT_RACINE"]
    assert r.anomalies[0].compte == "70"
    assert r.configuration is None


def test_element_inconnu_dans_une_formule(tmp_path):
    r = charger_texte(tmp_path, MINIMAL.replace('element = "achats"', 'element = "achat"'))
    assert codes(r) == ["CONFIG_INVALIDE"]
    assert "achat" in r.anomalies[0].message


def test_formule_qui_utilise_un_sig_defini_plus_bas_refusee(tmp_path):
    texte = MINIMAL.replace(
        "[[sig]]\ncode = \"marge\"",
        "[[sig]]\ncode = \"avant\"\ntype = \"sig_pcg\"\ncomposantes = [{ element = \"marge\", signe = \"+\" }]\n\n[[sig]]\ncode = \"marge\"",
    )
    r = charger_texte(tmp_path, texte)
    assert codes(r) == ["CONFIG_INVALIDE"]


def test_nature_inconnue_refusee(tmp_path):
    r = charger_texte(tmp_path, MINIMAL.replace('nature = "produit"', 'nature = "recette"'))
    assert codes(r) == ["CONFIG_INVALIDE"]


def test_signe_invalide_refuse(tmp_path):
    r = charger_texte(tmp_path, MINIMAL.replace('signe = "-"', 'signe = "moins"'))
    assert codes(r) == ["CONFIG_INVALIDE"]


def test_racine_non_numerique_refusee(tmp_path):
    r = charger_texte(tmp_path, MINIMAL.replace('racine = "60"', 'racine = "6x"'))
    assert codes(r) == ["CONFIG_INVALIDE"]


def test_rubrique_a_ventiler_interdite_dans_une_formule(tmp_path):
    # « achats » devient « a_ventiler » AVEC des cibles valides (racine 601 d'une rubrique
    # utilisable de même classe) : la seule cause d'échec est son usage dans la formule « marge ».
    texte = MINIMAL.replace(
        'nature = "charge"\nracines = [{ racine = "60", commentaire = "" }]',
        'nature = "a_ventiler"\nracines = [{ racine = "60", cibles = ["601"], commentaire = "" }]\n'
        '[rubriques.achats_mp]\nlibelle = "Achats MP"\nnature = "charge"\n'
        'racines = [{ racine = "601", commentaire = "" }]',
    )
    assert 'cibles = ["601"]' in texte
    r = charger_texte(tmp_path, texte)
    assert codes(r) == ["CONFIG_INVALIDE"]
    assert "achats" in r.anomalies[0].message and "formule" in r.anomalies[0].message


def test_methode_caf_absente_refusee(tmp_path):
    r = charger_texte(tmp_path, MINIMAL.split("[caf.additive]")[0])
    assert codes(r) == ["CONFIG_INVALIDE"]
    assert "additive" in r.anomalies[0].message


def test_toml_mal_forme_refuse(tmp_path):
    r = charger_texte(tmp_path, "referentiel = \n")
    assert codes(r) == ["CONFIG_INVALIDE"]


def test_fichier_de_configuration_introuvable(tmp_path):
    r = charger_configuration(tmp_path / "absent.toml")
    assert codes(r) == ["CONFIG_INVALIDE"]
    assert r.configuration is None


def test_sens_normal_lu_dans_la_configuration_reelle(config):
    assert config.sens_normal == {"6": "debiteur", "7": "crediteur"}


def test_sens_normal_absent_refuse(tmp_path):
    r = charger_texte(tmp_path, MINIMAL.replace('sens_normal = { "6" = "debiteur", "7" = "crediteur" }\n', ""))
    assert codes(r) == ["CONFIG_INVALIDE"]
    assert "sens_normal" in r.anomalies[0].message


def test_sens_normal_valeur_inconnue_refusee(tmp_path):
    r = charger_texte(tmp_path, MINIMAL.replace('"7" = "crediteur"', '"7" = "credit"'))
    assert codes(r) == ["CONFIG_INVALIDE"]


def test_sig_resultat_net_absent_refuse(tmp_path):
    r = charger_texte(tmp_path, MINIMAL.replace('sig_resultat_net = "marge"\n', ""))
    assert codes(r) == ["CONFIG_INVALIDE"]
    assert "sig_resultat_net" in r.anomalies[0].message
    assert r.configuration is None


def test_sig_resultat_net_qui_ne_designe_aucun_sig_refuse(tmp_path):
    r = charger_texte(tmp_path, MINIMAL.replace('sig_resultat_net = "marge"', 'sig_resultat_net = "resultat_net"'))
    assert codes(r) == ["CONFIG_INVALIDE"]
    assert "resultat_net" in r.anomalies[0].message


def test_sig_resultat_net_qui_designe_une_rubrique_refuse(tmp_path):
    # « ventes » est une rubrique, pas un SIG.
    r = charger_texte(tmp_path, MINIMAL.replace('sig_resultat_net = "marge"', 'sig_resultat_net = "ventes"'))
    assert codes(r) == ["CONFIG_INVALIDE"]
