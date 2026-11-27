"""Garde-fous G1 à G9 et évaluation complète d'une proposition de correction.

Python seul juge. Une proposition est REFUSÉE dès qu'un garde-fou produit un
motif, et TOUS les motifs d'un essai sont listés (pas seulement le premier).

| G  | Garde-fou                         | Vérifié                                   |
|----|-----------------------------------|-------------------------------------------|
| G1 | Configuration intouchable         | empreinte SHA-256 du TOML avant = après   |
| G2 | Prévision des anomalies résolues  | déclarées = réellement disparues (2 sens) |
| G3 | Totaux débit et crédit            | inchangés, sans tolérance                 |
| G4 | Périmètre                         | anomalie autorisée, type, source, cibles, |
|    |                                   | même classe, montants = ceux de la source |
| G5 | Fichier source                    | jamais écrit ; empreinte avant = après    |
| G6 | Forme                             | schéma strict, textes non vides, limites  |
| G7 | Résultat net                      | classe 7 − classe 6 inchangé, sans        |
|    |                                   | tolérance ; contrôle croisé non « non     |
|    |                                   | conforme » après correction               |
| G8 | Aucune modification non déclarée  | copie relue = source + opérations, et     |
|    |                                   | libellé imposé pour toute création        |
| G9 | Preuve                            | ≥ 1 preuve, chacune = une ligne existante |
|    |                                   | (n° de ligne, compte et libellé exacts)   |
"""

import hashlib
from collections import Counter
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path

from controle_financier.balance import Balance, lire_balance
from controle_financier.configuration import Configuration, charger_configuration
from controle_financier.controles import produits_moins_charges
from controle_financier.correction.application import (
    LIBELLE_CREATION,
    ErreurApplication,
    Ligne,
    Modification,
    appliquer,
    ecrire_copie,
)
from controle_financier.correction.schema import (
    MAX_OPERATIONS,
    MAX_PARTS_VENTILATION,
    Proposition,
    Reclasser,
    Ventiler,
    lire_proposition,
)
from controle_financier.montants import montant_en_texte
from controle_financier.diagnostic import DIAGNOSTIC_PAR_DEFAUT
from controle_financier.sortie import analyser

ZERO = Decimal("0")


@dataclass(frozen=True)
class Motif:
    garde_fou: str            # "G1" … "G9"
    code: str                 # code stable du motif
    message: str              # en français, dit quoi corriger
    operation: int | None = None

    def vers_dict(self) -> dict:
        return {"garde_fou": self.garde_fou, "code": self.code, "operation": self.operation, "message": self.message}


@dataclass(frozen=True)
class ResultatEvaluation:
    statut: str                                   # "acceptee" | "refusee" | "questions_seulement"
    motifs: tuple[Motif, ...]
    copie: Path | None
    modifications: tuple[Modification, ...]
    controle_avant: dict
    controle_apres: dict | None
    anomalies_disparues: tuple[str, ...] = ()
    anomalies_apparues: tuple[str, ...] = ()
    proposition: Proposition | None = field(default=None, compare=False)

    @property
    def acceptee(self) -> bool:
        return self.statut == "acceptee"


def empreinte(chemin: Path) -> str | None:
    try:
        return hashlib.sha256(Path(chemin).read_bytes()).hexdigest()
    except OSError:
        return None


def _lignes(balance: Balance) -> list[Ligne]:
    return [Ligne(l.numero_compte, l.libelle, l.debit, l.credit) for l in balance.lignes]


def _totaux(lignes) -> tuple[Decimal, Decimal]:
    return sum((l.debit for l in lignes), ZERO), sum((l.credit for l in lignes), ZERO)


# ---------------------------------------------------------------------------
# Garde-fous (fonctions séparées : chacune est testée seule)
# ---------------------------------------------------------------------------


def verifier_g1(empreinte_avant: str | None, chemin_config: Path) -> list[Motif]:
    if empreinte_avant is None or empreinte(chemin_config) != empreinte_avant:
        return [Motif("G1", "CONFIGURATION_MODIFIEE",
                      "Le fichier de configuration a changé pendant l'essai (empreinte SHA-256 différente). "
                      "Aucun agent ne peut modifier la configuration : essai refusé.")]
    return []


def verifier_g1_regles(empreinte_avant: str | None, chemin_diagnostic: Path) -> list[Motif]:
    """G1 étendu au fichier des règles du diagnostic : lui non plus ne change pas pendant un essai."""
    if empreinte_avant is None or empreinte(chemin_diagnostic) != empreinte_avant:
        return [Motif("G1", "REGLES_DIAGNOSTIC_MODIFIEES",
                      "Le fichier des règles du diagnostic a changé pendant l'essai (empreinte SHA-256 différente) "
                      "ou est absent. Aucun agent ne peut le modifier : essai refusé.")]
    return []


