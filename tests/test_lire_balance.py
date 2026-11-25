"""Tests de lire_balance.

Chaque test écrit un petit fichier CSV dans un dossier temporaire (tmp_path),
pour que le contenu testé soit lisible directement dans le test.
"""

from decimal import Decimal

import pytest

from controle_financier.anomalies import Gravite, statut_global
from controle_financier.balance import lire_balance

ENTETE = "numero_compte;libelle;debit;credit\n"


def ecrire(tmp_path, contenu, encodage="utf-8", nom="balance.csv"):
    """Écrit le contenu (texte ou octets) dans un fichier et renvoie son chemin."""
    chemin = tmp_path / nom
    if isinstance(contenu, bytes):
        chemin.write_bytes(contenu)
    else:
        chemin.write_bytes(contenu.encode(encodage))
    return chemin


def codes(resultat):
    return [a.code for a in resultat.anomalies]


# --------------------------------------------------------------------------
# Balance correcte
# --------------------------------------------------------------------------

BALANCE_SIMPLE = (
    ENTETE
    + "101;Capital;0,00;10 000,00\n"
    + "512;Banque;12 500,00;0,00\n"
    + "607;Achats de marchandises;3 000,00;0,00\n"
    + "707;Ventes de marchandises;0,00;5 500,00\n"
)


def test_balance_correcte_lue_sans_anomalie(tmp_path):
    r = lire_balance(ecrire(tmp_path, BALANCE_SIMPLE))
    assert r.anomalies == ()
    assert [l.numero_compte for l in r.balance.lignes] == ["101", "512", "607", "707"]


def test_balance_correcte_montants_exacts(tmp_path):
    r = lire_balance(ecrire(tmp_path, BALANCE_SIMPLE))
    l512 = r.balance.lignes[1]
    assert (l512.debit, l512.credit) == (Decimal("12500.00"), Decimal("0.00"))


def test_solde_est_debit_moins_credit(tmp_path):
    r = lire_balance(ecrire(tmp_path, BALANCE_SIMPLE))
    # 707 : 0,00 − 5 500,00 = −5 500,00 (solde créditeur)
    assert r.balance.lignes[3].solde == Decimal("-5500.00")


def test_numero_de_compte_lu_comme_texte_avec_zero_et_sous_compte(tmp_path):
    contenu = ENTETE + "6010;Achats MP;100,00;0\n60611;Électricité;50,00;0\n"
    r = lire_balance(ecrire(tmp_path, contenu))
    assert [l.numero_compte for l in r.balance.lignes] == ["6010", "60611"]


def test_numero_ligne_du_fichier_conserve(tmp_path):
    r = lire_balance(ecrire(tmp_path, BALANCE_SIMPLE))
    assert [l.ligne for l in r.balance.lignes] == [2, 3, 4, 5]


def test_libelle_conserve_avec_accents(tmp_path):
    contenu = ENTETE + "60611;Électricité et gaz;50,00;0\n"
    r = lire_balance(ecrire(tmp_path, contenu))
    assert r.balance.lignes[0].libelle == "Électricité et gaz"


def test_lecture_deterministe_deux_lectures_identiques(tmp_path):
    chemin = ecrire(tmp_path, BALANCE_SIMPLE)
    assert lire_balance(chemin) == lire_balance(chemin)


# --------------------------------------------------------------------------
# Formats de montants dans le fichier
# --------------------------------------------------------------------------


def test_montants_francais_et_anglais_dans_le_meme_fichier(tmp_path):
    contenu = ENTETE + "607;Achats;1 234,56;0\n707;Ventes;0;1234.56\n"
    r = lire_balance(ecrire(tmp_path, contenu))
    assert r.anomalies == ()
    assert r.balance.lignes[0].debit == r.balance.lignes[1].credit == Decimal("1234.56")


def test_cellule_montant_vide_vaut_zero(tmp_path):
    contenu = ENTETE + "607;Achats;100,00;\n"
    r = lire_balance(ecrire(tmp_path, contenu))
    assert r.balance.lignes[0].credit == Decimal("0")
    assert r.anomalies == ()


def test_montant_avec_espace_insecable_excel(tmp_path):
    contenu = ENTETE + "607;Achats;1 234,56;0\n"
    r = lire_balance(ecrire(tmp_path, contenu))
    assert r.balance.lignes[0].debit == Decimal("1234.56")


# --------------------------------------------------------------------------
# Encodage
# --------------------------------------------------------------------------


def test_utf8_avec_bom_accepte_sans_anomalie(tmp_path):
    r = lire_balance(ecrire(tmp_path, BALANCE_SIMPLE, encodage="utf-8-sig"))
    assert r.anomalies == ()
    assert r.balance.encodage == "utf-8"


