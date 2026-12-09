#!/usr/bin/env bash
set -euo pipefail

if [ ! -d "tests/$1" ]; then
  echo "No $1 tests under tests/$1." >&2
  exit 1
fi

COVERAGE_FILE=".coverage.$1" uv run --frozen \
  python -m pytest -p no:anyio --cov --cov-context=test --cov-report= \
  --run-ceiling-seconds="$2" "tests/$1"

uv run --frozen python scripts/check_test_redundancy.py ".coverage.$1"
