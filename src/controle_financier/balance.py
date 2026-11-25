"""Lecture et contrôle de la balance comptable (CSV).

Format attendu :
- séparateur point-virgule ;
- en-tête avec au moins les colonnes numero_compte, libelle, debit, credit
  (majuscules et espaces autour du nom tolérés ; colonnes en plus ignorées) ;
- UTF-8, avec ou sans BOM. À défaut, Windows-1252 (avec un avertissement).

Principe : on lit TOUT le fichier et on liste TOUTES les anomalies, au lieu
de s'arrêter à la première. La balance est rendue dès qu'elle est
exploitable, même s'il y a des anomalies : c'est le statut global qui dit
si le résultat est fiable.
"""

import csv
import io
import re
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

from controle_financier.anomalies import Anomalie, creer_anomalie
from controle_financier.montants import (
    MontantIllisible,
    ecart_acceptable,
    lire_montant,
    montant_en_texte,
)

COLONNES_OBLIGATOIRES = ("numero_compte", "libelle", "debit", "credit")

# Au moins 2 chiffres au début, puis des chiffres ou des lettres sans accent
# (comptes auxiliaires : 401DUPONT, 411CLIENT). Pas d'espace, pas de tiret.
_FORME_NUMERO_COMPTE = re.compile(r"\d{2}[0-9A-Za-z]*")


@dataclass(frozen=True)
class LigneBalance:
    numero_compte: str   # toujours du texte : "6010" garde son zéro
    libelle: str
    debit: Decimal
    credit: Decimal
    ligne: int           # numéro de ligne dans le fichier (en-tête = ligne 1)

    @property
    def solde(self) -> Decimal:
        """Solde = débit − crédit (positif = débiteur, négatif = créditeur)."""
        return self.debit - self.credit


@dataclass(frozen=True)
class Balance:
    lignes: tuple[LigneBalance, ...]
    encodage: str             # "utf-8" ou "windows-1252"
    lignes_exclues: int = 0   # lignes du fichier écartées (numéro invalide, montant illisible)

    @property
    def partielle(self) -> bool:
        """Vrai si des lignes du fichier ont été écartées : la balance est incomplète."""
        return self.lignes_exclues > 0


@dataclass(frozen=True)
class ResultatLecture:
    balance: Balance | None          # None si le fichier est inexploitable
    anomalies: tuple[Anomalie, ...]


@dataclass(frozen=True)
class ResultatEquilibre:
    total_debit: Decimal
    total_credit: Decimal
    ecart: Decimal                   # = total crédit − total débit (obtenu − attendu)
    equilibree: bool
    nombre_lignes: int
    partiel: bool                    # vrai si des lignes ont été exclues : totaux calculés sans elles
    lignes_exclues: int
    anomalies: tuple[Anomalie, ...]

    def vers_dict(self) -> dict:
        """Forme JSON stable : les clés « partiel » et « lignes_exclues » sont toujours présentes."""
        return {
            "total_debit": montant_en_texte(self.total_debit),
            "total_credit": montant_en_texte(self.total_credit),
            "ecart": montant_en_texte(self.ecart),
            "equilibree": self.equilibree,
            "nombre_lignes": self.nombre_lignes,
            "partiel": self.partiel,
            "lignes_exclues": self.lignes_exclues,
        }


# ---------------------------------------------------------------------------
# Lecture
# ---------------------------------------------------------------------------


def _decoder(octets: bytes, fichier: Path) -> tuple[str | None, str | None, list[Anomalie]]:
    """Essaie UTF-8 (BOM accepté), puis Windows-1252. Rend (texte, encodage, anomalies)."""
    try:
        return octets.decode("utf-8-sig"), "utf-8", []
    except UnicodeDecodeError:
        pass
    try:
        texte = octets.decode("cp1252")
    except UnicodeDecodeError as erreur:
        return None, None, [creer_anomalie(
            "FICHIER_ILLISIBLE",
            f"Le fichier {fichier.name} n'est lisible ni en UTF-8 ni en Windows-1252 "
            f"(octet invalide en position {erreur.start}). Réenregistrez-le en « CSV UTF-8 ».",
        )]
    return texte, "windows-1252", [creer_anomalie(
        "ENCODAGE_WINDOWS_1252",
        f"Le fichier {fichier.name} n'est pas en UTF-8 : il a été lu en Windows-1252. "
        "Vérifiez que les accents des libellés sont corrects, et réenregistrez-le "
        "de préférence en « CSV UTF-8 ».",
    )]


def _lire_cellule(cellules: list[str], position: int | None) -> str:
    """Cellule à la position donnée ; chaîne vide si la ligne est trop courte."""
    if position is None or position >= len(cellules):
        return ""
    return cellules[position]


