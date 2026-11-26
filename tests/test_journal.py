"""Tests du lot 3 : journal chaîné (ajout seulement, empreintes) et rejeu des agents."""

import json
from pathlib import Path

import pytest

from controle_financier.correction.agents import AgentEnregistre, AgentRejoue, ErreurRejeu, ReponseAgent
from controle_financier.correction.garde_fous import empreinte, evaluer_proposition
from controle_financier.correction.journal import (
    EMPREINTE_INITIALE,
    ErreurJournal,
    Journal,
    canonique,
    journaliser_evaluation,
    lire_journal,
    lire_objet,
    sha256,
    verifier_journal,
)
from test_correction import BASE, CONFIG, DATE, ecrire, proposition, reclasser_600, ventiler_609

RUN = "run-0001"


def journal(tmp_path, nom="j"):
    return Journal(tmp_path / nom, RUN, DATE)


def lignes(dossier: Path) -> list[str]:
    return (dossier / "journal.jsonl").read_text(encoding="utf-8").splitlines()


def reecrire(dossier: Path, nouvelles: list[str]) -> None:
    (dossier / "journal.jsonl").write_text("".join(l + "\n" for l in nouvelles), encoding="utf-8")


def trois_evenements(tmp_path):
    j = journal(tmp_path)
    j.ajouter("debut", source={"fichier": "balance.csv"})
    j.ajouter("controle", 1, statut_global="bloquant", resultat={"objet": j.stocker({"a": 1})})
    j.ajouter("escalade", 1, motif="3 essais échoués")
    return j


# ==========================================================================
# Chaînage
# ==========================================================================


def test_premier_evenement_chaine_sur_64_zeros(tmp_path):
    e = journal(tmp_path).ajouter("debut")
    assert (e["sequence"], e["empreinte_precedente"]) == (0, EMPREINTE_INITIALE)
    assert e["empreinte"] == sha256(canonique({k: v for k, v in e.items() if k != "empreinte"}).encode())


def test_chaque_evenement_cite_l_empreinte_du_precedent(tmp_path):
    j = trois_evenements(tmp_path)
    evts = lire_journal(j.dossier)
    assert [e["sequence"] for e in evts] == [0, 1, 2]
    assert evts[1]["empreinte_precedente"] == evts[0]["empreinte"]
    assert evts[2]["empreinte_precedente"] == evts[1]["empreinte"]


def test_journal_intact_verifie(tmp_path):
    assert verifier_journal(trois_evenements(tmp_path).dossier) == []


def test_champs_communs_run_id_date_type_essai(tmp_path):
    e = lire_journal(trois_evenements(tmp_path).dossier)[1]
    assert (e["run_id"], e["date"], e["type"], e["essai"]) == (RUN, DATE, "controle", 1)


def test_type_d_evenement_hors_liste_fermee_refuse(tmp_path):
    with pytest.raises(ErreurJournal, match="liste fermée"):
        journal(tmp_path).ajouter("modification_manuelle")


# ==========================================================================
# Ajout seulement : un journal n'est jamais réouvert ni écrasé
# ==========================================================================


def test_journal_existant_jamais_reouvert(tmp_path):
    trois_evenements(tmp_path)
    avant = (tmp_path / "j" / "journal.jsonl").read_bytes()
    with pytest.raises(ErreurJournal, match="existe déjà"):
        journal(tmp_path)
    assert (tmp_path / "j" / "journal.jsonl").read_bytes() == avant


def test_aucune_methode_de_modification_ou_de_suppression(tmp_path):
    j = journal(tmp_path)
    publiques = {n for n in dir(j) if not n.startswith("_") and callable(getattr(j, n))}
    assert publiques == {"ajouter", "stocker"}


# ==========================================================================
# Falsifications détectées
# ==========================================================================


def test_contenu_modifie_detecte(tmp_path):
    d = trois_evenements(tmp_path).dossier
    ls = lignes(d)
    ls[2] = ls[2].replace("3 essais échoués", "succès")
    reecrire(d, ls)
    assert any("ligne 3 : empreinte incorrecte" in p for p in verifier_journal(d))


