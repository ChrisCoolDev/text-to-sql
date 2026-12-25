# 01: Tracer bullet — poser une question en SQL exécuté en lecture seule (noyau 5 tables)

**What becomes true:** On peut démarrer PostgreSQL via Docker dans un environnement Python 3.12 géré par `uv`, charger le noyau de 5 tables métier (`statuses`, `users`, `profiles`, `projects`, `investments`) avec un jeu de données `small` déterministe et un rôle lecture seule bloquant les secrets et les écritures, poser une question métier via la commande `ask --mode baseline`, et obtenir le SQL généré ainsi que son résultat exécuté sur PostgreSQL.

**Blocked by:** none (can start immediately)

**Status:** done

**Type:** build

## Acceptance criteria

- [x] L'environnement Python 3.12 (`uv`), le conteneur PostgreSQL Docker et la commande `seed --profile small` créent les 5 tables cœur, chargent des données déterministes couvrant **Palier d'adhésion**, **Membre**, **Administrateur**, **Projet** (libellé multilingue `JSONB`), **Investissement comptabilisé** (et statuts `pending`/`cancelled`/`refunded`, plusieurs devises), et deux exécutions consécutives produisent exactement les mêmes comptages et empreintes - checked by: `uv run --frozen text-to-sql seed --profile small` exécuté deux fois consécutives (500 lignes et empreintes SHA-256 identiques) + `tests/test_seed_and_executor.py` (6 tests de seed/invariants métier au vert).
- [x] Le rôle PostgreSQL lecture seule bloque toute écriture (`INSERT`, `UPDATE`, `DELETE`, DDL, CTE modifiante), toute lecture de `users.password` ou `users.remember_token`, et toute requête dépassant 5 secondes sans altérer l'état de la base - checked by: `tests/test_seed_and_executor.py` contre PostgreSQL Docker (`postgres:16-alpine`), couvrant écritures, DDL, `CREATE TEMP TABLE`, CTE modifiante, tentatives multi-instructions (`SET LOCAL statement_timeout = '0'; ...`, `ROLLBACK; SET TRANSACTION READ WRITE; ...`), lectures de colonnes secrètes / `SELECT * FROM users`, et timeout réel de 5 secondes (`pgcode == '57014'`).
- [x] L'orchestrateur `ask(question, mode="baseline")` avec un client LLM scripté exécute le SQL généré contre PostgreSQL Docker, retourne le SQL, les lignes de résultat et la trace, et propage proprement les erreurs SQL ou violations de sécurité - checked by: `tests/test_ask_baseline.py` (8 tests au vert : blocs `sql`/`postgresql`/`postgres`/nus, repli JSONB `fr`→`en`, refus explicite, erreur SQL, violations de sécurité).
- [x] L'adaptateur Google Gemini (`google-genai`) respecte le contrat fournisseur, gère le backoff sur erreur `429` et permet d'exécuter `ask --mode baseline` depuis la CLI - checked by: `tests/test_gemini_adapter.py` (7 tests de contrat sur `GenerateContentResponse` et `ClientError(429)` réels de `google-genai`, backoff exponentiel, erreurs transport réseau), `tests/test_cli.py` (4 tests smoke CLI), et exécution réelle de la CLI contre Google Gemini (`gemini-3.5-flash-lite`, 3,8 s, exit code 0).
- [x] Le script de vérification du dépôt exécute le typecheck et toute la suite de tests au vert - checked by: `./checks.sh` (code de sortie `0`).

## Evidence

### Cycles TDD rouge → vert (extraits)

1. Seam 1 (`tests/test_seed_and_executor.py` — seed & `DatabaseExecutor`) :
   - Rouge avant implémentation : `ModuleNotFoundError: No module named 'text_to_sql.config'`
   - Rouge sur sécurité/introspection avant implémentation : `17 failed, 3 passed in 6.34s`
2. Seam 2 (`tests/test_ask_baseline.py` — `ask` baseline) :
   - Rouge avant implémentation : `ModuleNotFoundError: No module named 'text_to_sql.ask'`
3. Contrat Gemini (`tests/test_gemini_adapter.py`) :
   - Rouge avant implémentation : `ImportError: cannot import name 'GeminiClient' from 'text_to_sql.llm'`
4. Seam 4 (`tests/test_cli.py` — CLI) :
   - Rouge avant implémentation : `ModuleNotFoundError: No module named 'text_to_sql.cli'`