def lire_balance(fichier: str | Path) -> ResultatLecture:
    """Charge et valide une balance CSV. Ne lève pas d'exception : tout problème devient une anomalie."""
    chemin = Path(fichier)
    anomalies: list[Anomalie] = []

    # 1. Ouverture
    try:
        octets = chemin.read_bytes()
    except OSError as erreur:
        return ResultatLecture(None, (creer_anomalie(
            "FICHIER_ILLISIBLE",
            f"Impossible d'ouvrir le fichier « {chemin} » ({erreur.strerror}). "
            "Vérifiez le chemin et le nom du fichier.",
        ),))

    # 2. Encodage
    texte, encodage, anomalies_encodage = _decoder(octets, chemin)
    anomalies.extend(anomalies_encodage)
    if texte is None:
        return ResultatLecture(None, tuple(anomalies))

    if texte.strip() == "":
        anomalies.append(creer_anomalie(
            "FICHIER_VIDE",
            f"Le fichier {chemin.name} est vide. Exportez la balance avec son en-tête "
            "et au moins une ligne de compte.",
        ))
        return ResultatLecture(None, tuple(anomalies))

    lecteur = csv.reader(io.StringIO(texte, newline=""), delimiter=";")

    # 3. En-tête
    entete = next(lecteur)
    noms = [nom.strip().lower() for nom in entete]

    en_double = [nom for nom in COLONNES_OBLIGATOIRES if noms.count(nom) > 1]
    if en_double:
        for nom in en_double:
            numeros = [str(i + 1) for i, n in enumerate(noms) if n == nom]
            anomalies.append(creer_anomalie(
                "EN_TETE_AMBIGU",
                f"La colonne « {nom} » apparaît {len(numeros)} fois dans l'en-tête "
                f"(colonnes n° {', '.join(numeros)}). Impossible de savoir laquelle utiliser : "
                "supprimez ou renommez les colonnes en trop.",
                ligne=1,
                champ=nom,
            ))
        return ResultatLecture(None, tuple(anomalies))

    positions = {nom: noms.index(nom) for nom in COLONNES_OBLIGATOIRES if nom in noms}
    manquantes = [nom for nom in COLONNES_OBLIGATOIRES if nom not in positions]
    if manquantes:
        indice_separateur = ""
        if len(entete) == 1 and "," in entete[0]:
            indice_separateur = (
                " L'en-tête ne contient qu'une colonne avec des virgules : le fichier "
                "utilise sans doute la virgule comme séparateur au lieu du point-virgule."
            )
        for nom in manquantes:
            anomalies.append(creer_anomalie(
                "COLONNE_MANQUANTE",
                f"La colonne « {nom} » est absente de l'en-tête (colonnes trouvées : "
                f"{', '.join(repr(n) for n in noms)}). Ajoutez-la ou renommez la colonne "
                f"correspondante.{indice_separateur}",
                ligne=1,
                champ=nom,
            ))
        return ResultatLecture(None, tuple(anomalies))

    # 4. Lignes de comptes
    lignes: list[LigneBalance] = []
    lignes_exclues = 0
    premiere_ligne_du_compte: dict[str, int] = {}

    for cellules in lecteur:
        numero_ligne = lecteur.line_num
        if all(c.strip() == "" for c in cellules):
            continue  # ligne vide (souvent en fin de fichier) : ce n'est pas un compte

        numero = _lire_cellule(cellules, positions["numero_compte"]).strip()

        if len(cellules) < len(entete):
            absentes = [noms[i] for i in range(len(cellules), len(entete))]
            anomalies.append(creer_anomalie(
                "LIGNE_INCOMPLETE",
                f"Ligne {numero_ligne} : {len(cellules)} colonnes au lieu de {len(entete)}. "
                f"Cellules absentes comptées 0 ou vides : {', '.join(absentes)}. "
                "Vérifiez que la ligne n'a pas été coupée lors de l'export.",
                compte=numero or None,
                ligne=numero_ligne,
            ))
        libelle = _lire_cellule(cellules, positions["libelle"]).strip()

        if not _FORME_NUMERO_COMPTE.fullmatch(numero):
            anomalies.append(creer_anomalie(
                "NUMERO_COMPTE_INVALIDE",
                f"Ligne {numero_ligne} : le numéro de compte « {numero} » est invalide. "
                "Il doit commencer par au moins 2 chiffres, suivis éventuellement de "
                "chiffres ou de lettres sans espace (ex. 607, 60611, 401DUPONT).",
                compte=numero or None,
                ligne=numero_ligne,
            ))
            lignes_exclues += 1
            continue

        montants: dict[str, Decimal] = {}
        for colonne in ("debit", "credit"):
            brut = _lire_cellule(cellules, positions[colonne])
            try:
                montants[colonne] = lire_montant(brut)
            except MontantIllisible as erreur:
                anomalies.append(creer_anomalie(
                    "MONTANT_ILLISIBLE",
                    f"Ligne {numero_ligne}, compte {numero}, colonne {colonne} : {erreur} "
                    "Corrigez la cellule (exemple valide : 1 234,56 ou 1234.56).",
                    compte=numero,
                    ligne=numero_ligne,
                    champ=colonne,
                ))
        if len(montants) < 2:
            lignes_exclues += 1
            continue  # ligne inexploitable : déjà signalée

        for colonne in ("debit", "credit"):
            if montants[colonne] < 0:
                anomalies.append(creer_anomalie(
                    "MONTANT_NEGATIF",
                    f"Ligne {numero_ligne}, compte {numero} : {colonne} négatif "
                    f"({montant_en_texte(montants[colonne])}). Il est pris en compte "
                    "algébriquement. Vérifiez s'il ne faut pas plutôt le porter en "
                    f"positif dans la colonne {'credit' if colonne == 'debit' else 'debit'}.",
                    compte=numero,
                    obtenu=montants[colonne],
                    ligne=numero_ligne,
                    champ=colonne,
                ))

        if montants["debit"] == 0 and montants["credit"] == 0:
            anomalies.append(creer_anomalie(
                "LIGNE_A_ZERO",
                f"Ligne {numero_ligne}, compte {numero} : débit et crédit nuls.",
                compte=numero,
                ligne=numero_ligne,
            ))

        if numero in premiere_ligne_du_compte:
            anomalies.append(creer_anomalie(
                "COMPTE_EN_DOUBLE",
                f"Ligne {numero_ligne} : le compte {numero} apparaît déjà ligne "
                f"{premiere_ligne_du_compte[numero]}. Les lignes ne sont pas additionnées : "
                "regroupez-les en une seule ligne ou corrigez le numéro.",
                compte=numero,
                ligne=numero_ligne,
            ))
        else:
            premiere_ligne_du_compte[numero] = numero_ligne

        lignes.append(LigneBalance(numero, libelle, montants["debit"], montants["credit"], numero_ligne))

    if not lignes:
        # Aucune ligne exploitable. Si aucune ligne n'a été signalée, c'est que le
        # fichier n'a que l'en-tête ; sinon les anomalies de lignes suffisent.
        if not any(a.ligne is not None and a.ligne > 1 for a in anomalies):
            anomalies.append(creer_anomalie(
                "FICHIER_VIDE",
                f"Le fichier {chemin.name} ne contient que l'en-tête, aucune ligne de compte.",
            ))
        return ResultatLecture(None, tuple(anomalies))

    return ResultatLecture(Balance(tuple(lignes), encodage, lignes_exclues), tuple(anomalies))


