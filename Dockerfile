# Build stage: install the locked dependencies and the bridge into a virtual environment.
FROM docker.io/library/python:3.15-slim AS build
COPY --from=ghcr.io/astral-sh/uv:0.13.15 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never

WORKDIR /app
COPY pyproject.toml uv.lock README.md LICENSE ./
RUN uv sync --locked --no-dev --no-install-project
COPY src ./src
RUN uv sync --locked --no-dev --no-editable

# Final stage: the same Python image, with only the virtual environment copied in. It has to be
# the same image, because the environment points at that image's Python by its path.
FROM docker.io/library/python:3.15-slim
COPY --from=build /app/.venv /app/.venv
ENV PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1

# Nothing here needs root: the bridge only opens outgoing connections.
USER 65534:65534
ENTRYPOINT ["reolink2mqtt"]
