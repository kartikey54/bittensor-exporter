FROM python:3.12-slim AS build
WORKDIR /src
COPY pyproject.toml README.md LICENSE ./
COPY src ./src
RUN pip wheel --no-cache-dir --wheel-dir /wheels ".[otel]"

FROM python:3.12-slim
LABEL org.opencontainers.image.source="https://github.com/kartikey54/bittensor-exporter" \
      org.opencontainers.image.description="Prometheus and OpenTelemetry exporter for Bittensor subnet health" \
      org.opencontainers.image.licenses="Apache-2.0"
COPY --from=build /wheels /wheels
RUN pip install --no-cache-dir /wheels/*.whl && rm -rf /wheels \
    && useradd --system --uid 10001 --home-dir /nonexistent exporter
USER 10001
ENV HOME=/tmp
EXPOSE 9946
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:9946/healthz', timeout=4).status == 200 else 1)"
ENTRYPOINT ["bittensor-exporter"]
CMD ["serve"]