def test_fichier_windows_1252_avec_accents_lu_avec_avertissement(tmp_path):
    contenu = ENTETE + "60611;Électricité;50,00;0\n6226;Honoraires d'expert-comptable;20,00;0\n"
    r = lire_balance(ecrire(tmp_path, contenu, encodage="cp1252"))
    assert codes(r) == ["ENCODAGE_WINDOWS_1252"]
    assert r.anomalies[0].gravite is Gravite.AVERTISSEMENT
    assert r.balance.encodage == "windows-1252"
    assert r.balance.lignes[0].libelle == "Électricité"


def test_fichier_ni_utf8_ni_windows_1252_illisible(tmp_path):
    # L'octet 0x81 est invalide en UTF-8 ET non défini en Windows-1252.
    r = lire_balance(ecrire(tmp_path, ENTETE.encode() + b"607;Achats \x81;10;0\n"))
    assert codes(r) == ["FICHIER_ILLISIBLE"]
    assert r.balance is None


def test_fichier_introuvable_illisible(tmp_path):
    r = lire_balance(tmp_path / "n_existe_pas.csv")
    assert codes(r) == ["FICHIER_ILLISIBLE"]
    assert r.anomalies[0].gravite is Gravite.BLOQUANTE
    assert r.balance is None


# --------------------------------------------------------------------------
# Fichier vide, colonnes
# --------------------------------------------------------------------------


def test_fichier_vide_zero_octet(tmp_path):
    r = lire_balance(ecrire(tmp_path, b""))
    assert codes(r) == ["FICHIER_VIDE"]
    assert r.balance is None


def test_fichier_avec_seulement_des_lignes_blanches_est_vide(tmp_path):
    r = lire_balance(ecrire(tmp_path, "\n\n  \n"))
    assert codes(r) == ["FICHIER_VIDE"]


def test_fichier_avec_seulement_l_entete_est_vide(tmp_path):
    r = lire_balance(ecrire(tmp_path, ENTETE))
    assert codes(r) == ["FICHIER_VIDE"]
    assert r.balance is None


def test_colonne_credit_manquante(tmp_path):
    contenu = "numero_compte;libelle;debit\n607;Achats;100\n"
    r = lire_balance(ecrire(tmp_path, contenu))
    assert codes(r) == ["COLONNE_MANQUANTE"]
    assert "credit" in r.anomalies[0].message
    assert r.anomalies[0].gravite is Gravite.BLOQUANTE
    assert r.balance is None


def test_deux_colonnes_manquantes_donnent_deux_anomalies(tmp_path):
    contenu = "numero_compte;libelle\n607;Achats\n"
    r = lire_balance(ecrire(tmp_path, contenu))
    assert codes(r) == ["COLONNE_MANQUANTE", "COLONNE_MANQUANTE"]


def test_separateur_virgule_signale_dans_le_message(tmp_path):
    contenu = "numero_compte,libelle,debit,credit\n607,Achats,100,0\n"
    r = lire_balance(ecrire(tmp_path, contenu))
    assert set(codes(r)) == {"COLONNE_MANQUANTE"}
    assert "point-virgule" in r.anomalies[0].message


def test_entete_en_majuscules_et_avec_espaces_accepte(tmp_path):
    contenu = " Numero_Compte ; LIBELLE ;Debit;CREDIT\n607;Achats;100;0\n"
    r = lire_balance(ecrire(tmp_path, contenu))
    assert r.anomalies == ()


def test_colonnes_dans_un_autre_ordre_et_colonne_en_plus(tmp_path):
    contenu = "credit;debit;solde;libelle;numero_compte\n0;100;100;Achats;607\n"
    r = lire_balance(ecrire(tmp_path, contenu))
    l = r.balance.lignes[0]
    assert (l.numero_compte, l.debit, l.credit) == ("607", Decimal("100"), Decimal("0"))


def test_ligne_blanche_en_fin_de_fichier_ignoree(tmp_path):
    r = lire_balance(ecrire(tmp_path, BALANCE_SIMPLE + "\n;;;\n"))
    assert r.anomalies == ()
    assert len(r.balance.lignes) == 4


# --------------------------------------------------------------------------
# Montant illisible
# --------------------------------------------------------------------------


def test_montant_illisible_signale_avec_compte_et_ligne(tmp_path):
    contenu = ENTETE + "607;Achats;100,00;0\n707;Ventes;0;1.234,56\n"
    r = lire_balance(ecrire(tmp_path, contenu))
    assert codes(r) == ["MONTANT_ILLISIBLE"]
    a = r.anomalies[0]
    assert (a.compte, a.ligne, a.gravite) == ("707", 3, Gravite.BLOQUANTE)
    assert "credit" in a.message


