# Doodle Together — one obvious entry point.
# Usage: `make setup` once, then `make start`.

VENV := .venv
PY := $(VENV)/bin/python
PIP := $(VENV)/bin/pip
HOST ?= 127.0.0.1
PORT ?= 8000

.PHONY: help setup start migrate test clean

help:
	@echo "Doodle Together"
	@echo "  make setup    Create .venv and install dependencies"
	@echo "  make start    Run the app (http://$(HOST):$(PORT)/kanban-demo)"
	@echo "  make migrate  Apply database migrations"
	@echo "  make test     Run the test suite"
	@echo "  make clean    Remove .venv and local data"

setup:
	python3 -m venv $(VENV)
	$(PIP) install --upgrade pip
	$(PIP) install -r requirements.txt
	@echo "✅ setup complete — run 'make start'"

start:
	$(PY) -m app.run --host $(HOST) --port $(PORT)

migrate:
	$(PY) -m app.migrate

test:
	$(VENV)/bin/pytest -q

clean:
	rm -rf $(VENV) data __pycache__ app/__pycache__ tests/__pycache__ .pytest_cache
