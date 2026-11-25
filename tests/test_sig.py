"""Tests de calculer_sig sur une petite balance fictive calculée à la main.

=============================================================================
BALANCE FICTIVE « PETITE » (29 comptes) — tous les montants en euros
=============================================================================
Compte  Libellé                                  Débit      Crédit   Rubrique (plan_sig.toml)
101     Capital                                      0     10 000    (bilan, non classé : normal)
512     Banque                                  22 300          0    (bilan)
607     Achats de marchandises                  40 000          0    coût d'achat march. vendues
6037    Variation stocks marchandises            2 000          0    coût d'achat march. vendues
6097    RRR obtenus sur marchandises                 0      1 000    coût d'achat march. vendues
601     Achats de matières premières            15 000          0    consommations tiers
6031    Variation stocks matières premières          0        500    consommations tiers
606     Achats non stockés                       3 000          0    consommations tiers
613     Locations                                6 000          0    consommations tiers
622     Honoraires                               2 500          0    consommations tiers
635     Autres impôts et taxes                   1 800          0    impôts et taxes
641     Rémunérations du personnel              30 000          0    charges de personnel
645     Charges de sécurité sociale             12 000          0    charges de personnel
6811    Dotations aux amortissements             5 000          0    dotations exploitation
651     Redevances                                 400          0    autres charges
661     Charges d'intérêts                       1 200          0    charges financières
671     Charges except. sur op. de gestion         300          0    charges except. décaissables
675     VNC des éléments d'actif cédés           4 000          0    VNC actifs cédés
695     Impôts sur les bénéfices                 3 000          0    impôts sur les bénéfices
707     Ventes de marchandises                       0     70 000    ventes de marchandises
701     Ventes de produits finis                     0     55 000    production vendue
7135    Variation stocks de produits                 0      1 500    production stockée
740     Subventions d'exploitation                   0      2 000    subventions d'exploitation
781     Reprises d'exploitation                      0        800    reprises exploitation
791     Transferts de charges d'exploitation         0        600    transferts charges exploitation
758     Produits divers de gestion courante          0        200    autres produits
762     Produits des autres immo. financières        0        900    produits financiers
775     Produits des cessions d'actif                0      5 000    produits de cession
777     QP subventions d'investissement              0      1 000    QP subventions investissement
                                                -------    -------
Totaux                                          148 500    148 500   (équilibrée)

Détail du total des débits : 22 300 + 40 000 + 2 000 + 15 000 + 3 000 + 6 000 + 2 500
  + 1 800 + 30 000 + 12 000 + 5 000 + 400 + 1 200 + 300 + 4 000 + 3 000 = 148 500
Détail du total des crédits : 10 000 + 1 000 + 500 + 70 000 + 55 000 + 1 500 + 2 000
  + 800 + 600 + 200 + 900 + 5 000 + 1 000 = 148 500

=============================================================================
CALCUL À LA MAIN
=============================================================================
Rappel : rubrique de charges = débit − crédit ; rubrique de produits = crédit − débit.

1. Marge commerciale
   Ventes de marchandises = 70 000
   Coût d'achat des marchandises vendues = 607 + 6037 + 6097
                                         = 40 000 + 2 000 + (0 − 1 000) = 41 000
   MC = 70 000 − 41 000 = 29 000

2. Production de l'exercice
   Production vendue 701 = 55 000 ; production stockée 7135 = 1 500 ; immobilisée = 0
   Production = 55 000 + 1 500 + 0 = 56 500

3. Valeur ajoutée
   Consommations tiers = 601 + 6031 + 606 + 613 + 622
                       = 15 000 + (0 − 500) + 3 000 + 6 000 + 2 500 = 26 000
   VA = 29 000 + 56 500 − 26 000 = 59 500

4. EBE
   Subventions 740 = 2 000 ; impôts et taxes 635 = 1 800 ;
   personnel 641 + 645 = 30 000 + 12 000 = 42 000
   EBE = 59 500 + 2 000 − 1 800 − 42 000 = 17 700

5. Résultat d'exploitation
   RE = 17 700 + reprises 781 (800) + transferts 791 (600) + autres produits 758 (200)
        − dotations 6811 (5 000) − autres charges 651 (400)
      = 17 700 + 800 + 600 + 200 − 5 000 − 400 = 13 900

6. Résultat financier (sous-total, hors tableau PCG)
   RF = produits financiers 762 (900) − charges financières 661 (1 200) = −300

7. RCAI
   Pas de quotes-parts (655, 755) : RCAI = 13 900 + 0 − 0 + (−300) = 13 600

8. Résultat exceptionnel
   RExc = 775 (5 000) + 777 (1 000) − 671 (300) − 675 (4 000) = 1 700

9. Résultat net
   Pas de participation (691). IS 695 = 3 000.
   RN = 13 600 + 1 700 − 0 − 3 000 = 12 300

Vérification indépendante : total classe 7 − total classe 6
   Classe 7 (crédit − débit) = 70 000 + 55 000 + 1 500 + 2 000 + 800 + 600 + 200
                               + 900 + 5 000 + 1 000 = 137 000
   Classe 6 (débit − crédit) = 40 000 + 2 000 − 1 000 + 15 000 − 500 + 3 000 + 6 000
                               + 2 500 + 1 800 + 30 000 + 12 000 + 5 000 + 400 + 1 200
                               + 300 + 4 000 + 3 000 = 124 700
   137 000 − 124 700 = 12 300 = RN ✔

VARIANTE EN PERTE : mêmes comptes, mais 641 = 50 000 au lieu de 30 000 (+20 000 de charges)
   et 512 = 2 300 au lieu de 22 300 (pour rester équilibrée : −20 000 au débit, +20 000 au débit).
   Seuls les SIG à partir de l'EBE changent, de −20 000 :
   EBE = 17 700 − 20 000 = −2 300 (insuffisance brute d'exploitation)
   RE = 13 900 − 20 000 = −6 100 ; RCAI = 13 600 − 20 000 = −6 400
   RExc inchangé = 1 700 ; RN = 12 300 − 20 000 = −7 700
   MC (29 000), production (56 500), VA (59 500), RF (−300) inchangés.
=============================================================================
"""

