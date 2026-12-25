# 03: Harnais d'évaluation minimal (`eval` + taxonomie des 6 issues + rapport JSON)

**What becomes true:** On peut lancer la commande `eval` sur un premier jeu de 6 à 8 questions de référence couvrant le noyau métier (requête simple, jointure, piège multi-devise/`JSONB`/statut, question ordonnée et 1 **Question impossible**) ; le harnais exécute chaque question et son **Oracle** sur PostgreSQL, classe chaque cas dans l'une des 6 issues de la **Taxonomie d'erreurs**, affiche un résumé chiffré en console et écrit un rapport JSON horodaté.

**Blocked by:** 01

**Status:** open

**Type:** build

## Acceptance criteria

- [ ] `run_eval` classe de façon mutuellement exclusive chaque verdict dans la **Taxonomie d'erreurs** (`exact_match`, `syntax_or_runtime_error`, `safety_violation`, `empty_result`, `wrong_result`, et sur **Questions impossibles** / refus : `unanswerable_hallucination` ou `false_refusal`) - checked by: tests automatisés sur le seam `run_eval` couvrant chaque issue avec un runner scripté contre PostgreSQL Docker.
- [ ] Le comparateur d'**Exact Match** gère l'égalité multi-ensemble (et l'ordre strict lorsque la question est marquée `ordered`), la tolérance numérique de `0.01`, l'indépendance vis-à-vis des noms d'alias de colonnes et les types PostgreSQL (`Decimal`, `date`, `datetime`, `None`) - checked by: tests dédiés sur le seam `run_eval` contre des résultats PostgreSQL réels.
- [ ] Toutes les requêtes **Oracle** du jeu initial s'exécutent sans erreur sur PostgreSQL (`small`) et renvoient un résultat non vide cohérent - checked by: test d'intégration validant chaque oracle du jeu initial.
- [ ] La commande CLI `eval` affiche le tableau récapitulatif (taux d'**Exact Match**, ventilation par catégorie d'erreur, détail des échecs) et sauvegarde un rapport JSON horodaté contenant la configuration (mode, modèle, glossaire, profil de seed, révision git) et le détail par question - checked by: tests sur le seam CLI `eval` et inspection du JSON produit.
- [ ] Typecheck et suite complète sont au vert - checked by: exécution de `./checks.sh` avec code de sortie 0.

## Evidence

(À remplir en stage 5.)

## Review

(À remplir en stage 6.)

## Notes

Ne bloque pas sur le ticket 02 : le jeu initial de 6 à 8 questions cible les 5 tables cœur pour rendre le harnais utilisable au plus tôt.
