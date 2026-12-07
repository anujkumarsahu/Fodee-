#!/usr/bin/env bash
# Local dev without Docker: SQLite-free, needs PostgreSQL + Redis running (see .env.example).
set -euo pipefail
cd "$(dirname "$0")/../backend"
pip install -r requirements/dev.txt
python manage.py migrate && python manage.py createcachetable && python manage.py seed_initial
(python manage.py runserver 8000 &) 
cd ../frontend && npm install && npm run dev
