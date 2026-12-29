FROM node:26-slim AS dashboard
WORKDIR /ui
RUN npm install -g pnpm@11.25.0 --ignore-scripts --no-audit --no-fund
COPY frontend/package.json frontend/pnpm-lock.yaml ./
RUN pnpm install --frozen-lockfile --ignore-scripts
COPY frontend/ ./
RUN pnpm build

FROM python:3.12-slim AS build
WORKDIR /src
COPY pyproject.toml LICENSE README.md ./
COPY capbridge ./capbridge
COPY frontend/SHADCN-LICENSE.md ./frontend/
COPY --from=dashboard /ui/dist/index.html ./frontend/dist/index.html
RUN python -m pip wheel --no-cache-dir --disable-pip-version-check --wheel-dir=/wheels .
WORKDIR /install
RUN python -m pip install --no-index --no-cache-dir --no-deps --prefix=/install /wheels/*.whl && \
    test -s /install/lib/python*/site-packages/capbridge/web/dist/index.html

FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY --from=build /install /usr/local
RUN mkdir -p /data /report && chown 1000:1000 /data /report
WORKDIR /data
USER 1000:1000
ENTRYPOINT ["capbridge"]
CMD ["-c","/data/config.json","serve"]