from decimal import Decimal
from pathlib import Path

import pytest

from controle_financier.anomalies import Gravite
from controle_financier.balance import Balance, LigneBalance
from controle_financier.configuration import charger_configuration
from controle_financier.sig import calculer_sig

CONFIG = charger_configuration(Path(__file__).parent.parent / "config" / "plan_sig.toml").configuration

PETITE_BALANCE = [
    ("101", "Capital", "0", "10000"),
    ("512", "Banque", "22300", "0"),
    ("607", "Achats de marchandises", "40000", "0"),
    ("6037", "Variation stocks marchandises", "2000", "0"),
    ("6097", "RRR obtenus sur marchandises", "0", "1000"),
    ("601", "Achats de matières premières", "15000", "0"),
    ("6031", "Variation stocks matières premières", "0", "500"),
    ("606", "Achats non stockés", "3000", "0"),
    ("613", "Locations", "6000", "0"),
    ("622", "Honoraires", "2500", "0"),
    ("635", "Autres impôts et taxes", "1800", "0"),
    ("641", "Rémunérations du personnel", "30000", "0"),
    ("645", "Charges de sécurité sociale", "12000", "0"),
    ("6811", "Dotations aux amortissements", "5000", "0"),
    ("651", "Redevances", "400", "0"),
    ("661", "Charges d'intérêts", "1200", "0"),
    ("671", "Charges exceptionnelles sur opérations de gestion", "300", "0"),
    ("675", "VNC des éléments d'actif cédés", "4000", "0"),
    ("695", "Impôts sur les bénéfices", "3000", "0"),
    ("707", "Ventes de marchandises", "0", "70000"),
    ("701", "Ventes de produits finis", "0", "55000"),
    ("7135", "Variation stocks de produits", "0", "1500"),
    ("740", "Subventions d'exploitation", "0", "2000"),
    ("781", "Reprises d'exploitation", "0", "800"),
    ("791", "Transferts de charges d'exploitation", "0", "600"),
    ("758", "Produits divers de gestion courante", "0", "200"),
    ("762", "Produits des autres immobilisations financières", "0", "900"),
    ("775", "Produits des cessions d'éléments d'actif", "0", "5000"),
    ("777", "Quote-part des subventions d'investissement", "0", "1000"),
]


def construire(lignes, lignes_exclues=0):
    return Balance(
        tuple(
            LigneBalance(c, lib, Decimal(d), Decimal(k), ligne=i + 2)
            for i, (c, lib, d, k) in enumerate(lignes)
        ),
        encodage="utf-8",
        lignes_exclues=lignes_exclues,
    )


