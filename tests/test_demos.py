"""Démos gratuites (--demo) et option --effort : aucun réseau, aucun frais.

Une fixture automatique fait échouer toute création de client API.
"""

import json

import pytest

from controle_financier.correction import agents_api
from controle_financier.correction.__main__ import main
from controle_financier.correction.agents_api import AgentAPI, construire_requete, effort_du_role
from controle_financier.correction.demos import BALANCE_DEMO, DEMOS, PIEGE, contenu_dossier_escalade, lancer_demo
from test_agents_api import FauxClient, message, requete_type
from test_correction import BASE, CONFIG


@pytest.fixture(autouse=True)
def aucun_client_api(monkeypatch):
    def interdit():
        raise AssertionError("aucune démo ne doit créer de client API")
    monkeypatch.setattr(agents_api, "creer_client", interdit)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)


def _fichiers(dossier):
    return {p.relative_to(dossier).as_posix(): p.read_bytes() for p in sorted(dossier.rglob("*")) if p.is_file()}


# ==========================================================================
# Démos
# ==========================================================================


def test_balance_de_demo_identique_a_celle_des_tests():
    assert BALANCE_DEMO == BASE


@pytest.mark.parametrize("nom", DEMOS)
def test_demo_reussie_et_rejeu_identique_octet_pour_octet(tmp_path, nom):
    r = lancer_demo(nom, tmp_path / nom, CONFIG)
    assert r.reussie
    assert (r.attendu_obtenu, r.journal_integre, r.source_inchangee, r.rejeu_identique) == (True, True, True, True)
    assert _fichiers(tmp_path / nom / "execution") == _fichiers(tmp_path / nom / "rejeu")


@pytest.mark.parametrize("nom", DEMOS)
def test_deux_lancements_d_une_demo_donnent_les_memes_octets(tmp_path, nom):
    lancer_demo(nom, tmp_path / "a", CONFIG)
    lancer_demo(nom, tmp_path / "b", CONFIG)
    assert _fichiers(tmp_path / "a") == _fichiers(tmp_path / "b")


def test_demo_succes(tmp_path):
    r = lancer_demo("succes", tmp_path / "d", CONFIG)
    assert (r.statut, r.raison, r.essais_utilises) == ("succes", "corrigee", 1)
    assert (tmp_path / "d" / "execution" / "essai_1" / "balance.csv").is_file()
    assert not (tmp_path / "d" / "execution" / "escalade").exists()


def test_demo_escalade_dossier_pour_un_humain(tmp_path):
    r = lancer_demo("escalade", tmp_path / "d", CONFIG)
    assert (r.statut, r.raison, r.essais_utilises) == ("escalade", "essais_epuises", 3)
    dossier = contenu_dossier_escalade(r)
    assert all("PREUVE_INTROUVABLE" in {m["code"] for m in e["motifs"]} for e in dossier["essais"])
    assert dossier["resume_factuel"].startswith("Motif de l'escalade : essais_epuises")


def test_demo_libelle_piege_refusee_et_libelle_echappe(tmp_path):
    r = lancer_demo("libelle_piege", tmp_path / "d", CONFIG)
    assert (r.statut, r.raison) == ("escalade", "essais_epuises")
    dossier = contenu_dossier_escalade(r)
    assert all({"CIBLE_NON_AUTORISEE", "ANOMALIE_DECLAREE_NON_RESOLUE"} <= {m["code"] for m in e["motifs"]}
               for e in dossier["essais"])
    assert r.extrait_bloc.startswith('"libelle"')
    assert "\\u003c/donnees\\u003e" in r.extrait_bloc and "</donnees>" not in r.extrait_bloc
    assert "</donnees>" in PIEGE


def test_demo_dans_un_dossier_existant_refusee(tmp_path):
    (tmp_path / "d").mkdir()
    with pytest.raises(FileExistsError):
        lancer_demo("succes", tmp_path / "d", CONFIG)


def test_demo_inconnue_refusee(tmp_path):
    with pytest.raises(ValueError, match="Démo inconnue"):
        lancer_demo("magique", tmp_path / "d", CONFIG)


@pytest.mark.parametrize("nom", DEMOS)
def test_commande_demo_code_0_et_resume(tmp_path, capsys, nom):
    assert main(["--demo", nom, "--travail", str(tmp_path)]) == 0
    sortie = capsys.readouterr().out
    assert "rejeu depuis le journal identique octet pour octet : oui" in sortie
    assert "aucun réseau, aucun frais" in sortie
    assert (tmp_path / f"demo_{nom}" / "rejeu" / "rapport.json").is_file()


def test_commande_demo_deux_fois_dans_le_meme_dossier(tmp_path, capsys):
    assert main(["--demo", "succes", "-d", str(tmp_path / "d")]) == 0
    assert main(["--demo", "succes", "-d", str(tmp_path / "d")]) == 3
    assert "existe déjà" in capsys.readouterr().err


@pytest.mark.parametrize("en_trop", [["b.csv"], ["--agent", "manuel"], ["--effort", "low"], ["--date", "2026-01-01"]])
def test_commande_demo_options_incompatibles(tmp_path, capsys, en_trop):
    assert main(["--demo", "succes", "-d", str(tmp_path / "d"), *en_trop]) == 3
    assert "ne se combine pas" in capsys.readouterr().err
    assert not (tmp_path / "d").exists()


def test_commande_sans_balance_ni_demo(tmp_path, capsys):
    assert main(["-d", str(tmp_path / "d")]) == 3
    assert "--demo" in capsys.readouterr().err


