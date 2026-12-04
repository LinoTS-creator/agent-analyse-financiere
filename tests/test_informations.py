"""Lot F1 : lecture stricte du fichier d'informations complémentaires (informations.py)."""

from decimal import Decimal

import pytest

from controle_financier.informations import lire_informations

D = Decimal

VALIDE = '''version_informations = "1"

[financement]
nouveaux_emprunts = "360000"
dividendes_mis_en_paiement = "20000"

[immobilisations.incorporelles]
acquisitions = "45000"
prix_cession = "0"
valeur_brute_cedee = "0"

[immobilisations.corporelles]
acquisitions = "202000"
prix_cession = "12800.50"

[immobilisations.financieres]
acquisitions = "13500"
cessions_ou_reductions = "7500"
valeur_brute_cedee = "7500"

[effets_escomptes_non_echus]
n = "20000"
n_1 = "0"
'''


def lire(tmp_path, texte):
    chemin = tmp_path / "informations.toml"
    chemin.write_text(texte, encoding="utf-8")
    return lire_informations(chemin)


def messages(r):
    assert r.informations is None
    assert r.anomalies and all(a.code == "INFORMATIONS_INVALIDES" and a.gravite.value == "avertissement"
                               for a in r.anomalies)
    return " | ".join(a.message for a in r.anomalies)


def test_fichier_valide(tmp_path):
    r = lire(tmp_path, VALIDE)
    assert r.anomalies == ()
    assert len(r.sha256) == 64
    i = r.informations
    assert i.nouveaux_emprunts == D("360000")
    assert i.dividendes_mis_en_paiement == D("20000")
    # Clés facultatives absentes : 0 par défaut
    assert (i.incorporations_reserves_au_capital, i.reduction_capitaux_propres, i.charges_a_repartir) == (0, 0, 0)
    assert (i.immobilisations["corporelles"].acquisitions, i.immobilisations["corporelles"].cessions) == \
        (D("202000"), D("12800.50"))
    assert i.immobilisations["corporelles"].valeur_brute_cedee is None          # non fournie
    assert i.immobilisations["financieres"].cessions == D("7500")
    assert i.effets_escomptes_non_echus == (D("20000"), D("0"))
    assert all(isinstance(x.acquisitions, Decimal) for x in i.immobilisations.values())


def test_facultatifs_absents(tmp_path):
    texte = VALIDE.replace('dividendes_mis_en_paiement = "20000"\n', "").replace('prix_cession = "0"\n', "")
    texte = texte[:texte.index("[effets_escomptes_non_echus]")]
    i = lire(tmp_path, texte).informations
    assert i.dividendes_mis_en_paiement is None
    assert i.immobilisations["incorporelles"].cessions == D("0")
    assert i.effets_escomptes_non_echus is None


@pytest.mark.parametrize("avant, apres, extrait", [
    ('nouveaux_emprunts = "360000"', "nouveaux_emprunts = 360000", "doit être un montant entre guillemets"),
    ('nouveaux_emprunts = "360000"', "nouveaux_emprunts = 360000.0", "doit être un montant entre guillemets"),
    ('nouveaux_emprunts = "360000"', 'nouveaux_emprunts = "-360000"', "montant négatif refusé"),
    ('nouveaux_emprunts = "360000"', 'nouveaux_emprunts = "360 000"', "montant illisible"),
    ('nouveaux_emprunts = "360000"', 'nouveaux_emprunts = "360000,50"', "montant illisible"),
    ('nouveaux_emprunts = "360000"', 'nouveaux_emprunts = "1.234"', "au plus deux décimales"),
    ('nouveaux_emprunts = "360000"', 'nouveau_emprunts = "360000"', "clé « nouveau_emprunts » inconnue"),
    ('nouveaux_emprunts = "360000"', 'nouveau_emprunts = "360000"', "clé obligatoire « nouveaux_emprunts » est absente"),
    ('version_informations = "1"', 'version_informations = "2"', "seule la version « 1 » est lue"),
    ('version_informations = "1"', 'version_informations = "1"\nexercice = "2022"', "clé « exercice » inconnue"),
    ('[immobilisations.financieres]', '[immobilisations.financiere]', "la table [immobilisations.financieres] est absente"),
    ('acquisitions = "13500"', 'acquisition = "13500"', "clé obligatoire « acquisitions » est absente"),
    ('cessions_ou_reductions = "7500"', 'prix_cession = "7500"', "clé « prix_cession » inconnue"),
    ('n_1 = "0"', "", "[effets_escomptes_non_echus] : la clé obligatoire « n_1 » est absente"),
])
def test_erreurs_refusees(tmp_path, avant, apres, extrait):
    assert VALIDE.count(avant) == 1
    assert extrait in messages(lire(tmp_path, VALIDE.replace(avant, apres)))


def test_table_financement_absente(tmp_path):
    texte = VALIDE.replace('[financement]\nnouveaux_emprunts = "360000"\ndividendes_mis_en_paiement = "20000"\n', "")
    assert "la table [financement] est absente" in messages(lire(tmp_path, texte))


def test_plusieurs_erreurs_toutes_signalees(tmp_path):
    texte = VALIDE.replace('"360000"', "360000").replace('acquisitions = "45000"', 'acquisitions = "-1"')
    r = lire(tmp_path, texte)
    assert len(r.anomalies) == 2


def test_toml_invalide(tmp_path):
    assert "n'est pas un TOML UTF-8 valide" in messages(lire(tmp_path, "version_informations = \n"))


def test_fichier_introuvable(tmp_path):
    r = lire_informations(tmp_path / "absent.toml")
    assert "impossible d'ouvrir « absent.toml »" in messages(r)
    assert r.sha256 is None
