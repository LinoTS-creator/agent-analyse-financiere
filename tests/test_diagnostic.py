"""Étape 3, lot D : diagnostic (règles de config/diagnostic.toml, moteur, vocabulaire, octets).

Chaque variante de la balance reste équilibrée ; les valeurs attendues sont calculées à la
main en commentaire.
"""

import hashlib
import tomllib
from decimal import Decimal

import pytest

from controle_financier.anomalies import creer_anomalie
from controle_financier.bilan import calculer_bilan_fonctionnel
from controle_financier.caf import calculer_caf
from controle_financier.diagnostic import (
    DIAGNOSTIC_PAR_DEFAUT, MOTS_INTERDITS, charger_regles, evaluer_diagnostic, mots_interdits, nombre_en_texte,
)
from controle_financier.ratios import calculer_ratios
from controle_financier.sig import calculer_sig
from controle_financier.sortie import vers_json
from test_bilan_classement import BALANCE_BILAN, CONFIG
from test_ratios import PERSONNEL_EN_PLUS, remplacer
from test_sig import construire

D = Decimal
REGLES = charger_regles().regles
TEXTE_REGLES = DIAGNOSTIC_PAR_DEFAUT.read_text(encoding="utf-8")


def diag(lignes, regles=REGLES, anomalies=(), lignes_exclues=0):
    balance = construire(lignes, lignes_exclues=lignes_exclues)
    sig, caf = calculer_sig(balance, CONFIG), calculer_caf(balance, CONFIG)
    bilan = calculer_bilan_fonctionnel(balance, CONFIG, sig, anomalies)
    ratios = calculer_ratios(balance, CONFIG, sig, caf, bilan, anomalies)
    return evaluer_diagnostic(regles, bilan, ratios, anomalies)


def declenchees(d):
    return [p.regle for p in d.points_attention]


def point(d, code):
    return next(p for p in d.points_attention if p.regle == code)


def regles_modifiees(tmp_path, avant, apres):
    assert TEXTE_REGLES.count(avant) == 1, avant
    chemin = tmp_path / "diagnostic.toml"
    chemin.write_text(TEXTE_REGLES.replace(avant, apres), encoding="utf-8")
    return charger_regles(chemin)


# --------------------------------------------------------------------------
# Variantes de la balance de l'exemple
# --------------------------------------------------------------------------
# FR < 0 et BFR > 0 : 2154 + 38 000 (88 000) financé par 519 + 38 000 (40 000).
#   emplois stables 71 000 + 38 000 = 109 000 ; FR = 104 800 − 109 000 = −4 200 ; BFR = 5 700
#   TN = −4 200 − 5 700 = −9 900 ; vérif. 31 600 − (1 500 + 40 000) = −9 900
FR_NEGATIF = remplacer(remplacer(BALANCE_BILAN, "2154", ("2154", "Matériel industriel", "88000", "0")),
                       "519", ("519", "Concours bancaires courants", "0", "40000"))
# FR < 0 et BFR < 0 : 2154 + 40 000 (90 000), financé par 401 + 20 000 (32 000) et 519 + 20 000 (22 000).
#   FR = 104 800 − 111 000 = −6 200 ; BFRE = 33 300 − 40 400 = −7 100 ; BFR = −7 100 − 7 200 = −14 300
#   TN = −6 200 + 14 300 = 8 100 ; vérif. 31 600 − (1 500 + 22 000) = 8 100
#   délai fournisseurs = 32 000 ÷ 78 600 × 360 = 146,564… → 146,56 j
FR_ET_BFR_NEGATIFS = remplacer(remplacer(remplacer(
    BALANCE_BILAN, "2154", ("2154", "Matériel industriel", "90000", "0")),
    "401", ("401", "Fournisseurs", "0", "32000")),
    "519", ("519", "Concours bancaires courants", "0", "22000"))
# Délai clients : 411 + 12 000 (30 000), banque 28 300 − 12 000 = 16 300.
#   30 000 ÷ (125 000 × 1,2) × 360 = 72,00 j
CLIENTS_LENTS = remplacer(remplacer(BALANCE_BILAN, "411", ("411", "Clients", "30000", "0")),
                          "5121", ("5121", "Banque A", "16300", "0"))
# Stock de marchandises 37 + 3 000 (12 000), banque 25 300. SF 12 000, SI 14 000, moyen 13 000 ;
#   13 000 ÷ 41 000 × 360 = 114,146… → 114,15 j
STOCKS_LENTS = remplacer(remplacer(BALANCE_BILAN, "37", ("37", "Stock de marchandises", "12000", "0")),
                         "5121", ("5121", "Banque A", "25300", "0"))
