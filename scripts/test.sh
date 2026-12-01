#!/usr/bin/env bash
# Full local quality gate. Use PYTHON=/path/to/python if your deps live in a venv.
set -euo pipefail
cd "$(dirname "$0")/.."
PY="${PYTHON:-python}"
[ -x backend/.venv/bin/python ] && PY="${PYTHON:-$PWD/backend/.venv/bin/python}"
(cd backend && "$PY" -m ruff check . && "$PY" -m pytest -q)
(cd frontend && npm run lint && npm run typecheck && npm test && npm run build)
