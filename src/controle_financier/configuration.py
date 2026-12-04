"""Chargement et validation du fichier de configuration (plan_sig.toml).

Le code ne contient AUCUNE règle comptable : il lit les rattachements et les
formules dans le fichier TOML et vérifie qu'ils sont cohérents avant usage.
Toute incohérence devient une anomalie bloquante (CONFIG_INVALIDE ou
CONFIG_CONFLIT_RACINE) et la configuration n'est pas utilisable.
"""

import re
import tomllib
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from pathlib import Path

from controle_financier.anomalies import Anomalie, creer_anomalie

NATURES = ("charge", "produit", "a_ventiler")
TYPES_SIG = ("sig_pcg", "sous_total")
METHODES_CAF = ("soustractive", "additive")
SENS = ("debiteur", "crediteur")
# Masses du bilan fonctionnel (liste fermée) et leur côté : « actif » → montant = débit − crédit ;
# « passif » → montant = crédit − débit.
MASSES_BILAN = {
    "emplois_stables": "actif",
    "actif_circulant_exploitation": "actif",
    "actif_circulant_hors_exploitation": "actif",
    "tresorerie_active": "actif",
    "ressources_stables": "passif",
    "passif_circulant_exploitation": "passif",
    "passif_circulant_hors_exploitation": "passif",
    "tresorerie_passive": "passif",
}
_FORME_RACINE = re.compile(r"\d+")
# Section [ratios] : listes de racines de comptes lues dans la balance (somme des soldes).
# Les clés « bilan » portent sur les classes de bilan, les autres sur les classes de gestion.
LISTES_RATIOS = {
    "comptes_clients": "bilan",
    "comptes_fournisseurs": "bilan",
    "stock_marchandises": "bilan",
    "stock_matieres": "bilan",
    "comptes_achats_ht": "gestion",
    "variation_stock_marchandises": "gestion",
    "variation_stock_matieres": "gestion",
    "consommation_matieres": "gestion",
}
# Éléments des formules des ratios (ratios.py) et ce qu'ils désignent dans le fichier : la table
# [ratios.elements] associe chaque élément à un code de rubrique, de SIG ou de méthode de CAF.
# Aucun code de rubrique ou de SIG n'est écrit dans ratios.py.
ELEMENTS_RATIOS = {
    "ventes_marchandises": "rubrique",
    "production_vendue": "rubrique",
    "charges_personnel": "rubrique",
    "cout_achat_marchandises_vendues": "rubrique",
    "marge_commerciale": "sig",
    "valeur_ajoutee": "sig",
    "ebe": "sig",
    "resultat_net": "sig",
    "caf": "caf",
}


@dataclass(frozen=True)
class Rubrique:
    code: str
    libelle: str
    nature: str                     # "charge", "produit" ou "a_ventiler"
    racines: tuple[str, ...]


# Lignes de la partie 2 du tableau de financement (modèle du PCG) : code → (groupe, masse permise, libellé).
LIGNES_PARTIE_2 = {
    "stocks": ("exploitation", "actif_circulant_exploitation", "Stocks et en-cours"),
    "avances_versees": ("exploitation", "actif_circulant_exploitation", "Avances et acomptes versés sur commandes"),
    "creances_exploitation": ("exploitation", "actif_circulant_exploitation",
                              "Créances clients, comptes rattachés et autres créances d'exploitation"),
    "avances_recues": ("exploitation", "passif_circulant_exploitation",
                       "Avances et acomptes reçus sur commandes en cours"),
    "dettes_exploitation": ("exploitation", "passif_circulant_exploitation",
                            "Dettes fournisseurs, comptes rattachés et autres dettes d'exploitation"),
    "autres_debiteurs": ("hors_exploitation", "actif_circulant_hors_exploitation", "Variation des autres débiteurs"),
    "autres_crediteurs": ("hors_exploitation", "passif_circulant_hors_exploitation", "Variation des autres créditeurs"),
    "disponibilites": ("tresorerie", "tresorerie_active", "Variation des disponibilités"),
    "concours_bancaires": ("tresorerie", "tresorerie_passive",
                           "Variation des concours bancaires courants et soldes créditeurs de banques"),
}
MASSES_PARTIE_2 = tuple(dict.fromkeys(masse for _, masse, _ in LIGNES_PARTIE_2.values()))


