FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy

COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /bin/

WORKDIR /app
COPY product/server/pyproject.toml product/server/uv.lock /app/product/server/
COPY product/server/boxgrid /app/product/server/boxgrid
RUN cd /app/product/server && uv sync --frozen --no-dev

COPY product/web /app/product/web
COPY assets /app/assets

ENV BOXGRID_DB=/data/boxgrid.db
EXPOSE 8787
VOLUME ["/data"]

WORKDIR /app/product/server
CMD ["uv", "run", "--no-dev", "uvicorn", "boxgrid.main:app", "--host", "0.0.0.0", "--port", "8787"]
