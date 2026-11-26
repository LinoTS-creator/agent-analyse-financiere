"""Tests de l'agent manuel (hors réseau, aucun frais).

Un « humain simulé » remplace l'attente : à chaque appel de la fonction `attendre`,
il lit les requêtes déjà écrites et écrit la réponse prévue pour leur rôle. Rien
n'attend réellement (aucune pause), et aucun client API n'est jamais créé (fixture
automatique qui fait échouer creer_client).

Les scénarios de boucle passent par `scenario` (test_boucle) : lancement, vérification
du journal, REJEU depuis le journal et comparaison octet pour octet.
"""

import json

import pytest

from controle_financier.correction import agents_api
from controle_financier.correction.__main__ import main
from controle_financier.correction.agents import AgentIndisponible
from controle_financier.correction.journal import lire_journal, sha256, verifier_journal
from controle_financier.correction.manuel import MODELE_MANUEL, ORIGINE, AgentManuel, verifier_fichiers_manuels
from test_agents_api import LIGNES_AVEC_TIERS
from test_boucle import VALIDE, evenements, scenario
from test_correction import BASE, CONFIG, DATE, ecrire, proposition, reclasser_600, ventiler_609

ABSENT = object()                     # l'humain n'écrit pas ce fichier
DEFAUTS = {
    "analyste": {"hypotheses": [], "questions": []},
    "coherence": {"avis": "conforme", "motif": "Les preuves citées justifient les comptes choisis."},
    "rapporteur": {"synthese": "Correction impossible : voir le dossier d'escalade."},
}


@pytest.fixture(autouse=True)
def aucun_client_api(monkeypatch):
    def interdit():
        raise AssertionError("l'agent manuel ne doit jamais créer de client API")
    monkeypatch.setattr(agents_api, "creer_client", interdit)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)


class Humain:
    """Écrit, à chaque attente, la réponse prévue pour chaque nouvelle requête."""

    def __init__(self, dossier, **reponses_par_role):
        self.dossier = dossier
        self.files = {role: list(r) for role, r in reponses_par_role.items()}
        self.traitees: set[str] = set()
        self.attentes = 0

    def __call__(self, secondes):
        self.attentes += 1
        if not self.dossier.exists():
            return
        for requete in sorted(self.dossier.glob("*_requete.json")):
            if requete.name in self.traitees:
                continue
            self.traitees.add(requete.name)
            contenu = json.loads(requete.read_text(encoding="utf-8"))
            file = self.files.get(contenu["role"])
            reponse = file.pop(0) if file else DEFAUTS[contenu["role"]]
            if callable(reponse):
                reponse = reponse(contenu)
            if reponse is ABSENT:
                continue
            if isinstance(reponse, dict):
                reponse = json.dumps(reponse, ensure_ascii=False)
            if isinstance(reponse, str):
                reponse = reponse.encode("utf-8")
            (self.dossier / contenu["reponse_attendue"]["fichier"]).write_bytes(reponse)


def agent_manuel(tmp_path, delai_max=5, **reponses):
    dossier = tmp_path / "travail" / "run" / "attente"
    humain = Humain(dossier, **reponses)
    return AgentManuel(dossier, delai_max=delai_max, intervalle=1, attendre=humain), humain, dossier


def motifs_garde_fou(r):
    return [[m["code"] for m in e["donnees"]["motifs"]] for e in evenements(r, "garde_fou")]


# ==========================================================================
# Réponse valide
# ==========================================================================


def test_reponse_valide_boucle_complete_journal_et_rejeu(tmp_path):
    agent, _, dossier = agent_manuel(tmp_path, correcteur=[VALIDE])
    r = scenario(tmp_path, agent)          # lance, vérifie, rejoue, compare octet pour octet
    assert (r.statut, r.raison, r.essais_utilises) == ("succes", "corrigee", 1)

    assert {p.name for p in dossier.iterdir()} == {
        "01_analyste_requete.json", "01_analyste_reponse.json",
        "02_correcteur_requete.json", "02_correcteur_reponse.json",
        "03_coherence_requete.json", "03_coherence_reponse.json",
    }
    reponses = evenements(r, "reponse_agent")
    assert [e["donnees"]["role"] for e in reponses] == ["analyste", "correcteur", "coherence"]
    for e in reponses:
        d = e["donnees"]
        assert d["origine"] == ORIGINE == "agent manuel"
        assert d["modele"] == MODELE_MANUEL and d["request_id"] is None
        assert (d["tokens_entree"], d["tokens_sortie"]) == (0, 0)
        assert d["details"]["requete_fichier_sha256"] == sha256((dossier / d["details"]["fichier_requete"]).read_bytes())
        assert d["details"]["reponse_fichier_sha256"] == sha256((dossier / d["details"]["fichier_reponse"]).read_bytes())
        assert set(d["details"]) == {"fichier_requete", "requete_fichier_sha256",
                                     "fichier_reponse", "reponse_fichier_sha256"}
    assert r.tokens_utilises == 0
    assert verifier_fichiers_manuels(r.dossier / "journal", dossier, ancre=r.rapport["journal"]["ancre"]) == []


