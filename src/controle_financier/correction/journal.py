"""Journal de traçabilité chaîné (lot 3).

Fichiers d'un journal (un dossier par exécution) :
    journal.jsonl      un événement par ligne, en AJOUT SEULEMENT
    objets/<sha256>    contenus volumineux (requêtes, réponses brutes, JSON de
                       contrôle), nommés par leur empreinte SHA-256

Chaque événement :
    sequence             0, 1, 2… sans trou
    run_id, date         identiques pour tout le journal (la date est un paramètre)
    type                 liste fermée TYPES_EVENEMENT
    essai                numéro d'essai ou null
    donnees              contenu de l'événement ; un objet stocké y est référencé
                         par {"objet": "<sha256>"}
    empreinte_precedente « empreinte » de l'événement précédent (64 zéros pour le premier)
    empreinte            SHA-256 du JSON canonique de l'événement SANS ce champ

La chaîne rend toute modification détectable : changer, supprimer, insérer ou
permuter une ligne casse au moins une empreinte. verifier_journal le contrôle,
ainsi que l'existence et l'intégrité de chaque objet référencé.

Déterminisme : JSON canonique (clés triées, séparateurs fixes, UTF-8) et date
passée en paramètre → mêmes événements = mêmes octets.
"""

import hashlib
import json
from pathlib import Path

TYPES_EVENEMENT = (
    "debut", "controle", "requete_agent", "reponse_agent", "agent_indisponible", "garde_fou",
    "application", "comparaison", "succes", "escalade", "erreur",
)
EMPREINTE_INITIALE = "0" * 64
NOM_JOURNAL = "journal.jsonl"
DOSSIER_OBJETS = "objets"


class ErreurJournal(Exception):
    """Opération interdite sur un journal (écrasement, type inconnu…)."""