def verifier_g2_avant(proposition: Proposition, ids_avant: set[str]) -> list[Motif]:
    return [
        Motif("G2", "ANOMALIE_DECLAREE_INCONNUE",
              f"anomalies_resolues_attendues cite « {i} », qui n'existe pas dans le contrôle avant correction.")
        for i in proposition.anomalies_resolues_attendues if i not in ids_avant
    ]


def verifier_g2_apres(declarees: tuple[str, ...], ids_avant: set[str], ids_apres: set[str]) -> list[Motif]:
    disparues = ids_avant - ids_apres
    declarees_connues = set(declarees) & ids_avant
    motifs = [
        Motif("G2", "ANOMALIE_DECLAREE_NON_RESOLUE",
              f"L'anomalie « {i} » était annoncée comme résolue, mais elle est toujours présente après recontrôle.")
        for i in sorted(declarees_connues - disparues)
    ]
    motifs += [
        Motif("G2", "ANOMALIE_DISPARUE_NON_DECLAREE",
              f"L'anomalie « {i} » a disparu après correction sans avoir été annoncée dans "
              "anomalies_resolues_attendues : disparition inexpliquée, essai refusé.")
        for i in sorted(disparues - declarees_connues)
    ]
    return motifs


def verifier_g3(lignes_avant, lignes_apres) -> list[Motif]:
    (d1, c1), (d2, c2) = _totaux(lignes_avant), _totaux(lignes_apres)
    motifs = []
    if d1 != d2:
        motifs.append(Motif("G3", "TOTAL_DEBIT_MODIFIE",
                            f"Total des débits modifié : {montant_en_texte(d1)} avant, {montant_en_texte(d2)} après "
                            f"(écart {montant_en_texte(d2 - d1)}). Une correction ne change jamais les totaux."))
    if c1 != c2:
        motifs.append(Motif("G3", "TOTAL_CREDIT_MODIFIE",
                            f"Total des crédits modifié : {montant_en_texte(c1)} avant, {montant_en_texte(c2)} après "
                            f"(écart {montant_en_texte(c2 - c1)}). Une correction ne change jamais les totaux."))
    return motifs


