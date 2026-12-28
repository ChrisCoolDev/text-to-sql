# 07: Comparaison de deux runs d'évaluation (`compare`)

**What becomes true:** On peut lancer `compare` en passant deux rapports JSON de runs d'évaluation (par exemple `baseline` vs `agent`, `--no-glossary` vs `--with-glossary`, ou deux modèles) et voir instantanément les écarts d'**Exact Match**, l'évolution par catégorie d'erreur, la latence et les tokens consommés, ainsi que la liste précise des régressions (juste vers faux) et des gains (faux vers juste).

**Blocked by:** 03

**Status:** done

**Type:** build

## Acceptance criteria

- [x] `compare_runs(run_a, run_b)` identifie exactement les questions en régression (`exact_match` dans A et non dans B), les gains (non `exact_match` dans A et `exact_match` dans B), les changements de catégorie d'erreur, ainsi que les deltas de taux d'**Exact Match**, de latence totale/moyenne et de tokens - checked by: `tests/test_compare_runs.py::test_compare_runs_identifies_regressions_gains_category_changes_and_metric_deltas` et `test_compare_runs_handles_missing_token_counts_and_accepts_loaded_reports` (vérifiant `regressions`, `gains`, `error_category_changes`, `outcome_deltas` sur les 7 catégories de `ALL_EVAL_OUTCOMES`, `exact_match_count`/`exact_match_rate`, `total_latency_ms`/`avg_latency_ms`, `prompt_tokens`/`completion_tokens` y compris avec valeurs `None`).
- [x] Si les deux runs ne portent pas sur exactement le même ensemble d'identifiants de questions ou le même profil de seed, `compare` signale explicitement l'écart dans sa sortie plutôt que de comparer silencieusement des pommes et des oranges - checked by: `tests/test_compare_runs.py::test_compare_runs_flags_question_set_and_seed_profile_mismatches_explicitly` (`compatible=False`, `seed_profile_mismatch=True`, `only_in_a`, `only_in_b`, `warnings` détaillant l'écart et précisant la portée des métriques globales vs diffs par question) et `tests/test_cli.py::test_cli_compare_displays_metrics_taxonomy_regressions_gains_and_warnings` (section `Avertissements:`).
- [x] La sous-commande CLI `compare` affiche un rapport lisible en console et retourne un code de sortie explicite - checked by: `tests/test_cli.py::test_cli_compare_displays_metrics_taxonomy_regressions_gains_and_warnings` (comparaison hors-ligne sans `GEMINI_API_KEY` de deux rapports produits par `eval`, code `0` avec tables métriques/taxonomie + régressions/gains/changements, code `2` sur fichier rapport manquant/invalide).
- [x] Typecheck et suite complète sont au vert - checked by: exécution de `./checks.sh` avec code de sortie `0` (`ruff`, `mypy --strict` sur 13 fichiers source, `83 passed in 42.83s`).

## Evidence

### Cycles TDD rouge → vert

1. **Slice 1 (`compare_runs` métriques, deltas et diffs par question)** — rouge avant implémentation (`uv run --frozen pytest tests/test_compare_runs.py -q`) :
   ```text
   E   ModuleNotFoundError: No module named 'text_to_sql.compare'
   ERROR tests/test_compare_runs.py
   ```
   Puis vert après implémentation de `src/text_to_sql/compare.py` (`2 passed in 0.25s`).

2. **Slice 2 (incompatibilités de runs & validation d'intégrité de rapport JSON)** — rouge avant implémentation (`uv run --frozen pytest tests/test_compare_runs.py -q`) :
   ```text
   E   Failed: DID NOT RAISE ValueError
   FAILED tests/test_compare_runs.py::test_load_eval_report_rejects_missing_or_corrupted_reports
   1 failed, 3 passed in 0.28s
   ```
   Puis vert après ajout des contrôles d'intégrité dans `load_eval_report` (`4 passed in 0.20s`).

3. **Slice 3 (sous-commande CLI `compare`)** — rouge avant implémentation (`uv run --frozen pytest tests/test_cli.py -k test_cli_compare_displays_metrics_taxonomy_regressions_gains_and_warnings -q`) :
   ```text
   argparse.ArgumentError: argument command: invalid choice: 'compare' (choose from seed, ask, eval)
   FAILED tests/test_cli.py::test_cli_compare_displays_metrics_taxonomy_regressions_gains_and_warnings
   ```
   Puis vert après ajout de `compare` et `_print_comparison` dans `src/text_to_sql/cli.py` (`10 passed in 5.46s`).

### Exécution finale de `./checks.sh` (après corrections de revue, exit code 0)

```text
All checks passed!
Success: no issues found in 13 source files
============================= test session starts ==============================
platform darwin -- Python 3.12.16, pytest-9.2.0, pluggy-1.7.0
rootdir: /Users/chris/Desktop/.Code/perso/text-to-sql
configfile: pyproject.toml
testpaths: tests
plugins: anyio-4.16.0
collecting ...
collected 83 items

tests/test_ask_agent_and_glossary.py ............                        [ 14%]
tests/test_ask_baseline.py .........                                     [ 25%]
tests/test_cli.py ..........                                             [ 37%]
tests/test_compare_runs.py ....                                          [ 42%]
tests/test_eval_harness.py .....                                         [ 48%]
tests/test_gemini_adapter.py ........                                    [ 57%]
tests/test_seed_and_executor.py ................................         [ 96%]
tests/test_seed_large.py ...                                             [ 100%]

============================= 83 passed in 42.83s ==============================
```

### Vérification mécanique des portes

```text
$ ./.workflow/scripts/gate-check.sh --stage 5
All checked artifacts are filled.
```

## Review

Revue deux axes exécutée en parallèle par deux sous-agents indépendants (`Standards Code Reviewer` et `Spec Conformance Reviewer`) sur le diff depuis `15372a6eae2a7dcf9d818bcbd698eb94420780e5`. Tous les constats ont été corrigés avant commit :

### Standards

- **Hard Violation #1 (`tests/test_cli.py` — usage du terme `_Avoid_` « statuts » au lieu de « paliers d'adhésion »)** → **Fixed** : question remplacée par `"Combien de paliers d'adhésion ?"`.
- **Hard Violation #2 + Smell #5 (`compare.py` vs `evaluation.py` — vérité JSON `EvalReport` éclatée sur 2 fichiers, `schema_version=1` et `_VALID_DIFFICULTIES` dupliqués)** → **Fixed** : constante `EVAL_REPORT_SCHEMA_VERSION = 1` et `load_eval_report` co-localisés dans `evaluation.py` à côté de `save_eval_report` ; `compare.py` importe `load_eval_report`.
- **Hard Violation #3 + Smell #6 (`tests/test_compare_runs.py` — mock drift sur `predicted_row_count` et `tag_breakdown`, helper `_q`)** → **Fixed** : construction de vrais objets `EvalReport`/`QuestionEvalResult` persistés via `save_eval_report`, `predicted_row_count=None` sur erreurs/refus, `tag_breakdown` réellement peuplé, helper renommé `_make_question_result`.
- **Smell #1 (Data Clumps — 37 attributs plats sur `RunComparison`)** → **Fixed** : regroupement en `RunMeta`, `MetricDelta[T]` et `OptionalIntDelta`.
- **Smell #2 (Speculative Generality — 6 champs non lus sur `QuestionDiff` et `RunComparison`)** → **Fixed** : champs inutilisés supprimés.
- **Smell #3 (Mysterious Name — `error_b` contenant aussi un refus légitime)** → **Fixed** : renommé en `detail_b`.
- **Smell #4 (Duplicated Code — formatage en-têtes Run A/B et Exact Match dans `cli.py`)** → **Fixed** : extraction de `_fmt_run_header` et `_fmt_exact_match`.

### Spec

- **Finding #1 [MEDIUM] (l'avertissement sur ensembles de questions différents ne précisait pas que les métriques globales et la taxonomie reflètent les runs complets)** → **Fixed** : avertissement complété explicitement (`Les métriques globales et la taxonomie reflètent chaque run complet ; les régressions/gains portent uniquement sur les N questions communes.`).
- **Finding #2 [LOW] (`benchmark_name_mismatch` basculait `compatible` à `False` même à seed et ensemble d'IDs identiques)** → **Fixed** : `compatible` porte strictement sur `seed_profile` et l'ensemble des IDs de questions ; `benchmark_name_mismatch` reste signalé comme avertissement informatif.
- **Finding #3 [LOW] (`load_eval_report` ne vérifiait pas `outcome_counts`/`exact_match_count` vs `results`, et `compare_runs` ne vérifiait pas les doublons d'IDs en mémoire)** → **Fixed** : vérifications ajoutées dans `load_eval_report` et `_index_results` + test de régression sur `outcome_counts` corrompu.
- **Finding #4 [LOW] (SQL ou erreurs multi-lignes cassaient l'indentation console dans `cli.py`, docstring `tests/test_cli.py` incomplet)** → **Fixed** : indentation des lignes suivantes dans `_print_question_diff_section` et mise à jour du docstring de `tests/test_cli.py`.

## Notes

Permet de valider concrètement l'hypothèse pédagogique du projet (impact du glossaire, de la boucle agentique et du choix de modèle).
