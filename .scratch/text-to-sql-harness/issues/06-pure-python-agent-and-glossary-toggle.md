# 06: Mode agent Python pur (4 outils, auto-correction, max 6 tours) et bascule glossaire

**What becomes true:** On peut exécuter `ask` (et `eval` dès que le ticket 03 est fait) en mode `agent` Python pur avec 4 outils d'inspection et d'exécution (`list_tables`, `describe_table`, `sample_rows`, `execute_sql`), auto-correction sur erreur PostgreSQL dans la limite de 6 tours et trace structurée complète, et activer ou désactiver l'injection du glossaire métier (`--with-glossary` / `--no-glossary`) dans les deux modes `baseline` et `agent`.

**Blocked by:** 02

**Status:** open

**Type:** build

## Acceptance criteria

- [ ] Les 4 outils (`list_tables`, `describe_table`, `sample_rows` listant explicitement les colonnes autorisées sans jamais utiliser `SELECT *` sur les tables à colonnes restreintes, et `execute_sql` avec aperçu tronqué à 50 lignes pour le modèle) fonctionnent contre PostgreSQL Docker sous le rôle lecture seule - checked by: tests d'intégration sur le seam `ask` avec client LLM scripté.
- [ ] En mode `agent`, lorsque `execute_sql` renvoie une erreur PostgreSQL (syntaxe, colonne inexistante, type `JSONB`, violation `SELECT *`), l'agent reçoit l'erreur exacte, se corrige au tour suivant et retourne le résultat final avec la trace complète des tours, sans jamais dépasser 6 tours - checked by: tests déterministes sur le seam `ask` (scénario d'auto-correction + scénario de dépassement de budget 6 tours + scénario de refus sur **Question impossible**).
- [ ] L'option `--with-glossary` / `--no-glossary` fonctionne sur `baseline` et `agent`, et l'activation du glossaire injecte effectivement les règles métier dans le contexte envoyé au LLM et est enregistrée dans la configuration de trace/rapport - checked by: tests sur le seam `ask` et tests smoke CLI.
- [ ] Typecheck et suite complète sont au vert - checked by: exécution de `./checks.sh` avec code de sortie 0.

## Evidence

(À remplir en stage 5.)

## Review

(À remplir en stage 6.)

## Notes

Rester en Python pur sans aucun framework agentique (ADR 0003) afin que la boucle tool-use et sa trace restent totalement lisibles.
