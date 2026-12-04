"""Diagnostic (étape 3, lot D) : règles lues dans config/diagnostic.toml, moteur déterministe.

Le diagnostic ne produit que des « points d'attention » et des « pistes ». Aucune IA :
chaque règle compare un ou plusieurs indicateurs à un seuil.

- Indicateurs : les ratios (ratios.CODES_RATIOS) et, en euros, fr, bfre, bfrhe, bfr,
  tresorerie_nette (trésorerie active − trésorerie passive).
- Mesure d'une condition (lot C2) : « valeur » (par défaut), « variation » (N − N−1, dans
  l'unité de l'indicateur, en points pour un %) ou « variation_pct » ((N − N−1) ÷ N−1 × 100).
  Les mesures d'évolution lisent la comparaison N / N−1 (comparaison.py) et acceptent aussi
  le chiffre d'affaires, la CAF et les SIG (INDICATEURS_RESULTAT). Une règle d'évolution est
  « non évaluée », avec le motif, sans balance N−1, si la comparaison n'est pas calculée, si
  une valeur manque, ou, pour variation_pct, si la valeur N−1 est négative ou nulle.
- Une règle se déclenche si TOUTES ses conditions sont vraies. L'opérateur (<, <=, >, >=)
  décide si l'égalité avec le seuil déclenche la règle.
- La comparaison porte sur la valeur ARRONDIE à 2 décimales (ROUND_HALF_UP), celle qui est
  affichée : la valeur et le seuil cités dans le constat restent cohérents.
- Un indicateur à null (ratio non calculable) : la règle va dans « regles_non_evaluees »,
  avec le motif. Rien n'est ignoré sans le dire.
- Rien n'est évalué (calcule = False, avec une raison) si une anomalie bloquante existe ou
  si les ratios ou le bilan ne sont pas calculés.
- Fichier de règles invalide (indicateur ou opérateur inconnu, seuil non décimal, texte
  interdit…) : CONFIG_INVALIDE, bloquante.

Vocabulaire : aucun texte du fichier ne contient d'injonction (« il faut », « doit »…), de
promesse (« garanti », « certainement ») ni de jugement de légalité (MOTS_INTERDITS).
"""

import hashlib
import re
import string
import tomllib
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path

from controle_financier.anomalies import Anomalie, Gravite, creer_anomalie
from controle_financier.bilan import BilanFonctionnel
from controle_financier.comparaison import LigneComparaison, ResultatComparaison
from controle_financier.montants import arrondir_centime, montant_en_texte
from controle_financier.ratios import CODES_RATIOS, UNITES_RATIOS, ResultatRatios

DIAGNOSTIC_PAR_DEFAUT = Path(__file__).resolve().parents[2] / "config" / "diagnostic.toml"
INDICATEURS_BILAN = ("fr", "bfre", "bfrhe", "bfr", "tresorerie_nette")
UNITES = UNITES_RATIOS | {code: "€" for code in INDICATEURS_BILAN}
OPERATEURS = {
    "<": lambda v, s: v < s,
    "<=": lambda v, s: v <= s,
    ">": lambda v, s: v > s,
    ">=": lambda v, s: v >= s,
}
# Indicateurs utilisables seulement avec une mesure d'évolution (codes de comparaison.py et des SIG
# de config/plan_sig.toml ; un code absent de la comparaison rend la règle « non évaluée »).
INDICATEURS_RESULTAT = (
    "chiffre_affaires", "caf", "marge_commerciale", "production_exercice", "valeur_ajoutee",
    "excedent_brut_exploitation", "resultat_exploitation", "resultat_financier",
    "resultat_courant_avant_impot", "resultat_exceptionnel", "resultat_net",
)
UNITES_EVOLUTION = UNITES | {code: "€" for code in INDICATEURS_RESULTAT}
MESURES = ("valeur", "variation", "variation_pct")
CATEGORIES_EVOLUTION = ("chiffre_affaires", "sig", "caf", "bilan_indicateur", "ratio")
SOLIDITES = ("forte", "moyenne", "fragile")
PERIMETRES = ("un_seul_exercice", "un_ou_deux_exercices")
_FORME_CODE = re.compile(r"[A-Z][A-Z0-9_]*")
MOTS_INTERDITS = (
    r"\bil faut\b", r"\bvous devez\b", r"\bdoi(?:t|vent)\b", r"recommand", r"conseil",
    r"\bcertainement\b", r"garanti", r"l[ée]gal", r"illicite", r"infraction", r"sanction",
)
_INTERDITS = re.compile("|".join(MOTS_INTERDITS), re.IGNORECASE)
_AFFICHAGE_UNITE = {"%": "%", "années": "ans", "jours": "jours", "€": "€", "points": "points"}


