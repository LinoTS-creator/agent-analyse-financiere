"""Fichier d'informations complémentaires (lot F1) : ce qu'une balance ne contient pas.

Format TOML (UTF-8), lu STRICTEMENT :
- chaque montant est un texte entre guillemets, en euros, avec un point décimal et au plus deux
  décimales ("360000", "12800.50") ; il est lu en Decimal. Un nombre sans guillemets, un montant
  négatif ou mal écrit, une clé inconnue ou une clé obligatoire absente sont refusés ;
- toute erreur produit une anomalie INFORMATIONS_INVALIDES (avertissement) et le tableau de
  financement n'est pas calculé. Rien n'est deviné.

    version_informations = "1"

    [financement]
    nouveaux_emprunts = "360000"                  # obligatoire
    incorporations_reserves_au_capital = "0"      # facultatif (0 par défaut)
    reduction_capitaux_propres = "0"              # facultatif (0 par défaut)
    charges_a_repartir = "0"                      # facultatif (0 par défaut)
    dividendes_mis_en_paiement = "20000"          # facultatif : comparé au montant déduit des balances

    [immobilisations.incorporelles]               # idem [immobilisations.corporelles]
    acquisitions = "45000"                        # obligatoire
    prix_cession = "0"                            # facultatif (0 par défaut)
    valeur_brute_cedee = "0"                      # facultatif : sans elle, contrôle « non vérifiable »

    [immobilisations.financieres]
    acquisitions = "13500"                        # obligatoire
    cessions_ou_reductions = "7500"               # facultatif (0 par défaut)
    valeur_brute_cedee = "7500"                   # facultatif

    [effets_escomptes_non_echus]                  # facultatif (utilisé au lot F2)
    n = "20000"
    n_1 = "0"

Le fichier ne contient aucun nom de tiers et n'est jamais envoyé à un service extérieur.
"""

import hashlib
import re
import tomllib
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

from controle_financier.anomalies import Anomalie, creer_anomalie

VERSION_INFORMATIONS = "1"
ZERO = Decimal("0")
_FORME_MONTANT = re.compile(r"\d+(\.\d{1,2})?")
_NEGATIF = re.compile(r"-\s*\d+(\.\d+)?")
CLES_RACINE = {"version_informations", "financement", "immobilisations", "effets_escomptes_non_echus"}
CLES_FINANCEMENT = {
    "nouveaux_emprunts": True,                    # True : obligatoire
    "incorporations_reserves_au_capital": False,
    "reduction_capitaux_propres": False,
    "charges_a_repartir": False,
    "dividendes_mis_en_paiement": False,
}
CLE_CESSION = {"incorporelles": "prix_cession", "corporelles": "prix_cession", "financieres": "cessions_ou_reductions"}


@dataclass(frozen=True)
class Immobilisations:
    acquisitions: Decimal
    cessions: Decimal                       # prix de cession, ou cessions ou réductions (financières)
    valeur_brute_cedee: Decimal | None      # None : non fournie


@dataclass(frozen=True)
class InformationsComplementaires:
    nouveaux_emprunts: Decimal
    incorporations_reserves_au_capital: Decimal
    reduction_capitaux_propres: Decimal
    charges_a_repartir: Decimal
    dividendes_mis_en_paiement: Decimal | None
    immobilisations: dict[str, Immobilisations]           # incorporelles, corporelles, financieres
    effets_escomptes_non_echus: tuple[Decimal, Decimal] | None   # (N, N−1)


@dataclass(frozen=True)
class ResultatInformations:
    informations: InformationsComplementaires | None
    anomalies: tuple[Anomalie, ...]
    sha256: str | None


def _invalide(message: str) -> Anomalie:
    return creer_anomalie("INFORMATIONS_INVALIDES", f"Informations complémentaires : {message}")


def lire_montant(valeur, ou: str, erreurs: list[Anomalie]) -> Decimal | None:
    """Texte « 1234 » ou « 1234.5 » → Decimal ; sinon une anomalie et None."""
    if not isinstance(valeur, str):
        erreurs.append(_invalide(f"{ou} doit être un montant entre guillemets, ex. \"12800\" (lu : {valeur!r})."))
        return None
    texte = valeur.strip()
    if _NEGATIF.fullmatch(texte):
        erreurs.append(_invalide(f"{ou} = « {valeur} » : montant négatif refusé (saisir un montant positif)."))
        return None
    if not _FORME_MONTANT.fullmatch(texte):
        erreurs.append(_invalide(f"{ou} = « {valeur} » : montant illisible (chiffres, point décimal, "
                                 "au plus deux décimales, ex. \"12800.50\")."))
        return None
    return Decimal(texte)


