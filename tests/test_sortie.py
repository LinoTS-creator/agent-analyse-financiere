"""Tests de l'assemblage du JSON de sortie (sortie.py) et de la commande en ligne.

Les balances sont écrites en CSV (format français, virgule décimale) à partir
de la petite balance de test_sig.py, dont tous les montants sont calculés à la
main (RN 12 300, CAF 14 500).
"""

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from controle_financier import sortie
from controle_financier.sortie import CODES_SORTIE, analyser, main, vers_json
from test_sig import PETITE_BALANCE, remplacer

RACINE = Path(__file__).parent.parent
CONFIG = RACINE / "config" / "plan_sig.toml"
DATE = "2026-11-25T10:00:00+01:00"


def ecrire_csv(tmp_path, lignes, nom="balance.csv"):
    """Écrit une balance CSV au format français (point-virgule, virgule décimale)."""
    texte = "numero_compte;libelle;debit;credit\n" + "".join(
        f"{c};{lib};{d.replace('.', ',')};{k.replace('.', ',')}\n" for c, lib, d, k in lignes
    )
    chemin = tmp_path / nom
    chemin.write_text(texte, encoding="utf-8")
    return chemin


def resultat(tmp_path, lignes):
    return analyser(ecrire_csv(tmp_path, lignes), CONFIG, DATE)


def codes(r):
    return [a["code"] for a in r["anomalies"]]


# ==========================================================================
# PREMIER TEST (écrit avant le code) : anomalie bloquante → sig et caf à null
# ==========================================================================


def test_anomalie_bloquante_sig_et_caf_valent_null(tmp_path):
    # Un 600 non classé débiteur de 320 (COMPTE_NON_CLASSE, bloquant).
    # Contrepartie : 512 = 22 300 − 320 = 21 980, pour que la balance reste équilibrée
    # et que la SEULE anomalie bloquante soit le compte non classé.
    # (Données corrigées : l'ancienne version, 512 = 22 620, déséquilibrait la balance de 640.)
    lignes = remplacer(PETITE_BALANCE, "512", debit="21980") + [("600", "Compte inconnu", "320", "0")]
    r = resultat(tmp_path, lignes)
    assert r["equilibre"]["equilibree"] is True
    assert codes(r) == ["COMPTE_NON_CLASSE"]
    assert r["statut_global"] == "bloquant"
    assert r["sig"] is None
    assert r["caf"] is None


# ==========================================================================
# Les 5 cas demandés
# ==========================================================================


def test_cas_1_petite_balance_statut_ok(tmp_path):
    r = resultat(tmp_path, PETITE_BALANCE)
    assert r["statut_global"] == "ok"
    assert r["anomalies"] == []
    assert r["sig"]["resultat_net"]["montant"] == "12300.00"
    assert r["sig"]["excedent_brut_exploitation"]["montant"] == "17700.00"
    assert r["caf"]["soustractive"]["montant"] == "14500.00"
    assert r["caf"]["additive"]["montant"] == "14500.00"
    # JSON 1.2 (validé) : 3 contrôles croisés. Trésorerie nette : FR 22 300 − BFR 0 = 512 22 300.
    assert [c["statut"] for c in r["controles_croises"]] == ["conforme", "conforme", "conforme"]
    assert r["equilibre"]["total_debit"] == r["equilibre"]["total_credit"] == "148500.00"
    assert r["cloture"] == {"execute": True, "etat": "normale"}


def test_cas_2_balance_avec_avertissements(tmp_path):
    # 120 créditeur de 1 000 (résultat N−1 non affecté), contrepartie 512 +1 000.
    lignes = remplacer(PETITE_BALANCE, "512", debit="23300") + [("120", "Résultat N-1", "0", "1000")]
    r = resultat(tmp_path, lignes)
    assert r["statut_global"] == "avertissements"
    assert codes(r) == ["SOLDE_COMPTE_12"]
    assert r["cloture"]["etat"] == "solde_compte_12"
    assert r["sig"]["resultat_net"]["montant"] == "12300.00"   # calculés : pas de bloquante
    assert r["caf"] is not None


