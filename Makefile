.PHONY: setup api web build test lint check clean analyze

setup:
	uv sync --extra dev
	cd web && npm install

api:
	uv run pehi serve

web:
	cd web && npm run dev

build:
	cd web && npm run build

test:
	uv run pytest

lint:
	uv run ruff check .

check: lint test
	cd web && npm run typecheck

clean:
	uv run pehi clean
