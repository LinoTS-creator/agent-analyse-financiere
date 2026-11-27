"""Boucle de correction complète (lot 4). Python orchestre et décide seul.

Pour chaque essai (au plus max_essais, 3 par défaut) :
  1. analyste → plan ; correcteur → proposition (schéma strict) ;
  2. réponse « refusal » → ESCALADE directe ; « max_tokens » ou JSON invalide →
     essai échoué (motif journalisé) ; réponse hors schéma (toute origine) → essai
     échoué ; agent sans réponse (agent manuel) → ESCALADE ; plafond de tokens dépassé → ESCALADE ;
     proposition sans opération mais avec questions → ESCALADE (un humain répond) ;
  3. garde-fous G1 à G9 (lot 2) sur une COPIE de la balance courante ;
  4. si les garde-fous acceptent : agent de cohérence. « non conforme » → refus ;
     « conforme » ne suffit pas : Python décide toujours ;
  5. comparaison avec la balance courante : une copie qui crée une NOUVELLE
     anomalie bloquante, ou qui n'en résout aucune, est ANNULÉE (on garde la
     balance précédente) ; sinon elle devient la balance courante ;
  6. SUCCÈS seulement si est_succes(contrôle) est vrai.
Après le dernier essai sans succès : ESCALADE avec un dossier complet.

Sorties (chemins relatifs uniquement, pour un rejeu identique octet pour octet) :
  <dossier>/journal/         journal chaîné et objets
  <dossier>/essai_<n>/       copie de chaque essai
  <dossier>/rapport.json     statut, raison, balance corrigée, tokens, ANCRE du journal
  <dossier>/escalade/dossier.json   en cas d'escalade (contient aussi l'ancre)
Le fichier source n'est jamais écrit.
"""

import json
from dataclasses import dataclass
from pathlib import Path

from controle_financier.balance import lire_balance
from controle_financier.correction.agents import (
    Agent,
    AgentEnregistre,
    AgentIndisponible,
    ReponseAgent,
)
from controle_financier.correction.garde_fous import Motif, empreinte, est_succes, evaluer_proposition
from controle_financier.correction.journal import Journal, journaliser_evaluation, lire_journal
from controle_financier.correction.schema import (
    SCHEMA_PROPOSITION,
    SCHEMAS_PAR_ROLE,
    normaliser_enums,
    valider_strictement,
)
from controle_financier.montants import montant_en_texte
from controle_financier.diagnostic import DIAGNOSTIC_PAR_DEFAUT
from controle_financier.sortie import analyser


@dataclass(frozen=True)
class ParametresBoucle:
    run_id: str
    date: str
    max_essais: int = 3
    plafond_tokens: int = 200_000          # entrée + sortie, tous rôles confondus


@dataclass(frozen=True)
class ResultatBoucle:
    statut: str                  # "succes" | "escalade" | "erreur"
    raison: str
    essais_utilises: int
    balance_corrigee: Path | None
    dossier: Path
    rapport: dict
    tokens_utilises: int


class _Escalade(Exception):
    def __init__(self, raison: str, details: dict | None = None):
        super().__init__(raison)
        self.raison, self.details = raison, details or {}


def _ecrire_json(chemin: Path, contenu: dict) -> None:
    chemin.parent.mkdir(parents=True, exist_ok=True)
    with chemin.open("x", encoding="utf-8", newline="\n") as f:      # jamais d'écrasement
        f.write(json.dumps(contenu, ensure_ascii=False, indent=2) + "\n")


def _lignes_json(chemin: Path) -> list[dict]:
    return [
        {"ligne": l.ligne, "numero_compte": l.numero_compte, "libelle": l.libelle,
         "debit": montant_en_texte(l.debit), "credit": montant_en_texte(l.credit)}
        for l in lire_balance(chemin).balance.lignes
    ]


def _bloquantes(controle: dict) -> list[str]:
    return [a["identifiant"] for a in controle["anomalies"] if a["gravite"] == "bloquante"]


def _corrigeables(controle: dict) -> list[dict]:
    return [a for a in controle["anomalies"]
            if a["gravite"] == "bloquante" and a["action_suggeree"]["correction_par_agent_autorisee"]]


