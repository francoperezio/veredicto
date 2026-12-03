# The whole service in one image. By default it serves the offline demo on fixtures/ (no keys, no wallet).
# For the real thing: mount a snapshot and set the variables of .env.example, e.g.
#   docker run -p 8000:8000 -v $PWD/data:/data -e VEREDICTO_SNAPSHOT=/data/snapshots/main -e SOLANA_CLUSTER=devnet ... veredicto
FROM node:22-slim AS web
WORKDIR /web
RUN npm install -g pnpm@9
COPY web/package.json web/pnpm-lock.yaml ./
RUN pnpm install --frozen-lockfile
COPY web/ ./
RUN pnpm build

FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev
COPY . .
COPY --from=web /web/dist web/dist
ENV VEREDICTO_SNAPSHOT=fixtures VEREDICTO_DATA=/data SOLANA_CLUSTER=offline
EXPOSE 8000
CMD ["uv", "run", "--no-dev", "uvicorn", "api.main:app", "--host", "0.0.0.0", "--port", "8000"]
