"""Application des opérations sur une COPIE de la balance.

- Le fichier source n'est jamais ouvert en écriture : on part des lignes déjà
  lues par lire_balance et on écrit un NOUVEAU fichier.
- ventiler : la ligne du compte source est retirée ; son débit et son crédit
  sont répartis sur les comptes de la répartition.
- reclasser : la ligne du compte source est retirée ; tout son débit et tout
  son crédit vont sur le compte cible.
- Compte cible déjà présent : sa ligne est modifiée (débit et crédit avant /
  après conservés). Compte cible absent : une ligne est créée à la place de la
  ligne source, avec le libellé imposé « Créé par correction depuis <source> ».
  (Le droit de créer — compte dans la liste fermée — est vérifié par G4.)

Chaque changement est enregistré dans une liste de Modification, utilisée par
les garde-fous (G8) et, plus tard, par le journal.
"""

import csv
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

from controle_financier.correction.schema import Part, Reclasser, Ventiler
from controle_financier.montants import montant_en_texte

LIBELLE_CREATION = "Créé par correction depuis {source}"


@dataclass(frozen=True)
class Ligne:
    numero_compte: str
    libelle: str
    debit: Decimal
    credit: Decimal


@dataclass(frozen=True)
class Modification:
    operation: int                 # indice de l'opération dans la proposition
    nature: str                    # "suppression" | "modification" | "creation"
    numero_compte: str
    avant: tuple[Decimal, Decimal] | None    # (débit, crédit) avant ; None pour une création
    apres: tuple[Decimal, Decimal] | None    # (débit, crédit) après ; None pour une suppression
    libelle: str

    def vers_dict(self) -> dict:
        def couple(c):
            return None if c is None else {"debit": montant_en_texte(c[0]), "credit": montant_en_texte(c[1])}

        return {
            "operation": self.operation, "nature": self.nature, "numero_compte": self.numero_compte,
            "libelle": self.libelle, "avant": couple(self.avant), "apres": couple(self.apres),
        }


class ErreurApplication(Exception):
    """L'opération ne peut pas être appliquée mécaniquement (ex. compte source absent)."""


def _indices(lignes: list[Ligne], compte: str) -> list[int]:
    return [i for i, l in enumerate(lignes) if l.numero_compte == compte]


def _ajouter(lignes, i_op, position, part: Part, source: str, modifs) -> int:
    """Ajoute débit/crédit sur le compte de la part. Renvoie la position suivante d'insertion."""
    existants = _indices(lignes, part.compte)
    if len(existants) > 1:
        raise ErreurApplication(f"le compte cible {part.compte} apparaît plusieurs fois dans la balance")
    if existants:
        i = existants[0]
        l = lignes[i]
        nouvelle = Ligne(l.numero_compte, l.libelle, l.debit + part.debit, l.credit + part.credit)
        lignes[i] = nouvelle
        modifs.append(Modification(i_op, "modification", l.numero_compte, (l.debit, l.credit),
                                   (nouvelle.debit, nouvelle.credit), l.libelle))
        return position
    libelle = LIBELLE_CREATION.format(source=source)
    lignes.insert(position, Ligne(part.compte, libelle, part.debit, part.credit))
    modifs.append(Modification(i_op, "creation", part.compte, None, (part.debit, part.credit), libelle))
    return position + 1


def appliquer(lignes_source: list[Ligne], operations) -> tuple[list[Ligne], list[Modification]]:
    """Applique les opérations dans l'ordre, sur une copie de la liste. Ne modifie pas lignes_source."""
    lignes = list(lignes_source)
    modifs: list[Modification] = []
    for i_op, op in enumerate(operations):
        sources = _indices(lignes, op.compte_source)
        if len(sources) != 1:
            raise ErreurApplication(
                f"opération {i_op} : le compte source {op.compte_source} apparaît "
                f"{len(sources)} fois dans la balance (1 attendu)"
            )
        position = sources[0]
        src = lignes.pop(position)
        modifs.append(Modification(i_op, "suppression", src.numero_compte, (src.debit, src.credit), None, src.libelle))
        if isinstance(op, Ventiler):
            parts = op.repartition
        elif isinstance(op, Reclasser):
            parts = (Part(op.compte_cible, src.debit, src.credit),)
        else:
            raise ErreurApplication(f"opération {i_op} : type inconnu")
        for part in parts:
            position = _ajouter(lignes, i_op, position, part, src.numero_compte, modifs)
    return lignes, modifs


def ecrire_copie(lignes: list[Ligne], destination: Path, source: Path) -> None:
    """Écrit la copie (UTF-8, point-virgule, montants « 1234.56 »). Refuse d'écraser la source ou un fichier existant."""
    destination = Path(destination)
    if destination.resolve() == Path(source).resolve():
        raise ErreurApplication("la copie ne peut pas être écrite à la place du fichier source")
    if destination.exists():
        raise ErreurApplication(f"la copie {destination} existe déjà : un essai n'écrase jamais un fichier")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with destination.open("x", encoding="utf-8", newline="") as f:   # « x » : création seulement
        ecrivain = csv.writer(f, delimiter=";", lineterminator="\n")
        ecrivain.writerow(["numero_compte", "libelle", "debit", "credit"])
        for l in lignes:
            ecrivain.writerow([l.numero_compte, l.libelle, montant_en_texte(l.debit), montant_en_texte(l.credit)])