def test_ligne_au_montant_illisible_exclue_de_la_balance(tmp_path):
    contenu = ENTETE + "607;Achats;100,00;0\n707;Ventes;0;abc\n"
    r = lire_balance(ecrire(tmp_path, contenu))
    assert [l.numero_compte for l in r.balance.lignes] == ["607"]
    assert statut_global(list(r.anomalies)) == "bloquant"


# --------------------------------------------------------------------------
# Montant négatif : avertissement, pris algébriquement
# --------------------------------------------------------------------------


def test_debit_negatif_avertissement_et_pris_algebriquement(tmp_path):
    contenu = ENTETE + "607;Achats;-50,00;0\n"
    r = lire_balance(ecrire(tmp_path, contenu))
    assert codes(r) == ["MONTANT_NEGATIF"]
    a = r.anomalies[0]
    assert (a.gravite, a.compte, a.obtenu) == (Gravite.AVERTISSEMENT, "607", Decimal("-50.00"))
    # solde = −50,00 − 0 = −50,00
    assert r.balance.lignes[0].solde == Decimal("-50.00")


def test_credit_negatif_avertissement_et_pris_algebriquement(tmp_path):
    contenu = ENTETE + "707;Ventes;0;-20,00\n"
    r = lire_balance(ecrire(tmp_path, contenu))
    assert codes(r) == ["MONTANT_NEGATIF"]
    # solde = 0 − (−20,00) = +20,00
    assert r.balance.lignes[0].solde == Decimal("20.00")


# --------------------------------------------------------------------------
# Compte en double
# --------------------------------------------------------------------------


def test_compte_en_double_bloquant_et_lignes_non_additionnees(tmp_path):
    contenu = ENTETE + "607;Achats;100,00;0\n707;Ventes;0;300\n607;Achats bis;200,00;0\n"
    r = lire_balance(ecrire(tmp_path, contenu))
    assert codes(r) == ["COMPTE_EN_DOUBLE"]
    a = r.anomalies[0]
    assert (a.compte, a.ligne, a.gravite) == ("607", 4, Gravite.BLOQUANTE)
    assert "ligne 2" in a.message
    # Les deux lignes restent séparées dans la balance (pas de fusion 100 + 200).
    assert [(l.numero_compte, l.debit) for l in r.balance.lignes if l.numero_compte == "607"] == [
        ("607", Decimal("100.00")),
        ("607", Decimal("200.00")),
    ]


# --------------------------------------------------------------------------
# Numéro de compte
# --------------------------------------------------------------------------


@pytest.mark.parametrize("numero", ["10", "607", "60611", "401DUPONT", "411CLIENT", "411client01"])
def test_numero_de_compte_valide_accepte(tmp_path, numero):
    r = lire_balance(ecrire(tmp_path, ENTETE + f"{numero};Libellé;10;0\n"))
    assert r.anomalies == ()
    assert r.balance.lignes[0].numero_compte == numero


@pytest.mark.parametrize(
    "numero",
    ["", "4", "A401", "4O1", "DUPONT", "401 DUPONT", "401-DUPONT", "60.6"],
    ids=["vide", "un_chiffre", "lettre_au_debut", "lettre_O_en_2e", "lettres", "espace", "tiret", "point"],
)
def test_numero_de_compte_invalide_bloquant(tmp_path, numero):
    contenu = ENTETE + "607;Achats;10;0\n" + f"{numero};Libellé;10;0\n"
    r = lire_balance(ecrire(tmp_path, contenu))
    assert codes(r) == ["NUMERO_COMPTE_INVALIDE"]
    assert r.anomalies[0].gravite is Gravite.BLOQUANTE
    assert r.anomalies[0].ligne == 3
    assert [l.numero_compte for l in r.balance.lignes] == ["607"]


def test_numero_de_compte_entoure_d_espaces_nettoye(tmp_path):
    r = lire_balance(ecrire(tmp_path, ENTETE + " 607 ;Achats;10;0\n"))
    assert r.balance.lignes[0].numero_compte == "607"


# --------------------------------------------------------------------------
# Ligne à zéro : information
# --------------------------------------------------------------------------


def test_ligne_a_zero_information_et_statut_ok(tmp_path):
    contenu = ENTETE + "607;Achats;100;0\n6251;Voyages;0;0\n"
    r = lire_balance(ecrire(tmp_path, contenu))
    assert codes(r) == ["LIGNE_A_ZERO"]
    assert r.anomalies[0].gravite is Gravite.INFORMATION
    assert statut_global(list(r.anomalies)) == "ok"
    assert len(r.balance.lignes) == 2


# --------------------------------------------------------------------------
# Plusieurs anomalies : toutes listées
# --------------------------------------------------------------------------