def verifier_g4(proposition: Proposition, anomalies_avant: dict[str, dict], lignes: list[Ligne]) -> list[Motif]:
    """Périmètre de chaque opération. anomalies_avant : identifiant → anomalie JSON (avec action_suggeree)."""
    motifs: list[Motif] = []
    comptes = Counter(l.numero_compte for l in lignes)
    par_compte = {l.numero_compte: l for l in lignes}
    anomalies_vues: set[str] = set()
    comptes_touches: Counter = Counter()

    for i, op in enumerate(proposition.operations):
        def motif(code, message):
            motifs.append(Motif("G4", code, f"Opération {i} : {message}", i))

        attendu = "VENTILER" if isinstance(op, Ventiler) else "RECLASSER"
        anomalie = anomalies_avant.get(op.anomalie)
        if anomalie is None:
            motif("ANOMALIE_INCONNUE", f"l'anomalie « {op.anomalie} » n'existe pas dans le contrôle avant correction.")
            cibles: list[str] = []
        else:
            action = anomalie["action_suggeree"]
            cibles = action["comptes_cibles_possibles"]
            if not action["correction_par_agent_autorisee"]:
                motif("CORRECTION_NON_AUTORISEE",
                      f"l'anomalie « {op.anomalie} » (action {action['type']}) ne peut pas être corrigée par un agent.")
            if action["type"] != attendu:
                motif("TYPE_OPERATION_INCOHERENT",
                      f"une opération « {attendu.lower()} » ne traite pas une anomalie d'action {action['type']}.")
            if anomalie["compte"] != op.compte_source:
                motif("COMPTE_SOURCE_INCOHERENT",
                      f"le compte source {op.compte_source} n'est pas le compte de l'anomalie ({anomalie['compte']}).")
        if op.anomalie in anomalies_vues:
            motif("ANOMALIE_TRAITEE_DEUX_FOIS", f"l'anomalie « {op.anomalie} » est déjà traitée par une autre opération.")
        anomalies_vues.add(op.anomalie)

        source = par_compte.get(op.compte_source)
        if comptes[op.compte_source] != 1:
            motif("APPLICATION_IMPOSSIBLE",
                  f"le compte source {op.compte_source} apparaît {comptes[op.compte_source]} fois dans la balance (1 attendu).")
            source = None

        cibles_op = [p.compte for p in op.repartition] if isinstance(op, Ventiler) else [op.compte_cible]
        for compte in [op.compte_source, *cibles_op]:
            comptes_touches[compte] += 1
        for cible in cibles_op:
            if cible == op.compte_source:
                motif("SOURCE_EGALE_CIBLE", f"le compte {cible} ne peut pas être à la fois source et cible.")
                continue
            if cible[:1] != op.compte_source[:1]:
                motif("CHANGEMENT_DE_CLASSE_INTERDIT",
                      f"{op.compte_source} (classe {op.compte_source[:1]}) vers {cible} (classe {cible[:1]}) : "
                      "un agent ne peut jamais changer de classe (résultat ↔ bilan, ou 6 ↔ 7).")
            if comptes[cible] > 1:
                motif("CIBLE_EN_DOUBLE", f"le compte cible {cible} apparaît plusieurs fois dans la balance.")
            elif comptes[cible] == 1:
                if not any(cible.startswith(c) for c in cibles):
                    motif("CIBLE_NON_AUTORISEE",
                          f"le compte existant {cible} ne commence par aucune cible permise ({', '.join(cibles) or 'aucune'}).")
            elif cible not in cibles:
                motif("CREATION_NON_AUTORISEE",
                      f"le compte {cible} n'existe pas et ne figure pas dans la liste fermée des cibles "
                      f"({', '.join(cibles) or 'aucune'}) : création interdite.")

        if source is not None:
            if isinstance(op, Ventiler):
                somme_d = sum((p.debit for p in op.repartition), ZERO)
                somme_c = sum((p.credit for p in op.repartition), ZERO)
                if somme_d != source.debit:
                    motif("SOMME_DEBIT_DIFFERENTE",
                          f"la répartition totalise {montant_en_texte(somme_d)} au débit, le compte source "
                          f"{op.compte_source} a {montant_en_texte(source.debit)} (aucune tolérance).")
                if somme_c != source.credit:
                    motif("SOMME_CREDIT_DIFFERENTE",
                          f"la répartition totalise {montant_en_texte(somme_c)} au crédit, le compte source "
                          f"{op.compte_source} a {montant_en_texte(source.credit)} (aucune tolérance).")
            elif op.montant != source.debit - source.credit:
                motif("MONTANT_DIFFERENT_DU_SOLDE",
                      f"montant {montant_en_texte(op.montant)} ≠ solde du compte source {op.compte_source} "
                      f"({montant_en_texte(source.debit - source.credit)}). On reclasse tout le solde, sans tolérance.")

    for compte, n in sorted(comptes_touches.items()):
        if n > 1:
            motifs.append(Motif("G4", "COMPTE_TOUCHE_DEUX_FOIS",
                                f"Le compte {compte} est concerné par {n} opérations : une seule par compte."))
    return motifs


def verifier_g5(source: Path, empreinte_avant: str | None, destination: Path | None) -> list[Motif]:
    motifs = []
    if destination is not None and Path(destination).resolve() == Path(source).resolve():
        motifs.append(Motif("G5", "COPIE_SUR_SOURCE",
                            "La copie de travail désigne le fichier source : le fichier source n'est jamais écrit."))
    if empreinte_avant is None or empreinte(source) != empreinte_avant:
        motifs.append(Motif("G5", "SOURCE_MODIFIEE",
                            "Le fichier source a changé pendant l'essai (empreinte SHA-256 différente) : essai refusé."))
    return motifs