def test_cas_3_balance_desequilibree(tmp_path):
    # 512 à 22 300,02 : débits 148 500,02 ; crédits 148 500,00 ; écart −0,02
    r = resultat(tmp_path, remplacer(PETITE_BALANCE, "512", debit="22300.02"))
    assert r["statut_global"] == "bloquant"
    assert codes(r) == ["BALANCE_DESEQUILIBREE"]
    assert (r["equilibre"]["equilibree"], r["equilibre"]["ecart"]) == (False, "-0.02")
    assert r["sig"] is None and r["caf"] is None
    assert [c["statut"] for c in r["controles_croises"]] == ["non_concluant"] * 3      # JSON 1.2 : 3 contrôles


def test_cas_3_bis_ecart_d_un_centime_reste_ok(tmp_path):
    r = resultat(tmp_path, remplacer(PETITE_BALANCE, "512", debit="22300.01"))
    assert (r["statut_global"], r["equilibre"]["equilibree"], r["equilibre"]["ecart"]) == ("ok", True, "-0.01")


def test_cas_4_balance_partielle(tmp_path):
    lignes = PETITE_BALANCE + [("6251", "Voyages", "abc", "0")]   # montant illisible → ligne exclue
    r = resultat(tmp_path, lignes)
    assert r["statut_global"] == "bloquant"
    assert codes(r) == ["MONTANT_ILLISIBLE"]
    assert (r["equilibre"]["partiel"], r["equilibre"]["lignes_exclues"]) == (True, 1)
    assert r["sig"] is None and r["caf"] is None
    assert [c["statut"] for c in r["controles_croises"]] == ["non_execute"] * 3        # JSON 1.2 : 3 contrôles


def test_cas_5_fichier_illisible(tmp_path):
    r = analyser(tmp_path / "absent.csv", CONFIG, DATE)
    assert r["statut_global"] == "bloquant"
    assert codes(r) == ["FICHIER_ILLISIBLE"]
    assert (r["meta"]["sha256"], r["meta"]["encodage"]) == (None, None)
    assert r["equilibre"] is None and r["cloture"] is None
    assert r["sig"] is None and r["caf"] is None
    assert [c["statut"] for c in r["controles_croises"]] == ["non_execute"] * 3        # JSON 1.2 : 3 contrôles


# ==========================================================================
# Structure et meta
# ==========================================================================


def test_structure_des_cles_dans_l_ordre(tmp_path):
    r = resultat(tmp_path, PETITE_BALANCE)
    assert list(r) == [                                     # JSON 1.2 (validé) : bilan, ratios, diagnostic
        "meta", "statut_global", "equilibre", "cloture", "sig", "caf",
        "bilan_fonctionnel", "ratios", "diagnostic", "controles_croises",
        "comparaison",                                      # JSON 1.3 (lot C1) : null sans balance N−1
        "tableau_financement",                              # JSON 1.4 (lot F1) : null sans N−1 ni informations
        "anomalies",
        "exercice_precedent",                               # JSON 1.3 (lot C1) : null sans balance N−1
    ]


def test_meta_complete(tmp_path):
    chemin = ecrire_csv(tmp_path, PETITE_BALANCE)
    r = analyser(chemin, CONFIG, DATE)
    from controle_financier import __version__

    from controle_financier.configuration import charger_configuration

    version_config = charger_configuration(CONFIG).configuration.version  # lue, pas recopiée

    assert r["meta"] == {
        "version_format": "1.4",                                                 # JSON 1.4 (lot F1)
        "version_outil": __version__,
        "referentiel": "PCG_historique",
        "version_configuration": version_config,
        "sha256_configuration": hashlib.sha256(CONFIG.read_bytes()).hexdigest(),  # ajouté (correction 3)
        "version_diagnostic": "0.2-indicatif",                                   # lot C2 : règles d'évolution
        "sha256_diagnostic": hashlib.sha256((RACINE / "config" / "diagnostic.toml").read_bytes()).hexdigest(),
        "fichier": "balance.csv",
        "sha256": hashlib.sha256(chemin.read_bytes()).hexdigest(),
        "encodage": "utf-8",
        "date_execution": DATE,
        "balance_precedente": None,                                              # JSON 1.3 (lot C1)
        "informations_complementaires": None,                                    # JSON 1.4 (lot F1)
    }