def test_fichier_de_requete_complet_consignes_donnees_et_schema(tmp_path):
    agent, _, dossier = agent_manuel(tmp_path, correcteur=[VALIDE])
    scenario(tmp_path, agent)
    requete = json.loads((dossier / "02_correcteur_requete.json").read_text(encoding="utf-8"))
    assert set(requete) == {"numero", "role", "consignes", "message", "schema_attendu", "reponse_attendue"}
    assert (requete["numero"], requete["role"]) == (2, "correcteur")
    assert requete["consignes"] == agents_api.CONSIGNES["correcteur"]
    assert "<donnees>" in requete["message"] and requete["message"].rstrip().endswith("</donnees>")
    assert requete["schema_attendu"] == agents_api._schema_api("correcteur")
    assert requete["reponse_attendue"]["fichier"] == "02_correcteur_reponse.json"


def test_tiers_masques_dans_la_requete_et_demasques_dans_la_reponse(tmp_path):
    def reponse_avec_code_masque(requete):
        assert "401_T001" in requete["message"]
        return {"synthese": "Vérifier le compte 401_T001 (T001)."}

    agent, _, dossier = agent_manuel(tmp_path, rapporteur=[reponse_avec_code_masque])
    lignes = [{"ligne": 1, "numero_compte": "401DUPONT", "libelle": "Fournisseur DUPONT", "debit": "0.00", "credit": "5.00"}]
    r = agent.repondre("rapporteur", {"role": "rapporteur", "balance": lignes})
    texte_fichiers = "".join(p.read_text(encoding="utf-8") for p in dossier.iterdir())
    assert "dupont" not in texte_fichiers.lower()         # ni requête ni réponse ne contiennent le nom
    assert json.loads(r.texte_brut) == {"synthese": "Vérifier le compte 401DUPONT (DUPONT)."}


def test_boucle_avec_tiers_aucun_nom_dans_le_dossier_d_attente(tmp_path):
    agent, _, dossier = agent_manuel(tmp_path, correcteur=[VALIDE])
    r = scenario(tmp_path, agent, lignes=LIGNES_AVEC_TIERS)
    assert r.statut == "succes"
    assert all("dupont" not in p.read_text(encoding="utf-8").lower() for p in dossier.iterdir())


def test_reponse_ecrite_en_plusieurs_fois_lue_une_fois_stable(tmp_path):
    dossier = tmp_path / "attente"
    morceaux = iter([b'{"synthese": "Pre', b'{"synthese": "Premier jet complet."}'])

    def humain(secondes):
        reponse = dossier / "01_rapporteur_reponse.json"
        suivant = next(morceaux, None)
        if suivant is not None:
            reponse.write_bytes(suivant)

    agent = AgentManuel(dossier, delai_max=10, intervalle=1, attendre=humain)
    r = agent.repondre("rapporteur", {"role": "rapporteur", "faits": {}})
    assert r.contenu == {"synthese": "Premier jet complet."}


# ==========================================================================
# Réponse hors schéma : traitée comme un essai échoué, puis la boucle continue
# ==========================================================================


@pytest.mark.parametrize("fautive, erreur", [
    ({**VALIDE, "commentaire": "en plus"}, "champ « commentaire » non autorisé"),
    (proposition(ventiler_609(preuves=[])), "au moins 1 élément"),
    ({"operations": []}, "champ « anomalies_resolues_attendues » manquant"),
    (proposition(reclasser_600(montant=320)), "string attendu"),
    (proposition({**reclasser_600(), "type": "supprimer"}), "aucune des formes autorisées"),
])
def test_correcteur_hors_schema_essai_echoue_puis_succes(tmp_path, fautive, erreur):
    agent, _, _ = agent_manuel(tmp_path, correcteur=[fautive, VALIDE])
    r = scenario(tmp_path, agent)
    assert (r.statut, r.essais_utilises) == ("succes", 2)
    assert motifs_garde_fou(r)[0] == ["REPONSE_HORS_SCHEMA"]
    assert erreur in evenements(r, "garde_fou")[0]["donnees"]["motifs"][0]["message"]
    assert motifs_garde_fou(r)[1] == []                       # essai 2 : réponse conforme, acceptée


