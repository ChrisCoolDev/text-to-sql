# text-to-sql (crowd-investing)

Agent Text-to-SQL en Python pur et harnais d'évaluation par exécution réelle sur **PostgreSQL 16** (Docker), construits autour du domaine métier crowd-investing issu de `connector360`.

L'objectif est double :
1. Interroger une base relationnelle métier réaliste en langage naturel avec une sécurité lecture seule garantie par le moteur PostgreSQL lui-même.
2. Mesurer objectivement la qualité des requêtes générées par exécution réelle contre des **Oracles** SQL (et comparer `baseline` vs `agent`, avec/sans glossaire métier, et Gemini vs Ollama).

## Principes d'architecture

- **Exécution réelle sur PostgreSQL** ([ADR 0001](docs/adr/0001-execution-based-eval-on-postgres.md)) : jamais de SQLite ni de comparaison textuelle du SQL.
- **Sécurité portée par PostgreSQL** ([ADR 0002](docs/adr/0002-postgres-role-enforced-safety.md)) : rôle dédié `c360_readonly` avec `default_transaction_read_only = on`, `statement_timeout = 5000ms`, révocation de `TEMP`/`CREATE`, `GRANT SELECT` colonne par colonne (exclusion des colonnes secrètes `users.password`, `users.remember_token`, etc.) et exécution mono-instruction via le protocole étendu PostgreSQL.
- **Python pur sans framework agentique** ([ADR 0003](docs/adr/0003-pure-python-two-mode-agent.md)) : prompts, appels LLM, exécution SQL et traces entièrement transparents.
- **Budget 0 €** : API Google Gemini via Google AI Studio par défaut (`gemini-3.5-flash-lite`), avec support Ollama local prévu.

## Prérequis

- [Docker](https://docs.docker.com/get-docker/) (pour PostgreSQL 16)
- [uv](https://docs.astral.sh/uv/) (gère Python 3.12 et les dépendances automatiquement)
- Une clé API Google Gemini gratuite depuis [Google AI Studio](https://aistudio.google.com/apikey) (optionnelle pour les tests automatisés)

## Démarrage rapide

```bash
# 1. Démarrer PostgreSQL 16 (port 5433 par défaut)
docker compose up -d --wait

# 2. Installer l'environnement Python 3.12 et les dépendances
uv sync --python 3.12

# 3. Créer la configuration locale et renseigner GEMINI_API_KEY
cp .env.example .env
# Éditer .env pour ajouter GEMINI_API_KEY=...

# 4. Initialiser le schéma, le rôle lecture seule et charger le jeu de données déterministe
uv run --frozen text-to-sql seed --profile small

# 5. Poser une question métier en mode baseline
uv run --frozen text-to-sql ask "Combien y a-t-il de membres inscrits ?" --mode baseline
```

Option `--model` disponible pour surcharger `GEMINI_MODEL` ponctuellement :

```bash
uv run --frozen text-to-sql ask "Combien y a-t-il de projets ouverts par devise ?" --mode baseline --model gemini-3.5-flash-lite
```

## Vérification et tests

Une seule commande exécute le linter (`ruff`), le typage strict (`mypy --strict`) et toute la suite de tests d'intégration contre PostgreSQL Docker (`pytest`) :

```bash
./checks.sh
```

Les tests automatisés n'effectuent aucun appel réseau vers Gemini (client LLM scripté sur les seams `ask` et CLI, tests de contrat sur types réels `google-genai` pour l'adaptateur Gemini) et vérifient la sécurité lecture seule directement sur PostgreSQL.

## Structure du dépôt

```text
.
├── docker-compose.yml            # PostgreSQL 16 Alpine local (port 5433)
├── pyproject.toml                # Python 3.12, dépendances uv, mypy strict, ruff, pytest
├── checks.sh                     # ruff + mypy + pytest (porte G5)
├── .env.example                  # Variables PostgreSQL et Gemini
├── PROJECT.md                    # Problème, invariants, non-objectifs, contraintes
├── GLOSSARY.md                   # Vocabulaire métier et taxonomie d'erreurs
├── docs/
│   ├── adr/                      # Décisions d'architecture (0001–0003)
│   └── research/                 # Notes de recherche sourcées (PostgreSQL, Gemini/Ollama)
├── src/text_to_sql/
│   ├── config.py                 # Configuration environnement (.env) et valeurs par défaut
│   ├── schema.py                 # DDL PostgreSQL et permissions colonne par colonne
│   ├── seed.py                   # Générateur déterministe (profil small, empreintes SHA-256)
│   ├── db.py                     # Seam 1 : DatabaseExecutor lecture seule + introspection
│   ├── llm.py                    # Contrat LLMClient + adaptateur GeminiClient (backoff 429)
│   ├── ask.py                    # Seam 2 : orchestrateur ask (mode baseline)
│   └── cli.py                    # Seam 4 : point d'entrée CLI (seed, ask)
└── tests/                        # Tests aux seams (PostgreSQL Docker + contrat Gemini)
```

## Avancement (roadmap)

Spécification complète : `.scratch/text-to-sql-harness/spec.md`.

- [x] **Ticket 01** : Tracer bullet — noyau 5 tables (`statuses`, `users`, `profiles`, `projects`, `investments`), rôle lecture seule, seed `small` déterministe, `ask --mode baseline`, adaptateur Gemini et CLI.
- [ ] **Ticket 02** : Schéma métier complet (18 tables) et isolation complète des secrets (`two_factor_auths`, `payout_requests.payment_details`).
- [ ] **Ticket 03** : Harnais d'évaluation (`eval`) et taxonomie d'erreurs en 6 issues.
- [ ] **Ticket 04** : Seed déterministe `large` (~350k–500k lignes via `COPY FROM STDIN`).
- [ ] **Ticket 05** : Benchmark complet (25–30 questions + Oracles + questions impossibles).
- [ ] **Ticket 06** : Mode `agent` Python pur (boucle 6 tours, 4 outils, auto-correction) et bascule `--with-glossary` / `--no-glossary`.
- [ ] **Ticket 07** : Comparateur de runs (`compare` : gains, régressions, métriques).
- [ ] **Ticket 08** : Adaptateur local Ollama (`/api/chat`).
