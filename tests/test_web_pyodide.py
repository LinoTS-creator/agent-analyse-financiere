"""Test « web » : la page construite, exécutée dans un VRAI moteur Pyodide 314.0.3 (sous Node).

Exclu par défaut (marque web). Pour le lancer :
    python web/remplir_cache_pyodide.py      # une fois : cache local vérifié par les empreintes
    python -m pytest -m web

Il vérifie que :
  - le paquet de la page produit docs/exemple_sortie.json octet pour octet dans Pyodide ;
  - les étapes de la boucle pré-rendues à la construction (CPython) sont identiques à celles que
    Pyodide produit avec le même code ; idem pour la vue de l'onglet Analyse ;
  - la vérification des journaux donne dans Pyodide les mêmes résultats qu'en CPython.
Node n'applique pas de CSP : le démarrage sous la CSP de la page se vérifie dans un navigateur.
"""

import importlib.util
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.web

RACINE = Path(__file__).parent.parent
CACHE = RACINE / "cache" / "pyodide-314.0.3"
DATE_EXEMPLE = "2026-01-15T09:00:00+01:00"
DATE_DCG = "2026-12-04T10:00:00+01:00"          # web/reference_dcg2023.py (vérifié ci-dessous)
DEMOS = ("succes", "escalade", "libelle_piege")
SIMULATIONS = ("aucune", "evenement_modifie", "objet_modifie", "fin_coupee", "falsification_recalculee")


def _charger(nom):
    spec = importlib.util.spec_from_file_location(nom, RACINE / "web" / f"{nom}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def execution(tmp_path_factory):
    if shutil.which("node") is None:
        pytest.fail("Node est introuvable : il faut Node 18 ou plus récent pour le test « web ».")
    if not CACHE.is_dir():
        pytest.fail(f"Cache de Pyodide absent ({CACHE}) : lancez d'abord python web/remplir_cache_pyodide.py.")
    dossier = tmp_path_factory.mktemp("web")
    site = dossier / "site"
    _charger("construire").construire(site, CACHE)                 # empreintes vérifiées avant la copie
    exemple, resultats = dossier / "exemple.json", dossier / "resultats.json"
    r = subprocess.run(["node", str(RACINE / "tests" / "web" / "verifier_pyodide.mjs"), str(site),
                        str(RACINE / "docs" / "exemple_balance.csv"), DATE_EXEMPLE, str(exemple), str(resultats),
                        DATE_DCG],
                       capture_output=True, text=True, timeout=300)
    assert r.returncode == 0, r.stderr
    return site, exemple.read_bytes(), json.loads(resultats.read_text(encoding="utf-8"))


def test_pyodide_est_bien_python_3_14(execution):
    _, _, r = execution
    assert r["version_python"].startswith("3.14.")


def test_paquet_dans_pyodide_produit_docs_exemple_sortie_octet_pour_octet(execution):
    _, exemple, _ = execution
    assert exemple == (RACINE / "docs" / "exemple_sortie.json").read_bytes()


def test_vue_de_l_onglet_analyse_identique_dans_pyodide(execution):
    _, exemple, r = execution
    import sys
    sys.path.insert(0, str(RACINE / "web"))
    vue_page = _charger("vue_page")
    assert r["vue_exemple"] == vue_page.vue(json.loads(exemple))


@pytest.mark.parametrize("nom", DEMOS)
def test_etapes_pre_rendues_identiques_a_celles_de_pyodide(execution, nom):
    site, _, r = execution
    pre_rendu = json.loads((site / "demos" / f"{nom}.vue.json").read_text(encoding="utf-8"))
    assert r["vues"][nom] == pre_rendu


@pytest.mark.parametrize("nom", DEMOS)
def test_verification_des_journaux_dans_pyodide(execution, nom):
    _, _, r = execution
    attendu = {
        "aucune": ["réussi", "réussi", "réussi"],
        "evenement_modifie": ["ÉCHEC", "réussi", "réussi"],
        "objet_modifie": ["ÉCHEC", "réussi", "réussi"],
        "fin_coupee": ["réussi", "ÉCHEC", "ÉCHEC"],
        "falsification_recalculee": ["réussi", "réussi", "ÉCHEC"],
    }
    assert r["verifications"][nom] == attendu


def test_temps_de_demarrage_mesure(execution, capsys):
    _, _, r = execution
    assert r["demarrage_ms"] > 0
    with capsys.disabled():
        print(f"\n[web] Pyodide {r['version_python']} démarré sous Node en {r['demarrage_ms']} ms (fichiers locaux).")


def test_cas_dcg_dans_pyodide_meme_json_que_la_commande(execution, tmp_path):
    # Lot F3 : le bouton « Analyser le cas DCG 2023 » (mêmes fichiers, même date) donne dans Pyodide
    # exactement le JSON de la commande.
    site, _, r = execution
    assert _charger("reference_dcg2023").DATE == DATE_DCG
    d = site / "dcg2023"
    sortie = tmp_path / "dcg.json"
    commande = subprocess.run(
        [sys.executable, "-m", "controle_financier", str(d / "dcg2023_marine_services.csv"),
         "--precedente", str(d / "dcg2023_marine_services_2021.csv"),
         "--informations", str(d / "dcg2023_marine_services_informations.toml"),
         "--date", DATE_DCG, "-o", str(sortie)], capture_output=True, text=True, timeout=60)
    assert commande.returncode == 0, commande.stderr
    assert r["json_dcg"].encode("utf-8") == sortie.read_bytes()


def test_cas_dcg_conventions_du_sujet_dans_pyodide_meme_json_que_la_commande(execution, tmp_path):
    # Option « Conventions du sujet » : même JSON que la commande avec --config plan_sig_conventions_dcg2023.toml.
    site, _, r = execution
    d = site / "dcg2023"
    sortie = tmp_path / "dcg_sujet.json"
    commande = subprocess.run(
        [sys.executable, "-m", "controle_financier", str(d / "dcg2023_marine_services.csv"),
         "--precedente", str(d / "dcg2023_marine_services_2021.csv"),
         "--informations", str(d / "dcg2023_marine_services_informations.toml"),
         "--config", str(RACINE / "config" / "plan_sig_conventions_dcg2023.toml"),
         "--date", DATE_DCG, "-o", str(sortie)], capture_output=True, text=True, timeout=60)
    assert commande.returncode == 0, commande.stderr
    assert r["json_dcg_sujet"].encode("utf-8") == sortie.read_bytes()


def test_vue_du_cas_dcg_identique_dans_pyodide(execution):
    _, _, r = execution
    sys.path.insert(0, str(RACINE / "web"))
    vue_page = _charger("vue_page")
    assert r["vue_dcg"] == vue_page.vue(json.loads(r["json_dcg"]), "dcg2023")