def _configuration_invalide(controle: dict) -> bool:
    return any(a["code"] in ("CONFIG_INVALIDE", "CONFIG_CONFLIT_RACINE") for a in controle["anomalies"])


def contenu(reponse: ReponseAgent, role: str) -> dict | None:
    """SEUL point d'entrée du contenu d'une réponse, pour TOUS les agents (API, manuel,
    factice, rejeu) : JSON lu, puis enum normalisées (casse, espaces) par normaliser_enums."""
    valeur = reponse.contenu
    return None if valeur is None else normaliser_enums(valeur, SCHEMAS_PAR_ROLE[role])


def erreurs_de_forme(reponse: ReponseAgent, role: str) -> list[str]:
    """Validation stricte, juste après normaliser_enums, pour TOUTES les origines : on ne fait
    confiance à aucune réponse. La documentation (sortie structurée, « Invalid outputs »)
    prévoit qu'une réponse peut ne pas respecter le schéma (refus, max_tokens)."""
    valeur = contenu(reponse, role)
    return ["reponse : pas un objet JSON valide"] if valeur is None else valider_strictement(valeur, SCHEMAS_PAR_ROLE[role])


def comparer(controle_avant: dict, controle_apres: dict) -> list[Motif]:
    """Règle de progrès : aucune NOUVELLE bloquante, et au moins une bloquante résolue."""
    avant, apres = set(_bloquantes(controle_avant)), set(_bloquantes(controle_apres))
    motifs = [Motif("BOUCLE", "NOUVELLE_ANOMALIE_BLOQUANTE",
                    f"La copie crée l'anomalie bloquante « {i} » : copie annulée, retour à la balance précédente.")
              for i in sorted(apres - avant)]
    if not avant - apres:
        motifs.append(Motif("BOUCLE", "AUCUN_PROGRES",
                            "La copie ne résout aucune anomalie bloquante : copie annulée."))
    return motifs


