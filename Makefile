# ORTHRUS developer targets (ADR-0004). Every target runs through uv.
UV ?= uv
PYTEST = $(UV) run pytest -q -p no:cacheprovider
PHASE ?= 1
# ADR-0009: parallel isolated workers for mutation and evidence runs (default: CPU cores).
JOBS ?=
JOBS_FLAG = $(if $(JOBS),--jobs $(JOBS),)

.PHONY: setup lint format typecheck test cov mutation evidence evidence-changed evidence-full metrics bench-null bench-dev bench-holdout bench-author-holdout bench-runtime-dev bench-runtime-holdout fetch-corpora label-stats image image-check image-multiarch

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
	$(UV) run python scripts/mutation.py $(JOBS_FLAG)

evidence:
	$(UV) run python scripts/test_evidence.py --phase $(PHASE) $(JOBS_FLAG)

# ADR-0009 O5: only breaks touched by changes relative to BASE (default HEAD); for iterating,
# never for STOP. BASE=<ref> covers changes already committed (a fix before its delta line).
BASE ?= HEAD
evidence-changed:
	$(UV) run python scripts/test_evidence.py --phase $(PHASE) --changed --base $(BASE) $(JOBS_FLAG)

# ADR-0009 A1: release cross-check, every break against the whole suite (once per release).
evidence-full:
	$(UV) run python scripts/test_evidence.py --phase $(PHASE) --whole-suite $(JOBS_FLAG)

metrics:
	$(UV) run python scripts/metrics.py

# P2-A6 / ADR-0007 O12: null detector on the dev set only (never a holdout).
bench-null:
	$(UV) run python -m bench.scorer.run_null

bench-dev:
	$(UV) run python -m bench.scorer.run_dev --set dev
	$(UV) run python -m bench.scorer.run_dev --set dev2

# ADR-0012 O9: sealed holdout scoring, once per phase id; appends one totals line to the ledger.
bench-holdout:
	$(UV) run python -m bench.scorer.run_holdout

bench-author-holdout:
	$(UV) run python -m bench.scorer.run_author_holdout

# ADR-0033 O8: runtime dev set with details; runtime holdout once (phase-10), totals only.
bench-runtime-dev:
	$(UV) run python -m bench.scorer.run_runtime --set dev

bench-runtime-holdout:
	$(UV) run python -m bench.scorer.run_runtime --set holdout

# ADR-0012 O8, ADR-0013: verified, extracted OSS holdout, clean and dev-2 corpora in $ORTHRUS_CACHE (not vendored).
fetch-corpora:
	$(UV) run python scripts/fetch_corpus.py

label-stats:
	$(UV) run python -m bench.label_stats --anchors

# ADR-0036: build the image locally, check it (read-only, no network, non-root, byte-identical to
# a host scan), and verify the multi-arch build without pushing or loading anything.
IMAGE ?= orthrus:dev

image:
	docker build -t $(IMAGE) .

image-check: image
	$(UV) run python scripts/check_image.py $(IMAGE)

image-multiarch:
	docker buildx build --platform linux/amd64,linux/arm64 .