@dataclass(frozen=True)
class PosteBilan:
    code: str
    libelle: str
    masse: str                      # une clé de MASSES_BILAN
    racines: tuple[str, ...]
    ligne_tableau_financement: str | None = None    # ligne de LIGNES_PARTIE_2 (postes du circulant)

    @property
    def cote(self) -> str:
        return MASSES_BILAN[self.masse]


@dataclass(frozen=True)
class RattachementBilan:
    poste: str                      # code du poste
    si_solde_inverse: str | None    # poste de l'autre côté quand le solde est de sens inverse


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
class ParametresRatios:
    taux_tva: Decimal                        # 0.20
    jours: Decimal                           # 360
    elements: dict[str, str]                 # élément de ELEMENTS_RATIOS → code de rubrique, de SIG ou méthode de CAF
    racines: dict[str, tuple[str, ...]]      # clé de LISTES_RATIOS → racines


NATURES_IMMOBILISATIONS = ("incorporelles", "corporelles", "financieres")
LISTES_FINANCEMENT = {
    "capital": "1", "reserves": "1", "report_a_nouveau": "1", "resultat_en_instance": "1",
    "subventions_investissement": "1", "quote_part_subventions": "7", "produits_cession": "7",
}


@dataclass(frozen=True)
class ParametresFinancement:
    postes_immobilisations: dict[str, str]   # nature → poste du bilan (emplois stables)
    racines: dict[str, tuple[str, ...]]      # clé de LISTES_FINANCEMENT → racines
    poste_effets_escomptes_actif: str        # poste des créances clients (actif circulant d'exploitation)
    poste_effets_escomptes_passif: str       # poste des concours bancaires (trésorerie passive)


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
    # Bilan fonctionnel (section [bilan], facultative : vide si absente)
    classes_bilan: tuple[str, ...] = ()                 # "1" à "5"
    bilan_resultat: str | None = None                   # code du SIG ajouté aux capitaux propres
    postes_bilan: dict[str, PosteBilan] = field(default_factory=dict)
    index_racines_bilan: dict[str, RattachementBilan] = field(default_factory=dict)
    poste_capitaux_propres: str | None = None           # poste « capitaux propres » (sans le résultat)
    postes_dettes_financieres: tuple[str, ...] = ()     # postes des dettes financières stables
    # Ratios (section [ratios], facultative : None si absente)
    ratios: ParametresRatios | None = None
    # Tableau de financement (section [tableau_financement], facultative : None si absente)
    tableau_financement: ParametresFinancement | None = None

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

    @property
    def bilan_configure(self) -> bool:
        return bool(self.postes_bilan)

    def est_compte_de_bilan(self, numero_compte: str) -> bool:
        return numero_compte[:1] in self.classes_bilan

    def rattachement_bilan(self, numero_compte: str) -> RattachementBilan | None:
        """Rattachement de la racine la plus longue qui correspond au compte, ou None."""
        for longueur in range(len(numero_compte), 0, -1):
            r = self.index_racines_bilan.get(numero_compte[:longueur])
            if r is not None:
                return r
        return None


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

    classes_gestion = tuple(regles.get("classes_a_classer", []))
    bilan = _lire_bilan(donnees.get("bilan"), classes_gestion, set(codes_sig), index_racines, erreurs)
    ratios = _lire_ratios(donnees.get("ratios"), bilan, classes_gestion, set(utilisables), set(codes_sig), erreurs)
    financement = _lire_tableau_financement(donnees.get("tableau_financement"), bilan, erreurs)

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
            **bilan,
            ratios=ratios,
            tableau_financement=financement,
        ),
        (),
    )