def test_ligne_supprimee_detectee(tmp_path):
    d = trois_evenements(tmp_path).dossier
    ls = lignes(d)
    reecrire(d, [ls[0], ls[2]])
    problemes = verifier_journal(d)
    assert any("séquence" in p for p in problemes) and any("chaînage rompu" in p for p in problemes)


def test_lignes_permutees_detectees(tmp_path):
    d = trois_evenements(tmp_path).dossier
    ls = lignes(d)
    reecrire(d, [ls[0], ls[2], ls[1]])
    assert verifier_journal(d)


def test_ligne_ajoutee_a_la_main_detectee(tmp_path):
    d = trois_evenements(tmp_path).dossier
    faux = dict(lire_journal(d)[2], sequence=3, type="succes")
    reecrire(d, lignes(d) + [canonique(faux)])
    assert any("ligne 4" in p for p in verifier_journal(d))


def test_fin_de_journal_tronquee_reste_coherente_mais_courte(tmp_path):
    # Tronquer la FIN garde une chaîne valide : c'est pourquoi un journal complet se termine
    # toujours par « succes », « escalade » ou « erreur » (vérifié par la boucle au lot 4).
    # Règle modifiée : verifier_journal est strict par défaut (complet=True). La chaîne SEULE
    # (complet=False) ne voit pas la coupure ; le contrôle par défaut, si.
    d = trois_evenements(tmp_path).dossier
    reecrire(d, lignes(d)[:2])
    assert verifier_journal(d, complet=False) == []
    assert any("journal incomplet" in p for p in verifier_journal(d))
    assert lire_journal(d)[-1]["type"] == "controle"


def test_objet_modifie_detecte(tmp_path):
    j = trois_evenements(tmp_path)
    ref = lire_journal(j.dossier)[1]["donnees"]["resultat"]["objet"]
    (j.dossier / "objets" / ref).write_text('{"a":2}', encoding="utf-8")
    assert any(f"objet {ref} modifié" in p for p in verifier_journal(j.dossier))


def test_objet_absent_detecte(tmp_path):
    j = trois_evenements(tmp_path)
    ref = lire_journal(j.dossier)[1]["donnees"]["resultat"]["objet"]
    (j.dossier / "objets" / ref).unlink()
    assert any(f"objet {ref} absent" in p for p in verifier_journal(j.dossier))


# ==========================================================================
# Objets stockés par empreinte, déterminisme
# ==========================================================================


def test_objet_stocke_une_seule_fois_et_relu(tmp_path):
    j = journal(tmp_path)
    a, b = j.stocker("réponse brute"), j.stocker("réponse brute")
    assert a == b == sha256("réponse brute".encode())
    assert lire_objet(j.dossier, a).decode() == "réponse brute"
    assert len(list((j.dossier / "objets").iterdir())) == 1


def test_objet_dict_canonique_independant_de_l_ordre_des_cles(tmp_path):
    j = journal(tmp_path)
    assert j.stocker({"b": 1, "a": 2}) == j.stocker({"a": 2, "b": 1})


def test_memes_evenements_memes_octets(tmp_path):
    a, b = trois_evenements(tmp_path / "a"), trois_evenements(tmp_path / "b")
    assert (a.dossier / "journal.jsonl").read_bytes() == (b.dossier / "journal.jsonl").read_bytes()


# ==========================================================================
# Agents : enregistrement de chaque appel
# ==========================================================================


class AgentScripte:
    """Agent de test : renvoie des réponses écrites à l'avance, dans l'ordre."""

    def __init__(self, *reponses: ReponseAgent):
        self.reponses = list(reponses)
        self.appels = []

    def repondre(self, role, requete):
        self.appels.append((role, requete))
        return self.reponses.pop(0)


