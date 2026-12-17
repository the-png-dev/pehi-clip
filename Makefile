.PHONY: setup api web build test lint check clean analyze docker wheel site

SITE_PORT ?= 8090

setup:
	uv sync --extra dev
	cd web && npm install

api:
	uv run pehi serve

web:
	cd web && npm run dev

site:
	python3 -m http.server $(SITE_PORT) --directory site

build:
	cd web && npm run build

test:
	uv run pytest

lint:
	uv run ruff check .

check: lint test
	cd web && npm run typecheck

docker:
	docker build -t pehi-clip .

# Le wheel embarque l'interface : on la compile puis on la copie dans le paquet.
wheel: build
	rm -rf src/pehi/web
	cp -R web/dist src/pehi/web
	uv build
	rm -rf src/pehi/web

clean:
	uv run pehi clean
