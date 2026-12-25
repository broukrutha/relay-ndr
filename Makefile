# RELAY developer commands. Run from the repository root.
BACKEND := backend
VENV    := .venv
# Loads ../.env (relative to backend/) into the environment when present.
LOAD_ENV := set -a; [ -f ../.env ] && . ../.env; set +a;
PGHOST  ?= /tmp
PGUSER  ?= postgres

.PHONY: setup db migrate test lint faketms api worker up

setup: ## create the virtualenv and install the backend with dev tools
	cd $(BACKEND) && python3 -m venv $(VENV) && $(VENV)/bin/pip install -e '.[dev]'

db: ## create the relay and relay_test databases on a running local PostgreSQL 16
	@echo "Needs a running local PostgreSQL 16 (PGHOST=$(PGHOST), PGUSER=$(PGUSER))."
	-createdb -h $(PGHOST) -U $(PGUSER) relay
	-createdb -h $(PGHOST) -U $(PGUSER) relay_test

migrate: ## apply database migrations using DATABASE_URL from .env
	cd $(BACKEND) && $(LOAD_ENV) $(VENV)/bin/alembic upgrade head

test: ## run the test suite (uses RELAY_TEST_DATABASE_URL or the local relay_test database)
	cd $(BACKEND) && $(VENV)/bin/pytest

lint: ## static checks
	cd $(BACKEND) && $(VENV)/bin/ruff check .

faketms: ## run the local fake TMS with 20 synthetic NDRs
	cd $(BACKEND) && $(VENV)/bin/python -m relay.simulators.faketms.server --host 127.0.0.1 --port 8100 --seed 20

api: ## run the API on 127.0.0.1:8000
	cd $(BACKEND) && $(LOAD_ENV) $(VENV)/bin/uvicorn relay.api.app:create_demo --factory --host 127.0.0.1 --port 8000

worker: ## run the background worker
	cd $(BACKEND) && $(LOAD_ENV) $(VENV)/bin/python -m relay.worker

up: ## build and run the full stack in Docker
	docker compose up --build