def test_analyste_hors_schema_enum_inconnu_essai_echoue(tmp_path):
    hypothese = {"anomalie": "x", "hypothese": "y", "ligne_indice": 31, "confiance": "énorme"}
    agent, _, _ = agent_manuel(tmp_path, analyste=[{"hypotheses": [hypothese], "questions": []}],
                               correcteur=[VALIDE])
    r = scenario(tmp_path, agent)
    assert (r.statut, r.essais_utilises) == ("succes", 2)
    assert motifs_garde_fou(r)[0] == ["REPONSE_HORS_SCHEMA"]


def test_coherence_hors_schema_refuse_la_copie(tmp_path):
    agent, _, _ = agent_manuel(tmp_path, correcteur=[VALIDE, VALIDE],
                               coherence=[{"avis": "peut-être", "motif": "?"}])
    r = scenario(tmp_path, agent)
    comparaisons = evenements(r, "comparaison")
    assert [m["code"] for m in comparaisons[0]["donnees"]["motifs"]] == ["REPONSE_HORS_SCHEMA"]


def test_reponse_non_json_essai_echoue(tmp_path):
    agent, _, _ = agent_manuel(tmp_path, correcteur=['{"operations": [', VALIDE])
    r = scenario(tmp_path, agent)
    assert (r.statut, r.essais_utilises) == ("succes", 2)
    assert motifs_garde_fou(r)[0] == ["REPONSE_NON_JSON"]


def test_synthese_hors_schema_ignoree(tmp_path):
    agent, _, _ = agent_manuel(tmp_path, correcteur=[proposition(questions=[{"anomalie": "x", "question": "Quel compte ?"}])],
                               rapporteur=[{"synthese": "texte", "en_plus": 1}])
    r = scenario(tmp_path, agent)
    assert (r.statut, r.raison) == ("escalade", "questions_pour_un_humain")
    dossier = json.loads((r.dossier / "escalade" / "dossier.json").read_text(encoding="utf-8"))
    assert dossier["synthese_rapporteur"] is None and dossier["resume_factuel"]


# ==========================================================================
# Fichier absent ou vide : escalade « agent_indisponible »
# ==========================================================================


def test_fichier_absent_escalade_apres_le_delai(tmp_path):
    agent, humain, dossier = agent_manuel(tmp_path, delai_max=3, analyste=[ABSENT])
    r = scenario(tmp_path, agent)
    assert (r.statut, r.raison) == ("escalade", "agent_indisponible")
    assert humain.attentes == 3
    indisponible = evenements(r, "agent_indisponible")
    assert len(indisponible) == 1 and indisponible[0]["donnees"]["role"] == "analyste"
    assert "01_analyste_reponse.json (fichier absent)" in indisponible[0]["donnees"]["motif"]
    assert evenements(r, "reponse_agent") == []
    assert sorted(p.name for p in dossier.iterdir()) == ["01_analyste_requete.json"]   # pas de rapporteur
    dossier_escalade = json.loads((r.dossier / "escalade" / "dossier.json").read_text(encoding="utf-8"))
    assert dossier_escalade["synthese_rapporteur"] is None
    assert dossier_escalade["resume_factuel"].startswith("Motif de l'escalade : agent_indisponible")


@pytest.mark.parametrize("contenu", ["", "  \n"])
def test_fichier_vide_escalade_apres_le_delai(tmp_path, contenu):
    agent, _, _ = agent_manuel(tmp_path, delai_max=3, correcteur=[contenu])
    r = scenario(tmp_path, agent)
    assert (r.statut, r.raison) == ("escalade", "agent_indisponible")
    assert "02_correcteur_reponse.json (fichier vide)" in evenements(r, "agent_indisponible")[0]["donnees"]["motif"]


def test_fichier_vide_puis_rempli_est_lu(tmp_path):
    dossier = tmp_path / "attente"
    etapes = iter([b"", b"", b'{"synthese": "Ok."}'])

    def humain(secondes):
        suivant = next(etapes, None)
        if suivant is not None:
            (dossier / "01_rapporteur_reponse.json").write_bytes(suivant)

    agent = AgentManuel(dossier, delai_max=10, intervalle=1, attendre=humain)
    assert agent.repondre("rapporteur", {"role": "rapporteur", "faits": {}}).contenu == {"synthese": "Ok."}