def mots_interdits(texte: str) -> list[str]:
    """Liste des expressions interdites trouvées dans le texte (vide si aucune)."""
    return [m.group(0) for m in _INTERDITS.finditer(texte)]


# ---------------------------------------------------------------------------
# Fichier de règles
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Condition:
    indicateur: str
    operateur: str
    seuil: Decimal
    mesure: str = "valeur"

    @property
    def nom(self) -> str:
        """Nom dans les textes : « taux_ebe », « variation_taux_marge_commerciale »…"""
        return self.indicateur if self.mesure == "valeur" else f"{self.mesure}_{self.indicateur}"


@dataclass(frozen=True)
class Regle:
    code: str
    libelle: str
    solidite: str
    justification: str
    conditions: tuple[Condition, ...]
    constat: str
    piste: str


@dataclass(frozen=True)
class ReglesDiagnostic:
    version: str
    perimetre: str
    avertissement: str
    sha256: str
    regles: tuple[Regle, ...]


@dataclass(frozen=True)
class ResultatRegles:
    regles: ReglesDiagnostic | None
    anomalies: tuple[Anomalie, ...]


def _invalide(message: str) -> Anomalie:
    return creer_anomalie("CONFIG_INVALIDE", f"Règles du diagnostic : {message}")


def _texte(brut, cle: str, ou: str, erreurs: list[Anomalie]) -> str:
    valeur = brut.get(cle)
    if not isinstance(valeur, str) or not valeur.strip():
        erreurs.append(_invalide(f"{ou} : « {cle} » doit être un texte non vide."))
        return ""
    trouves = mots_interdits(valeur)
    if trouves:
        erreurs.append(_invalide(
            f"{ou} : « {cle} » contient un terme interdit ({', '.join(trouves)}). Le diagnostic décrit "
            "des points d'attention et des pistes, sans injonction, promesse ni jugement de légalité."
        ))
    return valeur


