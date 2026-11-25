# Agent d'analyse financière — couche de contrôle déterministe

Première brique d'un système multi-agents d'analyse financière : à partir d'une
**balance comptable après inventaire** (CSV, plan comptable général français),
elle contrôle la balance, calcule les **soldes intermédiaires de gestion** et la
**capacité d'autofinancement**, fait des **contrôles croisés**, et produit un
**JSON stable et documenté** listant montants (avec leur détail par compte) et
anomalies. Aucun appel à une IA ni à Internet ; bibliothèque standard Python
uniquement (pytest pour les tests).

## Prérequis

- Python **3.11 ou plus récent** (la configuration TOML est lue avec `tomllib`,
  disponible à partir de Python 3.11).
- Ne pas utiliser le Python 3.9 livré avec macOS (`/usr/bin/python3`).

## Installation (une seule fois)

Depuis le dossier du projet :

```bash
/usr/local/bin/python3.11 -m venv .venv
```

```bash
source .venv/bin/activate
```

```bash
python -m pip install -r requirements.txt
```

```bash
python -m pip install -e .
```

- `requirements.txt` fixe la version de pytest (seul outil externe, pour les tests).
- `pip install -e .` installe le paquet `controle_financier` en mode « éditable » :
  le code reste dans `src/`, toute modification est prise en compte sans
  réinstaller, et `python -m controle_financier` fonctionne depuis n'importe quel
  dossier, sans `PYTHONPATH`.

À chaque nouveau terminal : `source .venv/bin/activate` (l'invite affiche
`(.venv)` ; `python --version` doit donner `Python 3.11.x` ; `deactivate` pour
quitter).

## Lancer les tests

```bash
python -m pytest
```

Options utiles : `-v` (nom de chaque test), `-k lire_balance` (seulement les
tests dont le nom contient `lire_balance`). Les tests fonctionnent même avant
`pip install -e .` ; seuls deux tests du paquet installé sont alors ignorés.

## Lancer une analyse

```bash
python -m controle_financier balance.csv -o resultat.json
```