# Achats de marchandises 607 + 40 000 (80 000), banque 28 300 − 40 000 = −11 700 (créditrice).
#   marge = 70 000 − 81 000 = −11 000 ; −11 000 ÷ 70 000 × 100 = −15,714… → −15,71 %
MARGE_NEGATIVE = remplacer(remplacer(BALANCE_BILAN, "607", ("607", "Achats de marchandises", "80000", "0")),
                           "5121", ("5121", "Banque A", "0", "11700"))


def emprunt(montant):
    """164 porté à 30 000 + montant, banque 28 300 + montant : capacité = (30 000 + montant) ÷ 14 500."""
    return remplacer(remplacer(BALANCE_BILAN, "164", ("164", "Emprunts", "0", str(30000 + montant))),
                     "5121", ("5121", "Banque A", str(28300 + montant), "0"))


# ==========================================================================
# Fichier de règles
# ==========================================================================


# Lot C2 (plan validé) : deux règles d'évolution s'ajoutent aux 12 règles sur un exercice ;
# version 0.1 → 0.2, périmètre « un_seul_exercice » → « un_ou_deux_exercices ».
# Sans balance N−1 (cas de ce fichier de tests), elles sont « non évaluées », avec le motif.
REGLES_EVOLUTION = ("BAISSE_TAUX_MARGE_COMMERCIALE", "BAISSE_RESULTAT_NET")
MOTIF_SANS_N_1 = "aucune balance de l'exercice précédent (N−1) fournie"


def sans_evolution(regles_non_evaluees):
    """Règles non évaluées hors règles d'évolution (toujours non évaluées sans balance N−1)."""
    return [r for r in regles_non_evaluees if r.regle not in REGLES_EVOLUTION]


def test_fichier_reel_valide_quatorze_regles():
    r = charger_regles()
    assert r.anomalies == ()
    assert len(REGLES.regles) == 14                                     # 12 + 2 règles d'évolution (lot C2)
    assert tuple(x.code for x in REGLES.regles[-2:]) == REGLES_EVOLUTION
    assert (REGLES.version, REGLES.perimetre) == ("0.2-indicatif", "un_ou_deux_exercices")
    assert REGLES.sha256 == hashlib.sha256(DIAGNOSTIC_PAR_DEFAUT.read_bytes()).hexdigest()


def test_justification_des_delais_cite_l_article_l441_10():
    for code in ("DELAI_CLIENTS_ELEVE", "DELAI_FOURNISSEURS_ELEVE"):
        regle = next(r for r in REGLES.regles if r.code == code)
        assert "article L441-10 du Code de commerce" in regle.justification
        assert mots_interdits(regle.justification) == []


def test_regle_fr_exige_fr_negatif_et_bfr_positif():
    regle = next(r for r in REGLES.regles if r.code == "FR_NEGATIF_BFR_POSITIF")
    assert [(c.indicateur, c.operateur, c.seuil) for c in regle.conditions] == [("fr", "<", D("0")), ("bfr", ">", D("0"))]


def test_solidites_des_regles():
    solidite = {r.code: r.solidite for r in REGLES.regles}
    assert solidite["PERSONNEL_VA_ELEVEE"] == solidite["ROTATION_STOCKS_MARCHANDISES_LENTE"] == "fragile"
    assert solidite["DELAI_CLIENTS_ELEVE"] == solidite["DELAI_FOURNISSEURS_ELEVE"] == "moyenne"
    assert solidite["TRESORERIE_NETTE_NEGATIVE"] == solidite["FR_NEGATIF_BFR_POSITIF"] == "forte"
    assert solidite["BAISSE_RESULTAT_NET"] == "moyenne"                  # lot C2
    assert [c for c, s in solidite.items() if s == "fragile"] == [
        "PERSONNEL_VA_ELEVEE", "ROTATION_STOCKS_MARCHANDISES_LENTE", "BAISSE_TAUX_MARGE_COMMERCIALE"]   # lot C2