def verifier_g6(proposition: Proposition) -> list[Motif]:
    """Contrôles de forme que le schéma JSON ne peut pas exprimer."""
    motifs = []
    if len(proposition.operations) > MAX_OPERATIONS:
        motifs.append(Motif("G6", "TROP_D_OPERATIONS",
                            f"{len(proposition.operations)} opérations proposées (maximum {MAX_OPERATIONS})."))
    for i, op in enumerate(proposition.operations):
        if not op.justification.strip():
            motifs.append(Motif("G6", "JUSTIFICATION_VIDE", f"Opération {i} : justification vide.", i))
        if isinstance(op, Ventiler):
            if not op.repartition:
                motifs.append(Motif("G6", "REPARTITION_VIDE", f"Opération {i} : répartition vide.", i))
            if len(op.repartition) > MAX_PARTS_VENTILATION:
                motifs.append(Motif("G6", "REPARTITION_TROP_LONGUE",
                                    f"Opération {i} : {len(op.repartition)} parts (maximum {MAX_PARTS_VENTILATION}).", i))
            repetes = sorted(c for c, n in Counter(p.compte for p in op.repartition).items() if n > 1)
            for c in repetes:
                motifs.append(Motif("G6", "COMPTE_REPETE_DANS_REPARTITION",
                                    f"Opération {i} : le compte {c} apparaît plusieurs fois dans la répartition.", i))
            for p in op.repartition:
                if p.debit == 0 and p.credit == 0:
                    motifs.append(Motif("G6", "PART_NULLE", f"Opération {i} : la part du compte {p.compte} est nulle.", i))
    for q in proposition.questions:
        if not q.question.strip():
            motifs.append(Motif("G6", "QUESTION_VIDE", f"Question sur « {q.anomalie} » vide."))
    return motifs


def verifier_g7(balance_avant: Balance, balance_apres: Balance, configuration: Configuration,
                controle_apres: dict) -> list[Motif]:
    motifs = []
    avant, apres = produits_moins_charges(balance_avant, configuration), produits_moins_charges(balance_apres, configuration)
    if avant != apres:
        motifs.append(Motif("G7", "RESULTAT_NET_MODIFIE",
                            f"Classe 7 − classe 6 : {montant_en_texte(avant)} avant, {montant_en_texte(apres)} après "
                            f"(écart {montant_en_texte(apres - avant)}). Une correction ne change jamais le résultat net."))
    for c in controle_apres["controles_croises"]:
        if c["code"] == "resultat_net" and c["statut"] == "non_conforme":
            motifs.append(Motif("G7", "CONTROLE_RESULTAT_NET_NON_CONFORME",
                                f"Après correction, le contrôle croisé du résultat net est non conforme "
                                f"(attendu {c['attendu']}, obtenu {c['obtenu']})."))
    return motifs


def verifier_g8(lignes_attendues: list[Ligne], lignes_copie: list[Ligne], modifications) -> list[Motif]:
    motifs = []
    if lignes_attendues != lignes_copie:
        manquantes = Counter(lignes_attendues) - Counter(lignes_copie)
        en_trop = Counter(lignes_copie) - Counter(lignes_attendues)
        details = [f"{l.numero_compte} « {l.libelle} »" for l in [*manquantes, *en_trop]]
        motifs.append(Motif("G8", "MODIFICATION_NON_DECLAREE",
                            "La copie relue diffère de la source + opérations déclarées"
                            + (f" ({', '.join(details)})" if details else " (ordre des lignes)") + "."))
    sources = {m.operation: m.numero_compte for m in modifications if m.nature == "suppression"}
    for m in modifications:
        if m.nature != "creation":
            continue
        impose = LIBELLE_CREATION.format(source=sources.get(m.operation, "?"))
        if m.libelle != impose:
            motifs.append(Motif("G8", "LIBELLE_CREATION_NON_CONFORME",
                                f"Le compte créé {m.numero_compte} a le libellé « {m.libelle} » au lieu de « {impose} ».",
                                m.operation))
    return motifs


def verifier_g9(proposition: Proposition, balance: Balance) -> list[Motif]:
    existantes = {(l.ligne, l.numero_compte, l.libelle) for l in balance.lignes}
    motifs = []
    for i, op in enumerate(proposition.operations):
        if not op.preuves:
            motifs.append(Motif("G9", "PREUVE_ABSENTE",
                                f"Opération {i} : aucune preuve. Sans indice dans les données, ne propose pas "
                                "d'opération : pose une question à un humain.", i))
        for p in op.preuves:
            if (p.ligne, p.numero_compte, p.libelle) not in existantes:
                motifs.append(Motif("G9", "PREUVE_INTROUVABLE",
                                    f"Opération {i} : la preuve (ligne {p.ligne}, compte {p.numero_compte}, "
                                    f"libellé « {p.libelle} ») n'existe pas dans la balance.", i))
    return motifs


# ---------------------------------------------------------------------------
# Évaluation complète
# ---------------------------------------------------------------------------