def remplacer(lignes, compte, debit=None, credit=None):
    """Copie de la balance avec le débit et/ou le crédit d'un compte modifié."""
    return [
        (c, lib, debit if (c == compte and debit is not None) else d,
         credit if (c == compte and credit is not None) else k)
        for c, lib, d, k in lignes
    ]


@pytest.fixture(scope="module")
def resultat():
    return calculer_sig(construire(PETITE_BALANCE), CONFIG)


# --------------------------------------------------------------------------
# Balance bénéficiaire : chaque SIG (valeurs du calcul à la main ci-dessus)
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "sig, attendu",
    [
        ("marge_commerciale", "29000"),
        ("production_exercice", "56500"),
        ("valeur_ajoutee", "59500"),
        ("excedent_brut_exploitation", "17700"),
        ("resultat_exploitation", "13900"),
        ("resultat_financier", "-300"),
        ("resultat_courant_avant_impot", "13600"),
        ("resultat_exceptionnel", "1700"),
        ("resultat_net", "12300"),
    ],
)
def test_petite_balance_chaque_sig_egal_au_calcul_a_la_main(resultat, sig, attendu):
    assert resultat.sig[sig].montant == Decimal(attendu)


def test_petite_balance_aucune_anomalie(resultat):
    # 101 et 512 (bilan) ne sont pas à classer : aucune anomalie COMPTE_NON_CLASSE.
    assert resultat.anomalies == ()
    assert resultat.calcule


def test_resultat_net_egal_classe_7_moins_classe_6(resultat):
    # 137 000 − 124 700 = 12 300 (voir calcul en tête de fichier)
    assert resultat.sig["resultat_net"].montant == Decimal("137000") - Decimal("124700")


def test_ordre_des_sig_conforme_a_la_configuration(resultat):
    assert list(resultat.sig) == [s.code for s in CONFIG.sig]


def test_type_sous_total_du_resultat_financier(resultat):
    assert resultat.sig["resultat_financier"].type == "sous_total"
    assert resultat.sig["resultat_net"].type == "sig_pcg"


# --------------------------------------------------------------------------
# Rubriques et traçabilité
# --------------------------------------------------------------------------


def test_rubrique_cout_achat_marchandises_avec_rrr_qui_diminue(resultat):
    # 40 000 + 2 000 + (0 − 1 000) = 41 000
    r = resultat.rubriques["cout_achat_marchandises_vendues"]
    assert r.montant == Decimal("41000")
    assert [(d.numero_compte, d.solde, d.contribution) for d in r.comptes] == [
        ("607", Decimal("40000"), Decimal("40000")),
        ("6037", Decimal("2000"), Decimal("2000")),
        ("6097", Decimal("-1000"), Decimal("-1000")),
    ]


def test_rubrique_de_produits_presentee_en_positif(resultat):
    # 707 : solde = 0 − 70 000 = −70 000 ; présenté en produit : +70 000
    d = resultat.rubriques["ventes_marchandises"].comptes[0]
    assert (d.solde, d.contribution) == (Decimal("-70000"), Decimal("70000"))


def test_rubrique_sans_compte_vaut_zero(resultat):
    r = resultat.rubriques["production_immobilisee"]
    assert (r.montant, r.comptes) == (Decimal("0"), ())


def test_detail_par_compte_de_la_marge_commerciale(resultat):
    # Contribution de chaque compte à la marge : ventes en +, coût d'achat en −.
    # 707 : +70 000 ; 607 : −40 000 ; 6037 : −2 000 ; 6097 : −(−1 000) = +1 000
    # Somme : 70 000 − 40 000 − 2 000 + 1 000 = 29 000
    detail = resultat.sig["marge_commerciale"].comptes
    assert [(d.numero_compte, d.contribution) for d in detail] == [
        ("707", Decimal("70000")),
        ("607", Decimal("-40000")),
        ("6037", Decimal("-2000")),
        ("6097", Decimal("1000")),
    ]
    assert sum(d.contribution for d in detail) == Decimal("29000")


def test_composantes_de_la_valeur_ajoutee(resultat):
    # VA = MC 29 000 + production 56 500 − consommations 26 000
    va = resultat.sig["valeur_ajoutee"]
    assert [(c.element, c.signe, c.montant) for c in va.composantes] == [
        ("marge_commerciale", 1, Decimal("29000")),
        ("production_exercice", 1, Decimal("56500")),
        ("consommations_tiers", -1, Decimal("26000")),
    ]


