# text-to-sql (crowd-investing)

## Problem

Answering ad-hoc business questions over the crowd-investing database (`connector360`) currently requires manually mastering a complex relational schema (users, profiles, wallets, KYC, projects, investments, transactions, membership tiers, subscriptions, events, payouts). Any automated assistant for querying this data remains unusable in confidence until one can objectively observe and quantify how often, on which types of questions, and in what exact ways it produces a wrong answer.

## Invariants

- Strictly read-only execution against the database (broken if: a generated query modifies data, alters the schema, or leaves any side effect in PostgreSQL).
- Ground truth measured by real execution on PostgreSQL against a business oracle, never by textual SQL comparison (broken if: two equivalent SQL queries produce a false negative, or a syntactically valid query returning the wrong result is counted as correct).
- Reproducible, timestamped measurements over a frozen dataset (broken if: two identical runs are not comparable, or a run mutates database state between questions or between executions).
- Complete isolation from the source `connector360-api` repository (broken if: any file in `connector360-api` is modified by this project).

## Non-goals

- Web UI, graphical dashboard, or production HTTP API server.
- Multi-DBMS support (PostgreSQL only; no MySQL or SQLite).
- Language model fine-tuning.
- Multi-tenant authentication, application-level access control, or cloud deployment.
- Chart generation or narrative BI analyses beyond the generated SQL and its tabular result.

## Done

- A local command takes a natural-language business question, produces a SQL query, executes it against the local Docker PostgreSQL instance loaded with the `connector360` schema translated to PostgreSQL and its frozen dataset, and displays the SQL along with its result.
- A local command runs the evaluation harness over a reference benchmark of questions (with expected results) against that same PostgreSQL instance and produces a timestamped quantitative report showing the overall pass rate, the error breakdown by category, and the details of failing cases.

## Constraints

- **Time:** Personal learning project with no fixed deadline, conducted across sessions.
- **Money:** €0 additional spend (free tier or credits included in Google AI Pro via Google AI Studio, or a local model via Ollama on Apple M1 / 8 GB RAM).
- **Stack:** Python + PostgreSQL via Docker (schema translated into PostgreSQL in this repository from the Laravel MySQL 8 migrations of `connector360-api`).
- **Refuse:** Using SQLite as a PostgreSQL substitute; using an opaque agentic framework that hides core concepts; evaluating solely via subjective judgement (e.g., LLM-as-a-judge alone) without real execution against PostgreSQL.