class _Execution:
    def __init__(self, source, chemin_config, dossier, agent: Agent, p: ParametresBoucle,
                 chemin_diagnostic=DIAGNOSTIC_PAR_DEFAUT):
        self.source, self.chemin_config, self.dossier, self.p = Path(source), Path(chemin_config), Path(dossier), p
        self.chemin_diagnostic = Path(chemin_diagnostic)
        self.journal = Journal(self.dossier / "journal", p.run_id, p.date)
        self.agent = AgentEnregistre(agent, self.journal)
        self.tokens = 0
        self.essais: list[dict] = []          # résumé de chaque essai (pour le dossier d'escalade)
        self.questions: list[dict] = []
        self.courant = self.source
        self.controle = None
        # Empreintes des états de balance déjà vus : la source, puis chaque copie ACCEPTÉE
        # par les garde-fous (adoptée ou annulée ensuite). Revoir un état = OSCILLATION.
        self.etats_vus: dict[str, str] = {empreinte(self.source): "source"}

    # -- appels d'agent ---------------------------------------------------
    def appeler(self, role: str, requete: dict, essai: int) -> ReponseAgent:
        try:
            reponse = self.agent.repondre(role, requete, essai)
        except AgentIndisponible as e:
            raise _Escalade("agent_indisponible", {"role": role, "essai": essai, "motif": str(e)})
        self.tokens += reponse.tokens_entree + reponse.tokens_sortie
        if reponse.stop_reason == "refusal":
            raise _Escalade("refus_du_modele", {"role": role, "essai": essai})
        if self.tokens > self.p.plafond_tokens:
            raise _Escalade("plafond_tokens_depasse", {"tokens": self.tokens, "plafond": self.p.plafond_tokens})
        return reponse

    @staticmethod
    def probleme_reponse(reponse: ReponseAgent, role: str) -> Motif | None:
        if reponse.stop_reason in ("max_tokens", "model_context_window_exceeded"):
            # Documentation « Handling stop reasons » : réponse coupée, à traiter comme incomplète.
            return Motif("AGENT", "REPONSE_TRONQUEE_MAX_TOKENS",
                         f"Réponse du rôle {role} coupée (stop_reason {reponse.stop_reason}) : "
                         "peut être incomplète, essai échoué.")
        valeur = contenu(reponse, role)
        if valeur is None:
            return Motif("AGENT", "REPONSE_NON_JSON", f"Réponse du rôle {role} : pas un objet JSON valide, essai échoué.")
        erreurs = erreurs_de_forme(reponse, role)       # toutes origines, après normaliser_enums
        if erreurs:
            return Motif("AGENT", "REPONSE_HORS_SCHEMA",
                         f"Réponse du rôle {role} non conforme au schéma attendu, essai échoué : " + " ; ".join(erreurs[:10]))
        return None

    def refus_precedents(self) -> list[dict]:
        return [m for e in self.essais for m in e["motifs"]]

    # -- un essai -----------------------------------------------------------
    def essai(self, n: int) -> bool:
        """Renvoie True si l'essai mène au succès."""
        commun = {"essai": n, "anomalies": _corrigeables(self.controle), "balance": _lignes_json(self.courant),
                  "refus_precedents": self.refus_precedents()}
        resume = {"essai": n, "copie": None, "statut": "refusee", "decision": None, "motifs": [], "modifications": []}
        self.essais.append(resume)

        plan = self.appeler("analyste", {"role": "analyste", **commun}, n)
        motif = self.probleme_reponse(plan, "analyste")
        reponse = None
        if motif is None:
            reponse = self.appeler("correcteur", {"role": "correcteur", **commun, "plan": contenu(plan, "analyste"),
                                                  "schema": SCHEMA_PROPOSITION}, n)
            motif = self.probleme_reponse(reponse, "correcteur")
        if motif is not None:
            resume["motifs"] = [motif.vers_dict()]
            self.journal.ajouter("garde_fou", n, statut="refusee", motifs=resume["motifs"],
                                 anomalies_disparues=[], anomalies_apparues=[])
            return False

        proposition = contenu(reponse, "correcteur")
        resultat = evaluer_proposition(self.courant, self.chemin_config, proposition,
                                       self.dossier / f"essai_{n}" / "balance.csv", self.p.date,
                                       self.chemin_diagnostic)
        journaliser_evaluation(self.journal, n, resultat)
        resume["motifs"] = [m.vers_dict() for m in resultat.motifs]
        resume["modifications"] = [m.vers_dict() for m in resultat.modifications]
        if resultat.copie is not None:
            resume["copie"] = {"fichier": f"essai_{n}/balance.csv", "sha256": empreinte(resultat.copie)}

        if resultat.statut == "questions_seulement":
            self.questions = [{"anomalie": q.anomalie, "question": q.question} for q in resultat.proposition.questions]
            resume["statut"] = "questions_seulement"
            raise _Escalade("questions_pour_un_humain", {"essai": n})
        if not resultat.acceptee:
            return False

        # Oscillation : la copie reproduit un état déjà vu (la source ou une copie acceptée
        # d'un essai précédent) → escalade immédiate, sans attendre la fin des essais.
        sha = empreinte(resultat.copie)
        if sha in self.etats_vus:
            motif = Motif("BOUCLE", "OSCILLATION",
                          f"La copie de l'essai {n} est identique à l'état « {self.etats_vus[sha]} » déjà vu "
                          f"(empreinte {sha[:12]}…) : la correction tourne en rond, escalade immédiate.")
            resume["motifs"], resume["decision"] = [motif.vers_dict()], "oscillation"
            self.journal.ajouter("comparaison", n, decision="oscillation", motifs=resume["motifs"],
                                 etat_deja_vu=self.etats_vus[sha], copie_sha256=sha)
            raise _Escalade("oscillation", {"essai": n})
        self.etats_vus[sha] = f"essai_{n}"

        # Agent de cohérence : un « non conforme » refuse ; un « conforme » ne suffit pas.
        preuves = {(p["ligne"], p["numero_compte"]) for op in proposition["operations"] for p in op["preuves"]}
        sources = {op["compte_source"] for op in proposition["operations"]}
        citees = [l for l in commun["balance"] if (l["ligne"], l["numero_compte"]) in preuves or l["numero_compte"] in sources]
        avis = self.appeler("coherence", {"role": "coherence", "essai": n, "operations": proposition["operations"],
                                          "lignes_citees": citees}, n)
        motif = self.probleme_reponse(avis, "coherence")
        if motif is None:
            lu = contenu(avis, "coherence")
            valeur = lu.get("avis")
            if valeur == "non_conforme":
                motif = Motif("COHERENCE", "COHERENCE_NON_CONFORME",
                              f"L'agent de cohérence juge la proposition non conforme : {lu.get('motif', '')}")
            elif valeur != "conforme":
                motif = Motif("COHERENCE", "AVIS_ILLISIBLE", f"Avis de cohérence « {valeur} » : ni conforme ni non_conforme.")
        if motif is not None:
            resume["motifs"] = [motif.vers_dict()]
            resume["decision"] = "annulee"
            self.journal.ajouter("comparaison", n, decision="annulee", motifs=resume["motifs"])
            return False

        # Règle de progrès, puis adoption.
        motifs = comparer(self.controle, resultat.controle_apres)
        resume["motifs"] = [m.vers_dict() for m in motifs]
        resume["decision"] = "annulee" if motifs else "adoptee"
        self.journal.ajouter("comparaison", n, decision=resume["decision"], motifs=resume["motifs"],
                             bloquantes_avant=_bloquantes(self.controle),
                             bloquantes_apres=_bloquantes(resultat.controle_apres))
        if motifs:
            return False
        resume["statut"] = "acceptee"
        self.courant, self.controle = resultat.copie, resultat.controle_apres
        return est_succes(self.controle)

    # -- exécution complète ---------------------------------------------------
    def executer(self) -> ResultatBoucle:
        empreinte_source = empreinte(self.source)
        self.journal.ajouter("debut", source={"fichier": self.source.name, "sha256": empreinte_source},
                             configuration={"sha256": empreinte(self.chemin_config)},
                             diagnostic={"sha256": empreinte(self.chemin_diagnostic)},
                             parametres={"max_essais": self.p.max_essais, "plafond_tokens": self.p.plafond_tokens})
        statut, raison, essais = "escalade", "essais_epuises", 0
        try:
            self.controle = analyser(self.source, self.chemin_config, self.p.date, self.chemin_diagnostic)
            self.journal.ajouter("controle", 0, statut_global=self.controle["statut_global"],
                                 resultat={"objet": self.journal.stocker(self.controle)})
            if est_succes(self.controle):
                statut, raison = "succes", "aucune_correction_necessaire"
            elif _configuration_invalide(self.controle):
                # plan_sig.toml ou fichier des règles absent ou invalide : aucune correction des
                # données ne peut aboutir, on n'appelle pas le correcteur.
                raise _Escalade("configuration_invalide")
            elif not _corrigeables(self.controle):
                raise _Escalade("aucune_anomalie_corrigeable_par_un_agent")
            else:
                for n in range(1, self.p.max_essais + 1):
                    essais = n
                    if self.essai(n):
                        statut, raison = "succes", "corrigee"
                        break
        except _Escalade as e:
            statut, raison = "escalade", e.raison
        except Exception as e:   # jamais de traceback : l'erreur est journalisée
            statut, raison = "erreur", f"{type(e).__name__} : {e}"

        if empreinte(self.source) != empreinte_source:      # défense en profondeur (G5)
            statut, raison = "erreur", "fichier_source_modifie"

        balance = self.courant if (statut == "succes" and self.courant != self.source) else None
        details = {"raison": raison, "essais_utilises": essais, "tokens_utilises": self.tokens}
        if balance is not None:
            details["balance_corrigee"] = {"fichier": self.courant.relative_to(self.dossier).as_posix(),
                                           "sha256": empreinte(self.courant)}
        if statut == "escalade":
            details["synthese_rapporteur"] = self.synthese(raison, essais)
        self.journal.ajouter(statut, essais or None, **details)
        ancre = lire_journal(self.journal.dossier)[-1]["empreinte"]

        rapport = {
            "statut": statut, "raison": raison, "run_id": self.p.run_id, "date": self.p.date,
            "essais_utilises": essais, "tokens_utilises": self.tokens,
            "balance_corrigee": details.get("balance_corrigee"),
            "journal": {"dossier": "journal", "ancre": ancre},
        }
        _ecrire_json(self.dossier / "rapport.json", rapport)
        if statut == "escalade":
            _ecrire_json(self.dossier / "escalade" / "dossier.json", self.dossier_escalade(raison, ancre, details))
        return ResultatBoucle(statut, raison, essais, balance, self.dossier, rapport, self.tokens)

    def faits(self, raison: str) -> dict:
        return {
            "raison": raison,
            "source": {"fichier": self.source.name, "sha256": empreinte(self.source)},
            "configuration": {"sha256": empreinte(self.chemin_config)},
            "essais": self.essais,
            "anomalies_restantes": [a for a in (self.controle or {}).get("anomalies", []) if a["gravite"] == "bloquante"],
            "questions": self.questions,
        }

    def synthese(self, raison: str, essais: int) -> str | None:
        """Synthèse du rapporteur. Pas d'appel si le plafond de tokens ou un refus est en cause."""
        if raison in ("plafond_tokens_depasse", "refus_du_modele", "agent_indisponible"):
            return None
        try:
            reponse = self.agent.repondre("rapporteur", {"role": "rapporteur", "faits": self.faits(raison)}, essais or None)
        except Exception:
            return None
        self.tokens += reponse.tokens_entree + reponse.tokens_sortie
        if reponse.stop_reason != "end_turn" or self.probleme_reponse(reponse, "rapporteur") is not None:
            return None
        return contenu(reponse, "rapporteur").get("synthese")

    def dossier_escalade(self, raison: str, ancre: str, details: dict) -> dict:
        faits = self.faits(raison)
        return {**faits, "resume_factuel": resume_factuel(faits),
                "synthese_rapporteur": details.get("synthese_rapporteur"),
                "tokens_utilises": self.tokens, "journal": {"dossier": "journal", "ancre": ancre}}


