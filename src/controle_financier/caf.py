"""Capacité d'autofinancement (CAF), méthodes soustractive et additive.

Les deux formules sont lues dans [caf] de plan_sig.toml :
- soustractive : EBE + produits encaissables − charges décaissables ;
- additive : résultat net + charges calculées − produits calculés (dont
  produits de cession et quote-part des subventions d'investissement).

calculer_caf recalcule les SIG (fonction pure : même balance, même résultat)
puis évalue les deux formules avec le même moteur que les SIG, ce qui donne
le détail par compte. Les anomalies de classement (comptes non classés, à
ventiler) sont rendues par calculer_sig, pas ici, pour ne pas les compter deux
fois. La comparaison des deux méthodes est faite par controles_croises.

Comme calculer_sig : sur une balance partielle, calcule = False et caf = None.
"""

from dataclasses import dataclass

from controle_financier.balance import Balance
from controle_financier.configuration import Configuration
from controle_financier.sig import MontantSIG, calculer_sig, evaluer_formule


@dataclass(frozen=True)
class ResultatCAF:
    calcule: bool
    caf: dict[str, MontantSIG] | None      # clés "soustractive" et "additive"


def calculer_caf(balance: Balance, configuration: Configuration) -> ResultatCAF:
    resultat_sig = calculer_sig(balance, configuration)
    if not resultat_sig.calcule:
        return ResultatCAF(False, None)
    return ResultatCAF(
        True,
        {
            methode: evaluer_formule(formule, resultat_sig.rubriques, resultat_sig.sig)
            for methode, formule in configuration.caf.items()
        },
    )