def test_delai_nul_sans_reponse_leve_agent_indisponible(tmp_path):
    attentes = []
    agent = AgentManuel(tmp_path / "attente", delai_max=0, attendre=attentes.append)
    with pytest.raises(AgentIndisponible, match="fichier absent"):
        agent.repondre("analyste", {"role": "analyste"})
    assert attentes == []


def test_dossier_d_attente_non_vide_refuse(tmp_path):
    dossier = tmp_path / "attente"
    dossier.mkdir()
    (dossier / "01_analyste_reponse.json").write_text("{}", encoding="utf-8")
    with pytest.raises(ValueError, match="pas vide"):
        AgentManuel(dossier)


def test_requete_jamais_ecrasee(tmp_path):
    dossier = tmp_path / "attente"
    agent = AgentManuel(dossier, delai_max=0)
    dossier.mkdir()
    agent2 = AgentManuel(dossier, delai_max=0)
    with pytest.raises(AgentIndisponible):
        agent.repondre("analyste", {"role": "analyste"})
    with pytest.raises(FileExistsError):
        agent2.repondre("analyste", {"role": "analyste"})


# ==========================================================================
# Réponse modifiée après coup : détectée grâce aux empreintes journalisées
# ==========================================================================


def _execution_reussie(tmp_path):
    agent, _, dossier = agent_manuel(tmp_path, correcteur=[VALIDE])
    r = scenario(tmp_path, agent)
    return r, dossier, r.dossier / "journal", r.rapport["journal"]["ancre"]


def test_reponse_modifiee_apres_coup_detectee(tmp_path):
    r, dossier, journal, ancre = _execution_reussie(tmp_path)
    fichier = dossier / "02_correcteur_reponse.json"
    contenu = json.loads(fichier.read_text(encoding="utf-8"))
    contenu["operations"][0]["justification"] = "Justification réécrite après l'exécution."
    fichier.write_text(json.dumps(contenu, ensure_ascii=False), encoding="utf-8")
    problemes = verifier_fichiers_manuels(journal, dossier, ancre=ancre)
    assert len(problemes) == 1
    assert problemes[0].startswith("02_correcteur_reponse.json : modifié après coup")


def test_requete_modifiee_ou_reponse_supprimee_detectees(tmp_path):
    r, dossier, journal, ancre = _execution_reussie(tmp_path)
    (dossier / "01_analyste_requete.json").write_text("{}", encoding="utf-8")
    (dossier / "03_coherence_reponse.json").unlink()
    problemes = verifier_fichiers_manuels(journal, dossier, ancre=ancre)
    assert any(p.startswith("01_analyste_requete.json : modifié après coup") for p in problemes)
    assert any(p.startswith("03_coherence_reponse.json : fichier absent") for p in problemes)


def test_reponse_modifiee_dans_le_journal_detectee(tmp_path):
    # Falsifier aussi la copie journalisée de la réponse : la chaîne d'objets la détecte.
    r, dossier, journal, ancre = _execution_reussie(tmp_path)
    evt = [e for e in lire_journal(journal) if e["type"] == "reponse_agent" and e["donnees"]["role"] == "correcteur"][0]
    objet = journal / "objets" / evt["donnees"]["reponse"]["objet"]
    objet.write_bytes(objet.read_bytes().replace(b"6097", b"6091"))
    assert verifier_journal(journal, ancre=ancre) != []
    assert verifier_fichiers_manuels(journal, dossier, ancre=ancre) != []


# ==========================================================================
# Commande : --agent manuel, sans clé et sans appel
# ==========================================================================


def test_commande_agent_manuel_sans_cle(tmp_path, capsys):
    source = ecrire(tmp_path / "balance.csv", BASE)
    code = main(["--agent", "manuel", str(source), "-d", str(tmp_path / "execution"), "--travail", str(tmp_path / "travail"),
                 "--date", DATE, "--run-id", "run-manuel", "--config", str(CONFIG), "--delai-max", "0"])
    assert code == 1                                         # escalade : aucune réponse écrite
    attente = tmp_path / "travail" / "run-manuel" / "attente"
    assert sorted(p.name for p in attente.iterdir()) == ["01_analyste_requete.json"]
    erreurs = capsys.readouterr().err
    assert "aucun appel à l'API" in erreurs and "01_analyste_reponse.json" in erreurs
    rapport = json.loads((tmp_path / "execution" / "rapport.json").read_text(encoding="utf-8"))
    assert (rapport["statut"], rapport["raison"]) == ("escalade", "agent_indisponible")


