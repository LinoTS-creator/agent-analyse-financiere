"""AgentFactice : agent scripté pour les tests (aucun réseau, aucun coût).

On lui donne, par rôle, la liste des réponses à renvoyer dans l'ordre. Une
réponse est soit un dict (renvoyé en JSON, stop_reason « end_turn »), soit un
texte brut, soit une ReponseAgent complète (pour simuler « refusal »,
« max_tokens », un JSON invalide…), soit une fonction requete -> réponse (pour
un agent qui « obéit » au contenu de la requête, ex. libellé piégé).

Rôles non scriptés : réponses par défaut sûres (analyste : plan vide ;
cohérence : « conforme » ; rapporteur : synthèse courte). Le correcteur doit
toujours être scripté : un appel non prévu est une erreur de test.
"""

import json

from controle_financier.correction.agents import ROLES, ReponseAgent

MODELE_FACTICE = "agent-factice"
TOKENS_ENTREE, TOKENS_SORTIE = 100, 50

DEFAUTS = {
    "analyste": {"hypotheses": [], "questions": []},
    "coherence": {"avis": "conforme", "motif": "Opérations cohérentes avec les preuves citées."},
    "rapporteur": {"synthese": "Correction automatique impossible : voir le dossier d'escalade."},
}


class AppelNonPrevu(AssertionError):
    """Le scénario de test n'a pas prévu cet appel."""


class AgentFactice:
    def __init__(self, **reponses_par_role):
        for role in reponses_par_role:
            if role not in ROLES:
                raise ValueError(f"Rôle inconnu : {role}")
        self.files = {role: list(reponses_par_role.get(role, [])) for role in ROLES}
        self.appels: list[tuple[str, dict]] = []

    def repondre(self, role: str, requete: dict) -> ReponseAgent:
        self.appels.append((role, requete))
        if self.files[role]:
            reponse = self.files[role].pop(0)
        elif role in DEFAUTS:
            reponse = DEFAUTS[role]
        else:
            raise AppelNonPrevu(f"Appel non prévu au rôle « {role} » (appel n° {len(self.appels)}).")
        if callable(reponse):
            reponse = reponse(requete)
        if isinstance(reponse, ReponseAgent):
            return reponse
        texte = reponse if isinstance(reponse, str) else json.dumps(reponse, ensure_ascii=False, sort_keys=True)
        return ReponseAgent(texte, "end_turn", MODELE_FACTICE, f"factice-{len(self.appels):03d}",
                            TOKENS_ENTREE, TOKENS_SORTIE)

    def roles_appeles(self) -> list[str]:
        return [r for r, _ in self.appels]
