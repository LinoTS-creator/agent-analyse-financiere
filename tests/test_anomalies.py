"""Tests de anomalies.py : catalogue, création, format JSON, statut global."""

import json
from decimal import Decimal

import pytest

from controle_financier.anomalies import (
    CATALOGUE,
    Gravite,
    creer_anomalie,
    statut_global,
)

# Codes validés pendant la session (liste recopiée des échanges, pas du code).
# Mise à jour après les corrections de l'utilisateur : MONTANT_NEGATIF passe en
# avertissement, LIGNE_A_ZERO en information, COMPTE_RESULTAT_BILAN devient SOLDE_COMPTE_12.
# Ajouts demandés ensuite : EN_TETE_AMBIGU, AUCUN_FLUX_GESTION (bloquants), LIGNE_INCOMPLETE (avertissement).
CODES_BLOQUANTS_VALIDES = {
    "COMPTE_BILAN_NON_CLASSE",          # étape 3, lot A
    "FICHIER_ILLISIBLE",
    "FICHIER_VIDE",
    "COLONNE_MANQUANTE",
    "EN_TETE_AMBIGU",
    "AUCUN_FLUX_GESTION",
    "NUMERO_COMPTE_INVALIDE",
    "MONTANT_ILLISIBLE",
    "COMPTE_EN_DOUBLE",
    "BALANCE_DESEQUILIBREE",
    "COMPTE_NON_CLASSE",
    "COMPTE_A_VENTILER",
    "CONFIG_INVALIDE",
    "CONFIG_CONFLIT_RACINE",
    "BALANCE_DEJA_CLOTUREE",
    "ECART_CONTROLE_CROISE",  # ajouté à la demande de l'utilisateur (étape controles_croises)
    "ERREUR_INTERNE",         # ajouté à la demande de l'utilisateur (étape sortie JSON)
}
CODES_AVERTISSEMENT_VALIDES = {
    "ENCODAGE_WINDOWS_1252",
    "LIGNE_INCOMPLETE",
    "MONTANT_NEGATIF",
    "SOLDE_ANORMAL",
    "SOLDE_COMPTE_12",
    "INFORMATIONS_INVALIDES",      # lot F1 (plan validé) : fichier d'informations complémentaires
    "TABLEAU_FINANCEMENT_ECART",   # lot F1 : contrôle du tableau de financement en écart
    "REMBOURSEMENT_NEGATIF",       # lot F1 : remboursement négatif signalé
}
CODES_INFORMATION_VALIDES = {"LIGNE_A_ZERO", "COMPTE_NON_CLASSE_SOLDE_NUL",
                             "COMPTE_BILAN_NON_CLASSE_SOLDE_NUL",          # étape 3, lot A
                             "BILAN_NON_CONFIGURE",                        # étape 3, demandé à la validation du lot A
                             "RATIO_NON_CALCULABLE",                       # étape 3, lot C
                             "RATIOS_NON_CONFIGURES"}                      # étape 3, demandé à la validation du lot C


# --------------------------------------------------------------------------
# Catalogue
# --------------------------------------------------------------------------


@pytest.mark.parametrize("code", sorted(CODES_BLOQUANTS_VALIDES))
def test_code_valide_bloquant_est_au_catalogue_en_bloquant(code):
    assert CATALOGUE[code][0] is Gravite.BLOQUANTE


@pytest.mark.parametrize("code", sorted(CODES_AVERTISSEMENT_VALIDES))
def test_code_valide_avertissement_est_au_catalogue_en_avertissement(code):
    assert CATALOGUE[code][0] is Gravite.AVERTISSEMENT


@pytest.mark.parametrize("code", sorted(CODES_INFORMATION_VALIDES))
def test_code_valide_information_est_au_catalogue_en_information(code):
    assert CATALOGUE[code][0] is Gravite.INFORMATION


def test_catalogue_ne_contient_que_les_codes_valides():
    # Aucun code en trop (ex. l'ancien COMPTE_RESULTAT_BILAN) ni en moins.
    assert set(CATALOGUE) == CODES_BLOQUANTS_VALIDES | CODES_AVERTISSEMENT_VALIDES | CODES_INFORMATION_VALIDES


def test_ancien_code_compte_resultat_bilan_n_existe_plus():
    assert "COMPTE_RESULTAT_BILAN" not in CATALOGUE


def test_chaque_code_du_catalogue_a_une_description():
    for code, (_, description) in CATALOGUE.items():
        assert description.strip(), code


def test_codes_du_catalogue_en_majuscules_sans_espace():
    for code in CATALOGUE:
        assert code == code.upper() and " " not in code, code


# --------------------------------------------------------------------------
# creer_anomalie
# --------------------------------------------------------------------------


def test_gravite_vient_du_catalogue_bloquante():
    a = creer_anomalie("COMPTE_NON_CLASSE", "Rattachez le compte 6458.", compte="6458")
    assert a.gravite is Gravite.BLOQUANTE