def charger_regles(chemin: str | Path = DIAGNOSTIC_PAR_DEFAUT) -> ResultatRegles:
    """Lit et valide le fichier de règles. Règles None si la moindre anomalie est trouvée."""
    chemin = Path(chemin)
    try:
        octets = chemin.read_bytes()
        donnees = tomllib.loads(octets.decode("utf-8"))
    except OSError as erreur:
        return ResultatRegles(None, (_invalide(f"impossible d'ouvrir « {chemin} » ({erreur.strerror})."),))
    except (UnicodeDecodeError, tomllib.TOMLDecodeError) as erreur:
        return ResultatRegles(None, (_invalide(f"« {chemin.name} » n'est pas un TOML UTF-8 valide : {erreur}."),))

    erreurs: list[Anomalie] = []
    version = _texte(donnees, "version_diagnostic", "en-tête", erreurs)
    avertissement = _texte(donnees, "avertissement", "en-tête", erreurs)
    perimetre = donnees.get("perimetre")
    if perimetre not in PERIMETRES:
        erreurs.append(_invalide(f"perimetre = « {perimetre} » inconnu (attendu : {', '.join(PERIMETRES)})."))

    regles_brutes = donnees.get("regles")
    if not isinstance(regles_brutes, list) or not regles_brutes:
        erreurs.append(_invalide("le fichier doit contenir au moins une règle ([[regles]])."))
        regles_brutes = []

    regles: list[Regle] = []
    codes_vus: set[str] = set()
    for i, r in enumerate(regles_brutes, start=1):
        code = r.get("code")
        ou = f"règle « {code} »" if isinstance(code, str) else f"règle n° {i}"
        if not isinstance(code, str) or not _FORME_CODE.fullmatch(code):
            erreurs.append(_invalide(f"{ou} : le code doit être en majuscules, chiffres et _."))
        elif code in codes_vus:
            erreurs.append(_invalide(f"{ou} : code défini deux fois."))
        codes_vus.add(code)
        solidite = r.get("solidite")
        if solidite not in SOLIDITES:
            erreurs.append(_invalide(f"{ou} : solidite = « {solidite} » inconnue (attendu : {', '.join(SOLIDITES)})."))

        conditions: list[Condition] = []
        brutes = r.get("conditions")
        if not isinstance(brutes, list) or not brutes:
            erreurs.append(_invalide(f"{ou} : « conditions » doit être une liste non vide."))
            brutes = []
        for c in brutes:
            indicateur, operateur, seuil = c.get("indicateur"), c.get("operateur"), c.get("seuil")
            mesure = c.get("mesure", "valeur")
            if mesure not in MESURES:
                erreurs.append(_invalide(f"{ou} : mesure « {mesure} » inconnue (attendu : {', '.join(MESURES)})."))
            if indicateur not in (UNITES if mesure == "valeur" else UNITES_EVOLUTION):
                erreurs.append(_invalide(f"{ou} : indicateur « {indicateur} » inconnu"
                                         + (" pour la mesure « valeur »." if indicateur in UNITES_EVOLUTION else ".")))
            if operateur not in OPERATEURS:
                erreurs.append(_invalide(f"{ou} : opérateur « {operateur} » inconnu (attendu : {', '.join(OPERATEURS)})."))
            try:
                valeur_seuil = Decimal(seuil) if isinstance(seuil, str) else None
            except InvalidOperation:
                valeur_seuil = None
            if valeur_seuil is None or not valeur_seuil.is_finite():
                erreurs.append(_invalide(f'{ou} : le seuil « {seuil} » doit être un texte décimal, ex. "60".'))
            condition = Condition(indicateur, operateur, valeur_seuil, mesure)
            if condition.nom in [x.nom for x in conditions]:
                erreurs.append(_invalide(f"{ou} : l'indicateur « {indicateur} » figure dans deux conditions "
                                         "avec la même mesure."))
            conditions.append(condition)

        textes = {cle: _texte(r, cle, ou, erreurs) for cle in ("libelle", "justification", "constat", "piste")}
        permis = {c.nom for c in conditions} | {f"seuil_{c.nom}" for c in conditions}
        permis |= {f"{x}_{c.indicateur}" for c in conditions if c.mesure != "valeur" for x in ("n", "n_1")}
        for cle in ("constat", "piste"):
            try:
                champs = {nom for _, nom, _, _ in string.Formatter().parse(textes[cle]) if nom is not None}
            except ValueError:
                erreurs.append(_invalide(f"{ou} : « {cle} » contient une accolade mal fermée."))
                continue
            for nom in sorted(champs - permis):
                erreurs.append(_invalide(
                    f"{ou} : « {cle} » cite {{{nom}}}, qui n'est ni un indicateur ni un seuil de la règle."))
        regles.append(Regle(code, textes["libelle"], solidite, textes["justification"], tuple(conditions),
                            textes["constat"], textes["piste"]))

    if erreurs:
        return ResultatRegles(None, tuple(erreurs))
    return ResultatRegles(
        ReglesDiagnostic(version, perimetre, avertissement, hashlib.sha256(octets).hexdigest(), tuple(regles)), ())


# ---------------------------------------------------------------------------
# Évaluation
# ---------------------------------------------------------------------------


