# 04: Grand jeu de données déterministe (`seed --profile large`, 350k-500k lignes via COPY)

**What becomes true:** On peut lancer `seed --profile large` pour peupler de manière 100 % reproductible les 18 tables métier avec environ 350 000 à 500 000 lignes au total en quelques secondes via `COPY FROM STDIN`, permettant d'exécuter `ask` et `eval` sur des volumes réalistes où les mauvais `JOIN`, oublis de `LIMIT` et délais de 5 secondes se manifestent réellement.

**Blocked by:** 02

**Status:** open

**Type:** build

## Acceptance criteria

- [ ] `seed --profile large` charge entre 350 000 et 500 000 lignes au total réparties sur les 18 tables métier via `psycopg` `COPY FROM STDIN`, réinitialise les séquences et conserve toutes les contraintes d'intégrité ainsi que les pièges métier (multi-devises, `JSONB` avec cas sans `'fr'`, statuts variés, désynchronisation contrôlée de `projects.current_amount`, abonnements expirés/lifetime) - checked by: exécution de `seed --profile large` et vérification des comptages par table et de la durée mesurée sur la machine locale.
- [ ] Deux exécutions consécutives de `seed --profile large` avec la même graine produisent exactement les mêmes comptages et empreintes agrégées - checked by: test de reproductibilité sur PostgreSQL Docker.
- [ ] Le profil `small` reste intact et rapide pour la boucle de tests courants (`./checks.sh`) - checked by: exécution de `./checks.sh` avec code de sortie 0.

## Evidence

(À remplir en stage 5.)

## Review

(À remplir en stage 6.)

## Notes

Mesurer et consigner le temps exact de chargement du profil `large` sur Apple M1 8 Go RAM afin de lever l'élément non vérifié de la note de recherche PostgreSQL/Psycopg.