@pytest.mark.parametrize("sig", [s.code for s in CONFIG.sig])
def test_somme_des_contributions_par_compte_egale_le_sig(resultat, sig):
    s = resultat.sig[sig]
    assert sum((d.contribution for d in s.comptes), Decimal("0")) == s.montant


def test_resultat_net_reprend_tous_les_comptes_de_gestion(resultat):
    comptes = {d.numero_compte for d in resultat.sig["resultat_net"].comptes}
    attendus = {c for c, _, _, _ in PETITE_BALANCE if c[0] in "67"}
    assert comptes == attendus  # 27 comptes de classes 6 et 7, ni plus ni moins


# --------------------------------------------------------------------------
# Entreprise en perte (variante calculée à la main en tête de fichier)
# --------------------------------------------------------------------------


@pytest.fixture(scope="module")
def resultat_perte():
    lignes = remplacer(remplacer(PETITE_BALANCE, "641", debit="50000"), "512", debit="2300")
    return calculer_sig(construire(lignes), CONFIG)


@pytest.mark.parametrize(
    "sig, attendu",
    [
        ("marge_commerciale", "29000"),
        ("production_exercice", "56500"),
        ("valeur_ajoutee", "59500"),
        ("excedent_brut_exploitation", "-2300"),
        ("resultat_exploitation", "-6100"),
        ("resultat_financier", "-300"),
        ("resultat_courant_avant_impot", "-6400"),
        ("resultat_exceptionnel", "1700"),
        ("resultat_net", "-7700"),
    ],
)
def test_entreprise_en_perte_chaque_sig(resultat_perte, sig, attendu):
    assert resultat_perte.sig[sig].montant == Decimal(attendu)


# --------------------------------------------------------------------------
# Comptes non classés et à ventiler
# --------------------------------------------------------------------------


def test_compte_de_classe_6_non_classe_bloquant_jamais_ignore():
    # 600 n'a aucune racine dans plan_sig.toml
    lignes = PETITE_BALANCE + [("600", "Compte inconnu", "320", "0")]
    r = calculer_sig(construire(lignes), CONFIG)
    assert [a.code for a in r.anomalies] == ["COMPTE_NON_CLASSE"]
    a = r.anomalies[0]
    assert (a.gravite, a.compte, a.obtenu, a.ligne) == (Gravite.BLOQUANTE, "600", Decimal("320"), 31)
    assert "plan_sig.toml" in a.message


def test_compte_de_classe_7_non_classe_bloquant():
    lignes = PETITE_BALANCE + [("798", "Compte inconnu", "0", "50")]
    r = calculer_sig(construire(lignes), CONFIG)
    assert [(a.code, a.compte) for a in r.anomalies] == [("COMPTE_NON_CLASSE", "798")]


# Règle modifiée par l'utilisateur (choix 3) : un compte non classé à solde
# exactement nul est une INFORMATION ; il reste bloquant si son solde est non nul.


def test_compte_non_classe_solde_nul_information():
    # 682 : débit 0, crédit 0 → solde 0
    lignes = PETITE_BALANCE + [("682", "Compte inconnu", "0", "0")]
    r = calculer_sig(construire(lignes), CONFIG)
    assert [a.code for a in r.anomalies] == ["COMPTE_NON_CLASSE_SOLDE_NUL"]
    assert r.anomalies[0].gravite is Gravite.INFORMATION
    assert r.anomalies[0].compte == "682"


def test_compte_non_classe_mouvemente_mais_solde_nul_information():
    # 682 : débit 150, crédit 150 → solde 150 − 150 = 0 (mouvementé mais soldé)
    lignes = PETITE_BALANCE + [("682", "Compte inconnu", "150", "150")]
    r = calculer_sig(construire(lignes), CONFIG)
    assert [a.code for a in r.anomalies] == ["COMPTE_NON_CLASSE_SOLDE_NUL"]


def test_compte_non_classe_solde_d_un_centime_reste_bloquant():
    # 682 : débit 0,01 → solde 0,01 ≠ 0 (aucune tolérance)
    lignes = PETITE_BALANCE + [("682", "Compte inconnu", "0.01", "0")]
    r = calculer_sig(construire(lignes), CONFIG)
    assert [a.code for a in r.anomalies] == ["COMPTE_NON_CLASSE"]
    assert r.anomalies[0].gravite is Gravite.BLOQUANTE