def test_meta_encodage_windows_1252(tmp_path):
    chemin = tmp_path / "b.csv"
    contenu = "numero_compte;libelle;debit;credit\n" + "".join(
        f"{c};{lib};{d};{k}\n" for c, lib, d, k in PETITE_BALANCE
    )
    chemin.write_bytes(contenu.encode("cp1252"))
    r = analyser(chemin, CONFIG, DATE)
    assert r["meta"]["encodage"] == "windows-1252"
    assert codes(r) == ["ENCODAGE_WINDOWS_1252"]


def test_sig_avec_contributions_par_compte(tmp_path):
    mc = resultat(tmp_path, PETITE_BALANCE)["sig"]["marge_commerciale"]
    assert mc["type"] == "sig_pcg"
    assert mc["composantes"] == [
        {"element": "ventes_marchandises", "signe": "+", "montant": "70000.00"},
        {"element": "cout_achat_marchandises_vendues", "signe": "-", "montant": "41000.00"},
    ]
    # 707 : +70 000 ; 607 : −40 000 ; 6037 : −2 000 ; 6097 : +1 000 (calcul de test_sig.py)
    assert [(c["numero_compte"], c["contribution"]) for c in mc["comptes"]] == [
        ("707", "70000.00"), ("607", "-40000.00"), ("6037", "-2000.00"), ("6097", "1000.00"),
    ]
    assert mc["comptes"][0] == {
        "numero_compte": "707", "libelle": "Ventes de marchandises",
        "solde": "-70000.00", "contribution": "70000.00", "ligne": 21,
    }


def test_tous_les_montants_sont_du_texte_a_deux_decimales(tmp_path):
    r = resultat(tmp_path, PETITE_BALANCE)

    def montants(objet):
        if isinstance(objet, dict):
            for cle, valeur in objet.items():
                if cle in ("montant", "solde", "contribution", "attendu", "obtenu", "ecart",
                           "total_debit", "total_credit") and valeur is not None:
                    yield valeur
                yield from montants(valeur)
        elif isinstance(objet, list):
            for v in objet:
                yield from montants(v)

    valeurs = list(montants(r))
    assert valeurs and all(isinstance(v, str) and v.split(".")[1].__len__() == 2 for v in valeurs)


# ==========================================================================
# Tri des anomalies : gravité, puis ligne, puis code
# ==========================================================================


def test_anomalies_triees_par_gravite_puis_ligne_puis_code(tmp_path):
    lignes = PETITE_BALANCE + [
        ("6251", "Voyages", "0", "0"),                 # ligne 31 : LIGNE_A_ZERO (information)
        ("6411", "Salaires", "0", "10"),               # ligne 32 : SOLDE_ANORMAL (avertissement)
        ("600", "Compte inconnu", "10", "0"),          # ligne 33 : COMPTE_NON_CLASSE (bloquant)
        ("6252", "Missions", "-5", "5"),               # ligne 34 : MONTANT_NEGATIF + SOLDE_ANORMAL
    ]
    r = resultat(tmp_path, lignes)
    assert [(a["gravite"], a["ligne"], a["code"]) for a in r["anomalies"]] == [
        ("bloquante", None, "BALANCE_DESEQUILIBREE"),
        ("bloquante", 33, "COMPTE_NON_CLASSE"),
        ("avertissement", 32, "SOLDE_ANORMAL"),
        ("avertissement", 34, "MONTANT_NEGATIF"),
        ("avertissement", 34, "SOLDE_ANORMAL"),
        ("information", 31, "LIGNE_A_ZERO"),
    ]


# ==========================================================================
# Déterminisme octet pour octet
# ==========================================================================


def test_json_identique_octet_pour_octet(tmp_path):
    chemin = ecrire_csv(tmp_path, PETITE_BALANCE)
    premier = vers_json(analyser(chemin, CONFIG, DATE)).encode("utf-8")
    second = vers_json(analyser(chemin, CONFIG, DATE)).encode("utf-8")
    assert premier == second


