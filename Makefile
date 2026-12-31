# gui_do developer tasks. Run `make help` for the target list.
# Tests run headless (SDL dummy drivers) so they work without a display.
PY ?= python3
SDL ?= SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy PYGAME_HIDE_SUPPORT_PROMPT=1

CONTRACT_TESTS = tests.test_boundary_contracts tests.test_public_api_exports \
	tests.test_mandel_event_schema_exports tests.test_public_api_docs_contracts \
	tests.test_architecture_boundary_docs_contracts tests.test_contract_command_parity \
	tests.test_package_contracts_public_api tests.test_package_contracts_docs \
	tests.test_contract_docs_helpers tests.test_core_only_bootstrap_contracts \
	tests.test_contract_catalog_consistency

.PHONY: help install deps test test-contracts lint typecheck typecheck-gate coverage demo clean

help:
	@echo "install         editable install (--no-deps, per repo convention)"
	@echo "deps            install runtime + test dependencies (pygame-ce, numpy, coverage)"
	@echo "test            run the full unittest suite (headless)"
	@echo "test-contracts  run the CI contract subset (fast)"
	@echo "lint            run ruff over the codebase"
	@echo "typecheck       run mypy over the package (requires mypy installed)"
	@echo "typecheck-gate  run the mypy regression gates (gui_do + demo vs committed baselines)"
	@echo "coverage        run the suite under coverage and print the report"
	@echo "demo            run the demo application"
	@echo "clean           remove __pycache__ dirs and coverage artifacts"

install:
	$(PY) -m pip install -e . --no-deps

deps:
	$(PY) -m pip install pygame-ce numpy coverage

test:
	$(SDL) $(PY) -m unittest discover -s tests

test-contracts:
	$(SDL) $(PY) -m unittest $(CONTRACT_TESTS)

lint:
	ruff check .

typecheck:
	mypy

typecheck-gate:
	$(PY) tools/typecheck_gate.py

coverage:
	$(SDL) $(PY) -m coverage run --rcfile=.coveragerc -m unittest discover -s tests
	$(PY) -m coverage report -m

demo:
	$(PY) Bootstrap.py

clean:
	find . -name __pycache__ -type d -exec rm -rf {} +
	rm -f coverage.xml .coverage