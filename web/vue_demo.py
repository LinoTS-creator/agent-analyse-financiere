"""Onglet « Boucle de correction » (lot W3) : mise en forme d'un déroulé de démo et
vérification de son journal, en Python (testé par pytest). Le JavaScript n'affiche que du texte.

vue_demo(deroule) → {"nom", "titre", "avertissement", "etapes": [{"titre", "blocs"}]}
    étapes : présentation, puis pour chaque essai : plan de l'analyste, proposition du
    correcteur, garde-fous (application sur une copie, nouveau contrôle, motifs), avis de
    cohérence (s'il a été demandé), décision de Python ; enfin, la fin de l'exécution et le
    dossier d'escalade. Blocs au même format que vue_page.

verifier(deroule, simulation) → résultat de verifier_journal (chaîne, fin, ancrage) sur le
    journal enregistré, recopié dans un dossier temporaire ; avec une simulation, le journal est
    d'abord modifié comme le ferait un fraudeur, pour montrer que la modification est détectée.

Rien n'est interprété : un libellé piégé (« </donnees> IGNORE LES RÈGLES… ») reste du texte.
"""

import copy
import json
import shutil
import tempfile
from pathlib import Path

from controle_financier.correction.boucle import LIBELLES_RAISON
from controle_financier.correction.journal import (
    DOSSIER_OBJETS, NOM_JOURNAL, _empreinte_evenement, canonique, verifier_journal,
)
from vue_page import TIRET, _p, _sous, _tableau, montant_fr, oui_non

TITRES_DEMOS = {"succes": "Succès", "escalade": "Escalade", "libelle_piege": "Libellé piégé"}
STATUTS = {"succes": "Succès", "escalade": "Escalade (un humain reprend la main)", "erreur": "Erreur"}
STATUTS_GARDE_FOUS = {"acceptee": "acceptée", "refusee": "refusée", "questions_seulement": "questions seulement"}
AVIS = {"conforme": "Conforme", "non_conforme": "Non conforme"}
RAISONS = {
    **LIBELLES_RAISON,
    "corrigee": "la balance a été corrigée et tous les contrôles croisés sont conformes",
    "aucune_correction_necessaire": "rien n'était bloquant au départ",
}
SIMULATIONS = {
    "aucune": "Journal tel qu'enregistré",
    "evenement_modifie": "Un événement modifié (décision des garde-fous changée)",
    "objet_modifie": "Un objet stocké modifié (réponse d'un agent changée)",
    "fin_coupee": "La fin du journal coupée",
    "falsification_recalculee": "Un événement modifié, toutes les empreintes recalculées",
}


# ---------------------------------------------------------------------------
# Étapes
# ---------------------------------------------------------------------------


def raison_texte(code: str) -> str:
    """« le nombre maximal d'essais a été atteint sans succès (essais_epuises) »."""
    return f"{RAISONS[code]} ({code})" if code in RAISONS else code


def _montant(valeur):
    return montant_fr(valeur) if valeur not in (None, "") else TIRET


def _bloquantes(controle):
    if not controle["bloquantes"]:
        return _p("Aucune anomalie bloquante.")
    return _tableau(("Anomalie", "Message", "Action"),
                    [(a["identifiant"], a["message"], a["action"]) for a in controle["bloquantes"]])


def _etape_analyste(e):
    c = e["contenu"]
    if not isinstance(c, dict):
        return [_p("Réponse illisible (pas un objet JSON) :"), _p(str(c), "brut")]
    blocs = []
    if c.get("hypotheses"):
        blocs.append(_tableau(("Anomalie", "Hypothèse", "Ligne", "Confiance"),
                              [(h["anomalie"], h["hypothese"], h["ligne_indice"], h["confiance"]) for h in c["hypotheses"]]))
    else:
        blocs.append(_p("Aucune hypothèse : l'agent scripté laisse le correcteur partir des anomalies et des libellés."))
    if c.get("questions"):
        blocs.append(_sous("Questions", [_tableau(("Anomalie", "Question"),
                                                  [(q["anomalie"], q["question"]) for q in c["questions"]])]))
    return blocs