def test_json_identique_octet_pour_octet_via_la_commande(tmp_path):
    chemin = ecrire_csv(tmp_path, PETITE_BALANCE)
    for nom in ("a.json", "b.json"):
        main([str(chemin), "-o", str(tmp_path / nom), "--config", str(CONFIG), "--date", DATE])
    assert (tmp_path / "a.json").read_bytes() == (tmp_path / "b.json").read_bytes()


def test_json_valide_et_accents_non_echappes(tmp_path):
    texte = vers_json(resultat(tmp_path, PETITE_BALANCE))
    assert json.loads(texte)["statut_global"] == "ok"
    assert "Rémunérations du personnel" in texte
    assert texte.endswith("\n")


def test_date_differente_change_seulement_la_meta(tmp_path):
    chemin = ecrire_csv(tmp_path, PETITE_BALANCE)
    a = analyser(chemin, CONFIG, DATE)
    b = analyser(chemin, CONFIG, "2027-01-01T00:00:00+01:00")
    assert a["meta"]["date_execution"] != b["meta"]["date_execution"]
    a["meta"].pop("date_execution"), b["meta"].pop("date_execution")
    assert a == b


# ==========================================================================
# Configuration invalide, erreur interne
# ==========================================================================


def test_configuration_invalide_bloquante(tmp_path):
    config = tmp_path / "config.toml"
    config.write_text("referentiel = \n", encoding="utf-8")
    r = analyser(ecrire_csv(tmp_path, PETITE_BALANCE), config, DATE)
    assert r["statut_global"] == "bloquant"
    assert codes(r) == ["CONFIG_INVALIDE"]
    assert r["meta"]["version_configuration"] is None
    assert r["equilibre"]["equilibree"] is True     # l'équilibre ne dépend pas de la configuration
    assert r["sig"] is None and r["cloture"] is None


def test_erreur_interne_donne_un_json_sans_traceback(tmp_path, monkeypatch, capsys):
    def plante(*args, **kwargs):
        raise ZeroDivisionError("division par zéro simulée")

    monkeypatch.setattr(sortie, "calculer_sig", plante)
    chemin = ecrire_csv(tmp_path, PETITE_BALANCE)
    code = main([str(chemin), "-o", str(tmp_path / "r.json"), "--config", str(CONFIG), "--date", DATE])
    r = json.loads((tmp_path / "r.json").read_text(encoding="utf-8"))
    assert code == 2
    assert r["statut_global"] == "bloquant"
    assert codes(r) == ["ERREUR_INTERNE"]
    assert "ZeroDivisionError" in r["anomalies"][0]["message"]
    assert r["meta"]["fichier"] == "balance.csv" and r["meta"]["date_execution"] == DATE
    assert r["sig"] is None and r["caf"] is None
    assert "Traceback" not in capsys.readouterr().err


# ==========================================================================
# Commande en ligne : codes de sortie 0 / 1 / 2
# ==========================================================================


def test_codes_de_sortie():
    assert CODES_SORTIE == {"ok": 0, "avertissements": 1, "bloquant": 2}


@pytest.mark.parametrize(
    "lignes, code_attendu",
    [
        (PETITE_BALANCE, 0),
        (remplacer(PETITE_BALANCE, "512", debit="23300") + [("120", "Résultat N-1", "0", "1000")], 1),
        (remplacer(PETITE_BALANCE, "512", debit="22300.02"), 2),
    ],
    ids=["ok", "avertissements", "bloquant"],
)
def test_main_renvoie_le_code_de_sortie_du_statut(tmp_path, lignes, code_attendu):
    chemin = ecrire_csv(tmp_path, lignes)
    assert main([str(chemin), "-o", str(tmp_path / "r.json"), "--config", str(CONFIG), "--date", DATE]) == code_attendu


def test_main_sans_option_o_ecrit_sur_la_sortie_standard(tmp_path, capsys):
    chemin = ecrire_csv(tmp_path, PETITE_BALANCE)
    assert main([str(chemin), "--config", str(CONFIG), "--date", DATE]) == 0
    assert json.loads(capsys.readouterr().out)["statut_global"] == "ok"


