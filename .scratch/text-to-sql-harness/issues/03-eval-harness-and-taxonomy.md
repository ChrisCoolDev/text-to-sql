# 03: Harnais d'évaluation minimal (`eval` + taxonomie des 6 issues + rapport JSON)

**What becomes true:** On peut lancer la commande `eval` sur un premier jeu de 6 à 8 questions de référence couvrant le noyau métier (requête simple, jointure, piège multi-devise/`JSONB`/statut, question ordonnée et 1 **Question impossible**) ; le harnais exécute chaque question et son **Oracle** sur PostgreSQL, classe chaque cas dans l'une des 6 issues de la **Taxonomie d'erreurs**, affiche un résumé chiffré en console et écrit un rapport JSON horodaté.

**Blocked by:** 01

**Status:** done

**Type:** build

## Acceptance criteria

- [x] `run_eval` classe de façon mutuellement exclusive chaque verdict dans la **Taxonomie d'erreurs** (`exact_match`, `syntax_or_runtime_error`, `safety_violation`, `empty_result`, `wrong_result`, et sur **Questions impossibles** / refus : `unanswerable_hallucination` ou `false_refusal`) - checked by: `tests/test_eval_harness.py::test_run_eval_classifies_all_taxonomy_outcomes_mutually_exclusively` couvrant les 7 verdicts (dont refus sur question impossible, hallucination de lignes/colonnes sur question impossible et `safety_violation` sur question impossible) via un runner scripté contre PostgreSQL Docker (`small`).
- [x] Le comparateur d'**Exact Match** gère l'égalité multi-ensemble (et l'ordre strict lorsque la question est marquée `ordered`), la tolérance numérique de `0.01`, l'indépendance vis-à-vis des noms d'alias de colonnes et les types PostgreSQL (`Decimal`, `date`, `datetime`, `None`) - checked by: `tests/test_eval_harness.py::test_exact_match_comparator_handles_multiset_ordered_tolerance_aliases_and_pg_types` (15 scénarios exécutés contre PostgreSQL réel : multi-ensemble, multiplicité, `ordered`, tolérance `0.01` sur `Decimal`/`float`/`int`, frontière de bucket, matching biparti multi-colonnes numériques, `DATE`, `TIMESTAMPTZ` multi-fuseaux, `TIMESTAMP` naïf, `JSONB` dict/list, `NULL`, `bool` vs `int`, fini vs `Infinity`).
- [x] Toutes les requêtes **Oracle** du jeu initial s'exécutent sans erreur sur PostgreSQL (`small`) et renvoient un résultat non vide cohérent - checked by: `tests/test_eval_harness.py::test_core_benchmark_structure_and_all_oracles_valid_on_small` exécutant les 7 oracles de `src/text_to_sql/benchmarks/core.json` (plus la question impossible `q08_impossible_passwords`) sous le rôle lecture seule contre PostgreSQL `small`, avec vérification des résultats métier attendus et un run parfait 8/8 via `run_eval`.
- [x] La commande CLI `eval` affiche le tableau récapitulatif (taux d'**Exact Match**, ventilation par catégorie d'erreur, détail des échecs) et sauvegarde un rapport JSON horodaté contenant la configuration (mode, modèle, glossaire, profil de seed, révision git) et le détail par question - checked by: `tests/test_cli.py::test_cli_eval_runs_core_benchmark_prints_summary_and_writes_json_report`, `tests/test_cli.py::test_cli_eval_returns_error_on_missing_key_or_invalid_benchmark` et `tests/test_eval_harness.py::test_run_eval_persists_timestamped_json_report_without_collisions`.
- [x] Typecheck et suite complète sont au vert - checked by: `./checks.sh` avec code de sortie `0` (`ruff`, `mypy --strict` sur 11 fichiers source, `65 passed`).

## Evidence

### Cycles TDD rouge → vert

1. **Slice 1 (taxonomie & comparateur)** — rouge avant implémentation (`uv run --frozen pytest tests/test_eval_harness.py -q`) :
   ```text
   ImportError while importing test module '.../tests/test_eval_harness.py'.
   E   ModuleNotFoundError: No module named 'text_to_sql.evaluation'
   1 error in 0.30s
   ```
   Puis vert après implémentation (`2 passed in 1.08s`).

2. **Slice 2 (benchmark initial & validation des oracles)** — rouge avant implémentation (`uv run --frozen pytest tests/test_eval_harness.py -q`) :
   ```text
   E   ImportError: cannot import name 'load_benchmark' from 'text_to_sql.evaluation'
   1 error in 0.30s
   ```
   Puis vert après ajout de `src/text_to_sql/benchmarks/core.json` et `load_benchmark` (`4 passed in 1.45s`).

3. **Slice 3 (persistance JSON & CLI `eval`)** — rouge avant implémentation (`uv run --frozen pytest tests/test_eval_harness.py tests/test_cli.py -q`) :
   ```text
   E   ImportError: cannot import name 'load_eval_report' from 'text_to_sql.evaluation'
   1 error in 0.34s
   ```
   Puis vert (`11 passed in 3.86s`).

### Exécution finale de `./checks.sh` (après corrections de revue, exit code 0)

```text
All checks passed!
Success: no issues found in 11 source files
============================= test session starts ==============================
platform darwin -- Python 3.12.16, pytest-9.2.0, pluggy-1.7.0
rootdir: /Users/chris/Desktop/.Code/perso/text-to-sql
configfile: pyproject.toml
testpaths: tests
plugins: anyio-4.16.0
collecting ...
collected 65 items

tests/test_ask_baseline.py .........                                     [ 13%]
tests/test_cli.py ......                                                 [ 23%]
tests/test_eval_harness.py .....                                         [ 30%]
tests/test_gemini_adapter.py .......                                     [ 41%]
tests/test_seed_and_executor.py ......................................   [ 100%]

============================== 65 passed in 11.32s ==============================
```

### Vérification mécanique des portes

```text
$ ./.workflow/scripts/gate-check.sh --stage 5
All checked artifacts are filled.
```

## Review

Revue deux axes exécutée en parallèle par deux sous-agents indépendants (`Standards Code Reviewer` et `Spec Conformance Reviewer`) sur les changements depuis `51bdf2d`. Tous les constats ont été traités avant commit :

### Standards

- **Hard Violation #1 (Standing Rule 2 — ensembles de littéraux dupliqués `_VALID_ERROR_KINDS`, `_VALID_OUTCOMES`, `_VALID_DIFFICULTIES`)** → **Fixed** : suppression de `load_eval_report` (qui portait `_VALID_ERROR_KINDS` et `_VALID_OUTCOMES`) et dérivation directe via `typing.get_args(EvalOutcome)` / `typing.get_args(Difficulty)`.
- **Judgement Call #2 (coercitions silencieuses dans `load_eval_report`)** + **Smell #1 (Speculative Generality — `load_eval_report` sans appelant en production)** → **Fixed** : `load_eval_report` retiré (sera introduit dans le ticket 07 `compare_runs`).
- **Judgement Call #3 (`git rev-parse` non ancré sur le dépôt)** → **Fixed** : passage explicite de `cwd=Path(__file__).resolve().parent`.
- **Judgement Call #4 (cohérence de style dans les tests)** → **Fixed** : docstring de `tests/test_cli.py` mis à jour (`seed, ask, and eval`) et annotation de retour `-> QuestionRunner` ajoutée sur `_runner_from_sql_map`.
- **Smell #2 (Divergent Change — `evaluation.py` à 4 responsabilités / 761 lignes)** → **Fixed** : extraction du comparateur PostgreSQL dans un module dédié `src/text_to_sql/comparator.py` (275 lignes) ; `evaluation.py` ramené à 450 lignes.
- **Smell #3 (Duplicated Code dans `cli.py` — init LLM/exécuteur, formatage tokens, constantes `choices`)** → **Fixed** : extraction de `_init_llm_and_executor`, `_format_tokens`, `_SUPPORTED_MODES` et `_SUPPORTED_SEED_PROFILES`.
- **Smell #4 (Data Clumps — kwargs de config sur `run_eval`)** → **Accepted** : garder des paramètres optionnels plats avec valeurs par défaut alignées (`benchmark_name="core-v1"`) conserve une surface d'appel minimale au seam 3 (les appelants et tests n'ont pas à construire un `EvalConfig` factice avant l'auto-détection de `model` et `git_revision`).
- **Smell #5 (Feature Envy — `EvalReport.to_dict`)** → **Fixed** : chaque dataclass (`EvalConfig`, `EvalSummary`, `QuestionEvalResult`) expose son propre `to_dict()`.
- **Smell #6 (prédicat `"complex"` incohérent dans le comparateur)** → **Fixed** : passage de `bucket_key` à `_has_perfect_bipartite_matching` pour vérifier `cell_key[0] == "complex"`.

### Spec

- **Finding #1 [LOW] (couverture partielle des branches du comparateur)** → **Fixed** : ajout de 5 scénarios PostgreSQL réels dans `tests/test_eval_harness.py` (`TIMESTAMP` naïf, naïf vs aware, `DATE` vs `TIMESTAMP`, `JSONB` dict/list, matching biparti multi-colonnes numériques, fini géant vs `Infinity`).
- **Finding #2 [LOW] (scope creep `load_eval_report`)** → **Fixed** : retiré du ticket 03 (réservé au ticket 07).
- **Finding #3 [MEDIUM] (bugs de validation / `AttributeError` dans `load_eval_report`)** → **Fixed** : supprimé avec `load_eval_report`.
- **Finding #4 [MEDIUM] (`_numbers_match` : grand fini vs `+inf` / `OverflowError`)** → **Fixed** : rejet immédiat si un seul des deux nombres est fini avant tout appel à `float()`, couvert par le test `finite_not_infinity`.
- **Finding #5 [MEDIUM] (`q03_invested_amount_by_currency` sans ordre de colonnes explicite)** → **Fixed** : formulation précisée (`"Retourne la devise et le montant total."`) dans `src/text_to_sql/benchmarks/core.json`.
- **Finding #6 [MEDIUM] (comparateur multi-ensemble : prédicat `complex`, passage exact $O(N)$ et récursion DFS)** → **Fixed** : annulation $O(N)$ des lignes numériquement identiques (`_cancel_exact_matches`), réutilisation de `bucket_key`, et matching biparti par BFS itératif (aucune limite de récursion).
- **Finding #7 [LOW] (cas limites CLI `--benchmark ""`, `OSError` à l'écriture du rapport, `git rev-parse` CWD, docstring)** → **Fixed** : `args.benchmark is not None`, capture `OSError` avec code de sortie `1`, `cwd` ancré sur le dépôt, et tests ajoutés dans `tests/test_cli.py`.

## Notes

Ne bloque pas sur le ticket 02 : le jeu initial de 8 questions (`src/text_to_sql/benchmarks/core.json`) cible les 5 tables cœur pour rendre le harnais utilisable au plus tôt.
