# 0001 — Évaluation par exécution réelle sur PostgreSQL

Chaque question du harnais est jugée en exécutant la requête générée et la requête oracle sur une instance PostgreSQL réelle (Docker) chargée avec un jeu de données figé, puis en comparant leurs ensembles de résultats. Ce choix garantit que deux requêtes SQL équivalentes ne produisent pas de faux négatifs et qu'un SQL syntaxiquement valide mais faux sur les données est bien détecté.

## What would reverse it

Un coût de temps d'exécution ou de maintenance du jeu de données empêchant d'exécuter la suite complète en quelques minutes sur la machine locale (Apple M1, 8 Go RAM).

## Considered options

- **Comparaison textuelle ou AST du SQL**: rejette des requêtes valides écrites différemment (CTE vs sous-requête, ordre des jointures) et ne détecte pas les erreurs sémantiques subtiles.
- **SQLite en mémoire**: syntaxe différente de PostgreSQL (notamment `JSONB`, opérateurs `->>`, types `NUMERIC`, fonctions de date, rôles et permissions) et explicitement refusé dans `PROJECT.md`.
- **LLM-as-a-judge seul**: non déterministe, coûteux en quota, incapable de vérifier l'exactitude arithmétique réelle des résultats et refusé dans `PROJECT.md`.

## Consequences

Le harnais nécessite un conteneur PostgreSQL Docker démarré et un jeu de données déterministe reproductible. Le comparateur de résultats doit gérer proprement les types Python/Postgres (`Decimal`, `date`, `datetime`, `None`), la tolérance numérique et les questions ordonnées vs non ordonnées.