def test_main_utilise_la_configuration_du_projet_par_defaut(tmp_path):
    chemin = ecrire_csv(tmp_path, PETITE_BALANCE)
    assert main([str(chemin), "-o", str(tmp_path / "r.json"), "--date", DATE]) == 0


def test_commande_python_m_controle_financier(tmp_path):
    # Vrai lancement de « python -m controle_financier balance.csv -o resultat.json »
    chemin = ecrire_csv(tmp_path, PETITE_BALANCE)
    sortie_json = tmp_path / "resultat.json"
    proc = subprocess.run(
        [sys.executable, "-m", "controle_financier", str(chemin), "-o", str(sortie_json), "--date", DATE],
        capture_output=True, text=True, env={**os.environ, "PYTHONPATH": str(RACINE / "src")}, cwd=tmp_path,
    )
    assert proc.returncode == 0, proc.stderr
    assert json.loads(sortie_json.read_text(encoding="utf-8"))["sig"]["resultat_net"]["montant"] == "12300.00"


def test_commande_fichier_illisible_code_2_sans_traceback(tmp_path):
    proc = subprocess.run(
        [sys.executable, "-m", "controle_financier", str(tmp_path / "absent.csv"), "-o", str(tmp_path / "r.json")],
        capture_output=True, text=True, env={**os.environ, "PYTHONPATH": str(RACINE / "src")}, cwd=tmp_path,
    )
    assert proc.returncode == 2
    assert "Traceback" not in proc.stderr
    assert json.loads((tmp_path / "r.json").read_text(encoding="utf-8"))["anomalies"][0]["code"] == "FICHIER_ILLISIBLE"


# ==========================================================================
# Empreinte de la configuration
# ==========================================================================


def test_sha256_configuration_renseignee_meme_si_configuration_invalide(tmp_path):
    config = tmp_path / "config.toml"
    config.write_text("referentiel = \n", encoding="utf-8")   # TOML invalide
    r = analyser(ecrire_csv(tmp_path, PETITE_BALANCE), config, DATE)
    assert codes(r) == ["CONFIG_INVALIDE"]
    assert r["meta"]["sha256_configuration"] == hashlib.sha256(config.read_bytes()).hexdigest()
    assert r["meta"]["version_configuration"] is None


def test_sha256_configuration_null_si_fichier_absent(tmp_path):
    r = analyser(ecrire_csv(tmp_path, PETITE_BALANCE), tmp_path / "absente.toml", DATE)
    assert codes(r) == ["CONFIG_INVALIDE"]
    assert r["meta"]["sha256_configuration"] is None


def test_sha256_configuration_null_si_chemin_illisible(tmp_path):
    # Un dossier à la place d'un fichier : impossible à lire comme fichier.
    r = analyser(ecrire_csv(tmp_path, PETITE_BALANCE), tmp_path, DATE)
    assert r["meta"]["sha256_configuration"] is None
    assert r["statut_global"] == "bloquant"


def test_sha256_configuration_change_si_la_configuration_change(tmp_path):
    copie = tmp_path / "copie.toml"
    copie.write_text(CONFIG.read_text(encoding="utf-8") + "\n# commentaire ajouté\n", encoding="utf-8")
    chemin = ecrire_csv(tmp_path, PETITE_BALANCE)
    a = analyser(chemin, CONFIG, DATE)["meta"]["sha256_configuration"]
    b = analyser(chemin, copie, DATE)["meta"]["sha256_configuration"]
    assert a != b


def test_erreur_interne_message_donne_type_et_message_de_l_exception(tmp_path, monkeypatch):
    def plante(*args, **kwargs):
        raise KeyError("rubrique_introuvable")

    monkeypatch.setattr(sortie, "calculer_caf", plante)
    chemin = ecrire_csv(tmp_path, PETITE_BALANCE)
    main([str(chemin), "-o", str(tmp_path / "r.json"), "--config", str(CONFIG), "--date", DATE])
    r = json.loads((tmp_path / "r.json").read_text(encoding="utf-8"))
    message = r["anomalies"][0]["message"]
    assert "Type : KeyError" in message
    assert "rubrique_introuvable" in message
    assert r["meta"]["sha256_configuration"] == hashlib.sha256(CONFIG.read_bytes()).hexdigest()


