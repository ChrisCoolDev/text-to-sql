# 06: Mode agent Python pur (4 outils, auto-correction, max 6 tours) et bascule glossaire

**What becomes true:** On peut exécuter `ask` (et `eval` dès que le ticket 03 est fait) en mode `agent` Python pur avec 4 outils d'inspection et d'exécution (`list_tables`, `describe_table`, `sample_rows`, `execute_sql`), auto-correction sur erreur PostgreSQL dans la limite de 6 tours et trace structurée complète, et activer ou désactiver l'injection du glossaire métier (`--with-glossary` / `--no-glossary`) dans les deux modes `baseline` et `agent`.

**Blocked by:** 02

**Status:** done

**Type:** build

## Acceptance criteria

- [x] Les 4 outils (`list_tables`, `describe_table`, `sample_rows` listant explicitement les colonnes autorisées sans jamais utiliser `SELECT *` sur les tables à colonnes restreintes, et `execute_sql` avec aperçu tronqué à 50 lignes pour le modèle) fonctionnent contre PostgreSQL Docker sous le rôle lecture seule - checked by: `tests/test_seed_and_executor.py::test_executor_inspection_and_sampling_tools_respect_column_grants` et `tests/test_ask_agent_and_glossary.py::test_ask_agent_uses_four_tools_explicit_sample_columns_and_50_row_preview_truncation` (`17` tables autorisées listées, `two_factor_auths` exclue, `users`/`payout_requests` échantillonnées par colonnes autorisées explicites sans `password`/`remember_token`/`payment_details` avec plafond `5`, `execute_sql` renvoie un aperçu tronqué à `50` lignes avec `truncated=True` et `row_count=120` tout en conservant les `120` lignes dans `AskResult.rows`).
- [x] En mode `agent`, lorsque `execute_sql` renvoie une erreur PostgreSQL (syntaxe, colonne inexistante, type `JSONB`, violation `SELECT *`), l'agent reçoit l'erreur exacte, se corrige au tour suivant et retourne le résultat final avec la trace complète des tours, sans jamais dépasser 6 tours - checked by: `tests/test_ask_agent_and_glossary.py` (`test_ask_agent_self_corrects_after_postgres_error` paramétré sur les 4 erreurs avec vérification des SQL intermédiaires dans `TraceStep.sql`, `test_ask_agent_stops_at_six_turn_budget_without_exceeding_cap`, `test_ask_agent_preserves_safety_violation_when_budget_exhausted_on_forbidden_sql`, `test_ask_agent_refuses_impossible_question_cleanly_after_schema_inspection`, `test_ask_agent_reuses_last_successful_sql_on_prose_final_answer_and_not_after_subsequent_error`).
- [x] L'option `--with-glossary` / `--no-glossary` fonctionne sur `baseline` et `agent`, et l'activation du glossaire injecte effectivement les règles métier dans le contexte envoyé au LLM et est enregistrée dans la configuration de trace/rapport - checked by: `tests/test_ask_agent_and_glossary.py::test_ask_glossary_toggle_injects_business_rules_and_records_config` (`baseline` et `agent`), `tests/test_ask_agent_and_glossary.py::test_load_business_glossary_rejects_empty_domain_section`, `tests/test_cli.py::test_cli_ask_agent_mode_and_glossary_toggle_flags` et `tests/test_cli.py::test_cli_eval_supports_agent_mode_and_with_glossary_flag` (vérification de l'injection de `GLOSSARY.md` dans le prompt système, `AskResult.with_glossary`, `glossary=True|False` dans la trace CLI et `config.with_glossary` dans le rapport JSON `eval`).
- [x] Typecheck et suite complète sont au vert - checked by: exécution de `./checks.sh` avec code de sortie `0` (`ruff`, `mypy --strict` sur 12 fichiers source, `78 passed in 41.48s`).

## Evidence

### Cycles TDD rouge → vert

1. **Slice 1 (tool calling dans `GeminiClient` / `LLMClient`)** — rouge avant implémentation (`uv run --frozen pytest tests/test_gemini_adapter.py -q`) :
   ```text
   E   ImportError: cannot import name 'ToolCall' from 'text_to_sql.llm'
   ERROR tests/test_gemini_adapter.py
   ```
   Puis vert après ajout de `ToolDefinition`, `ToolCall`, gestion `FunctionDeclaration` / `Part.from_function_response` (`8 passed in 0.24s`).

2. **Slice 2 (outils d'inspection/échantillonnage DB dans `DatabaseExecutor` + chargeur `GLOSSARY.md`)** — rouge avant implémentation (`uv run --frozen pytest tests/test_seed_and_executor.py -k test_executor_inspection_and_sampling_tools_respect_column_grants -q`) :
   ```text
   E   AttributeError: 'DatabaseExecutor' object has no attribute 'list_authorized_tables'
   FAILED tests/test_seed_and_executor.py::test_executor_inspection_and_sampling_tools_respect_column_grants
   1 failed, 31 deselected in 0.95s
   ```
   Puis vert après ajout de `list_authorized_tables`, `describe_authorized_table` (colonnes, FK, index autorisés), `sample_authorized_rows` (colonnes autorisées explicites) et `src/text_to_sql/glossary.py` (`1 passed, 31 deselected in 0.77s`).

3. **Slice 3 (mode `agent` Python pur et bascule glossaire dans `ask`)** — rouge avant implémentation (`uv run --frozen pytest tests/test_ask_agent_and_glossary.py -q`) :
   ```text
   E   TypeError: ask() got an unexpected keyword argument 'with_glossary'
   E   ValueError: Unsupported mode: 'agent'
   10 failed in 0.68s
   ```
   Puis vert après implémentation de `_run_agent`, des 4 handlers d'outils et de l'injection du glossaire (`19 passed in 1.31s` sur `test_ask_agent_and_glossary.py` + `test_ask_baseline.py`).

4. **Slice 4 (options CLI `--mode agent` et `--with-glossary` / `--no-glossary` sur `ask` et `eval`)** — rouge avant implémentation (`uv run --frozen pytest tests/test_cli.py -k "agent_mode or with_glossary" -q`) :
   ```text
   argparse.ArgumentError: argument --mode: invalid choice: 'agent' (choose from baseline)
   2 failed, 7 deselected in 0.79s
   ```
   Puis vert après mise à jour de `src/text_to_sql/cli.py` (`9 passed in 4.18s`).

### Exécution finale de `./checks.sh` (après corrections de revue, exit code 0)

```text
All checks passed!
Success: no issues found in 12 source files
============================= test session starts ==============================
platform darwin -- Python 3.12.16, pytest-9.2.0, pluggy-1.7.0
rootdir: /Users/chris/Desktop/.Code/perso/text-to-sql
configfile: pyproject.toml
testpaths: tests
plugins: anyio-4.16.0
collecting ...
collected 78 items

tests/test_ask_agent_and_glossary.py ............                        [ 15%]
tests/test_ask_baseline.py .........                                     [ 26%]
tests/test_cli.py .........                                              [ 38%]
tests/test_eval_harness.py .....                                         [ 44%]
tests/test_gemini_adapter.py ........                                    [ 55%]
tests/test_seed_and_executor.py ................................         [ 96%]
tests/test_seed_large.py ...                                             [ 100%]

============================= 78 passed in 41.48s ==============================
```

### Vérification mécanique des portes

```text
$ ./.workflow/scripts/gate-check.sh --stage 5
All checked artifacts are filled.
```

## Review

Revue deux axes exécutée en parallèle par deux sous-agents indépendants (`Standards Code Reviewer` et `Spec Conformance Reviewer`) sur le diff depuis `fd68736682a6a59c6297abedfac797bb26dda885`. Chaque constat est soit corrigé avant commit, soit accepté avec justification :

### Standards

- **Hard Violation #1 (`glossary.py` — garde de section vide inatteignable car l'en-tête était inclus dans `content`)** → **Fixed** : validation du corps (`section_lines[1:]`) + test `test_load_business_glossary_rejects_empty_domain_section`.
- **Hard Violation #2 (`tests/test_gemini_adapter.py` — mock drift : 1 `FunctionCall` pour 2 `FunctionResponse`)** → **Fixed** : ajout du second `FunctionCall` (`call-2`, `list_tables`) sur `turn1` pour coller au protocole réel Gemini.
- **Data Clumps / Duplicated Code (`ask.py` — `_build_result` appelé 9× avec 15 arguments)** → **Fixed** : closures `_finish(...)` locales dans `_run_baseline` et `_run_agent`.
- **Divergent Change / Duplicated Code (`ask.py` — `_execute_agent_tool` monolithique de 231 lignes, validation `table_name` dupliquée, clés d'erreur `"error"` vs `"error_message"` incohérentes, formatage `sql_execution` dupliqué)** → **Fixed** : découpage en 4 handlers + table `_TOOL_HANDLERS`, extraction de `_require_table_name` et `_make_sql_trace_step`, unification sur la clé `"error_message"`.
- **Standing Rule 2 (`ask.py` — `SUPPORTED_MODES` manuel + `5` codé en dur dans la description d'outil)** → **Fixed** : `SUPPORTED_MODES = get_args(AskMode)` et interpolation de `{MAX_SAMPLE_ROWS}`.
- **Heuristique `_SQL_START_RE` (`ask.py` — faux positif sur `"Table ..."` et mots-clés SQL manquants)** → **Fixed** : retrait de `TABLE`, ajout de `COPY`/`DO`/`GRANT`/`REVOKE`/`CALL`/`BEGIN`/`COMMIT`/`ROLLBACK` et ciblage strict de `SET` sur les directives PostgreSQL (`LOCAL`, `SESSION`, `TRANSACTION`, `ROLE`, etc.).
- **Provider leakage & invariant `LLMMessage` (`llm.py` — `thought_signature` spécifique Gemini et `tool_name or ""` silencieux)** → **Fixed** : renommé en `provider_signature` et ajout de `__post_init__` validant `role == "tool"` / `tool_calls`.
- **Introspection redondante & quoting manuel (`db.py` — `describe_authorized_table` chargeant les 17 tables, `sample_authorized_rows` ouvrant 2 connexions, `_quote_ident` manuel)** → **Fixed** : `_introspect_tables(table_name=...)` ciblé, connexion unique dans `sample_authorized_rows`, quoting via `psycopg.sql.SQL`/`Identifier`/`Literal`.
- **CLI `ValueError` non intercepté sur `load_business_glossary` (`cli.py`)** → **Fixed** : capture de `ValueError` dans `ask` et `eval` (code de sortie `2`, message propre sur `stderr`).
- **Duplicated Code (`tests/fakes.py` — valeurs par défaut `120/25/12.5` répétées)** → **Fixed** : normalisation de `str` en `ScriptedTurn(text=item)`.
- **Duplicated Code mineur (`_sum_optional_tokens` dans `ask.py` vs `_sum_optional_ints` dans `evaluation.py`)** → **Accepted** : helper de 2 lignes sur stdlib ; créer un module utilitaire partagé ou coupler `evaluation` à un helper privé de `ask` ajouterait plus d'indirection que de clarté.
- **Lecture directe de `GLOSSARY.md` dans `ask.py` sans cache/injection** → **Accepted** : lecture d'un fichier de ~6 Ko (<0,05 ms, négligeable face à un appel LLM/PostgreSQL), préservant une signature publique simple sur Seam 2 (`ask(question, executor, llm, mode, with_glossary)`).
- **Test end-to-end 4 outils de 125 lignes (`tests/test_ask_agent_and_glossary.py`)** → **Accepted** : couvre un scénario vertical complet des 4 outils dans une seule conversation réaliste ; les autres comportements (auto-correction, plafond 6 tours, refus, glossaire, prose/erreur) sont déjà isolés dans des tests dédiés.

### Spec

- **Finding #1 [MEDIUM] (`TraceStep` ne conservait pas les requêtes SQL intermédiaires et la CLI omettait le détail par tour)** → **Fixed** : ajout de `TraceStep.sql` rempli sur chaque `sql_execution`, affichage détaillé tour par tour en mode `agent` dans `_print_ask_result`, et assertion sur les SQL intermédiaires dans `test_ask_agent_self_corrects_after_postgres_error`.
- **Finding #2 [LOW] (paramètre public `max_turns` non demandé sur `ask()`)** → **Fixed** : paramètre retiré de l'API publique ; `_run_agent` applique directement la constante `MAX_AGENT_TURNS = 6`.
- **Finding #3 [LOW] (prose finale après `execute_sql` en `safety_violation` exécutée comme SQL et masquant `safety_violation`)** → **Fixed** : si la réponse finale n'est pas du SQL et que la dernière exécution a échoué, retour direct de `last_outcome` en conservant `last_sql` et `error_kind` + test dédié.
- **Finding #4 [LOW] (`sample_authorized_rows` classait une table inexistante en `safety_violation`)** → **Fixed** : distinction via `pg_class` entre table existante interdite (`safety_violation`) et table absente (`syntax_or_runtime_error`), alignée sur `execute_readonly` + test dédié.
- **Finding #5 [LOW] (`ValueError` de `load_business_glossary` non intercepté dans `cli.py`)** → **Fixed** : intercepté dans `ask` et `eval` avec code de sortie `2`.

## Notes

Rester en Python pur sans aucun framework agentique (ADR 0003) afin que la boucle tool-use et sa trace restent totalement lisibles.