### Exécution finale de `./checks.sh` (exit code 0)

```text
Success: no issues found in 8 source files
============================= test session starts ==============================
platform darwin -- Python 3.12.16, pytest-9.2.0, pluggy-1.7.0
rootdir: /Users/chris/Desktop/.Code/perso/text-to-sql
configfile: pyproject.toml
testpaths: tests
plugins: anyio-4.16.0
collecting ...
collected 47 items

tests/test_ask_baseline.py ........                                      [ 17%]
tests/test_cli.py ....                                                   [ 25%]
tests/test_gemini_adapter.py .......                                     [ 40%]
tests/test_seed_and_executor.py ............................             [100%]

============================== 47 passed in 7.16s ==============================
```

### Double exécution de la CLI `seed --profile small` (déterminisme)

```text
$ uv run --frozen text-to-sql seed --profile small && echo "---" && uv run --frozen text-to-sql seed --profile small
Seed profile=small total_rows=500
  statuses     rows=   6 sha256=eee30b45d487fa6b
  users        rows=  60 sha256=25bb056db22f335e
  profiles     rows=  60 sha256=e41575b1c94e3b87
  projects     rows=  24 sha256=73954dba048a0395
  investments  rows= 350 sha256=48cf1a3d083c0598
---
Seed profile=small total_rows=500
  statuses     rows=   6 sha256=eee30b45d487fa6b
  users        rows=  60 sha256=25bb056db22f335e
  profiles     rows=  60 sha256=e41575b1c94e3b87
  projects     rows=  24 sha256=73954dba048a0395
  investments  rows= 350 sha256=48cf1a3d083c0598
```

### Vérification manuelle en direct contre l'API Google Gemini (`gemini-3.5-flash-lite`)

```text
$ uv run --frozen text-to-sql ask "Combien y a-t-il de membres inscrits ?" --mode baseline --model gemini-3.5-flash-lite
SQL:
SELECT count(*) FROM users;

Resultat:
count
-----
60

Trace: mode=baseline model=gemini-3.5-flash-lite latency=3857.4ms tokens=1466/11 steps=[llm_call(3804.3ms, ok=True), sql_execution(24.2ms, ok=True)]
```

