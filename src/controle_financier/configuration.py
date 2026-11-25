"""Chargement et validation du fichier de configuration (plan_sig.toml).

Le code ne contient AUCUNE règle comptable : il lit les rattachements et les
formules dans le fichier TOML et vérifie qu'ils sont cohérents avant usage.
Toute incohérence devient une anomalie bloquante (CONFIG_INVALIDE ou
CONFIG_CONFLIT_RACINE) et la configuration n'est pas utilisable.
"""

import re
import tomllib
from dataclasses import dataclass
from pathlib import Path

from controle_financier.anomalies import Anomalie, creer_anomalie

NATURES = ("charge", "produit", "a_ventiler")
TYPES_SIG = ("sig_pcg", "sous_total")
METHODES_CAF = ("soustractive", "additive")
SENS = ("debiteur", "crediteur")
_FORME_RACINE = re.compile(r"\d+")


@dataclass(frozen=True)
class Rubrique:
    code: str
    libelle: str
    nature: str                     # "charge", "produit" ou "a_ventiler"
    racines: tuple[str, ...]


@dataclass(frozen=True)
class Composante:
    element: str                    # code d'une rubrique ou d'un SIG calculé avant
    signe: int                      # +1 ou −1


@dataclass(frozen=True)
class Formule:
    code: str
    libelle: str
    type: str                       # "sig_pcg", "sous_total" ou "caf"
    composantes: tuple[Composante, ...]


@dataclass(frozen=True)
class Configuration:
    referentiel: str
    version: str
    classes_gestion: tuple[str, ...]          # classes dont chaque compte doit être classé ("6", "7")
    sens_normal: dict[str, str]               # classe → "debiteur" ou "crediteur"
    sig_resultat_net: str                     # code du SIG « résultat net »
    exceptions_solde_anormal: tuple[str, ...]
    racines_comptes_12: tuple[str, ...]       # "120", "129"
    rubriques: dict[str, Rubrique]
    index_racines: dict[str, str]             # racine → code de rubrique
    sig: tuple[Formule, ...]                  # dans l'ordre de calcul
    caf: dict[str, Formule]                   # "soustractive", "additive"
    cibles_ventilation: dict[str, tuple[str, ...]]  # racine « a_ventiler » → sous-comptes permis

    def racine_du_compte(self, numero_compte: str) -> str | None:
        """Racine la plus longue de la configuration qui correspond au compte, ou None."""
        for longueur in range(len(numero_compte), 0, -1):
            if numero_compte[:longueur] in self.index_racines:
                return numero_compte[:longueur]
        return None

    def rubrique_du_compte(self, numero_compte: str) -> str | None:
        """Code de la rubrique du compte (racine la plus longue), ou None si aucune racine ne correspond."""
        racine = self.racine_du_compte(numero_compte)
        return None if racine is None else self.index_racines[racine]

    def cibles_de_ventilation(self, numero_compte: str) -> tuple[str, ...]:
        """Sous-comptes vers lesquels ventiler ce compte global (vide s'il n'est pas « à ventiler »)."""
        racine = self.racine_du_compte(numero_compte)
        return self.cibles_ventilation.get(racine, ()) if racine else ()

    def racines_de_reclassement(self, numero_compte: str) -> tuple[str, ...]:
        """Racines de la même classe que le compte, rattachées à une rubrique utilisable, triées."""
        classe = numero_compte[:1]
        return tuple(sorted(
            racine for racine, code in self.index_racines.items()
            if racine[:1] == classe and self.rubriques[code].nature != "a_ventiler"
        ))

    def est_compte_de_gestion(self, numero_compte: str) -> bool:
        return numero_compte[:1] in self.classes_gestion

    def est_compte_12(self, numero_compte: str) -> bool:
        return numero_compte.startswith(self.racines_comptes_12)


@dataclass(frozen=True)
class ResultatConfiguration:
    configuration: Configuration | None
    anomalies: tuple[Anomalie, ...]


def _invalide(message: str) -> Anomalie:
    return creer_anomalie("CONFIG_INVALIDE", message)


