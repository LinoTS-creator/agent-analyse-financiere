"""Tests du lot 1 de l'étape 2 : catalogue des actions, action_suggeree,
cibles de ventilation dans le TOML, identifiants stables, version_format 1.1.

Les attendus viennent des décisions de l'utilisateur (types d'action, codes
passés en ESCALADER) et de config/plan_sig.toml (cibles recopiées à la main).
"""

from decimal import Decimal
from pathlib import Path

import pytest

from controle_financier.actions import (
    CATALOGUE_ACTIONS,
    CONTRAINTES,
    DESCRIPTION_CONTRAINTES,
    TYPES_CORRIGEABLES_PAR_AGENT,
    TypeAction,
    action_suggeree,
    codes_sans_action,
    type_action,
)
from controle_financier.anomalies import CATALOGUE, Gravite, creer_anomalie, identifiants_stables
from controle_financier.configuration import charger_configuration
from controle_financier.sortie import analyser
from test_sig import PETITE_BALANCE, remplacer

RACINE = Path(__file__).parent.parent
CHEMIN_CONFIG = RACINE / "config" / "plan_sig.toml"
CONFIG = charger_configuration(CHEMIN_CONFIG).configuration
DATE = "2026-11-25T10:00:00+01:00"


# ==========================================================================
# Catalogue des actions
# ==========================================================================


def test_liste_fermee_des_six_types_d_action():
    assert [t.value for t in TypeAction] == [
        "VENTILER", "RECLASSER", "VERIFIER_SAISIE", "COMPLETER", "ESCALADER", "AUCUNE",
    ]


def test_chaque_code_d_anomalie_a_exactement_une_action():
    assert codes_sans_action() == set()
    assert set(CATALOGUE_ACTIONS) == set(CATALOGUE)


def test_code_inconnu_sans_action_refuse():
    with pytest.raises(ValueError, match="CATALOGUE_ACTIONS"):
        type_action("CODE_INVENTE")


@pytest.mark.parametrize(
    "code, attendu",
    [
        # Règle corrigée par l'utilisateur : le type dit QUOI faire (vérifier la saisie),
        # correction_par_agent_autorisee dit QUI le fait (pas un agent).
        ("MONTANT_ILLISIBLE", TypeAction.VERIFIER_SAISIE),
        ("MONTANT_NEGATIF", TypeAction.VERIFIER_SAISIE),
        ("BALANCE_DESEQUILIBREE", TypeAction.VERIFIER_SAISIE),
        ("COMPTE_EN_DOUBLE", TypeAction.VERIFIER_SAISIE),
        # Plan validé
        ("COMPTE_A_VENTILER", TypeAction.VENTILER),
        ("COMPTE_NON_CLASSE", TypeAction.RECLASSER),
        ("CONFIG_INVALIDE", TypeAction.ESCALADER),
        ("CONFIG_CONFLIT_RACINE", TypeAction.ESCALADER),
        ("ERREUR_INTERNE", TypeAction.ESCALADER),
        ("BALANCE_DEJA_CLOTUREE", TypeAction.ESCALADER),
        ("AUCUN_FLUX_GESTION", TypeAction.ESCALADER),
        ("ECART_CONTROLE_CROISE", TypeAction.ESCALADER),
        ("FICHIER_ILLISIBLE", TypeAction.ESCALADER),
        ("LIGNE_INCOMPLETE", TypeAction.COMPLETER),
        ("COLONNE_MANQUANTE", TypeAction.COMPLETER),
        ("NUMERO_COMPTE_INVALIDE", TypeAction.COMPLETER),
        ("LIGNE_A_ZERO", TypeAction.AUCUNE),
        ("COMPTE_NON_CLASSE_SOLDE_NUL", TypeAction.AUCUNE),
        ("BILAN_NON_CONFIGURE", TypeAction.AUCUNE),
        ("RATIO_NON_CALCULABLE", TypeAction.AUCUNE),
        ("RATIOS_NON_CONFIGURES", TypeAction.AUCUNE),
    ],
)
def test_type_d_action_du_code(code, attendu):
    assert type_action(code) is attendu


