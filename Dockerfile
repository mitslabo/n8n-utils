FROM ghcr.io/astral-sh/uv:debian-slim

ENV UV_NO_DEV=1

COPY . ./app

WORKDIR /app
RUN uv sync --locked

EXPOSE 8000

CMD ["uv", "run", "uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
