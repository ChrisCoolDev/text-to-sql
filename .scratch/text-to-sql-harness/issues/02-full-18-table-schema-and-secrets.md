# 02: Schéma métier complet (18 tables) et isolation complète des secrets

**What becomes true:** La base PostgreSQL contient l'ensemble des 18 tables métier issues de `connector360` (les 5 tables cœur plus `wallets`, `kyc_documents`, `gamification_configs`, `token_transactions`, `transactions`, `project_documents`, `events`, `event_registrations`, `notifications`, `two_factor_auths`, `audit_logs`, `payout_requests`, `user_subscriptions`), les secrets restants sont bloqués par PostgreSQL, le seed `small` couvre tous les pièges métier du glossaire, et `ask` peut interroger tout le domaine.

**Blocked by:** 01

**Status:** open

**Type:** build

## Acceptance criteria

- [ ] `seed --profile small` crée et peuple de façon déterministe les 18 tables métier avec leurs contraintes d'intégrité, devises multiples, **Portefeuilles** (fiat + **Tokens**), **Transactions fiat**, **Demandes de retrait**, **Abonnements** (annuels actifs, expirés et `lifetime`), **Vérifications KYC** et pièces justificatives, **Événements** et inscriptions, ainsi qu'un écart volontaire sur `projects.current_amount` par rapport aux **Investissements comptabilisés** - checked by: exécution de `seed --profile small` et tests d'intégration vérifiant les 18 tables et la reproductibilité.
- [ ] Le rôle PostgreSQL lecture seule bloque en plus tout accès à `two_factor_auths` et à `payout_requests.payment_details`, tout en autorisant la lecture des colonnes métier de `payout_requests` et des 16 autres tables exposées - checked by: tests automatisés sur le seam `DatabaseExecutor.execute_readonly` contre PostgreSQL Docker.
- [ ] Le contexte de schéma fourni à `ask --mode baseline` expose les 17 tables autorisées et leurs colonnes filtrées (jamais les tables/colonnes secrètes) - checked by: tests sur le seam `ask` vérifiant le prompt de schéma et l'exécution de requêtes sur les nouvelles tables.
- [ ] Typecheck et suite complète sont au vert - checked by: exécution de `./checks.sh` avec code de sortie 0.

## Evidence

(À remplir en stage 5.)

## Review

(À remplir en stage 6.)

## Notes

Les 7 tables techniques Laravel du dépôt source (`cache`, `jobs`, `failed_jobs`, `personal_access_tokens`, `email_verifications`, `password_reset_tokens`, `activity_log`) restent volontairement exclues.
