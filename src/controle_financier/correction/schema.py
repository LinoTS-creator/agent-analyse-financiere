"""Schéma strict d'une proposition de correction, et sa validation en Python.

Le schéma sera envoyé tel quel à l'API (sortie structurée, lot 5). Il respecte
les limites de la documentation officielle :
https://platform.claude.com/docs/en/build-with-claude/structured-outputs.md
sections « JSON Schema limitations » et « Schema complexity limits » :
- additionalProperties: false sur chaque objet ;
- tous les champs dans « required » (0 paramètre optionnel, limite : 24) ;
- un seul « anyOf » (limite : 16 paramètres à union), seul dans son objet ;
- aucun minLength / maxLength / minimum / maximum / oneOf / not ;
- minItems uniquement 0 ou 1 ;
- regex simples (pas de lookahead, de backreference, de \\b).
Les contraintes que le schéma ne peut pas exprimer (justification non vide,
montants cohérents…) sont vérifiées en Python : la sortie structurée garantit
la FORME, jamais le fond.

Montants : du texte « 1234.56 » (jamais un nombre JSON, qui deviendrait un
float). debit / credit sont positifs ou nuls ; le montant d'un reclassement est
un SOLDE signé (débit − crédit).
"""

import re
from dataclasses import dataclass
from decimal import Decimal

from controle_financier.montants import MontantIllisible, lire_montant

MAX_OPERATIONS = 20        # par proposition (garde-fou G6)
MAX_PARTS_VENTILATION = 10

_COMPTE = {"type": "string", "pattern": "^\\d{2}[0-9A-Za-z]*$"}
_MONTANT_POSITIF = {"type": "string", "pattern": "^\\d+\\.\\d{2}$"}
_MONTANT_SIGNE = {"type": "string", "pattern": "^-?\\d+\\.\\d{2}$"}
_TEXTE = {"type": "string"}

# Description courte : un champ qui demanderait un raisonnement détaillé peut provoquer
# un refus « reasoning_extraction » (documentation, sortie structurée). On demande donc
# une explication brève qui cite la preuve, rien de plus.
_JUSTIFICATION = {
    "type": "string",
    "description": "Explication courte (une ou deux phrases) qui cite l'indice trouvé dans la preuve.",
}


def _objet(proprietes: dict) -> dict:
    """Objet strict : tous les champs obligatoires, aucun champ en plus."""
    return {
        "type": "object",
        "additionalProperties": False,
        "required": list(proprietes),
        "properties": proprietes,
    }


_PREUVE = _objet({"ligne": {"type": "integer"}, "numero_compte": _COMPTE, "libelle": _TEXTE})

_VENTILER = _objet({
    "type": {"type": "string", "const": "ventiler"},
    "anomalie": _TEXTE,                       # identifiant stable de l'anomalie traitée
    "compte_source": _COMPTE,
    "repartition": {
        "type": "array", "minItems": 1,
        "items": _objet({"compte": _COMPTE, "debit": _MONTANT_POSITIF, "credit": _MONTANT_POSITIF}),
    },
    "preuves": {"type": "array", "minItems": 1, "items": _PREUVE},
    "justification": _JUSTIFICATION,
})

_RECLASSER = _objet({
    "type": {"type": "string", "const": "reclasser"},
    "anomalie": _TEXTE,
    "compte_source": _COMPTE,
    "compte_cible": _COMPTE,
    "montant": _MONTANT_SIGNE,                # solde du compte source (débit − crédit)
    "preuves": {"type": "array", "minItems": 1, "items": _PREUVE},
    "justification": _JUSTIFICATION,
})

SCHEMA_PROPOSITION: dict = _objet({
    "operations": {"type": "array", "items": {"anyOf": [_VENTILER, _RECLASSER]}},
    "anomalies_resolues_attendues": {"type": "array", "items": _TEXTE},
    "questions": {"type": "array", "items": _objet({"anomalie": _TEXTE, "question": _TEXTE})},
})


# Schémas de réponse des autres rôles (mêmes limites que SCHEMA_PROPOSITION).
_COURT = {"type": "string", "description": "Une ou deux phrases."}

SCHEMAS_PAR_ROLE = {
    "analyste": _objet({
        "hypotheses": {"type": "array", "items": _objet({
            "anomalie": {"type": "string"},
            "hypothese": _COURT,
            "ligne_indice": {"type": "integer"},
            "confiance": {"type": "string", "enum": ["faible", "moyenne", "forte"]},
        })},
        "questions": {"type": "array", "items": _objet({"anomalie": {"type": "string"}, "question": _COURT})},
    }),
    "correcteur": SCHEMA_PROPOSITION,
    "coherence": _objet({
        "avis": {"type": "string", "enum": ["conforme", "non_conforme"]},
        "motif": _COURT,
    }),
    "rapporteur": _objet({"synthese": {"type": "string", "description": "Synthèse en français, cinq phrases au plus."}}),
}


