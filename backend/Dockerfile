FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

RUN useradd --create-home --uid 10001 relay

# Dependencies first for layer caching, then the application source.
COPY pyproject.toml ./
COPY relay ./relay
RUN pip install .

# alembic.ini and migrations/ are read from /app at runtime.
COPY . .

USER relay
EXPOSE 8000
CMD ["uvicorn", "relay.api.app:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000"]
