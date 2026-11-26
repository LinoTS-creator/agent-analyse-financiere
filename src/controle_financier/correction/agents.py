"""Interface des agents, enregistrement dans le journal, et rejeu (lot 3).

- Agent : tout objet qui a une méthode repondre(role, requete) -> ReponseAgent.
  Les vrais agents (API, lot 5) et les agents factices (tests, lot 4) la respectent.
- AgentEnregistre : enveloppe un agent et journalise CHAQUE appel : la requête
  (objet stocké), la réponse BRUTE (objet stocké), le modèle réellement utilisé,
  le request_id, stop_reason et les tokens.
- AgentRejoue : relit un journal et renvoie les réponses enregistrées, dans
  l'ordre, sans aucun appel réseau. Il vérifie que chaque requête est
  identique (même empreinte) à celle de l'enregistrement : sinon, divergence.
  Rejouer une exécution enregistrée produit donc un journal identique, octet
  pour octet.
"""

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from controle_financier.correction.journal import (
    Journal,
    canonique,
    lire_journal,
    lire_objet,
    sha256,
    verifier_journal,
)

ROLES = ("analyste", "correcteur", "coherence", "rapporteur")
ORIGINE_MANUELLE = "agent manuel"
# Origines dont la FORME de réponse n'est pas garantie (pas de sortie structurée de l'API) :
# la boucle valide alors strictement le schéma, après normalisation des enum.
ORIGINES_SANS_GARANTIE_DE_FORME = frozenset({ORIGINE_MANUELLE})


@dataclass(frozen=True)
class ReponseAgent:
    texte_brut: str                 # réponse telle que reçue (journalisée telle quelle)
    stop_reason: str                # ex. "end_turn", "max_tokens", "refusal"
    modele: str                     # modèle RÉELLEMENT utilisé (pas celui demandé)
    request_id: str | None = None
    tokens_entree: int = 0
    tokens_sortie: int = 0
    origine: str | None = None      # ex. « agent manuel » ; None pour l'API et l'agent factice
    details: dict | None = None     # métadonnées journalisées (empreintes des fichiers, erreurs de schéma…)

    @property
    def contenu(self) -> dict | None:
        """JSON de la réponse, ou None si le texte n'est pas un objet JSON valide."""
        try:
            valeur = json.loads(self.texte_brut)
        except (json.JSONDecodeError, TypeError):
            return None
        return valeur if isinstance(valeur, dict) else None


class Agent(Protocol):
    def repondre(self, role: str, requete: dict) -> ReponseAgent: ...


class AgentIndisponible(Exception):
    """L'agent n'a pas répondu (ex. agent manuel : aucun fichier de réponse dans le délai).
    La boucle en fait une ESCALADE ; l'événement est journalisé pour que le rejeu le reproduise."""


class ErreurRejeu(Exception):
    """Le rejeu ne correspond pas à l'enregistrement (journal altéré, requête différente…)."""


def _verifier_role(role: str) -> None:
    if role not in ROLES:
        raise ValueError(f"Rôle d'agent inconnu : {role!r} (liste fermée : {', '.join(ROLES)}).")


class AgentEnregistre:
    """Journalise chaque appel à l'agent enveloppé."""

    def __init__(self, agent: Agent, journal: Journal):
        self.agent = agent
        self.journal = journal

    def repondre(self, role: str, requete: dict, essai: int | None = None) -> ReponseAgent:
        _verifier_role(role)
        empreinte_requete = self.journal.stocker(requete)
        self.journal.ajouter("requete_agent", essai, role=role, requete={"objet": empreinte_requete})
        try:
            reponse = self.agent.repondre(role, requete)
        except AgentIndisponible as e:
            self.journal.ajouter("agent_indisponible", essai, role=role, requete_sha256=empreinte_requete, motif=str(e))
            raise
        # Champs ajoutés seulement s'ils existent : les journaux des autres agents restent inchangés.
        supplement = {}
        if reponse.origine is not None:
            supplement["origine"] = reponse.origine
        if reponse.details is not None:
            supplement["details"] = reponse.details
        self.journal.ajouter(
            "reponse_agent", essai,
            role=role,
            requete_sha256=empreinte_requete,
            reponse={"objet": self.journal.stocker(reponse.texte_brut)},
            modele=reponse.modele,
            request_id=reponse.request_id,
            stop_reason=reponse.stop_reason,
            tokens_entree=reponse.tokens_entree,
            tokens_sortie=reponse.tokens_sortie,
            **supplement,
        )
        return reponse


class AgentRejoue:
    """Rejoue les réponses d'un journal enregistré, sans réseau."""

    def __init__(self, dossier_journal: Path, *, complet: bool = True, ancre: str | None = None):
        self.dossier = Path(dossier_journal)
        problemes = verifier_journal(self.dossier, complet=complet, ancre=ancre)
        if problemes:
            raise ErreurRejeu("Journal à rejouer non intègre : " + " ; ".join(problemes))
        self._reponses = [e for e in lire_journal(self.dossier) if e["type"] in ("reponse_agent", "agent_indisponible")]
        self._position = 0

    @property
    def epuise(self) -> bool:
        return self._position >= len(self._reponses)

    def repondre(self, role: str, requete: dict) -> ReponseAgent:
        _verifier_role(role)
        if self.epuise:
            raise ErreurRejeu(f"Rejeu : appel n° {self._position + 1} ({role}) absent de l'enregistrement.")
        evt = self._reponses[self._position]
        d = evt["donnees"]
        if d["role"] != role:
            raise ErreurRejeu(f"Rejeu : appel n° {self._position + 1} attendu pour le rôle {d['role']}, reçu {role}.")
        if sha256(canonique(requete).encode("utf-8")) != d["requete_sha256"]:
            raise ErreurRejeu(
                f"Rejeu : la requête n° {self._position + 1} ({role}) diffère de l'enregistrement "
                "(divergence : données, configuration ou code modifiés)."
            )
        self._position += 1
        if evt["type"] == "agent_indisponible":
            raise AgentIndisponible(d["motif"])
        return ReponseAgent(
            texte_brut=lire_objet(self.dossier, d["reponse"]["objet"]).decode("utf-8"),
            stop_reason=d["stop_reason"],
            modele=d["modele"],
            request_id=d["request_id"],
            tokens_entree=d["tokens_entree"],
            tokens_sortie=d["tokens_sortie"],
            origine=d.get("origine"),
            details=d.get("details"),
        )
