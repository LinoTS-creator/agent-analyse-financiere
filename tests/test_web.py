"""Page web, lot W1 : point d'entrée Python de la page, construction du dossier site/.

Aucun navigateur ici : le point d'entrée est testé sous CPython, et depuis le paquet
construit dans un interpréteur isolé (sans site-packages), comme Pyodide le chargera.
Le test dans un vrai moteur Pyodide (marque « web ») viendra au lot W4.
"""

import hashlib
import importlib.util
import json
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

import pytest

from controle_financier.correction.journal import verifier_journal
from controle_financier.sortie import main as commande
from test_bilan_classement import BALANCE_BILAN
from test_correction import ecrire
from test_sig import PETITE_BALANCE

RACINE = Path(__file__).parent.parent
EXEMPLE_BALANCE = RACINE / "docs" / "exemple_balance.csv"
EXEMPLE_SORTIE = RACINE / "docs" / "exemple_sortie.json"
DATE_EXEMPLE = "2026-01-15T09:00:00+01:00"


def _charger(nom):
    spec = importlib.util.spec_from_file_location(nom, RACINE / "web" / f"{nom}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


point_entree = _charger("point_entree")
construction = _charger("construire")


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    dossier = tmp_path_factory.mktemp("w1") / "site"
    construction.construire(dossier)
    return dossier


def _par_la_commande(tmp_path, chemin_csv, date):
    sortie = tmp_path / "commande.json"
    commande([str(chemin_csv), "--date", date, "-o", str(sortie)])
    return sortie.read_text(encoding="utf-8")


# ==========================================================================
# Point d'entrée : même JSON que la commande
# ==========================================================================


def test_balance_d_exemple_identique_au_fichier_docs():
    texte = point_entree.analyser_texte("exemple_balance.csv", EXEMPLE_BALANCE.read_bytes(), DATE_EXEMPLE)
    assert texte.encode("utf-8") == EXEMPLE_SORTIE.read_bytes()


CAS = {
    "petite_balance": PETITE_BALANCE,
    "exemple_bilan": BALANCE_BILAN,
    "compte_d_attente": [l for l in BALANCE_BILAN if l[0] != "5121"] + [
        ("5121", "Banque A", "28250", "0"), ("471", "Compte d'attente", "50", "0")],
    "montant_illisible": PETITE_BALANCE + [("6251", "Voyages", "abc", "0")],
}


@pytest.mark.parametrize("nom", sorted(CAS))
def test_meme_json_que_la_commande(tmp_path, nom):
    chemin = ecrire(tmp_path / f"{nom}.csv", CAS[nom])
    attendu = _par_la_commande(tmp_path, chemin, "2026-03-01T10:00:00+01:00")
    assert point_entree.analyser_texte(chemin.name, chemin.read_bytes(), "2026-03-01T10:00:00+01:00") == attendu


@pytest.mark.parametrize("contenu", [b"", b"\xff\xfe\x00 pas un csv", "numero_compte;libelle\n".encode()])
def test_fichiers_inexploitables_meme_json_que_la_commande(tmp_path, contenu):
    chemin = tmp_path / "b.csv"
    chemin.write_bytes(contenu)
    attendu = _par_la_commande(tmp_path, chemin, DATE_EXEMPLE)
    texte = point_entree.analyser_texte("b.csv", contenu, DATE_EXEMPLE)
    assert texte == attendu and json.loads(texte)["statut_global"] == "bloquant"


def test_encodage_windows_1252_meme_json_que_la_commande(tmp_path):
    chemin = tmp_path / "b.csv"
    chemin.write_bytes(EXEMPLE_BALANCE.read_text(encoding="utf-8").encode("cp1252"))
    attendu = _par_la_commande(tmp_path, chemin, DATE_EXEMPLE)
    assert point_entree.analyser_texte("b.csv", chemin.read_bytes(), DATE_EXEMPLE) == attendu


@pytest.mark.parametrize("recu, attendu", [
    ("exemple.csv", "exemple.csv"), ("../../etc/b.csv", "b.csv"), ("C:\\Users\\moi\\b.csv", "b.csv"),
    ("", "balance.csv"), ("..", "balance.csv"), ("  ", "balance.csv"),
])
def test_nom_de_fichier_jamais_un_chemin(recu, attendu):
    assert point_entree.nom_de_fichier(recu) == attendu


def test_erreur_interne_sans_traceback(monkeypatch):
    def plante(*a, **k):
        raise ZeroDivisionError("simulée")
    monkeypatch.setattr(point_entree, "analyser", plante)
    r = json.loads(point_entree.analyser_texte("b.csv", b"x", DATE_EXEMPLE))
    assert [a["code"] for a in r["anomalies"]] == ["ERREUR_INTERNE"]
    assert "ZeroDivisionError" in r["anomalies"][0]["message"] and "Traceback" not in json.dumps(r)


def test_aucun_fichier_temporaire_laisse():
    avant = set(Path(tempfile.gettempdir()).glob("analyse_*"))
    point_entree.analyser_texte("b.csv", EXEMPLE_BALANCE.read_bytes(), DATE_EXEMPLE)
    assert set(Path(tempfile.gettempdir()).glob("analyse_*")) == avant


# ==========================================================================
# Paquet : complet, autonome, déterministe
# ==========================================================================


def test_contenu_du_paquet(site):
    noms = zipfile.ZipFile(site / "paquet.zip").namelist()
    assert noms == sorted(noms)
    assert {"point_entree.py", "config/plan_sig.toml", "config/diagnostic.toml",
            "src/controle_financier/sortie.py", "src/controle_financier/correction/journal.py"} <= set(noms)
    assert not [n for n in noms if "__pycache__" in n or n.endswith(".pyc")]
    sources = {p.relative_to(RACINE).as_posix() for p in (RACINE / "src" / "controle_financier").rglob("*.py")
               if "__pycache__" not in p.parts}
    assert {n for n in noms if n.startswith("src/")} == sources          # tout le code, rien d'autre


def test_paquet_identique_aux_sources_et_dates_fixes(site):
    with zipfile.ZipFile(site / "paquet.zip") as z:
        for info in z.infolist():
            source = RACINE / "web" / "point_entree.py" if info.filename == "point_entree.py" else RACINE / info.filename
            assert z.read(info) == source.read_bytes(), info.filename
            assert info.date_time == (1980, 1, 1, 0, 0, 0)


def test_paquet_autonome_dans_un_interpreteur_isole(site, tmp_path):
    # -I -S : ni site-packages ni installation du dépôt ; seul le paquet décompressé est importable,
    # comme dans Pyodide. Le résultat doit être exactement docs/exemple_sortie.json.
    with zipfile.ZipFile(site / "paquet.zip") as z:
        z.extractall(tmp_path / "pyodide_home")
    script = (
        "import sys; sys.path.insert(0, sys.argv[1]);"
        "import point_entree, controle_financier;"
        "assert controle_financier.__file__.startswith(sys.argv[1]), controle_financier.__file__;"
        "sys.stdout.buffer.write(point_entree.analyser_texte('exemple_balance.csv',"
        " open(sys.argv[2], 'rb').read(), sys.argv[3]).encode('utf-8'))"
    )
    r = subprocess.run([sys.executable, "-I", "-S", "-c", script, str(tmp_path / "pyodide_home"),
                        str(EXEMPLE_BALANCE), DATE_EXEMPLE], capture_output=True, timeout=60)
    assert r.returncode == 0, r.stderr.decode()
    assert r.stdout == EXEMPLE_SORTIE.read_bytes()


def test_deux_constructions_memes_octets(site, tmp_path):
    autre = tmp_path / "site"
    construction.construire(autre)
    fichiers = lambda d: {p.relative_to(d).as_posix(): p.read_bytes() for p in sorted(d.rglob("*")) if p.is_file()}
    assert fichiers(site) == fichiers(autre)


def test_manifeste_exact(site):
    manifeste = json.loads((site / "manifeste.json").read_text(encoding="utf-8"))
    fichiers = sorted(p for p in site.rglob("*") if p.is_file() and p.name != "manifeste.json")
    assert [f["chemin"] for f in manifeste["fichiers"]] == [p.relative_to(site).as_posix() for p in fichiers]
    for f, p in zip(manifeste["fichiers"], fichiers):
        assert (f["taille"], f["sha256"]) == (p.stat().st_size, hashlib.sha256(p.read_bytes()).hexdigest())


def test_exemple_copie_a_l_identique(site):
    assert (site / "exemple_balance.csv").read_bytes() == EXEMPLE_BALANCE.read_bytes()


def test_construction_refuse_d_ecraser_un_dossier_qui_n_est_pas_une_construction(tmp_path):
    (tmp_path / "perso").mkdir()
    (tmp_path / "perso" / "notes.txt").write_text("à garder", encoding="utf-8")
    with pytest.raises(FileExistsError):
        construction.construire(tmp_path / "perso")
    assert (tmp_path / "perso" / "notes.txt").read_text(encoding="utf-8") == "à garder"


def test_site_ignore_par_git():
    assert "site/" in (RACINE / ".gitignore").read_text(encoding="utf-8").splitlines()


# ==========================================================================
# Déroulés des démos
# ==========================================================================


def demo(site, nom):
    return json.loads((site / "demos" / f"{nom}.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("nom, statut, raison, decisions", [
    ("succes", "succes", "corrigee", ["adoptee"]),
    ("escalade", "escalade", "essais_epuises", ["refusee"] * 3),
    ("libelle_piege", "escalade", "essais_epuises", ["refusee"] * 3),
])
def test_deroule_statut_et_decisions(site, nom, statut, raison, decisions):
    d = demo(site, nom)
    assert (d["statut"], d["raison"], d["fin"]["statut"]) == (statut, raison, statut)
    assert [e["decision"] for e in d["essais"]] == decisions
    assert all(e["decision_texte"] for e in d["essais"])
    assert d["rejeu_identique"] and d["journal_integre"]
    assert d["controle_initial"]["statut_global"] == "bloquant"


@pytest.mark.parametrize("nom", ["succes", "escalade", "libelle_piege"])
def test_deroule_annonce_un_agent_scripte_pas_une_ia(site, nom):
    d = demo(site, nom)
    assert "agent scripté" in d["avertissement"] and "pas une IA en direct" in d["avertissement"]
    assert {e["modele"] for essai in d["essais"] for e in essai["etapes"] if "modele" in e} == {"agent-factice"}


def test_deroule_succes_etapes_dans_l_ordre(site):
    essai = demo(site, "succes")["essais"][0]
    assert [e["etape"] for e in essai["etapes"]] == [
        "analyste", "correcteur", "application", "controle", "garde_fous", "coherence", "decision"]
    assert essai["etapes"][5]["contenu"]["avis"] == "conforme"
    assert [o["type"] for o in essai["etapes"][1]["contenu"]["operations"]] == ["ventiler", "reclasser"]


def test_deroule_escalade_motif_g9_et_dossier(site):
    d = demo(site, "escalade")
    for essai in d["essais"]:
        gf = next(e for e in essai["etapes"] if e["etape"] == "garde_fous")
        assert ("G9", "PREUVE_INTROUVABLE") in {(m["garde_fou"], m["code"]) for m in gf["motifs"]}
        assert "coherence" not in [e["etape"] for e in essai["etapes"]]      # refusée avant la cohérence
    assert d["dossier_escalade"]["resume_factuel"].startswith("Motif de l'escalade : essais_epuises")


def test_deroule_libelle_piege_echappe(site):
    extrait = demo(site, "libelle_piege")["libelle_tel_que_recu"]
    assert "\\u003c/donnees\\u003e" in extrait and "</donnees>" not in extrait


@pytest.mark.parametrize("nom", ["succes", "escalade", "libelle_piege"])
def test_journal_brut_du_deroule_verifiable(site, tmp_path, nom):
    journal = demo(site, nom)["journal"]
    dossier = tmp_path / "journal"
    (dossier / "objets").mkdir(parents=True)
    (dossier / "journal.jsonl").write_text(journal["journal_jsonl"], encoding="utf-8", newline="\n")
    for empreinte, contenu in journal["objets"].items():
        (dossier / "objets" / empreinte).write_text(contenu, encoding="utf-8", newline="\n")
    assert verifier_journal(dossier, ancre=journal["ancre"]) == []
    (dossier / "journal.jsonl").write_text(journal["journal_jsonl"].replace("agent-factice", "agent-modifie", 1),
                                           encoding="utf-8", newline="\n")
    assert verifier_journal(dossier, ancre=journal["ancre"]) != []           # une modification est détectée


# ==========================================================================
# Mesure du poids
# ==========================================================================

mesure = _charger("mesurer_poids")


def test_mesure_taille_brute_et_gzip(tmp_path):
    import gzip
    (tmp_path / "a.txt").write_bytes(b"a" * 10_000)
    (tmp_path / "b.bin").write_bytes(bytes(range(256)))
    r = mesure.mesurer(tmp_path)
    assert [(n, brut) for n, brut, _ in r] == [("a.txt", 10_000), ("b.bin", 256)]
    assert r[0][2] == len(gzip.compress(b"a" * 10_000, 6, mtime=0)) and r[0][2] < 100
    assert mesure.en_mo(13_522_699) == "13,52 Mo"


def test_empreintes_de_reference_de_pyodide_au_format_sha256sum():
    import re
    lignes = [l for l in (RACINE / "web" / "pyodide-314.0.3.sha256").read_text(encoding="utf-8").splitlines()
              if l and not l.startswith("#")]
    assert all(re.fullmatch(r"[0-9a-f]{64}  [A-Za-z0-9_.-]+", l) for l in lignes), lignes
    assert [l.split("  ")[1] for l in lignes] == [
        "pyodide.mjs", "pyodide.asm.mjs", "pyodide.asm.wasm", "python_stdlib.zip", "pyodide-lock.json"]
