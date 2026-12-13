.PHONY: test lint format image

test:
	uv run pytest

lint:
	uv run ruff check
	uv run ruff format --check

format:
	uv run ruff check --fix
	uv run ruff format

# A local build, to try the image before tagging a release; CI builds the published one.
image:
	podman build -t reolink2mqtt:dev .
