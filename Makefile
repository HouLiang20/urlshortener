.PHONY: up down logs test smoke-test
up:
	docker compose up -d --build --wait api
down:
	docker compose down
logs:
	docker compose logs -f api
test:
	docker compose run --build --rm test
smoke-test:
	docker compose exec -T api python - < tests/smoke.py