def _lire_bilan(brut, classes_gestion: tuple[str, ...], codes_sig: set[str], index_sig: dict[str, str],
                erreurs: list[Anomalie]):
    """Section [bilan] (facultative). Mêmes règles que les rubriques : racines numériques, une
    racine dans un seul poste (sinon CONFIG_CONFLIT_RACINE), la plus longue l'emporte."""
    if brut is None:
        return {}
    if not isinstance(brut, dict):
        erreurs.append(_invalide("[bilan] doit être une table."))
        return {}

    classes = brut.get("classes")
    if (not isinstance(classes, list) or not classes
            or not all(isinstance(c, str) and len(c) == 1 and c.isdigit() for c in classes)):
        erreurs.append(_invalide('[bilan] classes doit être une liste de classes à un chiffre, ex. ["1", "2", "3", "4", "5"].'))
        classes = []
    communes = sorted(set(classes) & set(classes_gestion))
    if communes:
        erreurs.append(_invalide(
            f"[bilan] classes contient {', '.join(communes)}, déjà dans [regles] classes_a_classer : "
            "une classe est soit de gestion, soit de bilan."
        ))

    resultat = brut.get("resultat")
    if resultat not in codes_sig:
        erreurs.append(_invalide(
            f"[bilan] resultat = « {resultat} » ne désigne aucun SIG du fichier "
            "(c'est le résultat ajouté aux capitaux propres, ex. \"resultat_net\")."
        ))

    postes_bruts = brut.get("postes")
    if not isinstance(postes_bruts, dict) or not postes_bruts:
        erreurs.append(_invalide("[bilan] doit contenir au moins un poste ([bilan.postes.<code>])."))
        postes_bruts = {}

    postes: dict[str, PosteBilan] = {}
    index: dict[str, RattachementBilan] = {}
    inverses: list[tuple[str, str, str]] = []          # (racine, poste, poste inverse)
    for code, p in postes_bruts.items():
        masse = p.get("masse")
        if masse not in MASSES_BILAN:
            erreurs.append(_invalide(
                f"Le poste de bilan « {code} » a une masse « {masse} » inconnue "
                f"(attendu : {', '.join(MASSES_BILAN)})."
            ))
        racines = []
        for entree in p.get("racines", []):
            racine = str(entree.get("racine", ""))
            if not _FORME_RACINE.fullmatch(racine):
                erreurs.append(_invalide(f"Le poste de bilan « {code} » contient la racine « {racine} » : une racine ne contient que des chiffres."))
                continue
            if racine[:1] not in classes:
                erreurs.append(_invalide(
                    f"La racine {racine} du poste de bilan « {code} » n'est pas d'une classe de bilan "
                    f"({', '.join(classes) or 'aucune'})."
                ))
                continue
            deja = index[racine].poste if racine in index else index_sig.get(racine)
            if deja is not None:
                erreurs.append(creer_anomalie(
                    "CONFIG_CONFLIT_RACINE",
                    f"La racine {racine} est rattachée à « {deja} » et au poste de bilan « {code} ». "
                    "Une racine ne peut appartenir qu'à un seul poste : supprimez l'un des deux rattachements.",
                    compte=racine,
                ))
                continue
            inverse = entree.get("si_solde_inverse")
            if inverse is not None:
                inverses.append((racine, code, str(inverse)))
            index[racine] = RattachementBilan(code, None if inverse is None else str(inverse))
            racines.append(racine)
        ligne = p.get("ligne_tableau_financement")
        if ligne is not None:
            if ligne not in LIGNES_PARTIE_2:
                erreurs.append(_invalide(
                    f"Le poste de bilan « {code} » a ligne_tableau_financement = « {ligne} », inconnue "
                    f"(attendu : {', '.join(LIGNES_PARTIE_2)})."))
            elif LIGNES_PARTIE_2[ligne][1] != masse:
                erreurs.append(_invalide(
                    f"Le poste de bilan « {code} » (masse « {masse} ») a ligne_tableau_financement = « {ligne} », "
                    f"qui est une ligne de la masse « {LIGNES_PARTIE_2[ligne][1]} »."))
        postes[code] = PosteBilan(code, p.get("libelle", code), masse, tuple(racines), ligne)

    # si_solde_inverse : un poste existant, de l'AUTRE côté (actif ↔ passif).
    for racine, code, inverse in inverses:
        cible = postes.get(inverse)
        if cible is None:
            erreurs.append(_invalide(
                f"La racine {racine} (poste « {code} ») a si_solde_inverse = « {inverse} », qui n'est pas "
                "un poste de bilan du fichier."
            ))
        elif postes[code].masse in MASSES_BILAN and cible.masse in MASSES_BILAN and cible.cote == postes[code].cote:
            erreurs.append(_invalide(
                f"La racine {racine} (poste « {code} », côté {postes[code].cote}) a si_solde_inverse = "
                f"« {inverse} », du même côté : le poste inverse doit être de l'autre côté du bilan."
            ))

    # Postes utilisés par les ratios : existants, dans les ressources stables, sans doublon.
    # (Sans aucun poste, l'erreur « au moins un poste » suffit : rien de plus à vérifier ici.)
    poste_cp = brut.get("poste_capitaux_propres")
    postes_df = brut.get("postes_dettes_financieres")
    if not postes:
        poste_cp, postes_df = None, []
    elif not isinstance(poste_cp, str):
        erreurs.append(_invalide('[bilan] doit contenir poste_capitaux_propres, le code d\'un poste (ex. "capitaux_propres").'))
        poste_cp = None
    if postes and (not isinstance(postes_df, list) or not postes_df or not all(isinstance(x, str) for x in postes_df)):
        erreurs.append(_invalide('[bilan] doit contenir postes_dettes_financieres, une liste non vide de postes (ex. ["dettes_financieres"]).'))
        postes_df = []
    for cle, code in [("poste_capitaux_propres", poste_cp)] * (poste_cp is not None) + \
                     [("postes_dettes_financieres", x) for x in postes_df]:
        if code not in postes:
            erreurs.append(_invalide(f"[bilan] {cle} : « {code} » n'est pas un poste de bilan du fichier."))
        elif postes[code].masse != "ressources_stables":
            erreurs.append(_invalide(
                f"[bilan] {cle} : le poste « {code} » est en « {postes[code].masse} », pas en ressources stables."))
    if len(set(postes_df)) != len(postes_df) or poste_cp in postes_df:
        erreurs.append(_invalide("[bilan] un poste figure deux fois dans poste_capitaux_propres et postes_dettes_financieres."))

    return {
        "classes_bilan": tuple(classes), "bilan_resultat": resultat, "postes_bilan": postes,
        "index_racines_bilan": index, "poste_capitaux_propres": poste_cp,
        "postes_dettes_financieres": tuple(postes_df),
    }


