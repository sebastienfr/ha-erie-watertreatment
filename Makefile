# Development tooling for the Erie Water Treatment integration.

VENV        := .venv
PYTHON      := $(VENV)/bin/python
PIP         := $(VENV)/bin/pip
RUFF        := $(VENV)/bin/ruff
PYTEST      := $(VENV)/bin/pytest
COMPONENT   := custom_components/erie_watertreatment
HA_CONFIG   ?= ~/homeassistant/config

.DEFAULT_GOAL := help

.PHONY: help
help: ## Show this help
	@grep -hE '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) \
		| awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-12s\033[0m %s\n", $$1, $$2}'

$(VENV)/bin/activate: requirements-dev.txt
	python3 -m venv $(VENV)
	$(PIP) install --quiet --upgrade pip
	$(PIP) install --quiet -r requirements-dev.txt
	@touch $(VENV)/bin/activate

.PHONY: venv
venv: $(VENV)/bin/activate ## Create the development virtual environment

.PHONY: lint
lint: venv ## Check style and errors (ruff)
	$(RUFF) check $(COMPONENT) tools tests
	$(RUFF) format --check $(COMPONENT) tools tests

.PHONY: format
format: venv ## Reformat the code
	$(RUFF) check --fix $(COMPONENT) tools tests
	$(RUFF) format $(COMPONENT) tools tests

.PHONY: test
test: venv ## Run the unit tests (no network access)
	$(PYTEST) tests -q

.PHONY: selftest
selftest: venv ## Check the entities end to end against the real API (.env required)
	$(PYTHON) tools/erie_selftest.py

.PHONY: diag
diag: ## Raw diagnostic of the Erie Connect API (.env required)
	python3 tools/erie_diag.py

.PHONY: probe
probe: ## Read-only probe of the API capabilities
	python3 tools/erie_probe.py

.PHONY: check
check: lint test ## Lint + tests

.PHONY: install
install: ## Copy the integration into a Home Assistant instance (HA_CONFIG=...)
	mkdir -p $(HA_CONFIG)/custom_components
	rm -rf $(HA_CONFIG)/custom_components/erie_watertreatment
	cp -r $(COMPONENT) $(HA_CONFIG)/custom_components/
	@echo "Integration copied to $(HA_CONFIG)/custom_components/ - restart Home Assistant."

.PHONY: clean
clean: ## Remove the virtual environment and caches
	rm -rf $(VENV) .pytest_cache .ruff_cache
	find . -name __pycache__ -type d -exec rm -rf {} + 2>/dev/null || true