def nombre_en_texte(valeur: Decimal, unite: str, decimales: bool = True) -> str:
    """« 33 800,00 € », « 65,24 % », « 2,07 ans », « 60 jours » (seuil : decimales=False)."""
    texte = montant_en_texte(valeur) if decimales else format(valeur.normalize(), "f")
    signe, texte = ("-", texte[1:]) if texte.startswith("-") else ("", texte)
    entier, _, fraction = texte.partition(".")
    groupes = []
    while len(entier) > 3:
        groupes.insert(0, entier[-3:])
        entier = entier[:-3]
    groupes.insert(0, entier)
    nombre = signe + " ".join(groupes) + ("," + fraction if fraction else "")
    return f"{nombre} {_AFFICHAGE_UNITE[unite]}"


@dataclass(frozen=True)
class ConditionEvaluee:
    indicateur: str
    valeur: Decimal                  # valeur arrondie (affichée) de la mesure
    operateur: str
    seuil: Decimal
    unite: str                       # unité de la mesure (points pour la variation d'un %)
    mesure: str = "valeur"
    n: Decimal | None = None         # valeurs N et N−1 (mesures d'évolution seulement)
    n_1: Decimal | None = None


@dataclass(frozen=True)
class PointAttention:
    regle: str
    libelle: str
    solidite: str
    conditions: tuple[ConditionEvaluee, ...]
    constat: str
    piste: str


@dataclass(frozen=True)
class RegleNonEvaluee:
    regle: str
    indicateurs: tuple[str, ...]     # indicateurs à null
    motif: str


@dataclass(frozen=True)
class Diagnostic:
    calcule: bool
    raison: str | None               # None si calculé ; sinon anomalie_bloquante, bilan_non_calcule, ratios_non_calcules
    regles: ReglesDiagnostic
    points_attention: tuple[PointAttention, ...] | None
    regles_non_evaluees: tuple[RegleNonEvaluee, ...] | None

    def vers_dict(self) -> dict | None:
        """Forme JSON (montants en texte, 2 décimales) ; None si rien n'est évalué."""
        if not self.calcule:
            return None
        return {
            "perimetre": self.regles.perimetre,
            "reference_sectorielle": None,
            "avertissement": self.regles.avertissement,
            "version_diagnostic": self.regles.version,
            "sha256_regles": self.regles.sha256,
            "points_attention": [
                {
                    "regle": p.regle,
                    "libelle": p.libelle,
                    "solidite": p.solidite,
                    "conditions": [
                        {"indicateur": c.indicateur, "mesure": c.mesure, "valeur": montant_en_texte(c.valeur),
                         "operateur": c.operateur, "seuil": montant_en_texte(c.seuil), "unite": c.unite}
                        for c in p.conditions
                    ],
                    "constat": p.constat,
                    "piste": p.piste,
                }
                for p in self.points_attention
            ],
            "regles_non_evaluees": [
                {"regle": r.regle, "indicateurs": list(r.indicateurs), "motif": r.motif}
                for r in self.regles_non_evaluees
            ],
        }


def indicateurs(bilan: BilanFonctionnel, ratios: ResultatRatios) -> dict[str, Decimal | None]:
    """Valeurs ARRONDIES à 2 décimales de tous les indicateurs (None si non calculable)."""
    valeurs = {
        "fr": bilan.fr, "bfre": bilan.bfre, "bfrhe": bilan.bfrhe, "bfr": bilan.bfr,
        "tresorerie_nette": bilan.tresorerie_nette_tresorerie,
    }
    resultat = {code: arrondir_centime(v) for code, v in valeurs.items()}
    resultat.update({code: ratios.ratios[code].valeur_arrondie for code in CODES_RATIOS})
    return resultat


def _lignes_evolution(comparaison: ResultatComparaison) -> dict[str, LigneComparaison]:
    return {x.code: x for x in comparaison.lignes if x.categorie in CATEGORIES_EVOLUTION}


