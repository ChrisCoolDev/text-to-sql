# text-to-sql (crowd-investing)

A pure-Python Text-to-SQL agent and execution-based evaluation harness running against **PostgreSQL 16** (Docker), built around the `connector360` crowd-investing domain (18 business tables).

The project has two goals:
1. Answer ad-hoc business questions over a realistic relational schema in natural language with strict read-only safety enforced by PostgreSQL itself.
2. Objectively measure SQL generation accuracy by executing both generated queries and reference SQL **Oracles** on PostgreSQL — comparing `baseline` vs `agent`, `--no-glossary` vs `--with-glossary`, and Google Gemini vs local Ollama.

## Architecture Principles

- **Execution-based evaluation on real PostgreSQL** ([ADR 0001](docs/adr/0001-execution-based-eval-on-postgres.md)): no SQLite substitute and no string-based SQL comparison; results are compared with multiset/ordered equivalence, `0.01` numeric tolerance, and alias independence.
- **Database-enforced read-only safety** ([ADR 0002](docs/adr/0002-postgres-role-enforced-safety.md)): dedicated `c360_readonly` role with `default_transaction_read_only = on`, `statement_timeout = 5000ms`, revoked `TEMP`/`CREATE` privileges, full exclusion of `two_factor_auths`, column-level `GRANT SELECT` excluding secret columns (`users.password`, `users.remember_token`, `payout_requests.payment_details`), and single-statement execution via PostgreSQL's extended query protocol.
- **Pure Python without agentic frameworks** ([ADR 0003](docs/adr/0003-pure-python-two-mode-agent.md)): prompts, LLM calls, 6-turn tool loop (`list_tables`, `describe_table`, `sample_rows`, `execute_sql`), SQL execution, and traces remain completely transparent.
- **Zero extra cost**: Google Gemini API via Google AI Studio by default (`gemini-3.5-flash-lite` with exponential backoff on `429`), plus an offline local Ollama adapter (`POST /api/chat` with structured tool calling).

## Prerequisites

