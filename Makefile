.PHONY: test check install

install:
	uv sync --python 3.12 --group dev

test:
	uv run pytest -q

check:
	uv run ruff format --check .
	uv run ruff check .
	uv run ty check --python "$$(uv run python -c 'import sys; print(sys.executable)')"
	uv run pytest -q