REPONSE_CORRECTEUR = ReponseAgent(
    texte_brut=json.dumps(proposition(ventiler_609(), reclasser_600()), ensure_ascii=False),
    stop_reason="end_turn", modele="claude-opus-5-5", request_id="req_001", tokens_entree=1200, tokens_sortie=300,
)
REPONSE_COHERENCE = ReponseAgent(
    texte_brut='{"avis": "conforme", "motif": "Preuves cohérentes."}',
    stop_reason="end_turn", modele="claude-opus-5-5", request_id="req_002", tokens_entree=800, tokens_sortie=40,
)
REQUETE = {"anomalies": ["COMPTE_A_VENTILER:609:-"], "consigne": "propose des opérations"}


def test_chaque_appel_journalise_avec_le_modele_reellement_utilise(tmp_path):
    j = journal(tmp_path)
    agent = AgentEnregistre(AgentScripte(REPONSE_CORRECTEUR), j)
    agent.repondre("correcteur", REQUETE, essai=1)
    requete, reponse = lire_journal(j.dossier)
    assert (requete["type"], reponse["type"]) == ("requete_agent", "reponse_agent")
    d = reponse["donnees"]
    assert (d["role"], d["modele"], d["request_id"], d["stop_reason"]) == ("correcteur", "claude-opus-5-5", "req_001", "end_turn")
    assert (d["tokens_entree"], d["tokens_sortie"]) == (1200, 300)
    assert d["requete_sha256"] == requete["donnees"]["requete"]["objet"]


def test_requete_et_reponse_brute_relues_a_l_identique(tmp_path):
    j = journal(tmp_path)
    AgentEnregistre(AgentScripte(REPONSE_CORRECTEUR), j).repondre("correcteur", REQUETE, essai=1)
    requete, reponse = lire_journal(j.dossier)
    assert json.loads(lire_objet(j.dossier, requete["donnees"]["requete"]["objet"])) == REQUETE
    assert lire_objet(j.dossier, reponse["donnees"]["reponse"]["objet"]).decode() == REPONSE_CORRECTEUR.texte_brut


def test_reponse_max_tokens_journalisee_telle_quelle(tmp_path):
    # La décision (essai échoué) est prise par la boucle au lot 4 ; le journal garde la réponse brute.
    coupee = ReponseAgent('{"operations": [', "max_tokens", "claude-opus-5-5", "req_009")
    j = journal(tmp_path)
    r = AgentEnregistre(AgentScripte(coupee), j).repondre("correcteur", REQUETE, essai=1)
    assert r.contenu is None
    assert lire_journal(j.dossier)[1]["donnees"]["stop_reason"] == "max_tokens"


def test_role_hors_liste_fermee_refuse(tmp_path):
    with pytest.raises(ValueError, match="liste fermée"):
        AgentEnregistre(AgentScripte(REPONSE_CORRECTEUR), journal(tmp_path)).repondre("pirate", REQUETE)


# ==========================================================================
# Rejeu : mêmes réponses, aucun appel, journal identique octet pour octet
# ==========================================================================


def executer(tmp_path, nom, agent_de_base):
    """Petite exécution : correcteur, cohérence, évaluation de la proposition, journalisée."""
    source = ecrire(tmp_path / nom / "source" / "balance.csv", BASE)
    j = Journal(tmp_path / nom / "journal", RUN, DATE)
    j.ajouter("debut", source={"fichier": source.name, "sha256": empreinte(source)})
    agent = AgentEnregistre(agent_de_base, j)
    reponse = agent.repondre("correcteur", REQUETE, essai=1)
    agent.repondre("coherence", {"operations": reponse.contenu["operations"]}, essai=1)
    resultat = evaluer_proposition(source, CONFIG, reponse.contenu, tmp_path / nom / "essai_1" / "balance.csv", DATE)
    journaliser_evaluation(j, 1, resultat)
    j.ajouter("succes", 1)        # un journal complet se termine par succes / escalade / erreur
    return j, resultat


