.PHONY: setup data extract build rules lint test e2e api web up

setup:            ## install Python and web dependencies
	uv sync
	cd web && npm ci

extract:          ## stage 1: snapshot SF from Overture (network, ~20 s)
	uv run python -m pipeline.extract

build:            ## stage 2: snapshot -> web/public/data + data/quality-report.md (offline, deterministic)
	uv run python -m pipeline.build

data: extract build

rules:            ## regenerate the frontend's copy of the platform rules
	PYTHONPATH=api uv run python -m app.platforms web/src/generated/rules.json

lint:
	uv run ruff format --check . && uv run ruff check . && uv run mypy
	cd web && npm run typecheck && npm run lint

test:
	uv run pytest --cov=pipeline --cov=app

e2e:
	cd web && npx playwright test

api:              ## API on :8000
	PYTHONPATH=api uv run uvicorn app.main:app --reload --port 8000

web:              ## web dev server on :5173 (proxies /api to :8000)
	cd web && npm run dev

up:               ## whole app in Docker on :8080
	docker compose up --build
