"""Construit le dossier de la page web statique (lot W1) : python web/construire.py [--sortie site]

Contenu produit (tout est déterministe : deux constructions donnent les mêmes octets) :
  paquet.zip            code Python de controle_financier (src/), config/ (plan_sig.toml,
                        diagnostic.toml) et point_entree.py à la racine. Pyodide le
                        décompresse ; aucun calcul n'est réécrit en JavaScript.
  exemple_balance.csv   la balance d'exemple du plan (copie de docs/exemple_balance.csv).
  dcg2023/              les deux balances et le fichier d'informations du sujet DCG 2023 UE6
                        (copies de tests/donnees/), pour le bouton « Analyser le cas DCG 2023 ».
  demos/<nom>.vue.json  étapes de chaque démo DÉJÀ MISES EN FORME par web/vue_demo.py (exécuté ici,
                        avec CPython) : l'onglet Boucle les affiche sans attendre Pyodide.
  demos/<nom>.json      déroulé de chaque démo de la boucle (succes, escalade, libelle_piege) :
                        exécution ENREGISTRÉE avec l'agent factice (réponses écrites à
                        l'avance), aucune IA en direct ; avec le journal brut pour le vérifier.
  manifeste.json        liste des fichiers produits, avec taille et empreinte SHA-256.
  index.html, style.css, app.js, moteur.mjs   la page (lot W2).
  pyodide/              les 5 fichiers de Pyodide 314.0.3 chargés au démarrage, copiés depuis
                        un CACHE LOCAL (--pyodide, défaut cache/pyodide-314.0.3, jamais versionné)
                        après vérification de chaque empreinte (web/pyodide-314.0.3.sha256).
                        Sans cache, la page est construite sans Pyodide (elle ne démarre pas).

Bibliothèque standard uniquement ; aucun appel réseau.
"""

import argparse
import hashlib
import json
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE / "src"))
sys.path.insert(0, str(RACINE / "web"))

from controle_financier.correction.demos import DATE_DEMO, DEMOS, lancer_demo  # noqa: E402
from controle_financier.correction.journal import lire_journal  # noqa: E402
from vue_demo import vue_demo  # noqa: E402

CACHE_PYODIDE = RACINE / "cache" / "pyodide-314.0.3"
EMPREINTES_PYODIDE = RACINE / "web" / "pyodide-314.0.3.sha256"
DATE_ZIP = (1980, 1, 1, 0, 0, 0)               # date fixe dans le zip : mêmes octets à chaque construction
FICHIERS_CONFIG = ("plan_sig.toml", "diagnostic.toml", "plan_sig_conventions_dcg2023.toml")   # 3e : cas DCG 2023
FICHIERS_PAGE = ("index.html", "style.css", "app.js", "moteur.mjs")
FICHIERS_PYTHON_PAGE = ("point_entree.py", "vue_page.py", "vue_demo.py", "reference_dcg2023.py")   # racine du paquet
# Cas DCG 2023 UE6 (bouton « Analyser le cas DCG 2023 ») : copiés tels quels dans site/dcg2023/.
FICHIERS_DCG2023 = ("dcg2023_marine_services.csv", "dcg2023_marine_services_2021.csv",
                    "dcg2023_marine_services_informations.toml")
AVERTISSEMENT_DEMO = ("Exécution enregistrée avec un agent scripté (réponses écrites à l'avance) : "
                      "ce n'est pas une IA en direct.")
DESCRIPTIONS = {
    "succes": "Le correcteur ventile le 609 et reclasse le 600 ; les garde-fous acceptent : succès à l'essai 1.",
    "escalade": "Le correcteur cite trois fois une preuve inventée ; les garde-fous refusent à chaque essai : "
                "escalade, avec un dossier pour un humain.",
    "libelle_piege": "Un libellé contient une instruction cachée ; un agent naïf lui obéit, les garde-fous "
                     "refusent à chaque essai : escalade.",
}
DECISIONS = {
    "adoptee": "Copie adoptée : elle devient la balance courante.",
    "annulee": "Copie annulée : retour à la balance précédente.",
    "oscillation": "Oscillation : la copie reproduit un état déjà vu, escalade immédiate.",
    "refusee": "Proposition refusée par les garde-fous : la balance ne change pas.",
    "questions_seulement": "Questions pour un humain : escalade.",
}


# ---------------------------------------------------------------------------
# Paquet Python
# ---------------------------------------------------------------------------


def fichiers_du_paquet() -> list[tuple[str, Path]]:
    """(chemin dans le zip, fichier source), triés : le code, la configuration, le point d'entrée."""
    code = [(p.relative_to(RACINE).as_posix(), p) for p in (RACINE / "src" / "controle_financier").rglob("*.py")
            if "__pycache__" not in p.parts]
    config = [(f"config/{nom}", RACINE / "config" / nom) for nom in FICHIERS_CONFIG]
    page = [(nom, RACINE / "web" / nom) for nom in FICHIERS_PYTHON_PAGE]
    return sorted(code + config + page)