@pytest.mark.parametrize("avant, apres, extrait", [
    ('piste = "Examiner l\'échéancier des emprunts', 'piste = "Il faut examiner l\'échéancier des emprunts', "terme interdit (Il faut)"),
    ('constat = "Le délai de paiement des clients est de {delai_clients}, au-delà',
     'constat = "Le délai de paiement des clients est illégal : {delai_clients}, au-delà', "terme interdit (légal)"),
    ('indicateur = "delai_clients", operateur = ">"', 'indicateur = "delai_client", operateur = ">"', "indicateur « delai_client » inconnu"),
    ('indicateur = "delai_clients", operateur = ">"', 'indicateur = "delai_clients", operateur = "=="', "opérateur « == » inconnu"),
    ('operateur = ">", seuil = "60" }]\nconstat = "Le délai de paiement des clients',
     'operateur = ">", seuil = "60 jours" }]\nconstat = "Le délai de paiement des clients', "le seuil « 60 jours »"),
    ('operateur = ">", seuil = "3" }', 'operateur = ">", seuil = 3 }', "le seuil « 3 » doit être un texte décimal"),
    ('solidite = "fragile"\njustification = "Un trimestre', 'solidite = "faible"\njustification = "Un trimestre', "solidite = « faible » inconnue"),
    ('au-delà de {seuil_delai_clients}', 'au-delà de {seuil}', "cite {seuil}"),
    ('code = "PERTE"', 'code = "EBE_NEGATIF"', "code défini deux fois"),
    ('perimetre = "un_ou_deux_exercices"', 'perimetre = "plusieurs_exercices"', "perimetre = « plusieurs_exercices » inconnu"),
    ('conditions = [{ indicateur = "taux_ebe", operateur = "<", seuil = "0" }]', 'conditions = []', "liste non vide"),
])
def test_fichier_de_regles_invalide_refuse(tmp_path, avant, apres, extrait):
    r = regles_modifiees(tmp_path, avant, apres)
    assert r.regles is None and {a.code for a in r.anomalies} == {"CONFIG_INVALIDE"}
    assert all(a.gravite.value == "bloquante" for a in r.anomalies)
    assert any(extrait in a.message for a in r.anomalies), [a.message for a in r.anomalies]


def test_fichier_de_regles_absent(tmp_path):
    r = charger_regles(tmp_path / "absent.toml")
    assert r.regles is None and [a.code for a in r.anomalies] == ["CONFIG_INVALIDE"]


# ==========================================================================
# Vocabulaire
# ==========================================================================


@pytest.mark.parametrize("texte", [
    "Il faut réduire les stocks.", "Vous devez relancer les clients.", "L'entreprise doit emprunter.",
    "Les associés doivent apporter.", "Notre recommandation est simple.", "Un conseil : vendre.",
    "Ce sera certainement mieux.", "Résultat garanti.", "Ce délai est illégal.", "Plafond légal dépassé.",
    "Pratique illicite.", "Une infraction.", "Une sanction possible.",
])
def test_detecteur_de_vocabulaire_interdit(texte):
    assert mots_interdits(texte), texte


@pytest.mark.parametrize("texte", ["À cet endroit du bilan.", "Le droit des sociétés.", "Examiner l'échéancier."])
def test_detecteur_ne_signale_pas_les_mots_voisins(texte):
    assert mots_interdits(texte) == []


def test_vocabulaire_du_fichier_de_regles():
    # Tout le texte du fichier, commentaires compris.
    assert mots_interdits(TEXTE_REGLES) == []
    donnees = tomllib.loads(TEXTE_REGLES)
    textes = [donnees["avertissement"]] + [r[c] for r in donnees["regles"]
                                           for c in ("libelle", "justification", "constat", "piste")]
    assert all(mots_interdits(t) == [] for t in textes)
    assert len(MOTS_INTERDITS) == 11


SCENARIOS = {
    "fr_negatif": FR_NEGATIF, "fr_et_bfr_negatifs": FR_ET_BFR_NEGATIFS, "clients_lents": CLIENTS_LENTS,
    "stocks_lents": STOCKS_LENTS, "marge_negative": MARGE_NEGATIVE, "personnel": PERSONNEL_EN_PLUS,
    "emprunt": emprunt(20000),
}


def test_vocabulaire_de_la_sortie_et_les_douze_regles_couvertes():
    vues = set()
    for nom, lignes in SCENARIOS.items():
        d = diag(lignes)
        vues |= set(declenchees(d))
        assert mots_interdits(vers_json(d.vers_dict())) == [], nom
    # Chaque règle sur un exercice a été déclenchée au moins une fois ; les règles d'évolution
    # le sont dans test_diagnostic_evolution.py (elles demandent une balance N−1) — lot C2.
    assert vues == {r.code for r in REGLES.regles} - set(REGLES_EVOLUTION)


# ==========================================================================
# Règles
# ==========================================================================


