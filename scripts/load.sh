#!/usr/bin/env bash
# Production-like load test: gunicorn (multi-worker) + PostgreSQL. Needs a running PostgreSQL (see POSTGRES_* below).
# Usage: WORKERS=4 USERS=40 SECONDS=30 bash scripts/load.sh
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"; PY="${PYTHON:-$ROOT/backend/.venv/bin/python}"
export DJANGO_SETTINGS_MODULE=config.settings.loadtest SECRET_KEY=load-test-key-0123456789abcdef0123456789
export POSTGRES_HOST="${POSTGRES_HOST:-localhost}" POSTGRES_PORT="${POSTGRES_PORT:-5432}" POSTGRES_DB="${POSTGRES_DB:-fodee_load}" POSTGRES_USER="${POSTGRES_USER:-fodee}" POSTGRES_PASSWORD="${POSTGRES_PASSWORD:-fodee}"
USERS="${USERS:-30}"; WORKERS="${WORKERS:-4}"
cd "$ROOT/backend"
"$PY" manage.py migrate -v0 && "$PY" manage.py createcachetable && "$PY" manage.py seed_initial >/dev/null && "$PY" manage.py seed_demo >/dev/null
"$PY" manage.py shell -c "
from apps.system.models import User, Role
for i in range($USERS):
    u, c = User.objects.get_or_create(email=f'load{i}@demo.fodee', defaults={'full_name': f'Load {i}', 'role': Role.CUSTOMER})
    if c: u.set_password('Demo-Pass-123'); u.save()"
"$PY" -m gunicorn config.wsgi:application --bind 127.0.0.1:8001 --workers "$WORKERS" --threads "${THREADS:-2}" --timeout 60 >/tmp/fodee-load-gunicorn.log 2>&1 & G=$!
trap 'kill $G 2>/dev/null' EXIT
for i in $(seq 1 40); do curl -sf http://127.0.0.1:8001/api/v1/health/ >/dev/null && break; sleep 0.5; done
"$PY" "$ROOT/scripts/loadtest.py"
