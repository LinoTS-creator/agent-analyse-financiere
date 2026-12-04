"""Rapprochement avec le corrigé officiel du DCG 2023 UE6, cas MARINE SERVICES (page web, lot F3).

Chaque valeur « corrigé » vient du sujet ou du corrigé (la source est indiquée) ; les mêmes
valeurs sont vérifiées par les tests de référence (tests/test_reference_dcg2023*.py).
La valeur de l'outil est lue dans le JSON de l'analyse, jamais recalculée ici.
Écart = valeur de l'outil arrondie à la précision du sujet − valeur du corrigé.

Deux configurations au choix (sélecteur de la page) :
  « Conventions du sujet » (par défaut) : config/plan_sig_conventions_dcg2023.toml (VMP hors
      exploitation, écarts de conversion en exploitation) ; les 39 lignes sont identiques ;
  « Configuration de l'outil » : config/plan_sig.toml ; six écarts, tous dus à ces deux
      conventions et expliqués sous leur tableau.
La configuration utilisée est lue dans le JSON (meta.version_configuration).
"""

from decimal import ROUND_HALF_UP, Decimal

from controle_financier.diagnostic import nombre_en_texte

CAS = "dcg2023"
DOSSIER = "dcg2023"                         # dossier du site qui contient les trois fichiers
FICHIERS = {
    "balance": "dcg2023_marine_services.csv",                       # 2022 (N)
    "precedente": "dcg2023_marine_services_2021.csv",               # 2021 (N−1)
    "informations": "dcg2023_marine_services_informations.toml",    # documents 5 et 6
}
DATE = "2026-12-04T10:00:00+01:00"          # date fixe : même JSON que la commande, octet pour octet
CONFIGURATIONS = {"sujet_dcg2023": "plan_sig_conventions_dcg2023.toml", "outil": "plan_sig.toml"}
CONFIGURATION_PAR_DEFAUT = "sujet_dcg2023"
SUFFIXE_SUJET = "-conventions-dcg2023"      # fin de version_configuration de la configuration du sujet
EURO = Decimal("1")
DIXIEME = Decimal("0.1")
ZERO = Decimal("0")

ECARTS_CONVERSION = ("Le sujet classe les écarts de conversion en exploitation (actif 30 000, passif 45 000) ; "
                     "l'outil les classe hors exploitation : 45 000 − 30 000 = +15 000.")
BFRHE = ("Le sujet classe les VMP (11 000) hors exploitation et les écarts de conversion en exploitation ; "
         "l'outil met les VMP en trésorerie et les écarts de conversion hors exploitation : "
         "−11 000 + 30 000 − 45 000 = −26 000.")
TRESORERIE = "L'outil compte les VMP (11 000) dans la trésorerie ; le sujet les classe hors exploitation."
PARTIE_2_A = ("Variations des écarts de conversion (actif +30 000, passif +45 000) : en exploitation pour le sujet, "
              "hors exploitation pour l'outil : 30 000 − 45 000 = −15 000.")
PARTIE_2_B = ("Variation des VMP (+9 000) en trésorerie pour l'outil ; écarts de conversion hors exploitation "
              "pour l'outil (−30 000 + 45 000) : 9 000 + 15 000 = +24 000.")
PARTIE_2_C = "Variation des VMP (+9 000, un besoin) comptée en trésorerie par l'outil."


def _comparaison(r, categorie, code, champ):
    return next(x[champ] for x in r["comparaison"]["lignes"] if x["categorie"] == categorie and x["code"] == code)


def _ligne_p1(r, code):
    p = r["tableau_financement"]["partie_1"]
    return next(x["montant"] for x in p["emplois"] + p["ressources"] if x["code"] == code)


def _groupe_p2(r, code):
    return next(g["solde"] for g in r["tableau_financement"]["partie_2"]["groupes"] if g["code"] == code)


SIG = (
    ("marge_commerciale", "Marge commerciale"), ("production_exercice", "Production de l'exercice"),
    ("valeur_ajoutee", "Valeur ajoutée"), ("excedent_brut_exploitation", "Excédent brut d'exploitation"),
    ("resultat_exploitation", "Résultat d'exploitation"), ("resultat_financier", "Résultat financier"),
    ("resultat_courant_avant_impot", "Résultat courant avant impôt"),
    ("resultat_exceptionnel", "Résultat exceptionnel"), ("resultat_net", "Résultat net"),
)
SIG_2022 = ("1055000", "413200", "1069200", "316200", "196200", "-168000", "28200", "-6700", "12000")
ECARTS_PCT = ("3.4", "25.2", "1.9", "13.1", "35.8", "72.3", "-40.0", "570.0", "-63.6")

