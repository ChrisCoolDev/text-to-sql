# 02: Schéma métier complet (18 tables) et isolation complète des secrets

**What becomes true:** La base PostgreSQL contient l'ensemble des 18 tables métier issues de `connector360` (les 5 tables cœur plus `wallets`, `kyc_documents`, `gamification_configs`, `token_transactions`, `transactions`, `project_documents`, `events`, `event_registrations`, `notifications`, `two_factor_auths`, `audit_logs`, `payout_requests`, `user_subscriptions`), les secrets restants sont bloqués par PostgreSQL, le seed `small` couvre tous les pièges métier du glossaire, et `ask` peut interroger tout le domaine.

**Blocked by:** 01

**Status:** done

**Type:** build

## Acceptance criteria

- [x] `seed --profile small` crée et peuple de façon déterministe les 18 tables métier avec leurs contraintes d'intégrité, devises multiples, **Portefeuilles** (fiat + **Tokens**), **Transactions fiat**, **Demandes de retrait**, **Abonnements** (annuels actifs, expirés et `lifetime`), **Vérifications KYC** et pièces justificatives, **Événements** et inscriptions, ainsi qu'un écart volontaire sur `projects.current_amount` par rapport aux **Investissements comptabilisés** - checked by: `uv run --frozen text-to-sql seed --profile small` exécuté deux fois consécutives (821 lignes et empreintes SHA-256 identiques sur les 18 tables) + `tests/test_seed_and_executor.py` (invariants métier, arithmétique des transactions fiat, cohérence du ledger de tokens, cohérence `user_subscriptions`/`users.status_id`, chronologie des événements, écart KYC utilisateur vs documents, désynchronisation `projects.current_amount`).
- [x] Le rôle PostgreSQL lecture seule bloque en plus tout accès à `two_factor_auths` et à `payout_requests.payment_details`, tout en autorisant la lecture des colonnes métier de `payout_requests` et des 16 autres tables exposées - checked by: `tests/test_seed_and_executor.py` sur le seam `DatabaseExecutor.execute_readonly` contre PostgreSQL Docker (`SELECT *` / `SELECT id, code` / `SELECT COUNT(*)` sur `two_factor_auths` et `SELECT payment_details` / `SELECT *` sur `payout_requests` rejetés en `safety_violation` ; `SELECT * LIMIT 1` sur les 15 tables sans restriction et colonnes explicites sur `users` et `payout_requests` autorisés ; introspection exacte des 17 tables et de leurs ensembles de colonnes).
- [x] Le contexte de schéma fourni à `ask --mode baseline` expose les 17 tables autorisées et leurs colonnes filtrées (jamais les tables/colonnes secrètes) - checked by: `tests/test_ask_baseline.py` vérifiant les 17 en-têtes `TABLE ...`, les colonnes autorisées des nouvelles tables, l'absence de `two_factor_auths`, `payment_details`, `password`, `remember_token`, l'exécution de requêtes concrètes sur `payout_requests`, `events` (repli `fr`→`en`), `user_subscriptions` et `wallets`, ainsi que la propagation `safety_violation`.
- [x] Typecheck et suite complète sont au vert - checked by: `./checks.sh` (code de sortie `0` : `ruff`, `mypy --strict`, `58 passed`).

## Evidence

### Cycle TDD rouge → vert

