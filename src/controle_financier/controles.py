"""Contrôles croisés : deux calculs indépendants doivent donner le même montant.

1. Résultat net
   attendu = total des produits (classes créditrices de sens_normal, soit la 7,
             crédit − débit) − total des charges (classes débitrices, soit la 6,
             débit − crédit), calculé directement sur la balance ;
   obtenu  = résultat net des SIG.
2. CAF
   attendu = CAF soustractive ; obtenu = CAF additive.

écart = obtenu − attendu ; conforme si |écart| ≤ 0,01 € (bornes incluses).
Un écart hors tolérance déclenche ECART_CONTROLE_CROISE (bloquante).

Statut de chaque contrôle :
- « conforme » / « non_conforme » : résultat du contrôle ;
- « non_concluant » : une anomalie bloquante existe déjà (ex. compte non
  classé) : l'écart s'explique peut-être par elle, donc ni réussite ni échec
  (conforme = null, pas d'ECART_CONTROLE_CROISE) ; attendu/obtenu/écart
  restent donnés pour le diagnostic ;
- « non_execute » : SIG ou CAF non calculés (balance partielle) : tout à null.

3. Trésorerie nette (étape 3, lot B) — controle_tresorerie_nette
   attendu = trésorerie active − trésorerie passive ; obtenu = FR − BFR.
   La balance étant équilibrée, les deux sont égales si chaque compte de bilan est
   compté une seule fois et si le résultat ajouté aux ressources stables est bien
   produits − charges. C'est un contrôle de la configuration et du code, il ne dit
   rien de la santé de l'entreprise.
   Si le bilan n'est pas calculé : « non_concluant » (anomalie bloquante) ou
   « non_execute » (balance partielle, bilan non configuré, résultat non calculé),
   avec attendu, obtenu et écart à null : sans bilan, il n'y a rien à comparer.
"""

from dataclasses import dataclass
from decimal import Decimal

from controle_financier.anomalies import Anomalie, Gravite, creer_anomalie
from controle_financier.balance import Balance
from controle_financier.bilan import BilanFonctionnel
from controle_financier.caf import ResultatCAF
from controle_financier.configuration import Configuration
from controle_financier.montants import ecart, ecart_acceptable, montant_en_texte
from controle_financier.sig import ResultatSIG




@dataclass(frozen=True)
class ResultatControle:
    code: str
    libelle: str
    statut: str                     # conforme | non_conforme | non_concluant | non_execute
    attendu: Decimal | None
    obtenu: Decimal | None
    ecart: Decimal | None
    conforme: bool | None

    def vers_dict(self) -> dict:
        def texte(m):
            return None if m is None else montant_en_texte(m)

        return {
            "code": self.code,
            "libelle": self.libelle,
            "statut": self.statut,
            "attendu": texte(self.attendu),
            "obtenu": texte(self.obtenu),
            "ecart": texte(self.ecart),
            "conforme": self.conforme,
        }


@dataclass(frozen=True)
class ResultatControlesCroises:
    controles: tuple[ResultatControle, ...]
    anomalies: tuple[Anomalie, ...]


def produits_moins_charges(balance: Balance, configuration: Configuration) -> Decimal:
    """Total produits − total charges, directement sur la balance (sans passer par les rubriques).

    Produits = comptes des classes de sens créditeur : crédit − débit.
    Charges  = comptes des classes de sens débiteur : débit − crédit.
    Donc produits − charges = −(somme des soldes débit − crédit) sur ces classes.
    """
    total = Decimal("0")
    for l in balance.lignes:
        sens = configuration.sens_normal.get(l.numero_compte[:1])
        if sens == "crediteur":
            total += -l.solde
        elif sens == "debiteur":
            total -= l.solde
    return total


