FROM python:3.12-slim AS build
WORKDIR /src
COPY pyproject.toml LICENSE README.md ./
COPY capbridge ./capbridge
RUN pip install --disable-pip-version-check --no-cache-dir --prefix=/install .

FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY --from=build /install /usr/local
RUN mkdir -p /data /report && chown 1000:1000 /data /report
WORKDIR /data
USER 1000:1000
ENTRYPOINT ["capbridge"]
CMD ["-c","/data/config.json","serve"]
