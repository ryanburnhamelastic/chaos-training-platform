.PHONY: help install install-dev test test-unit test-integration test-cov lint format type-check clean start-dev

# Default target
help:
	@echo "Chaos Training Platform - Backend Development Commands"
	@echo ""
	@echo "Installation:"
	@echo "  make install          Install production dependencies"
	@echo "  make install-dev      Install development dependencies"
	@echo ""
	@echo "Development:"
	@echo "  make start-dev        Start FastAPI server (dev mode)"
	@echo ""
	@echo "Testing:"
	@echo "  make test             Run all tests"
	@echo "  make test-unit        Run only unit tests"
	@echo "  make test-integration Run only integration tests"
	@echo "  make test-cov         Run tests with coverage report"
	@echo ""
	@echo "Code Quality:"
	@echo "  make lint             Run linters (ruff)"
	@echo "  make format           Format code (black)"
	@echo "  make type-check       Run type checker (mypy)"
	@echo "  make quality          Run all quality checks"
	@echo ""
	@echo "Utilities:"
	@echo "  make clean            Clean generated files"

# Installation
install:
	pip install -e .

install-dev:
	pip install -e ".[dev]"

# Development
start-dev:
	@if [ ! -d "venv" ]; then \
		echo "❌ Virtual environment not found. Run 'make setup' from root directory first."; \
		exit 1; \
	fi
	@bash -c "source venv/bin/activate && uvicorn chaos_platform.api.main:app --reload --port 8000"

# Testing
test:
	pytest tests/ -v

test-unit:
	pytest tests/unit/ -v -m "not slow"

test-integration:
	pytest tests/integration/ -v

test-cov:
	pytest tests/ -v --cov=chaos_platform --cov-report=term-missing --cov-report=html

# Code Quality
lint:
	ruff check chaos_platform/ tests/

format:
	black chaos_platform/ tests/
	ruff check --fix chaos_platform/ tests/

type-check:
	mypy chaos_platform/

quality: lint type-check
	@echo "✓ All quality checks passed"

# Utilities
clean:
	rm -rf build/
	rm -rf dist/
	rm -rf *.egg-info
	rm -rf htmlcov/
	rm -rf .coverage
	rm -rf .pytest_cache/
	rm -rf .mypy_cache/
	rm -rf .ruff_cache/
	find . -type d -name __pycache__ -exec rm -rf {} +
	find . -type f -name "*.pyc" -delete
