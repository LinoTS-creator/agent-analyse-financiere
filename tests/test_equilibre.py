"""Tests de controler_equilibre.

Convention : attendu = total des débits, obtenu = total des crédits,
écart = obtenu − attendu = crédits − débits. Tolérance 0,01 € incluse.
"""

from decimal import Decimal

from controle_financier.anomalies import Gravite
from controle_financier.balance import Balance, LigneBalance, controler_equilibre


def balance(*lignes):
    """Construit une balance à partir de (compte, débit, crédit) écrits en texte."""
    return Balance(
        tuple(
            LigneBalance(compte, "", Decimal(d), Decimal(c), ligne=i + 2)
            for i, (compte, d, c) in enumerate(lignes)
        ),
        encodage="utf-8",
    )


def test_balance_equilibree_sans_anomalie():
    # Débits : 12 500,00 + 3 000,00 = 15 500,00
    # Crédits : 10 000,00 + 5 500,00 = 15 500,00 → écart 0
    r = controler_equilibre(balance(
        ("101", "0.00", "10000.00"),
        ("512", "12500.00", "0.00"),
        ("607", "3000.00", "0.00"),
        ("707", "0.00", "5500.00"),
    ))
    assert r.equilibree
    assert r.anomalies == ()
    assert (r.total_debit, r.total_credit, r.ecart) == (
        Decimal("15500.00"), Decimal("15500.00"), Decimal("0.00"),
    )
    assert r.nombre_lignes == 4


def test_ecart_d_un_centime_accepte():
    # Débits 1 000,00 ; crédits 1 000,01 → écart = +0,01 ≤ 0,01 → équilibrée
    r = controler_equilibre(balance(("512", "1000.00", "0"), ("707", "0", "1000.01")))
    assert r.equilibree
    assert r.anomalies == ()
    assert r.ecart == Decimal("0.01")


def test_ecart_d_un_centime_cote_debit_accepte():
    # Débits 1 000,01 ; crédits 1 000,00 → écart = −0,01 → équilibrée
    r = controler_equilibre(balance(("512", "1000.01", "0"), ("707", "0", "1000.00")))
    assert r.equilibree
    assert r.ecart == Decimal("-0.01")


def test_ecart_de_deux_centimes_refuse():
    # Débits 1 000,00 ; crédits 1 000,02 → écart = +0,02 > 0,01 → déséquilibrée
    r = controler_equilibre(balance(("512", "1000.00", "0"), ("707", "0", "1000.02")))
    assert not r.equilibree
    assert [a.code for a in r.anomalies] == ["BALANCE_DESEQUILIBREE"]
    a = r.anomalies[0]
    assert a.gravite is Gravite.BLOQUANTE
    assert (a.attendu, a.obtenu, a.ecart) == (Decimal("1000.00"), Decimal("1000.02"), Decimal("0.02"))


def test_balance_desequilibree_message_donne_les_totaux_et_le_sens():
    # Débits 15 500,00 ; crédits 15 000,00 → débits supérieurs de 500,00
    r = controler_equilibre(balance(
        ("512", "12500.00", "0"),
        ("607", "3000.00", "0"),
        ("101", "0", "10000.00"),
        ("707", "0", "5000.00"),
    ))
    message = r.anomalies[0].message
    assert "15500.00" in message and "15000.00" in message
    assert "débits supérieurs aux crédits de 500.00" in message
    assert r.anomalies[0].ecart == Decimal("-500.00")


def test_balance_desequilibree_json_ecart_signe():
    # Crédits − débits = 1 000,00 − 1 000,02 = −0,02
    r = controler_equilibre(balance(("512", "1000.02", "0"), ("707", "0", "1000.00")))
    d = r.anomalies[0].vers_dict()
    assert (d["attendu"], d["obtenu"], d["ecart"]) == ("1000.02", "1000.00", "-0.02")


def test_montant_negatif_compte_algebriquement_dans_les_totaux():
    # Débits : 100,00 + (−20,00) = 80,00 ; crédits : 80,00 → équilibrée
    r = controler_equilibre(balance(("607", "100.00", "0"), ("6097", "-20.00", "0"), ("707", "0", "80.00")))
    assert r.total_debit == Decimal("80.00")
    assert r.equilibree


def test_comptes_en_double_comptent_tous_dans_les_totaux():
    # Les deux lignes 607 sont dans le fichier : elles comptent toutes les deux.
    # Débits : 100 + 200 = 300 ; crédits : 300 → équilibrée (le doublon est signalé par lire_balance)
    r = controler_equilibre(balance(("607", "100", "0"), ("607", "200", "0"), ("707", "0", "300")))
    assert r.total_debit == Decimal("300")
    assert r.equilibree


def test_pas_d_arrondi_avant_comparaison():
    # Débits 100,000 ; crédits 100,011 → écart 0,011 > 0,01 → refusé
    # (des montants à 3 décimales ne viennent pas du CSV, mais la fonction ne doit pas arrondir)
    r = controler_equilibre(balance(("512", "100.000", "0"), ("707", "0", "100.011")))
    assert not r.equilibree


def test_controle_deterministe():
    b = balance(("512", "10", "0"), ("707", "0", "10"))
    assert controler_equilibre(b) == controler_equilibre(b)


def test_balance_complete_equilibre_non_partiel():
    r = controler_equilibre(balance(("512", "10", "0"), ("707", "0", "10")))
    assert (r.partiel, r.lignes_exclues) == (False, 0)
    d = r.vers_dict()
    assert (d["partiel"], d["lignes_exclues"]) == (False, 0)


def test_balance_avec_lignes_exclues_equilibre_partiel(tmp_path):
    from controle_financier.balance import lire_balance

    chemin = tmp_path / "b.csv"
    chemin.write_text(
        "numero_compte;libelle;debit;credit\n"
        "512;Banque;100;0\n"
        "707;Ventes;0;100\n"
        "X;Ligne invalide;50;0\n",   # exclue
        encoding="utf-8",
    )
    r = controler_equilibre(lire_balance(chemin).balance)
    # Totaux sans la ligne exclue : débits 100, crédits 100
    assert (r.total_debit, r.total_credit) == (Decimal("100"), Decimal("100"))
    assert (r.partiel, r.lignes_exclues) == (True, 1)
    d = r.vers_dict()
    assert (d["partiel"], d["lignes_exclues"]) == (True, 1)


def test_format_json_equilibre_cles_stables():
    d = controler_equilibre(balance(("512", "10", "0"), ("707", "0", "10"))).vers_dict()
    assert list(d) == [
        "total_debit", "total_credit", "ecart", "equilibree", "nombre_lignes", "partiel", "lignes_exclues",
    ]
    assert (d["total_debit"], d["ecart"]) == ("10.00", "0.00")


def test_balance_desequilibree_est_bloquante_et_message_contient_debits_credits_ecart():
    # Débits 1 000,00 ; crédits 1 000,02 → écart = 1 000,02 − 1 000,00 = +0,02
    r = controler_equilibre(balance(("512", "1000.00", "0"), ("707", "0", "1000.02")))
    a = r.anomalies[0]
    assert (a.code, a.gravite) == ("BALANCE_DESEQUILIBREE", Gravite.BLOQUANTE)
    assert "total débits 1000.00" in a.message
    assert "total crédits 1000.02" in a.message
    assert "écart (crédits − débits) 0.02" in a.message
