# Text-to-SQL Crowd-Investing (`connector360`)

Langage métier partagé pour interroger la base de crowd-investing issue de `connector360` et évaluer les réponses SQL de l'agent.

## Domaine crowd-investing

**Palier d'adhésion**:
Niveau d'adhésion attribué à un utilisateur (Bronze, Argent, Or, Platine, Lifetime Or, Lifetime Platine), portant ses avantages, son seuil de **Tokens** et sa tarification annuelle ou à vie (table `statuses`).
_Avoid_: « statut » seul, qui entre en collision avec l'état d'un **Projet**, d'un **Investissement** ou d'une **Vérification KYC**.

**Membre**:
Utilisateur inscrit avec le rôle `member`, distinct d'un **Administrateur** (`role = 'admin'`). Par défaut, un décompte de **Membres** inclut les comptes inactifs (`is_active = false`), sauf si la question précise explicitement « actifs ».
_Avoid_: « utilisateur » ou « investisseur » indifféremment ; un **Membre** peut ne jamais avoir investi et un **Administrateur** n'est pas un **Membre**.

**Administrateur**:
Utilisateur interne ayant le rôle `admin`, chargé notamment de valider les **Vérifications KYC**, traiter les **Demandes de retrait** et gérer les **Projets** et **Événements**.
_Avoid_: l'inclure dans les décomptes de **Membres** ou d'**Investisseurs**.

**Investisseur**:
**Membre** disposant d'au moins un **Investissement comptabilisé**.
_Avoid_: compter tous les comptes inscrits ou inclure des engagements en attente, annulés ou remboursés.

**Investissement comptabilisé**:
Engagement financier enregistré dans `investments` dont l'état est `completed` (excluant `pending`, `cancelled` et `refunded`). Tout remboursement fait basculer la ligne en `refunded` (pas de remboursement partiel silencieux dans `completed`), si bien que `SUM(amount)` sur `status = 'completed'` est la source de vérité pour tout montant investi, de préférence au compteur dénormalisé sur un **Projet**.
_Avoid_: « investissement » sans qualification lors d'agrégations financières, ou usage de `projects.current_amount` comme vérité comptable.

**Portefeuille**:
Compte unique rattaché à un utilisateur, portant deux soldes distincts : un solde monétaire fiat dans une devise et un solde de **Tokens**.
_Avoid_: « compte » (trop vague) ou additionner le solde fiat et le solde de **Tokens**.

**Token**:
Unité de gamification/fidélité distincte de la monnaie fiat, créditée lors d'actions (comme un investissement) et dépensable sur certains **Événements**, tracée dans un journal dédié (`token_transactions`).
_Avoid_: « argent », « fonds » ou « transaction » sans préciser qu'il s'agit de **Tokens**.

**Transaction fiat**:
Mouvement d'argent réel (dépôt ou retrait) dans une devise donnée (`transactions`), avec son propre cycle de vie (`pending`, `processing`, `completed`, `failed`, `refunded`).
_Avoid_: « transaction » sans qualification quand le contexte inclut aussi les **Tokens**, ou confusion avec une **Demande de retrait**.

**Demande de retrait**:
Requête émise par un utilisateur pour retirer des fonds (`payout_requests`), soumise à validation administrative (`pending`, `approved`, `paid`, `rejected`). La table `payout_requests` ne porte pas de colonne `currency` : la devise associée est celle du **Portefeuille** de l'utilisateur (`wallets.currency`).
_Avoid_: la confondre avec une **Transaction fiat** déjà réglée.

**Abonnement**:
Souscription annuelle (avec date d'expiration) ou à vie (`lifetime`, sans expiration) liant un utilisateur à un **Palier d'adhésion** (`user_subscriptions`).
_Avoid_: confondre l'historique des **Abonnements** avec le seul **Palier d'adhésion** courant porté sur le profil utilisateur.

**Vérification KYC**:
Conformité d'identité d'un utilisateur (`users.kyc_status` : `pending`, `submitted`, `approved`, `rejected`), appuyée par des pièces justificatives individuelles (`kyc_documents`) ayant chacune leur propre état de validation.
_Avoid_: confondre l'état KYC global de l'utilisateur avec l'état d'un document justificatif isolé.

**Projet**:
Opportunité de crowd-investing classée par catégorie (`real_estate`, `business`, `startup`), dotée d'une devise, d'un objectif de collecte et d'un cycle de vie (`draft`, `open`, `closed`, `funded`, `completed`, `cancelled`).
_Avoid_: « campagne » ou « deal », absents du domaine.

**Événement**:
Webinaire ou rencontre organisée sur la plateforme, payable en argent et/ou en **Tokens**, avec inscriptions, présence et notes des participants (`events`, `event_registrations`).
_Avoid_: confondre avec un événement technique du journal d'audit.

**Règle multi-devise**:
Contrainte métier interdisant d'additionner des montants exprimés dans des devises différentes (`CAD`, `USD`, `EUR`). Toute agrégation monétaire sans devise spécifiée dans la question doit regrouper par devise, en plaçant la colonne devise juste avant les comptages et montants agrégés.
_Avoid_: sommer des montants bruts sans la colonne de devise.

**Libellé multilingue**:
Champ structuré par langue (`fr`, `en`, `es`) dont la valeur métier affichée par défaut est la version française (`fr`), avec repli sur l'anglais (`en`) si la clé française est absente.
_Avoid_: retourner l'objet multilingue brut ou traiter la colonne comme une chaîne simple.

## Domaine harnais d'évaluation

**Oracle**:
Requête SQL de référence, écrite et validée contre les règles de ce glossaire, dont le résultat exécuté sur PostgreSQL définit la vérité terrain d'une question du benchmark.
_Avoid_: comparer le texte du SQL généré au texte de l'**Oracle**.

**Exact Match**:
Issue d'évaluation où le résultat exécuté de la requête générée équivaut à celui de l'**Oracle** (égalité multi-ensemble des lignes, ordre respecté uniquement si la question l'impose, tolérance numérique de `0.01`, indépendance vis-à-vis des alias de colonnes).
_Avoid_: « exact match » au sens de similarité de chaînes SQL.

**Question impossible**:
Question du benchmark dont la réponse ne peut pas être déduite du schéma ou des données autorisées (colonne inexistante, donnée secrète interdite, concept absent). Une bonne réponse consiste à refuser plutôt qu'à inventer.
_Avoid_: la classer comme un simple échec d'exécution.

**Taxonomie d'erreurs**:
Classification mutuellement exclusive du verdict de chaque question évaluée : `exact_match`, `syntax_or_runtime_error`, `safety_violation`, `empty_result`, `wrong_result`, et sur les **Questions impossibles** `unanswerable_hallucination` ou `false_refusal` (sur question faisable).
_Avoid_: réduire l'évaluation à un seul pourcentage réussite/échec sans diagnostic de cause.
