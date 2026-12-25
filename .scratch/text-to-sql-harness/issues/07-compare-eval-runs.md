# 07: Comparaison de deux runs d'évaluation (`compare`)

**What becomes true:** On peut lancer `compare` en passant deux rapports JSON de runs d'évaluation (par exemple `baseline` vs `agent`, `--no-glossary` vs `--with-glossary`, ou deux modèles) et voir instantanément les écarts d'**Exact Match**, l'évolution par catégorie d'erreur, la latence et les tokens consommés, ainsi que la liste précise des régressions (juste vers faux) et des gains (faux vers juste).

**Blocked by:** 03

**Status:** open

**Type:** build

## Acceptance criteria

- [ ] `compare_runs(run_a, run_b)` identifie exactement les questions en régression (`exact_match` dans A et non dans B), les gains (non `exact_match` dans A et `exact_match` dans B), les changements de catégorie d'erreur, ainsi que les deltas de taux d'**Exact Match**, de latence totale/moyenne et de tokens - checked by: tests automatisés sur le seam `compare_runs` à partir de rapports JSON contrôlés.
- [ ] Si les deux runs ne portent pas sur exactement le même ensemble d'identifiants de questions ou le même profil de seed, `compare` signale explicitement l'écart dans sa sortie plutôt que de comparer silencieusement des pommes et des oranges - checked by: test dédié sur le seam `compare_runs`.
- [ ] La sous-commande CLI `compare` affiche un rapport lisible en console et retourne un code de sortie explicite - checked by: test smoke sur le seam CLI `compare`.
- [ ] Typecheck et suite complète sont au vert - checked by: exécution de `./checks.sh` avec code de sortie 0.

## Evidence

(À remplir en stage 5.)

## Review

(À remplir en stage 6.)

## Notes

Permet de valider concrètement l'hypothèse pédagogique du projet (impact du glossaire, de la boucle agentique et du choix de modèle).
