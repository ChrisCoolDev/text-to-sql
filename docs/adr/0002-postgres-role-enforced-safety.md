# 0002 — Lecture seule et isolation des secrets imposées par un rôle PostgreSQL

L'agent exécute ses requêtes via un rôle PostgreSQL dédié strictement lecture seule (`default_transaction_read_only = on`, `statement_timeout` borné) disposant uniquement de `GRANT SELECT` sur les 18 tables métier autorisées et à l'exclusion explicite des tables et colonnes sensibles (`two_factor_auths`, `users.password`, `users.remember_token`, `payout_requests.payment_details`). La sécurité ne repose donc pas uniquement sur un filtre applicatif contournable mais sur le moteur PostgreSQL lui-même.

## What would reverse it

L'apparition d'un besoin de requêtes nécessitant des objets temporaires incompatibles avec `default_transaction_read_only = on` ou un changement de moteur de base de données.

## Considered options

- **Validation regex / AST côté Python uniquement**: contournable via commentaires SQL, CTE modifiantes (`WITH ... AS (DELETE ...)`), fonctions à effets de bord ou `SELECT *` exposant des colonnes secrètes.
- **Exposer tout le schéma en lecture seule**: laisserait fuiter des mots de passe hashés, codes 2FA et coordonnées bancaires, et empêcherait de tester le garde-fou d'accès aux secrets dans le harnais.

## Consequences

Toute évolution des colonnes exposées nécessite de mettre à jour la liste explicite des `GRANT SELECT (...)` lors de l'initialisation du schéma. En contrepartie, une tentative d'écriture ou d'accès à un secret échoue de façon déterministe côté PostgreSQL et peut être classée proprement comme `safety_violation` dans le harnais.
