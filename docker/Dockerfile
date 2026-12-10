# One image for every DVLA service (agent, MCP servers, fake internal services).
FROM python:3.12-slim

RUN useradd --create-home --uid 10001 dvla && mkdir /data && chown dvla /data
WORKDIR /app
COPY pyproject.toml README.md LICENSE ./
COPY src ./src
RUN pip install --no-cache-dir .

USER dvla
ENV DVLA_DATA_DIR=/data PYTHONUNBUFFERED=1
EXPOSE 8000
CMD ["python", "-m", "dvla", "serve", "--host", "0.0.0.0", "--i-know-this-is-vulnerable"]
