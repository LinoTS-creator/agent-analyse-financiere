"""Vue de la page web : du JSON 1.2 de l'analyse à des blocs de TEXTE déjà mis en forme.

Toute la mise en forme est ici, en Python (testée par pytest) ; le JavaScript de la page ne
fait qu'afficher ces blocs, avec textContent. Aucun calcul n'est refait : chaque valeur vient
du JSON produit par la commande.

Forme d'une vue :
    {"statut": {"code", "texte"}, "chiffres_cles": [tuile, …], "cascade": cascade | None,
     "diagnostic": diagnostic | None, "sections": [section, …]}
    tuile      = {"code", "libelle", "valeur", "etat": "ok" | "attention" | "neutre", "indication"}
    cascade    = {"titre", "resume", "etapes": [étape, …], "zero", "tableau": bloc tableau}
    étape      = {"libelle", "type": "total" | "sous_total" | "hausse" | "baisse", "texte",
                  "debut", "fin"}   (debut, fin, zero : positions de 0 à 1 sur l'axe, en texte)
    diagnostic = {"avertissement", "aucun": texte | None, "cartes": [carte, …]}
    carte      = {"titre", "solidite", "solidite_texte", "constat", "piste",
                  "conditions": [{"indicateur", "valeur", "seuil"}]}
    section    = {"id", "titre", "ouvert": bool, "blocs": [bloc, …]}
    bloc       = {"type": "paragraphe", "texte", "classe"?}
               | {"type": "tableau", "entetes": [texte], "lignes": [[texte]], "numeriques": [indices]}
               | {"type": "sous_section", "titre", "blocs": [bloc, …]}
Montants au format français : « 1 234,56 € » (montant_fr).
"""

import json
from decimal import ROUND_HALF_UP, Decimal

from controle_financier.diagnostic import nombre_en_texte

STATUTS = {"ok": "OK", "avertissements": "Avertissements", "bloquant": "Bloquant"}
GRAVITES = {"bloquante": "Bloquante", "avertissement": "Avertissement", "information": "Information"}
STATUTS_CONTROLE = {"conforme": "Conforme", "non_conforme": "Non conforme",
                    "non_concluant": "Non concluant", "non_execute": "Non exécuté"}
SOLIDITES = {"forte": "Forte", "moyenne": "Moyenne", "fragile": "Fragile"}
UNITES = {"%": "%", "années": "années", "jours": "jours", "€": "€"}
TIRET = "—"


def montant_fr(texte: str | None, unite: str = "€") -> str:
    """« 1234.56 » → « 1 234,56 € » ; None → « — »."""
    return TIRET if texte is None else nombre_en_texte(Decimal(texte), UNITES[unite])


def oui_non(valeur) -> str:
    return TIRET if valeur is None else ("oui" if valeur else "non")


def _p(texte, classe=None):
    bloc = {"type": "paragraphe", "texte": texte}
    if classe:
        bloc["classe"] = classe
    return bloc


def _tableau(entetes, lignes, numeriques=()):
    return {"type": "tableau", "entetes": list(entetes),
            "lignes": [[TIRET if c is None else str(c) for c in l] for l in lignes], "numeriques": list(numeriques)}


def _sous(titre, blocs):
    return {"type": "sous_section", "titre": titre, "blocs": blocs}


def _non_calcule(resultat, phrase):
    """phrase : « Les SIG ne sont pas calculés », « La CAF n'est pas calculée »…"""
    if resultat["statut_global"] == "bloquant":
        return _p(f"{phrase}, car une anomalie bloquante existe (voir « Anomalies »).", "attention")
    return _p(f"{phrase} (voir « Anomalies »).", "attention")


# ---------------------------------------------------------------------------
# Sections
# ---------------------------------------------------------------------------


