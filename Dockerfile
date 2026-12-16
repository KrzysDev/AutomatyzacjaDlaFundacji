# syntax=docker/dockerfile:1

# --- Etap budowania: instaluje zależności z uv.lock do .venv ---
FROM python:3.15-slim-bookworm AS builder

COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /bin/

WORKDIR /app

# Wymuś Pythona z obrazu (python:3.15-slim-bookworm), żeby .venv nie wskazywał
# na interpreter pobrany przez uv, którego nie ma w etapie runtime.
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_PYTHON_PREFERENCE=only-system

# Najpierw tylko pliki zależności — warstwa z pobranymi pakietami jest
# cache'owana i przebudowywana dopiero, gdy zmieni się uv.lock/pyproject.toml.
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    --mount=type=bind,source=README.md,target=README.md \
    uv sync --frozen --no-install-project --no-dev

COPY pyproject.toml uv.lock README.md ./
COPY src ./src

RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev

# --- Etap runtime: sam Python, kod i .venv projektowy ---
FROM python:3.15-slim-bookworm

RUN groupadd --system app \
    && useradd --system --gid app --create-home --home-dir /home/app app

WORKDIR /app

COPY --from=builder /app/.venv /app/.venv
COPY --from=builder /app/src ./src

# Katalog danych (keywords.json + pliki stanu) poza pakietem, żeby dało się
# go zamontować jako wolumen bez ukrywania plików z obrazu.
COPY --from=builder /app/src/fundacjaautomatyzacja/data /app/data

RUN chown -R app:app /app

ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH="/app/src" \
    FUNDACJA_DATA_DIR="/app/data"

USER app

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=40s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/', timeout=4)" || exit 1

CMD ["uvicorn", "fundacjaautomatyzacja.main:app", "--host", "0.0.0.0", "--port", "8000"]