def test_exemple_du_plan_aucun_point_d_attention():
    # FR 33 800 > 0 ; TN 28 100 > 0 ; personnel / VA 70,59 ≤ 80 ; rotation 87,80 ≤ 90 ; capacité 2,07 ≤ 3 ;
    # autonomie 65,24 ≥ 50 ; délais 43,20 et 54,96 ≤ 60 ; taux positifs.
    d = diag(BALANCE_BILAN)
    assert (d.calcule, d.raison, d.points_attention, sans_evolution(d.regles_non_evaluees)) == (True, None, (), [])
    # Lot C2 : sans balance N−1, seules les deux règles d'évolution sont non évaluées, avec le motif.
    assert [(r.regle, MOTIF_SANS_N_1 in r.motif) for r in d.regles_non_evaluees] == \
        [(code, True) for code in REGLES_EVOLUTION]


def test_fr_negatif_avec_bfr_positif_declenche_et_cite_les_deux():
    d = diag(FR_NEGATIF)
    assert declenchees(d) == ["FR_NEGATIF_BFR_POSITIF", "TRESORERIE_NETTE_NEGATIVE"]
    p = point(d, "FR_NEGATIF_BFR_POSITIF")
    assert [(c.indicateur, c.valeur) for c in p.conditions] == [("fr", D("-4200")), ("bfr", D("5700"))]
    assert "(-4 200,00 €)" in p.constat and "(5 700,00 €)" in p.constat


def test_fr_negatif_avec_bfr_negatif_ne_declenche_pas():
    d = diag(FR_ET_BFR_NEGATIFS)
    assert "FR_NEGATIF_BFR_POSITIF" not in declenchees(d)
    assert "TRESORERIE_NETTE_NEGATIVE" not in declenchees(d)          # TN = +8 100
    assert declenchees(d) == ["DELAI_FOURNISSEURS_ELEVE"]             # 146,56 j


def test_tresorerie_nette_negative_regle_structurelle_forte():
    p = point(diag(FR_NEGATIF), "TRESORERIE_NETTE_NEGATIVE")
    assert (p.solidite, p.conditions[0].valeur) == ("forte", D("-9900"))
    assert p.constat.startswith("La trésorerie nette est négative (-9 900,00 €)")


def test_delai_clients_eleve_solidite_moyenne_sans_parler_de_legalite():
    p = point(diag(CLIENTS_LENTS), "DELAI_CLIENTS_ELEVE")
    assert p.solidite == "moyenne"
    assert p.constat == ("Le délai de paiement des clients est de 72,00 jours, au-delà de 60 jours : "
                         "délai moyen estimé, à vérifier sur les échéances réelles.")
    assert mots_interdits(p.constat + p.piste) == []


def test_delai_fournisseurs_eleve_meme_formulation():
    p = point(diag(FR_ET_BFR_NEGATIFS), "DELAI_FOURNISSEURS_ELEVE")
    assert p.solidite == "moyenne" and p.conditions[0].valeur == D("146.56")
    assert p.constat.endswith("délai moyen estimé, à vérifier sur les échéances réelles.")


def test_seuils_fragiles_marques_fragile():
    p = point(diag(PERSONNEL_EN_PLUS), "PERSONNEL_VA_ELEVEE")
    assert (p.solidite, p.conditions[0].valeur) == ("fragile", D("121.01"))
    q = point(diag(STOCKS_LENTS), "ROTATION_STOCKS_MARCHANDISES_LENTE")
    assert (q.solidite, q.conditions[0].valeur) == ("fragile", D("114.15"))


def test_marge_commerciale_negative():
    p = point(diag(MARGE_NEGATIVE), "MARGE_COMMERCIALE_NEGATIVE")
    assert p.conditions[0].valeur == D("-15.71")


def test_ratio_non_calculable_regle_non_evaluee_avec_motif():
    # CAF −15 500 : capacité de remboursement null → règle non évaluée, pas ignorée en silence.
    d = diag(PERSONNEL_EN_PLUS)
    assert [(r.regle, r.indicateurs) for r in sans_evolution(d.regles_non_evaluees)] == \
        [("CAPACITE_REMBOURSEMENT_ELEVEE", ("capacite_remboursement",))]                 # lot C2 : hors évolution
    assert "non calculable" in d.regles_non_evaluees[0].motif
    assert {"EBE_NEGATIF", "PERTE", "CAF_NEGATIVE"} <= set(declenchees(d))


# ==========================================================================
# Opérateur et égalité ; comparaison sur la valeur affichée
# ==========================================================================
# 164 + 13 500 : capacité = 43 500 ÷ 14 500 = 3,00 exactement.
# 164 + 13 558 : capacité = 43 558 ÷ 14 500 = 3,004 → affichée 3,00.


def test_egalite_avec_le_seuil_operateur_strict_ne_declenche_pas():
    assert "CAPACITE_REMBOURSEMENT_ELEVEE" not in declenchees(diag(emprunt(13500)))


