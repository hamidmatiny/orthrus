# ORTHRUS developer targets (ADR-0004). Every target runs through uv.
UV ?= uv
PYTEST = $(UV) run pytest -q -p no:cacheprovider
PHASE ?= 1

.PHONY: setup lint format typecheck test cov mutation evidence metrics bench-null

setup:
	$(UV) sync --locked

lint:
	$(UV) run ruff check src tests scripts bench
	$(UV) run ruff format --check src tests scripts bench

format:
	$(UV) run ruff format src tests scripts bench
	$(UV) run ruff check --fix src tests scripts bench

typecheck:
	$(UV) run mypy

test:
	$(PYTEST)

cov:
	$(PYTEST) --cov --cov-report=term

mutation:
	$(UV) run python scripts/mutation.py

evidence:
	$(UV) run python scripts/test_evidence.py --phase $(PHASE)

metrics:
	$(UV) run python scripts/metrics.py

# P2-A6 / ADR-0007 O12: null detector on the dev set only (never a holdout).
bench-null:
	$(UV) run python -m bench.scorer.run_null
