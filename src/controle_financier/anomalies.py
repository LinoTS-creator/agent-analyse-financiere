"""Anomalies : structure commune et catalogue des codes.

Chaque anomalie a toujours les mêmes champs, dans le même format, pour que
les futurs agents de correction puissent la lire sans deviner :
code, gravite, compte, attendu, obtenu, ecart, message (+ ligne du fichier).

La gravité n'est JAMAIS choisie au moment où l'on crée l'anomalie : elle vient
du catalogue ci-dessous. Un même code a donc toujours la même gravité.
"""

from dataclasses import dataclass
from decimal import Decimal
from enum import Enum

from controle_financier.montants import ecart as calculer_ecart
from controle_financier.montants import montant_en_texte


class Gravite(str, Enum):
    BLOQUANTE = "bloquante"          # le résultat n'est pas fiable tant que ce n'est pas corrigé
    AVERTISSEMENT = "avertissement"  # à vérifier, mais le calcul reste fiable
    INFORMATION = "information"      # simple constat, présent dans le JSON, sans effet sur le statut global


# Catalogue des codes : code → (gravité, ce que signifie le code).
CATALOGUE: dict[str, tuple[Gravite, str]] = {
    # --- Lecture du fichier ---
    "FICHIER_ILLISIBLE":      (Gravite.BLOQUANTE, "Fichier introuvable, ou illisible ni en UTF-8 ni en Windows-1252."),
    "ENCODAGE_WINDOWS_1252":  (Gravite.AVERTISSEMENT, "Fichier lu en Windows-1252 et non en UTF-8 : vérifier les accents des libellés."),
    "FICHIER_VIDE":           (Gravite.BLOQUANTE, "Le fichier ne contient aucune ligne de compte."),
    "COLONNE_MANQUANTE":      (Gravite.BLOQUANTE, "Une colonne obligatoire est absente de l'en-tête."),
    "EN_TETE_AMBIGU":         (Gravite.BLOQUANTE, "Une colonne obligatoire apparaît plusieurs fois dans l'en-tête."),
    "LIGNE_INCOMPLETE":       (Gravite.AVERTISSEMENT, "Ligne avec moins de colonnes que l'en-tête : cellules absentes comptées 0."),
    "NUMERO_COMPTE_INVALIDE": (Gravite.BLOQUANTE, "Numéro de compte vide ou ne commençant pas par 2 chiffres."),
    "MONTANT_ILLISIBLE":      (Gravite.BLOQUANTE, "Montant impossible à lire sans ambiguïté."),
    "MONTANT_NEGATIF":        (Gravite.AVERTISSEMENT, "Débit ou crédit négatif : pris en compte algébriquement, à vérifier."),
    "COMPTE_EN_DOUBLE":       (Gravite.BLOQUANTE, "Le même numéro de compte apparaît sur plusieurs lignes."),
    "LIGNE_A_ZERO":           (Gravite.INFORMATION, "Compte dont le débit et le crédit sont tous deux nuls."),
    # --- Équilibre et état de la balance ---
    "BALANCE_DESEQUILIBREE":  (Gravite.BLOQUANTE, "Total des débits différent du total des crédits (écart > 0,01 €)."),
    "BALANCE_DEJA_CLOTUREE":  (Gravite.BLOQUANTE, "Classes 6 et 7 soldées alors qu'un compte 12x ne l'est pas : balance prise après clôture."),
    "SOLDE_COMPTE_12":        (Gravite.AVERTISSEMENT, "Solde sur un compte 12x : résultat N−1 pas encore affecté. Jamais levé avec BALANCE_DEJA_CLOTUREE."),
    "AUCUN_FLUX_GESTION":     (Gravite.BLOQUANTE, "Aucun compte de gestion mouvementé : balance d'ouverture, balance après affectation ou mauvais fichier."),
    # --- Classement des comptes ---
    "CONFIG_INVALIDE":        (Gravite.BLOQUANTE, "Fichier de configuration mal formé (élément inconnu, nature inconnue…)."),
    "CONFIG_CONFLIT_RACINE":  (Gravite.BLOQUANTE, "Une même racine est rattachée à deux rubriques."),
    "COMPTE_NON_CLASSE":      (Gravite.BLOQUANTE, "Compte de classe 6 ou 7 à solde non nul rattaché à aucune rubrique."),
    "COMPTE_NON_CLASSE_SOLDE_NUL": (Gravite.INFORMATION, "Compte de classe 6 ou 7 à solde exactement nul rattaché à aucune rubrique."),
    "COMPTE_BILAN_NON_CLASSE": (Gravite.BLOQUANTE, "Compte de bilan (classes 1 à 5) à solde non nul rattaché à aucun poste du bilan fonctionnel."),
    "COMPTE_BILAN_NON_CLASSE_SOLDE_NUL": (Gravite.INFORMATION, "Compte de bilan (classes 1 à 5) à solde exactement nul rattaché à aucun poste."),
    "BILAN_NON_CONFIGURE": (Gravite.INFORMATION, "Configuration sans section [bilan] : le bilan fonctionnel n'est pas calculé."),
    "RATIO_NON_CALCULABLE": (Gravite.INFORMATION, "Ratio dont le dénominateur est nul ou négatif : valeur null."),
    "RATIOS_NON_CONFIGURES": (Gravite.INFORMATION, "Configuration sans section [ratios] : les ratios ne sont pas calculés."),
    "COMPTE_A_VENTILER":      (Gravite.BLOQUANTE, "Compte global (603, 608, 609, 6098, 709…) à ventiler par sous-compte."),
    "SOLDE_ANORMAL":          (Gravite.AVERTISSEMENT, "Solde de sens inverse au sens normal du compte."),
    # --- Contrôles croisés ---
    "ECART_CONTROLE_CROISE":  (Gravite.BLOQUANTE, "Contrôle croisé hors tolérance (> 0,01 €) : erreur de calcul ou de configuration."),
    # --- Tableau de financement (lot F1) ---
    "INFORMATIONS_INVALIDES": (Gravite.AVERTISSEMENT, "Fichier d'informations complémentaires illisible ou mal formé : tableau de financement non calculé."),
    "TABLEAU_FINANCEMENT_ECART": (Gravite.AVERTISSEMENT, "Contrôle du tableau de financement hors tolérance : information complémentaire manquante ou erronée."),
    "REMBOURSEMENT_NEGATIF":  (Gravite.AVERTISSEMENT, "Remboursement d'emprunts négatif : nouveaux emprunts du fichier d'informations probablement sous-estimés."),
    # --- Outil ---
    "ERREUR_INTERNE":         (Gravite.BLOQUANTE, "Exception imprévue dans l'outil : le résultat n'a pas pu être produit."),
}