def test_egalite_avec_le_seuil_operateur_large_declenche(tmp_path):
    regles = regles_modifiees(tmp_path, 'indicateur = "capacite_remboursement", operateur = ">"',
                              'indicateur = "capacite_remboursement", operateur = ">="').regles
    p = point(diag(emprunt(13500), regles=regles), "CAPACITE_REMBOURSEMENT_ELEVEE")
    assert (p.conditions[0].valeur, p.conditions[0].operateur) == (D("3.00"), ">=")
    assert p.constat == "Les dettes financières représentent 3,00 ans de CAF, au-delà de 3 ans."


def test_comparaison_sur_la_valeur_arrondie_affichee(tmp_path):
    # 3,004 > 3 en précision complète, mais la valeur affichée est 3,00 : « > 3 » ne se déclenche pas,
    # « >= 3 » se déclenche, et le constat cite 3,00 (cohérent avec le seuil).
    assert "CAPACITE_REMBOURSEMENT_ELEVEE" not in declenchees(diag(emprunt(13558)))
    regles = regles_modifiees(tmp_path, 'indicateur = "capacite_remboursement", operateur = ">"',
                              'indicateur = "capacite_remboursement", operateur = ">="').regles
    assert point(diag(emprunt(13558), regles=regles), "CAPACITE_REMBOURSEMENT_ELEVEE").conditions[0].valeur == D("3.00")


def test_au_dessus_du_seuil_declenche():
    # 164 + 20 000 : 50 000 ÷ 14 500 = 3,448… → 3,45 ans
    p = point(diag(emprunt(20000)), "CAPACITE_REMBOURSEMENT_ELEVEE")
    assert p.constat == "Les dettes financières représentent 3,45 ans de CAF, au-delà de 3 ans."


@pytest.mark.parametrize("valeur, unite, attendu", [
    (D("33800"), "€", "33 800,00 €"), (D("-4200"), "€", "-4 200,00 €"), (D("1234567.5"), "€", "1 234 567,50 €"),
    (D("65.24"), "%", "65,24 %"), (D("2.07"), "années", "2,07 ans"), (D("0"), "jours", "0,00 jours"),
])
def test_format_des_nombres(valeur, unite, attendu):
    assert nombre_en_texte(valeur, unite) == attendu


# ==========================================================================
# Tout à null
# ==========================================================================


def test_anomalie_bloquante_tout_a_null():
    bloquante = creer_anomalie("COMPTE_NON_CLASSE", "Rattachez le compte 6458.", compte="6458")
    d = diag(FR_NEGATIF, anomalies=(bloquante,))
    assert (d.calcule, d.raison, d.points_attention, d.regles_non_evaluees) == (False, "anomalie_bloquante", None, None)
    assert d.vers_dict() is None


def test_compte_de_bilan_non_classe_tout_a_null():
    lignes = remplacer(BALANCE_BILAN, "5121", ("5121", "Banque A", "28250", "0")) + [
        ("471", "Compte d'attente", "50", "0")]
    d = diag(lignes)
    assert (d.calcule, d.raison, d.vers_dict()) == (False, "anomalie_bloquante", None)


def test_balance_partielle_tout_a_null():
    d = diag(BALANCE_BILAN, lignes_exclues=1)
    assert (d.calcule, d.raison, d.vers_dict()) == (False, "bilan_non_calcule", None)


# ==========================================================================
# Sortie et déterminisme
# ==========================================================================


def test_forme_de_la_sortie():
    sortie = diag(FR_NEGATIF).vers_dict()
    assert list(sortie) == ["perimetre", "reference_sectorielle", "avertissement", "version_diagnostic",
                            "sha256_regles", "points_attention", "regles_non_evaluees"]
    assert (sortie["perimetre"], sortie["reference_sectorielle"]) == ("un_ou_deux_exercices", None)   # lot C2
    assert sortie["points_attention"][0]["conditions"] == [                 # lot C2 : champ « mesure » ajouté
        {"indicateur": "fr", "mesure": "valeur", "valeur": "-4200.00", "operateur": "<", "seuil": "0.00", "unite": "€"},
        {"indicateur": "bfr", "mesure": "valeur", "valeur": "5700.00", "operateur": ">", "seuil": "0.00", "unite": "€"},
    ]


@pytest.mark.parametrize("nom", sorted(SCENARIOS))
def test_deux_executions_memes_octets(nom):
    premiere = vers_json(diag(SCENARIOS[nom], regles=charger_regles().regles).vers_dict()).encode("utf-8")
    seconde = vers_json(diag(SCENARIOS[nom], regles=charger_regles().regles).vers_dict()).encode("utf-8")
    assert premiere == seconde