# ---------------------------------------------------------------------------
# Objets Python
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Preuve:
    ligne: int
    numero_compte: str
    libelle: str


@dataclass(frozen=True)
class Part:
    compte: str
    debit: Decimal
    credit: Decimal


@dataclass(frozen=True)
class Ventiler:
    anomalie: str
    compte_source: str
    repartition: tuple[Part, ...]
    preuves: tuple[Preuve, ...]
    justification: str


@dataclass(frozen=True)
class Reclasser:
    anomalie: str
    compte_source: str
    compte_cible: str
    montant: Decimal
    preuves: tuple[Preuve, ...]
    justification: str


@dataclass(frozen=True)
class Question:
    anomalie: str
    question: str


@dataclass(frozen=True)
class Proposition:
    operations: tuple[Ventiler | Reclasser, ...]
    anomalies_resolues_attendues: tuple[str, ...]
    questions: tuple[Question, ...]


# ---------------------------------------------------------------------------
# Validation : mini-validateur du sous-ensemble de JSON Schema utilisé ici
# ---------------------------------------------------------------------------

_TYPES = {"object": dict, "array": list, "string": str, "integer": int}


def _normaliser(valeur):
    """Forme de comparaison d'une valeur d'enum / const : sans casse, sans espaces autour."""
    return valeur.strip().lower() if isinstance(valeur, str) else valeur


def normaliser_enums(valeur, schema: dict):
    """SEUL endroit où la casse des enum est traitée (règle du lot 2) : la documentation
    (sortie structurée, « Invalid outputs ») indique que la CASSE des valeurs enum n'est
    pas garantie. Renvoie une COPIE où chaque valeur d'enum / const reconnue, quelle que
    soit sa casse et avec ou sans espaces autour, est remplacée par sa forme canonique
    (« Ventiler » → « ventiler »). Une valeur inconnue (« Supprimer ») reste telle quelle :
    la validation la refuse ensuite. Le reste n'est pas modifié. Toutes les validations
    (lire_proposition, valider_strictement) s'appliquent APRÈS cette normalisation."""
    if "anyOf" in schema:
        if isinstance(valeur, dict):
            type_op = _normaliser(valeur.get("type"))
            for branche in schema["anyOf"]:
                if _normaliser(branche.get("properties", {}).get("type", {}).get("const")) == type_op:
                    return normaliser_enums(valeur, branche)
        return valeur
    if isinstance(valeur, str) and ("enum" in schema or "const" in schema):
        autorisees = schema.get("enum", [schema.get("const")])
        return next((v for v in autorisees if _normaliser(v) == _normaliser(valeur)), valeur)
    if isinstance(valeur, dict) and "properties" in schema:
        return {k: normaliser_enums(v, schema["properties"][k]) if k in schema["properties"] else v
                for k, v in valeur.items()}
    if isinstance(valeur, list) and "items" in schema:
        return [normaliser_enums(v, schema["items"]) for v in valeur]
    return valeur


def _valider(valeur, schema: dict, chemin: str) -> list[str]:
    """Erreurs de forme (liste vide si conforme). minItems n'est PAS contrôlé ici :
    les listes vides sont traitées par les garde-fous (G6 pour la répartition,
    G9 pour les preuves), avec un motif précis."""
    if "anyOf" in schema:
        type_op = valeur.get("type") if isinstance(valeur, dict) else None
        if type_op in ("ventiler", "reclasser"):
            branche = _VENTILER if type_op == "ventiler" else _RECLASSER
            return _valider(valeur, branche, chemin)
        return [f"{chemin} : opération de type « {valeur.get('type') if isinstance(valeur, dict) else valeur} » "
                "inconnue (seules « ventiler » et « reclasser » existent)"]
    attendu = _TYPES[schema["type"]]
    if not isinstance(valeur, attendu) or (attendu is int and isinstance(valeur, bool)):
        return [f"{chemin} : {schema['type']} attendu"]
    if "const" in schema and valeur != schema["const"]:
        return [f"{chemin} : « {schema['const']} » attendu"]
    if "pattern" in schema and not re.fullmatch(schema["pattern"].strip("^$"), valeur):
        return [f"{chemin} : « {valeur} » ne respecte pas le format {schema['pattern']}"]
    erreurs: list[str] = []
    if attendu is dict:
        for cle in valeur:
            if cle not in schema["properties"]:
                erreurs.append(f"{chemin} : champ « {cle} » non autorisé")
        for cle in schema["required"]:
            if cle not in valeur:
                erreurs.append(f"{chemin} : champ « {cle} » manquant")
            else:
                erreurs.extend(_valider(valeur[cle], schema["properties"][cle], f"{chemin}.{cle}"))
    if attendu is list:
        for i, element in enumerate(valeur):
            erreurs.extend(_valider(element, schema["items"], f"{chemin}[{i}]"))
    return erreurs


