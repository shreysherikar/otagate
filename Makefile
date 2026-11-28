.PHONY: install test lint golden demo

PYTHON ?= .venv/Scripts/python
PIP ?= .venv/Scripts/pip
PYTEST ?= .venv/Scripts/pytest
RUFF ?= .venv/Scripts/ruff

install:
	$(PIP) install -r requirements.lock

test:
	$(PYTEST) tests

lint:
	$(RUFF) check .

golden:
	$(PYTHON) scripts/freeze_golden.py

demo:
	$(PYTHON) research/demo.py --release 11
