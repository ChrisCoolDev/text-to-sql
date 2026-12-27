# 04: Grand jeu de données déterministe (`seed --profile large`, 350k-500k lignes via COPY)

**What becomes true:** On peut lancer `seed --profile large` pour peupler de manière 100 % reproductible les 18 tables métier avec environ 350 000 à 500 000 lignes au total en quelques secondes via `COPY FROM STDIN`, permettant d'exécuter `ask` et `eval` sur des volumes réalistes où les mauvais `JOIN`, oublis de `LIMIT` et délais de 5 secondes se manifestent réellement.

**Blocked by:** 02

**Status:** done

**Type:** build

## Acceptance criteria

- [x] `seed --profile large` charge entre 350 000 et 500 000 lignes au total réparties sur les 18 tables métier via `psycopg` `COPY FROM STDIN`, réinitialise les séquences et conserve toutes les contraintes d'intégrité ainsi que les pièges métier (multi-devises, `JSONB` avec cas sans `'fr'`, statuts variés, désynchronisation contrôlée de `projects.current_amount`, abonnements expirés/lifetime) - checked by: `/usr/bin/time -p uv run --frozen text-to-sql seed --profile large` (**442 632 lignes** sur les 18 tables en **13,21 s** sur Apple M1 8 Go RAM) + `tests/test_seed_large.py` vérifiant les 18 séquences (`last_value == MAX(id)` et `is_called = true`), l'ensemble des pièges/invariants partagés (`tests/domain_assertions.py`), l'isolation des 4 secrets (ADR 0002) et l'exécution des 8 questions/oracles du benchmark cœur en < 5 s.
- [x] Deux exécutions consécutives de `seed --profile large` avec la même graine produisent exactement les mêmes comptages et empreintes agrégées - checked by: `tests/test_seed_large.py::test_seed_large_is_deterministic_resets_sequences_and_preserves_domain_traps` exécutant `seed_database(profile="large")` puis `run_cli(["seed", "--profile", "large"])` consécutivement contre PostgreSQL Docker et vérifiant l'égalité exacte ligne à ligne des comptages et empreintes SHA-256 sur les 18 tables.
- [x] Le profil `small` reste intact et rapide pour la boucle de tests courants (`./checks.sh`) - checked by: `/usr/bin/time -p uv run --frozen text-to-sql seed --profile small` (**821 lignes** en **0,82 s**) et exécution complète de `./checks.sh` avec code de sortie `0` (`ruff`, `mypy --strict`, `60 passed in 36.42s`).

## Evidence

### Cycles TDD rouge → vert

1. **Slice 1 (Seam 1 : `seed_database(..., profile="large")` + séquences + pièges métier)** — rouge avant implémentation (`uv run --frozen pytest tests/test_seed_large.py -q`) :
   ```text
   E   ValueError: Unsupported seed profile: 'large'
   FAILED tests/test_seed_large.py::test_seed_large_is_deterministic_resets_sequences_and_preserves_domain_traps
   1 failed in 0.91s
   ```
   Puis vert après implémentation du seeder `COPY FROM STDIN` (`1 passed in 23.85s`).

2. **Slice 2 (Seam 4 : CLI `seed --profile large` et `eval --seed-profile large`)** — rouge avant implémentation (`uv run --frozen pytest tests/test_cli.py -k test_cli_supports_large_seed_and_eval_seed_profile -q`) :
   ```text
   text-to-sql seed: error: argument --profile: invalid choice: 'large' (choose from small)
   1 failed, 6 deselected in 1.29s
   ```
   Puis vert après raccordement de `cli.py` sur `SEED_PROFILES` (`7 passed in 13.60s`).

### Mesure locale sur Apple M1 8 Go RAM (`sysctl -n machdep.cpu.brand_string hw.memsize` → `Apple M1`, `8589934592`)

```text
$ /usr/bin/time -p uv run --frozen text-to-sql seed --profile large && echo "---" && /usr/bin/time -p uv run --frozen text-to-sql seed --profile small
Seed profile=large total_rows=442632
  statuses              rows=     6 sha256=ec7200f6610769e5
  users                 rows= 20000 sha256=2b1172e807cfb50c
  profiles              rows= 20000 sha256=ea8eda142ff45ce4
  wallets               rows= 20000 sha256=a0c17055d9f771ca
  kyc_documents         rows= 25000 sha256=f56f0624c3901d12
  gamification_configs  rows=     5 sha256=ac276ab195020755
  token_transactions    rows= 81919 sha256=00bcbf427f95fcdf
  transactions          rows= 60000 sha256=4b08be9f83e11373
  projects              rows=   400 sha256=9d2610c7cef3bb00
  project_documents     rows=  1200 sha256=d4e6661f56327541
  investments           rows= 80000 sha256=ad345dfbe23deba8
  events                rows=   120 sha256=5b7067f0e0a732ee
  event_registrations   rows= 18000 sha256=cc5cfb78762f0ef9
  notifications         rows= 45000 sha256=cb014358416f877c
  two_factor_auths      rows=  6000 sha256=78e26b88795fca45
  audit_logs            rows= 35000 sha256=5af676fb080d892d
  payout_requests       rows=  8000 sha256=9973379f3c19501d
  user_subscriptions    rows= 21982 sha256=5b4423c9a424b540
real 13,21
user 2,86
sys 0,18
---
Seed profile=small total_rows=821
  statuses              rows=     6 sha256=ec7200f6610769e5
  users                 rows=    60 sha256=98465b4e83ecda45
  profiles              rows=    60 sha256=95cb2116440d9c4a
  wallets               rows=    60 sha256=d40d73136d1a4f9b
  kyc_documents         rows=    42 sha256=3f3d16582f5e85b9
  gamification_configs  rows=     5 sha256=ac276ab195020755
  token_transactions    rows=   152 sha256=3d3fc1d47b4123bd
  transactions          rows=    60 sha256=204aa2bbaf6d38b6
  projects              rows=    24 sha256=1c6743f5319d8365
  project_documents     rows=    24 sha256=8cb9e8da92ec289f
  investments           rows=   120 sha256=81c801baad098521
  events                rows=    12 sha256=5887ec65ae439ee1
  event_registrations   rows=    36 sha256=3f030b57ba76b8cd
  notifications         rows=    40 sha256=705d0f17572d3769
  two_factor_auths      rows=    15 sha256=25e0f9f427953a0c
  audit_logs            rows=    30 sha256=13ed272ca1bea349
  payout_requests       rows=    20 sha256=ab880749a9435f38
  user_subscriptions    rows=    55 sha256=a057bdb61512fb50
real 0,82
user 0,38
sys 0,05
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
collected 60 items

tests/test_ask_baseline.py .........                                     [ 15%]
tests/test_cli.py .......                                                [ 26%]
tests/test_eval_harness.py .....                                         [ 35%]
tests/test_gemini_adapter.py .......                                     [ 46%]
tests/test_seed_and_executor.py ...............................          [ 98%]
tests/test_seed_large.py .                                               [100%]

============================= 60 passed in 36.42s ==============================
```

