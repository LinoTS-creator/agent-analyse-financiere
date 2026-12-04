"""Lot C2 : règles d'évolution du diagnostic (mesures « variation » et « variation_pct »).

Règles validées (config/diagnostic.toml) :
  BAISSE_TAUX_MARGE_COMMERCIALE  variation du taux de marge commerciale < −2 points (fragile) ;
  BAISSE_RESULTAT_NET            variation du résultat net < −50 % (moyenne), évaluée seulement si
                                 le résultat N−1 est strictement positif.
La comparaison porte sur la valeur ARRONDIE à 2 décimales, comme pour les autres règles.

Les comparaisons N / N−1 sont construites à la main avec comparaison.ligne() : les montants
sont choisis pour tomber sur les seuils, et chaque attendu est calculé en commentaire.
Le bilan et les ratios N sont ceux de BALANCE_BILAN (aucune règle sur un exercice déclenchée).
"""

from decimal import Decimal

import pytest

from controle_financier.comparaison import ResultatComparaison, ligne
from controle_financier.diagnostic import charger_regles, evaluer_diagnostic, mots_interdits
from controle_financier.sortie import vers_json
from test_diagnostic import REGLES, diag
from test_bilan_classement import BALANCE_BILAN, CONFIG
from test_sig import construire
from controle_financier.bilan import calculer_bilan_fonctionnel
from controle_financier.caf import calculer_caf
from controle_financier.ratios import calculer_ratios
from controle_financier.sig import calculer_sig

D = Decimal
EVOLUTION = ("BAISSE_TAUX_MARGE_COMMERCIALE", "BAISSE_RESULTAT_NET")


def evaluer(*lignes, calculee=True, raison=None):
    balance = construire(BALANCE_BILAN)
    sig, caf = calculer_sig(balance, CONFIG), calculer_caf(balance, CONFIG)
    bilan = calculer_bilan_fonctionnel(balance, CONFIG, sig)
    ratios = calculer_ratios(balance, CONFIG, sig, caf, bilan)
    return evaluer_diagnostic(REGLES, bilan, ratios, (), ResultatComparaison(calculee, raison, tuple(lignes)))


def tmc(n, n_1):
    return ligne("ratio", "taux_marge_commerciale", "Taux de marge commerciale", "%", D(n), D(n_1))


def rn(n, n_1):
    return ligne("sig", "resultat_net", "Résultat net", "€", D(n), D(n_1))


def declenchees(d):
    return [p.regle for p in d.points_attention if p.regle in EVOLUTION]


def non_evaluees(d):
    return {r.regle: r.motif for r in d.regles_non_evaluees if r.regle in EVOLUTION}


# ==========================================================================
# Déclenchement et seuils
# ==========================================================================


def test_les_deux_regles_declenchees_avec_les_valeurs_du_sujet():
    # Taux de marge commerciale : 54,663 2… − 58,959 5… = −4,296 3 → −4,30 points < −2
    # Résultat net : (12 000 − 33 000) ÷ 33 000 × 100 = −63,636… → −63,64 % < −50
    d = evaluer(tmc("54.66321243523316", "58.95953757225434"), rn("12000", "33000"))
    assert declenchees(d) == list(EVOLUTION)
    p = {x.regle: x for x in d.points_attention}
    c = p["BAISSE_TAUX_MARGE_COMMERCIALE"].conditions[0]
    assert (c.mesure, c.valeur, c.seuil, c.unite) == ("variation", D("-4.30"), D("-2"), "points")
    assert p["BAISSE_TAUX_MARGE_COMMERCIALE"].constat == (
        "Le taux de marge commerciale passe de 58,96 % à 54,66 %, soit une variation de -4,30 points, "
        "au-delà du repère de -2 points.")
    c = p["BAISSE_RESULTAT_NET"].conditions[0]
    assert (c.mesure, c.valeur, c.seuil, c.unite) == ("variation_pct", D("-63.64"), D("-50"), "%")
    assert p["BAISSE_RESULTAT_NET"].constat == (
        "Le résultat net passe de 33 000,00 € à 12 000,00 €, soit une variation de -63,64 %, "
        "au-delà du repère de -50 %.")
    assert mots_interdits(vers_json(d.vers_dict())) == []


def test_marge_egalite_au_seuil_non_declenchee():
    # 48 − 50 = −2,00 points : « < −2 » est faux → pas de point d'attention.
    assert declenchees(evaluer(tmc("48", "50"), rn("100", "100"))) == []
    # 47,99 − 50 = −2,01 points < −2 → déclenchée.
    assert declenchees(evaluer(tmc("47.99", "50"), rn("100", "100"))) == ["BAISSE_TAUX_MARGE_COMMERCIALE"]


def test_marge_en_hausse_non_declenchee():
    assert declenchees(evaluer(tmc("60", "50"), rn("100", "100"))) == []


def test_resultat_egalite_au_seuil_et_arrondi():
    # (16 500 − 33 000) ÷ 33 000 × 100 = −50,00 % : « < −50 » est faux.
    assert declenchees(evaluer(tmc("50", "50"), rn("16500", "33000"))) == []
    # (16 499 − 33 000) ÷ 33 000 × 100 = −50,003… → arrondi −50,00 : non déclenchée (valeur affichée).
    assert declenchees(evaluer(tmc("50", "50"), rn("16499", "33000"))) == []
    # (16 490 − 33 000) ÷ 33 000 × 100 = −50,030… → −50,03 < −50 : déclenchée.
    assert declenchees(evaluer(tmc("50", "50"), rn("16490", "33000"))) == ["BAISSE_RESULTAT_NET"]