def _lire_tableau_financement(brut, bilan: dict, erreurs: list[Anomalie]) -> ParametresFinancement | None:
    """Section [tableau_financement] (facultative). Exige la section [bilan]."""
    if brut is None:
        return None
    if not isinstance(brut, dict):
        erreurs.append(_invalide("[tableau_financement] doit être une table."))
        return None
    nombre = len(erreurs)
    if not bilan:
        erreurs.append(_invalide("[tableau_financement] exige la section [bilan]."))
    cles_postes = {"poste_effets_escomptes_actif": "actif_circulant_exploitation",
                   "poste_effets_escomptes_passif": "tresorerie_passive"}
    for cle in sorted(set(brut) - set(LISTES_FINANCEMENT) - {"postes_immobilisations"} - set(cles_postes)):
        erreurs.append(_invalide(f"[tableau_financement] : clé « {cle} » inconnue."))
    postes = brut.get("postes_immobilisations")
    postes_bilan = bilan.get("postes_bilan", {})
    if not isinstance(postes, dict) or set(postes) != set(NATURES_IMMOBILISATIONS):
        erreurs.append(_invalide("[tableau_financement] postes_immobilisations doit associer exactement "
                                 f"{', '.join(NATURES_IMMOBILISATIONS)} à un poste du bilan."))
        postes = {}
    for nature, code in postes.items():
        if code not in postes_bilan:
            erreurs.append(_invalide(f"[tableau_financement] {nature} = « {code} » n'est pas un poste de bilan du fichier."))
        elif postes_bilan[code].masse != "emplois_stables":
            erreurs.append(_invalide(f"[tableau_financement] {nature} : le poste « {code} » n'est pas en emplois stables."))
    for cle, masse in cles_postes.items():
        code = brut.get(cle)
        if code not in postes_bilan:
            erreurs.append(_invalide(f"[tableau_financement] {cle} = « {code} » n'est pas un poste de bilan du fichier."))
        elif postes_bilan[code].masse != masse:
            erreurs.append(_invalide(f"[tableau_financement] {cle} : le poste « {code} » n'est pas en « {masse} »."))
    for code, poste in postes_bilan.items():
        if poste.masse in MASSES_PARTIE_2 and poste.ligne_tableau_financement is None:
            erreurs.append(_invalide(
                f"Le poste de bilan « {code} » (masse « {poste.masse} ») n'a pas de ligne_tableau_financement : "
                "elle est obligatoire avec la section [tableau_financement] (partie 2)."))
    racines: dict[str, tuple[str, ...]] = {}
    for cle, classe in LISTES_FINANCEMENT.items():
        liste = brut.get(cle)
        if not isinstance(liste, list) or not liste or not all(isinstance(r, str) and _FORME_RACINE.fullmatch(r) for r in liste):
            erreurs.append(_invalide(f'[tableau_financement] {cle} doit être une liste non vide de racines, ex. ["106"].'))
            continue
        for r in liste:
            if not r.startswith(classe):
                erreurs.append(_invalide(f"[tableau_financement] {cle} : la racine {r} n'est pas de la classe {classe}."))
            for autre in liste:
                if r != autre and autre.startswith(r):
                    erreurs.append(_invalide(
                        f"[tableau_financement] {cle} : la racine {autre} est comprise dans {r} (compte compté deux fois)."))
        if len(set(liste)) != len(liste):
            erreurs.append(_invalide(f"[tableau_financement] {cle} : une racine figure deux fois."))
        racines[cle] = tuple(liste)
    if len(erreurs) > nombre:
        return None
    return ParametresFinancement(dict(postes), racines, brut["poste_effets_escomptes_actif"],
                                 brut["poste_effets_escomptes_passif"])