LIBELLES_RAISON = {
    "essais_epuises": "le nombre maximal d'essais a été atteint sans succès",
    "oscillation": "la correction tourne en rond (une copie identique à un état déjà vu a été reproposée)",
    "refus_du_modele": "le modèle a refusé de répondre",
    "plafond_tokens_depasse": "le plafond de tokens de l'exécution a été dépassé",
    "questions_pour_un_humain": "l'agent a besoin d'informations qu'il ne trouve pas dans les données",
    "agent_indisponible": "l'agent n'a pas répondu dans le délai (agent manuel : fichier de réponse absent ou vide)",
    "aucune_anomalie_corrigeable_par_un_agent": "aucune anomalie bloquante n'est corrigeable par un agent",
    "configuration_invalide": "la configuration ou le fichier des règles du diagnostic est absent ou invalide "
                              "(CONFIG_INVALIDE) : aucune correction des données ne peut aboutir",
}


def resume_factuel(faits: dict) -> str:
    """Résumé produit par PYTHON à partir d'un gabarit fixe (toujours présent, même sans rapporteur)."""
    lignes = [f"Motif de l'escalade : {faits['raison']} — {LIBELLES_RAISON.get(faits['raison'], faits['raison'])}."]
    restantes = faits["anomalies_restantes"]
    lignes.append(f"Anomalies bloquantes restantes : {len(restantes)}.")
    for a in restantes:
        action = a["action_suggeree"]
        cibles = ", ".join(action["comptes_cibles_possibles"][:8]) or "aucune"
        lignes.append(f"- {a['identifiant']} (ligne {a['ligne']}) : action {action['type']}, "
                      f"correction par un agent {'autorisée' if action['correction_par_agent_autorisee'] else 'non autorisée'}, "
                      f"cibles possibles : {cibles}.")
    lignes.append(f"Essais : {len(faits['essais'])}.")
    for e in faits["essais"]:
        codes = ", ".join(m["code"] for m in e["motifs"]) or "aucun motif"
        lignes.append(f"- Essai {e['essai']} : {e['decision'] or e['statut']} ({codes}).")
    for q in faits["questions"]:
        lignes.append(f"- Question sur {q['anomalie']} : {q['question']}")
    return "\n".join(lignes)


def corriger(source: Path, chemin_config: Path, dossier: Path, agent: Agent, parametres: ParametresBoucle,
             chemin_diagnostic: Path = DIAGNOSTIC_PAR_DEFAUT) -> ResultatBoucle:
    """Lance la boucle de correction. `dossier` doit être neuf (rien n'y est jamais écrasé)."""
    return _Execution(source, chemin_config, dossier, agent, parametres, chemin_diagnostic).executer()
