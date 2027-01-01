.PHONY: help migration demo dev dev-backend dev-worker dev-trader dev-frontend docker docker-logs docker-down install test lint fmt typecheck check clean

help:  ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-10s\033[0m %s\n", $$1, $$2}'

dev:  ## Backend (:8000), Celery worker, trader and dashboard (:3000); needs Redis on :6379
	$(MAKE) -j4 dev-backend dev-worker dev-trader dev-frontend

dev-backend:  ## Backend only, with hot reload
	cd backend && ../.venv/bin/python -m uvicorn app.main:app --reload

dev-worker:  ## Celery worker with its schedule (restart it after a code change)
	mkdir -p backend/data
	cd backend && ../.venv/bin/celery -A app.worker worker --beat -s data/celerybeat-schedule --loglevel INFO

dev-trader:  ## The trader: watches prices and deals, on paper unless you changed the mode (restart it after a code change)
	mkdir -p backend/data
	cd backend && ../.venv/bin/python -m app.trader

dev-frontend:  ## Dashboard only, with hot reload
	cd frontend && npm run dev

demo:  ## Fill positions, orders and performance with invented trades, until FYERS is connected
	cd backend && ../.venv/bin/python -m app.brokers.demo

migration:  ## Write a database revision from a changed model: make migration m="what changed"
	mkdir -p backend/data
	cd backend && ../.venv/bin/alembic revision --autogenerate -m "$(m)"

docker:  ## Build and start Redis, the backend and the worker in Docker (detached)
	docker compose -f docker-compose.yml -f docker-compose.dev.yml up -d --build

docker-logs:  ## Follow the containers' logs
	docker compose logs -f

docker-down:  ## Stop the containers (the data volume stays)
	docker compose down

install:  ## Install backend and frontend dependencies
	uv venv -p 3.13 .venv
	uv pip install -p .venv/bin/python -e "backend[dev]"
	cd frontend && npm install

test:  ## Backend and dashboard tests
	cd backend && ../.venv/bin/pytest
	cd frontend && npx vitest run

lint:  ## Lint backend and frontend
	.venv/bin/ruff check backend
	cd frontend && npx eslint src

typecheck:  ## Typecheck the dashboard
	cd frontend && npx tsc --noEmit

fmt:  ## Auto-fix backend lint
	.venv/bin/ruff check --fix backend

check: lint typecheck test  ## Everything CI should run

clean:  ## Remove caches
	find . -type d -name __pycache__ -not -path "./.venv/*" -exec rm -rf {} + 2>/dev/null || true
	rm -rf backend/.pytest_cache backend/.ruff_cache frontend/.next