# (groupe, libellé, source, valeur du corrigé, lecture dans le JSON, unité, précision, explication)
LIGNES = (
    ("Soldes intermédiaires de gestion 2022", "Chiffre d'affaires", "Document 3", "2318200",
     lambda r: _comparaison(r, "chiffre_affaires", "chiffre_affaires", "n"), "€", EURO, None),
    *(("Soldes intermédiaires de gestion 2022", libelle, "Document 3", attendu,
       (lambda code: lambda r: r["sig"][code]["montant"])(code), "€", EURO, None)
      for (code, libelle), attendu in zip(SIG, SIG_2022)),
    ("Évolution 2022 / 2021", "Chiffre d'affaires", "Document 3, écart %", "12.5",
     lambda r: _comparaison(r, "chiffre_affaires", "chiffre_affaires", "variation_pct"), "%", DIXIEME, None),
    *(("Évolution 2022 / 2021", libelle, "Document 3, écart %", attendu,
       (lambda code: lambda r: _comparaison(r, "sig", code, "variation_pct"))(code), "%", DIXIEME, None)
      for (code, libelle), attendu in zip(SIG, ECARTS_PCT)),
    ("CAF et ratios 2022", "Capacité d'autofinancement", "Document 6", "199200",
     lambda r: r["caf"]["soustractive"]["montant"], "€", EURO, None),
    ("CAF et ratios 2022", "Taux de marge commerciale", "Document 4", "54.7",
     lambda r: r["ratios"]["taux_marge_commerciale"]["valeur"], "%", DIXIEME, None),
    ("CAF et ratios 2022", "Taux de marge brute d'exploitation", "Document 4", "13.6",
     lambda r: r["ratios"]["taux_ebe"]["valeur"], "%", DIXIEME, None),
    ("CAF et ratios 2022", "Taux de marge bénéficiaire", "Document 4", "0.5",
     lambda r: r["ratios"]["rentabilite_nette"]["valeur"], "%", DIXIEME, None),
    ("Bilan fonctionnel 2022", "Fonds de roulement net global", "Corrigé, question 2", "1011000",
     lambda r: r["bilan_fonctionnel"]["fr"], "€", EURO, None),
    ("Bilan fonctionnel 2022", "BFR d'exploitation", "Corrigé, question 2", "1243000",
     lambda r: r["bilan_fonctionnel"]["bfre"], "€", EURO, ECARTS_CONVERSION),
    ("Bilan fonctionnel 2022", "BFR hors exploitation", "Corrigé, question 2", "22000",
     lambda r: r["bilan_fonctionnel"]["bfrhe"], "€", EURO, BFRHE),
    ("Bilan fonctionnel 2022", "Trésorerie nette", "Corrigé, question 2", "-254000",
     lambda r: r["bilan_fonctionnel"]["tresorerie_nette"]["par_tresorerie_active_moins_passive"], "€", EURO,
     TRESORERIE),
    ("Tableau de financement, partie 1", "Distributions mises en paiement", "Corrigé, question 4", "20000",
     lambda r: _ligne_p1(r, "distributions"), "€", EURO, None),
    ("Tableau de financement, partie 1", "Remboursements de dettes financières", "Corrigé, question 4", "90000",
     lambda r: _ligne_p1(r, "remboursements_dettes_financieres"), "€", EURO, None),
    ("Tableau de financement, partie 1", "Augmentation des autres capitaux propres", "Corrigé, question 4", "90000",
     lambda r: _ligne_p1(r, "augmentation_autres_capitaux_propres"), "€", EURO, None),
    ("Tableau de financement, partie 1", "Augmentation de capital", "Document 6", "50000",
     lambda r: _ligne_p1(r, "augmentation_capital"), "€", EURO, None),
    ("Tableau de financement, partie 1", "Total des emplois", "Document 6", "370500",
     lambda r: r["tableau_financement"]["partie_1"]["total_emplois"], "€", EURO, None),
    ("Tableau de financement, partie 1", "Total des ressources", "Document 6", "719500",
     lambda r: r["tableau_financement"]["partie_1"]["total_ressources"], "€", EURO, None),
    ("Tableau de financement, partie 1", "Variation du fonds de roulement", "Document 6", "349000",
     lambda r: r["tableau_financement"]["partie_1"]["variation_fr"], "€", EURO, None),
    ("Tableau de financement, partie 2", "A. Variation nette « exploitation »", "Document 6", "-291400",
     lambda r: _groupe_p2(r, "exploitation"), "€", EURO, PARTIE_2_A),
    ("Tableau de financement, partie 2", "B. Variation nette « hors exploitation »", "Document 6", "-31600",
     lambda r: _groupe_p2(r, "hors_exploitation"), "€", EURO, PARTIE_2_B),
    ("Tableau de financement, partie 2", "C. Variation nette « trésorerie »", "Document 6", "-26000",
     lambda r: _groupe_p2(r, "tresorerie"), "€", EURO, PARTIE_2_C),
    ("Tableau de financement, partie 2", "A + B + C", "Document 6", "-349000",
     lambda r: r["tableau_financement"]["partie_2"]["total"], "€", EURO, None),
)


