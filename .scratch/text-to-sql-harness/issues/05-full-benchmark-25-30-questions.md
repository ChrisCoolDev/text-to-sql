# 05: Benchmark complet (25-30 questions métier et 3 questions impossibles, validé sur large)

**What becomes true:** Le harnais `eval` dispose d'un benchmark complet de 25 à 30 questions couvrant l'ensemble des 18 tables métier et des pièges du glossaire (dont 3 **Questions impossibles** portant sur des données absentes ou secrètes), avec tous les **Oracles** validés et exécutables sous 5 secondes sur le jeu de données `large`.

**Blocked by:** 03, 04

**Status:** open

**Type:** build

## Acceptance criteria

- [ ] Le jeu de benchmark contient entre 25 et 30 questions annotées par niveau de difficulté et type de piège, couvrant : requêtes simples, jointures multi-tables, **Investissement comptabilisé** vs colonne dénormalisée, **Règle multi-devise**, **Libellé multilingue** (dont repli `en`), **Palier d'adhésion** et **Abonnements**, **Portefeuille** (fiat vs **Tokens**), **Transactions fiat** vs **Demandes de retrait**, **Vérification KYC**, **Événements**, et exactement 3 **Questions impossibles** - checked by: test de validation de structure du dataset.
- [ ] Chaque **Oracle** SQL du benchmark s'exécute sans erreur sous le rôle lecture seule en moins de 5 secondes sur le profil `small` et sur le profil `large`, et renvoie un résultat non vide cohérent avec les règles du glossaire - checked by: test d'exécution de tous les oracles contre PostgreSQL Docker (`small` et smoke `large`).
- [ ] Un run `eval` complet produit un rapport JSON horodaté lisible avec la ventilation par catégorie d'erreur et par étiquette de piège - checked by: exécution de `eval` et contrôle du rapport produit.
- [ ] Typecheck et suite complète sont au vert - checked by: exécution de `./checks.sh` avec code de sortie 0.

## Evidence

(À remplir en stage 5.)

## Review

(À remplir en stage 6.)

## Notes

Si l'écriture d'un oracle révèle une ambiguïté métier non tranchée, la consigner d'abord dans `GLOSSARY.md` avant de figer l'oracle.