# ==========================================================================
# Erreur d'options : code 3 ; option --config
# ==========================================================================


def test_code_erreur_options_vaut_3():
    from controle_financier.sortie import CODE_ERREUR_OPTIONS

    assert CODE_ERREUR_OPTIONS == 3


@pytest.mark.parametrize(
    "argv",
    [[], ["balance.csv", "--option-inconnue"], ["balance.csv", "-o"], ["balance.csv", "--config"]],
    ids=["sans_fichier", "option_inconnue", "o_sans_valeur", "config_sans_valeur"],
)
def test_erreur_d_options_code_3_sans_traceback(argv, capsys):
    assert main(argv) == 3
    err = capsys.readouterr().err
    assert "Erreur d'options" in err and "Traceback" not in err


def test_erreur_d_options_code_3_via_la_commande(tmp_path):
    proc = subprocess.run(
        [sys.executable, "-m", "controle_financier", "--option-inconnue"],
        capture_output=True, text=True, env={**os.environ, "PYTHONPATH": str(RACINE / "src")}, cwd=tmp_path,
    )
    assert proc.returncode == 3
    assert "Traceback" not in proc.stderr


def test_aide_code_0(capsys):
    with pytest.raises(SystemExit) as fin:
        main(["--help"])
    assert fin.value.code == 0
    assert "--config" in capsys.readouterr().out


def test_option_config_utilise_un_autre_fichier(tmp_path):
    # Copie de la configuration avec une autre version : on vérifie que c'est bien elle qui est lue.
    import re

    autre = tmp_path / "autre.toml"
    texte, n = re.subn(
        r'^version_configuration = "[^"]*"', 'version_configuration = "9.9-essai"',
        CONFIG.read_text(encoding="utf-8"), flags=re.MULTILINE,
    )
    assert n == 1   # la ligne de version a bien été remplacée, quelle que soit la version actuelle
    autre.write_text(texte, encoding="utf-8")
    chemin = ecrire_csv(tmp_path, PETITE_BALANCE)
    assert main([str(chemin), "-o", str(tmp_path / "r.json"), "--config", str(autre), "--date", DATE]) == 0
    meta = json.loads((tmp_path / "r.json").read_text(encoding="utf-8"))["meta"]
    assert meta["version_configuration"] == "9.9-essai"
    assert meta["sha256_configuration"] == hashlib.sha256(autre.read_bytes()).hexdigest()


def test_option_config_vers_un_fichier_absent_bloquant(tmp_path):
    chemin = ecrire_csv(tmp_path, PETITE_BALANCE)
    code = main([str(chemin), "-o", str(tmp_path / "r.json"), "--config", str(tmp_path / "x.toml"), "--date", DATE])
    assert code == 2
    assert json.loads((tmp_path / "r.json").read_text(encoding="utf-8"))["anomalies"][0]["code"] == "CONFIG_INVALIDE"


# ==========================================================================
# Paquet installé (pip install -e .)
# ==========================================================================


def _paquet_installe():
    from importlib.metadata import PackageNotFoundError, version

    try:
        return version("controle-financier")
    except PackageNotFoundError:
        return None


@pytest.mark.skipif(_paquet_installe() is None, reason="paquet non installé : lancer « pip install -e . »")
def test_commande_fonctionne_sans_pythonpath_une_fois_installe(tmp_path):
    chemin = ecrire_csv(tmp_path, PETITE_BALANCE)
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    proc = subprocess.run(
        [sys.executable, "-m", "controle_financier", str(chemin), "-o", str(tmp_path / "r.json"), "--date", DATE],
        capture_output=True, text=True, env=env, cwd=tmp_path,
    )
    assert proc.returncode == 0, proc.stderr
    assert json.loads((tmp_path / "r.json").read_text(encoding="utf-8"))["statut_global"] == "ok"


@pytest.mark.skipif(_paquet_installe() is None, reason="paquet non installé")
def test_version_du_paquet_identique_a_version_outil():
    from controle_financier import __version__

    assert _paquet_installe() == __version__