def test_toutes_les_informations_ont_l_action_aucune():
    for code, (gravite, _) in CATALOGUE.items():
        if gravite is Gravite.INFORMATION:
            assert CATALOGUE_ACTIONS[code] is TypeAction.AUCUNE, code


def test_seuls_ventiler_et_reclasser_sont_corrigeables_par_un_agent():
    assert TYPES_CORRIGEABLES_PAR_AGENT == {TypeAction.VENTILER, TypeAction.RECLASSER}


def test_chaque_contrainte_est_decrite():
    for t, contraintes in CONTRAINTES.items():
        for c in contraintes:
            assert DESCRIPTION_CONTRAINTES[c].strip(), (t, c)


# ==========================================================================
# action_suggeree
# ==========================================================================

CLES_ACTION = [
    "type", "comptes_concernes", "comptes_cibles_possibles", "montant",
    "ligne", "colonne", "contraintes", "correction_par_agent_autorisee",
]


def test_action_ventiler_609_cibles_du_toml():
    # 609 créditeur de 100 : solde = 0 − 100 = −100
    a = creer_anomalie("COMPTE_A_VENTILER", "Ventilez.", compte="609", obtenu=Decimal("-100"), ligne=7)
    s = action_suggeree(a, CONFIG)
    assert list(s) == CLES_ACTION
    assert s == {
        "type": "VENTILER",
        "comptes_concernes": ["609"],
        "comptes_cibles_possibles": ["6091", "6092", "6094", "6095", "6096", "6097"],
        "montant": "-100.00",
        "ligne": 7,
        "colonne": None,
        "contraintes": [
            "PREUVE_OBLIGATOIRE", "CIBLES_AUTORISEES", "SOMME_EGALE_SOLDE_SOURCE",
            "TOTAUX_DEBIT_CREDIT_INCHANGES", "RESULTAT_NET_INCHANGE",
        ],
        "correction_par_agent_autorisee": True,
    }


@pytest.mark.parametrize(
    "compte, cibles",
    [
        ("603", ["6031", "6032", "6037"]),
        ("608", ["6081", "6082", "6084", "6085", "6086", "6087"]),   # pas de 6083 (décision utilisateur)
        ("6098", ["6091", "6092", "6094", "6095", "6096", "6097"]),   # capté par la racine 609
        ("709", ["7091", "7092", "7094", "7095", "7096", "7097", "7098"]),
    ],
)
def test_cibles_de_ventilation_par_racine(compte, cibles):
    a = creer_anomalie("COMPTE_A_VENTILER", "Ventilez.", compte=compte, obtenu=Decimal("10"))
    assert action_suggeree(a, CONFIG)["comptes_cibles_possibles"] == cibles


def test_action_reclasser_cibles_de_meme_classe_seulement():
    a = creer_anomalie("COMPTE_NON_CLASSE", "Rattachez.", compte="600", obtenu=Decimal("320"))
    s = action_suggeree(a, CONFIG)
    cibles = s["comptes_cibles_possibles"]
    assert s["type"] == "RECLASSER" and s["correction_par_agent_autorisee"] is True
    assert "601" in cibles and "607" in cibles and "64" in cibles
    assert all(c.startswith("6") for c in cibles)                 # aucune classe 7, aucun bilan
    assert not {"603", "608", "609"} & set(cibles)                # jamais une racine « à ventiler »
    assert cibles == sorted(cibles)
    assert "MEME_CLASSE" in s["contraintes"]


def test_action_reclasser_classe_7_ne_propose_que_la_classe_7():
    a = creer_anomalie("COMPTE_NON_CLASSE", "Rattachez.", compte="798", obtenu=Decimal("-50"))
    cibles = action_suggeree(a, CONFIG)["comptes_cibles_possibles"]
    assert cibles and all(c.startswith("7") for c in cibles) and "709" not in cibles


@pytest.mark.parametrize("code", ["MONTANT_ILLISIBLE", "MONTANT_NEGATIF", "BALANCE_DESEQUILIBREE", "COMPTE_EN_DOUBLE"])
def test_verification_de_saisie_jamais_corrigeable_par_un_agent(code):
    a = creer_anomalie(code, "Message.", compte="607", obtenu=Decimal("5"))
    s = action_suggeree(a, CONFIG)
    assert s["type"] == "VERIFIER_SAISIE"
    assert (s["comptes_cibles_possibles"], s["contraintes"], s["correction_par_agent_autorisee"]) == ([], [], False)