def test_gravite_vient_du_catalogue_avertissement():
    a = creer_anomalie("SOLDE_ANORMAL", "Vérifiez le compte 641.", compte="641")
    assert a.gravite is Gravite.AVERTISSEMENT


def test_code_inconnu_refuse():
    with pytest.raises(ValueError, match="inconnu"):
        creer_anomalie("CODE_INVENTE", "message")


@pytest.mark.parametrize("message", ["", "   "])
def test_message_vide_refuse(message):
    with pytest.raises(ValueError, match="message"):
        creer_anomalie("FICHIER_VIDE", message)


def test_ecart_calcule_obtenu_moins_attendu():
    # attendu 100,00 ; obtenu 100,02 → écart = 100,02 − 100,00 = +0,02
    a = creer_anomalie(
        "BALANCE_DESEQUILIBREE", "Corrigez l'écart.",
        attendu=Decimal("100.00"), obtenu=Decimal("100.02"),
    )
    assert a.ecart == Decimal("0.02")


def test_ecart_absent_si_attendu_absent():
    a = creer_anomalie("COMPTE_NON_CLASSE", "Rattachez le compte.", obtenu=Decimal("320.00"))
    assert a.ecart is None


def test_anomalie_non_modifiable():
    a = creer_anomalie("FICHIER_VIDE", "Le fichier est vide.")
    with pytest.raises(AttributeError):
        a.code = "AUTRE"


# --------------------------------------------------------------------------
# vers_dict : format JSON stable
# --------------------------------------------------------------------------


def test_format_json_a_toujours_les_memes_cles():
    a = creer_anomalie("FICHIER_VIDE", "Le fichier est vide.")
    assert list(a.vers_dict().keys()) == [
        "code", "gravite", "compte", "attendu", "obtenu", "ecart", "ligne", "message",
    ]


def test_format_json_montants_en_texte_deux_decimales():
    a = creer_anomalie(
        "BALANCE_DESEQUILIBREE", "Corrigez l'écart.",
        attendu=Decimal("1500"), obtenu=Decimal("1500.02"),
    )
    d = a.vers_dict()
    assert (d["attendu"], d["obtenu"], d["ecart"]) == ("1500.00", "1500.02", "0.02")


def test_format_json_champs_sans_objet_a_null():
    d = creer_anomalie("FICHIER_VIDE", "Le fichier est vide.").vers_dict()
    assert d["compte"] is None and d["attendu"] is None and d["ecart"] is None and d["ligne"] is None


def test_format_json_gravite_en_texte():
    d = creer_anomalie("SOLDE_ANORMAL", "Vérifiez.").vers_dict()
    assert d["gravite"] == "avertissement"


def test_format_json_serialisable_et_accents_conserves():
    a = creer_anomalie("COMPTE_EN_DOUBLE", "Le compte 607 apparaît deux fois.", compte="607", ligne=4)
    texte = json.dumps(a.vers_dict(), ensure_ascii=False)
    assert "apparaît" in texte and '"ligne": 4' in texte


def test_numero_de_compte_reste_du_texte_avec_zeros():
    d = creer_anomalie("COMPTE_NON_CLASSE", "Rattachez.", compte="6010").vers_dict()
    assert d["compte"] == "6010"


# --------------------------------------------------------------------------
# statut_global
# --------------------------------------------------------------------------


def test_statut_ok_sans_anomalie():
    assert statut_global([]) == "ok"


def test_statut_avertissements_si_seulement_avertissements():
    anomalies = [creer_anomalie("SOLDE_ANORMAL", "Vérifiez.")]
    assert statut_global(anomalies) == "avertissements"


def test_statut_ok_si_seulement_des_informations():
    anomalies = [creer_anomalie("LIGNE_A_ZERO", "Le compte 6251 est à zéro.", compte="6251")]
    assert statut_global(anomalies) == "ok"


def test_information_presente_dans_le_json():
    d = creer_anomalie("LIGNE_A_ZERO", "Le compte 6251 est à zéro.", compte="6251").vers_dict()
    assert d["gravite"] == "information" and d["code"] == "LIGNE_A_ZERO"


def test_statut_avertissements_si_information_et_avertissement():
    anomalies = [
        creer_anomalie("LIGNE_A_ZERO", "Le compte 6251 est à zéro."),
        creer_anomalie("SOLDE_ANORMAL", "Vérifiez."),
    ]
    assert statut_global(anomalies) == "avertissements"


def test_statut_bloquant_des_qu_une_anomalie_bloquante():
    anomalies = [
        creer_anomalie("SOLDE_ANORMAL", "Vérifiez."),
        creer_anomalie("COMPTE_NON_CLASSE", "Rattachez."),
    ]
    assert statut_global(anomalies) == "bloquant"


@pytest.mark.parametrize("code", ["ECART_RESULTAT_NET", "ECART_CAF"])
def test_anciens_codes_d_ecart_retires_au_profit_de_ecart_controle_croise(code):
    assert code not in CATALOGUE
