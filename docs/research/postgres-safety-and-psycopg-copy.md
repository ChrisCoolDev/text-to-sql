# Sécurité lecture seule PostgreSQL (rôle, `GRANT SELECT` par colonne) et `psycopg` v3 `COPY`

## Question

Comment PostgreSQL applique-t-il `GRANT SELECT` au niveau colonne, `default_transaction_read_only` et `statement_timeout`, et comment `psycopg` v3 expose-t-il `COPY FROM STDIN` ainsi que les erreurs de sécurité/timeout ?

## Findings

- PostgreSQL supporte `GRANT SELECT (col1, col2, ...) ON TABLE table_name TO role_name` pour n'autoriser la lecture que sur un sous-ensemble de colonnes ; les privilèges au niveau table ne sont pas révoqués par des opérations au niveau colonne, donc il faut n'accorder que les colonnes explicitement autorisées sans accorder `SELECT` sur toute la table - `https://www.postgresql.org/docs/current/sql-grant.html`.
- Lorsqu'un rôle ne possède `GRANT SELECT` que sur un sous-ensemble de colonnes d'une table (ex. `users` sans `password`), une requête `SELECT * FROM users` échoue avec `permission denied for table users` (`InsufficientPrivilege`) ; les requêtes (dont l'outil `sample_rows`) doivent donc lister explicitement les colonnes autorisées - `https://www.postgresql.org/docs/current/sql-grant.html`.
- `ALTER ROLE role_name SET default_transaction_read_only = on` et `ALTER ROLE role_name SET statement_timeout = '5s'` fixent des valeurs par défaut par session pour ce rôle ; comme elles peuvent être modifiées au niveau session par `SET`, la garantie d'absence d'écriture repose conjointement sur l'absence totale de privilèges `INSERT`/`UPDATE`/`DELETE`/`TRUNCATE`/`CREATE` sur le rôle et le `SET LOCAL statement_timeout` côté exécutant - `https://www.postgresql.org/docs/current/sql-alterrole.html`.
- `psycopg` v3 fournit le gestionnaire de contexte `cursor.copy("COPY table (cols) FROM STDIN")` pour charger rapidement des centaines de milliers de lignes côté client sans privilège superuser serveur - documentation Psycopg 3 (`https://www.psycopg.org/psycopg3/docs/basic/copy.html`).
- `psycopg` v3 mappe les erreurs PostgreSQL sur des exceptions typées exploitables par le harnais : `psycopg.errors.InsufficientPrivilege`, `psycopg.errors.ReadOnlySqlTransaction`, `psycopg.errors.QueryCanceled` (timeout de requête) - documentation Psycopg 3 (`https://www.psycopg.org/psycopg3/docs/api/errors.html`).
- Docker `29.1.3` (client et démon) est opérationnel sur la machine locale - vérifié par `docker version` et `docker info`.
- Chargement du profil `large` (442 632 lignes réparties sur les 18 tables métier, incluant recréation du schéma/rôle lecture seule, `psycopg` `cursor.copy()` `COPY FROM STDIN`, réinitialisation des séquences, `ANALYZE` et calcul des empreintes SHA-256 côté PostgreSQL) dans le conteneur `postgres:16-alpine` sur Apple M1 8 Go RAM : **13,21 s** en temps réel (`user 2,86 s`, `sys 0,18 s`) ; profil `small` (821 lignes) : **0,82 s** (`user 0,38 s`, `sys 0,05 s`) - vérifié par `/usr/bin/time -p uv run --frozen text-to-sql seed --profile large` et `/usr/bin/time -p uv run --frozen text-to-sql seed --profile small`.

## Unverified

- Aucun élément restant non vérifié pour cette note.