| Option | Rôle |
|---|---|
| `-o fichier.json` | fichier JSON à écrire (sans `-o` : JSON affiché à l'écran) |
| `--config chemin.toml` | autre fichier de configuration (par défaut `config/plan_sig.toml`) |
| `--date 2026-11-25T10:00:00+01:00` | date inscrite dans le résultat (par défaut : maintenant, en UTC) |

| Code de sortie | Signification |
|---|---|
| 0 | statut `ok` |
| 1 | statut `avertissements` |
| 2 | statut `bloquant` (y compris `ERREUR_INTERNE`) |
| 3 | erreur d'options de la commande (option inconnue, fichier manquant…) |

Jamais de traceback : une exception imprévue produit un JSON avec l'anomalie
`ERREUR_INTERNE`, dont le message donne le type et le message de l'exception.

## Format de la balance (CSV)

- Séparateur point-virgule ; UTF-8 avec ou sans BOM (sinon Windows-1252, avec
  l'avertissement `ENCODAGE_WINDOWS_1252`).
- En-tête : `numero_compte;libelle;debit;credit` (majuscules et espaces tolérés,
  ordre libre, colonnes en plus ignorées). Totaux de l'exercice.
- Numéro de compte lu comme du texte : au moins 2 chiffres au début, puis
  chiffres ou lettres (`607`, `60611`, `401DUPONT`).
- Montants : `1234,56`, `1234.56`, `1 234,56` (espace, espace insécable U+00A0
  ou espace fine U+202F), au plus 2 décimales. Cellule vide = 0. Refusés :
  `1.234,56`, `1,234.56`, `1.234`, `(12,50)`, `12 €`…

## Ordre d'exécution des contrôles

1. **`charger_configuration(chemin)`** — lit et valide `config/plan_sig.toml` :
   racine en conflit (`CONFIG_CONFLIT_RACINE`), formule incohérente, clé
   obligatoire absente (`CONFIG_INVALIDE`).
2. **`lire_balance(fichier)`** — fichier illisible ou vide, colonnes manquantes
   ou en double, numéros de compte, montants illisibles ou négatifs, lignes
   incomplètes, comptes en double, lignes à zéro.
3. **`controler_equilibre(balance)`** — total des débits = total des crédits à
   0,01 € près (`BALANCE_DESEQUILIBREE`, bloquante).
4. **`controler_cloture(balance, configuration)`** — balance bien prise avant
   clôture ? (voir le tableau des états ci-dessous).
5. **`calculer_sig(balance, configuration)`** — classe chaque compte de classes
   6 et 7 par la racine la plus longue, signale les comptes non classés et à
   ventiler, calcule les SIG dans l'ordre du fichier avec le détail par compte.
6. **`calculer_caf(balance, configuration)`** — CAF soustractive (depuis l'EBE)
   et additive (depuis le résultat net).
7. **`controler_soldes_anormaux(balance, configuration)`** — `SOLDE_ANORMAL`
   (avertissement) : compte de classe 6 créditeur ou de classe 7 débiteur, sauf
   les 8 exceptions de la configuration (603, 609, 619, 629, 6989, 699, 709, 713).
8. **`controles_croises(...)`** — deux calculs indépendants doivent concorder :

   | Contrôle | attendu | obtenu |
   |---|---|---|
   | `resultat_net` | produits (classe 7) − charges (classe 6), calculés sur la balance | résultat net des SIG (code lu dans `[regles] sig_resultat_net`) |
   | `caf` | **CAF soustractive** | **CAF additive** |

   `statut` : `conforme` ; `non_conforme` (anomalie bloquante
   `ECART_CONTROLE_CROISE`) ; `non_concluant` (une anomalie bloquante existe
   déjà, `conforme` = null) ; `non_execute` (balance partielle ou
   inexploitable : tout à null).

### États de clôture (`cloture.etat`)

« Mouvementé » = solde ≠ 0 ; « soldé » = solde exactement égal à 0.

| `etat` | Classes 6 et 7 | Un compte 12x (120, 129) | Anomalie levée |
|---|---|---|---|
| `normale` | mouvementées | aucun avec un solde | aucune |
| `solde_compte_12` | mouvementées | au moins un avec un solde | `SOLDE_COMPTE_12` (avertissement), une par compte |
| `balance_deja_cloturee` | toutes soldées ou absentes | au moins un avec un solde | `BALANCE_DEJA_CLOTUREE` (bloquante) |
| `aucun_flux_gestion` | toutes soldées ou absentes | aucun avec un solde | `AUCUN_FLUX_GESTION` (bloquante) |

Les trois codes s'excluent mutuellement. Si la balance est inexploitable ou la
configuration invalide, `cloture` vaut `null` (contrôle non exécuté).

## Format du JSON de sortie (version_format 1.1)

```
meta              version_format, version_outil, referentiel, version_configuration,
                  sha256_configuration (empreinte du TOML ; null seulement s'il est
                  absent ou illisible), fichier, sha256 (empreinte de la balance),
                  encodage, date_execution
statut_global     "ok" | "avertissements" | "bloquant"
equilibre         total_debit, total_credit, ecart, equilibree, nombre_lignes,
                  partiel, lignes_exclues              (null si fichier inexploitable)
cloture           execute, etat                         (voir tableau ; null si non exécuté)
sig               { code_du_sig: { libelle, type, montant, composantes[], comptes[] } }
caf               { "soustractive": {…}, "additive": {…} }   (même forme que sig)
controles_croises [ { code, libelle, statut, attendu, obtenu, ecart, conforme } ]
anomalies         [ { identifiant, code, gravite, compte, attendu, obtenu, ecart, ligne,
                      message, champ, action_suggeree } ]
```

**Nouveautés de la version 1.1** (étape 2, lot 1) :

- `identifiant` : `code:compte:champ` (`-` si absent), **indépendant du numéro de
  ligne** (qui change quand une ventilation insère des lignes) ; en cas de
  doublon de base, suffixe `#2`, `#3`… dans l'ordre de production.
- `champ` : colonne (`debit`, `credit`, nom de colonne d'en-tête) ou contrôle
  croisé (`resultat_net`, `caf`) concerné, sinon `null`.
- `action_suggeree` : calculée par Python (`actions.py`), jamais par une IA :

  ```
  type                            VENTILER | RECLASSER | VERIFIER_SAISIE | COMPLETER | ESCALADER | AUCUNE
  comptes_concernes               [compte]
  comptes_cibles_possibles        VENTILER : cibles de la racine dans plan_sig.toml ;
                                  RECLASSER : racines utilisables de la même classe
  montant, ligne, colonne
  contraintes                     codes stables (PREUVE_OBLIGATOIRE, CIBLES_AUTORISEES,
                                  SOMME_EGALE_SOLDE_SOURCE, MONTANT_EGAL_SOLDE_SOURCE,
                                  MEME_CLASSE, TOTAUX_DEBIT_CREDIT_INCHANGES,
                                  RESULTAT_NET_INCHANGE)
  correction_par_agent_autorisee  vrai seulement si VENTILER ou RECLASSER, anomalie
                                  bloquante, et au moins une cible permise
  ```

  Chaque code d'anomalie a exactement un type d'action (liste fermée, même
  règle que la gravité).

  **Deux notions distinctes :** le **type d'action dit ce qu'il faut faire** ;
  **`correction_par_agent_autorisee` dit qui le fait** (un agent, ou un humain).

  - `ESCALADER` est **réservé aux problèmes qu'aucune correction des données ne
    peut régler** : exactement `FICHIER_ILLISIBLE`, `FICHIER_VIDE`,
    `CONFIG_INVALIDE`, `CONFIG_CONFLIT_RACINE`, `BALANCE_DEJA_CLOTUREE`,
    `AUCUN_FLUX_GESTION`, `ECART_CONTROLE_CROISE`, `ERREUR_INTERNE`.
  - `MONTANT_ILLISIBLE`, `MONTANT_NEGATIF`, `BALANCE_DESEQUILIBREE` et
    `COMPTE_EN_DOUBLE` sont en `VERIFIER_SAISIE` (c'est une donnée à vérifier),
    avec `correction_par_agent_autorisee = false` (un humain vérifie, pas un agent).

- **`sig` et `caf` valent `null` dès qu'une anomalie est bloquante.**
- `type` d'un SIG : `sig_pcg` (ligne du tableau du PCG) ou `sous_total`
  (résultat financier, ajouté pour la lisibilité).
- `composantes[]` : `element` (rubrique ou SIG), `signe` (`+`/`-`), `montant`.
- `comptes[]` : `numero_compte`, `libelle`, `solde` (débit − crédit),
  `contribution` (apport signé au montant), `ligne`. Somme des contributions =
  montant.
- Anomalies triées par gravité (bloquante, avertissement, information), puis
  par ligne (sans ligne en premier), puis par code.
- **Sortie déterministe** : même balance, même configuration, même date → JSON
  identique octet pour octet.

## Conventions

- **Montants** : `Decimal`, jamais `float` ; aucun arrondi intermédiaire ;
  arrondi au centime en sortie seulement (`ROUND_HALF_UP` : 2,345 → 2,35 ;
  −2,345 → −2,35) ; dans le JSON, texte à 2 décimales avec point (`"1234.50"`).
- **Solde** = débit − crédit. Les rubriques de produits sont présentées en
  positif (crédit − débit).
- **Soldé** = solde exactement égal à 0, sans tolérance.
- **Écart** = obtenu − attendu (positif : on obtient plus que prévu). Égalité si
  |écart| ≤ 0,01 € (borne incluse) : 0,01 accepté, 0,02 refusé.
- **Balance partielle** : une ligne au numéro invalide ou au montant illisible
  est exclue (anomalie bloquante) ; l'équilibre est marqué `"partiel": true,
  "lignes_exclues": n` ; **SIG et CAF ne sont jamais calculés** dessus.

| Gravité | Effet sur le statut global |
|---|---|
| `bloquante` | statut `bloquant` : résultat non fiable, SIG et CAF à null |
| `avertissement` | statut `avertissements` (si aucune bloquante) : à vérifier |
| `information` | aucun : présente dans le JSON, le statut reste `ok` |

## Configuration (`config/plan_sig.toml`)

Toutes les règles comptables sont dans ce fichier, jamais dans le code :
rattachement des racines de comptes aux rubriques, formules des SIG et de la
CAF, sens normal des classes, exceptions de solde anormal, comptes 12x, code du
SIG « résultat net ». Référentiel : `PCG_historique` (avec 79 et 675/775).
Version actuelle : `0.5-valide-structure` (passera à `1.0` après des tests
verts sur un exercice corrigé).

## Boucle de correction (étape 2) — `controle_financier.correction`

Principe : les agents IA **proposent** ; Python **valide, applique sur une copie,
recontrôle et décide**. Le fichier source n'est jamais écrit.

### Opérations (lot 2) — `correction/schema.py`

Deux opérations seulement (pas de `modifier_montant` en version 1) :

| Opération | Champs | Effet sur la copie |
|---|---|---|
| `ventiler` | `anomalie`, `compte_source`, `repartition` [{`compte`, `debit`, `credit`}], `preuves`, `justification` | la ligne source est retirée ; son débit et son crédit sont répartis |
| `reclasser` | `anomalie`, `compte_source`, `compte_cible`, `montant` (solde, débit − crédit), `preuves`, `justification` | la ligne source est retirée ; tout son débit et son crédit vont sur la cible |

La proposition contient aussi `anomalies_resolues_attendues` (identifiants
stables) et `questions` (pour un humain, quand il n'y a pas d'indice dans les
données). Une preuve = `ligne`, `numero_compte`, `libelle` d'une ligne existante.

- **Compte cible existant** : sa ligne est modifiée (débit et crédit avant/après
  conservés). **Absent** : créé seulement s'il figure dans la liste fermée des
  cibles, avec le libellé imposé « Créé par correction depuis <compte source> ».
- **Schéma** conforme aux limites de la documentation officielle (sortie
  structurée, sections « JSON Schema limitations » et « Schema complexity
  limits » de https://platform.claude.com/docs/en/build-with-claude/structured-outputs.md) :
  objets stricts, aucun champ optionnel, une seule union, montants en texte.
- **Casse des enum** non garantie par l'API (section « Invalid outputs ») :
  `"Ventiler"` est accepté et enregistré sous la forme normalisée `ventiler`.
- **`justification`** : sa description demande une **explication courte** qui
  cite la preuve, jamais un raisonnement détaillé (risque de refus
  `reasoning_extraction`, même section).

### Garde-fous G1 à G9 — `correction/garde_fous.py`

Une proposition est refusée dès qu'un garde-fou produit un motif ; **tous les
motifs d'un essai sont listés**. Invariants vérifiés **sans tolérance**.

| G | Garde-fou | Refus si… |
|---|---|---|
| G1 | Configuration intouchable | l'empreinte SHA-256 du TOML change, ou la proposition contient un champ hors schéma |
| G2 | Prévision | `anomalies_resolues_attendues` ≠ anomalies réellement disparues (dans un sens ou dans l'autre), ou cite une anomalie inconnue |
| G3 | Totaux | le total des débits ou des crédits change, même d'un centime |
| G4 | Périmètre | anomalie inconnue ou non autorisée, type d'opération incohérent, compte source ≠ compte de l'anomalie, cible hors liste, création hors liste fermée, **changement de classe** (résultat ↔ bilan, 6 ↔ 7), montant ≠ solde de la source, compte touché deux fois |
| G5 | Fichier source | la copie vise la source, une copie existe déjà, ou l'empreinte de la source change |
| G6 | Forme | hors schéma, justification vide, répartition vide/répétée/nulle, trop d'opérations |
| G7 | Résultat net | classe 7 − classe 6 change (même d'un centime), ou le contrôle croisé est `non_conforme` après correction (`non_concluant` accepté : une autre bloquante peut rester) |
| G8 | Intégrité de la copie | la copie relue ≠ source + opérations déclarées, ou un libellé de création n'est pas le libellé imposé |
| G9 | Preuve | aucune preuve, ou preuve qui ne correspond à aucune ligne (n° de ligne, compte et libellé exacts) |

**Note sur G8 :** G8 contrôle l'**intégrité de la copie**. La protection contre
l'injection (libellés de la balance transmis aux agents comme des **données**,
dans un bloc délimité) sera faite au **lot 5** ; le test du **libellé piégé**
sera écrit au **lot 4**.

**Succès** (`est_succes`) : plus aucune anomalie bloquante **et** les deux
contrôles croisés `conforme`. Une correction partielle peut être acceptée par
les garde-fous sans être un succès.

### Journal chaîné et rejeu (lot 3) — `correction/journal.py`, `correction/agents.py`

Un dossier par exécution :

```
journal.jsonl     un événement par ligne, en AJOUT SEULEMENT
objets/<sha256>   requêtes, réponses brutes, JSON de contrôle, nommés par leur empreinte
```

Chaque événement : `sequence` (0, 1, 2… sans trou), `run_id`, `date` (paramètre),
`type` (liste fermée : `debut`, `controle`, `requete_agent`, `reponse_agent`,
`garde_fou`, `application`, `comparaison`, `succes`, `escalade`, `erreur`),
`essai`, `donnees` (un objet stocké y est cité par `{"objet": "<sha256>"}`),
`empreinte_precedente` (64 zéros pour le premier) et `empreinte` (SHA-256 du
JSON canonique de l'événement sans ce champ).

- **Chaînage** : modifier, supprimer, insérer ou permuter une ligne casse une
  empreinte ; `verifier_journal` le détecte, ainsi qu'un objet absent ou
  modifié. Un journal existant n'est jamais réouvert ni écrasé. Tronquer la
  **fin** garde une chaîne valide : un journal complet doit donc se terminer
  par `succes`, `escalade` ou `erreur` (vérifié par la boucle, lot 4).
- **Chaque appel d'agent** est journalisé (`AgentEnregistre`) : requête et
  réponse **brute** stockées, **modèle réellement utilisé**, `request_id`,
  `stop_reason`, tokens. Une réponse `max_tokens` est gardée telle quelle.
- **Rejeu** (`AgentRejoue`) : relit les réponses enregistrées dans l'ordre,
  sans réseau, après avoir vérifié l'intégrité du journal. Toute requête
  différente de l'enregistrement (empreinte), tout rôle inattendu ou tout appel
  en trop est une **divergence** (`ErreurRejeu`). Rejouer une exécution
  produit un journal **identique octet pour octet** (les chemins ne sont pas
  journalisés, seulement les noms de fichiers et leurs empreintes).

### À faire aux lots suivants

- **Lot 4** : une réponse avec `stop_reason: "max_tokens"` peut être incomplète
  (section « Invalid outputs ») : elle compte comme un **essai échoué**, avec
  motif journalisé. Test du libellé piégé.
- **Lot 5** : injection (bloc délimité), masquage des tiers, vérification des
  autres paramètres de l'API dans la documentation.

## Limites connues

- Les **comptes de bilan** (classes 1 à 5) ne sont pas contrôlés (sens normal,
  cohérence) : seuls les classes 6 et 7 et les comptes 12x le sont.
- Pas de comptes consolidés ni de normes IFRS ; pas encore de « SIG retraités »
  (ex. reclassement du 621).
- Pas encore de configuration **ANC 2022-06** (exercices ouverts depuis le
  1er janvier 2025). Ce règlement **supprime le compte 79** (transferts de
  charges) : la future configuration ANC 2022-06 ne devra contenir **aucune
  racine 79** (ni 791, 796, 797), ni dans les rubriques ni dans les formules
  des SIG et de la CAF.
- Plus tard : contrôle du sens normal des comptes de bilan, au niveau
  **information** seulement (512 créditeur, 401 débiteur, 411 créditeur sont
  fréquents et souvent légitimes).
- La configuration par défaut est cherchée à côté du code source : avec
  `pip install -e .` cela fonctionne ; une installation non éditable
  demanderait `--config`.