# ==========================================================================
# Non évaluées, avec le motif
# ==========================================================================


@pytest.mark.parametrize("n_1, texte", [("0", "0,00 €"), ("-7700", "-7 700,00 €")])
def test_resultat_n_1_negatif_ou_nul_non_evaluee(n_1, texte):
    d = evaluer(tmc("50", "50"), rn("-20000", n_1))
    assert non_evaluees(d) == {"BAISSE_RESULTAT_NET": (
        "Non évaluée (resultat_net) : variation en % non interprétable : valeur N−1 négative ou nulle "
        f"({texte}).")}
    assert "BAISSE_RESULTAT_NET" not in declenchees(d)


def test_sans_balance_n_1_non_evaluees():
    d = diag(BALANCE_BILAN)                                   # comparaison = None
    assert non_evaluees(d) == {
        "BAISSE_TAUX_MARGE_COMMERCIALE": "Non évaluée (taux_marge_commerciale) : aucune balance de l'exercice "
                                         "précédent (N−1) fournie.",
        "BAISSE_RESULTAT_NET": "Non évaluée (resultat_net) : aucune balance de l'exercice précédent (N−1) fournie.",
    }


def test_comparaison_non_calculee_non_evaluees():
    d = evaluer(calculee=False, raison="exercice_precedent_bloquant")
    assert set(non_evaluees(d).values()) == {
        "Non évaluée (taux_marge_commerciale) : comparaison N / N−1 non calculée (exercice_precedent_bloquant).",
        "Non évaluée (resultat_net) : comparaison N / N−1 non calculée (exercice_precedent_bloquant).",
    }


def test_valeur_absente_non_evaluee():
    # Taux de marge non calculable en N−1 (ventes de marchandises nulles) : ligne sans variation.
    absente = ligne("ratio", "taux_marge_commerciale", "Taux de marge commerciale", "%", D("50"), None)
    d = evaluer(absente, rn("100", "100"))
    assert non_evaluees(d) == {"BAISSE_TAUX_MARGE_COMMERCIALE":
                               "Non évaluée (taux_marge_commerciale) : valeur N ou N−1 absente."}


def test_regles_sur_un_exercice_inchangees_avec_une_comparaison():
    # La comparaison ne change rien aux 12 autres règles (BALANCE_BILAN : aucun point d'attention).
    d = evaluer(tmc("50", "50"), rn("100", "100"))
    assert d.points_attention == ()
    assert d.regles_non_evaluees == ()


# ==========================================================================
# Chargeur
# ==========================================================================


EN_TETE = '''version_diagnostic = "essai"
perimetre = "un_ou_deux_exercices"
avertissement = "Essai."
'''


def regle(conditions, constat="Constat.", piste="Piste."):
    return EN_TETE + f'''
[[regles]]
code = "ESSAI"
libelle = "Essai"
solidite = "fragile"
justification = "Essai."
conditions = [{conditions}]
constat = "{constat}"
piste = "{piste}"
'''


def charger(tmp_path, texte):
    chemin = tmp_path / "regles.toml"
    chemin.write_text(texte, encoding="utf-8")
    return charger_regles(chemin)


def messages(r):
    return [a.message for a in r.anomalies]


def test_mesure_inconnue_refusee(tmp_path):
    r = charger(tmp_path, regle('{ indicateur = "taux_ebe", mesure = "tendance", operateur = "<", seuil = "0" }'))
    assert r.regles is None
    assert any("mesure « tendance » inconnue" in m for m in messages(r))


def test_sig_avec_la_mesure_valeur_refuse(tmp_path):
    # Les SIG, la CAF et le CA ne sont des indicateurs qu'avec une mesure d'évolution.
    r = charger(tmp_path, regle('{ indicateur = "resultat_net", operateur = "<", seuil = "0" }'))
    assert any("indicateur « resultat_net » inconnu pour la mesure « valeur »" in m for m in messages(r))


def test_meme_indicateur_deux_mesures_accepte(tmp_path):
    r = charger(tmp_path, regle(
        '{ indicateur = "taux_ebe", operateur = "<", seuil = "5" }, '
        '{ indicateur = "taux_ebe", mesure = "variation", operateur = "<", seuil = "-1" }',
        constat="{taux_ebe} ; {variation_taux_ebe} ; {n_1_taux_ebe} ; {seuil_variation_taux_ebe}"))
    assert r.anomalies == ()
    assert [c.nom for c in r.regles.regles[0].conditions] == ["taux_ebe", "variation_taux_ebe"]


def test_meme_indicateur_meme_mesure_refuse(tmp_path):
    r = charger(tmp_path, regle(
        '{ indicateur = "taux_ebe", mesure = "variation", operateur = "<", seuil = "5" }, '
        '{ indicateur = "taux_ebe", mesure = "variation", operateur = "<", seuil = "-1" }'))
    assert any("figure dans deux conditions avec la même mesure" in m for m in messages(r))


def test_valeurs_n_et_n_1_citees_seulement_pour_une_evolution(tmp_path):
    r = charger(tmp_path, regle('{ indicateur = "taux_ebe", operateur = "<", seuil = "5" }',
                                constat="{n_1_taux_ebe}"))
    assert any("cite {n_1_taux_ebe}" in m for m in messages(r))


def test_fichier_reel_textes_sans_terme_interdit():
    texte = "".join(f"{r.libelle}{r.justification}{r.constat}{r.piste}" for r in charger_regles().regles.regles
                    if r.code in EVOLUTION)
    assert mots_interdits(texte) == []
