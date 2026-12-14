UV ?= uv
COMPOSE ?= docker compose
DEV_COMPOSE = $(COMPOSE) -f docker-compose.yml -f docker-compose.dev.yml

.PHONY: help env install format lint typecheck test test-integration check run migrate build up down logs services
help:
	@echo "env install format lint typecheck test test-integration check run migrate build up down logs services"

env:
	python3 scripts/init_env.py

install:
	$(UV) sync --frozen

format:
	$(UV) run --frozen ruff format .
	$(UV) run --frozen ruff check --fix .

lint:
	$(UV) run --frozen ruff check .
	$(UV) run --frozen ruff format --check .

typecheck:
	$(UV) run --frozen mypy .

test:
	$(UV) run --frozen pytest -m "not integration"

test-integration:
	$(UV) run --frozen pytest -m integration

check: lint typecheck test

run:
	DJANGO_SETTINGS_MODULE=core.settings.development $(UV) run --frozen uvicorn core.asgi:application --reload --host 127.0.0.1 --port 8000

migrate:
	$(UV) run --frozen python manage.py migrate

build:
	$(COMPOSE) build api

up: env
	$(COMPOSE) up --build -d --wait

down:
	$(COMPOSE) down

logs:
	$(COMPOSE) logs --follow

services: env
	$(DEV_COMPOSE) up -d --wait db redis