def test_escalader_exactement_les_8_codes_qu_aucune_correction_des_donnees_ne_regle():
    # Liste recopiée de la règle de l'utilisateur.
    escalades = {code for code, t in CATALOGUE_ACTIONS.items() if t is TypeAction.ESCALADER}
    assert escalades == {
        "FICHIER_ILLISIBLE", "FICHIER_VIDE", "CONFIG_INVALIDE", "CONFIG_CONFLIT_RACINE",
        "BALANCE_DEJA_CLOTUREE", "AUCUN_FLUX_GESTION", "ECART_CONTROLE_CROISE", "ERREUR_INTERNE",
    }


def test_avertissement_jamais_corrigeable_en_version_1():
    s = action_suggeree(creer_anomalie("SOLDE_ANORMAL", "Vérifiez.", compte="641"), CONFIG)
    assert (s["type"], s["correction_par_agent_autorisee"]) == ("VERIFIER_SAISIE", False)


def test_sans_configuration_aucune_cible_donc_pas_de_correction():
    a = creer_anomalie("COMPTE_A_VENTILER", "Ventilez.", compte="609", obtenu=Decimal("-100"))
    s = action_suggeree(a, None)
    assert (s["comptes_cibles_possibles"], s["correction_par_agent_autorisee"]) == ([], False)


def test_colonne_renseignee_pour_un_montant():
    a = creer_anomalie("MONTANT_NEGATIF", "Vérifiez.", compte="607", obtenu=Decimal("-5"), champ="debit")
    assert action_suggeree(a, CONFIG)["colonne"] == "debit"


# ==========================================================================
# Cibles dans le TOML : validation par le chargeur
# ==========================================================================

MINIMAL = """
referentiel = "test"
version_configuration = "t"
[regles]
classes_a_classer = ["6", "7"]
sens_normal = { "6" = "debiteur", "7" = "crediteur" }
sig_resultat_net = "marge"
[rubriques.ventes]
nature = "produit"
racines = [{ racine = "70" }]
[rubriques.achats]
nature = "charge"
racines = [{ racine = "601" }, { racine = "607" }]
[rubriques.a_ventiler]
nature = "a_ventiler"
racines = [{ racine = "60", cibles = ["601", "607"] }]
[[sig]]
code = "marge"
type = "sig_pcg"
composantes = [{ element = "ventes", signe = "+" }, { element = "achats", signe = "-" }]
[caf.soustractive]
composantes = [{ element = "marge", signe = "+" }]
[caf.additive]
composantes = [{ element = "marge", signe = "+" }]
"""


def charger(tmp_path, texte):
    chemin = tmp_path / "c.toml"
    chemin.write_text(texte, encoding="utf-8")
    return charger_configuration(chemin)


def test_cibles_valides_chargees(tmp_path):
    r = charger(tmp_path, MINIMAL)
    assert r.anomalies == ()
    assert r.configuration.cibles_ventilation == {"60": ("601", "607")}


def test_cibles_reelles_chargees():
    assert CONFIG.cibles_ventilation == {
        "603": ("6031", "6032", "6037"),
        "608": ("6081", "6082", "6084", "6085", "6086", "6087"),
        "609": ("6091", "6092", "6094", "6095", "6096", "6097"),
        "709": ("7091", "7092", "7094", "7095", "7096", "7097", "7098"),
    }


