FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    RUNNING_IN_DOCKER=1

# Run as a non-root user inside the container
RUN useradd --create-home --shell /bin/bash agent

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY --chown=agent:agent . .

# Data directory is mounted at runtime (token.json, credentials.json, logs)
RUN mkdir -p /app/data/logs && chown -R agent:agent /app/data

USER agent

# Default: CLI interface (override command in docker-compose for telegram/slack)
CMD ["python", "-m", "interfaces.cli"]
