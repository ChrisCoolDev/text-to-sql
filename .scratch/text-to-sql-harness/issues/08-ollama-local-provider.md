# 08: Adaptateur LLM local Ollama (`--provider ollama`)

**What becomes true:** On peut exécuter `ask` et `eval` (en mode `baseline`, et en mode `agent` avec tool calling dès que le ticket 06 est présent) contre un modèle local servi par Ollama via son endpoint `/api/chat`, à 0 € et hors ligne, simplement en passant `--provider ollama` (et en configurant le modèle via flag ou variable d'environnement).

**Blocked by:** 01

**Status:** done

**Type:** build

## Acceptance criteria

- [x] L'adaptateur Ollama implémente exactement la même interface fournisseur que l'adaptateur Gemini, supporte la génération simple et les appels d'outils structurés via `POST /api/chat` (`tools`, `message.tool_calls`, retour `role: "tool"`), remonte latence et compteurs de tokens, et remonte une erreur explicite si le serveur Ollama local n'est pas joignable - checked by: `tests/test_ollama_adapter.py` (10 tests de contrat et d'intégration couvrant génération simple, `tools` / `message.tool_calls` / roundtrip `role: "tool"` avec `tool_name` et `tool_call_id`, `prompt_eval_count` / `eval_count` / `latency_ms`, erreurs serveur injoignable `URLError`/`IncompleteRead`/`TimeoutError`/`OSError`, erreurs HTTP Ollama, JSON/arguments invalides et validation de configuration).
- [x] La CLI accepte `--provider gemini|ollama` et `--model` sur `ask` (et `eval` si présent) sans modifier la logique métier de l'orchestrateur - checked by: `tests/test_cli.py::test_cli_ask_and_eval_support_provider_and_model_flags`, `tests/test_cli.py::test_cli_ask_ollama_works_without_gemini_key_and_reports_unreachable_server` et `tests/test_ollama_adapter.py::test_ask_baseline_and_agent_work_with_ollama_client_on_postgres` (`src/text_to_sql/ask.py` non modifié).
- [x] Typecheck et suite complète sont au vert - checked by: exécution de `./checks.sh` avec code de sortie `0` (`ruff`, `mypy --strict` sur 13 fichiers source, `96 passed in 39.92s`).

## Evidence

### Cycles TDD rouge → vert

1. **Slice 1 (`OllamaClient` contrat `/api/chat`, tool calling et erreurs)** — rouge avant implémentation (`uv run --frozen pytest tests/test_ollama_adapter.py -q`) :
   ```text
   E   ImportError: cannot import name 'OllamaClient' from 'text_to_sql.llm'
   ERROR tests/test_ollama_adapter.py
   ```
   Puis vert après implémentation de `OllamaClient` dans `src/text_to_sql/llm.py` (`8 passed in 0.21s`).

2. **Slice 2 (variables d'environnement Ollama & intégration Seam 2 `ask` sur PostgreSQL Docker sans modification de `ask.py`)** — rouge avant implémentation (`uv run --frozen pytest tests/test_ollama_adapter.py -k test_load_settings_reads_ollama_env_vars_and_defaults -q`) :
   ```text
   E   AttributeError: 'Settings' object has no attribute 'ollama_base_url'
   FAILED tests/test_ollama_adapter.py::test_load_settings_reads_ollama_env_vars_and_defaults
   ```
   Puis vert après mise à jour de `src/text_to_sql/config.py` et `.env.example` (`9 passed` hors DB + `1 passed in 0.62s` sur PostgreSQL Docker en modes `baseline` et `agent`).

3. **Slice 3 (flags CLI `--provider gemini|ollama` et `--model` sur `ask` et `eval`)** — rouge avant implémentation (`uv run --frozen pytest tests/test_cli.py -k test_cli_ask_ollama_works_without_gemini_key_and_reports_unreachable_server -q`) :
   ```text
   text-to-sql: error: unrecognized arguments: --provider ollama
   FAILED tests/test_cli.py::test_cli_ask_ollama_works_without_gemini_key_and_reports_unreachable_server
   ```
   Premier passage vert ayant révélé un vrai bug proxy : `urllib.request.urlopen` routait `http://127.0.0.1:1/api/chat` via un proxy HTTP d'environnement (`400 Direct IP access is not allowed`). Corrigé en contournant les proxys pour les hôtes loopback (`localhost`, `127.0.0.1`, `::1`) via `_DIRECT_OPENER`, puis vert (`1 passed in 0.24s`).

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
collected 96 items

tests/test_ask_agent_and_glossary.py ............                        [ 12%]
tests/test_ask_baseline.py .........                                     [ 21%]
tests/test_cli.py ............                                           [ 34%]
tests/test_compare_runs.py ....                                          [ 38%]
tests/test_eval_harness.py .....                                         [ 43%]
tests/test_gemini_adapter.py ........                                    [ 52%]
tests/test_ollama_adapter.py ...........                                 [ 63%]
tests/test_seed_and_executor.py ................................         [ 96%]
tests/test_seed_large.py ...                                             [ 100%]

============================= 96 passed in 39.92s ==============================
```

### Vérification mécanique des portes et exécution Ollama réelle

```text
$ ./.workflow/scripts/gate-check.sh --stage 5
All checked artifacts are filled.
```

- **Exécution réelle sur serveur Ollama local (skipped — règle 6)** : `ollama --version` indique `client version is 0.21.2` (`Warning: could not connect to a running Ollama instance`) et aucun modèle local n'a encore été téléchargé par l'utilisateur. Aucun téléchargement multi-Go n'a été lancé sans accord ; l'évaluation empirique d'un modèle local 3B–4B (ex. `qwen2.5:3b`) pourra être ajoutée ici dès qu'un modèle est téléchargé (`ollama serve` + `ollama pull qwen2.5:3b`).

## Review

Revue deux axes exécutée en parallèle par deux sous-agents indépendants (`Standards Code Reviewer` et `Spec Conformance Reviewer`) sur le diff depuis `1d33596273da8af60d96cc1f0b074c968f986d8b`. Chaque constat est corrigé ou accepté avec motif :

### Standards

- **Hard Violation #1 (`tests/test_ollama_adapter.py` — assertions tautologiques comparant `load_settings()` aux constantes `DEFAULT_OLLAMA_*` importées du code testé)** → **Fixed** : assertions remplacées par des littéraux indépendants (`"http://localhost:11434"`, `"qwen2.5:3b"`, `120.0`) et suppression des imports `DEFAULT_OLLAMA_*`.
- **Smell #1 (`src/text_to_sql/llm.py` — attribut mort `self._base_url`)** → **Fixed** : attribut supprimé, seul `self._chat_url` est conservé.
- **Smell #2 (`src/text_to_sql/llm.py` — nom imprécis `_urlopen_post`)** → **Fixed** : renommé en `_urlopen_direct_loopback`.
- **Smell #3 (`src/text_to_sql/llm.py` — Divergent Change potentiel : protocole + Gemini + Ollama dans un même fichier)** → **Accepted** : le périmètre de la spec fixe exactement deux adaptateurs (Gemini et Ollama) ; conserver `LLMClient` et les deux adaptateurs dans `llm.py` évite une fragmentation prématurée et reste aligné sur la structure du dépôt.
- **Smell #4 (`src/text_to_sql/cli.py` — Feature Envy dans `_default_llm_factory`)** → **Fixed** : construction des adaptateurs déplacée dans `create_llm_client` (`src/text_to_sql/llm.py`) ; `cli.py` n'importe plus ni `GeminiClient` ni `OllamaClient`.
- **Smell #5 (`cli.py` / `tests/test_cli.py` / `tests/test_seed_large.py` — Shotgun Surgery sur la signature `LLMFactory`)** → **Accepted** : seuls deux paramètres de sélection LLM existent dans la spec (`--provider` et `--model`), tous les sites sont typés par `mypy --strict`, et une dataclass wrapper supplémentaire n'apporte pas de valeur sans troisième paramètre prévu.
- **Smell #6 (`src/text_to_sql/config.py` — Data Clumps `ollama_*` sur `Settings`)** → **Accepted** : cohérent avec le style plat déjà retenu pour `gemini_api_key`/`gemini_model` sur `Settings` et préserve la rétrocompatibilité des constructeurs `Settings(...)` dans toute la suite de tests.
- **Smell #7 (`tests/test_ollama_adapter.py` — `hdrs=None # type: ignore[arg-type]` sur `HTTPError`)** → **Fixed** : remplacé par `email.message.Message()` sans `# type: ignore`.

### Spec

- **Finding #1 [MEDIUM] (`src/text_to_sql/llm.py` — `http.client.HTTPException` non interceptée dans `OllamaClient.generate` et `_extract_ollama_http_error`, et `exc.close()` absent)** → **Fixed** : `http.client.HTTPException` ajoutée aux exceptions capturées en `LLMError`, `exc.close()` appelé dans `finally`, et test de contrat ajouté avec `http.client.IncompleteRead`.
- **Finding #2 [MEDIUM] (`src/text_to_sql/llm.py` — `tool_call_id` omis sur les messages `role: "tool"` alors que `id` est renvoyé sur `tool_calls`)** → **Fixed** : `"tool_call_id"` désormais sérialisé quand présent aux côtés de `"tool_name"`, et assertion mise à jour dans `tests/test_ollama_adapter.py`.
- **Finding #3 [LOW] (`src/text_to_sql/llm.py` — `timeout_s` acceptait `nan`/`inf`)** → **Fixed** : validation `math.isfinite(timeout_s)` ajoutée + tests pour `float("nan")` et `float("inf")`.
- **Finding #4 [LOW] (`cli.py` / `llm.py` — `--model ""` ignoré silencieusement et `ValueError` non gérée autour de `load_settings()`)** → **Fixed** : test explicite `model_override is None` dans `create_llm_client` (avec validation non-vide sur `GeminiClient` et `OllamaClient`) et capture de `ValueError` autour de `load_settings()` dans `run_cli()` (code de sortie `2`).
- **Finding #5 [LOW] (`tests/test_cli.py` — override `--model` via la factory par défaut non couvert)** → **Fixed** : cas `--provider ollama --model ""` sans `llm_factory` ajouté dans `test_cli_ask_ollama_works_without_gemini_key_and_reports_unreachable_server` (code `2`, `Erreur de configuration`).
- **Finding #6 [LOW] (exécution réelle Ollama non documentée)** → **Fixed** : statut réel de l'environnement local et raison du skip documentés dans `Evidence` (règle 6).

## Notes

Si un petit modèle local (3B-4B adapté aux 8 Go de RAM de l'Apple M1, ex. `qwen2.5:3b`) est téléchargé ultérieurement par l'utilisateur, documenter le modèle testé et ses performances observées dans `Evidence`.