def test_compte_non_classe_solde_nul_ne_change_aucun_sig():
    lignes = PETITE_BALANCE + [("682", "Compte inconnu", "0", "0")]
    r = calculer_sig(construire(lignes), CONFIG)
    assert r.sig["resultat_net"].montant == Decimal("12300")


# --------------------------------------------------------------------------
# Cas de signe sur la petite balance (correction 2 de l'utilisateur)
# --------------------------------------------------------------------------
#
# 6037 CRÉDITEUR de 1 000 (stock de marchandises en hausse).
# Dans la petite balance, 6037 est DÉBITEUR de 2 000. On compare trois états,
# en ne changeant que 6037 (et 512 pour garder la balance équilibrée) :
#
#   a) 6037 débiteur de 2 000 (petite balance) :
#      coût d'achat = 40 000 + 2 000 − 1 000 = 41 000 ; MC = 70 000 − 41 000 = 29 000
#   b) 6037 soldé (débit 0, crédit 0) :
#      coût d'achat = 40 000 + 0 − 1 000 = 39 000 ; MC = 70 000 − 39 000 = 31 000
#   c) 6037 créditeur de 1 000 (débit 0, crédit 1 000 → solde −1 000) :
#      coût d'achat = 40 000 − 1 000 − 1 000 = 38 000 ; MC = 70 000 − 38 000 = 32 000
#
#   Effet propre du 6037 créditeur de 1 000 : c − b = 32 000 − 31 000 = +1 000 sur la MC.
#   Comme rien d'autre ne change, VA, EBE, RE, RCAI et RN augmentent aussi de +1 000
#   par rapport à b. RN en c = 12 300 + 3 000 = 15 300 (+2 000 de débit retiré, +1 000 de crédit).
#
#   Équilibre de c : débits 148 500 − 2 000 (6037) + 3 000 (512 : 22 300 → 25 300) = 149 500 ;
#   crédits 148 500 + 1 000 (6037) = 149 500.
#   Équilibre de b : débits 148 500 − 2 000 + 2 000 (512 : 22 300 → 24 300) = 148 500.


def test_6037_crediteur_de_1000_augmente_la_marge_de_1000():
    soldee = remplacer(remplacer(PETITE_BALANCE, "6037", debit="0", credit="0"), "512", debit="24300")
    crediteur = remplacer(remplacer(PETITE_BALANCE, "6037", debit="0", credit="1000"), "512", debit="25300")
    mc_soldee = calculer_sig(construire(soldee), CONFIG).sig["marge_commerciale"].montant
    r = calculer_sig(construire(crediteur), CONFIG)
    assert mc_soldee == Decimal("31000")
    assert r.sig["marge_commerciale"].montant == Decimal("32000")
    assert r.sig["marge_commerciale"].montant - mc_soldee == Decimal("1000")
    assert r.sig["resultat_net"].montant == Decimal("15300")
    assert r.anomalies == ()


def test_6037_crediteur_variantes_equilibrees():
    from controle_financier.balance import controler_equilibre

    soldee = remplacer(remplacer(PETITE_BALANCE, "6037", debit="0", credit="0"), "512", debit="24300")
    crediteur = remplacer(remplacer(PETITE_BALANCE, "6037", debit="0", credit="1000"), "512", debit="25300")
    assert controler_equilibre(construire(soldee)).total_debit == Decimal("148500")
    r = controler_equilibre(construire(crediteur))
    assert (r.total_debit, r.total_credit, r.equilibree) == (Decimal("149500"), Decimal("149500"), True)


@pytest.mark.parametrize("compte", ["609", "6098", "603", "608", "709"])
def test_compte_global_a_ventiler_bloquant(compte):
    lignes = PETITE_BALANCE + [(compte, "Compte global", "0", "100")]
    r = calculer_sig(construire(lignes), CONFIG)
    assert [(a.code, a.compte) for a in r.anomalies] == [("COMPTE_A_VENTILER", compte)]
    assert r.anomalies[0].gravite is Gravite.BLOQUANTE


def test_compte_a_ventiler_n_entre_dans_aucun_sig():
    lignes = PETITE_BALANCE + [("609", "RRR non ventilés", "0", "100")]
    r = calculer_sig(construire(lignes), CONFIG)
    # Le 609 est signalé mais pas ajouté : la marge reste 29 000.
    assert r.sig["marge_commerciale"].montant == Decimal("29000")