def test_commande_agent_manuel_dossier_d_attente_occupe(tmp_path, capsys):
    attente = tmp_path / "travail" / "run-manuel" / "attente"
    attente.mkdir(parents=True)
    (attente / "ancien.json").write_text("{}", encoding="utf-8")
    source = ecrire(tmp_path / "balance.csv", BASE)
    code = main(["--agent", "manuel", str(source), "-d", str(tmp_path / "execution"), "--travail", str(tmp_path / "travail"),
                 "--run-id", "run-manuel"])
    assert code == 3 and not (tmp_path / "execution").exists()
    assert "pas vide" in capsys.readouterr().err


def test_commande_agent_inconnu(tmp_path):
    assert main(["--agent", "magique", "b.csv", "-d", str(tmp_path / "x")]) == 3


# ==========================================================================
# Casse des enum : même règle (lot 2) et même endroit pour l'API et l'agent manuel
# ==========================================================================

from controle_financier.correction.factice import AgentFactice          # noqa: E402
from controle_financier.correction.schema import SCHEMA_PROPOSITION, normaliser_enums  # noqa: E402


def _avec_type(type_op):
    return proposition({**ventiler_609(), "type": type_op}, reclasser_600())


@pytest.mark.parametrize("ecrit", ["Ventiler", "VENTILER", " ventiler ", "vEnTiLeR"])
def test_reponse_manuelle_ventiler_quelle_que_soit_la_casse_acceptee(tmp_path, ecrit):
    agent, _, _ = agent_manuel(tmp_path, correcteur=[_avec_type(ecrit)],
                               coherence=[{"avis": " Conforme", "motif": "ok"}])
    r = scenario(tmp_path, agent)
    assert (r.statut, r.essais_utilises) == ("succes", 1)
    requete_coherence = json.loads(next(p for p in (tmp_path / "travail" / "run" / "attente").iterdir()
                                        if p.name == "03_coherence_requete.json").read_text(encoding="utf-8"))
    assert '"type": "ventiler"' in requete_coherence["message"]          # forme canonique transmise


@pytest.mark.parametrize("ecrit", ["Supprimer", "supprimer", "SUPPRIMER", " Supprimer "])
def test_reponse_manuelle_supprimer_refusee_quelle_que_soit_la_casse(tmp_path, ecrit):
    agent, _, _ = agent_manuel(tmp_path, correcteur=[_avec_type(ecrit), VALIDE])
    r = scenario(tmp_path, agent)
    assert (r.statut, r.essais_utilises) == ("succes", 2)
    assert motifs_garde_fou(r)[0] == ["REPONSE_HORS_SCHEMA"]
    assert "aucune des formes autorisées" in evenements(r, "garde_fou")[0]["donnees"]["motifs"][0]["message"]


@pytest.mark.parametrize("ecrit, accepte", [("Ventiler", True), (" VENTILER ", True),
                                            ("Supprimer", False), ("SUPPRIMER", False)])
def test_meme_regle_pour_l_agent_api_factice(tmp_path, ecrit, accepte):
    # Chemin « API » (agent factice, forme garantie) : même normalisation, même décision.
    r = scenario(tmp_path, AgentFactice(correcteur=[_avec_type(ecrit), VALIDE]))
    assert r.statut == "succes" and r.essais_utilises == (1 if accepte else 2)
    if not accepte:     # forme garantie : pas de validation stricte, c'est G6 (lire_proposition) qui refuse
        assert motifs_garde_fou(r)[0] == ["SCHEMA_INVALIDE", "GARDE_FOUS_NON_EVALUES"]
        assert "inconnue" in evenements(r, "garde_fou")[0]["donnees"]["motifs"][0]["message"]


def test_normaliser_enums_forme_canonique_et_valeur_inconnue_conservee():
    donnees = proposition({**ventiler_609(), "type": " Ventiler "}, {**reclasser_600(), "type": "Supprimer"})
    norme = normaliser_enums(donnees, SCHEMA_PROPOSITION)
    assert [op["type"] for op in norme["operations"]] == ["ventiler", "Supprimer"]
    assert donnees["operations"][0]["type"] == " Ventiler "               # copie : l'original est intact
    assert norme["operations"][0]["justification"] == ventiler_609()["justification"]   # le reste intact