def _lire_composantes(nom: str, brutes, connus: set[str], erreurs: list[Anomalie]) -> tuple[Composante, ...]:
    """Valide les composantes d'une formule : élément connu (déjà défini) et signe + ou −."""
    composantes = []
    if not isinstance(brutes, list) or not brutes:
        erreurs.append(_invalide(f"La formule « {nom} » n'a pas de liste « composantes »."))
        return ()
    for c in brutes:
        element, signe = c.get("element"), c.get("signe")
        if element not in connus:
            erreurs.append(_invalide(
                f"La formule « {nom} » utilise « {element} », qui n'est ni une rubrique ni un SIG "
                "défini plus haut dans le fichier. Corrigez le nom ou l'ordre des formules."
            ))
        if signe not in ("+", "-"):
            erreurs.append(_invalide(f"La formule « {nom} » a un signe « {signe} » pour « {element} » : utilisez \"+\" ou \"-\"."))
            continue
        composantes.append(Composante(element, 1 if signe == "+" else -1))
    return tuple(composantes)


def charger_configuration(chemin: str | Path) -> ResultatConfiguration:
    """Lit et valide plan_sig.toml. Configuration None si la moindre anomalie est trouvée."""
    chemin = Path(chemin)
    try:
        donnees = tomllib.loads(chemin.read_text(encoding="utf-8"))
    except OSError as erreur:
        return ResultatConfiguration(None, (_invalide(f"Impossible d'ouvrir la configuration « {chemin} » ({erreur.strerror})."),))
    except tomllib.TOMLDecodeError as erreur:
        return ResultatConfiguration(None, (_invalide(f"La configuration « {chemin.name} » n'est pas un TOML valide : {erreur}."),))

    erreurs: list[Anomalie] = []

    for cle in ("referentiel", "version_configuration", "regles", "rubriques", "sig", "caf"):
        if cle not in donnees:
            erreurs.append(_invalide(f"Clé obligatoire « {cle} » absente de {chemin.name}."))
    if erreurs:
        return ResultatConfiguration(None, tuple(erreurs))

    regles = donnees["regles"]

    sens_normal = regles.get("sens_normal")
    if not isinstance(sens_normal, dict) or not sens_normal:
        erreurs.append(_invalide("[regles] doit contenir sens_normal, ex. { \"6\" = \"debiteur\", \"7\" = \"crediteur\" }."))
        sens_normal = {}
    for classe, sens in sens_normal.items():
        if not (len(classe) == 1 and classe.isdigit()) or sens not in SENS:
            erreurs.append(_invalide(
                f"sens_normal : « {classe} » = « {sens} » invalide (classe = un chiffre, sens = "
                f"{' ou '.join(SENS)})."
            ))

    # Rubriques et index des racines
    rubriques: dict[str, Rubrique] = {}
    index_racines: dict[str, str] = {}
    cibles_brutes: dict[str, tuple[str, list]] = {}   # racine → (rubrique, cibles lues)
    for code, r in donnees["rubriques"].items():
        nature = r.get("nature")
        if nature not in NATURES:
            erreurs.append(_invalide(f"La rubrique « {code} » a une nature « {nature} » inconnue (attendu : {', '.join(NATURES)})."))
        racines = []
        for entree in r.get("racines", []):
            racine = str(entree.get("racine", ""))
            if not _FORME_RACINE.fullmatch(racine):
                erreurs.append(_invalide(f"La rubrique « {code} » contient la racine « {racine} » : une racine ne contient que des chiffres."))
                continue
            if racine in index_racines:
                erreurs.append(creer_anomalie(
                    "CONFIG_CONFLIT_RACINE",
                    f"La racine {racine} est rattachée à « {index_racines[racine]} » et à « {code} ». "
                    "Une racine ne peut appartenir qu'à une seule rubrique : supprimez l'un des deux rattachements.",
                    compte=racine,
                ))
                continue
            index_racines[racine] = code
            racines.append(racine)
            if "cibles" in entree or nature == "a_ventiler":
                cibles_brutes[racine] = (code, entree.get("cibles"))
        rubriques[code] = Rubrique(code, r.get("libelle", code), nature, tuple(racines))

    # Cibles de ventilation : seulement sur les racines « a_ventiler », toujours présentes,
    # chaque cible = racine connue, d'une rubrique utilisable, de la même classe.
    cibles_ventilation: dict[str, tuple[str, ...]] = {}
    for racine, (code, cibles) in cibles_brutes.items():
        if rubriques[code].nature != "a_ventiler":
            erreurs.append(_invalide(
                f"La racine {racine} (rubrique « {code} ») a des « cibles », mais seules les racines "
                "de la rubrique « a_ventiler » peuvent en avoir."
            ))
            continue
        if not isinstance(cibles, list) or not cibles:
            erreurs.append(_invalide(
                f"La racine à ventiler {racine} n'a pas de liste « cibles » : indiquez les sous-comptes "
                "vers lesquels la ventiler."
            ))
            continue
        valides = True
        for cible in cibles:
            cible = str(cible)
            code_cible = index_racines.get(cible)
            if code_cible is None or rubriques[code_cible].nature == "a_ventiler":
                erreurs.append(_invalide(
                    f"La cible {cible} de la racine {racine} n'est pas une racine d'une rubrique "
                    "utilisable de ce fichier."
                ))
                valides = False
            elif cible[:1] != racine[:1]:
                erreurs.append(_invalide(
                    f"La cible {cible} de la racine {racine} n'est pas de la même classe "
                    f"({cible[:1]} au lieu de {racine[:1]})."
                ))
                valides = False
        if valides:
            cibles_ventilation[racine] = tuple(str(c) for c in cibles)

    # La rubrique « a_ventiler » ne peut pas entrer dans une formule.
    utilisables = {code for code, r in rubriques.items() if r.nature != "a_ventiler"}

    # SIG, dans l'ordre du fichier
    connus = set(utilisables)
    sig: list[Formule] = []
    for s in donnees["sig"]:
        code = s.get("code")
        if s.get("type") not in TYPES_SIG:
            erreurs.append(_invalide(f"Le SIG « {code} » a un type « {s.get('type')} » inconnu (attendu : {', '.join(TYPES_SIG)})."))
        if code in connus:
            erreurs.append(_invalide(f"Le code « {code} » est défini deux fois (rubrique ou SIG)."))
        composantes = _lire_composantes(code, s.get("composantes"), connus, erreurs)
        sig.append(Formule(code, s.get("libelle", code), s.get("type"), composantes))
        connus.add(code)

    # CAF
    caf: dict[str, Formule] = {}
    for methode in METHODES_CAF:
        f = donnees["caf"].get(methode)
        if f is None:
            erreurs.append(_invalide(f"La méthode de CAF « {methode} » est absente de [caf]."))
            continue
        composantes = _lire_composantes(f"caf.{methode}", f.get("composantes"), connus, erreurs)
        caf[methode] = Formule(f"caf_{methode}", f.get("libelle", methode), "caf", composantes)

    sig_resultat_net = regles.get("sig_resultat_net")
    codes_sig = [s.code for s in sig]
    if sig_resultat_net is None:
        erreurs.append(_invalide("[regles] doit contenir sig_resultat_net, le code du SIG « résultat net » (ex. \"resultat_net\")."))
    elif sig_resultat_net not in codes_sig:
        erreurs.append(_invalide(
            f"sig_resultat_net = « {sig_resultat_net} » ne désigne aucun SIG du fichier "
            f"(SIG définis : {', '.join(codes_sig)})."
        ))

    if erreurs:
        return ResultatConfiguration(None, tuple(erreurs))

    return ResultatConfiguration(
        Configuration(
            referentiel=donnees["referentiel"],
            version=donnees["version_configuration"],
            classes_gestion=tuple(regles.get("classes_a_classer", [])),
            sens_normal=dict(sens_normal),
            sig_resultat_net=sig_resultat_net,
            exceptions_solde_anormal=tuple(regles.get("exceptions_solde_anormal", [])),
            racines_comptes_12=tuple(regles.get("comptes_resultat_bilan", [])),
            rubriques=rubriques,
            index_racines=index_racines,
            sig=tuple(sig),
            caf=caf,
            cibles_ventilation=cibles_ventilation,
        ),
        (),
    )
