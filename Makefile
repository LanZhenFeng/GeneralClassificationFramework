# GCF - General Classification Framework
# Development commands

PYTHON ?= python
PIP ?= pip

.PHONY: setup api web trainer celery db-migrate db-upgrade db-downgrade lint clean help

help: ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | sort | awk 'BEGIN {FS = ":.*?## "}; {printf "\033[36m%-18s\033[0m %s\n", $$1, $$2}'

setup: ## Install all dependencies (Python + Node)
	@echo "=== Setting up GCF development environment ==="
	$(PIP) install -r services/api/requirements.txt
	$(PIP) install -r services/trainer/requirements.txt
	cd apps/web && npm install

api: ## Start FastAPI backend (port 8001)
	cd services/api && $(PYTHON) -m uvicorn app.main:app --reload --host 0.0.0.0 --port 8001

web: ## Start Next.js frontend (port 3000)
	cd apps/web && npm run dev

trainer: ## Run trainer directly
	cd services/trainer && $(PYTHON) train.py

celery: ## Start Celery worker
	cd services/api && $(PYTHON) -m celery -A app.tasks worker --loglevel=info

db-migrate: ## Generate Alembic migration (msg="description")
	cd services/api && $(PYTHON) -m alembic revision --autogenerate -m "$(msg)"

db-upgrade: ## Apply all pending migrations
	cd services/api && $(PYTHON) -m alembic upgrade head

db-downgrade: ## Rollback one migration
	cd services/api && $(PYTHON) -m alembic downgrade -1

lint: ## Run linters
	cd services/api && $(PYTHON) -m flake8 app/ || true
	cd apps/web && npm run lint || true

clean: ## Remove caches and build artifacts
	find . -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null || true
	find . -type f -name "*.pyc" -delete 2>/dev/null || true
	rm -rf apps/web/.next
	rm -rf services/trainer/outputs
	rm -f dump.rdb