# ---------------------------------------------------------------------------
# Équilibre
# ---------------------------------------------------------------------------


def controler_equilibre(balance: Balance) -> ResultatEquilibre:
    """Vérifie que total des débits = total des crédits, à 0,01 € près (inclus).

    Convention : attendu = total des débits, obtenu = total des crédits,
    écart = crédits − débits. Les montants négatifs comptent algébriquement.
    Si des lignes ont été exclues à la lecture, le résultat est marqué
    « partiel » : les totaux ne portent que sur les lignes lues.
    """
    total_debit = sum((l.debit for l in balance.lignes), Decimal("0"))
    total_credit = sum((l.credit for l in balance.lignes), Decimal("0"))
    equilibree = ecart_acceptable(total_debit, total_credit)
    anomalies: list[Anomalie] = []
    if not equilibree:
        sens = "crédits supérieurs aux débits" if total_credit > total_debit else "débits supérieurs aux crédits"
        anomalies.append(creer_anomalie(
            "BALANCE_DESEQUILIBREE",
            f"La balance n'est pas équilibrée : total débits {montant_en_texte(total_debit)}, "
            f"total crédits {montant_en_texte(total_credit)}, écart (crédits − débits) "
            f"{montant_en_texte(total_credit - total_debit)} ({sens} de "
            f"{montant_en_texte(abs(total_credit - total_debit))}). Recherchez une écriture "
            "manquante, un compte oublié dans l'export ou une erreur de saisie de ce montant.",
            attendu=total_debit,
            obtenu=total_credit,
        ))
    return ResultatEquilibre(
        total_debit=total_debit,
        total_credit=total_credit,
        ecart=total_credit - total_debit,
        equilibree=equilibree,
        nombre_lignes=len(balance.lignes),
        partiel=balance.partielle,
        lignes_exclues=balance.lignes_exclues,
        anomalies=tuple(anomalies),
    )
