.PHONY: venv install-deps install-hooks setup lint format check dev web web-dev web-check clean

# Create virtual environment if it does not exist
venv:
	@if [ ! -d ".venv" ]; then uv venv; fi

# Install project and dev dependencies into project-level .venv
install-deps: venv
	uv pip install --python .venv -e ".[dev]"

# Install git pre-commit hooks
install-hooks: install-deps
	.venv/bin/pre-commit install

# One-command project setup for developers
setup: install-hooks
	@echo "Project environment and pre-commit hooks successfully set up!"

# Run linting across project
lint:
	.venv/bin/ruff check .

# Run formatting across project
format:
	.venv/bin/ruff format .

# Run pre-commit checks on all files
check:
	.venv/bin/pre-commit run --all-files

# Start the local dev server with hot reload + Swagger UI at /docs
# --no-access-log: our own RequestLoggingMiddleware logs every request
# (structured, with duration) so uvicorn's plain-text access log would
# just duplicate every line.
dev:
	.venv/bin/uvicorn api.main:app --reload --port 8000 --no-access-log

# Build the web app; the API then serves it at / (portal) and /demo (chat)
web:
	cd web && pnpm install --frozen-lockfile && pnpm build

# Web app with hot reload on http://localhost:5173; needs `make dev` running
web-dev:
	cd web && pnpm install --frozen-lockfile && pnpm dev

# Lint, test and type-check the web app
web-check:
	cd web && pnpm lint && pnpm test && pnpm build

# Clean up bytecode cache directories and temporary files
clean:
	find . -type d -name "__pycache__" -exec rm -rf {} +
	find . -type f -name "*.py[co]" -delete
	@echo "Cleaned up all __pycache__ directories and bytecode files."