def _comparer(code, libelle, attendu, obtenu, bloque, message_ecart) -> tuple[ResultatControle, list[Anomalie]]:
    e = ecart(attendu, obtenu)
    if bloque:
        return ResultatControle(code, libelle, "non_concluant", attendu, obtenu, e, None), []
    conforme = ecart_acceptable(attendu, obtenu)
    anomalies = []
    if not conforme:
        anomalies.append(creer_anomalie(
            "ECART_CONTROLE_CROISE",
            f"{libelle} : attendu {montant_en_texte(attendu)}, obtenu {montant_en_texte(obtenu)}, "
            f"écart {montant_en_texte(e)} (tolérance 0.01). {message_ecart}",
            attendu=attendu,
            obtenu=obtenu,
            champ=code,   # "resultat_net" ou "caf" : distingue les deux contrôles dans l'identifiant
        ))
    return ResultatControle(code, libelle, "conforme" if conforme else "non_conforme", attendu, obtenu, e, conforme), anomalies


def controles_croises(
    balance: Balance,
    configuration: Configuration,
    resultat_sig: ResultatSIG,
    resultat_caf: ResultatCAF,
    anomalies_precedentes: tuple[Anomalie, ...] = (),
) -> ResultatControlesCroises:
    """Exécute les deux contrôles croisés. Voir la docstring du module pour les statuts."""
    bloque = any(a.gravite is Gravite.BLOQUANTE for a in anomalies_precedentes)
    controles: list[ResultatControle] = []
    anomalies: list[Anomalie] = []

    libelle_rn = "Résultat net des SIG = produits (classe 7) − charges (classe 6)"
    if not resultat_sig.calcule:
        controles.append(ResultatControle("resultat_net", libelle_rn, "non_execute", None, None, None, None))
    else:
        c, a = _comparer(
            "resultat_net", libelle_rn,
            attendu=produits_moins_charges(balance, configuration),
            obtenu=resultat_sig.sig[configuration.sig_resultat_net].montant,
            bloque=bloque,
            message_ecart="Un compte de gestion est compté deux fois ou oublié dans les formules "
                          "de config/plan_sig.toml : vérifiez que chaque rubrique entre une seule fois "
                          "dans le résultat net, avec le bon signe.",
        )
        controles.append(c)
        anomalies.extend(a)

    libelle_caf = "CAF additive = CAF soustractive"
    if not resultat_caf.calcule:
        controles.append(ResultatControle("caf", libelle_caf, "non_execute", None, None, None, None))
    else:
        c, a = _comparer(
            "caf", libelle_caf,
            attendu=resultat_caf.caf["soustractive"].montant,
            obtenu=resultat_caf.caf["additive"].montant,
            bloque=bloque,
            message_ecart="Une rubrique est traitée différemment dans [caf.soustractive] et "
                          "[caf.additive] de config/plan_sig.toml (ex. une dotation ou une reprise "
                          "comptée comme encaissable).",
        )
        controles.append(c)
        anomalies.extend(a)

    return ResultatControlesCroises(tuple(controles), tuple(anomalies))


LIBELLE_TRESORERIE_NETTE = "Trésorerie nette : FR − BFR = trésorerie active − trésorerie passive"


def controle_tresorerie_nette(bilan: BilanFonctionnel) -> tuple[ResultatControle, tuple[Anomalie, ...]]:
    """Contrôle croisé « tresorerie_nette ». Voir la docstring du module (point 3)."""
    if not bilan.calcule:
        statut = "non_concluant" if bilan.raison == "anomalie_bloquante" else "non_execute"
        return ResultatControle("tresorerie_nette", LIBELLE_TRESORERIE_NETTE, statut, None, None, None, None), ()
    controle, anomalies = _comparer(
        "tresorerie_nette", LIBELLE_TRESORERIE_NETTE,
        attendu=bilan.tresorerie_nette_tresorerie,
        obtenu=bilan.tresorerie_nette_fr_bfr,
        bloque=False,
        message_ecart="Un compte de bilan est compté deux fois ou oublié, ou le résultat ajouté aux "
                      "ressources stables ([bilan] resultat) n'est pas produits − charges : vérifiez la "
                      "section [bilan] de config/plan_sig.toml.",
    )
    return controle, tuple(anomalies)
