"""Tests qui appellent la VRAIE API Claude (payants). Marque « api » : exclus par défaut
(addopts = -m 'not api' dans pyproject.toml). À lancer seulement avec l'accord de
l'utilisateur : python -m pytest -m api
"""

import os

import pytest

from controle_financier.correction.boucle import ParametresBoucle, corriger
from controle_financier.correction.journal import verifier_journal
from test_correction import BASE, CONFIG, DATE, ecrire

pytestmark = [
    pytest.mark.api,
    pytest.mark.skipif(not os.environ.get("ANTHROPIC_API_KEY"), reason="ANTHROPIC_API_KEY absente"),
]


def test_boucle_reelle_sur_la_petite_balance(tmp_path):
    from controle_financier.correction.agents_api import AgentAPI

    source = ecrire(tmp_path / "s" / "balance.csv", BASE)
    r = corriger(source, CONFIG, tmp_path / "execution", AgentAPI(),
                 ParametresBoucle("run-api-reel", DATE, plafond_tokens=200_000))
    assert r.statut in ("succes", "escalade")
    assert verifier_journal(r.dossier / "journal", ancre=r.rapport["journal"]["ancre"]) == []