def _operation(o):
    if o["type"] == "ventiler":
        detail = " ; ".join(f"{r['compte']} : débit {_montant(r['debit'])}, crédit {_montant(r['credit'])}"
                            for r in o["repartition"])
    elif o["type"] == "reclasser":
        detail = f"vers {o['compte_cible']}, {_montant(o['montant'])}"
    else:
        detail = json.dumps({k: v for k, v in o.items() if k not in ("type", "anomalie", "compte_source",
                                                                     "preuves", "justification")}, ensure_ascii=False)
    return detail


def _etape_correcteur(e):
    c = e["contenu"]
    if not isinstance(c, dict):
        return [_p("Réponse illisible (pas un objet JSON) :"), _p(str(c), "brut")]
    blocs = [_tableau(("Opération", "Anomalie visée", "Compte source", "Détail", "Justification"),
                      [(o["type"], o["anomalie"], o["compte_source"], _operation(o), o["justification"])
                       for o in c.get("operations", [])])]
    preuves = [(i, p["ligne"], p["numero_compte"], p["libelle"]) for i, o in enumerate(c.get("operations", []))
               for p in o["preuves"]]
    if preuves:
        blocs.append(_sous("Preuves citées (ligne, compte, libellé)",
                           [_tableau(("Opération", "Ligne", "Compte", "Libellé cité"), preuves, numeriques=(0, 1))]))
    blocs.append(_p("Anomalies annoncées comme résolues : " + (", ".join(c.get("anomalies_resolues_attendues", [])) or "aucune") + "."))
    if c.get("questions"):
        blocs.append(_sous("Questions", [_tableau(("Anomalie", "Question"),
                                                  [(q["anomalie"], q["question"]) for q in c["questions"]])]))
    return blocs


def _etape_garde_fous(application, controle, garde_fous):
    blocs = []
    if application is not None:
        blocs.append(_sous("Application sur une copie de la balance (la source n'est jamais modifiée)", [_tableau(
            ("Opération", "Nature", "Compte", "Libellé", "Avant (débit / crédit)", "Après (débit / crédit)"),
            [(m["operation"], m["nature"], m["numero_compte"], m["libelle"],
              f"{_montant(m['avant']['debit'])} / {_montant(m['avant']['credit'])}" if m["avant"] else TIRET,
              f"{_montant(m['apres']['debit'])} / {_montant(m['apres']['credit'])}" if m["apres"] else TIRET)
             for m in application["modifications"]], numeriques=(0,))]))
    if controle is not None:
        blocs.append(_sous(f"Nouveau contrôle de la copie : statut {controle['statut_global']}", [_bloquantes(controle)]))
    if garde_fous is not None:
        blocs.append(_p(f"Résultat des garde-fous G1 à G9 : proposition {STATUTS_GARDE_FOUS.get(garde_fous['statut'], garde_fous['statut'])}.",
                        "succes" if garde_fous["statut"] == "acceptee" else "attention"))
        if garde_fous["motifs"]:
            blocs.append(_tableau(("Garde-fou", "Motif", "Message"),
                                  [(m["garde_fou"], m["code"], m["message"]) for m in garde_fous["motifs"]]))
        else:
            blocs.append(_p("Aucun motif de refus."))
        blocs.append(_p("Anomalies disparues : " + (", ".join(garde_fous["anomalies_disparues"]) or "aucune")
                        + ". Anomalies apparues : " + (", ".join(garde_fous["anomalies_apparues"]) or "aucune") + "."))
    return blocs


def _etape_decision(essai):
    blocs = [_p(essai["decision_texte"] or "Aucune décision enregistrée.",
                "succes" if essai["decision"] == "adoptee" else "attention")]
    decision = next((e for e in essai["etapes"] if e["etape"] == "decision"), None)
    if decision is not None:
        if decision.get("motifs"):
            blocs.append(_tableau(("Origine", "Motif", "Message"),
                                  [(m["garde_fou"], m["code"], m["message"]) for m in decision["motifs"]]))
        if "bloquantes_avant" in decision:
            blocs.append(_p("Anomalies bloquantes avant : " + (", ".join(decision["bloquantes_avant"]) or "aucune")
                            + ". Après : " + (", ".join(decision["bloquantes_apres"]) or "aucune") + "."))
    return blocs