def canonique(objet) -> str:
    """JSON canonique : clés triées, aucun espace superflu, accents conservés."""
    return json.dumps(objet, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def sha256(octets: bytes) -> str:
    return hashlib.sha256(octets).hexdigest()


def _en_octets(contenu) -> bytes:
    if isinstance(contenu, bytes):
        return contenu
    if isinstance(contenu, str):
        return contenu.encode("utf-8")
    return canonique(contenu).encode("utf-8")


def _empreinte_evenement(evenement: dict) -> str:
    return sha256(canonique({k: v for k, v in evenement.items() if k != "empreinte"}).encode("utf-8"))


class Journal:
    """Journal en ajout seulement. Il n'existe aucune méthode pour modifier ou supprimer un événement."""

    def __init__(self, dossier: Path, run_id: str, date: str):
        self.dossier = Path(dossier)
        self.run_id = run_id
        self.date = date
        self.chemin = self.dossier / NOM_JOURNAL
        if self.chemin.exists():
            raise ErreurJournal(f"Le journal {self.chemin} existe déjà : un journal n'est jamais réouvert ni écrasé.")
        (self.dossier / DOSSIER_OBJETS).mkdir(parents=True, exist_ok=True)
        self.chemin.open("x", encoding="utf-8").close()     # création seulement
        self._sequence = 0
        self._precedente = EMPREINTE_INITIALE

    def stocker(self, contenu) -> str:
        """Range un contenu dans objets/ et renvoie son empreinte. Un même contenu n'est stocké qu'une fois."""
        octets = _en_octets(contenu)
        empreinte = sha256(octets)
        chemin = self.dossier / DOSSIER_OBJETS / empreinte
        if chemin.exists():
            if chemin.read_bytes() != octets:
                raise ErreurJournal(f"L'objet {empreinte} existe avec un contenu différent : journal corrompu.")
        else:
            with chemin.open("xb") as f:
                f.write(octets)
        return empreinte

    def ajouter(self, type_evenement: str, essai: int | None = None, **donnees) -> dict:
        if type_evenement not in TYPES_EVENEMENT:
            raise ErreurJournal(f"Type d'événement inconnu : {type_evenement!r} (liste fermée : {', '.join(TYPES_EVENEMENT)}).")
        evenement = {
            "sequence": self._sequence,
            "run_id": self.run_id,
            "date": self.date,
            "type": type_evenement,
            "essai": essai,
            "donnees": donnees,
            "empreinte_precedente": self._precedente,
        }
        evenement["empreinte"] = _empreinte_evenement(evenement)
        with self.chemin.open("a", encoding="utf-8", newline="\n") as f:   # « a » : ajout seulement
            f.write(canonique(evenement) + "\n")
        self._sequence += 1
        self._precedente = evenement["empreinte"]
        return evenement


def lire_journal(dossier: Path) -> list[dict]:
    texte = (Path(dossier) / NOM_JOURNAL).read_text(encoding="utf-8")
    return [json.loads(ligne) for ligne in texte.splitlines() if ligne]


def lire_objet(dossier: Path, empreinte: str) -> bytes:
    return (Path(dossier) / DOSSIER_OBJETS / empreinte).read_bytes()


def _references(valeur):
    """Toutes les empreintes {"objet": sha} présentes dans une valeur."""
    if isinstance(valeur, dict):
        if set(valeur) == {"objet"} and isinstance(valeur["objet"], str):
            yield valeur["objet"]
        else:
            for v in valeur.values():
                yield from _references(v)
    elif isinstance(valeur, list):
        for v in valeur:
            yield from _references(v)


TYPES_FINAUX = ("succes", "escalade", "erreur")


def verifier_journal(dossier: Path, *, complet: bool = True, ancre: str | None = None) -> list[str]:
    """Problèmes d'intégrité du journal (liste vide = intègre).

    complet=True : le journal doit se terminer par « succes », « escalade » ou « erreur »
                   (un journal dont on a coupé la fin est alors détecté).
    ancre        : empreinte du dernier événement, lue HORS du journal (rapport de sortie,
                   dossier d'escalade). Sans clé, la chaîne seule ne détecte pas une
                   falsification volontaire avec recalcul de toutes les empreintes ;
                   l'ancrage externe, si.
    """
    dossier = Path(dossier)
    problemes_fin = _verifier_fin(dossier, complet, ancre)
    return _verifier_chaine(dossier) + problemes_fin


def _verifier_fin(dossier: Path, complet: bool, ancre: str | None) -> list[str]:
    if not complet and ancre is None:
        return []
    try:
        evenements = lire_journal(dossier)
    except (OSError, json.JSONDecodeError):
        return []                      # déjà signalé par la vérification de la chaîne
    dernier = evenements[-1] if evenements else None
    problemes = []
    if complet and (dernier is None or dernier.get("type") not in TYPES_FINAUX):
        problemes.append(
            "journal incomplet : il doit se terminer par « succes », « escalade » ou « erreur » "
            f"(dernier événement : {dernier.get('type') if dernier else 'aucun'})"
        )
    if ancre is not None and (dernier is None or dernier.get("empreinte") != ancre):
        problemes.append(
            "ancrage externe non respecté : l'empreinte du dernier événement ne correspond pas à celle "
            "du rapport (journal falsifié, tronqué ou prolongé)"
        )
    return problemes


def _verifier_chaine(dossier: Path) -> list[str]:
    try:
        lignes = (dossier / NOM_JOURNAL).read_text(encoding="utf-8").splitlines()
    except OSError as erreur:
        return [f"journal illisible ({erreur.strerror})"]
    problemes: list[str] = []
    precedente = EMPREINTE_INITIALE
    run_id = None
    for numero, ligne in enumerate(lignes):
        try:
            evt = json.loads(ligne)
        except json.JSONDecodeError:
            problemes.append(f"ligne {numero + 1} : JSON invalide")
            continue
        if evt.get("sequence") != numero:
            problemes.append(f"ligne {numero + 1} : séquence {evt.get('sequence')} au lieu de {numero} (ligne supprimée, insérée ou déplacée)")
        if evt.get("empreinte") != _empreinte_evenement(evt):
            problemes.append(f"ligne {numero + 1} : empreinte incorrecte (contenu modifié)")
        if evt.get("empreinte_precedente") != precedente:
            problemes.append(f"ligne {numero + 1} : chaînage rompu (empreinte précédente incorrecte)")
        if canonique(evt) != ligne:
            problemes.append(f"ligne {numero + 1} : forme non canonique")
        if run_id is None:
            run_id = evt.get("run_id")
        elif evt.get("run_id") != run_id:
            problemes.append(f"ligne {numero + 1} : run_id différent")
        if evt.get("type") not in TYPES_EVENEMENT:
            problemes.append(f"ligne {numero + 1} : type d'événement inconnu {evt.get('type')!r}")
        for ref in _references(evt.get("donnees")):
            chemin = dossier / DOSSIER_OBJETS / ref
            if not chemin.exists():
                problemes.append(f"ligne {numero + 1} : objet {ref} absent")
            elif sha256(chemin.read_bytes()) != ref:
                problemes.append(f"ligne {numero + 1} : objet {ref} modifié")
        precedente = evt.get("empreinte")
    return problemes


def journaliser_evaluation(journal: Journal, essai: int, resultat) -> None:
    """Journalise une évaluation de proposition (lot 2) : application, contrôle, garde-fous.

    Les chemins ne sont pas journalisés en entier (seulement le nom et l'empreinte),
    pour qu'un rejeu dans un autre dossier produise un journal identique.
    """
    from controle_financier.correction.garde_fous import empreinte

    if resultat.copie is not None:
        journal.ajouter(
            "application", essai,
            copie={"fichier": resultat.copie.name, "sha256": empreinte(resultat.copie)},
            modifications=[m.vers_dict() for m in resultat.modifications],
        )
    if resultat.controle_apres is not None:
        journal.ajouter(
            "controle", essai,
            statut_global=resultat.controle_apres["statut_global"],
            resultat={"objet": journal.stocker(resultat.controle_apres)},
        )
    journal.ajouter(
        "garde_fou", essai,
        statut=resultat.statut,
        motifs=[m.vers_dict() for m in resultat.motifs],
        anomalies_disparues=list(resultat.anomalies_disparues),
        anomalies_apparues=list(resultat.anomalies_apparues),
    )
