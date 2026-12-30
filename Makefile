.PHONY: setup bootstrap ingest transform spatial forecast export-pbi export-pages dashboard test lint typecheck all

PYTHON ?= python3

setup:
	$(PYTHON) -m pip install -e ".[dev]"

bootstrap:
	$(PYTHON) -m hk_silver_gap.cli bootstrap

ingest:
	$(PYTHON) -m hk_silver_gap.cli ingest --source all

transform:
	$(PYTHON) -m hk_silver_gap.cli transform

spatial:
	$(PYTHON) -m hk_silver_gap.cli spatial

forecast:
	$(PYTHON) -m hk_silver_gap.cli forecast

export-pbi:
	$(PYTHON) -m hk_silver_gap.cli export-pbi

export-pages:
	$(PYTHON) -m hk_silver_gap.cli export-pages

dashboard:
	streamlit run app/streamlit_app.py

test:
	pytest -v

lint:
	ruff check src tests app

typecheck:
	mypy src

all: bootstrap transform spatial forecast export-pbi export-pages
