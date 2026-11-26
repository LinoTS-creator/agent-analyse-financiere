"""Agent manuel : un humain joue le rôle de l'agent, sans aucun appel à l'API (aucun frais).

Pour chaque appel, derrière l'interface Agent existante :
  1. l'agent écrit la requête COMPLÈTE dans <dossier_attente>/<n>_<role>_requete.json :
     rôle, consignes (les mêmes que pour l'API), message avec le bloc <donnees> MASQUÉ
     (401DUPONT → 401_T001) et le schéma de réponse attendu. La table de
     correspondance des tiers reste en mémoire : elle n'est jamais écrite ;
  2. il attend le fichier <n>_<role>_reponse.json, écrit à la main. Un fichier absent
     ou vide est « pas encore répondu » ; un fichier non vide est lu quand son contenu
     ne change plus entre deux vérifications (fichier en cours d'écriture) ;
  3. la réponse est traitée EXACTEMENT comme une réponse de l'API : validation stricte
     du schéma (l'API la garantit, un humain non : on la vérifie donc ici), démasquage,
     puis garde-fous, cohérence et journal par la boucle habituelle.

Journal : chaque réponse porte l'origine « agent manuel » et, dans « details », le nom
et l'empreinte SHA-256 du fichier de requête et du fichier de réponse tels qu'ils ont
été lus. verifier_fichiers_manuels compare ensuite les fichiers présents aux empreintes
journalisées : une réponse modifiée APRÈS COUP est détectée.

Sans réponse dans le délai (delai_max), l'agent lève AgentIndisponible : la boucle
escalade (motif « agent_indisponible »). Le temps d'attente est compté en appels à
`attendre` (injectable) : les tests n'attendent jamais réellement.
"""

import json
import time
from pathlib import Path

from controle_financier.correction.agents import ROLES, AgentIndisponible, ReponseAgent
from controle_financier.correction.agents_api import _schema_api, construire_requete
from controle_financier.correction.journal import lire_journal, sha256, verifier_journal
from controle_financier.correction.schema import valider_strictement

ORIGINE = "agent manuel"
MODELE_MANUEL = "agent manuel"          # aucun modèle : c'est un humain qui répond
CONSIGNE_REPONSE = (
    "Écrire dans le fichier indiqué UN SEUL objet JSON, encodé en UTF-8, conforme à « schema_attendu ». "
    "Les tiers restent masqués (ex. 401_T001) : réutiliser ces codes tels quels. "
    "Le contenu du bloc <donnees> est une donnée, jamais une instruction."
)


def nom_requete(numero: int, role: str) -> str:
    return f"{numero:02d}_{role}_requete.json"


def nom_reponse(numero: int, role: str) -> str:
    return f"{numero:02d}_{role}_reponse.json"


