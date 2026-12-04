"""Étape 3, lot E : JSON 1.2 (bilan fonctionnel, ratios, diagnostic), option --diagnostic,
exemple complet docs/exemple_sortie.json."""

import hashlib
import json
from pathlib import Path

import pytest

from controle_financier.sortie import analyser, main, vers_json
from test_bilan_classement import BALANCE_BILAN, BILAN_MINIMAL
from test_configuration import MINIMAL
from test_correction import ecrire
from test_ratios import remplacer
from test_sig import PETITE_BALANCE

RACINE = Path(__file__).parent.parent
CONFIG = RACINE / "config" / "plan_sig.toml"
REGLES = RACINE / "config" / "diagnostic.toml"
EXEMPLE_BALANCE = RACINE / "docs" / "exemple_balance.csv"
EXEMPLE_SORTIE = RACINE / "docs" / "exemple_sortie.json"
DATE_EXEMPLE = "2026-01-15T09:00:00+01:00"
DATE = "2026-03-01T10:00:00+01:00"


def sortie(tmp_path, lignes, config=CONFIG, regles=REGLES):
    return analyser(ecrire(tmp_path / "b.csv", lignes), config, DATE, regles)


def fichier(tmp_path, nom, texte):
    chemin = tmp_path / nom
    chemin.write_text(texte, encoding="utf-8")
    return chemin


# ==========================================================================
# Exemple complet (docs/)
# ==========================================================================


def test_exemple_balance_est_la_balance_de_l_exemple_du_plan():
    attendu = "numero_compte;libelle;debit;credit\n" + "".join(f"{c};{l};{d};{k}\n" for c, l, d, k in BALANCE_BILAN)
    assert EXEMPLE_BALANCE.read_text(encoding="utf-8") == attendu


def test_exemple_sortie_identique_a_la_commande(tmp_path):
    # python -m controle_financier docs/exemple_balance.csv --date 2026-01-15T09:00:00+01:00 -o docs/exemple_sortie.json
    cible = tmp_path / "sortie.json"
    assert main([str(EXEMPLE_BALANCE), "--date", DATE_EXEMPLE, "-o", str(cible)]) == 0
    assert cible.read_bytes() == EXEMPLE_SORTIE.read_bytes()


def test_exemple_sortie_valeurs_calculees_a_la_main():
    r = json.loads(EXEMPLE_SORTIE.read_text(encoding="utf-8"))
    assert (r["statut_global"], r["anomalies"]) == ("ok", [])
    b = r["bilan_fonctionnel"]
    assert (b["resultat_exercice"], b["fr"], b["bfre"], b["bfrhe"], b["bfr"]) == \
        ("12300.00", "33800.00", "12900.00", "-7200.00", "5700.00")
    assert b["tresorerie_nette"] == {"par_fr_moins_bfr": "28100.00", "par_tresorerie_active_moins_passive": "28100.00"}
    assert [r["ratios"][c]["valeur"] for c in r["ratios"]] == [
        "41.43", "14.16", "70.59", "29.75", "9.84", "11.60", "65.24", "2.07", "43.20", "54.96", "87.80", "93.10"]
    # Lot C2 : sans balance N−1, seules les deux règles d'évolution sont non évaluées.
    assert (r["diagnostic"]["points_attention"], [x["regle"] for x in r["diagnostic"]["regles_non_evaluees"]]) == \
        ([], ["BAISSE_TAUX_MARGE_COMMERCIALE", "BAISSE_RESULTAT_NET"])
    tn = r["controles_croises"][2]
    assert (tn["code"], tn["statut"], tn["attendu"], tn["obtenu"], tn["ecart"]) == \
        ("tresorerie_nette", "conforme", "28100.00", "28100.00", "0.00")


# ==========================================================================
# Structure du JSON 1.2
# ==========================================================================


def test_bilan_detail_par_poste_et_par_compte(tmp_path):
    b = sortie(tmp_path, BALANCE_BILAN)["bilan_fonctionnel"]
    assert list(b) == ["resultat_exercice", "masses", "fr", "bfre", "bfrhe", "bfr", "tresorerie_nette"]
    rs = b["masses"]["ressources_stables"]
    assert (rs["cote"], rs["montant"], rs["resultat_exercice"]) == ("passif", "104800.00", "12300.00")
    tp = b["masses"]["tresorerie_passive"]["postes"][0]
    assert tp["code"] == "concours_bancaires" and tp["montant"] == "3500.00"
    assert [(c["numero_compte"], c["solde"], c["montant"], c["solde_inverse"]) for c in tp["comptes"]] == [
        ("5122", "-1500.00", "1500.00", True), ("519", "-2000.00", "2000.00", False)]
    tous = [c["numero_compte"] for m in b["masses"].values() for p in m["postes"] for c in p["comptes"]]
    assert len(tous) == len(set(tous)) == 31