def _texte(valeur: Decimal, unite: str, precision: Decimal) -> str:
    """À la précision du sujet : « 1 055 000 € », « −40,0 % » (le zéro final est gardé)."""
    texte = format(valeur.quantize(precision, rounding=ROUND_HALF_UP), "f")
    signe, texte = ("-", texte[1:]) if texte.startswith("-") else ("", texte)
    entier, _, fraction = texte.partition(".")
    groupes = []
    while len(entier) > 3:
        groupes.insert(0, entier[-3:])
        entier = entier[:-3]
    groupes.insert(0, entier)
    return f"{signe}{' '.join(groupes)}{',' + fraction if fraction else ''} {unite}"


def ecarts(r) -> list[dict]:
    """Une entrée par ligne : valeurs exactes (Decimal) et écart, pour la vue et les tests."""
    resultat = []
    for groupe, libelle, source, attendu, lire, unite, precision, explication in LIGNES:
        brut = lire(r)
        outil = None if brut is None else Decimal(brut)
        ecart = None if outil is None else outil.quantize(precision, rounding=ROUND_HALF_UP) - Decimal(attendu)
        resultat.append({"groupe": groupe, "libelle": libelle, "source": source, "corrige": Decimal(attendu),
                         "outil": outil, "ecart": ecart, "unite": unite, "precision": precision,
                         "explication": explication})
    return resultat


def rapprochement(r) -> dict:
    """Bloc de la page : un tableau par groupe, corrigé et outil côte à côte ; sous chaque tableau,
    une note par écart non nul (hors du tableau : lisible sur téléphone)."""
    sujet = (r["meta"]["version_configuration"] or "").endswith(SUFFIXE_SUJET)
    if sujet:
        intro = ("Valeurs du sujet et du corrigé officiel, à côté de celles calculées par l'outil sur les mêmes "
                 "données, avec les conventions du sujet (VMP hors exploitation, écarts de conversion en "
                 "exploitation). Les pourcentages sont comparés à 0,1 près, comme dans le sujet.")
    else:
        intro = ("Valeurs du sujet et du corrigé officiel, à côté de celles calculées par l'outil sur les mêmes "
                 "données. L'outil garde sa propre configuration : les écarts du bilan fonctionnel et de la "
                 "partie 2 viennent de deux conventions du sujet (VMP hors exploitation, écarts de conversion en "
                 "exploitation), expliquées sous chaque tableau. Les pourcentages sont comparés à 0,1 près, "
                 "comme dans le sujet.")
    toutes = ecarts(r)
    identiques = sum(1 for e in toutes if e["ecart"] == ZERO)
    bilan = f"{identiques} lignes identiques sur {len(toutes)}"
    if identiques < len(toutes):
        bilan += f" ; {len(toutes) - identiques} écarts, expliqués sous leur tableau"
    blocs = [{"type": "paragraphe", "classe": "explication", "texte": intro},
             {"type": "paragraphe", "classe": "bandeau statut-ok" if identiques == len(toutes) else "bandeau statut-avertissements",
              "texte": f"Configuration : {r['meta']['version_configuration']}. {bilan}."}]
    groupes: dict[str, list] = {}
    notes: dict[str, list] = {}
    for e in toutes:
        if e["ecart"] is None:
            ecart = "Valeur absente"
        elif e["ecart"] == ZERO:
            ecart = "Identique" + (" à 0,1 près" if e["precision"] == DIXIEME else "")
        else:
            ecart = ("+" if e["ecart"] > 0 else "") + _texte(e["ecart"], e["unite"], e["precision"])
        outil = "—" if e["outil"] is None else nombre_en_texte(e["outil"], e["unite"])
        groupes.setdefault(e["groupe"], []).append(
            [e["libelle"], e["source"], _texte(e["corrige"], e["unite"], e["precision"]), outil, ecart])
        if e["ecart"] != ZERO:
            notes.setdefault(e["groupe"], []).append(
                f"{e['libelle']} ({ecart}) : {e['explication'] or 'écart non expliqué.'}")
    for groupe, lignes in groupes.items():
        blocs.append({"type": "paragraphe", "classe": "sous-titre", "texte": groupe})
        blocs.append({"type": "tableau", "entetes": ["Élément", "Source", "Corrigé", "Outil", "Écart"],
                      "lignes": lignes, "numeriques": [2, 3, 4]})
        blocs += [{"type": "paragraphe", "classe": "note", "texte": note} for note in notes.get(groupe, [])]
    return {"id": "rapprochement", "titre": "Rapprochement avec le corrigé officiel", "blocs": blocs}