@dataclass(frozen=True)
class Anomalie:
    """Une anomalie. Créer avec creer_anomalie() pour garantir la cohérence."""

    code: str
    gravite: Gravite
    message: str
    compte: str | None = None
    attendu: Decimal | None = None
    obtenu: Decimal | None = None
    ecart: Decimal | None = None
    ligne: int | None = None  # numéro de ligne dans le fichier CSV (en-tête = ligne 1)
    champ: str | None = None  # colonne ou contrôle concerné (ex. "debit", "credit", "caf")

    @property
    def identifiant_de_base(self) -> str:
        """« code:compte:champ » (« - » si absent). Ne dépend PAS du numéro de ligne,
        qui change quand une ventilation insère des lignes."""
        return f"{self.code}:{self.compte or '-'}:{self.champ or '-'}"

    def vers_dict(self) -> dict:
        """Forme JSON stable : toujours les mêmes clés ; montants en texte « 1234.56 » ; null si sans objet."""

        def texte(m: Decimal | None) -> str | None:
            return None if m is None else montant_en_texte(m)

        return {
            "code": self.code,
            "gravite": self.gravite.value,
            "compte": self.compte,
            "attendu": texte(self.attendu),
            "obtenu": texte(self.obtenu),
            "ecart": texte(self.ecart),
            "ligne": self.ligne,
            "message": self.message,
        }


def creer_anomalie(
    code: str,
    message: str,
    *,
    compte: str | None = None,
    attendu: Decimal | None = None,
    obtenu: Decimal | None = None,
    ligne: int | None = None,
    champ: str | None = None,
) -> Anomalie:
    """Crée une anomalie : la gravité vient du catalogue, l'écart est calculé (obtenu − attendu)."""
    if code not in CATALOGUE:
        raise ValueError(f"Code d'anomalie inconnu : {code!r}. Ajoutez-le au CATALOGUE d'anomalies.py.")
    if not message or not message.strip():
        raise ValueError(f"L'anomalie {code} doit avoir un message qui dit quoi corriger.")
    gravite = CATALOGUE[code][0]
    valeur_ecart = None
    if attendu is not None and obtenu is not None:
        valeur_ecart = calculer_ecart(attendu, obtenu)
    return Anomalie(
        code=code,
        gravite=gravite,
        message=message.strip(),
        compte=compte,
        attendu=attendu,
        obtenu=obtenu,
        ecart=valeur_ecart,
        ligne=ligne,
        champ=champ,
    )


def identifiants_stables(anomalies: list[Anomalie]) -> list[str]:
    """Un identifiant unique par anomalie, dans l'ordre de la liste.

    Identifiant = « code:compte:champ ». Si plusieurs anomalies ont la même base
    (ex. trois numéros de compte vides), on ajoute « #2 », « #3 »… dans l'ordre
    de production des contrôles, qui est déterministe.
    """
    vus: dict[str, int] = {}
    resultat = []
    for a in anomalies:
        base = a.identifiant_de_base
        vus[base] = vus.get(base, 0) + 1
        resultat.append(base if vus[base] == 1 else f"{base}#{vus[base]}")
    return resultat


def statut_global(anomalies: list[Anomalie]) -> str:
    """« bloquant » si au moins une anomalie bloquante, sinon « avertissements » s'il y en a, sinon « ok ».

    Les anomalies de gravité « information » sont ignorées ici : une balance
    qui n'a que des informations reste « ok ».
    """
    if any(a.gravite is Gravite.BLOQUANTE for a in anomalies):
        return "bloquant"
    if any(a.gravite is Gravite.AVERTISSEMENT for a in anomalies):
        return "avertissements"
    return "ok"
