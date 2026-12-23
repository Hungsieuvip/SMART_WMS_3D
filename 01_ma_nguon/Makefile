.PHONY: migrate seed init-db reset-db test-db lint-backend docker-build docker-init docker-migrate docker-up docker-down docker-logs backup-db

migrate:
	cd backend && .venv/bin/alembic upgrade head

seed:
	cd backend && .venv/bin/python -m scripts.seed_data

init-db:
	cd backend && .venv/bin/python -m scripts.init_db

reset-db:
	cd backend && .venv/bin/python -m scripts.reset_db

test-db:
	cd backend && .venv/bin/pytest -v

lint-backend:
	cd backend && .venv/bin/ruff check app scripts tests

docker-build:
	docker compose build

docker-init:
	docker compose up -d postgres
	docker compose --profile init run --rm db-init

docker-migrate:
	docker compose up -d postgres
	docker compose --profile ops run --rm db-migrate

docker-up:
	docker compose up -d --build

docker-down:
	docker compose down

docker-logs:
	docker compose logs -f --tail=100

backup-db:
	./scripts/backup_db.sh