def test_rejeu_renvoie_les_memes_reponses_sans_appeler_l_agent(tmp_path):
    original, _ = executer(tmp_path, "original", AgentScripte(REPONSE_CORRECTEUR, REPONSE_COHERENCE))
    rejoue = AgentRejoue(original.dossier)
    assert rejoue.repondre("correcteur", REQUETE) == REPONSE_CORRECTEUR
    assert rejoue.epuise is False


def test_rejeu_produit_un_journal_identique_octet_pour_octet(tmp_path):
    original, r1 = executer(tmp_path, "original", AgentScripte(REPONSE_CORRECTEUR, REPONSE_COHERENCE))
    rejeu, r2 = executer(tmp_path, "rejeu", AgentRejoue(original.dossier))
    assert (rejeu.dossier / "journal.jsonl").read_bytes() == (original.dossier / "journal.jsonl").read_bytes()
    assert sorted(p.name for p in (rejeu.dossier / "objets").iterdir()) == \
           sorted(p.name for p in (original.dossier / "objets").iterdir())
    assert r1.copie.read_bytes() == r2.copie.read_bytes()
    assert verifier_journal(rejeu.dossier) == []


def test_rejeu_requete_differente_divergence_detectee(tmp_path):
    original, _ = executer(tmp_path, "original", AgentScripte(REPONSE_CORRECTEUR, REPONSE_COHERENCE))
    with pytest.raises(ErreurRejeu, match="diffère de l'enregistrement"):
        AgentRejoue(original.dossier).repondre("correcteur", {**REQUETE, "consigne": "autre chose"})


def test_rejeu_mauvais_role_detecte(tmp_path):
    original, _ = executer(tmp_path, "original", AgentScripte(REPONSE_CORRECTEUR, REPONSE_COHERENCE))
    with pytest.raises(ErreurRejeu, match="rôle correcteur"):
        AgentRejoue(original.dossier).repondre("coherence", REQUETE)


def test_rejeu_appel_en_trop_detecte(tmp_path):
    original, _ = executer(tmp_path, "original", AgentScripte(REPONSE_CORRECTEUR, REPONSE_COHERENCE))
    rejoue = AgentRejoue(original.dossier)
    rejoue.repondre("correcteur", REQUETE)
    rejoue.repondre("coherence", {"operations": REPONSE_CORRECTEUR.contenu["operations"]})
    assert rejoue.epuise
    with pytest.raises(ErreurRejeu, match="absent de l'enregistrement"):
        rejoue.repondre("correcteur", REQUETE)


def test_rejeu_refuse_un_journal_falsifie(tmp_path):
    original, _ = executer(tmp_path, "original", AgentScripte(REPONSE_CORRECTEUR, REPONSE_COHERENCE))
    ls = lignes(original.dossier)
    ls[2] = ls[2].replace("claude-opus-5-5", "autre-modele")
    reecrire(original.dossier, ls)
    with pytest.raises(ErreurRejeu, match="non intègre"):
        AgentRejoue(original.dossier)


def test_rejeu_reponse_brute_falsifiee_refusee(tmp_path):
    original, _ = executer(tmp_path, "original", AgentScripte(REPONSE_CORRECTEUR, REPONSE_COHERENCE))
    ref = lire_journal(original.dossier)[2]["donnees"]["reponse"]["objet"]
    (original.dossier / "objets" / ref).write_text('{"operations": []}', encoding="utf-8")
    with pytest.raises(ErreurRejeu, match="modifié"):
        AgentRejoue(original.dossier)


# ==========================================================================
# Journalisation d'une évaluation (lot 2)
# ==========================================================================


