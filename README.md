# text-to-sql (crowd-investing)

A pure-Python Text-to-SQL agent and execution-based evaluation harness running against **PostgreSQL 16** (Docker), built around the `connector360` crowd-investing domain.

The project has two goals:
1. Answer ad-hoc business questions over a realistic relational schema in natural language with strict read-only safety enforced by PostgreSQL itself.
2. Objectively measure SQL generation accuracy by executing both generated queries and reference SQL **Oracles** on PostgreSQL (comparing `baseline` vs `agent`, with/without business glossary, and Gemini vs Ollama).

## Architecture Principles

- **Execution-based evaluation on real PostgreSQL** ([ADR 0001](docs/adr/0001-execution-based-eval-on-postgres.md)): no SQLite substitute and no string-based SQL comparison.
- **Database-enforced read-only safety** ([ADR 0002](docs/adr/0002-postgres-role-enforced-safety.md)): dedicated `c360_readonly` role with `default_transaction_read_only = on`, `statement_timeout = 5000ms`, revoked `TEMP`/`CREATE` privileges, column-level `GRANT SELECT` excluding secret columns (`users.password`, `users.remember_token`, etc.), and single-statement execution via PostgreSQL's extended query protocol.
- **Pure Python without agentic frameworks** ([ADR 0003](docs/adr/0003-pure-python-two-mode-agent.md)): prompts, LLM calls, SQL execution, and traces remain completely transparent.
- **Zero extra cost**: Google Gemini API via Google AI Studio by default (`gemini-3.5-flash-lite`), with local Ollama support planned.

## Prerequisites

- [Docker](https://docs.docker.com/get-docker/) (for PostgreSQL 16)
- [uv](https://docs.astral.sh/uv/) (automatically manages Python 3.12 and dependencies)
- A free Google Gemini API key from [Google AI Studio](https://aistudio.google.com/apikey) (optional for running the automated test suite)

## Quickstart

```bash
# 1. Start PostgreSQL 16 (port 5433 by default)
docker compose up -d --wait

# 2. Install Python 3.12 and project dependencies
uv sync --python 3.12

# 3. Create local environment config and set GEMINI_API_KEY
cp .env.example .env
# Edit .env and add GEMINI_API_KEY=...

# 4. Initialize schema, read-only role, and deterministic seed data
uv run --frozen text-to-sql seed --profile small

# 5. Ask a business question in baseline mode
uv run --frozen text-to-sql ask "Combien y a-t-il de membres inscrits ?" --mode baseline
```

Use `--model` to override `GEMINI_MODEL` for a single run:

```bash
uv run --frozen text-to-sql ask "Combien y a-t-il de projets ouverts par devise ?" --mode baseline --model gemini-3.5-flash-lite
```

## Verification and Tests

A single command runs the linter (`ruff`), strict type checking (`mypy --strict`), and the full PostgreSQL Docker integration test suite (`pytest`):

```bash
./checks.sh
```

The automated test suite makes no live network calls to Gemini (using a scripted LLM client at the `ask` and CLI seams, plus contract tests against real `google-genai` SDK types for the Gemini adapter) and verifies read-only safety directly against PostgreSQL.

## Repository Structure

```text
.
├── docker-compose.yml            # Local PostgreSQL 16 Alpine container (port 5433)
├── pyproject.toml                # Python 3.12, uv dependencies, strict mypy, ruff, pytest
├── checks.sh                     # ruff + mypy + pytest (Gate G5)
├── .env.example                  # PostgreSQL and Gemini environment variables
├── PROJECT.md                    # Problem statement, invariants, non-goals, constraints
├── GLOSSARY.md                   # Shared domain vocabulary and error taxonomy
├── docs/
│   ├── adr/                      # Architecture Decision Records (0001–0003)
│   └── research/                 # Primary-source research notes (PostgreSQL, Gemini/Ollama)
├── src/text_to_sql/
│   ├── config.py                 # Environment (.env) configuration and defaults
│   ├── schema.py                 # PostgreSQL DDL and column-level read-only permissions
│   ├── seed.py                   # Deterministic data seeder (small profile, SHA-256 fingerprints)
│   ├── db.py                     # Seam 1: read-only DatabaseExecutor and schema introspection
│   ├── llm.py                    # LLMClient protocol and GeminiClient adapter (429 backoff)
│   ├── ask.py                    # Seam 2: baseline ask orchestrator
│   └── cli.py                    # Seam 4: CLI entrypoint (seed, ask)
└── tests/                        # Seam-level integration tests (PostgreSQL Docker + Gemini contract)
```

## Roadmap

Full specification: `.scratch/text-to-sql-harness/spec.md`.

- [x] **Ticket 01**: Tracer bullet — 5 core tables (`statuses`, `users`, `profiles`, `projects`, `investments`), read-only role, deterministic `small` seed, `ask --mode baseline`, Gemini adapter, and CLI.
- [ ] **Ticket 02**: Full 18-table business schema and complete secret isolation (`two_factor_auths`, `payout_requests.payment_details`).
- [ ] **Ticket 03**: Evaluation harness (`eval`) and 6-outcome error taxonomy.
- [ ] **Ticket 04**: Deterministic `large` seed (~350k–500k rows streamed via `COPY FROM STDIN`).
- [ ] **Ticket 05**: Full benchmark suite (25–30 questions, verified SQL Oracles, and impossible questions).
- [ ] **Ticket 06**: Pure-Python `agent` mode (6-turn tool loop, 4 tools, self-correction) and `--with-glossary` / `--no-glossary` toggle.
- [ ] **Ticket 07**: Evaluation run comparator (`compare`: gains, regressions, metrics delta).
- [ ] **Ticket 08**: Local Ollama provider adapter (`/api/chat`).