- [Docker](https://docs.docker.com/get-docker/) (for PostgreSQL 16)
- [uv](https://docs.astral.sh/uv/) (automatically manages Python 3.12 and dependencies)
- Either a free Google Gemini API key from [Google AI Studio](https://aistudio.google.com/apikey) **or** a local [Ollama](https://ollama.com/) server with a small tool-capable model (e.g., `qwen2.5:3b` for 8 GB RAM) — optional for running the automated test suite

## Quickstart

```bash
# 1. Start PostgreSQL 16 (port 5433 by default)
docker compose up -d --wait

# 2. Install Python 3.12 and project dependencies
uv sync --python 3.12

# 3. Create local environment config (.env) and set GEMINI_API_KEY (or OLLAMA_* vars)
cp .env.example .env

# 4. Initialize the 18-table schema, read-only role, and deterministic seed data
#    Profiles: small (~500 rows, instant) or large (~442k rows via COPY FROM STDIN)
uv run --frozen text-to-sql seed --profile small
uv run --frozen text-to-sql seed --profile large
```

### Ask a Business Question (`ask`)

```bash
# Baseline one-shot mode (Gemini default, without glossary)
uv run --frozen text-to-sql ask "Combien y a-t-il de membres inscrits ?" --mode baseline

# Pure-Python 6-turn agent mode with business glossary injection
uv run --frozen text-to-sql ask "Quel est le montant total investi par devise ?" --mode agent --with-glossary

# Run offline against a local Ollama model (no GEMINI_API_KEY required)
uv run --frozen text-to-sql ask "Combien y a-t-il de projets ouverts par devise ?" --provider ollama --model qwen2.5:3b --mode agent --with-glossary
```

### Run the Evaluation Harness (`eval`) and Compare Runs (`compare`)

```bash
# Evaluate baseline (no glossary) on the 28-question benchmark and save JSON report to runs/
uv run --frozen text-to-sql eval --mode baseline --no-glossary --seed-profile large

# Evaluate agent + glossary on the same benchmark
uv run --frozen text-to-sql eval --mode agent --with-glossary --seed-profile large

# Evaluate against local Ollama
uv run --frozen text-to-sql eval --provider ollama --model qwen2.5:3b --mode agent --with-glossary --seed-profile small

# Compare two saved runs (gains, regressions, error taxonomy deltas, latency, tokens)
uv run --frozen text-to-sql compare runs/<run_a>.json runs/<run_b>.json
```

## Verification and Tests

A single command runs the linter (`ruff`), strict type checking (`mypy --strict`), and the full PostgreSQL Docker integration test suite (`pytest`):

```bash
./checks.sh
```

The automated test suite makes no live network calls to Gemini or Ollama (using a scripted LLM client at the `ask` and CLI seams, plus contract tests against real `google-genai` SDK types and recorded Ollama `/api/chat` HTTP payloads) and verifies read-only safety, deterministic seeding (`small` and `large`), all 28 benchmark oracles, agent tool execution, evaluation classification, and run comparison directly against PostgreSQL.

## Repository Structure

```text
.
├── docker-compose.yml            # Local PostgreSQL 16 Alpine container (port 5433)
├── pyproject.toml                # Python 3.12, uv dependencies, strict mypy, ruff, pytest
├── checks.sh                     # ruff + mypy + pytest (Gate G5)
├── .env.example                  # PostgreSQL, Gemini, and Ollama environment variables
├── PROJECT.md                    # Problem statement, invariants, non-goals, constraints
├── GLOSSARY.md                   # Shared domain vocabulary and error taxonomy
├── docs/
│   ├── adr/                      # Architecture Decision Records (0001–0003)
│   └── research/                 # Primary-source research notes (PostgreSQL, Gemini/Ollama)
├── src/text_to_sql/
│   ├── config.py                 # Environment (.env) configuration and defaults
│   ├── schema.py                 # Full 18-table PostgreSQL DDL and column-level read-only grants
│   ├── seed.py                   # Deterministic seeder (small + large COPY FROM STDIN, SHA-256)
│   ├── db.py                     # Seam 1: read-only DatabaseExecutor, introspection, sampling
│   ├── glossary.py               # Business glossary loader reading GLOSSARY.md
│   ├── llm.py                    # LLMClient protocol, GeminiClient, OllamaClient, factory
│   ├── ask.py                    # Seam 2: baseline one-shot and 6-turn pure-Python agent
│   ├── comparator.py             # Result-set equivalence (multiset/ordered, 0.01 tolerance)
│   ├── evaluation.py             # Seam 3: benchmark loader, error taxonomy, JSON eval reports
│   ├── compare.py                # Seam 3: run comparator (gains, regressions, deltas, warnings)
│   ├── cli.py                    # Seam 4: CLI entrypoint (seed, ask, eval, compare)
│   └── benchmarks/full.json      # 28-question benchmark (25 verified Oracles + 3 impossible)
└── tests/                        # Seam-level integration and adapter contract tests
```

## Roadmap

Full specification: `.scratch/text-to-sql-harness/spec.md`.

- [x] **Ticket 01**: Tracer bullet — 5 core tables (`statuses`, `users`, `profiles`, `projects`, `investments`), read-only role, deterministic `small` seed, `ask --mode baseline`, Gemini adapter, and CLI.
- [x] **Ticket 02**: Full 18-table business schema and complete secret isolation (`two_factor_auths`, `payout_requests.payment_details`).
- [x] **Ticket 03**: Evaluation harness (`eval`) and error taxonomy with timestamped JSON reports.
- [x] **Ticket 04**: Deterministic `large` seed (~442k rows streamed via `COPY FROM STDIN`).
- [x] **Ticket 05**: Full benchmark suite (28 questions, 25 verified SQL Oracles, and 3 impossible questions validated under 5s on `large`).
- [x] **Ticket 06**: Pure-Python `agent` mode (6-turn tool loop, 4 tools, self-correction) and `--with-glossary` / `--no-glossary` toggle.
- [x] **Ticket 07**: Evaluation run comparator (`compare`: gains, regressions, metrics delta, mismatch warnings).
- [x] **Ticket 08**: Local Ollama provider adapter (`POST /api/chat` with tool calling and `--provider ollama`).
