# text-to-sql (crowd-investing)

## Problem

Répondre à des questions métier ad hoc sur la base de données de crowd-investing (`connector360`) demande aujourd'hui de maîtriser manuellement un schéma relationnel complexe (utilisateurs, profils, portefeuilles, KYC, projets, investissements, transactions, statuts, abonnements, événements, paiements). Toute aide automatisée pour interroger ces données reste inutilisable en confiance tant qu'on ne peut pas observer et quantifier objectivement à quelle fréquence, sur quels types de questions et de quelle manière elle produit une réponse fausse.

## Invariants

- Exécution strictement en lecture seule sur la base (cassé si : une requête générée modifie des données, altère le schéma ou laisse un effet de bord dans PostgreSQL).
- Vérité mesurée par exécution réelle sur PostgreSQL contre un oracle métier, jamais par comparaison textuelle du SQL (cassé si : deux requêtes SQL équivalentes produisent un faux négatif, ou si une requête syntaxiquement valide renvoyant un résultat faux est comptée juste).
- Mesures reproductibles et horodatées sur un jeu de données figé (cassé si : deux runs identiques ne sont pas comparables, ou si un run modifie l'état de la base entre deux questions ou entre deux exécutions).
- Isolation totale du dépôt source `connector360-api` (cassé si : un fichier de `connector360-api` est modifié par ce projet).

## Non-goals

- Interface web, dashboard ou serveur HTTP de production.
- Support multi-SGBD (PostgreSQL uniquement ; pas de MySQL ni de SQLite).
- Fine-tuning de modèle de langage.
- Authentification multi-tenant, gestion des droits applicatifs ou déploiement cloud.
- Génération de graphiques ou d'analyses narratives au-delà du SQL et de son résultat tabulaire.

## Done

- Une commande locale prend une question métier en langage naturel, produit une requête SQL, l'exécute contre l'instance PostgreSQL Docker chargée avec le schéma `connector360` traduit en Postgres et son jeu de données figé, et affiche le SQL ainsi que le résultat.
- Une commande locale exécute le harnais d'évaluation sur un jeu de questions de référence (avec résultats attendus) contre cette même instance PostgreSQL et produit un rapport chiffré horodaté indiquant le taux de réussite global, la répartition des erreurs par catégorie et le détail des cas en échec.

## Constraints

- **Time:** Projet personnel d'apprentissage sans échéance fixe, mené par sessions.
- **Money:** 0 € de dépense supplémentaire (free tier ou crédits inclus dans l'abonnement Google AI Pro via Google AI Studio, ou modèle local via Ollama sur Apple M1 / 8 Go RAM).
- **Stack:** Python + PostgreSQL via Docker (schéma issu des migrations Laravel MySQL 8 de `connector360-api`, traduit en PostgreSQL dans ce dépôt).
- **Refuse:** Utiliser SQLite en substitut de PostgreSQL ; utiliser un framework agentique opaque qui masque les concepts ; évaluer uniquement de façon subjective (ex. LLM-as-a-judge seul) sans exécution réelle contre PostgreSQL.