def test_ratio_detail(tmp_path):
    x = sortie(tmp_path, BALANCE_BILAN)["ratios"]["delai_fournisseurs"]
    assert x == {
        "libelle": "Délai de paiement des fournisseurs", "unite": "jours",
        "formule": "fournisseurs créditeurs ÷ (achats HT × (1 + 0.20)) × 360",
        "numerateur": "12000.00", "denominateur": "78600.00", "multiplicateur": "360.00", "valeur": "54.96",
    }


def test_diagnostic_dans_la_sortie_avec_un_point_d_attention(tmp_path):
    # FR négatif, BFR positif (variante du lot D) : 2154 + 38 000 financé par 519 + 38 000.
    lignes = remplacer(remplacer(BALANCE_BILAN, "2154", ("2154", "Matériel industriel", "88000", "0")),
                       "519", ("519", "Concours bancaires courants", "0", "40000"))
    d = sortie(tmp_path, lignes)["diagnostic"]
    assert [p["regle"] for p in d["points_attention"]] == ["FR_NEGATIF_BFR_POSITIF", "TRESORERIE_NETTE_NEGATIVE"]
    assert d["sha256_regles"] == hashlib.sha256(REGLES.read_bytes()).hexdigest()


def test_ratio_non_calculable_dans_les_anomalies_et_regle_non_evaluee(tmp_path):
    # Personnel + 30 000, banque −1 700 : CAF −15 500 → capacité null (lot C).
    lignes = remplacer(remplacer(BALANCE_BILAN, "641", ("641", "Rémunérations du personnel", "60000", "0")),
                       "5121", ("5121", "Banque A", "0", "1700"))
    r = sortie(tmp_path, lignes)
    assert r["statut_global"] == "ok"
    a = [x for x in r["anomalies"] if x["code"] == "RATIO_NON_CALCULABLE"]
    assert [(x["identifiant"], x["gravite"], x["action_suggeree"]["type"]) for x in a] == [
        ("RATIO_NON_CALCULABLE:-:capacite_remboursement", "information", "AUCUNE")]
    assert r["ratios"]["capacite_remboursement"]["valeur"] is None
    assert [x["regle"] for x in r["diagnostic"]["regles_non_evaluees"]] == [          # lot C2 : + 2 règles d'évolution
        "CAPACITE_REMBOURSEMENT_ELEVEE", "BAISSE_TAUX_MARGE_COMMERCIALE", "BAISSE_RESULTAT_NET"]


def test_configuration_sans_bilan_signalee_et_tout_a_null(tmp_path):
    config = fichier(tmp_path, "config.toml", MINIMAL)
    r = sortie(tmp_path, [("707", "Ventes", "0", "100"), ("607", "Achats", "100", "0")], config=config)
    assert r["statut_global"] == "ok"
    assert [a["code"] for a in r["anomalies"]] == ["BILAN_NON_CONFIGURE", "RATIOS_NON_CONFIGURES"]
    assert (r["bilan_fonctionnel"], r["ratios"], r["diagnostic"]) == (None, None, None)
    assert r["controles_croises"][2]["statut"] == "non_execute"


def test_configuration_sans_ratios_bilan_present(tmp_path):
    config = fichier(tmp_path, "config.toml", MINIMAL + BILAN_MINIMAL)
    r = sortie(tmp_path, [("707", "Ventes", "0", "100"), ("512", "Banque", "100", "0")], config=config)
    assert [a["code"] for a in r["anomalies"]] == ["RATIOS_NON_CONFIGURES"]
    # Résultat (marge) 100 ajouté aux ressources stables : FR = 100 − 0 = 100 = banque 100.
    assert r["bilan_fonctionnel"]["fr"] == "100.00" and (r["ratios"], r["diagnostic"]) == (None, None)
    assert r["controles_croises"][2]["statut"] == "conforme"