def test_evaluation_journalisee_avec_empreinte_de_la_copie(tmp_path):
    j, resultat = executer(tmp_path, "x", AgentScripte(REPONSE_CORRECTEUR, REPONSE_COHERENCE))
    evts = lire_journal(j.dossier)
    assert [e["type"] for e in evts] == [
        "debut", "requete_agent", "reponse_agent", "requete_agent", "reponse_agent",
        "application", "controle", "garde_fou", "succes",
    ]
    application, controle, garde_fou = evts[5:8]
    assert application["donnees"]["copie"] == {"fichier": "balance.csv", "sha256": empreinte(resultat.copie)}
    assert [m["nature"] for m in application["donnees"]["modifications"]][:1] == ["suppression"]
    assert controle["donnees"]["statut_global"] == "ok"
    assert json.loads(lire_objet(j.dossier, controle["donnees"]["resultat"]["objet"])) == resultat.controle_apres
    assert (garde_fou["donnees"]["statut"], garde_fou["donnees"]["motifs"]) == ("acceptee", [])


def test_refus_journalise_avec_tous_ses_motifs(tmp_path):
    source = ecrire(tmp_path / "s" / "b.csv", BASE)
    j = journal(tmp_path)
    r = evaluer_proposition(source, CONFIG, proposition(ventiler_609(justification=""), attendues=[]),
                            tmp_path / "e" / "b.csv", DATE)
    journaliser_evaluation(j, 1, r)
    motifs = lire_journal(j.dossier)[-1]["donnees"]["motifs"]
    assert {m["code"] for m in motifs} == {"JUSTIFICATION_VIDE", "ANOMALIE_DISPARUE_NON_DECLAREE"}
    assert all(set(m) == {"garde_fou", "code", "operation", "message"} for m in motifs)


# ==========================================================================
# Fin obligatoire et ancrage externe (début du lot 4)
# ==========================================================================


def test_journal_complet_se_termine_par_succes_escalade_ou_erreur(tmp_path):
    d = trois_evenements(tmp_path).dossier                     # se termine par « escalade »
    assert verifier_journal(d, complet=True) == []


def test_journal_tronque_detecte_quand_complet_exige(tmp_path):
    d = trois_evenements(tmp_path).dossier
    reecrire(d, lignes(d)[:2])                                  # « escalade » coupée
    assert verifier_journal(d, complet=False) == []             # la chaîne seule ne le voit pas…
    assert any("journal incomplet" in p for p in verifier_journal(d))   # …le contrôle par défaut (strict), si


def recalculer_toute_la_chaine(dossier):
    """Falsification VOLONTAIRE : on modifie une ligne PUIS on recalcule toutes les empreintes."""
    from controle_financier.correction.journal import _empreinte_evenement

    evts = lire_journal(dossier)
    evts[1]["donnees"]["statut_global"] = "ok"                  # le mensonge
    precedente = EMPREINTE_INITIALE
    for e in evts:
        e["empreinte_precedente"] = precedente
        e["empreinte"] = _empreinte_evenement(e)
        precedente = e["empreinte"]
    reecrire(dossier, [canonique(e) for e in evts])


def test_falsification_avec_recalcul_non_detectee_par_la_chaine_seule_mais_par_l_ancrage(tmp_path):
    j = trois_evenements(tmp_path)
    ancre = lire_journal(j.dossier)[-1]["empreinte"]           # écrite dans le rapport, hors du journal
    recalculer_toute_la_chaine(j.dossier)
    assert lire_journal(j.dossier)[1]["donnees"]["statut_global"] == "ok"
    assert verifier_journal(j.dossier, complet=True) == []     # chaîne cohérente : la falsification passe…
    problemes = verifier_journal(j.dossier, complet=True, ancre=ancre)
    assert any("ancrage externe" in p for p in problemes)       # …mais l'ancrage la détecte


def test_ancrage_correct_aucun_probleme(tmp_path):
    j = trois_evenements(tmp_path)
    assert verifier_journal(j.dossier, complet=True, ancre=lire_journal(j.dossier)[-1]["empreinte"]) == []


def test_journal_prolonge_apres_le_rapport_detecte_par_l_ancrage(tmp_path):
    j = trois_evenements(tmp_path)
    ancre = lire_journal(j.dossier)[-1]["empreinte"]
    j.ajouter("erreur", motif="ajout après le rapport")
    assert any("ancrage externe" in p for p in verifier_journal(j.dossier, ancre=ancre))