def _lire_ratios(brut, bilan: dict, classes_gestion: tuple[str, ...], rubriques: set[str], codes_sig: set[str],
                 erreurs: list[Anomalie]) -> ParametresRatios | None:
    """Section [ratios] (facultative). Exige la section [bilan] et les rubriques et SIG des formules."""
    if brut is None:
        return None
    if not isinstance(brut, dict):
        erreurs.append(_invalide("[ratios] doit être une table."))
        return None
    if not bilan:
        erreurs.append(_invalide("[ratios] exige la section [bilan] (capitaux propres et dettes financières)."))
    elements = brut.get("elements")
    if not isinstance(elements, dict):
        erreurs.append(_invalide("[ratios] doit contenir la table [ratios.elements] (éléments des formules → codes)."))
        elements = {}
    connus = {"rubrique": rubriques, "sig": codes_sig, "caf": set(METHODES_CAF)}
    noms = {"rubrique": "une rubrique utilisable", "sig": "un SIG", "caf": "une méthode de CAF"}
    for element in sorted(set(elements) - set(ELEMENTS_RATIOS)):
        erreurs.append(_invalide(
            f"[ratios.elements] : « {element} » est inconnu (attendu : {', '.join(ELEMENTS_RATIOS)})."))
    for element, nature in ELEMENTS_RATIOS.items():
        if element not in elements:
            erreurs.append(_invalide(f"[ratios.elements] : l'élément « {element} » est absent."))
        elif elements[element] not in connus[nature]:
            erreurs.append(_invalide(
                f"[ratios.elements] {element} = « {elements[element]} » n'est pas {noms[nature]} du fichier."))

    taux = None
    try:
        taux = Decimal(brut["taux_tva"]) if isinstance(brut.get("taux_tva"), str) else None
    except InvalidOperation:
        pass
    if taux is None or not taux.is_finite() or not (Decimal(0) <= taux < 1):
        erreurs.append(_invalide('[ratios] taux_tva doit être un texte décimal entre 0 et 1, ex. "0.20".'))
    jours = brut.get("jours")
    if not isinstance(jours, int) or isinstance(jours, bool) or jours <= 0:
        erreurs.append(_invalide("[ratios] jours doit être un entier positif, ex. 360."))

    classes = {"bilan": bilan.get("classes_bilan", ()), "gestion": classes_gestion}
    racines: dict[str, tuple[str, ...]] = {}
    for cle, nature in LISTES_RATIOS.items():
        liste = brut.get(cle)
        if not isinstance(liste, list) or not liste or not all(isinstance(r, str) and _FORME_RACINE.fullmatch(r) for r in liste):
            erreurs.append(_invalide(f'[ratios] {cle} doit être une liste non vide de racines (chiffres), ex. ["411"].'))
            continue
        for r in liste:
            if r[:1] not in classes[nature]:
                erreurs.append(_invalide(f"[ratios] {cle} : la racine {r} n'est pas d'une classe de {nature}."))
        for r in liste:
            for autre in liste:
                if r != autre and autre.startswith(r):
                    erreurs.append(_invalide(
                        f"[ratios] {cle} : la racine {autre} est comprise dans {r} (compte compté deux fois)."))
        if len(set(liste)) != len(liste):
            erreurs.append(_invalide(f"[ratios] {cle} : une racine figure deux fois."))
        racines[cle] = tuple(liste)
    if erreurs:
        return None
    return ParametresRatios(taux, Decimal(jours), {e: elements[e] for e in ELEMENTS_RATIOS}, racines)