### Vérification mécanique des portes

```text
$ ./.workflow/scripts/gate-check.sh --stage 5
All checked artifacts are filled.
```

## Review

Revue deux axes exécutée en parallèle par deux sous-agents indépendants (`Standards Code Reviewer` et `Spec Conformance Reviewer`) sur le diff depuis `1f5850922ac4615e0538d4c065ffd45583eb0d4b`. Tous les constats ont été résolus (corrigés ou acceptés avec motif) avant commit :

### Standards

- **Hard violations** : aucune.
- **Smell #1 (Duplicated Code avec dérive entre `tests/test_seed_large.py` et `tests/test_seed_and_executor.py` — `invalid_project_investments` et `remember_token` omis sur `large`)** → **Fixed** : extraction du module partagé `tests/domain_assertions.py` (`assert_domain_traps_and_invariants`) appelé par `small` et `large`, et ajout du test `users.remember_token` dans `tests/test_seed_large.py`.
- **Smell #2 (Duplicated Code — 4 tuples 11 colonnes dans `_seed_subscriptions`)** → **Fixed** : extraction de `_subscription_row(...)` à arguments nommés.
- **Smell #3 (Duplicated Code — mutation balance/timestamp dupliquée dans `_seed_token_transactions`)** → **Fixed** : extraction du helper local `_emit(entry)` dans `_ledger_rows()`.
- **Smell #4 (Primitive Obsession — JSON assemblé à la main dans `_seed_payout_requests` et `_seed_notifications`)** → **Fixed** : sérialisation uniforme via `_json_str(...)` partout (et IBAN FR à 27 caractères).
- **Smell #5 (Data Clumps `amount_choices`/`token_choices` + longueurs de tuples codées en dur `5`, `3`, `4`, `5`)** → **Fixed** : paires `(amount, tokens)` dérivées une fois dans `amount_token_choices` et `len(...)` liés hors des boucles.
- **Smell #6 (Primitive Obsession — `_EVENT_SPECS` tuple anonyme à 5 champs)** → **Fixed** : remplacement par la dataclass figée `_EventTemplate`.

### Spec

- **Finding #1 [MEDIUM] (`./checks.sh` rechargeait le profil `large` 3 fois, dont un 3e chargement redondant dans `tests/test_cli.py`)** → **Fixed** : consolidation du 2e chargement `large` via `run_cli(["seed", "--profile", "large"])` + `run_cli(["eval", "--seed-profile", "large"])` dans `tests/test_seed_large.py`, et test rapide `--seed-profile large` dans `tests/test_cli.py` (`./checks.sh` ramené de 54,73 s à 36,42 s).
- **Finding #2 [MEDIUM] (`desynced_project_count` appliquait `+1500.00` sur des projets `draft`/`cancelled` en `large`)** → **Fixed** : sélection `desynced_project_ids = set(investable_project_ids[: spec.desynced_project_count])`, vérifiée par assertion SQL `non_investable_nonzero == 0` dans `tests/domain_assertions.py`.
- **Finding #3 [LOW] (commentaire inexact et couverture partielle des pièges métier dans `tests/test_seed_large.py`)** → **Fixed** : couvert intégralement par `tests/domain_assertions.py` partagé avec `small`.
- **Finding #4 [LOW] (`audit_logs.entity_id` polymorphique pointait hors bornes en `large`)** → **Fixed** : passage de `entity_max_ids` à `_seed_audit_logs` et assertion SQL `dangling_audit_refs == 0` dans `tests/domain_assertions.py`.
- **Finding #5 [LOW] (légère dérive de format sur `small` après unification via `_ProfileSpec`, ex. `member00006@`)** → **Accepted** : le profil `small` conserve exactement 821 lignes, 0,82 s de chargement, un déterminisme strict et tous ses invariants/oracles ; unifier `small` et `large` sur un seul générateur `COPY FROM STDIN` évite toute duplication de logique.

## Notes

Mesure exacte sur Apple M1 8 Go RAM consignée dans `docs/research/postgres-safety-and-psycopg-copy.md` : **13,21 s** pour 442 632 lignes en `large` (`0,82 s` pour 821 lignes en `small`), levant le dernier élément `Unverified` de la note de recherche PostgreSQL/Psycopg.