def test_toutes_les_anomalies_sont_listees_sans_s_arreter_a_la_premiere(tmp_path):
    contenu = (
        ENTETE
        + "607;Achats;abc;0\n"      # ligne 2 : montant illisible
        + "X;Erreur;10;0\n"        # ligne 3 : numéro invalide
        + "707;Ventes;0;-5\n"      # ligne 4 : montant négatif
        + "512;Banque;10;0\n"
        + "512;Banque bis;0;0\n"   # ligne 6 : ligne à zéro + doublon
    )
    r = lire_balance(ecrire(tmp_path, contenu))
    assert [(a.code, a.ligne) for a in r.anomalies] == [
        ("MONTANT_ILLISIBLE", 2),
        ("NUMERO_COMPTE_INVALIDE", 3),
        ("MONTANT_NEGATIF", 4),
        ("LIGNE_A_ZERO", 6),
        ("COMPTE_EN_DOUBLE", 6),
    ]


def test_aucune_ligne_exploitable_rend_balance_absente(tmp_path):
    r = lire_balance(ecrire(tmp_path, ENTETE + "X;Erreur;10;0\n"))
    assert codes(r) == ["NUMERO_COMPTE_INVALIDE"]
    assert r.balance is None


# --------------------------------------------------------------------------
# Cellule vide / cellule absente
# --------------------------------------------------------------------------


def test_cellule_presente_mais_vide_vaut_zero_sans_anomalie(tmp_path):
    # 4 cellules, la dernière vide : "607;Achats;100,00;"
    r = lire_balance(ecrire(tmp_path, ENTETE + "607;Achats;100,00;\n"))
    assert r.anomalies == ()
    assert r.balance.lignes[0].credit == Decimal("0")


def test_cellule_absente_vaut_zero_avec_avertissement_ligne_incomplete(tmp_path):
    # 3 cellules au lieu de 4 : la colonne credit est absente de la ligne 3
    contenu = ENTETE + "512;Banque;100,00;0\n607;Achats;100,00\n"
    r = lire_balance(ecrire(tmp_path, contenu))
    assert codes(r) == ["LIGNE_INCOMPLETE"]
    a = r.anomalies[0]
    assert (a.gravite, a.ligne, a.compte) == (Gravite.AVERTISSEMENT, 3, "607")
    assert "credit" in a.message
    assert r.balance.lignes[1].credit == Decimal("0")
    assert not r.balance.partielle  # la ligne est gardée, pas exclue


def test_ligne_avec_deux_cellules_absentes(tmp_path):
    # "607;Achats" : debit et credit absents → 0 et 0 → incomplète + ligne à zéro
    r = lire_balance(ecrire(tmp_path, ENTETE + "607;Achats\n"))
    assert codes(r) == ["LIGNE_INCOMPLETE", "LIGNE_A_ZERO"]
    assert "debit, credit" in r.anomalies[0].message


# --------------------------------------------------------------------------
# En-tête ambigu
# --------------------------------------------------------------------------


def test_colonne_obligatoire_en_double_dans_l_entete_bloquante(tmp_path):
    contenu = "numero_compte;libelle;Débit;debit;Debit;credit\n607;Achats;1;2;3;0\n"
    # "Débit" (avec accent) n'est pas "debit" : seules les colonnes 4 et 5 sont en double.
    r = lire_balance(ecrire(tmp_path, contenu))
    assert codes(r) == ["EN_TETE_AMBIGU"]
    a = r.anomalies[0]
    assert a.gravite is Gravite.BLOQUANTE
    assert "debit" in a.message and "4, 5" in a.message
    assert r.balance is None


def test_colonne_non_obligatoire_en_double_toleree(tmp_path):
    contenu = "numero_compte;libelle;debit;credit;note;note\n607;Achats;10;0;a;b\n"
    r = lire_balance(ecrire(tmp_path, contenu))
    assert r.anomalies == ()


# --------------------------------------------------------------------------
# Lignes exclues : balance partielle
# --------------------------------------------------------------------------


def test_balance_complete_n_est_pas_partielle(tmp_path):
    r = lire_balance(ecrire(tmp_path, BALANCE_SIMPLE))
    assert (r.balance.partielle, r.balance.lignes_exclues) == (False, 0)


def test_lignes_exclues_comptees_et_balance_partielle(tmp_path):
    contenu = (
        ENTETE
        + "607;Achats;100;0\n"
        + "X;Numéro invalide;10;0\n"      # exclue
        + "707;Ventes;0;abc\n"            # exclue
        + "607;Achats bis;5;0\n"          # doublon : signalé mais PAS exclu
        + "6251;Voyages;0;-3\n"           # négatif : signalé mais PAS exclu
    )
    r = lire_balance(ecrire(tmp_path, contenu))
    assert r.balance.lignes_exclues == 2
    assert r.balance.partielle
    assert [l.numero_compte for l in r.balance.lignes] == ["607", "607", "6251"]