def valider_strictement(valeur, schema: dict, chemin: str = "reponse") -> list[str]:
    """Validation COMPLÈTE d'une valeur selon un schéma du sous-ensemble utilisé ici, comme
    la sortie structurée de l'API la garantirait : types, const, enum, pattern, champs
    obligatoires, aucun champ en plus, minItems, anyOf. Sert à l'agent manuel, dont la
    réponse est écrite à la main et n'a donc AUCUNE garantie de forme. La valeur doit
    déjà être passée par normaliser_enums : enum et const sont ici comparés EXACTEMENT."""
    if "anyOf" in schema:
        essais = [valider_strictement(valeur, branche, chemin) for branche in schema["anyOf"]]
        if any(not e for e in essais):
            return []
        type_op = valeur.get("type") if isinstance(valeur, dict) else None
        for branche, erreurs in zip(schema["anyOf"], essais):
            if type_op is not None and branche.get("properties", {}).get("type", {}).get("const") == type_op:
                return erreurs
        return [f"{chemin} : ne correspond à aucune des formes autorisées"]
    attendu = _TYPES[schema["type"]]
    if not isinstance(valeur, attendu) or (attendu is int and isinstance(valeur, bool)):
        return [f"{chemin} : {schema['type']} attendu"]
    if "const" in schema and valeur != schema["const"]:
        return [f"{chemin} : « {schema['const']} » attendu"]
    if "enum" in schema and valeur not in schema["enum"]:
        return [f"{chemin} : « {valeur} » n'est pas une valeur autorisée ({', '.join(schema['enum'])})"]
    if "pattern" in schema and not re.fullmatch(schema["pattern"].strip("^$"), valeur):
        return [f"{chemin} : « {valeur} » ne respecte pas le format {schema['pattern']}"]
    erreurs: list[str] = []
    if attendu is dict:
        erreurs += [f"{chemin} : champ « {c} » non autorisé" for c in valeur if c not in schema["properties"]]
        for cle in schema["required"]:
            if cle not in valeur:
                erreurs.append(f"{chemin} : champ « {cle} » manquant")
            else:
                erreurs.extend(valider_strictement(valeur[cle], schema["properties"][cle], f"{chemin}.{cle}"))
    if attendu is list:
        if len(valeur) < schema.get("minItems", 0):
            erreurs.append(f"{chemin} : au moins {schema['minItems']} élément(s) attendu(s)")
        for i, element in enumerate(valeur):
            erreurs.extend(valider_strictement(element, schema["items"], f"{chemin}[{i}]"))
    return erreurs


def _montant(texte: str) -> Decimal:
    return lire_montant(texte)   # le motif a déjà validé la forme « 1234.56 »


def lire_proposition(donnees) -> tuple[Proposition | None, list[str]]:
    """Normalise les enum, valide la forme (schéma) et convertit en objets.
    Renvoie (proposition, erreurs de forme)."""
    donnees = normaliser_enums(donnees, SCHEMA_PROPOSITION)
    erreurs = _valider(donnees, SCHEMA_PROPOSITION, "proposition")
    if erreurs:
        return None, erreurs
    operations = []
    try:
        for op in donnees["operations"]:
            preuves = tuple(Preuve(p["ligne"], p["numero_compte"], p["libelle"]) for p in op["preuves"])
            if op["type"] == "ventiler":                # déjà normalisé : « Ventiler » → « ventiler »
                operations.append(Ventiler(
                    op["anomalie"], op["compte_source"],
                    tuple(Part(p["compte"], _montant(p["debit"]), _montant(p["credit"])) for p in op["repartition"]),
                    preuves, op["justification"],
                ))
            else:
                operations.append(Reclasser(
                    op["anomalie"], op["compte_source"], op["compte_cible"],
                    _montant(op["montant"]), preuves, op["justification"],
                ))
    except MontantIllisible as erreur:   # ne devrait pas arriver après le motif : défense en profondeur
        return None, [f"proposition : montant illisible ({erreur})"]
    return Proposition(
        tuple(operations),
        tuple(donnees["anomalies_resolues_attendues"]),
        tuple(Question(q["anomalie"], q["question"]) for q in donnees["questions"]),
    ), []