def test_compte_7098_va_en_production_vendue():
    # 7098 débiteur de 500 → production vendue = 55 000 − 500 = 54 500
    lignes = PETITE_BALANCE + [("7098", "RRR sur activités annexes", "500", "0")]
    r = calculer_sig(construire(lignes), CONFIG)
    assert r.anomalies == ()
    assert r.rubriques["production_vendue"].montant == Decimal("54500")


# --------------------------------------------------------------------------
# Balance incomplète : pas de calcul
# --------------------------------------------------------------------------


def test_balance_partielle_aucun_sig_calcule():
    r = calculer_sig(construire(PETITE_BALANCE, lignes_exclues=1), CONFIG)
    assert not r.calcule
    assert r.sig is None and r.rubriques is None


def test_calcul_deterministe():
    b = construire(PETITE_BALANCE)
    assert calculer_sig(b, CONFIG) == calculer_sig(b, CONFIG)


def test_petite_balance_est_equilibree_148_500():
    # Vérifie le tableau en tête de fichier : débits = crédits = 148 500
    from controle_financier.balance import controler_equilibre

    r = controler_equilibre(construire(PETITE_BALANCE))
    assert (r.total_debit, r.total_credit, r.equilibree) == (Decimal("148500"), Decimal("148500"), True)


def test_variante_en_perte_est_equilibree():
    from controle_financier.balance import controler_equilibre

    lignes = remplacer(remplacer(PETITE_BALANCE, "641", debit="50000"), "512", debit="2300")
    assert controler_equilibre(construire(lignes)).equilibree


def test_petite_balance_sans_anomalie_de_cloture():
    from controle_financier.cloture import controler_cloture

    assert controler_cloture(construire(PETITE_BALANCE), CONFIG) == ()


# --------------------------------------------------------------------------
# Cas de signe : 6096 CRÉDITEUR de 500 (RRR obtenus sur achats non stockés)
# --------------------------------------------------------------------------
#
# Ajout à la petite balance : 6096 débit 0, crédit 500 (solde −500).
# Contrepartie : 512 débit 22 300 + 500 = 22 800.
#
# Équilibre : débits 148 500 + 500 (512) = 149 000 ;
#             crédits 148 500 + 500 (6096) = 149 000. ✔
#
# Consommations tiers = 601 + 6031 + 606 + 613 + 622 + 6096
#                     = 15 000 − 500 + 3 000 + 6 000 + 2 500 + (0 − 500) = 25 500
# Marge commerciale : inchangée = 29 000 (6096 n'est pas un compte de marchandises)
# VA  = 29 000 + 56 500 − 25 500 = 60 000   (+500)
# EBE = 60 000 + 2 000 − 1 800 − 42 000 = 18 200   (+500)
# RN  = 12 300 + 500 = 12 800 (rien d'autre ne change)
# CAF : 15 000 par les deux méthodes (voir test_caf.py)

VARIANTE_6096 = remplacer(PETITE_BALANCE, "512", debit="22800") + [
    ("6096", "RRR obtenus sur approvisionnements non stockés", "0", "500"),
]


@pytest.mark.parametrize(
    "element, attendu",
    [
        ("consommations_tiers", "25500"),
        ("marge_commerciale", "29000"),
        ("valeur_ajoutee", "60000"),
        ("excedent_brut_exploitation", "18200"),
        ("resultat_net", "12800"),
    ],
)
def test_6096_crediteur_de_500_diminue_les_consommations(element, attendu):
    r = calculer_sig(construire(VARIANTE_6096), CONFIG)
    montant = r.rubriques[element].montant if element in r.rubriques else r.sig[element].montant
    assert montant == Decimal(attendu)
    assert r.anomalies == ()


def test_6096_variante_equilibree():
    from controle_financier.balance import controler_equilibre

    r = controler_equilibre(construire(VARIANTE_6096))
    assert (r.total_debit, r.total_credit, r.equilibree) == (Decimal("149000"), Decimal("149000"), True)


def test_6096_crediteur_pas_de_solde_anormal():
    from controle_financier.soldes import controler_soldes_anormaux

    assert controler_soldes_anormaux(construire(VARIANTE_6096), CONFIG) == ()