def _section_statut(r):
    m, e = r["meta"], r["equilibre"]
    blocs = []        # le statut global est affiché en bandeau au-dessus des sections
    if e is None:
        blocs.append(_p("Équilibre : non contrôlé, le fichier est inexploitable.", "attention"))
    else:
        blocs.append(_tableau(("Contrôle", "Valeur"), [
            ("Total des débits", montant_fr(e["total_debit"])),
            ("Total des crédits", montant_fr(e["total_credit"])),
            ("Écart (crédits − débits)", montant_fr(e["ecart"])),
            ("Balance équilibrée (à 0,01 € près)", oui_non(e["equilibree"])),
            ("Nombre de lignes", e["nombre_lignes"]),
            ("Balance partielle", oui_non(e["partiel"])),
            ("Lignes exclues", e["lignes_exclues"]),
        ], numeriques=(1,)))
    if r["cloture"] is not None:
        blocs.append(_p(f"État de clôture : {r['cloture']['etat']}."))
    blocs.append(_sous("Traçabilité", [_tableau(("Élément", "Valeur"), [
        ("Fichier", m["fichier"]), ("Empreinte SHA-256 de la balance", m["sha256"]),
        ("Encodage", m["encodage"]), ("Date d'exécution", m["date_execution"]),
        ("Configuration", f"{m['referentiel']} {m['version_configuration']}" if m["referentiel"] else None),
        ("Règles du diagnostic", m["version_diagnostic"]),
        ("Format du JSON", m["version_format"]), ("Version de l'outil", m["version_outil"]),
    ])]))
    return {"id": "statut", "titre": "Statut et équilibre", "ouvert": False, "blocs": blocs}


def _detail_formule(f):
    return [
        _tableau(("Élément", "Signe", "Montant"),
                 [(c["element"], c["signe"], montant_fr(c["montant"])) for c in f["composantes"]], numeriques=(2,)),
        _tableau(("Compte", "Libellé", "Solde (débit − crédit)", "Contribution", "Ligne"),
                 [(c["numero_compte"], c["libelle"], montant_fr(c["solde"]), montant_fr(c["contribution"]), c["ligne"])
                  for c in f["comptes"]], numeriques=(2, 3, 4)),
    ]


def _section_sig(r):
    if r["sig"] is None:
        blocs = [_non_calcule(r, "Les SIG ne sont pas calculés")]
    else:
        blocs = [_tableau(("Solde intermédiaire de gestion", "Montant"),
                          [(s["libelle"], montant_fr(s["montant"])) for s in r["sig"].values()], numeriques=(1,))]
        blocs += [_sous(f"{s['libelle']} : {montant_fr(s['montant'])}", _detail_formule(s)) for s in r["sig"].values()]
    return {"id": "sig", "titre": "Soldes intermédiaires de gestion", "ouvert": False, "blocs": blocs}


def _section_caf(r):
    if r["caf"] is None:
        blocs = [_non_calcule(r, "La CAF n'est pas calculée")]
    else:
        noms = {"soustractive": "Méthode soustractive (depuis l'EBE)", "additive": "Méthode additive (depuis le résultat net)"}
        blocs = [_tableau(("Méthode", "CAF"), [(noms[k], montant_fr(f["montant"])) for k, f in r["caf"].items()],
                          numeriques=(1,))]
        blocs += [_sous(f"{noms[k]} : {montant_fr(f['montant'])}", _detail_formule(f)) for k, f in r["caf"].items()]
    return {"id": "caf", "titre": "Capacité d'autofinancement (deux méthodes)", "ouvert": False, "blocs": blocs}


