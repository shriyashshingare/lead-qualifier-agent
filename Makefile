.PHONY: install test lint run docker
install:
	pip install -e ".[dev]"
test:
	pytest -q
lint:
	ruff check src tests
run:
	uvicorn leadagent.api:app --reload
docker:
	docker build -t 02-lead-qualifier-agent . && docker run -p 8000:8000 --env-file .env 02-lead-qualifier-agent
