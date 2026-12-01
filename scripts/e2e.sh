#!/usr/bin/env bash
# Starts the API (SQLite + demo data) and the Vite dev server, runs the browser tests, then cleans up.
# Needs: pip deps installed in backend/.venv (or PYTHON=...), `npm ci` in frontend, and `npm i playwright` (or global playwright).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PY="${PYTHON:-$ROOT/backend/.venv/bin/python}"
export TEST_DB="$(mktemp -u /tmp/fodee-e2e-XXXX.sqlite3)" DJANGO_SETTINGS_MODULE=config.settings.test
cd "$ROOT/backend" && "$PY" manage.py migrate -v0 && "$PY" manage.py seed_demo >/dev/null
"$PY" manage.py runserver 8000 --noreload >/tmp/fodee-e2e-api.log 2>&1 & API=$!
cd "$ROOT/frontend" && npx vite --port 5173 --host 127.0.0.1 >/tmp/fodee-e2e-web.log 2>&1 & WEB=$!
trap 'kill $API $WEB 2>/dev/null; rm -f "$TEST_DB"' EXIT
for i in $(seq 1 40); do curl -sf http://127.0.0.1:5173/api/v1/health/ >/dev/null && break; sleep 0.5; done
cd "$ROOT/e2e" && node --test e2e.test.cjs