def _evaluer_condition(
    c: Condition, valeurs: dict[str, Decimal | None], comparaison: ResultatComparaison | None,
) -> tuple[ConditionEvaluee | None, str | None]:
    """(condition évaluée, None) ou (None, motif de non-évaluation)."""
    if c.mesure == "valeur":
        valeur = valeurs[c.indicateur]
        if valeur is None:
            return None, "indicateur non calculable : dénominateur nul ou négatif"
        return ConditionEvaluee(c.indicateur, valeur, c.operateur, c.seuil, UNITES[c.indicateur]), None
    if comparaison is None:
        return None, "aucune balance de l'exercice précédent (N−1) fournie"
    if not comparaison.calculee:
        return None, f"comparaison N / N−1 non calculée ({comparaison.raison})"
    ligne = _lignes_evolution(comparaison).get(c.indicateur)
    if ligne is None or ligne.variation is None:
        return None, "valeur N ou N−1 absente"
    if c.mesure == "variation_pct":
        if ligne.n_1 <= 0:
            return None, (f"variation en % non interprétable : valeur N−1 négative ou nulle "
                          f"({nombre_en_texte(ligne.n_1, UNITES_EVOLUTION[c.indicateur])})")
        valeur, unite = arrondir_centime(ligne.variation_pct), "%"
    else:
        valeur, unite = arrondir_centime(ligne.variation), ligne.unite_variation
    return ConditionEvaluee(c.indicateur, valeur, c.operateur, c.seuil, unite, c.mesure, ligne.n, ligne.n_1), None


def evaluer_diagnostic(
    regles: ReglesDiagnostic,
    bilan: BilanFonctionnel,
    ratios: ResultatRatios,
    anomalies_precedentes: tuple[Anomalie, ...] = (),
    comparaison: ResultatComparaison | None = None,
) -> Diagnostic:
    toutes = tuple(anomalies_precedentes) + bilan.anomalies + ratios.anomalies
    if any(a.gravite is Gravite.BLOQUANTE for a in toutes):
        return Diagnostic(False, "anomalie_bloquante", regles, None, None)
    if not bilan.calcule:
        return Diagnostic(False, "bilan_non_calcule", regles, None, None)
    if not ratios.calcule:
        return Diagnostic(False, "ratios_non_calcules", regles, None, None)

    valeurs = indicateurs(bilan, ratios)
    points: list[PointAttention] = []
    non_evaluees: list[RegleNonEvaluee] = []
    for regle in regles.regles:
        evaluees = [(c, *_evaluer_condition(c, valeurs, comparaison)) for c in regle.conditions]
        manquants = tuple(c.indicateur for c, ev, _ in evaluees if ev is None)
        if manquants:
            if all(c.mesure == "valeur" for c, ev, _ in evaluees if ev is None):
                motif = f"Indicateur non calculable ({', '.join(manquants)}) : dénominateur nul ou négatif."
            else:
                motifs = list(dict.fromkeys(m for _, ev, m in evaluees if ev is None))
                motif = f"Non évaluée ({', '.join(manquants)}) : {' ; '.join(motifs)}."
            non_evaluees.append(RegleNonEvaluee(regle.code, manquants, motif))
            continue
        conditions = tuple(ev for _, ev, _ in evaluees)
        if not all(OPERATEURS[c.operateur](c.valeur, c.seuil) for c in conditions):
            continue
        champs = {}
        for c, ev, _ in evaluees:
            champs[c.nom] = nombre_en_texte(ev.valeur, ev.unite)
            champs[f"seuil_{c.nom}"] = nombre_en_texte(ev.seuil, ev.unite, decimales=False)
            if c.mesure != "valeur":
                champs[f"n_{c.indicateur}"] = nombre_en_texte(ev.n, UNITES_EVOLUTION[c.indicateur])
                champs[f"n_1_{c.indicateur}"] = nombre_en_texte(ev.n_1, UNITES_EVOLUTION[c.indicateur])
        points.append(PointAttention(
            regle.code, regle.libelle, regle.solidite, conditions,
            regle.constat.format(**champs), regle.piste.format(**champs),
        ))
    return Diagnostic(True, None, regles, tuple(points), tuple(non_evaluees))
