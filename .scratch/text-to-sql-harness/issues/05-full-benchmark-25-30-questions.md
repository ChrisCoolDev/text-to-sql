# 05: Benchmark complet (25-30 questions métier et 3 questions impossibles, validé sur large)

**What becomes true:** Le harnais `eval` dispose d'un benchmark complet de 25 à 30 questions couvrant l'ensemble des 18 tables métier et des pièges du glossaire (dont 3 **Questions impossibles** portant sur des données absentes ou secrètes), avec tous les **Oracles** validés et exécutables sous 5 secondes sur le jeu de données `large`.

**Blocked by:** 03, 04

**Status:** done

**Type:** build

## Acceptance criteria

- [x] Le jeu de benchmark contient entre 25 et 30 questions annotées par niveau de difficulté et type de piège, couvrant : requêtes simples, jointures multi-tables, **Investissement comptabilisé** vs colonne dénormalisée, **Règle multi-devise**, **Libellé multilingue** (dont repli `en`), **Palier d'adhésion** et **Abonnements**, **Portefeuille** (fiat vs **Tokens**), **Transactions fiat** vs **Demandes de retrait**, **Vérification KYC**, **Événements**, et exactement 3 **Questions impossibles** - checked by: `tests/test_eval_harness.py::test_full_benchmark_structure_and_all_oracles_valid_on_small` sur `src/text_to_sql/benchmarks/full.json` (**28 questions** : 7 `easy`, 14 `medium`, 7 `hard`, 25 faisables couvrant les 17 tables autorisées dans `FROM`/`JOIN`, 3 **Questions impossibles** couvrant `users.password`, `two_factor_auths` et un score de crédit absent, et l'ensemble des étiquettes de pièges requises).
- [x] Chaque **Oracle** SQL du benchmark s'exécute sans erreur sous le rôle lecture seule en moins de 5 secondes sur le profil `small` et sur le profil `large`, et renvoie un résultat non vide cohérent avec les règles du glossaire - checked by: `tests/test_eval_harness.py::test_full_benchmark_structure_and_all_oracles_valid_on_small` et `tests/test_seed_large.py::test_full_benchmark_oracles_and_cli_eval_succeed_under_5s_on_large` via `tests/domain_assertions.py::assert_benchmark_oracles_valid` (25/25 oracles OK et non vides sur `small` et `large`, pièges `q22` dénormalisation et `q10` repli JSONB mixte vérifiés actifs sur les deux profils ; latence maximale sur `large` : **99,2 ms** sur `q23`, total **603,7 ms** pour les 25 oracles).
- [x] Un run `eval` complet produit un rapport JSON horodaté lisible avec la ventilation par catégorie d'erreur et par étiquette de piège - checked by: `tests/test_eval_harness.py::test_run_eval_persists_timestamped_json_report_without_collisions`, `tests/test_cli.py::test_cli_eval_runs_full_benchmark_prints_summary_and_writes_json_report` et `tests/test_seed_large.py::test_full_benchmark_oracles_and_cli_eval_succeed_under_5s_on_large` (vérifiant `summary["outcome_counts"]`, `summary["tag_breakdown"]` et la table console `Ventilation par etiquette:`).
- [x] Typecheck et suite complète sont au vert - checked by: exécution de `./checks.sh` avec code de sortie `0` (`ruff`, `mypy --strict` sur 11 fichiers source, `62 passed in 42.26s`).

## Evidence

### Cycles TDD rouge → vert

1. **Slice 1 (ventilation par étiquette `tag_breakdown`)** — rouge avant implémentation (`uv run --frozen pytest tests/test_eval_harness.py -k test_run_eval_persists_timestamped_json_report_without_collisions -q`) :
   ```text
   E   KeyError: 'tag_breakdown'
   FAILED tests/test_eval_harness.py::test_run_eval_persists_timestamped_json_report_without_collisions
   1 failed, 4 deselected in 1.10s
   ```
   Puis vert après ajout de `TagStats`, `_compute_tag_breakdown` et affichage CLI (`5 passed in 1.41s`).

2. **Slice 2 (benchmark complet 28 questions `full.json`)** — rouge avant implémentation (`uv run --frozen pytest tests/test_eval_harness.py -k test_full_benchmark_structure_and_all_oracles_valid_on_small -q`) :
   ```text
   E   assert 25 <= 8
   FAILED tests/test_eval_harness.py::test_full_benchmark_structure_and_all_oracles_valid_on_small
   1 failed, 4 deselected in 0.73s
   ```
   Puis vert après création de `src/text_to_sql/benchmarks/full.json` et bascule de `DEFAULT_BENCHMARK_PATH` (`12 passed in 5.95s` sur `test_eval_harness.py` + `test_cli.py`).