def _section_bilan(r):
    b = r["bilan_fonctionnel"]
    if b is None:
        return {"id": "bilan", "titre": "Bilan fonctionnel", "ouvert": False, "blocs": [_non_calcule(r, "Le bilan fonctionnel n'est pas calculé")]}
    tn = b["tresorerie_nette"]
    blocs = [_tableau(("Indicateur", "Montant"), [
        ("Fonds de roulement (FR)", montant_fr(b["fr"])),
        ("Besoin en fonds de roulement d'exploitation (BFRE)", montant_fr(b["bfre"])),
        ("Besoin en fonds de roulement hors exploitation (BFRHE)", montant_fr(b["bfrhe"])),
        ("Besoin en fonds de roulement (BFR)", montant_fr(b["bfr"])),
        ("Trésorerie nette = FR − BFR", montant_fr(tn["par_fr_moins_bfr"])),
        ("Trésorerie nette = trésorerie active − trésorerie passive", montant_fr(tn["par_tresorerie_active_moins_passive"])),
        ("Résultat de l'exercice (ajouté aux ressources stables)", montant_fr(b["resultat_exercice"])),
    ], numeriques=(1,))]
    for masse in b["masses"].values():
        contenu = [_tableau(("Poste", "Montant"), [(p["libelle"], montant_fr(p["montant"])) for p in masse["postes"]]
                            + ([("Résultat de l'exercice", montant_fr(masse["resultat_exercice"]))]
                               if masse["resultat_exercice"] is not None else []), numeriques=(1,))]
        for p in masse["postes"]:
            if p["comptes"]:
                contenu.append(_sous(f"{p['libelle']} : {montant_fr(p['montant'])}", [_tableau(
                    ("Compte", "Libellé", "Solde (débit − crédit)", "Montant retenu", "Solde de sens inverse", "Ligne"),
                    [(c["numero_compte"], c["libelle"], montant_fr(c["solde"]), montant_fr(c["montant"]),
                      oui_non(c["solde_inverse"]), c["ligne"]) for c in p["comptes"]], numeriques=(2, 3, 5))]))
        blocs.append(_sous(f"{masse['libelle']} ({masse['cote']}) : {montant_fr(masse['montant'])}", contenu))
    return {"id": "bilan", "titre": "Bilan fonctionnel", "ouvert": False, "blocs": blocs}


def _section_ratios(r):
    if r["ratios"] is None:
        blocs = [_non_calcule(r, "Les ratios ne sont pas calculés")]
    else:
        blocs = [_tableau(("Ratio", "Valeur", "Formule", "Numérateur", "Dénominateur"), [
            (x["libelle"], "non calculable" if x["valeur"] is None else montant_fr(x["valeur"], x["unite"]),
             x["formule"], montant_fr(x["numerateur"]), montant_fr(x["denominateur"]))
            for x in r["ratios"].values()], numeriques=(1, 3, 4))]
    return {"id": "ratios", "titre": "Ratios", "ouvert": False, "blocs": blocs}


def _section_diagnostic(r):
    d = r["diagnostic"]
    if d is None:
        return {"id": "diagnostic", "titre": "Diagnostic", "ouvert": False, "blocs": [_non_calcule(r, "Le diagnostic n'est pas établi")]}
    blocs = [_p(d["avertissement"], "avertissement")]
    if not d["points_attention"]:
        blocs.append(_p("Aucun point d'attention : aucune règle ne se déclenche."))
    for p in d["points_attention"]:
        blocs.append(_sous(f"{p['libelle']} (solidité : {SOLIDITES[p['solidite']].lower()})", [
            _p(f"Constat : {p['constat']}"),
            _p(f"Piste : {p['piste']}"),
            _tableau(("Indicateur", "Valeur", "Condition"),
                     [(c["indicateur"], montant_fr(c["valeur"], c["unite"]),
                       f"{c['operateur']} {montant_fr(c['seuil'], c['unite'])}") for c in p["conditions"]],
                     numeriques=(1,)),
        ]))
    if d["regles_non_evaluees"]:
        blocs.append(_sous("Règles non évaluées", [_tableau(
            ("Règle", "Indicateurs", "Motif"),
            [(x["regle"], ", ".join(x["indicateurs"]), x["motif"]) for x in d["regles_non_evaluees"]])]))
    blocs.append(_p(f"Règles {d['version_diagnostic']}, empreinte {d['sha256_regles']}.", "discret"))
    return {"id": "diagnostic", "titre": "Diagnostic en détail (règles et empreinte)", "ouvert": False, "blocs": blocs}