*(Fait notable : sans le glossaire, le modèle compte les 60 `users` au lieu des 55 **Membres** `role = 'member'`, illustrant concrètement l'intérêt du harnais et du glossaire.)*

## Review

Revue deux axes exécutée par deux sous-agents indépendants en parallèle (`Standards Code Reviewer` et `Spec Conformance Reviewer`). Tous les constats ont été traités avant commit :

### Standards

- **Hard #1 — Timeout dupliqué en 3 endroits + test non isolé** (`schema.py`, `config.py`, `db.py`, `test_seed_and_executor.py`) → **Fixed** : constante unique `DEFAULT_STATEMENT_TIMEOUT_MS` dans `config.py`, propagée à `apply_core_schema`, documentée dans `.env.example`, test timeout isolé avec `statement_timeout_ms=5000`.
- **Hard #2 — Tests CLI dépendants de l'ordre d'exécution** (`tests/test_cli.py`) → **Fixed** : dépendance explicite à la fixture `seeded_small` ajoutée aux tests `ask` de la CLI.
- **Hard #3 — Libellés des paliers Lifetime en dérive de `GLOSSARY.md`** (`"Or Lifetime"` vs `"Lifetime Or"`) → **Fixed** : aligné sur `GLOSSARY.md` (`"Lifetime Or"`, `"Lifetime Platine"`).
- **Judgement #4 — Littéral `gemini-flash-latest` dupliqué** → **Fixed** : constante unique `DEFAULT_GEMINI_MODEL` dans `config.py`.
- **Judgement #5 — Assertion prompt couplée au formatage `"  - password:"`** → **Fixed** : remplacée par des assertions sur frontières de mots (`\bpassword\b`, `\bremember_token\b`).
- **Judgement #6 — Test de seed monolithique multi-assertions** → **Fixed** : découpé en 5 tests d'invariants unitaires dans `tests/test_seed_and_executor.py`.
- **Judgement #7 — `sdk_client: Any` et `ignore_missing_imports` pour `google.*`** → **Fixed** : protocoles typés `_GenAIClientProtocol`/`_GenAIModelsProtocol` dans `llm.py` et suppression de l'override mypy dans `pyproject.toml`.
- **Smells #1–#7** (Duplicated Code dans `ask.py`, `db.py`, `cli.py`, fakes de tests ; Data Clumps DB ; Divergent Change `format_schema_for_prompt` ; Speculative Generality `"tool"`) → **Fixed** : helper `_build_result`, bloc `except psycopg.Error` unique, `_print_ask_result` factorisé, `tests/fakes.py` partagé, `DatabaseConfig` dans `config.py`, `format_schema_for_prompt` déplacé dans `ask.py`, rôle `"tool"` retiré jusqu'au ticket 06.

### Spec

- **C1 [HIGH] — Contournement multi-instructions du `statement_timeout` via protocole simple** → **Fixed** : exécution via `with conn.pipeline():` (protocole étendu `PQsendQueryParams` rejetant toute requête multi-instructions côté PostgreSQL, classée `safety_violation`) + test de régression `SET LOCAL statement_timeout = '0'; SELECT pg_sleep(5.5)`.
- **C2 [HIGH] — Contournement `ROLLBACK; SET TRANSACTION READ WRITE; CREATE TEMP TABLE ...` et commandes sans résultat (`SET ...`)** → **Fixed** : `REVOKE TEMP ON DATABASE ... FROM PUBLIC` et du rôle lecture seule dans `schema.py`, protocole étendu mono-instruction et rejet en `safety_violation` des commandes sans result set (`cur.description is None`), couverts par tests de régression.
- **C3 [MEDIUM] — `_FENCED_SQL_RE` cassé sur ```` ```postgresql ```` / ```` ```postgres ````** → **Fixed** : regex acceptant toute étiquette de langage de bloc clôturé + tests paramétrés (`sql`, `postgresql`, `postgres`, vide).
- **C4 [MEDIUM] — Noms Lifetime en dérive de `GLOSSARY.md`** → **Fixed** (voir Standards Hard #3).
- **C5 [LOW] — Investissements `completed` rattachés à des projets `draft`/`cancelled`** → **Fixed** : les projets `draft` n'ont aucun investissement et les projets `cancelled` uniquement des investissements `cancelled`/`refunded` + test d'invariant.
- **C6 [LOW] — Variables `.env` vides cassant les valeurs par défaut** → **Fixed** : helper `_env_or_default` dans `config.py`.
- **A1 — Erreurs réseau/transport non encapsulées en `LLMError`** → **Fixed** : capture des exceptions transport (`OSError`, `TimeoutError`, `httpx2.HTTPError`) vers `LLMError` + tests de contrat.
- **A2 — Vérification d'état inchangé incomplète dans le test sécurité** → **Fixed** : snapshot avant/après des 5 tables, des utilisateurs actifs et de `pg_tables`.
- **A3 — Test contrat Gemini ne vérifiant pas `contents`** → **Fixed** : assertions explicites sur le mapping `user`/`assistant`→`model` et l'exclusion des messages `system` de `contents`.
- **B1 — Gestion `REFUSAL:` présente dès le ticket 01** → **Accepted** : alignée avec `spec.md` (section Implementation Decisions, mode `baseline` : « ou un refus explicite si la question est impossible »), coût minimal (~20 lignes) et prépare directement le harnais d'évaluation (ticket 03).
- **B2 — Désynchronisation volontaire de `projects.current_amount` présente dès le ticket 01** → **Accepted** : alignée avec `GLOSSARY.md` (**Investissement comptabilisé**), 5 lignes dans `seed.py`, évite d'avoir des données trompeuses dès le tracer bullet.
- **B3 — Rôle `"tool"` spéculatif** → **Fixed** : supprimé de `LLMMessage.role` jusqu'au ticket 06.
- **B4 — Option `--model` et variable `STATEMENT_TIMEOUT_MS`** → `--model` **Accepted** (aligné avec `spec.md` : « modèle Flash configurable ») ; `STATEMENT_TIMEOUT_MS` **Fixed** (documentée dans `.env.example` et unifiée avec le rôle PostgreSQL).

## Notes

Premier ticket tracer bullet : périmètre strictement limité aux 5 tables cœur (`statuses`, `users`, `profiles`, `projects`, `investments`) et au mode `baseline` sans glossaire, validé de bout en bout contre PostgreSQL 16 Docker.