@pytest.mark.parametrize(
    "remplacement, extrait_message",
    [
        (('{ racine = "60", cibles = ["601", "607"] }', '{ racine = "60" }'), "pas de liste « cibles »"),
        (('cibles = ["601", "607"]', 'cibles = []'), "pas de liste « cibles »"),
        (('cibles = ["601", "607"]', 'cibles = ["601", "6099"]'), "6099"),            # cible inconnue
        (('cibles = ["601", "607"]', 'cibles = ["601", "70"]'), "même classe"),       # autre classe
        (('cibles = ["601", "607"]', 'cibles = ["601", "60"]'), "utilisable"),        # cible « à ventiler »
        (('{ racine = "70" }', '{ racine = "70", cibles = ["70"] }'), "seules les racines"),  # cibles hors a_ventiler
    ],
    ids=["absentes", "vides", "inconnue", "autre_classe", "cible_a_ventiler", "hors_a_ventiler"],
)
def test_cibles_invalides_refusees(tmp_path, remplacement, extrait_message):
    ancien, nouveau = remplacement
    assert ancien in MINIMAL
    r = charger(tmp_path, MINIMAL.replace(ancien, nouveau))
    assert r.configuration is None
    assert {a.code for a in r.anomalies} == {"CONFIG_INVALIDE"}
    assert any(extrait_message in a.message for a in r.anomalies)


# ==========================================================================
# Identifiants stables
# ==========================================================================


def test_identifiant_code_compte_champ():
    a = creer_anomalie("MONTANT_ILLISIBLE", "m", compte="707", ligne=3, champ="credit")
    assert a.identifiant_de_base == "MONTANT_ILLISIBLE:707:credit"


def test_identifiant_sans_compte_ni_champ():
    assert creer_anomalie("BALANCE_DESEQUILIBREE", "m").identifiant_de_base == "BALANCE_DESEQUILIBREE:-:-"


def test_identifiant_ne_depend_pas_du_numero_de_ligne():
    a = creer_anomalie("COMPTE_NON_CLASSE", "m", compte="600", ligne=10)
    b = creer_anomalie("COMPTE_NON_CLASSE", "m", compte="600", ligne=14)
    assert a.identifiant_de_base == b.identifiant_de_base


def test_identifiants_uniques_avec_suffixe_en_cas_de_collision():
    anomalies = [
        creer_anomalie("NUMERO_COMPTE_INVALIDE", "m", ligne=3),
        creer_anomalie("NUMERO_COMPTE_INVALIDE", "m", ligne=5),
        creer_anomalie("MONTANT_ILLISIBLE", "m", compte="707", champ="debit"),
        creer_anomalie("MONTANT_ILLISIBLE", "m", compte="707", champ="credit"),
        creer_anomalie("NUMERO_COMPTE_INVALIDE", "m", ligne=9),
    ]
    assert identifiants_stables(anomalies) == [
        "NUMERO_COMPTE_INVALIDE:-:-",
        "NUMERO_COMPTE_INVALIDE:-:-#2",
        "MONTANT_ILLISIBLE:707:debit",
        "MONTANT_ILLISIBLE:707:credit",
        "NUMERO_COMPTE_INVALIDE:-:-#3",
    ]


def ecrire_csv(chemin, lignes):
    chemin.write_text(
        "numero_compte;libelle;debit;credit\n" + "".join(f"{c};{l};{d};{k}\n" for c, l, d, k in lignes),
        encoding="utf-8",
    )
    return chemin


def par_code(resultat, code):
    return [a for a in resultat["anomalies"] if a["code"] == code]


def test_identifiant_stable_d_un_essai_a_l_autre_apres_ventilation(tmp_path):
    # ESSAI 1 : petite balance + 609 créditeur de 100 (à ventiler) + 600 débiteur de 320 (non classé).
    #   Équilibre : débits +320 (600) − 220 (512 : 22 300 → 22 080) = +100 ; crédits +100 (609).
    # ESSAI 2 : le 609 est ventilé en 6091 (40) et 6097 (60) : une ligne de plus AVANT le 600,
    #   donc le 600 change de numéro de ligne. Son identifiant ne doit pas changer.
    base = remplacer(PETITE_BALANCE, "512", debit="22080")
    essai_1 = base + [("609", "RRR non ventilés", "0", "100"), ("600", "Compte inconnu", "320", "0")]
    essai_2 = base + [
        ("6091", "RRR matières premières", "0", "40"),
        ("6097", "RRR marchandises", "0", "60"),
        ("600", "Compte inconnu", "320", "0"),
    ]
    r1 = analyser(ecrire_csv(tmp_path / "e1.csv", essai_1), CHEMIN_CONFIG, DATE)
    r2 = analyser(ecrire_csv(tmp_path / "e2.csv", essai_2), CHEMIN_CONFIG, DATE)

    nc1, nc2 = par_code(r1, "COMPTE_NON_CLASSE")[0], par_code(r2, "COMPTE_NON_CLASSE")[0]
    assert (nc1["ligne"], nc2["ligne"]) == (32, 33)                         # la ligne a changé…
    assert nc1["identifiant"] == nc2["identifiant"] == "COMPTE_NON_CLASSE:600:-"   # …pas l'identifiant

    # L'anomalie du 609 a disparu à l'essai 2 : son identifiant n'est plus là.
    assert [a["identifiant"] for a in par_code(r1, "COMPTE_A_VENTILER")] == ["COMPTE_A_VENTILER:609:-"]
    assert par_code(r2, "COMPTE_A_VENTILER") == []