def evaluer_proposition(source: Path, chemin_config: Path, donnees, destination: Path, date: str,
                        chemin_diagnostic: Path = DIAGNOSTIC_PAR_DEFAUT) -> ResultatEvaluation:
    """Valide, applique sur une copie, recontrôle, et liste TOUS les motifs de refus."""
    source, chemin_config, destination = Path(source), Path(chemin_config), Path(destination)
    chemin_diagnostic = Path(chemin_diagnostic)
    empreinte_source, empreinte_config = empreinte(source), empreinte(chemin_config)
    empreinte_regles = empreinte(chemin_diagnostic)

    controle_avant = analyser(source, chemin_config, date, chemin_diagnostic)
    configuration = charger_configuration(chemin_config).configuration
    balance_avant = lire_balance(source).balance
    if balance_avant is None or balance_avant.partielle or configuration is None:
        motif = Motif("G4", "BALANCE_NON_CORRIGEABLE",
                      "Balance illisible, partielle ou configuration invalide : aucune opération n'est applicable.")
        return ResultatEvaluation("refusee", (motif,), None, (), controle_avant, None)

    anomalies_avant = {a["identifiant"]: a for a in controle_avant["anomalies"]}
    ids_avant = set(anomalies_avant)

    proposition, erreurs = lire_proposition(donnees)
    if proposition is None:
        motifs = [Motif("G6", "SCHEMA_INVALIDE", e) for e in erreurs]
        motifs += [Motif("G6", "GARDE_FOUS_NON_EVALUES",
                         "Proposition hors schéma : les garde-fous G1 à G5 et G7 à G9 ne peuvent pas être évalués.")]
        return ResultatEvaluation("refusee", tuple(motifs), None, (), controle_avant, None)

    if not proposition.operations:
        statut = "questions_seulement" if proposition.questions else "refusee"
        motifs = () if proposition.questions else (Motif("G6", "PROPOSITION_VIDE", "Ni opération ni question."),)
        return ResultatEvaluation(statut, motifs, None, (), controle_avant, None, proposition=proposition)

    lignes_avant = _lignes(balance_avant)
    motifs: list[Motif] = []
    motifs += verifier_g6(proposition)
    motifs += verifier_g9(proposition, balance_avant)
    motifs += verifier_g2_avant(proposition, ids_avant)
    motifs += verifier_g4(proposition, anomalies_avant, lignes_avant)

    # Application sur la copie (même si des motifs existent déjà : on évalue tout).
    copie, modifications, controle_apres = None, [], None
    disparues: tuple[str, ...] = ()
    apparues: tuple[str, ...] = ()
    try:
        lignes_apres, modifications = appliquer(lignes_avant, proposition.operations)
        ecrire_copie(lignes_apres, destination, source)
        copie = destination
    except ErreurApplication as erreur:
        if destination.resolve() == source.resolve():
            pass                                            # copie sur la source : motif donné par G5
        elif destination.exists():
            motifs.append(Motif("G5", "COPIE_EXISTANTE",
                                f"La copie {destination.name} existe déjà : un essai n'écrase jamais un fichier."))
        else:
            motifs.append(Motif("G4", "APPLICATION_IMPOSSIBLE", f"Application impossible : {erreur}."))

    if copie is not None:
        controle_apres = analyser(copie, chemin_config, date, chemin_diagnostic)
        balance_apres = lire_balance(copie).balance
        ids_apres = {a["identifiant"] for a in controle_apres["anomalies"]}
        disparues = tuple(sorted(ids_avant - ids_apres))
        apparues = tuple(sorted(ids_apres - ids_avant))
        motifs += verifier_g2_apres(proposition.anomalies_resolues_attendues, ids_avant, ids_apres)
        motifs += verifier_g3(lignes_avant, _lignes(balance_apres))
        motifs += verifier_g7(balance_avant, balance_apres, configuration, controle_apres)
        motifs += verifier_g8(lignes_apres, _lignes(balance_apres), modifications)

    motifs += verifier_g1(empreinte_config, chemin_config)
    motifs += verifier_g1_regles(empreinte_regles, chemin_diagnostic)
    motifs += verifier_g5(source, empreinte_source, destination)

    return ResultatEvaluation(
        "refusee" if motifs else "acceptee",
        tuple(motifs), copie, tuple(modifications), controle_avant, controle_apres,
        disparues, apparues, proposition,
    )


def est_succes(controle: dict) -> bool:
    """Une correction est un SUCCÈS seulement si plus aucune anomalie n'est bloquante
    ET TOUS les contrôles croisés (résultat net, CAF, trésorerie nette) sont « conforme ».
    Un contrôle « non_concluant » ou « non_execute » n'est jamais un succès."""
    bloquantes = [a for a in controle["anomalies"] if a["gravite"] == "bloquante"]
    statuts = [c["statut"] for c in controle["controles_croises"]]
    return not bloquantes and bool(statuts) and all(s == "conforme" for s in statuts)