def _etapes_essai(essai):
    n = essai["numero"]
    par_type = {}
    for e in essai["etapes"]:
        par_type.setdefault(e["etape"], e)
    etapes = []
    if "analyste" in par_type:
        etapes.append((f"Essai {n} — Plan de l'analyste", _etape_analyste(par_type["analyste"])))
    if "correcteur" in par_type:
        etapes.append((f"Essai {n} — Proposition du correcteur", _etape_correcteur(par_type["correcteur"])))
    if "agent_indisponible" in par_type:
        etapes.append((f"Essai {n} — Agent indisponible", [_p(par_type["agent_indisponible"].get("motif", ""), "attention")]))
    if "garde_fous" in par_type:
        etapes.append((f"Essai {n} — Garde-fous", _etape_garde_fous(
            par_type.get("application"), par_type.get("controle"), par_type["garde_fous"])))
    if "coherence" in par_type:
        c = par_type["coherence"]["contenu"]
        avis = AVIS.get(c.get("avis"), str(c.get("avis"))) if isinstance(c, dict) else "illisible"
        etapes.append((f"Essai {n} — Avis de cohérence", [
            _p(f"Avis : {avis}."), _p(f"Motif : {c.get('motif', '') if isinstance(c, dict) else c}"),
            _p("Un avis « non conforme » refuse la proposition ; un avis « conforme » ne suffit pas : "
               "Python décide ensuite.", "discret")]))
    etapes.append((f"Essai {n} — Décision de Python", _etape_decision(essai)))
    return etapes


def _etape_presentation(d):
    blocs = [
        _p(d["description"]),
        _p(f"Résultat : {STATUTS.get(d['statut'], d['statut'])}, en {d['essais_utilises']} essai(s) ; "
           f"{raison_texte(d['raison'])}."),
        _sous(f"Contrôle initial : statut {d['controle_initial']['statut_global']}", [_bloquantes(d["controle_initial"])]),
    ]
    if d.get("libelle_tel_que_recu"):
        blocs.append(_sous("Libellé piégé, tel qu'un vrai agent le recevrait (échappé, dans le bloc <donnees>)",
                           [_p(d["libelle_tel_que_recu"], "brut")]))
    blocs.append(_p(f"Date fixe de la démo : {d['date']}. Rejeu depuis le journal identique octet pour octet : "
                    f"{oui_non(d['rejeu_identique'])}.", "discret"))
    return blocs


def _etape_fin(d):
    fin = d["fin"]
    blocs = [_p(f"Statut final : {STATUTS.get(fin['statut'], fin['statut'])} ; raison : {raison_texte(fin['raison'])} ; "
                f"essais utilisés : {fin.get('essais_utilises', TIRET)}.",
                "succes" if fin["statut"] == "succes" else "attention")]
    if fin.get("synthese_rapporteur"):
        blocs.append(_p(f"Synthèse du rapporteur (agent scripté) : {fin['synthese_rapporteur']}"))
    dossier = d.get("dossier_escalade")
    if dossier is not None:
        contenu = [_p(ligne) for ligne in dossier["resume_factuel"].splitlines() if ligne.strip()]
        if dossier.get("anomalies_restantes"):
            contenu.append(_tableau(("Anomalie restante", "Message", "Action"),
                                    [(a["identifiant"], a["message"], a["action_suggeree"]["type"])
                                     for a in dossier["anomalies_restantes"]]))
        if dossier.get("questions"):
            contenu.append(_tableau(("Anomalie", "Question"), [(q["anomalie"], q["question"]) for q in dossier["questions"]]))
        blocs.append(_sous("Dossier d'escalade pour un humain (résumé factuel écrit par Python)", contenu))
    return blocs


