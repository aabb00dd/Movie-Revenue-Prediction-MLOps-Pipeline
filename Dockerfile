FROM ghcr.io/astral-sh/uv:0.13.12 AS uv
FROM python:3.15-slim

WORKDIR /app
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_PYTHON_DOWNLOADS=never \
    UV_SYSTEM_CERTS=1 \
    PATH="/app/.venv/bin:$PATH"

COPY pyproject.toml uv.lock ./
RUN --mount=type=secret,id=package_ca,target=/run/secrets/package_ca \
    if [ -f /run/secrets/package_ca ]; then export SSL_CERT_FILE=/run/secrets/package_ca; fi \
    && uv sync --locked --no-default-groups --no-cache \
    && mkdir /app/models \
    && chown -R 10001:10001 /app/models

COPY src ./src
COPY app ./app
RUN chmod -R a+rX /app/src /app/app
USER 10001:10001
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
