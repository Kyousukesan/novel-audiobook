.PHONY: install-dev test lint clean

install-dev:
	pip install -e ".[dev]"

test:
	pytest -v

lint:
	ruff check src tests

clean:
	rm -rf .pytest_cache .ruff_cache build dist *.egg-info