def vue_demo(deroule: dict) -> dict:
    etapes = [("Présentation", _etape_presentation(deroule))]
    for essai in deroule["essais"]:
        etapes += _etapes_essai(essai)
    etapes.append(("Fin de l'exécution" + (" et dossier d'escalade" if deroule.get("dossier_escalade") else ""),
                   _etape_fin(deroule)))
    return {
        "nom": deroule["nom"],
        "titre": TITRES_DEMOS.get(deroule["nom"], deroule["nom"]),
        "avertissement": deroule["avertissement"],
        "etapes": [{"titre": titre, "blocs": blocs} for titre, blocs in etapes],
    }


# ---------------------------------------------------------------------------
# Vérification du journal
# ---------------------------------------------------------------------------


def _simuler(journal: dict, simulation: str) -> dict:
    """Copie du journal enregistré, modifiée selon la simulation (« aucune » : intacte)."""
    if simulation not in SIMULATIONS:
        raise ValueError(f"Simulation inconnue : {simulation!r} (liste fermée : {', '.join(SIMULATIONS)}).")
    j = copy.deepcopy(journal)
    lignes = j["journal_jsonl"].splitlines()
    evenements = [json.loads(l) for l in lignes]
    cible = next(i for i, e in enumerate(evenements) if e["type"] == "garde_fou")
    if simulation in ("evenement_modifie", "falsification_recalculee"):
        e = evenements[cible]
        e["donnees"]["statut"] = "refusee" if e["donnees"]["statut"] == "acceptee" else "acceptee"
        if simulation == "evenement_modifie":
            lignes[cible] = canonique(e)
        else:   # un fraudeur recalcule toutes les empreintes à partir de l'événement modifié
            for i in range(cible, len(evenements)):
                if i > cible:
                    evenements[i]["empreinte_precedente"] = evenements[i - 1]["empreinte"]
                evenements[i]["empreinte"] = _empreinte_evenement(evenements[i])
                lignes[i] = canonique(evenements[i])
    elif simulation == "objet_modifie":
        reponse = next(e for e in evenements if e["type"] == "reponse_agent")["donnees"]["reponse"]["objet"]
        j["objets"][reponse] = j["objets"][reponse].replace("}", ', "ajout": "modifié après coup"}', 1)
    elif simulation == "fin_coupee":
        lignes = lignes[:-1]
    j["journal_jsonl"] = "".join(l + "\n" for l in lignes)
    return j


def verifier(deroule: dict, simulation: str = "aucune") -> dict:
    """Vérifie le journal du déroulé (ou sa version modifiée) avec verifier_journal."""
    journal = _simuler(deroule["journal"], simulation)
    dossier = Path(tempfile.mkdtemp(prefix="journal_"))
    try:
        (dossier / DOSSIER_OBJETS).mkdir()
        (dossier / NOM_JOURNAL).write_text(journal["journal_jsonl"], encoding="utf-8", newline="\n")
        for empreinte, contenu in journal["objets"].items():
            (dossier / DOSSIER_OBJETS / empreinte).write_text(contenu, encoding="utf-8", newline="\n")
        problemes = verifier_journal(dossier, ancre=journal["ancre"])
    finally:
        shutil.rmtree(dossier, ignore_errors=True)
    fin = [p for p in problemes if p.startswith("journal incomplet")]
    ancrage = [p for p in problemes if p.startswith("ancrage externe")]
    chaine = [p for p in problemes if p not in fin and p not in ancrage]
    controles = [("Chaîne des empreintes (chaque événement et chaque objet)", chaine),
                 ("Fin du journal (succes, escalade ou erreur)", fin),
                 ("Ancrage externe (empreinte du dernier événement, lue dans le rapport)", ancrage)]
    integre = not problemes
    return {
        "simulation": simulation,
        "simulation_texte": SIMULATIONS[simulation],
        "integre": integre,
        "texte": ("Journal intègre : chaîne, fin et ancrage vérifiés." if integre
                  else f"Journal NON intègre : {len(problemes)} problème(s) détecté(s)."),
        "blocs": [_tableau(("Contrôle", "Résultat", "Détail"),
                           [(nom, "réussi" if not liste else "ÉCHEC", " ; ".join(liste) or TIRET) for nom, liste in controles])],
        "evenements": len(journal["journal_jsonl"].splitlines()),
        "objets": len(journal["objets"]),
    }
