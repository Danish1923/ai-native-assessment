.PHONY: seed test up down

up:
	docker compose up -d --build

seed:
	docker compose exec -T api python -m app.seed

test:
	docker compose exec -T api pytest -v tests/

down:
	docker compose down