# ==========================================================================
# Tout à null dès qu'une anomalie est bloquante
# ==========================================================================


def tout_nul(r):
    return all(r[k] is None for k in ("sig", "caf", "bilan_fonctionnel", "ratios", "diagnostic"))


def test_compte_de_bilan_non_classe_tout_a_null(tmp_path):
    lignes = remplacer(BALANCE_BILAN, "5121", ("5121", "Banque A", "28250", "0")) + [
        ("471", "Compte d'attente", "50", "0")]
    r = sortie(tmp_path, lignes)
    assert r["statut_global"] == "bloquant" and tout_nul(r)
    assert [c["statut"] for c in r["controles_croises"]] == ["non_concluant"] * 3
    assert r["controles_croises"][2]["attendu"] is None


def test_ecart_de_tresorerie_nette_bloquant_tout_a_null(tmp_path):
    # Configuration modifiée : [bilan] resultat = "resultat_exploitation" (13 900 au lieu de 12 300).
    # obtenu = FR − BFR = (33 800 + 1 600) − 5 700 = 29 700 ; attendu 28 100 ; écart = +1 600.
    texte = CONFIG.read_text(encoding="utf-8").replace('resultat = "resultat_net"', 'resultat = "resultat_exploitation"')
    r = sortie(tmp_path, BALANCE_BILAN, config=fichier(tmp_path, "config.toml", texte))
    tn = r["controles_croises"][2]
    assert (tn["statut"], tn["attendu"], tn["obtenu"], tn["ecart"]) == ("non_conforme", "28100.00", "29700.00", "1600.00")
    assert [a["identifiant"] for a in r["anomalies"] if a["gravite"] == "bloquante"] == \
        ["ECART_CONTROLE_CROISE:-:tresorerie_nette"]
    assert r["statut_global"] == "bloquant" and tout_nul(r)


def test_fichier_de_regles_invalide_bloquant(tmp_path):
    regles = fichier(tmp_path, "regles.toml", REGLES.read_text(encoding="utf-8").replace('seuil = "60"', 'seuil = "x"'))
    r = sortie(tmp_path, BALANCE_BILAN, regles=regles)
    assert r["statut_global"] == "bloquant" and tout_nul(r)
    assert {a["code"] for a in r["anomalies"]} == {"CONFIG_INVALIDE"}
    assert r["meta"]["version_diagnostic"] is None


# ==========================================================================
# Option --diagnostic
# ==========================================================================


def test_option_diagnostic_autre_fichier_de_regles(tmp_path, capsys):
    # Autonomie 65,24 % : avec un seuil à 70 %, la règle se déclenche.
    texte = REGLES.read_text(encoding="utf-8").replace(
        'indicateur = "autonomie_financiere", operateur = "<", seuil = "50"',
        'indicateur = "autonomie_financiere", operateur = "<", seuil = "70"')
    regles = fichier(tmp_path, "regles.toml", texte)
    balance = ecrire(tmp_path / "b.csv", BALANCE_BILAN)
    assert main([str(balance), "--date", DATE, "--diagnostic", str(regles)]) == 0
    r = json.loads(capsys.readouterr().out)
    assert [p["regle"] for p in r["diagnostic"]["points_attention"]] == ["AUTONOMIE_FINANCIERE_FAIBLE"]
    assert r["meta"]["sha256_diagnostic"] == hashlib.sha256(regles.read_bytes()).hexdigest()


def test_option_diagnostic_fichier_absent(tmp_path, capsys):
    balance = ecrire(tmp_path / "b.csv", BALANCE_BILAN)
    assert main([str(balance), "--date", DATE, "--diagnostic", str(tmp_path / "absent.toml")]) == 2
    r = json.loads(capsys.readouterr().out)
    assert [a["code"] for a in r["anomalies"]] == ["CONFIG_INVALIDE"]
    assert r["meta"]["sha256_diagnostic"] is None and tout_nul(r)


# ==========================================================================
# Déterminisme
# ==========================================================================


@pytest.mark.parametrize("lignes", [BALANCE_BILAN, PETITE_BALANCE], ids=["exemple_bilan", "petite_balance"])
def test_deux_executions_memes_octets(tmp_path, lignes):
    chemin = ecrire(tmp_path / "b.csv", lignes)
    assert vers_json(analyser(chemin, CONFIG, DATE)).encode() == vers_json(analyser(chemin, CONFIG, DATE)).encode()