def _table(donnees, cle: str, erreurs: list[Anomalie], obligatoire: bool = True) -> dict | None:
    valeur = donnees.get(cle)
    if valeur is None:
        if obligatoire:
            erreurs.append(_invalide(f"la table [{cle}] est absente."))
        return None
    if not isinstance(valeur, dict):
        erreurs.append(_invalide(f"[{cle}] doit être une table."))
        return None
    return valeur


def _cles_inconnues(table: dict, permises, ou: str, erreurs: list[Anomalie]) -> None:
    for cle in sorted(set(table) - set(permises)):
        erreurs.append(_invalide(f"{ou} : clé « {cle} » inconnue (permises : {', '.join(sorted(permises))})."))


def _montants(table: dict, cles: dict[str, bool], ou: str, erreurs: list[Anomalie]) -> dict[str, Decimal | None]:
    """Montants des clés ; une clé facultative absente vaut None."""
    resultat: dict[str, Decimal | None] = {}
    for cle, obligatoire in cles.items():
        if cle not in table:
            if obligatoire:
                erreurs.append(_invalide(f"{ou} : la clé obligatoire « {cle} » est absente."))
            resultat[cle] = None
        else:
            resultat[cle] = lire_montant(table[cle], f"{ou} {cle}", erreurs)
    return resultat


def lire_informations(chemin: str | Path) -> ResultatInformations:
    """Lit et valide le fichier ; informations None dès la moindre erreur."""
    chemin = Path(chemin)
    try:
        octets = chemin.read_bytes()
    except OSError as erreur:
        return ResultatInformations(None, (_invalide(f"impossible d'ouvrir « {chemin.name} » ({erreur.strerror})."),), None)
    sha256 = hashlib.sha256(octets).hexdigest()
    try:
        donnees = tomllib.loads(octets.decode("utf-8"))
    except (UnicodeDecodeError, tomllib.TOMLDecodeError) as erreur:
        return ResultatInformations(None, (_invalide(f"« {chemin.name} » n'est pas un TOML UTF-8 valide : {erreur}."),), sha256)

    erreurs: list[Anomalie] = []
    _cles_inconnues(donnees, CLES_RACINE, "en-tête", erreurs)
    version = donnees.get("version_informations")
    if version != VERSION_INFORMATIONS:
        erreurs.append(_invalide(f"version_informations = « {version} » : seule la version « {VERSION_INFORMATIONS} » est lue."))

    financement: dict[str, Decimal | None] = {}
    table = _table(donnees, "financement", erreurs)
    if table is not None:
        _cles_inconnues(table, CLES_FINANCEMENT, "[financement]", erreurs)
        financement = _montants(table, CLES_FINANCEMENT, "[financement]", erreurs)

    immobilisations: dict[str, Immobilisations] = {}
    table = _table(donnees, "immobilisations", erreurs)
    if table is not None:
        _cles_inconnues(table, CLE_CESSION, "[immobilisations]", erreurs)
        for nature, cle_cession in CLE_CESSION.items():
            ou = f"[immobilisations.{nature}]"
            sous = table.get(nature)
            if not isinstance(sous, dict):
                erreurs.append(_invalide(f"la table {ou} est absente."))
                continue
            cles = {"acquisitions": True, cle_cession: False, "valeur_brute_cedee": False}
            _cles_inconnues(sous, cles, ou, erreurs)
            m = _montants(sous, cles, ou, erreurs)
            if m["acquisitions"] is not None:
                immobilisations[nature] = Immobilisations(
                    m["acquisitions"], m[cle_cession] if m[cle_cession] is not None else ZERO, m["valeur_brute_cedee"])

    effets = None
    table = _table(donnees, "effets_escomptes_non_echus", erreurs, obligatoire=False)
    if table is not None:
        cles = {"n": True, "n_1": True}
        _cles_inconnues(table, cles, "[effets_escomptes_non_echus]", erreurs)
        m = _montants(table, cles, "[effets_escomptes_non_echus]", erreurs)
        if m["n"] is not None and m["n_1"] is not None:
            effets = (m["n"], m["n_1"])

    if erreurs:
        return ResultatInformations(None, tuple(erreurs), sha256)

    def ou_zero(cle):
        return financement[cle] if financement[cle] is not None else ZERO

    return ResultatInformations(
        InformationsComplementaires(
            nouveaux_emprunts=financement["nouveaux_emprunts"],
            incorporations_reserves_au_capital=ou_zero("incorporations_reserves_au_capital"),
            reduction_capitaux_propres=ou_zero("reduction_capitaux_propres"),
            charges_a_repartir=ou_zero("charges_a_repartir"),
            dividendes_mis_en_paiement=financement["dividendes_mis_en_paiement"],
            immobilisations=immobilisations,
            effets_escomptes_non_echus=effets,
        ),
        (),
        sha256,
    )