def _section_controles(r):
    return {"id": "controles", "titre": "Contrôles croisés", "ouvert": False, "blocs": [_tableau(
        ("Contrôle", "Statut", "Attendu", "Obtenu", "Écart (obtenu − attendu)"),
        [(c["libelle"], STATUTS_CONTROLE[c["statut"]], montant_fr(c["attendu"]), montant_fr(c["obtenu"]),
          montant_fr(c["ecart"])) for c in r["controles_croises"]], numeriques=(2, 3, 4))]}


def _section_anomalies(r):
    if not r["anomalies"]:
        blocs = [_p("Aucune anomalie.")]
    else:
        blocs = [_tableau(
            ("Gravité", "Code", "Compte", "Ligne", "Message", "Action suggérée", "Correction par un agent", "Cibles possibles"),
            [(GRAVITES[a["gravite"]], a["code"], a["compte"], a["ligne"], a["message"], a["action_suggeree"]["type"],
              oui_non(a["action_suggeree"]["correction_par_agent_autorisee"]),
              ", ".join(a["action_suggeree"]["comptes_cibles_possibles"]) or None)
             for a in r["anomalies"]], numeriques=(3,))]
    nombre = len(r["anomalies"])
    return {"id": "anomalies", "titre": f"Anomalies ({nombre})", "ouvert": r["statut_global"] != "ok", "blocs": blocs}


# ---------------------------------------------------------------------------
# Chiffres clés, cascade des SIG, cartes du diagnostic (présentation seulement : chaque
# valeur vient du JSON ; la cascade ne fait que des différences entre montants publiés)
# ---------------------------------------------------------------------------

MOINS = "\u2212"          # signe moins typographique, pour les variations de la cascade
OPERATEURS = {"<": "<", "<=": "≤", ">": ">", ">=": "≥"}
INDICATEURS_BILAN = {"fr": "Fonds de roulement", "bfr": "Besoin en fonds de roulement",
                     "tresorerie_nette": "Trésorerie nette"}

# (code, libellé, indicateurs du diagnostic rattachés, contrôle croisé rattaché)
TUILES = (
    ("chiffre_affaires", "Chiffre d'affaires", (), None),
    ("excedent_brut_exploitation", "Excédent brut d'exploitation", ("taux_ebe",), None),
    ("resultat_net", "Résultat net", ("rentabilite_nette",), "resultat_net"),
    ("caf", "Capacité d'autofinancement", ("caf_sur_ca", "capacite_remboursement"), "caf"),
    ("fr", "Fonds de roulement", ("fr",), None),
    ("tresorerie_nette", "Trésorerie nette", ("tresorerie_nette",), "tresorerie_nette"),
)


def montant_court(valeur: Decimal | str | None, signe: bool = False) -> str:
    """Montant arrondi à l'euro : « 2 318 200 € » ; signe=True : « + 25 000 € », « − 875 000 € »."""
    if valeur is None:
        return TIRET
    entier = Decimal(valeur).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    texte = nombre_en_texte(abs(entier), "€", decimales=False)
    if signe:
        return ("+ " if entier >= 0 else MOINS + " ") + texte
    return ("-" if entier < 0 else "") + texte


def _composante(r, code_sig, element):
    sig = (r["sig"] or {}).get(code_sig)
    for c in (sig or {}).get("composantes", ()):
        if c["element"] == element:
            return Decimal(c["montant"])
    return None


def chiffre_affaires(r) -> Decimal | None:
    """CA = ventes de marchandises + production vendue (composantes publiées des SIG)."""
    ventes, production = _composante(r, "marge_commerciale", "ventes_marchandises"), \
        _composante(r, "production_exercice", "production_vendue")
    return None if ventes is None or production is None else ventes + production