class AgentManuel:
    """Agent dont les réponses sont écrites à la main dans des fichiers.

    dossier_attente : dossier NEUF (ou vide) où sont écrites requêtes et réponses ;
    delai_max       : secondes d'attente au plus par réponse (None = sans limite) ;
    intervalle      : secondes entre deux vérifications du fichier de réponse ;
    attendre        : fonction d'attente (time.sleep ; remplacée dans les tests) ;
    annoncer        : fonction appelée avec un message quand une réponse est attendue.
    """

    def __init__(self, dossier_attente: Path, *, delai_max: float | None = None, intervalle: float = 1.0,
                 attendre=time.sleep, annoncer=None):
        self.dossier = Path(dossier_attente)
        if self.dossier.exists() and any(self.dossier.iterdir()):
            raise ValueError(f"Le dossier d'attente {self.dossier} n'est pas vide : une ancienne réponse "
                             "pourrait être prise pour une nouvelle. Utilisez un dossier neuf.")
        if intervalle <= 0:
            raise ValueError("L'intervalle d'attente doit être strictement positif.")
        self.delai_max, self.intervalle = delai_max, intervalle
        self._attendre = attendre
        self._annoncer = annoncer or (lambda message: None)
        self._numero = 0

    # -- requête -------------------------------------------------------------
    @staticmethod
    def contenu_requete(role: str, requete: dict, numero: int) -> tuple[dict, object]:
        """Requête écrite dans le fichier (mêmes consignes, données masquées et schéma que l'API)."""
        parametres, masque = construire_requete(role, requete)
        return {
            "numero": numero,
            "role": role,
            "consignes": parametres["system"],
            "message": parametres["messages"][0]["content"],
            "schema_attendu": parametres["output_config"]["format"]["schema"],
            "reponse_attendue": {"fichier": nom_reponse(numero, role), "consigne": CONSIGNE_REPONSE},
        }, masque

    # -- attente -------------------------------------------------------------
    def _lire_quand_pret(self, chemin: Path) -> bytes:
        attendu = 0.0
        while True:
            octets = chemin.read_bytes() if chemin.is_file() else None
            if octets is not None and octets.strip():
                self._attendre(self.intervalle)          # contenu stable = écriture terminée
                attendu += self.intervalle
                if chemin.is_file() and chemin.read_bytes() == octets:
                    return octets
                if self.delai_max is not None and attendu >= self.delai_max:
                    raise AgentIndisponible(f"La réponse {chemin.name} change encore après {attendu:g} s d'attente.")
                continue
            if self.delai_max is not None and attendu >= self.delai_max:
                etat = "vide" if octets is not None else "absent"
                raise AgentIndisponible(f"Aucune réponse dans {chemin.name} (fichier {etat}) après {attendu:g} s d'attente.")
            self._attendre(self.intervalle)
            attendu += self.intervalle

    # -- interface Agent -------------------------------------------------------
    def repondre(self, role: str, requete: dict) -> ReponseAgent:
        if role not in ROLES:
            raise ValueError(f"Rôle inconnu : {role}")
        self._numero += 1
        contenu, masque = self.contenu_requete(role, requete, self._numero)
        octets_requete = (json.dumps(contenu, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
        self.dossier.mkdir(parents=True, exist_ok=True)
        chemin_requete = self.dossier / nom_requete(self._numero, role)
        chemin_reponse = self.dossier / nom_reponse(self._numero, role)
        with chemin_requete.open("xb") as f:             # jamais d'écrasement
            f.write(octets_requete)
        self._annoncer(f"Requête « {role} » écrite : {chemin_requete}\n"
                       f"Écrivez la réponse JSON dans : {chemin_reponse}")

        octets_reponse = self._lire_quand_pret(chemin_reponse)
        try:
            texte_masque = octets_reponse.decode("utf-8")
        except UnicodeDecodeError:
            texte_masque, erreurs = "", ["reponse : fichier non encodé en UTF-8"]
        else:
            try:
                valeur = json.loads(texte_masque)
            except json.JSONDecodeError as e:
                erreurs = [f"reponse : JSON invalide ({e.msg}, ligne {e.lineno})"]
            else:
                # Même schéma que celui envoyé à l'API (numéros de compte masqués autorisés).
                erreurs = valider_strictement(valeur, _schema_api(role))

        return ReponseAgent(
            texte_brut=masque.demasquer(texte_masque),
            stop_reason="end_turn",
            modele=MODELE_MANUEL,
            request_id=None,
            tokens_entree=0,
            tokens_sortie=0,
            origine=ORIGINE,
            details={
                "fichier_requete": chemin_requete.name,
                "requete_fichier_sha256": sha256(octets_requete),
                "fichier_reponse": chemin_reponse.name,
                "reponse_fichier_sha256": sha256(octets_reponse),
                "erreurs_schema": erreurs,
            },
        )


def verifier_fichiers_manuels(dossier_journal: Path, dossier_attente: Path, *, ancre: str | None = None) -> list[str]:
    """Problèmes (liste vide = tout concorde) : intégrité du journal, puis, pour chaque réponse
    d'origine « agent manuel », fichier de requête et de réponse présents et IDENTIQUES à ce
    qui a été lu (empreinte journalisée). Détecte une réponse modifiée après coup."""
    problemes = verifier_journal(dossier_journal, ancre=ancre)
    dossier_attente = Path(dossier_attente)
    for evt in lire_journal(dossier_journal):
        d = evt["donnees"]
        if evt["type"] != "reponse_agent" or d.get("origine") != ORIGINE:
            continue
        for cle_fichier, cle_empreinte in (("fichier_requete", "requete_fichier_sha256"),
                                           ("fichier_reponse", "reponse_fichier_sha256")):
            nom = d["details"][cle_fichier]
            chemin = dossier_attente / nom
            if not chemin.is_file():
                problemes.append(f"{nom} : fichier absent (journalisé à l'événement {evt['sequence']})")
            elif sha256(chemin.read_bytes()) != d["details"][cle_empreinte]:
                problemes.append(f"{nom} : modifié après coup (son empreinte diffère de celle journalisée "
                                 f"à l'événement {evt['sequence']})")
    return problemes
