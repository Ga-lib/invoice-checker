FROM node:22-slim AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci
COPY web/ ./
RUN npm run build

FROM python:3.12-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
COPY requirements-app.txt pyproject.toml ./
RUN pip install -r requirements-app.txt
COPY src/ src/
RUN pip install --no-deps .
COPY data/holdout/ data/holdout/
COPY data/readings/ data/readings/
COPY --from=web /web/dist web/dist
RUN useradd --system app
USER app
EXPOSE 8000
CMD ["sh", "-c", "exec uvicorn invoice_check.app:from_env --factory --host 0.0.0.0 --port ${PORT:-8000} --no-access-log"]
