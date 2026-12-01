.PHONY: up down test lint demo migrate shell logs
up:        ## start everything in Docker
	docker compose up --build -d
down:
	docker compose down
logs:
	docker compose logs -f backend web
migrate:
	docker compose exec backend python manage.py migrate
demo:      ## load demo restaurants/users (never in production)
	docker compose exec backend python manage.py seed_demo
shell:
	docker compose exec backend python manage.py shell
lint:
	cd backend && ruff check . && cd ../frontend && npm run lint && npm run typecheck
test:
	bash scripts/test.sh