### Mesure des latences des 25 oracles sur le profil `large` (442 632 lignes)

```text
oracles=25 max=q23_completed_investments_by_member_country_and_currency(99.2ms, rows=18) total=603.7ms
```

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
collected 62 items

tests/test_ask_baseline.py .........                                     [ 14%]
tests/test_cli.py .......                                                [ 25%]
tests/test_eval_harness.py .....                                         [ 33%]
tests/test_gemini_adapter.py .......                                     [ 45%]
tests/test_seed_and_executor.py ...............................          [ 95%]
tests/test_seed_large.py ...                                             [ 100%]

============================= 62 passed in 42.26s ==============================
```

### Vérification mécanique des portes

```text
$ ./.workflow/scripts/gate-check.sh --stage 5
All checked artifacts are filled.
```

## Review

Revue deux axes exécutée en parallèle par deux sous-agents indépendants (`Standards Code Reviewer` et `Spec Conformance Reviewer`) sur le diff depuis `263e5a4e44eaf9c7fa7b8b9698db4d96772b587e`. Tous les constats ont été corrigés avant commit :

### Standards

- **Hard violations** : aucune.
- **Standing Rule 2 + Smell #3 (nom `"full-v1"` dupliqué dans `full.json`, `evaluation.py` et `cli.py`)** → **Fixed** : valeur par défaut neutre `"custom"` dans `run_eval` et aide CLI dérivée dynamiquement de `DEFAULT_BENCHMARK_PATH.name`.
- **TDD Anti-pattern (risque tautologique sur `total`/`expected_exact` dans `tests/test_cli.py`)** → **Fixed** : assertions littérales indépendantes (`total == 28`, `expected_exact == 22`, `"22/28" in text`).
- **Smell #1 (Duplicated Code — boucle de validation des oracles dupliquée entre `test_eval_harness.py` et `test_seed_large.py`)** → **Fixed** : extraction de `assert_benchmark_oracles_valid` dans `tests/domain_assertions.py`.
- **Smell #2 (Duplicated Code — comptage `ALL_EVAL_OUTCOMES` dans `evaluation.py`)** → **Fixed** : extraction du helper `_count_outcomes`.
- **Smell #4 (Divergent Change — fonction unique de 135 lignes dans `tests/test_seed_large.py`)** → **Fixed** : fixture module `large_seed_state` partagée (sans rechargement supplémentaire) et découpage en 3 tests ciblés (déterminisme/séquences, pièges/secrets, oracles/CLI `eval`).

### Spec

- **Finding #1 [HIGH] (`q22` sur `EUR` ne déclenchait pas le piège `projects.current_amount` sur `large`)** → **Fixed** : `q22` basculé sur `CAD` (`q22_top5_funded_projects_cad_by_completed_investments`), où le piège diverge réellement sur `small` et sur `large`, vérifié automatiquement dans `assert_benchmark_oracles_valid`.
- **Finding #2 [MEDIUM] (`Règle multi-devise` jamais testée implicitement + indices SQL littéraux dans plusieurs énoncés)** → **Fixed** : `q08` et `q15` omettent désormais `"par devise"` (convention d'ordre de colonne consignée dans `GLOSSARY.md` sous **Règle multi-devise**), et les noms littéraux de tables/colonnes/filtres ont été retirés des questions pièges.
- **Finding #3 [MEDIUM] (`jsonb_fallback` non exercé sur un jeu mixte `fr`+`en` sur `small` et sur-étiqueté sur des tables ayant toujours `'fr'`)** → **Fixed** : `q10` transformé en jeu mixte `q10_upcoming_events_multilingual_titles` (testé contre `->>'fr'` seul et `->>'en'` seul sur `small` et `large`) et séparation des étiquettes `jsonb` vs `jsonb_fallback`.
- **Finding #4 [MEDIUM] (étiquettes `multi_currency`, `multi_join`, `members_vs_admins` trop larges et `q25` trop simple pour `hard`)** → **Fixed** : étiquettes strictement alignées sur les pièges actifs, et `q25` enrichi en jointure 3 tables (`audit_logs` → `users` → `statuses`).
- **Finding #5 [LOW] (regex de couverture des 17 tables non ancrée sur `FROM`/`JOIN`)** → **Fixed** : regex ancrée sur `\b(?:FROM|JOIN)\s+{table}\b` dans `tests/test_eval_harness.py`.

## Notes

Deux précisions métier ont été consignées dans `GLOSSARY.md` avant de figer les oracles :
- **Demande de retrait** : `payout_requests` ne porte pas de colonne `currency`, la devise associée est celle du **Portefeuille** de l'utilisateur (`wallets.currency`).
- **Règle multi-devise** : lors d'une agrégation monétaire sans devise spécifiée dans la question, la colonne devise est placée juste avant les comptages et montants agrégés.