def _valeur_tuile(r, code):
    if code == "chiffre_affaires":
        return chiffre_affaires(r)
    if code in ("excedent_brut_exploitation", "resultat_net"):
        return None if r["sig"] is None else Decimal(r["sig"][code]["montant"])
    if code == "caf":
        return None if r["caf"] is None else Decimal(r["caf"]["soustractive"]["montant"])
    b = r["bilan_fonctionnel"]
    if b is None:
        return None
    return Decimal(b["fr"] if code == "fr" else b["tresorerie_nette"]["par_fr_moins_bfr"])


def _etat_tuile(r, indicateurs, controle):
    d = r["diagnostic"]
    if d is not None:
        regles = [p["libelle"] for p in d["points_attention"]
                  if any(c["indicateur"] in indicateurs for c in p["conditions"])]
        if regles:
            return "attention", "Point d'attention : " + " ; ".join(regles)
    if controle is not None:
        c = next((c for c in r["controles_croises"] if c["code"] == controle), None)
        if c is not None and c["statut"] != "conforme":
            return "attention", "Contrôle croisé : " + STATUTS_CONTROLE[c["statut"]].lower()
    if d is not None and any(set(x["indicateurs"]) & set(indicateurs) for x in d["regles_non_evaluees"]):
        return "neutre", "Règle du diagnostic non évaluée"
    if indicateurs and d is not None:
        return "ok", "Aucun point d'attention" + (", contrôle croisé conforme" if controle else "")
    if controle is not None:
        return "ok", "Contrôle croisé conforme"
    return "neutre", "Base des taux de marge et de rentabilité"


def chiffres_cles(r) -> list[dict]:
    if r["sig"] is None:
        return []
    tuiles = []
    for code, libelle, indicateurs, controle in TUILES:
        valeur = _valeur_tuile(r, code)
        if valeur is None:
            etat, indication = "neutre", "Non calculé"
        else:
            etat, indication = _etat_tuile(r, indicateurs, controle)
        tuiles.append({"code": code, "libelle": libelle, "valeur": montant_court(valeur),
                       "etat": etat, "indication": indication})
    return tuiles


def _etapes_cascade(r):
    """(libellé, type, montant) : totaux publiés et variations entre eux, du CA au résultat net."""
    s = {k: Decimal(v["montant"]) for k, v in r["sig"].items()}
    ca = chiffre_affaires(r)
    va, ebe, re_, rcai, rexc, rn = (s["valeur_ajoutee"], s["excedent_brut_exploitation"], s["resultat_exploitation"],
                                    s["resultat_courant_avant_impot"], s["resultat_exceptionnel"], s["resultat_net"])
    etapes = [("Chiffre d'affaires", "total", ca)]
    cout = _composante(r, "marge_commerciale", "cout_achat_marchandises_vendues")
    stockee = _composante(r, "production_exercice", "production_stockee")
    immobilisee = _composante(r, "production_exercice", "production_immobilisee")
    consommations = _composante(r, "valeur_ajoutee", "consommations_tiers")
    detail = [cout, stockee, immobilisee, consommations]
    if None not in detail and ca - cout + stockee + immobilisee - consommations == va:
        etapes += [("Coût d'achat des marchandises vendues", None, -cout),
                   ("Production stockée et immobilisée", None, stockee + immobilisee),
                   ("Consommations en provenance des tiers", None, -consommations)]
    else:
        etapes.append(("Achats, consommations et production non vendue", None, va - ca))
    financier = "Résultat financier" if rcai - re_ == s["resultat_financier"] else "Résultat financier et quotes-parts"
    etapes += [
        ("Valeur ajoutée", "sous_total", va),
        ("Charges de personnel, impôts et subventions", None, ebe - va),
        ("Excédent brut d'exploitation", "sous_total", ebe),
        ("Dotations, reprises et autres éléments d'exploitation", None, re_ - ebe),
        ("Résultat d'exploitation", "sous_total", re_),
        (financier, None, rcai - re_),
        ("Résultat courant avant impôts", "sous_total", rcai),
        ("Résultat exceptionnel", None, rexc),
        ("Impôt sur les bénéfices et participation", None, rn - rcai - rexc),
        ("Résultat net", "total", rn),
    ]
    return etapes