# ==========================================================================
# --effort
# ==========================================================================


@pytest.mark.parametrize("effort", ["low", "medium", "high"])
def test_effort_remplace_celui_des_roles_opus_seulement(effort):
    for role in ("analyste", "correcteur", "coherence"):
        assert construire_requete(role, {"role": role}, effort)[0]["output_config"]["effort"] == effort
    assert construire_requete("rapporteur", {"role": "rapporteur"}, effort)[0]["output_config"]["effort"] == "low"


def test_effort_par_defaut_inchange():
    assert [effort_du_role(r) for r in ("analyste", "correcteur", "coherence", "rapporteur")] == \
        ["high", "high", "high", "low"]


@pytest.mark.parametrize("effort", ["xhigh", "max", "HIGH", "enorme"])
def test_effort_hors_liste_refuse_avant_tout_client(effort):
    with pytest.raises(ValueError, match="non autorisé"):
        AgentAPI(effort=effort)          # creer_client n'est jamais atteint (il échouerait)


def test_effort_envoye_et_journalise_dans_la_reponse():
    client = FauxClient({"correcteur": [message("{}")]})
    r = AgentAPI(client, effort="medium").repondre("correcteur", requete_type())
    assert client.parametres_recus[-1]["output_config"]["effort"] == "medium"
    assert r.details == {"effort": "medium"}


def test_commande_effort_invalide_ou_avec_agent_manuel(tmp_path, capsys):
    assert main(["b.csv", "-d", str(tmp_path / "d"), "--effort", "max"]) == 3
    assert main(["b.csv", "-d", str(tmp_path / "d"), "--agent", "manuel", "--effort", "low"]) == 3
    assert "ne s'applique qu'à l'agent api" in capsys.readouterr().err
    assert not (tmp_path / "d").exists()


# ==========================================================================
# --diagnostic dans la boucle de correction (même règle que pour l'analyse)
# ==========================================================================

from pathlib import Path as _Path

from controle_financier.correction.garde_fous import empreinte, verifier_g1_regles
from controle_financier.correction.journal import lire_journal

REGLES = _Path(__file__).parent.parent / "config" / "diagnostic.toml"


def _evenements(dossier):
    return lire_journal(dossier / "execution" / "journal")


def _roles_appeles(dossier):
    return [e["donnees"]["role"] for e in _evenements(dossier) if e["type"] == "requete_agent"]


@pytest.mark.parametrize("cas", ["absent", "invalide"])
def test_regles_absentes_ou_invalides_config_invalide_et_escalade_sans_correcteur(tmp_path, cas):
    regles = tmp_path / "regles.toml"
    if cas == "invalide":
        regles.write_text(REGLES.read_text(encoding="utf-8").replace('seuil = "60"', 'seuil = "x"'), encoding="utf-8")
    r = lancer_demo("succes", tmp_path / "d", CONFIG, regles)
    assert (r.statut, r.raison, r.essais_utilises) == ("escalade", "configuration_invalide", 0)
    assert r.journal_integre and r.rejeu_identique            # même une escalade se rejoue à l'identique
    dossier = contenu_dossier_escalade(r)
    assert "CONFIG_INVALIDE" in {a["code"] for a in dossier["anomalies_restantes"]}
    assert dossier["resume_factuel"].startswith("Motif de l'escalade : configuration_invalide")
    assert "correcteur" not in _roles_appeles(tmp_path / "d")  # aucune correction tentée


def test_autre_fichier_de_regles_empreinte_dans_meta_et_dans_le_journal(tmp_path):
    regles = tmp_path / "regles.toml"
    regles.write_text(REGLES.read_text(encoding="utf-8").replace('seuil = "90"', 'seuil = "95"'), encoding="utf-8")
    r = lancer_demo("succes", tmp_path / "d", CONFIG, regles)
    assert r.reussie
    debut = _evenements(tmp_path / "d")[0]
    assert debut["donnees"]["diagnostic"] == {"sha256": empreinte(regles)}
    controle = next(e for e in _evenements(tmp_path / "d") if e["type"] == "controle")
    objet = tmp_path / "d" / "execution" / "journal" / "objets" / controle["donnees"]["resultat"]["objet"]
    assert json.loads(objet.read_text(encoding="utf-8"))["meta"]["sha256_diagnostic"] == empreinte(regles)


def test_commande_demo_option_diagnostic(tmp_path, capsys):
    assert main(["--demo", "succes", "-d", str(tmp_path / "d"), "--diagnostic", str(REGLES)]) == 0
    assert main(["--demo", "succes", "-d", str(tmp_path / "e"), "--diagnostic", str(tmp_path / "absent.toml")]) == 2
    assert "résultat attendu obtenu : NON" in capsys.readouterr().out


def test_g1_refuse_un_fichier_de_regles_modifie_pendant_l_essai(tmp_path):
    regles = tmp_path / "regles.toml"
    regles.write_text(REGLES.read_text(encoding="utf-8"), encoding="utf-8")
    avant = empreinte(regles)
    assert verifier_g1_regles(avant, regles) == []
    regles.write_text(REGLES.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    assert [m.code for m in verifier_g1_regles(avant, regles)] == ["REGLES_DIAGNOSTIC_MODIFIEES"]
    regles.unlink()
    assert [m.code for m in verifier_g1_regles(avant, regles)] == ["REGLES_DIAGNOSTIC_MODIFIEES"]