# ==========================================================================
# Sortie JSON 1.1
# ==========================================================================


def test_version_format_1_4(tmp_path):
    # Passé de 1.1 à 1.2 à l'étape 3, lot E (validé) : bilan, ratios et diagnostic dans la sortie.
    # Passé de 1.2 à 1.3 au lot C1 (plan validé) : balance N−1 et comparaison N / N−1.
    # Passé de 1.3 à 1.4 au lot F1 (plan validé) : tableau de financement, partie 1.
    r = analyser(ecrire_csv(tmp_path / "b.csv", PETITE_BALANCE), CHEMIN_CONFIG, DATE)
    assert r["meta"]["version_format"] == "1.4"


def test_anomalie_json_cles_dans_l_ordre(tmp_path):
    # 600 débiteur de 320 ; contrepartie : 512 = 22 300 − 320 = 21 980 (débits inchangés au total).
    # (Première version de ce test : 512 = 22 620, contrepartie dans le mauvais sens → balance
    #  déséquilibrée de 640 et première anomalie BALANCE_DESEQUILIBREE. Erreur du test, corrigée.)
    lignes = remplacer(PETITE_BALANCE, "512", debit="21980") + [("600", "Compte inconnu", "320", "0")]
    r = analyser(ecrire_csv(tmp_path / "b.csv", lignes), CHEMIN_CONFIG, DATE)
    assert r["equilibre"]["equilibree"] is True
    a = r["anomalies"][0]
    assert list(a) == [
        "identifiant", "code", "gravite", "compte", "attendu", "obtenu", "ecart", "ligne", "message",
        "champ", "action_suggeree",
    ]
    assert a["action_suggeree"]["type"] == "RECLASSER"
    assert a["action_suggeree"]["montant"] == "320.00"


def test_identifiants_uniques_dans_un_resultat(tmp_path):
    lignes = PETITE_BALANCE + [
        ("X", "Invalide 1", "1", "0"), ("Y", "Invalide 2", "1", "0"), ("609", "RRR", "0", "5"),
    ]
    ids = [a["identifiant"] for a in analyser(ecrire_csv(tmp_path / "b.csv", lignes), CHEMIN_CONFIG, DATE)["anomalies"]]
    assert len(ids) == len(set(ids))


def test_erreur_interne_a_une_action_escalader(tmp_path, monkeypatch):
    import json

    from controle_financier import sortie

    monkeypatch.setattr(sortie, "calculer_sig", lambda *a, **k: 1 / 0)
    chemin = ecrire_csv(tmp_path / "b.csv", PETITE_BALANCE)
    sortie.main([str(chemin), "-o", str(tmp_path / "r.json"), "--date", DATE])
    a = json.loads((tmp_path / "r.json").read_text(encoding="utf-8"))["anomalies"][0]
    assert (a["identifiant"], a["action_suggeree"]["type"]) == ("ERREUR_INTERNE:-:-", "ESCALADER")


def test_6083_n_existe_pas_capte_par_608_donc_a_ventiler():
    # Le 6083 est retiré de la configuration (le 603 est la variation des stocks) :
    # un compte 6083 tombe sous la racine 608, rubrique « a_ventiler ».
    assert "6083" not in CONFIG.index_racines
    assert CONFIG.rubrique_du_compte("6083") == "a_ventiler"
    assert "6083" not in CONFIG.cibles_de_ventilation("608")