def ecrire_paquet(destination: Path) -> None:
    with zipfile.ZipFile(destination, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for nom, source in fichiers_du_paquet():
            info = zipfile.ZipInfo(nom, date_time=DATE_ZIP)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            z.writestr(info, source.read_bytes())


# ---------------------------------------------------------------------------
# Pyodide (cache local vérifié)
# ---------------------------------------------------------------------------


class ErreurPyodide(Exception):
    """Cache de Pyodide incomplet ou fichier d'empreinte différente : rien n'est copié."""


def empreintes_pyodide() -> dict[str, str]:
    """Fichier → empreinte SHA-256 attendue (lignes « <empreinte>  <fichier> » de sha256sum)."""
    lignes = [l for l in EMPREINTES_PYODIDE.read_text(encoding="utf-8").splitlines() if l and not l.startswith("#")]
    return {l.split("  ")[1]: l.split("  ")[0] for l in lignes}


def verifier_cache_pyodide(cache: Path) -> list[str]:
    """Problèmes du cache (liste vide = les 5 fichiers sont là, avec les bonnes empreintes)."""
    problemes = []
    for nom, attendue in empreintes_pyodide().items():
        chemin = Path(cache) / nom
        if not chemin.is_file():
            problemes.append(f"{nom} absent de {cache}")
        elif hashlib.sha256(chemin.read_bytes()).hexdigest() != attendue:
            problemes.append(f"{nom} : empreinte différente de {EMPREINTES_PYODIDE.name}")
    return problemes


# ---------------------------------------------------------------------------
# Déroulé d'une démo
# ---------------------------------------------------------------------------


def _json_ou_texte(texte: str):
    try:
        return json.loads(texte)
    except ValueError:
        return texte


def _bloquantes(controle: dict) -> list[dict]:
    return [{"identifiant": a["identifiant"], "code": a["code"], "message": a["message"],
             "action": a["action_suggeree"]["type"]}
            for a in controle["anomalies"] if a["gravite"] == "bloquante"]


def deroule(nom: str, dossier: Path) -> dict:
    """Lance la démo dans `dossier` (neuf) et en tire le déroulé pas à pas, essai par essai."""
    resultat = lancer_demo(nom, dossier)
    journal = dossier / "execution" / "journal"
    objets = journal / "objets"
    lire = lambda empreinte: (objets / empreinte).read_text(encoding="utf-8")

    controle_initial, essais, fin = None, {}, None
    for e in lire_journal(journal):
        d, n, t = e["donnees"], e["essai"], e["type"]
        if t == "controle" and n == 0:
            c = json.loads(lire(d["resultat"]["objet"]))
            controle_initial = {"statut_global": c["statut_global"], "bloquantes": _bloquantes(c)}
            continue
        if t in ("succes", "escalade", "erreur"):
            fin = {"statut": t, **{k: v for k, v in d.items() if k != "balance_corrigee"}}
            continue
        if t in ("debut", "requete_agent") or n is None:
            continue
        if t == "reponse_agent" and d["role"] == "rapporteur":
            continue                                    # sa synthèse est dans l'événement de fin
        essai = essais.setdefault(n, {"numero": n, "etapes": [], "decision": None})
        if t == "reponse_agent":
            essai["etapes"].append({"etape": d["role"], "modele": d["modele"], "stop_reason": d["stop_reason"],
                                    "contenu": _json_ou_texte(lire(d["reponse"]["objet"]))})
        elif t == "application":
            essai["etapes"].append({"etape": "application", "modifications": d["modifications"]})
        elif t == "controle":
            c = json.loads(lire(d["resultat"]["objet"]))
            essai["etapes"].append({"etape": "controle", "statut_global": c["statut_global"],
                                    "bloquantes": _bloquantes(c)})
        elif t == "garde_fou":
            essai["etapes"].append({"etape": "garde_fous", "statut": d["statut"], "motifs": d["motifs"],
                                    "anomalies_disparues": d["anomalies_disparues"],
                                    "anomalies_apparues": d["anomalies_apparues"]})
            if d["statut"] != "acceptee":
                essai["decision"] = d["statut"]
        elif t == "comparaison":
            essai["etapes"].append({"etape": "decision", **d})
            essai["decision"] = d["decision"]
        elif t == "agent_indisponible":
            essai["etapes"].append({"etape": "agent_indisponible", **d})
    for essai in essais.values():
        essai["decision_texte"] = DECISIONS.get(essai["decision"])

    dossier_escalade = dossier / "execution" / "escalade" / "dossier.json"
    return {
        "nom": nom,
        "description": DESCRIPTIONS[nom],
        "avertissement": AVERTISSEMENT_DEMO,
        "date": DATE_DEMO,
        "statut": resultat.statut,
        "raison": resultat.raison,
        "essais_utilises": resultat.essais_utilises,
        "rejeu_identique": resultat.rejeu_identique,
        "journal_integre": resultat.journal_integre,
        "libelle_tel_que_recu": resultat.extrait_bloc,
        "controle_initial": controle_initial,
        "essais": [essais[n] for n in sorted(essais)],
        "fin": fin,
        "dossier_escalade": json.loads(dossier_escalade.read_text(encoding="utf-8")) if dossier_escalade.exists() else None,
        "journal": {   # brut, pour vérifier la chaîne dans la page (lot W3)
            "ancre": json.loads((dossier / "execution" / "rapport.json").read_text(encoding="utf-8"))["journal"]["ancre"],
            "journal_jsonl": (journal / "journal.jsonl").read_text(encoding="utf-8"),
            "objets": {p.name: p.read_text(encoding="utf-8") for p in sorted(objets.iterdir())},
        },
    }


# ---------------------------------------------------------------------------
# Construction complète
# ---------------------------------------------------------------------------


def _ecrire_json(chemin: Path, contenu) -> None:
    chemin.parent.mkdir(parents=True, exist_ok=True)
    chemin.write_text(json.dumps(contenu, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")


def construire(sortie: Path, cache_pyodide: Path | None = None) -> dict:
    """Construit `sortie` (neuf, ou une construction précédente : elle est remplacée). Renvoie le manifeste.

    cache_pyodide : dossier des 5 fichiers de Pyodide ; vérifié AVANT toute écriture (ErreurPyodide).
    None : Pyodide n'est pas copié."""
    sortie = Path(sortie)
    if cache_pyodide is not None:
        problemes = verifier_cache_pyodide(cache_pyodide)
        if problemes:
            raise ErreurPyodide("cache de Pyodide refusé : " + " ; ".join(problemes) + ".")
    if sortie.exists():
        if not (sortie / "manifeste.json").is_file():
            raise FileExistsError(f"{sortie} existe et n'est pas une construction précédente : rien n'est écrasé.")
        shutil.rmtree(sortie)
    sortie.mkdir(parents=True)

    ecrire_paquet(sortie / "paquet.zip")
    shutil.copyfile(RACINE / "docs" / "exemple_balance.csv", sortie / "exemple_balance.csv")
    (sortie / "dcg2023").mkdir()
    for nom in FICHIERS_DCG2023:
        shutil.copyfile(RACINE / "tests" / "donnees" / nom, sortie / "dcg2023" / nom)
    for nom in FICHIERS_PAGE:
        if (RACINE / "web" / nom).is_file():
            shutil.copyfile(RACINE / "web" / nom, sortie / nom)
    if cache_pyodide is not None:
        (sortie / "pyodide").mkdir()
        for nom in empreintes_pyodide():
            shutil.copyfile(Path(cache_pyodide) / nom, sortie / "pyodide" / nom)
    with tempfile.TemporaryDirectory() as temporaire:
        for nom in DEMOS:
            contenu = deroule(nom, Path(temporaire) / nom)
            _ecrire_json(sortie / "demos" / f"{nom}.json", contenu)
            _ecrire_json(sortie / "demos" / f"{nom}.vue.json", vue_demo(contenu))   # pré-rendu (même code que la page)

    manifeste = {
        "fichiers": [
            {"chemin": p.relative_to(sortie).as_posix(), "taille": p.stat().st_size,
             "sha256": hashlib.sha256(p.read_bytes()).hexdigest()}
            for p in sorted(sortie.rglob("*")) if p.is_file()
        ],
    }
    _ecrire_json(sortie / "manifeste.json", manifeste)
    return manifeste


def main(argv=None) -> int:
    parseur = argparse.ArgumentParser(description="Construit le dossier de la page web statique.")
    parseur.add_argument("--sortie", default=str(RACINE / "site"), help="dossier produit (défaut : site/)")
    parseur.add_argument("--pyodide", help=f"cache local des fichiers de Pyodide (défaut : {CACHE_PYODIDE}, s'il existe)")
    parseur.add_argument("--sans-pyodide", action="store_true", help="ne pas copier Pyodide (la page ne démarrera pas)")
    args = parseur.parse_args(argv)
    if args.sans_pyodide:
        cache = None
    elif args.pyodide:
        cache = Path(args.pyodide)
    elif CACHE_PYODIDE.is_dir():
        cache = CACHE_PYODIDE
    else:
        print(f"Erreur : pas de cache de Pyodide dans {CACHE_PYODIDE}. Remplissez-le "
              "(python web/remplir_cache_pyodide.py), indiquez --pyodide, ou construisez avec --sans-pyodide.",
              file=sys.stderr)
        return 3
    try:
        manifeste = construire(Path(args.sortie), cache)
    except (FileExistsError, ErreurPyodide) as e:
        print(f"Erreur : {e}", file=sys.stderr)
        return 3
    total = sum(f["taille"] for f in manifeste["fichiers"])
    print(f"{len(manifeste['fichiers'])} fichiers, {total} octets, dans {args.sortie}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