def _position(valeur, bas, haut):
    return str(((valeur - bas) / (haut - bas)).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP))


def cascade(r) -> dict | None:
    if r["sig"] is None or chiffre_affaires(r) is None:
        return None
    brut, cumul = [], Decimal("0")
    for libelle, genre, montant in _etapes_cascade(r):
        if genre is None:                                  # variation : du cumul au cumul + montant
            debut, cumul = cumul, cumul + montant
            brut.append((libelle, "hausse" if montant >= 0 else "baisse", montant, debut, cumul))
        else:                                              # total ou sous-total : depuis zéro
            cumul = montant
            brut.append((libelle, genre, montant, Decimal("0"), montant))
    bornes = [Decimal("0")] + [x for e in brut for x in (e[3], e[4])]
    bas, haut = min(bornes), max(bornes)
    if haut == bas:
        haut = bas + 1
    etapes = [{"libelle": libelle, "type": genre,
               "texte": montant_court(montant, signe=genre in ("hausse", "baisse")),
               "debut": _position(min(debut, fin), bas, haut), "fin": _position(max(debut, fin), bas, haut)}
              for libelle, genre, montant, debut, fin in brut]
    lignes = [(libelle, montant_fr(str(montant)) if genre in ("hausse", "baisse") else TIRET, montant_fr(str(fin)))
              for libelle, genre, montant, debut, fin in brut]
    ca, rn = brut[0][2], brut[-1][2]
    return {
        "titre": "Du chiffre d'affaires au résultat net",
        "resume": f"Cascade des soldes intermédiaires de gestion : chiffre d'affaires {montant_court(ca)}, "
                  f"résultat net {montant_court(rn)}. Le tableau qui suit donne les mêmes montants.",
        "etapes": etapes,
        "zero": _position(Decimal("0"), bas, haut),
        "tableau": _tableau(("Étape", "Variation", "Montant cumulé"), lignes, numeriques=(1, 2)),
    }


def _nom_indicateur(r, code):
    if code in INDICATEURS_BILAN:
        return INDICATEURS_BILAN[code]
    return (r["ratios"] or {}).get(code, {}).get("libelle", code)


def diagnostic(r) -> dict | None:
    d = r["diagnostic"]
    if d is None:
        return None
    cartes = [{
        "titre": p["libelle"],
        "solidite": p["solidite"],
        "solidite_texte": f"Solidité {SOLIDITES[p['solidite']].lower()}",
        "constat": p["constat"],
        "piste": p["piste"],
        "conditions": [{"indicateur": _nom_indicateur(r, c["indicateur"]),
                        "valeur": montant_fr(c["valeur"], c["unite"]),
                        "seuil": f"Seuil : {OPERATEURS[c['operateur']]} "
                                 f"{nombre_en_texte(Decimal(c['seuil']), UNITES[c['unite']], decimales=False)}"}
                       for c in p["conditions"]],
    } for p in d["points_attention"]]
    return {"avertissement": d["avertissement"],
            "aucun": None if cartes else "Aucun point d'attention : aucune règle ne se déclenche.",
            "cartes": cartes}


def vue(resultat: dict) -> dict:
    return {
        "statut": {"code": resultat["statut_global"], "texte": STATUTS[resultat["statut_global"]]},
        "chiffres_cles": chiffres_cles(resultat),
        "cascade": cascade(resultat),
        "diagnostic": diagnostic(resultat),
        "sections": [
            _section_statut(resultat), _section_sig(resultat), _section_caf(resultat), _section_bilan(resultat),
            _section_ratios(resultat), _section_diagnostic(resultat), _section_controles(resultat),
            _section_anomalies(resultat),
        ],
    }


def vue_texte(texte_json: str) -> str:
    """Pour la page : texte JSON de l'analyse → texte JSON de la vue."""
    return json.dumps(vue(json.loads(texte_json)), ensure_ascii=False)