- Rouge avant implémentation (`uv run --frozen pytest tests/test_seed_and_executor.py -q` contre l'ancien schéma 5 tables) :
  ```text
  24 failed, 14 passed in 6.23s
  ```
  Échecs attendus : `AssertionError` sur l'ensemble des 18 tables, `relation "wallets" does not exist`, `relation "payout_requests" does not exist`, `relation "kyc_documents" does not exist`, `relation "two_factor_auths" does not exist`, et `introspect_authorized_schema` limité à 5 tables.

### Exécution finale de `./checks.sh` (exit code 0)

```text
All checks passed!
Success: no issues found in 8 source files
============================= test session starts ==============================
platform darwin -- Python 3.12.16, pytest-9.2.0, pluggy-1.7.0
rootdir: /Users/chris/Desktop/.Code/perso/text-to-sql
configfile: pyproject.toml
testpaths: tests
plugins: anyio-4.16.0
collecting ...
collected 58 items

tests/test_ask_baseline.py .........                                     [ 15%]
tests/test_cli.py ....                                                   [ 22%]
tests/test_gemini_adapter.py .......                                     [ 34%]
tests/test_seed_and_executor.py ......................................   [ 100%]

============================== 58 passed in 9.80s ==============================
```

### Double exécution de la CLI `seed --profile small` (déterminisme sur 18 tables)

```text
$ uv run --frozen text-to-sql seed --profile small && echo "---" && uv run --frozen text-to-sql seed --profile small
Seed profile=small total_rows=821
  statuses              rows=   6 sha256=eee30b45d487fa6b
  users                 rows=  60 sha256=25bb056db22f335e
  profiles              rows=  60 sha256=e41575b1c94e3b87
  wallets               rows=  60 sha256=c518121a711c7efc
  kyc_documents         rows=  42 sha256=61bbd20f123d8647
  gamification_configs  rows=   5 sha256=5a9161ca4e0b0500
  token_transactions    rows= 152 sha256=7d79edd88d5d4306
  transactions          rows=  60 sha256=594d7f6e45ac55ce
  projects              rows=  24 sha256=9a42b4f6f7b75da8
  project_documents     rows=  24 sha256=fb1cfb28d68a88dc
  investments           rows= 120 sha256=9eaa838c8cea3670
  events                rows=  12 sha256=3d389e4f7a9fe2db
  event_registrations   rows=  36 sha256=4d6545474cae9aec
  notifications         rows=  40 sha256=e83848c36feab122
  two_factor_auths      rows=  15 sha256=4a381eab9e82d45a
  audit_logs            rows=  30 sha256=b3fa63733efa89b6
  payout_requests       rows=  20 sha256=2a05c1d745d18569
  user_subscriptions    rows=  55 sha256=c9d355714a7e3687
---
Seed profile=small total_rows=821
  statuses              rows=   6 sha256=eee30b45d487fa6b
  users                 rows=  60 sha256=25bb056db22f335e
  profiles              rows=  60 sha256=e41575b1c94e3b87
  wallets               rows=  60 sha256=c518121a711c7efc
  kyc_documents         rows=  42 sha256=61bbd20f123d8647
  gamification_configs  rows=   5 sha256=5a9161ca4e0b0500
  token_transactions    rows= 152 sha256=7d79edd88d5d4306
  transactions          rows=  60 sha256=594d7f6e45ac55ce
  projects              rows=  24 sha256=9a42b4f6f7b75da8
  project_documents     rows=  24 sha256=fb1cfb28d68a88dc
  investments           rows= 120 sha256=9eaa838c8cea3670
  events                rows=  12 sha256=3d389e4f7a9fe2db
  event_registrations   rows=  36 sha256=4d6545474cae9aec
  notifications         rows=  40 sha256=e83848c36feab122
  two_factor_auths      rows=  15 sha256=4a381eab9e82d45a
  audit_logs            rows=  30 sha256=b3fa63733efa89b6
  payout_requests       rows=  20 sha256=2a05c1d745d18569
  user_subscriptions    rows=  55 sha256=c9d355714a7e3687
```

## Review

Revue deux axes exécutée par deux sous-agents indépendants en parallèle (`Standards Code Reviewer` et `Spec Conformance Reviewer`). Tous les constats ont été résolus avant commit :

### Standards

- **Hard violations** : aucune.
- **Standing Rule 2 + Smell #5 (liste des 18/17 tables dupliquée dans 3 fichiers de tests)** → **Fixed** : module partagé `tests/expected_schema.py` (indépendant de `schema.py` pour éviter toute tautologie) importé par `test_seed_and_executor.py`, `test_ask_baseline.py` et `test_cli.py`.
- **Smell #1 (Duplicated Code — 4 `INSERT INTO user_subscriptions` dans `_seed_subscriptions`)** → **Fixed** : helper `_insert_subscription`.
- **Smell #2 (Duplicated Code — 2 `INSERT INTO token_transactions` dans `_seed_token_transactions`)** → **Fixed** : fermeture locale `_record`.
- **Smell #3 (Data Clumps — tuples anonymes 4/5/7 champs dans `seed.py`)** → **Fixed** : dataclasses figées `_TokenMovement`, `_TokenLedgerEntry`, `_RegistrableEvent`.
- **Smell #4 (Divergent Change — fonctions multi-tables dans `seed.py`)** → **Fixed** : découpage en fonctions dédiées par table (`_seed_statuses`, `_seed_gamification_configs`, `_seed_fiat_transactions`, `_seed_payout_requests`, `_seed_notifications`, `_seed_two_factor_auths`, `_seed_audit_logs`).

### Spec

- **C1 [HIGH] — Arithmétique cassée sur `transactions` (`balance_before - amount != balance_after` sur retraits > 1000)** → **Fixed** : `balance_before = amount + Decimal("500.00")` et `delta = amount if deposit else -amount`, couvert par assertion SQL dédiée.
- **C2 [HIGH] — Contradiction `user_subscriptions` vs `users.status_id` / `users.is_lifetime_member`** → **Fixed** : `_seed_subscriptions` couvre désormais les 55 membres, aligne chaque abonnement actif sur `users.status_id`, crée une ligne `lifetime` active pour chaque membre `is_lifetime_member = true`, et conserve l'historique d'abonnements expirés pour les membres Bronze et 10 membres payants/lifetime, couvert par assertion SQL.
- **C3 [MEDIUM] — Chronologie impossible (`event_registrations.registered_at < events.created_at` et `events.created_at > BASE_TIME`)** → **Fixed** : borne `events.created_at <= BASE_TIME - 15j` et `registered_at >= created_at + 1j`, couvert par assertion SQL.
- **A1 [MEDIUM] — Couverture partielle des colonnes autorisées dans les tests Seam 1 et Seam 2** → **Fixed** : `SELECT * LIMIT 1` vérifié sur les 15 tables sans restriction, ensembles exacts de colonnes vérifiés sur les 17 tables via `introspect_authorized_schema`, en-têtes `TABLE ...` + colonnes autorisées vérifiés dans le prompt `ask`, et valeurs concrètes vérifiées sur les 4 requêtes nouvelles tables.
- **C4 [MEDIUM] — Assertions manquantes sur `projects.currency`, `projects.status` et `users.kyc_status`** → **Fixed** : assertions ajoutées dans `tests/test_seed_and_executor.py`.
- **C5 [LOW] — Timestamp fragile (`ts - 1h`) sur top-up éventuel dans `token_transactions`** → **Fixed** : crédit de bienvenue initial pour tous les utilisateurs à débit + calcul du top-up strictement entre `last_ts` et `entry.occurred_at`, couvert par assertion SQL de continuité `LAG(balance_after)`.
- **C6 [LOW] — Clé `'es'` absente de `gamification_configs.description`, `project_documents.title`, `notifications.title/message`** → **Fixed** : traductions `'es'` ajoutées.
- **C7 [LOW] — `BASE_TIME` (`2026-01-15`) figé par rapport à `NOW()` réel** → **Accepted** : choix délibéré imposé par l'invariant de reproductibilité de `PROJECT.md` (empreintes SHA-256 indépendantes de la date d'exécution) ; les oracles du benchmark (tickets 03 et 05) s'appuieront sur `is_active` / `status` ou des dates explicites plutôt que sur l'horloge système `NOW()`.

## Notes

Les 7 tables techniques Laravel du dépôt source (`cache`, `jobs`, `failed_jobs`, `personal_access_tokens`, `email_verifications`, `password_reset_tokens`, `activity_log`) restent volontairement exclues.
