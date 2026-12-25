#!/usr/bin/env bash
# One command that proves this project is green. Gate G5 runs it before every commit.
set -euo pipefail

uv run --frozen ruff check src tests
uv run --frozen mypy
uv run --frozen pytest
